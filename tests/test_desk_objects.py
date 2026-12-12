"""Tests for the Desk screen's plumbing: objects through the camera loop and
the bridge. No camera, no MediaPipe model and no Arduino needed.

The frames are painted (a grey desk, a dark rectangle for an object) and the
clock is made up, the same way tests/test_object_tracker.py does it.

Run them from the project root:

    python -m pytest tests
"""

import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bridge import desk_geometry, hand_tracker, object_tracker  # noqa: E402
from bridge.hand_tracker import (  # noqa: E402
    OBJECT_SEND_SECONDS, OBJECT_SETTLE_SECONDS, HandTracker)
from bridge.jarvis_bridge import Broadcaster, make_server  # noqa: E402

HAS_CV2 = object_tracker.cv2 is not None
WIDTH, HEIGHT = 640, 480
STEP = 1 / 30                  # objects are looked at every frame


def desk():
    return np.full((HEIGHT, WIDTH, 3), 120, dtype=np.uint8)


def with_box(frame, x, y, w=80, h=60):
    frame = frame.copy()
    frame[y:y + h, x:x + w] = (30, 40, 50)
    return frame


class RecordingBroadcaster:
    def __init__(self):
        self.events = []

    def send(self, event):
        self.events.append(event)

    def of_type(self, kind):
        return [e for e in self.events if e.get("type") == kind]

    def states(self):
        return [e["state"] for e in self.of_type("objects_status")]


def make_tracker(names_path=None):
    # names_path=None: names live in memory only, never in the real objects.json.
    tracker = HandTracker(RecordingBroadcaster(), names_path=names_path)
    # The whole camera picture is the desk.
    tracker._matrix = desk_geometry.corners_to_homography(
        [(0, 0), (WIDTH, 0), (WIDTH, HEIGHT), (0, HEIGHT)])
    return tracker


