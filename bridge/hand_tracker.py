"""Find a hand with the webcam and say where it is on the desk.

This is the Sprint 2 hand sensor. The original plan used 16 infrared beams
around a frame; this does the same job in software, with the webcam looking
down at the desk and Google's MediaPipe finding the hand in the picture.

What happens to one frame, in order:

    webcam frame  ->  MediaPipe finds 21 hand landmarks
                  ->  average three of them to get the palm centre, in pixels
                  ->  homography from calibration.json turns that into
                      desk coordinates, 0 to 1 across the projection
                  ->  Smoother takes the jitter out
                  ->  PresenceGate decides if the dot is allowed on screen
                  ->  {"type": "hand", "x": ..., "y": ...} to every browser tab

Run it on its own to see it working, with no bridge and no projector:

    python bridge/hand_tracker.py --preview        # camera window, with the dot
    python bridge/hand_tracker.py --print          # just print desk coordinates

The bridge runs it for real:

    python bridge/jarvis_bridge.py --camera 0

It needs calibration first - without calibration.json it has no idea which
part of the camera picture is the desk. Run bridge/calibrate_desk.py once.

Sprint 3: the object sensor shares this camera loop. Only one program can
open the webcam, and MediaPipe has already found the hand in each frame,
which the object sensor needs anyway to cut the hand out. It is off until
the desk page switches to the Desk screen and calls set_objects(True); see
_track_objects() below and bridge/object_tracker.py.
"""

import argparse
import sys
import threading
import time
from pathlib import Path

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

try:
    import mediapipe as mp
    from mediapipe.tasks import python as mp_tasks
    from mediapipe.tasks.python import vision as mp_vision
except ImportError:  # pragma: no cover
    mp = None

if __package__:
    from bridge import camera, desk_geometry
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from bridge import camera, desk_geometry

# The object sensor needs OpenCV too. If that is missing, the hand sensor
# fails to start anyway, so there is nothing extra to report here.
try:
    from bridge import object_tracker
except ImportError:  # pragma: no cover
    object_tracker = None


# ---------------------------------------------------------------- settings --

# The model MediaPipe needs. It is not on pip - see the README, or run this
# file with --where-is-the-model for the one command that fetches it.
MODEL_PATH = Path(__file__).resolve().parent / "models" / "hand_landmarker.task"
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")

# Landmarks 0, 5 and 17 are the wrist and the knuckles at each side of the
# palm. Averaging the three lands in the middle of the back of the hand, and
# - unlike a fingertip - it barely moves when fingers curl, which is what a
# steady dot needs.
PALM_LANDMARKS = (0, 5, 17)

# The hand's outline for the balls to bounce off (Sprint 4): the shape round
# all 21 landmarks, pushed out by this fraction of the palm's width. The
# landmarks sit on the middle of each finger, so without the push the outline
# would run down the middle of the outer fingers instead of along their edge.
HAND_OUTLINE_PADDING = 0.15

# How sure MediaPipe has to be. Low values find hands in poor light but also
# find them in the woodgrain; these are the Sprint 2 "no false hands" knobs,
# together with PresenceGate.
MIN_DETECTION_CONFIDENCE = 0.5
MIN_PRESENCE_CONFIDENCE = 0.5
MIN_TRACKING_CONFIDENCE = 0.5

# Don't flood the browser: send a position only when it has actually moved
# this far across the desk (1/500th of the desk is well under a pixel).
MOVE_THRESHOLD = 0.002

# ---- the object sensor (Sprint 3), only while the Desk screen is showing --

# When the Desk screen opens, wait this long before photographing the empty
# desk: time for a hand that pressed a button to get out of the way, and for
# the webcam's exposure to settle after the page changed.
OBJECT_SETTLE_SECONDS = 1.0

# Look for objects on every Nth frame. The object sensor works on a half-size
# picture (about 10 ms a frame), so every frame is affordable, and a slid mug
# needs it. Raise this if the hand dot ever feels sluggish on the Desk screen.
OBJECT_EVERY_N_FRAMES = 1

