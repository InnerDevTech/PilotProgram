"""Tests for a camera that moves: bridge/desk_marks.py, and the hand tracker's
--moving-camera mode that uses it.

No camera, no projector. A "desk" is painted (a carpet-like texture, maybe an
object), the page's corner marks are painted onto it the way the projector
would, and a "camera" looks at it from wherever the test puts it - turned,
shifted, tilted, moving from frame to frame.

    python -m pytest tests
"""

import math
import re
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bridge import desk_marks, object_tracker  # noqa: E402
from bridge.hand_tracker import OBJECT_SETTLE_SECONDS, HandTracker  # noqa: E402

cv2 = object_tracker.cv2
HAS_CV2 = cv2 is not None

DESK_W, DESK_H = 1280, 720            # the projection, in projector pixels
ASPECT = DESK_W / DESK_H
CAM_W, CAM_H = 640, 480
STEP = 1 / 30


def carpet(seed=3):
    rng = np.random.default_rng(seed)
    image = rng.normal(70, 12, (DESK_H, DESK_W, 3)).clip(0, 255).astype(np.uint8)
    return cv2.GaussianBlur(image, (3, 3), 0)


def paint_marks(image):
    """The page's desk marks, as drawDeskMarks() draws them."""
    image = image.copy()
    for name, (x, y) in desk_marks.layout(ASPECT).items():
        radius = desk_marks.DOT_RADIUS if len(name) == 2 else desk_marks.SATELLITE_RADIUS
        cv2.circle(image, (int(round(x * DESK_W)), int(round(y * DESK_H))),
                   int(round(radius * DESK_H)), (250, 250, 250), -1, cv2.LINE_AA)
    return image


def paint_box(image, x, y, w=110, h=80, colour=(40, 50, 170)):
    image = image.copy()
    cv2.rectangle(image, (x, y), (x + w, y + h), colour, -1)
    return image


def camera_matrix(angle=0.0, shift=(0.0, 0.0), zoom=1.0, tilt=0.0):
    """Projector pixels -> camera pixels for a camera turned by `angle` degrees."""
    a = math.radians(angle)
    c, s = abs(math.cos(a)), abs(math.sin(a))
    fit = min(CAM_W / (DESK_W * c + DESK_H * s), CAM_H / (DESK_W * s + DESK_H * c))
    scale = fit * 0.9 * zoom
    centre = np.array([[1, 0, -DESK_W / 2], [0, 1, -DESK_H / 2], [0, 0, 1]], float)
    turn = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    size = np.diag([scale, scale, 1.0])
    lean = np.array([[1, 0, 0], [0, 1, 0], [tilt, 0, 1]], float)
    place = np.array([[1, 0, CAM_W / 2 + shift[0]], [0, 1, CAM_H / 2 + shift[1]], [0, 0, 1]])
    return place @ lean @ turn @ size @ centre


def look(desk_image, matrix, seed=0):
    """What the camera sees: the desk warped, softened and a little noisy."""
    frame = cv2.warpPerspective(desk_image, matrix, (CAM_W, CAM_H), borderValue=(25, 25, 25))
    frame = cv2.GaussianBlur(frame, (3, 3), 0.8)
    noise = np.random.default_rng(seed).normal(0, 3, frame.shape)
    return (frame.astype(np.float32) + noise).clip(0, 255).astype(np.uint8)


def to_desk(matrix, pixel):
    x, y, w = matrix @ np.array([pixel[0], pixel[1], 1.0])
    return x / w, y / w