class Clock:
    """Feeds frames to the tracker's object step with a made-up clock."""

    def __init__(self, tracker):
        self.tracker = tracker
        self.now = 1000.0

    def run(self, frame, seconds, hands=()):
        for _ in range(int(round(seconds / STEP))):
            self.now += STEP
            self.tracker._track_objects(frame, list(hands), WIDTH, HEIGHT, now=self.now)

    def switch_on(self):
        """set_objects(True), with the settle time measured on this clock."""
        self.tracker.set_objects(True)
        self.tracker._recapture_at = self.now + OBJECT_SETTLE_SECONDS


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class ObjectStepTests(unittest.TestCase):
    """HandTracker._track_objects: the object sensor inside the camera loop."""

    def ready(self):
        """A tracker whose empty-desk photo has been taken."""
        tracker = make_tracker()
        clock = Clock(tracker)
        clock.switch_on()
        clock.run(desk(), OBJECT_SETTLE_SECONDS + 3.0)
        return tracker, clock

    def test_off_by_default_sends_nothing(self):
        tracker = make_tracker()
        Clock(tracker).run(with_box(desk(), 200, 150), 2.0)

        self.assertEqual(tracker.broadcaster.events, [])
        self.assertIsNone(tracker._detector)

    def test_switching_on_says_keep_the_desk_clear_then_tracks(self):
        tracker, _ = self.ready()
        self.assertEqual(tracker.broadcaster.states(), ["capturing", "tracking"])

    def test_nothing_is_photographed_during_the_settle_time(self):
        tracker = make_tracker()
        clock = Clock(tracker)
        clock.switch_on()

        # A hand still over the desk after pressing the button: not learnt.
        clock.run(with_box(desk(), 200, 150), OBJECT_SETTLE_SECONDS * 0.8)
        self.assertFalse(tracker._detector.background.capturing)
        self.assertFalse(tracker._detector.ready)

    def test_an_object_is_sent_in_desk_coordinates(self):
        tracker, clock = self.ready()
        clock.run(with_box(desk(), 280, 210), 1.0)

        item = tracker.broadcaster.of_type("objects")[-1]["objects"][0]
        self.assertEqual(item["id"], 1)
        self.assertAlmostEqual(item["x"], 0.5, delta=0.01)
        self.assertAlmostEqual(item["y"], 0.5, delta=0.01)

    def test_a_still_object_is_not_resent(self):
        tracker, clock = self.ready()
        clock.run(with_box(desk(), 280, 210), 1.0)
        sent = len(tracker.broadcaster.of_type("objects"))

        clock.run(with_box(desk(), 280, 210), 3.0)
        self.assertEqual(len(tracker.broadcaster.of_type("objects")), sent)

    def test_a_moving_object_is_resent_but_not_too_often(self):
        tracker, clock = self.ready()
        clock.run(with_box(desk(), 200, 210), 1.0)
        before = len(tracker.broadcaster.of_type("objects"))

        for step in range(30):        # two seconds of sliding
            clock.run(with_box(desk(), 200 + step * 4, 210), STEP)

        sent = len(tracker.broadcaster.of_type("objects")) - before
        self.assertGreater(sent, 5)
        self.assertLessEqual(sent, int(2.0 / OBJECT_SEND_SECONDS) + 1)

    def test_switching_off_clears_the_page(self):
        tracker, clock = self.ready()
        clock.run(with_box(desk(), 280, 210), 1.0)

        tracker.set_objects(False)
        clock.run(desk(), STEP)

        self.assertEqual(tracker.broadcaster.states()[-1], "off")
        self.assertEqual(tracker.broadcaster.of_type("objects")[-1]["objects"], [])
        self.assertIsNone(tracker._detector)

    def test_switching_on_again_starts_from_a_fresh_photo(self):
        # Button 3 on Desk: the mug that was there becomes part of "empty".
        tracker, clock = self.ready()
        mug = with_box(desk(), 280, 210)
        clock.run(mug, 1.0)

        clock.switch_on()
        clock.run(mug, OBJECT_SETTLE_SECONDS + 3.0)

        self.assertEqual(tracker.broadcaster.of_type("objects")[-1]["objects"], [])
        self.assertEqual(tracker.broadcaster.states()[-1], "tracking")

    def test_the_lights_going_out_is_reported(self):
        tracker, clock = self.ready()
        clock.run(np.full_like(desk(), 15), 1.0)

        self.assertEqual(tracker.broadcaster.states()[-1], "flooded")


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class NamingStepTests(unittest.TestCase):
    """Naming an object through the camera loop, as POST /name does it."""

    def ready(self, names_path=None):
        tracker = make_tracker(names_path)
        clock = Clock(tracker)
        clock.switch_on()
        clock.run(desk(), OBJECT_SETTLE_SECONDS + 3.0)
        return tracker, clock

    def last_objects(self, tracker):
        return tracker.broadcaster.of_type("objects")[-1]["objects"]

    def test_an_unnamed_object_has_a_null_name(self):
        tracker, clock = self.ready()
        clock.run(with_box(desk(), 280, 210), 1.0)
        self.assertIsNone(self.last_objects(tracker)[0]["name"])

    def test_naming_sends_the_name_straight_away(self):
        tracker, clock = self.ready()
        mug = with_box(desk(), 280, 210)
        clock.run(mug, 1.0)

        tracker.name_object(1, "Mug")
        clock.run(mug, STEP)

        self.assertEqual(tracker.broadcaster.of_type("named")[-1],
                         {"type": "named", "id": 1, "name": "Mug", "ok": True})
        self.assertEqual(self.last_objects(tracker)[0]["name"], "Mug")

    def test_naming_an_object_that_is_not_there_says_so(self):
        tracker, clock = self.ready()
        tracker.name_object(5, "Ghost")
        clock.run(desk(), STEP)
        self.assertFalse(tracker.broadcaster.of_type("named")[-1]["ok"])

    def test_the_name_comes_back_when_it_is_put_down_again(self):
        tracker, clock = self.ready()
        mug = with_box(desk(), 280, 210)
        clock.run(mug, 1.0)
        tracker.name_object(1, "Mug")
        clock.run(mug, STEP)

        clock.run(desk(), 20.0)                       # gone for longer than the tracker remembers
        clock.run(with_box(desk(), 100, 300), 1.5)    # put down somewhere else
        self.assertEqual(self.last_objects(tracker)[0]["name"], "Mug")

    def test_a_different_object_does_not_get_the_name(self):
        tracker, clock = self.ready()
        mug = with_box(desk(), 280, 210)
        clock.run(mug, 1.0)
        tracker.name_object(1, "Mug")
        clock.run(mug, STEP)

        clock.run(desk(), 20.0)
        big = with_box(desk(), 100, 200, w=200, h=150)   # much bigger
        clock.run(big, 1.5)
        self.assertIsNone(self.last_objects(tracker)[0]["name"])

    def test_names_last_after_a_restart(self):
        import tempfile
        path = Path(tempfile.mkdtemp()) / "objects.json"
        tracker, clock = self.ready(path)
        mug = with_box(desk(), 280, 210)
        clock.run(mug, 1.0)
        tracker.name_object(1, "Mug")
        clock.run(mug, STEP)

        tracker, clock = self.ready(path)             # a new bridge
        clock.run(with_box(desk(), 300, 220), 1.5)
        self.assertEqual(self.last_objects(tracker)[0]["name"], "Mug")