# Objects are re-sent at most this often, and only when one has moved this
# far across the desk or its speed has changed this much (desk widths a
# second). A new object or a removed one is sent straight away.
OBJECT_SEND_SECONDS = 1 / 30
OBJECT_MOVE_THRESHOLD = 0.004
OBJECT_SPEED_THRESHOLD = 0.05

# ---- the camera view on the desk page (v key) ----

# Pictures for the camera view are only made while someone is watching, at
# most this many a second, as JPEGs of this quality (out of 100).
VIEW_FPS = 12
VIEW_QUALITY = 70

# How long one request for the view keeps pictures coming. The bridge asks
# again every frame it sends, so closing the view stops them within this.
VIEW_LINGER_SECONDS = 2.0

# ---- recording a clip for tuning (r key in the camera view) ----

# A recording keeps this many seconds of raw camera frames, every Nth frame,
# as high-quality JPEGs, in recordings/<date-time>/ in the project folder.
# Along with them: where MediaPipe saw the hand in each, and the object
# sensor's photo of the empty desk - so the clip can be replayed exactly.
RECORD_SECONDS = 8
RECORD_EVERY_N_FRAMES = 2
RECORD_QUALITY = 95
RECORDINGS_DIR = Path(__file__).resolve().parent.parent / "recordings"


# --------------------------------------------------------------- the model --

def model_is_missing():
    return not MODEL_PATH.is_file()


def model_help():
    """The message shown when the model file is not there yet."""
    return (
        f"MediaPipe's hand model is missing from {MODEL_PATH}.\n"
        f"Download it once (7.8 MB) with:\n\n"
        f"    python -c \"import urllib.request,pathlib;"
        f"p=pathlib.Path(r'{MODEL_PATH}');p.parent.mkdir(parents=True,exist_ok=True);"
        f"urllib.request.urlretrieve(r'{MODEL_URL}',p)\"\n"
    )


# -------------------------------------------------------------- the tracker --