class LayoutTests(unittest.TestCase):

    def test_the_page_draws_the_same_layout(self):
        page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        block = re.search(r"var DESK_MARKS = \{(.*?)\};", page, re.S).group(1)
        values = {k: float(v) for k, v in re.findall(r"(\w+):\s*([\d.]+)", block)}
        self.assertEqual(values["inset"], desk_marks.INSET)
        self.assertEqual(values["dot"], desk_marks.DOT_RADIUS)
        self.assertEqual(values["satellite"], desk_marks.SATELLITE_RADIUS)
        self.assertEqual(values["gap"], desk_marks.SATELLITE_GAP)

    def test_marks_sit_inside_the_desk(self):
        for x, y in desk_marks.layout(ASPECT).values():
            self.assertTrue(0 < x < 1 and 0 < y < 1)


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class FindingTests(unittest.TestCase):

    def check_view(self, **view):
        matrix = camera_matrix(**view)
        frame = look(paint_marks(carpet()), matrix)
        found = desk_marks.match_marks(desk_marks.find_dots(frame), ASPECT)
        self.assertIsNotNone(found, f"marks not found for {view}")
        homography = desk_marks.homography_from_marks(found, ASPECT)
        # A spot on the desk goes camera -> desk back to where it started.
        for spot in ((0.3, 0.4), (0.8, 0.7), (0.5, 0.5)):
            pixel = to_desk(matrix, (spot[0] * DESK_W, spot[1] * DESK_H))
            back = to_desk(homography, pixel)
            self.assertAlmostEqual(back[0], spot[0], delta=0.005)
            self.assertAlmostEqual(back[1], spot[1], delta=0.005)

    def test_straight_on(self):
        self.check_view()

    def test_turned_a_little(self):
        self.check_view(angle=20)

    def test_turned_sideways(self):
        self.check_view(angle=90)

    def test_upside_down(self):
        self.check_view(angle=180)

    def test_seen_at_a_slant(self):
        self.check_view(angle=-35, tilt=0.0004)

    def test_further_away(self):
        self.check_view(angle=60, zoom=0.75)

    def test_many_views(self):
        rng = np.random.default_rng(11)
        misses = 0
        for _ in range(40):
            view = dict(angle=rng.uniform(-180, 180), zoom=rng.uniform(0.85, 1.05),
                        shift=(rng.uniform(-10, 10), rng.uniform(-10, 10)),
                        tilt=rng.uniform(-0.0004, 0.0004))
            frame = look(paint_marks(carpet()), camera_matrix(**view))
            if desk_marks.match_marks(desk_marks.find_dots(frame), ASPECT) is None:
                misses += 1
        self.assertLessEqual(misses, 2)

    def test_no_marks_no_answer(self):
        frame = look(carpet(), camera_matrix())
        self.assertIsNone(desk_marks.match_marks(desk_marks.find_dots(frame), ASPECT))

    def test_other_bright_spots_do_not_fool_it(self):
        desk = paint_marks(carpet())
        for x, y in ((300, 300), (700, 200), (900, 500), (640, 360)):
            cv2.circle(desk, (x, y), 15, (245, 245, 245), -1)      # balls, reflections
        matrix = camera_matrix(angle=30)
        found = desk_marks.match_marks(desk_marks.find_dots(look(desk, matrix)), ASPECT)
        homography = desk_marks.homography_from_marks(found, ASPECT)
        back = to_desk(homography, to_desk(matrix, (640, 360)))
        self.assertAlmostEqual(back[0], 0.5, delta=0.005)

    def test_a_hidden_corner_is_ridden_out_then_given_up(self):
        tracker = desk_marks.MarkTracker(ASPECT)
        matrix = camera_matrix(angle=10)
        tracker.update(look(paint_marks(carpet()), matrix), now=0.0)
        self.assertIsNotNone(tracker.matrix)

        covered = paint_marks(carpet())
        cv2.rectangle(covered, (0, 0), (200, 150), (90, 80, 70), -1)   # a hand over TL
        frame = look(covered, matrix)
        self.assertIsNotNone(tracker.update(frame, now=0.2))
        self.assertIsNone(tracker.update(frame, now=0.2 + desk_marks.HOLD_SECONDS + 0.1))
        self.assertTrue(tracker.lost)


class _Mark:
    def __init__(self, x, y):
        self.x, self.y = x, y