class _FakeCapture:
    def __init__(self, tracker, frames):
        self.tracker = tracker
        self.frames = frames

    def read(self):
        if self.frames == 0:
            self.tracker.stop()
            return False, None
        self.frames -= 1
        return True, desk()


class _NoHands:
    def detect_for_video(self, image, stamp_ms):
        return type("Result", (), {"hand_landmarks": []})()


class _FakeMp:
    class ImageFormat:
        SRGB = 0

    @staticmethod
    def Image(image_format, data):
        return data


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class LoopTests(unittest.TestCase):
    """The real camera loop, with a painted camera and no MediaPipe."""

    def test_the_loop_feeds_the_object_sensor_when_desk_is_on(self):
        tracker = make_tracker()
        tracker.set_objects(True)
        tracker._recapture_at = 0.0          # no settle wait in a test

        saved = hand_tracker.mp
        hand_tracker.mp = _FakeMp
        try:
            tracker._loop(_FakeCapture(tracker, 80), _NoHands(), WIDTH, HEIGHT)
        finally:
            hand_tracker.mp = saved

        self.assertEqual(tracker.broadcaster.states(), ["capturing", "tracking"])


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class CameraViewTests(unittest.TestCase):
    """The camera loop makes pictures for the page's camera view."""

    def test_no_pictures_while_nobody_is_watching(self):
        tracker = make_tracker()
        tracker._update_view(desk(), [], WIDTH, HEIGHT, now=time.perf_counter())
        self.assertIsNone(tracker.latest_view(timeout=0))

    def test_a_picture_is_a_jpeg_while_someone_is_watching(self):
        tracker = make_tracker()
        tracker.want_view("camera")
        tracker._update_view(desk(), [], WIDTH, HEIGHT, now=time.perf_counter())

        number, jpeg = tracker.latest_view(timeout=0)
        self.assertEqual(number, 1)
        self.assertEqual(jpeg[:2], b"\xff\xd8")          # how every JPEG starts

    def test_pictures_are_limited_to_view_fps(self):
        tracker = make_tracker()
        tracker.want_view()
        start = time.perf_counter()
        for i in range(30):                               # 30 frames in one second
            tracker._update_view(desk(), [], WIDTH, HEIGHT, now=start + i / 30)
        self.assertLessEqual(tracker._view_count, hand_tracker.VIEW_FPS + 1)

    def test_latest_view_waits_for_a_newer_picture(self):
        tracker = make_tracker()
        tracker.want_view()
        tracker._update_view(desk(), [], WIDTH, HEIGHT, now=time.perf_counter())
        self.assertIsNone(tracker.latest_view(after=1, timeout=0.05))

    def test_the_mask_view_works_with_the_desk_screen_open(self):
        tracker = make_tracker()
        clock = Clock(tracker)
        clock.switch_on()
        clock.run(desk(), OBJECT_SETTLE_SECONDS + 3.0)
        clock.run(with_box(desk(), 280, 210), 1.0)

        tracker.want_view("mask")
        tracker._update_view(with_box(desk(), 280, 210), [], WIDTH, HEIGHT,
                             now=time.perf_counter())
        self.assertIsNotNone(tracker.latest_view(timeout=0))