class HandTracker:
    """Reads the webcam on a background thread and broadcasts hand positions.

    Built to the same shape as SerialLink in jarvis_bridge.py: construct it
    with the broadcaster, call start(), call stop() at the end. It never
    raises at the caller - problems become status events and printed lines,
    because a dead camera should not take the clock and timer down with it.
    """

    def __init__(self, broadcaster, camera_index=camera.DEFAULT_CAMERA, calibration_path=None,
                 smoothing=0.35, verbose=False):
        self.broadcaster = broadcaster
        self.camera_index = camera_index
        self.calibration_path = calibration_path or desk_geometry.DEFAULT_CALIBRATION_PATH
        self.verbose = verbose

        self.connected = False
        self.detail = "not started"

        self._matrix = None
        self._smoother = desk_geometry.Smoother(smoothing)
        self._gate = desk_geometry.PresenceGate()
        self._stop = threading.Event()
        self._last_sent = None
        # False, not None: an empty desk is the state the page already starts
        # in, so there is nothing to announce until a hand actually turns up.
        # (hand_status is what tells the page the sensor itself is alive.)
        self._last_present = False

        # The object sensor. set_objects() is called from the web server's
        # thread; everything else here only runs on the camera thread.
        self._objects_wanted = False
        self._recapture_at = None
        self._detector = None
        self._objects_state = "off"
        self._last_objects = None
        self._last_objects_at = 0.0
        self._frame_count = 0
        self._last_tracked = []         # the objects from the last frame

        # The camera view. want_view() and latest_view() are called from web
        # server threads; _update_view() from the camera thread.
        self._view_mode = "camera"
        self._view_until = 0.0
        self._view_at = 0.0
        self._view_jpeg = None
        self._view_count = 0
        self._view_ready = threading.Condition()

        # Recording. start_recording() is called from a web server thread;
        # _record() writes the files from the camera thread.
        self._record_folder = None
        self._record_until = 0.0
        self._record_frames = []
        self._record_count = 0

    # ---- the bits the bridge calls ----

    def start(self):
        thread = threading.Thread(target=self._run, name="hand", daemon=True)
        thread.start()

    def stop(self):
        self._stop.set()

    def status_event(self):
        return {"type": "hand_status", "connected": self.connected,
                "detail": self.detail}

    def set_objects(self, on):
        """Turn the object sensor on or off. Safe to call from any thread.

        Turning it on always photographs the empty desk again (after
        OBJECT_SETTLE_SECONDS), so it doubles as "start again".
        """
        if on:
            self._recapture_at = time.perf_counter() + OBJECT_SETTLE_SECONDS
        self._objects_wanted = bool(on)

    # ---- turning one frame into one message ----

    def frame_to_desk(self, landmarks, frame_width, frame_height):
        """Palm landmarks -> desk coordinates. Pure, so the tests can call it.

        `landmarks` is MediaPipe's list for one hand: each has .x and .y as a
        fraction of the frame, which is why the frame size has to come in too.
        """
        if self._matrix is None:
            raise ValueError("not calibrated")

        xs = [landmarks[i].x * frame_width for i in PALM_LANDMARKS]
        ys = [landmarks[i].y * frame_height for i in PALM_LANDMARKS]
        pixel = (sum(xs) / len(xs), sum(ys) / len(ys))

        return desk_geometry.apply_homography(self._matrix, pixel)

    def hand_outline(self, landmarks, frame_width, frame_height):
        """The hand's outline in desk coordinates: [[x, y], ...]. Pure.

        The convex hull round the landmarks - like a rubber band stretched
        round the hand - pushed outwards by HAND_OUTLINE_PADDING of the palm
        width so it covers the fingers' edges.
        """
        if self._matrix is None:
            raise ValueError("not calibrated")

        points = np.array([[mark.x * frame_width, mark.y * frame_height]
                           for mark in landmarks], dtype=np.float64)
        hull = np.array(convex_hull(points.tolist()))
        centre = hull.mean(axis=0)

        palm = float(np.hypot(*(points[5] - points[17]))) if len(points) > 17 else 0.0
        push = palm * HAND_OUTLINE_PADDING

        outline = []
        for corner in hull:
            away = corner - centre
            length = float(np.hypot(*away)) or 1.0
            pixel = corner + away / length * push
            x, y = desk_geometry.apply_homography(self._matrix, (float(pixel[0]), float(pixel[1])))
            outline.append([round(x, 4), round(y, 4)])
        return outline

    def _publish(self, point, outline=None):
        """Send a position, but only when it is worth sending.

        `outline` (desk coordinates) goes along with it when given, for the
        balls to bounce off.
        """
        if point is None:
            if self._last_present is not False:
                self.broadcaster.send({"type": "hand", "present": False})
                self._last_present = False
                self._last_sent = None
            return

        x, y = point
        if self._last_sent is not None:
            dx = abs(x - self._last_sent[0])
            dy = abs(y - self._last_sent[1])
            if dx < MOVE_THRESHOLD and dy < MOVE_THRESHOLD:
                return

        message = {"type": "hand", "x": round(x, 4), "y": round(y, 4)}
        if outline:
            message["outline"] = outline
        self.broadcaster.send(message)
        self._last_sent = (x, y)
        self._last_present = True

    def _fail(self, detail):
        self.connected = False
        self.detail = detail
        print(detail)
        self.broadcaster.send(self.status_event())
        return 1

    # ---- the loop ----

    def _run(self):
        if cv2 is None or mp is None:
            return self._fail("OpenCV or MediaPipe is not installed. "
                              "Run: python -m pip install -r requirements.txt")

        if model_is_missing():
            return self._fail(model_help())

        try:
            self._matrix, _ = desk_geometry.load_calibration(path=self.calibration_path)
        except FileNotFoundError:
            return self._fail("The desk is not calibrated yet. "
                              "Run: python bridge/calibrate_desk.py")
        except ValueError as err:
            return self._fail(str(err))

        try:
            capture, width, height = _open_camera(self.camera_index)
        except LookupError as err:
            return self._fail(str(err))
        if capture is None:
            return self._fail(f"Cannot open {camera.describe(self.camera_index)}. "
                              "Is another program using it?")

        landmarker = _make_landmarker()

        self.connected = True
        self.detail = f"{camera.describe(self.camera_index)} at {width}x{height}"
        print(f"Hand sensor: {self.detail}")
        self.broadcaster.send(self.status_event())

        try:
            self._loop(capture, landmarker, width, height)
        finally:
            capture.release()
            landmarker.close()
            self.connected = False
            self.detail = "stopped"
            self.broadcaster.send(self.status_event())

    def _loop(self, capture, landmarker, width, height):
        # perf_counter has sub-millisecond resolution; on Windows monotonic()
        # only ticks every ~15 ms, so two quick frames could share a stamp.
        started = time.perf_counter()
        last_stamp = -1

        while not self._stop.is_set():
            ok, frame = capture.read()
            if not ok:
                time.sleep(0.05)
                continue

            # MediaPipe wants RGB; OpenCV hands out BGR.
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

            # VIDEO mode needs a timestamp that strictly goes up. Buffered
            # frames can arrive within the same millisecond, so never reuse
            # or go below the previous stamp.
            stamp_ms = int((time.perf_counter() - started) * 1000)
            if stamp_ms <= last_stamp:
                stamp_ms = last_stamp + 1
            last_stamp = stamp_ms
            result = landmarker.detect_for_video(image, stamp_ms)

            point = None
            outline = None
            if result.hand_landmarks:
                try:
                    point = self.frame_to_desk(result.hand_landmarks[0], width, height)
                    outline = self.hand_outline(result.hand_landmarks[0], width, height)
                except ValueError:
                    point = None

            self._frame_count += 1
            if self._frame_count % OBJECT_EVERY_N_FRAMES == 0:
                self._track_objects(frame, result.hand_landmarks, width, height)
            self._update_view(frame, result.hand_landmarks, width, height)
            self._record(frame, result.hand_landmarks, width, height)

            # A hand held beside the desk is a real hand, but it is not on the
            # desk, so it must not put a dot on the projection.
            found = point is not None and desk_geometry.on_desk(point, margin=0.05)

            if self._gate.update(found):
                if not found:
                    # The gate is riding out a few missed frames so the dot
                    # does not blink. There is no new position to smooth, so
                    # leave the dot where it was last seen.
                    continue
                smoothed = self._smoother.update(point)
                self._publish(smoothed, outline)
                if self.verbose:
                    print(f"hand at ({smoothed[0]:.3f}, {smoothed[1]:.3f})")
            else:
                self._smoother.reset()
                self._publish(None)


    # ---- the object sensor ----

    def _track_objects(self, frame, hand_landmarks, width, height, now=None):
        """Find the objects in this frame and tell the page, when wanted.

        `hand_landmarks` is MediaPipe's list of hands for this frame, so the
        hands can be cut out of the picture before looking for objects.
        """
        if now is None:
            now = time.perf_counter()

        if not self._objects_wanted:
            self._last_tracked = []
            if self._objects_state != "off":
                self._set_objects_state("off")
                self._send_objects({"type": "objects", "objects": []}, now)
                self._detector = None
            return

        if object_tracker is None:
            self._set_objects_state("unavailable")
            return

        if self._detector is None:
            self._detector = object_tracker.ObjectDetector((width, height), self._matrix)

        # Read once: set_objects() may change it from the server's thread.
        recapture_at = self._recapture_at
        if recapture_at is not None:
            self._set_objects_state("capturing")
            if now < recapture_at:
                return
            self._recapture_at = None
            self._detector.recapture()
            self._send_objects({"type": "objects", "objects": []}, now)

        hands = [[(mark.x * width, mark.y * height) for mark in hand]
                 for hand in hand_landmarks]
        objects = self._detector.process(frame, hands, now)
        self._last_tracked = objects

        if not self._detector.ready:
            return
        if self._detector.flooded:
            self._set_objects_state("flooded")
            return

        self._set_objects_state("tracking")
        size = self._detector.frame_size
        self._publish_objects(object_tracker.objects_event(objects, size, self._matrix), now)

    # ---- the camera view ----

    def want_view(self, mode="camera"):
        """Someone is watching the camera view: keep pictures coming for a bit.

        mode is "camera" or "mask". Safe to call from any thread.
        """
        self._view_mode = "mask" if mode == "mask" else "camera"
        self._view_until = time.perf_counter() + VIEW_LINGER_SECONDS

    def latest_view(self, after=-1, timeout=1.0):
        """Wait for a camera-view picture newer than number `after`.

        Returns (number, jpeg bytes), or None if none came within `timeout`.
        """
        with self._view_ready:
            if self._view_count <= after:
                self._view_ready.wait(timeout)
            if self._view_count <= after or self._view_jpeg is None:
                return None
            return self._view_count, self._view_jpeg

    def _update_view(self, frame, hand_landmarks, width, height, now=None):
        """Make the next camera-view picture, if anyone is watching."""
        if now is None:
            now = time.perf_counter()
        if now > self._view_until or now - self._view_at < 1 / VIEW_FPS:
            return
        if object_tracker is None or cv2 is None:
            return
        self._view_at = now

        hands = [[(mark.x * width, mark.y * height) for mark in hand]
                 for hand in hand_landmarks]
        detector = self._detector if self._objects_wanted else None
        picture = object_tracker.debug_picture(
            frame, detector, self._last_tracked, hands, self._view_mode,
            object_tracker._desk_outline(self._matrix), self._objects_state)

        ok, jpeg = cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, VIEW_QUALITY])
        if not ok:
            return
        with self._view_ready:
            self._view_jpeg = jpeg.tobytes()
            self._view_count += 1
            self._view_ready.notify_all()

    # ---- recording a clip ----

    def start_recording(self, seconds=RECORD_SECONDS, folder=None):
        """Start saving the next `seconds` of camera frames. Any thread.

        Returns the folder the clip goes into.
        """
        if folder is None:
            folder = RECORDINGS_DIR / time.strftime("%Y-%m-%d_%H-%M-%S")
        self._record_frames = []
        self._record_count = 0
        self._record_folder = Path(folder)
        self._record_until = time.perf_counter() + seconds
        return self._record_folder

    def _record(self, frame, hand_landmarks, width, height, now=None):
        """Save this frame to the clip being recorded, if there is one."""
        if self._record_folder is None or cv2 is None:
            return
        if now is None:
            now = time.perf_counter()

        folder = self._record_folder
        if not self._record_frames and self._record_count == 0:
            folder.mkdir(parents=True, exist_ok=True)
            self._save_background(folder)
            self.broadcaster.send({"type": "recording", "state": "started",
                                   "folder": _shown_path(folder)})

        if now > self._record_until:
            self._finish_recording(folder)
            return

        self._record_count += 1
        if self._record_count % RECORD_EVERY_N_FRAMES:
            return
        name = "frame_%04d.jpg" % (len(self._record_frames) + 1)
        cv2.imwrite(str(folder / name), frame, [cv2.IMWRITE_JPEG_QUALITY, RECORD_QUALITY])
        self._record_frames.append({
            "file": name,
            "time": round(now, 4),
            "hands": [[[round(mark.x * width, 2), round(mark.y * height, 2)] for mark in hand]
                      for hand in hand_landmarks],
        })

    def _save_background(self, folder):
        """The object sensor's empty-desk photo, exactly, for replaying."""
        detector = self._detector
        if detector is None or not detector.ready:
            return
        model = detector.background
        np.savez_compressed(str(folder / "empty_desk.npz"),
                            background=model._background, sharp=model._sharp,
                            work_size=np.array(detector.work_size),
                            frame_size=np.array(detector.frame_size))

    def _finish_recording(self, folder):
        import json
        info = {"frames": self._record_frames,
                "objects_state": self._objects_state,
                "calibrated": self._matrix is not None,
                "matrix": None if self._matrix is None else np.asarray(self._matrix).tolist()}
        (folder / "clip.json").write_text(json.dumps(info, indent=1))
        self.broadcaster.send({"type": "recording", "state": "saved",
                               "folder": _shown_path(folder),
                               "frames": len(self._record_frames)})
        self._record_folder = None

    def _set_objects_state(self, name):
        """Tell the page what the object sensor is doing, when that changes.

        off          the Desk screen is not showing
        capturing    photographing the empty desk - keep it clear
        tracking     looking for objects
        flooded      the whole picture changed (lights, a knock): start again
        unavailable  OpenCV is missing
        """
        if name != self._objects_state:
            self._objects_state = name
            self.broadcaster.send({"type": "objects_status", "state": name})

    def _publish_objects(self, event, now):
        """Send the objects, but only when it is worth sending."""
        last = self._last_objects
        if last is not None:
            before = {item["id"]: item for item in last["objects"]}
            after = {item["id"]: item for item in event["objects"]}

            # The same objects: only send if one moved, and not too often.
            if before.keys() == after.keys():
                if now - self._last_objects_at < OBJECT_SEND_SECONDS:
                    return
                moved = any(
                    abs(after[n]["x"] - before[n]["x"]) > OBJECT_MOVE_THRESHOLD or
                    abs(after[n]["y"] - before[n]["y"]) > OBJECT_MOVE_THRESHOLD
                    for n in after)
                # A change of speed matters even without much movement: the
                # page keeps an object moving at its last speed, so it must
                # hear promptly when that object stops.
                sped = any(
                    abs(after[n].get("vx", 0) - before[n].get("vx", 0)) > OBJECT_SPEED_THRESHOLD or
                    abs(after[n].get("vy", 0) - before[n].get("vy", 0)) > OBJECT_SPEED_THRESHOLD
                    for n in after)
                if not moved and not sped:
                    return

        self._send_objects(event, now)

    def _send_objects(self, event, now):
        self.broadcaster.send(event)
        self._last_objects = event
        self._last_objects_at = now