def flat_hand(cx, cy):
    """21 MediaPipe-like landmarks as fractions of the CAMERA frame."""
    marks = [_Mark((cx + dx) / CAM_W, (cy + dy) / CAM_H)
             for dx, dy in [(0, 40)] + [(-30 + 15 * (i % 5), -10 - 8 * (i // 5)) for i in range(20)]]
    return marks


class Recorder:
    def __init__(self):
        self.events = []

    def send(self, event):
        self.events.append(event)

    def of_type(self, kind):
        return [e for e in self.events if e.get("type") == kind]


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class MovingCameraTests(unittest.TestCase):
    """The hand tracker with --moving-camera, frame by frame."""

    def setUp(self):
        self.tracker = HandTracker(Recorder(), names_path=None, moving_camera=True)
        self.tracker.set_aspect(ASPECT)
        self.now = 1000.0
        self.desk = paint_marks(carpet())

    def frame(self, desk, view, draw_outlines=False, balls=()):
        """One frame through the tracker, as the camera loop does it."""
        if draw_outlines and self.tracker._last_objects:
            # The projector draws the outlines the page was sent, on the desk.
            desk = desk.copy()
            for item in self.tracker._last_objects["objects"]:
                outline = np.int32([[x * DESK_W, y * DESK_H] for x, y in item["outline"]])
                cv2.polylines(desk, [outline], True, (60, 200, 90), 6)
        if balls:
            desk = desk.copy()
            for x, y, r in balls:
                cv2.circle(desk, (int(x * DESK_W), int(y * DESK_H)), int(r * DESK_H), (230, 120, 240), -1)
            self.tracker.set_drawn(balls)
        self.now += STEP
        picture = look(desk, camera_matrix(**view), seed=int(self.now * 30) % 1000)
        self.tracker._find_marks(picture, self.now)
        self.tracker._track_objects(picture, [], CAM_W, CAM_H, now=self.now)

    def play(self, desk, seconds, view=None, **kw):
        for _ in range(int(round(seconds / STEP))):
            self.frame(desk, view or {}, **kw)

    def ready(self, view=None):
        self.tracker.set_objects(True)
        self.tracker._recapture_at = self.now + OBJECT_SETTLE_SECONDS
        self.play(self.desk, OBJECT_SETTLE_SECONDS + 3.0, view)

    def objects(self):
        sent = self.tracker.broadcaster.of_type("objects")
        return sent[-1]["objects"] if sent else []

    def test_status_asks_the_page_for_marks(self):
        self.assertTrue(self.tracker.status_event()["marks"])

    def test_the_page_hears_when_the_marks_are_found(self):
        self.frame(self.desk, {})
        self.assertEqual(self.tracker.broadcaster.of_type("marks")[-1], {"type": "marks", "found": True})

    def test_the_hand_dot_follows_the_moving_camera(self):
        # The same spot on the desk, seen from two camera positions.
        for view in (dict(angle=0), dict(angle=50, shift=(15, -10))):
            matrix = camera_matrix(**view)
            self.tracker._find_marks(look(self.desk, matrix), self.now)
            px, py = to_desk(matrix, (0.3 * DESK_W, 0.6 * DESK_H))
            palm = [_Mark(px / CAM_W, py / CAM_H)] * 21
            x, y = self.tracker.frame_to_desk(palm, CAM_W, CAM_H)
            self.assertAlmostEqual(x, 0.3, delta=0.005)
            self.assertAlmostEqual(y, 0.6, delta=0.005)

    def test_without_marks_there_is_no_tracking(self):
        self.tracker.set_objects(True)
        self.tracker._recapture_at = self.now
        self.play(carpet(), 1.0)
        self.assertEqual(self.tracker._objects_state, "no_marks")

    def test_an_object_is_found_in_desk_coordinates(self):
        self.ready()
        self.play(paint_box(self.desk, 585, 320), 1.5)        # middle at (640, 360)
        item = self.objects()[0]
        self.assertAlmostEqual(item["x"], 0.5, delta=0.01)
        self.assertAlmostEqual(item["y"], 0.5, delta=0.01)

    def test_the_object_stays_put_while_the_camera_moves(self):
        self.ready()
        mug = paint_box(self.desk, 585, 320)
        self.play(mug, 1.5)
        first = self.objects()[0]

        # The arm swings round by 40 degrees and shifts over two seconds.
        for step in range(60):
            self.frame(mug, dict(angle=step * 40 / 60, shift=(step * 0.3, -step * 0.2)))
        last = self.objects()
        self.assertEqual(len(last), 1)
        self.assertEqual(last[0]["id"], first["id"])
        self.assertAlmostEqual(last[0]["x"], 0.5, delta=0.015)
        self.assertAlmostEqual(last[0]["y"], 0.5, delta=0.015)

    def test_the_empty_desk_photo_works_from_a_new_angle(self):
        # Photographed from one place, used from another: still nothing there.
        self.ready(dict(angle=0))
        self.play(self.desk, 2.0, dict(angle=70, zoom=0.9))
        self.assertEqual(self.objects(), [])
        self.assertNotEqual(self.tracker._objects_state, "flooded")

    def test_projected_outlines_do_not_grow_the_object(self):
        self.ready()
        mug = paint_box(self.desk, 585, 320)
        self.play(mug, 1.5, draw_outlines=True)
        area_before = cv2.contourArea(np.float32(self.objects()[0]["outline"]))
        self.play(mug, 3.0, draw_outlines=True)
        after = self.objects()
        self.assertEqual(len(after), 1)
        area_after = cv2.contourArea(np.float32(after[0]["outline"]))
        self.assertLess(area_after, area_before * 1.15)

    def test_a_projected_ball_is_not_an_object(self):
        self.ready()
        self.play(self.desk, 2.0, balls=[(0.3, 0.6, 0.025)])
        self.assertEqual(self.objects(), [])

    def test_a_clip_from_a_moving_camera_replays(self):
        import json
        import tempfile
        from bridge import replay_clip
        self.ready()
        folder = Path(tempfile.mkdtemp()) / "clip"
        self.tracker.start_recording(seconds=1.0, folder=folder)
        self.tracker._record_until = self.now + 1.0      # on the test's clock
        mug = paint_box(self.desk, 585, 320)
        for step in range(45):
            view = dict(angle=step * 0.5)
            self.now += STEP
            picture = look(mug, camera_matrix(**view), seed=step)
            self.tracker._find_marks(picture, self.now)
            self.tracker._track_objects(picture, [], CAM_W, CAM_H, now=self.now)
            self.tracker._record(picture, [], CAM_W, CAM_H, now=self.now)

        info = json.loads((folder / "clip.json").read_text())
        self.assertTrue(info["moving_camera"])
        self.assertIsNotNone(info["frames"][0]["desk_matrix"])
        self.assertEqual(replay_clip.main([str(folder), "--print"]), 0)


if __name__ == "__main__":
    unittest.main()