class _Mark:
    def __init__(self, x, y):
        self.x, self.y = x, y


def flat_hand_marks(cx=0.5, cy=0.5, size=0.1):
    """21 landmarks (as fractions of the frame) for a flat hand, fingers up."""
    marks = [_Mark(cx, cy + size)]                                  # wrist
    for j in range(4):
        marks.append(_Mark(cx + 0.4 * size + 0.15 * size * j, cy + 0.6 * size - 0.15 * size * j))
    for offset in (0.3, 0.1, -0.1, -0.3):
        for j in range(4):
            marks.append(_Mark(cx + offset * size, cy - 0.3 * size * j))
    return marks


class HandOutlineTests(unittest.TestCase):

    def test_convex_hull_is_the_corners(self):
        square = [[0, 0], [2, 0], [2, 2], [0, 2], [1, 1], [1, 0]]
        self.assertEqual(sorted(map(tuple, hand_tracker.convex_hull(square))),
                         [(0, 0), (0, 2), (2, 0), (2, 2)])

    def test_the_outline_surrounds_the_hand_with_some_padding(self):
        tracker = make_tracker()
        marks = flat_hand_marks()
        outline = tracker.hand_outline(marks, WIDTH, HEIGHT)
        xs = [p[0] for p in outline]
        ys = [p[1] for p in outline]

        # Every landmark is inside the outline's box, with room to spare.
        self.assertLess(min(xs), min(m.x for m in marks))
        self.assertGreater(max(xs), max(m.x for m in marks))
        self.assertLess(min(ys), min(m.y for m in marks))
        self.assertGreater(max(ys), max(m.y for m in marks))

    def test_the_outline_needs_calibration(self):
        tracker = HandTracker(RecordingBroadcaster())
        with self.assertRaises(ValueError):
            tracker.hand_outline(flat_hand_marks(), WIDTH, HEIGHT)

    def test_the_hand_message_carries_the_outline(self):
        tracker = make_tracker()
        tracker._publish((0.5, 0.5), [[0.4, 0.4], [0.6, 0.4], [0.5, 0.6]])
        message = tracker.broadcaster.events[-1]
        self.assertEqual(message["outline"], [[0.4, 0.4], [0.6, 0.4], [0.5, 0.6]])

    def test_without_an_outline_the_message_is_as_before(self):
        tracker = make_tracker()
        tracker._publish((0.5, 0.5))
        self.assertEqual(tracker.broadcaster.events[-1], {"type": "hand", "x": 0.5, "y": 0.5})


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class RecordingTests(unittest.TestCase):

    def record(self, seconds, with_desk=True):
        import tempfile
        folder = Path(tempfile.mkdtemp()) / "clip"
        tracker = make_tracker()
        clock = Clock(tracker)
        if with_desk:
            clock.switch_on()
            clock.run(desk(), OBJECT_SETTLE_SECONDS + 3.0)
        tracker.start_recording(seconds=0.5, folder=folder)
        start = time.perf_counter()
        for i in range(int(seconds * 30)):
            tracker._record(with_box(desk(), 280, 210), [flat_hand_marks()], WIDTH, HEIGHT,
                            now=start + i / 30)
        return tracker, folder

    def test_a_clip_is_saved_with_frames_hands_and_the_empty_desk(self):
        import json
        tracker, folder = self.record(1.0)
        info = json.loads((folder / "clip.json").read_text())

        self.assertGreater(len(info["frames"]), 3)
        self.assertTrue((folder / info["frames"][0]["file"]).exists())
        self.assertEqual(len(info["frames"][0]["hands"][0]), 21)
        self.assertTrue((folder / "empty_desk.npz").exists())

        states = [e["state"] for e in tracker.broadcaster.of_type("recording")]
        self.assertEqual(states, ["started", "saved"])

    def test_the_empty_desk_can_be_put_back_into_a_detector(self):
        _, folder = self.record(1.0)
        saved = np.load(folder / "empty_desk.npz")
        self.assertEqual(saved["background"].shape, (240, 320, 3))
        self.assertEqual(tuple(saved["frame_size"]), (WIDTH, HEIGHT))

    def test_without_the_desk_screen_there_is_no_empty_desk_but_frames_still_save(self):
        _, folder = self.record(1.0, with_desk=False)
        self.assertFalse((folder / "empty_desk.npz").exists())
        self.assertTrue((folder / "clip.json").exists())

    def test_nothing_is_saved_when_not_recording(self):
        tracker = make_tracker()
        tracker._record(desk(), [], WIDTH, HEIGHT)
        self.assertEqual(tracker.broadcaster.events, [])