def _shown_path(folder):
    """The folder as the person would find it: relative to the project."""
    try:
        return str(Path(folder).relative_to(RECORDINGS_DIR.parent))
    except ValueError:
        return str(folder)


def convex_hull(points):
    """The corners of the smallest convex shape round the points, in order.

    Andrew's "monotone chain": sort the points left to right, then walk along
    the bottom and back along the top, dropping any point that would make the
    outline turn inwards. Plain Python, so it needs no OpenCV.
    """
    pts = sorted(set(map(tuple, points)))
    if len(pts) <= 2:
        return [list(p) for p in pts]

    def turn(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and turn(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and turn(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return [list(p) for p in lower[:-1] + upper[:-1]]


# --------------------------------------------------------------- plumbing --

def _open_camera(choice):
    """Open a webcam by name or number, preferring the quick Windows backend.

    Raises LookupError if a name does not match any camera.
    """
    index = camera.resolve(choice)
    capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if not capture.isOpened():
        capture = cv2.VideoCapture(index)
    if not capture.isOpened():
        return None, 0, 0

    return (capture,
            int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
            int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)))


def _make_landmarker():
    options = mp_vision.HandLandmarkerOptions(
        base_options=mp_tasks.BaseOptions(model_asset_path=str(MODEL_PATH)),
        running_mode=mp_vision.RunningMode.VIDEO,
        num_hands=1,
        min_hand_detection_confidence=MIN_DETECTION_CONFIDENCE,
        min_hand_presence_confidence=MIN_PRESENCE_CONFIDENCE,
        min_tracking_confidence=MIN_TRACKING_CONFIDENCE,
    )
    return mp_vision.HandLandmarker.create_from_options(options)


class PrintBroadcaster:
    """Stands in for the bridge's Broadcaster when running this file alone."""

    def __init__(self, quiet=False):
        self.quiet = quiet
        self.last = None

    def send(self, event):
        self.last = event
        if not self.quiet:
            print(event)


# ------------------------------------------------------------------- main --

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--camera", default=camera.DEFAULT_CAMERA,
                        help=f"camera name or number (default {camera.DEFAULT_CAMERA})")
    parser.add_argument("--preview", action="store_true",
                        help="show the camera window with the hand marked")
    parser.add_argument("--print", dest="print_only", action="store_true",
                        help="print desk coordinates, no window")
    parser.add_argument("--smoothing", type=float, default=0.35,
                        help="0.05 very smooth, 1.0 none (default 0.35)")
    parser.add_argument("--where-is-the-model", action="store_true",
                        help="print how to fetch the MediaPipe model and exit")
    args = parser.parse_args(argv)

    if args.where_is_the_model:
        print(model_help())
        return 0

    if cv2 is None or mp is None:
        print("OpenCV or MediaPipe is not installed. "
              "Run: python -m pip install -r requirements.txt")
        return 1

    if model_is_missing():
        print(model_help())
        return 1

    if args.preview:
        return preview(args.camera, args.smoothing)

    tracker = HandTracker(PrintBroadcaster(), camera_index=args.camera,
                          smoothing=args.smoothing, verbose=False)
    tracker.start()
    print("Tracking. Ctrl+C to stop.")
    try:
        while True:
            time.sleep(0.2)
    except KeyboardInterrupt:
        tracker.stop()
        return 0


def preview(camera_index, smoothing):
    """A camera window with the palm point drawn on it, for tuning.

    This is the quickest way to answer "is it even seeing my hand?" without
    the projector, the bridge or the browser being involved.
    """
    try:
        matrix, _ = desk_geometry.load_calibration()
    except (FileNotFoundError, ValueError) as err:
        print(err if isinstance(err, ValueError) else
              "Not calibrated. Run: python bridge/calibrate_desk.py")
        return 1

    try:
        capture, width, height = _open_camera(camera_index)
    except LookupError as err:
        print(err)
        return 1
    if capture is None:
        print(f"Cannot open {camera.describe(camera_index)}.")
        return 1

    landmarker = _make_landmarker()
    smoother = desk_geometry.Smoother(smoothing)
    gate = desk_geometry.PresenceGate()
    started = time.monotonic()

    print("Preview running. q to quit.")

    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = landmarker.detect_for_video(
                image, int((time.monotonic() - started) * 1000))

            label = "no hand"
            if result.hand_landmarks:
                marks = result.hand_landmarks[0]
                xs = [marks[i].x * width for i in PALM_LANDMARKS]
                ys = [marks[i].y * height for i in PALM_LANDMARKS]
                pixel = (sum(xs) / len(xs), sum(ys) / len(ys))

                desk = desk_geometry.apply_homography(matrix, pixel)
                inside = desk_geometry.on_desk(desk, margin=0.05)

                if gate.update(inside):
                    desk = smoother.update(desk)
                    label = f"desk ({desk[0]:+.3f}, {desk[1]:+.3f})"
                else:
                    smoother.reset()
                    label = "hand, but off the desk"

                colour = (120, 240, 120) if inside else (60, 190, 250)
                cv2.circle(frame, (int(pixel[0]), int(pixel[1])), 10, colour, -1)
            else:
                gate.update(False)
                smoother.reset()

            cv2.rectangle(frame, (0, 0), (frame.shape[1], 34), (0, 0, 0), -1)
            cv2.putText(frame, label, (12, 24), cv2.FONT_HERSHEY_SIMPLEX,
                        0.7, (255, 255, 255), 2)
            cv2.imshow("Jarvis Desk hand preview", frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        capture.release()
        landmarker.close()
        cv2.destroyAllWindows()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