class FakeHands:
    """Stands in for the HandTracker the bridge hands to the server."""

    connected = True

    def __init__(self):
        self.calls = []
        self.views = []

    def set_objects(self, on):
        self.calls.append(on)

    def want_view(self, mode="camera"):
        self.views.append(mode)

    def latest_view(self, after=-1, timeout=1.0):
        time.sleep(0.01)
        return after + 1, b"\xff\xd8 a pretend jpeg \xff\xd9"

    def start_recording(self):
        self.calls.append("record")

    def name_object(self, obj_id, name):
        self.calls.append(("name", obj_id, name))


class ObjectsRouteTests(unittest.TestCase):
    """POST /objects on a real HTTP server, as the page sends it."""

    def serve(self, hands):
        server = make_server(0, Broadcaster(), None, hands)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(),
                                 thread.join(timeout=5)))
        return "http://127.0.0.1:%d" % server.server_address[1]

    def post(self, url):
        request = urllib.request.Request(url, method="POST", data=b"")
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status

    def test_on_and_off_reach_the_tracker(self):
        hands = FakeHands()
        url = self.serve(hands)

        self.assertEqual(self.post(url + "/objects?on=1"), 200)
        self.assertEqual(self.post(url + "/objects?on=0"), 200)
        self.assertEqual(hands.calls, [True, False])

    def test_without_a_camera_it_is_503(self):
        url = self.serve(None)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post(url + "/objects?on=1")
        self.assertEqual(caught.exception.code, 503)

    def test_the_camera_view_is_an_mjpeg_stream(self):
        hands = FakeHands()
        url = self.serve(hands)
        with urllib.request.urlopen(url + "/camera.mjpg?view=mask", timeout=5) as response:
            self.assertIn("multipart/x-mixed-replace", response.headers["Content-Type"])
            first = response.read(200)
        self.assertIn(b"--frame", first)
        self.assertIn(b"Content-Type: image/jpeg", first)
        self.assertIn(b"pretend jpeg", first)
        self.assertEqual(hands.views[0], "mask")

    def test_the_camera_view_without_a_camera_is_503(self):
        url = self.serve(None)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(url + "/camera.mjpg", timeout=5)
        self.assertEqual(caught.exception.code, 503)

    def test_record_reaches_the_tracker(self):
        hands = FakeHands()
        url = self.serve(hands)
        self.assertEqual(self.post(url + "/record"), 200)
        self.assertEqual(hands.calls, ["record"])

    def test_record_without_a_camera_is_503(self):
        url = self.serve(None)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post(url + "/record")
        self.assertEqual(caught.exception.code, 503)

    def post_json(self, url, body):
        request = urllib.request.Request(url, method="POST", data=body,
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status

    def test_name_reaches_the_tracker(self):
        hands = FakeHands()
        url = self.serve(hands)
        self.assertEqual(self.post_json(url + "/name", b'{"id": 2, "name": "Mug"}'), 202)
        self.assertEqual(hands.calls, [("name", 2, "Mug")])

    def test_a_bad_name_request_is_400(self):
        url = self.serve(FakeHands())
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post_json(url + "/name", b'{"name": "no id"}')
        self.assertEqual(caught.exception.code, 400)

    def test_name_without_a_camera_is_503(self):
        url = self.serve(None)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post_json(url + "/name", b'{"id": 1, "name": "Mug"}')
        self.assertEqual(caught.exception.code, 503)

    def test_other_posts_are_still_404(self):
        url = self.serve(FakeHands())
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post(url + "/nothing-here")
        self.assertEqual(caught.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
