"""Tests for the object sensor. No camera needed - the frames are painted here.

A "desk" is a plain grey picture and an "object" is a coloured rectangle drawn
on it, which is all background subtraction needs to be put through its paces.
The clock is made up too, so half a second passes instantly.

Run them from the project root:

    python -m pytest tests
"""

import sys
import unittest
from pathlib import Path

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bridge import desk_geometry, object_tracker  # noqa: E402
from bridge.object_tracker import (  # noqa: E402
    APPEAR_SECONDS, VANISH_SECONDS, BackgroundModel, Blob, ObjectDetector,
    ObjectTracker, clean_mask, find_blobs, hand_mask, objects_event)

HAS_CV2 = object_tracker.cv2 is not None
FRAME = (640, 480)
FRAME_TIME = 1 / 30


def desk():
    """An empty grey desk."""
    return np.full((FRAME[1], FRAME[0], 3), 120, dtype=np.uint8)


def carpet():
    """A speckled grey desk, like carpet: the texture is what shadows keep."""
    rng = np.random.default_rng(7)
    grain = rng.integers(70, 170, (FRAME[1], FRAME[0], 1)).astype(np.uint8)
    return np.repeat(cv2.GaussianBlur(grain, (3, 3), 0)[..., None], 3, axis=2)


def shaded(frame, x0, x1, keep=0.6):
    """The same picture with a shadow over columns x0 to x1."""
    frame = frame.astype(np.float32)
    frame[:, x0:x1] *= keep
    return frame.astype(np.uint8)


def with_box(frame, x, y, w=80, h=60, colour=(30, 60, 200)):
    """The same picture with a solid rectangle on it. (x, y) is its top left."""
    frame = frame.copy()
    frame[y:y + h, x:x + w] = colour
    return frame


def blob_at(x, y, size=40, colour=None):
    half = size / 2
    contour = np.array([[x - half, y - half], [x + half, y - half],
                        [x + half, y + half], [x - half, y + half]])
    return Blob((x, y), size * size, contour, colour)


def ready_detector(matrix=None, empty=None):
    """A detector that has already photographed the empty desk."""
    empty = desk() if empty is None else empty
    detector = ObjectDetector(FRAME, matrix)
    detector.recapture()
    for _ in range(detector.background.capture_frames):
        detector.process(empty, now=0.0)
    return detector


def show(detector, frame, seconds, start=0.0, hands=()):
    """Show the detector the same frame for a while. Returns (objects, end time)."""
    objects = []
    now = start
    for _ in range(int(round(seconds / FRAME_TIME))):
        now += FRAME_TIME
        objects = detector.process(frame, hands, now=now)
    return objects, now


# ----------------------------------------------------------------- tracker --

class TrackerTests(unittest.TestCase):
    """The pure logic: made-up blobs, made-up clock, no OpenCV."""

    def settle(self, tracker, blobs, start=0.0, seconds=APPEAR_SECONDS + 0.1):
        now = start
        objects = []
        while now <= start + seconds:
            objects = tracker.update(blobs, now)
            now += FRAME_TIME
        return objects, now

    def test_a_new_blob_is_not_an_object_straight_away(self):
        tracker = ObjectTracker()
        self.assertEqual(tracker.update([blob_at(100, 100)], 0.0), [])
        self.assertEqual(tracker.update([blob_at(100, 100)], 0.1), [])

    def test_a_still_blob_becomes_object_one(self):
        objects, _ = self.settle(ObjectTracker(), [blob_at(100, 100)])

        self.assertEqual(len(objects), 1)
        self.assertEqual(objects[0].id, 1)

    def test_a_blob_that_keeps_moving_never_becomes_an_object(self):
        # A sleeve sweeping across the desk: always there, never still.
        tracker = ObjectTracker()
        for step in range(60):
            objects = tracker.update([blob_at(50 + step * 8, 100)], step * FRAME_TIME)
            self.assertEqual(objects, [])

    def test_a_slid_object_keeps_its_number(self):
        tracker = ObjectTracker()
        _, now = self.settle(tracker, [blob_at(100, 100)])

        for step in range(1, 30):
            now += FRAME_TIME
            objects = tracker.update([blob_at(100 + step * 10, 100)], now)

        self.assertEqual([obj.id for obj in objects], [1])
        self.assertAlmostEqual(objects[0].centre[0], 390)

    def test_two_objects_keep_their_own_numbers(self):
        tracker = ObjectTracker()
        _, now = self.settle(tracker, [blob_at(100, 100), blob_at(400, 300)])

        # Hand the blobs over in the other order: the numbers must not swap.
        objects = tracker.update([blob_at(402, 300), blob_at(101, 100)], now)

        by_id = {obj.id: obj.centre for obj in objects}
        self.assertEqual(by_id[1], (101.0, 100.0))
        self.assertEqual(by_id[2], (402.0, 300.0))

    def test_one_missed_frame_does_not_drop_the_object(self):
        tracker = ObjectTracker()
        _, now = self.settle(tracker, [blob_at(100, 100)])

        self.assertEqual(len(tracker.update([], now + FRAME_TIME)), 1)

    def test_a_removed_object_goes_after_the_wait(self):
        tracker = ObjectTracker()
        _, now = self.settle(tracker, [blob_at(100, 100)])

        tracker.update([], now)
        self.assertEqual(tracker.update([], now + VANISH_SECONDS + 0.1), [])

    def test_an_object_under_a_hand_is_held(self):
        tracker = ObjectTracker()
        _, now = self.settle(tracker, [blob_at(100, 100)])

        hands = np.zeros((FRAME[1], FRAME[0]), dtype=np.uint8)
        hands[60:140, 60:140] = 255
        for _ in range(90):                      # three seconds under the hand
            now += FRAME_TIME
            objects = tracker.update([], now, hands)

        self.assertEqual([obj.id for obj in objects], [1])

    def test_a_hand_somewhere_else_does_not_hold_it(self):
        tracker = ObjectTracker()
        _, now = self.settle(tracker, [blob_at(100, 100)])

        hands = np.zeros((FRAME[1], FRAME[0]), dtype=np.uint8)
        hands[300:400, 400:500] = 255
        tracker.update([], now, hands)

        self.assertEqual(tracker.update([], now + VANISH_SECONDS + 0.1, hands), [])

    def test_a_new_object_gets_a_new_number(self):
        tracker = ObjectTracker()
        _, now = self.settle(tracker, [blob_at(100, 100)])
        tracker.update([], now)
        tracker.update([], now + 2.0)

        objects, _ = self.settle(tracker, [blob_at(100, 100, size=80)], start=now + 3.0)
        self.assertEqual([obj.id for obj in objects], [2])

    def test_picked_up_and_put_down_elsewhere_keeps_its_number(self):
        tracker = ObjectTracker()
        _, now = self.settle(tracker, [blob_at(100, 100, colour=(40, 40, 40))])
        tracker.update([], now)
        tracker.update([], now + 2.0)                 # gone: it was picked up

        objects, _ = self.settle(tracker, [blob_at(400, 300, colour=(45, 42, 38))],
                                 start=now + 4.0)
        self.assertEqual([obj.id for obj in objects], [1])

    def test_a_different_looking_thing_gets_a_new_number(self):
        tracker = ObjectTracker()
        _, now = self.settle(tracker, [blob_at(100, 100, colour=(40, 40, 40))])
        tracker.update([], now)
        tracker.update([], now + 2.0)

        # Same size, but white instead of black.
        objects, _ = self.settle(tracker, [blob_at(400, 300, colour=(230, 230, 230))],
                                 start=now + 4.0)
        self.assertEqual([obj.id for obj in objects], [2])

    def test_an_object_gone_for_a_long_time_is_forgotten(self):
        tracker = ObjectTracker(remember_seconds=5)
        _, now = self.settle(tracker, [blob_at(100, 100)])
        tracker.update([], now)
        tracker.update([], now + 2.0)
        tracker.update([], now + 10.0)

        objects, _ = self.settle(tracker, [blob_at(100, 100)], start=now + 11.0)
        self.assertEqual([obj.id for obj in objects], [2])

    def test_two_lookalikes_do_not_share_a_number(self):
        tracker = ObjectTracker()
        _, now = self.settle(tracker, [blob_at(100, 100)])
        tracker.update([], now)
        tracker.update([], now + 2.0)

        objects, _ = self.settle(tracker, [blob_at(100, 100), blob_at(400, 300)],
                                 start=now + 3.0)
        self.assertEqual(sorted(obj.id for obj in objects), [1, 2])


# ------------------------------------------------------------------- pixels --

@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class BackgroundTests(unittest.TestCase):

    def captured(self, **settings):
        model = BackgroundModel(**settings)
        model.start_capture()
        while not model.feed(desk()):
            pass
        return model

    def test_it_is_not_ready_until_enough_frames_arrive(self):
        model = BackgroundModel(capture_frames=3)
        model.start_capture()

        self.assertFalse(model.feed(desk()))
        self.assertFalse(model.ready)
        self.assertFalse(model.feed(desk()))
        self.assertTrue(model.feed(desk()))
        self.assertTrue(model.ready)

    def test_the_empty_desk_shows_no_difference(self):
        self.assertEqual(int(self.captured().difference(desk()).max()), 0)

    def test_an_object_shows_up_where_it_is(self):
        gap = self.captured().difference(with_box(desk(), 200, 150))

        self.assertGreater(int(gap[180, 240]), 60)     # inside the box
        self.assertEqual(int(gap[400, 500]), 0)        # nowhere near it

    def test_same_brightness_different_colour_still_shows(self):
        # Grey 120 and this red are equally bright in black and white.
        gap = self.captured().difference(
            with_box(desk(), 200, 150, colour=(60, 60, 255)))

        self.assertGreater(int(gap[180, 240]), 50)

    def test_slow_light_changes_are_learnt(self):
        model = self.captured(learn_rate=0.1)
        brighter = np.full_like(desk(), 140)
        everywhere = np.full(brighter.shape[:2], 255, dtype=np.uint8)

        for _ in range(100):
            model.learn(brighter, everywhere)

        self.assertLess(int(model.difference(brighter).max()), 3)

    def test_nothing_is_learnt_where_it_is_not_allowed(self):
        model = self.captured(learn_rate=0.5)
        frame = with_box(desk(), 200, 150)
        nowhere = np.zeros(frame.shape[:2], dtype=np.uint8)

        for _ in range(50):
            model.learn(frame, nowhere)

        self.assertGreater(int(model.difference(frame)[180, 240]), 60)


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class BlobTests(unittest.TestCase):

    def mask_with(self, *boxes):
        mask = np.zeros((FRAME[1], FRAME[0]), dtype=np.uint8)
        for x, y, w, h in boxes:
            mask[y:y + h, x:x + w] = 255
        return mask

    def test_one_box_is_one_blob_at_its_centre(self):
        blobs = find_blobs(self.mask_with((200, 150, 80, 60)))

        self.assertEqual(len(blobs), 1)
        self.assertAlmostEqual(blobs[0].centre[0], 239.5, delta=1)
        self.assertAlmostEqual(blobs[0].centre[1], 179.5, delta=1)

    def test_a_long_thin_strip_is_ignored(self):
        # The edge of a sharp shadow: big enough, but far too thin.
        self.assertEqual(find_blobs(self.mask_with((200, 50, 8, 300))), [])

    def test_blobs_get_their_colour_when_given_the_frame(self):
        frame = with_box(desk(), 200, 150, colour=(30, 60, 200))
        blob = find_blobs(self.mask_with((200, 150, 80, 60)), frame=frame)[0]

        self.assertEqual([round(c) for c in blob.colour], [30, 60, 200])

    def test_small_specks_are_ignored(self):
        self.assertEqual(find_blobs(self.mask_with((200, 150, 10, 10))), [])

    def test_a_blob_touching_the_edge_is_ignored(self):
        # An arm reaching in from the side of the picture.
        self.assertEqual(find_blobs(self.mask_with((0, 200, 300, 60))), [])

    def test_speckle_is_cleaned_out_of_the_mask(self):
        gap = np.zeros((FRAME[1], FRAME[0]), dtype=np.uint8)
        gap[100, 100] = 255
        gap[300:360, 300:380] = 255

        mask = clean_mask(gap)

        self.assertEqual(int(mask[100, 100]), 0)
        self.assertEqual(int(mask[330, 340]), 255)

    def test_a_hand_mask_covers_the_hand_and_a_bit_more(self):
        hand = [(300, 200), (360, 200), (360, 280), (300, 280)]
        mask = hand_mask((FRAME[1], FRAME[0]), [hand], padding=20)

        self.assertEqual(int(mask[240, 330]), 255)     # middle of the hand
        self.assertEqual(int(mask[240, 372]), 255)     # inside the padding
        self.assertEqual(int(mask[240, 420]), 0)       # well clear of it

    def test_no_hands_is_an_empty_mask(self):
        self.assertEqual(int(hand_mask((FRAME[1], FRAME[0]), []).max()), 0)


# ---------------------------------------------------------- the whole thing --

@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class DetectorTests(unittest.TestCase):
    """Painted frames through the real pipeline, start to finish."""

    def test_an_empty_desk_has_no_objects(self):
        objects, _ = show(ready_detector(), desk(), 2.0)
        self.assertEqual(objects, [])

    def test_nothing_is_reported_while_the_desk_is_being_photographed(self):
        detector = ObjectDetector(FRAME)
        detector.recapture()

        self.assertEqual(detector.process(with_box(desk(), 200, 150), now=0.0), [])
        self.assertFalse(detector.ready)

    def test_an_object_appears_within_a_second(self):
        objects, _ = show(ready_detector(), with_box(desk(), 200, 150), 1.0)

        self.assertEqual(len(objects), 1)
        self.assertAlmostEqual(objects[0].centre[0], 240, delta=2)
        self.assertAlmostEqual(objects[0].centre[1], 180, delta=2)

    def test_the_outline_follows_a_slid_object(self):
        detector = ready_detector()
        _, now = show(detector, with_box(desk(), 200, 150), 1.0)

        for step in range(1, 21):
            now += FRAME_TIME
            objects = detector.process(with_box(desk(), 200 + step * 10, 150), now=now)

        self.assertEqual([obj.id for obj in objects], [1])
        self.assertAlmostEqual(objects[0].centre[0], 440, delta=2)

    def test_a_removed_object_disappears(self):
        detector = ready_detector()
        _, now = show(detector, with_box(desk(), 200, 150), 1.0)

        objects, _ = show(detector, desk(), 1.0, start=now)
        self.assertEqual(objects, [])

    def test_a_hand_is_not_an_object(self):
        # A hand-coloured patch in the middle of the desk, with landmarks on it.
        frame = with_box(desk(), 300, 200, w=70, h=90, colour=(150, 170, 220))
        hand = [(300, 200), (370, 200), (370, 290), (300, 290)]

        objects, _ = show(ready_detector(), frame, 2.0, hands=[hand])
        self.assertEqual(objects, [])

    def test_an_arm_from_the_edge_is_not_an_object(self):
        # No landmarks at all - MediaPipe missed it - but it touches the edge.
        frame = with_box(desk(), 0, 200, w=300, h=70, colour=(150, 170, 220))

        objects, _ = show(ready_detector(), frame, 2.0)
        self.assertEqual(objects, [])

    def test_a_hand_passing_over_an_object_does_not_remove_it(self):
        detector = ready_detector()
        mug = with_box(desk(), 200, 150)
        _, now = show(detector, mug, 1.0)

        covered = with_box(mug, 190, 140, w=100, h=80, colour=(150, 170, 220))
        hand = [(190, 140), (290, 140), (290, 220), (190, 220)]
        objects, now = show(detector, covered, 2.0, start=now, hands=[hand])
        self.assertEqual([obj.id for obj in objects], [1])

        objects, _ = show(detector, mug, 0.5, start=now)
        self.assertEqual([obj.id for obj in objects], [1])

    def test_an_object_left_on_the_desk_does_not_fade(self):
        # The background keeps learning; the mug must not be learnt with it.
        objects, _ = show(ready_detector(), with_box(desk(), 200, 150), 10.0)
        self.assertEqual(len(objects), 1)

    def test_the_room_slowly_getting_brighter_makes_no_objects(self):
        detector = ready_detector()
        now = 0.0
        for step in range(600):                   # 20 seconds, +30 brightness
            now += FRAME_TIME
            frame = np.full_like(desk(), 120 + step // 20)
            self.assertEqual(detector.process(frame, now=now), [])

    def test_the_lights_going_out_is_flagged_not_reported(self):
        detector = ready_detector()
        dark = np.full_like(desk(), 20)

        objects, _ = show(detector, dark, 1.0)

        self.assertEqual(objects, [])
        self.assertTrue(detector.flooded)

    def test_photographing_again_clears_everything(self):
        detector = ready_detector()
        mug = with_box(desk(), 200, 150)
        show(detector, mug, 1.0)

        # Recapture with the mug still there: it is now part of the empty desk.
        detector.recapture()
        for _ in range(detector.background.capture_frames):
            detector.process(mug, now=5.0)
        objects, _ = show(detector, mug, 1.0, start=5.0)

        self.assertEqual(objects, [])

    def test_a_shadow_on_the_empty_desk_is_not_an_object(self):
        detector = ready_detector(empty=carpet())

        objects, _ = show(detector, shaded(carpet(), 250, 400), 2.0)
        self.assertEqual(objects, [])

    def test_a_dark_object_on_carpet_survives_a_shadow(self):
        # The bug this guards: a black remote on grey carpet vanished as soon
        # as a shadow fell over it, because shadow and remote are both dark.
        detector = ready_detector(empty=carpet())
        remote = with_box(carpet(), 280, 180, w=50, h=140, colour=(40, 40, 45))
        _, now = show(detector, remote, 1.0)

        objects, _ = show(detector, shaded(remote, 220, 420), 2.0, start=now)
        self.assertEqual([obj.id for obj in objects], [1])

    def test_a_parked_shadow_is_not_learnt_into_the_desk(self):
        # Learning the shadow would leave a "ghost" of its edge behind.
        detector = ready_detector(empty=carpet())
        _, now = show(detector, shaded(carpet(), 250, 400), 6.0)

        objects, _ = show(detector, carpet(), 1.0, start=now)
        self.assertEqual(objects, [])

    def test_things_beside_the_projection_are_ignored(self):
        # Calibrated so the desk is only the middle of the picture.
        matrix = desk_geometry.corners_to_homography(
            [(200, 100), (500, 100), (500, 400), (200, 400)])

        outside, _ = show(ready_detector(matrix), with_box(desk(), 40, 200), 1.0)
        inside, _ = show(ready_detector(matrix), with_box(desk(), 300, 200), 1.0)

        self.assertEqual(outside, [])
        self.assertEqual(len(inside), 1)


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class EventTests(unittest.TestCase):

    def one_object(self):
        objects, _ = show(ready_detector(), with_box(desk(), 280, 210, w=80, h=60), 1.0)
        return objects

    def test_a_still_object_has_zero_speed_in_the_event(self):
        item = objects_event(self.one_object(), FRAME)["objects"][0]
        self.assertEqual((item["vx"], item["vy"]), (0.0, 0.0))

    def test_a_moving_object_has_its_speed_in_desk_units(self):
        obj = self.one_object()[0]
        obj.vx, obj.vy = 320.0, 0.0          # half the picture's width a second
        item = objects_event([obj], FRAME)["objects"][0]
        self.assertAlmostEqual(item["vx"], 0.5, delta=0.01)
        self.assertAlmostEqual(item["vy"], 0.0, delta=0.01)

    def test_no_objects_is_an_empty_list(self):
        self.assertEqual(objects_event([], FRAME),
                         {"type": "objects", "objects": []})

    def test_without_calibration_it_is_a_fraction_of_the_picture(self):
        event = objects_event(self.one_object(), FRAME)
        item = event["objects"][0]

        self.assertEqual(item["id"], 1)
        self.assertAlmostEqual(item["x"], 0.5, delta=0.01)
        self.assertAlmostEqual(item["y"], 0.5, delta=0.01)
        self.assertGreaterEqual(len(item["outline"]), 4)

    def test_with_calibration_it_is_in_desk_coordinates(self):
        # The desk is the left half of the picture, so the picture's middle
        # is the desk's right-hand edge.
        matrix = desk_geometry.corners_to_homography(
            [(0, 0), (320, 0), (320, 480), (0, 480)])
        item = objects_event(self.one_object(), FRAME, matrix)["objects"][0]

        self.assertAlmostEqual(item["x"], 1.0, delta=0.01)
        self.assertAlmostEqual(item["y"], 0.5, delta=0.01)


# --------------------------------------------------------- moving objects --

class VelocityTests(unittest.TestCase):
    """The tracker works out how fast each object is going."""

    def confirmed(self, tracker, x=100, y=100):
        now = 0.0
        while now <= APPEAR_SECONDS + 0.1:
            tracker.update([blob_at(x, y)], now)
            now += FRAME_TIME
        return now

    def test_a_still_object_has_no_speed(self):
        tracker = ObjectTracker()
        self.confirmed(tracker)
        self.assertEqual(tracker.objects()[0].velocity, (0.0, 0.0))

    def test_a_slid_object_has_its_speed(self):
        tracker = ObjectTracker()
        now = self.confirmed(tracker)
        x = 100.0
        for _ in range(15):                 # half a second at 300 pixels a second
            now += FRAME_TIME
            x += 300 * FRAME_TIME
            tracker.update([blob_at(x, 100)], now)

        vx, vy = tracker.objects()[0].velocity
        self.assertAlmostEqual(vx, 300, delta=15)
        self.assertAlmostEqual(vy, 0, delta=1)

    def test_camera_jitter_is_not_movement(self):
        tracker = ObjectTracker()
        now = self.confirmed(tracker)
        for step in range(30):              # wobbling by a pixel, like real noise
            now += FRAME_TIME
            tracker.update([blob_at(100 + (step % 2), 100)], now)
        self.assertEqual(tracker.objects()[0].velocity, (0.0, 0.0))

    def test_an_object_that_stops_loses_its_speed(self):
        tracker = ObjectTracker()
        now = self.confirmed(tracker)
        x = 100.0
        for _ in range(10):
            now += FRAME_TIME
            x += 10
            tracker.update([blob_at(x, 100)], now)
        for _ in range(15):
            now += FRAME_TIME
            tracker.update([blob_at(x, 100)], now)
        self.assertEqual(tracker.objects()[0].velocity, (0.0, 0.0))

    def test_an_object_carried_back_in_is_trusted_quickly_and_keeps_its_number(self):
        # Picked up, gone for a moment, put down while still moving.
        tracker = ObjectTracker()
        now = self.confirmed(tracker)
        tracker.update([], now)
        tracker.update([], now + 1.2)       # gone (VANISH_SECONDS passed)
        now += 1.5

        objects = []
        x = 300.0
        for _ in range(5):                  # moving the whole time
            now += FRAME_TIME
            x += 8
            objects = tracker.update([blob_at(x, 100)], now)

        self.assertEqual([obj.id for obj in objects], [1])

    def test_a_new_moving_thing_still_has_to_sit_still(self):
        tracker = ObjectTracker()
        x = 100.0
        for step in range(30):
            x += 8
            self.assertEqual(tracker.update([blob_at(x, 100)], step * FRAME_TIME), [])


def painted_hand(wrist, toward, size):
    """21 MediaPipe-style landmarks for a flat hand.

    `wrist` is (x, y), `toward` is the direction the fingers point, `size` is
    roughly wrist-to-knuckle in pixels.
    """
    f = np.array(toward, dtype=float)
    f /= np.hypot(*f)
    side = np.array([-f[1], f[0]])
    w = np.array(wrist, dtype=float)

    points = [w]
    thumb_base = w + side * 0.45 * size + f * 0.2 * size
    for j in range(4):                                  # 1-4: thumb
        points.append(thumb_base + (side * 0.25 + f * 0.25) * size * j)
    for offset in (0.35, 0.05, -0.25, -0.5):           # index, middle, ring, pinky
        knuckle = w + f * size + side * offset * size
        for j in range(4):
            points.append(knuckle + f * 0.3 * size * j)
    return [tuple(p) for p in points]


def paint(frame, hand, arm_from_bottom=True, skin=(150, 170, 220)):
    """Paint a hand, and an arm running from its wrist to the bottom edge."""
    frame = frame.copy()
    hull = cv2.convexHull(np.array(hand, dtype=np.int32))
    cv2.fillConvexPoly(frame, hull, skin)
    if arm_from_bottom:
        wrist = (int(hand[0][0]), int(hand[0][1]))
        cv2.line(frame, wrist, (wrist[0], FRAME[1] + 50), skin, 60)
    return frame


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class HeldObjectTests(unittest.TestCase):
    """An object in a hand, with the arm reaching in from the edge."""

    def scene(self, x):
        """A dark box held at its bottom by a hand whose arm comes up from below."""
        frame = with_box(desk(), x, 120, w=110, h=80, colour=(40, 40, 45))
        hand = painted_hand((x + 55, 330), (0, -1), 70)
        return paint(frame, hand), [hand]

    def against_the_arm(self):
        """A dark box pressed against the side of the forearm.

        This is what went wrong on the real desk: the object joins up with
        the arm, the arm runs off the bottom of the picture, and the
        "touches the edge" rule throws the object away with the arm.
        """
        hand = painted_hand((320, 330), (0, -1), 70)
        frame = paint(desk(), hand)                       # arm is x 290 to 350
        frame = with_box(frame, 345, 365, w=90, h=80, colour=(40, 40, 45))
        return frame, [hand]

    def test_the_arm_strip_runs_from_the_wrist_away_from_the_fingers(self):
        hand = painted_hand((320, 300), (0, -1), 70)
        mask = np.zeros((FRAME[1], FRAME[0]), dtype=np.uint8)
        object_tracker.arm_strip(mask, hand)

        self.assertEqual(int(mask[470, 320]), 255)      # down towards the edge
        self.assertEqual(int(mask[150, 320]), 0)        # not out past the fingers
        self.assertEqual(int(mask[300, 100]), 0)        # not off to the side

    def test_no_arm_strip_without_all_21_landmarks(self):
        mask = np.zeros((FRAME[1], FRAME[0]), dtype=np.uint8)
        object_tracker.arm_strip(mask, [(300, 200), (360, 200), (360, 280)])
        self.assertEqual(int(mask.max()), 0)

    def test_a_held_object_is_found(self):
        frame, hands = self.scene(260)
        objects, _ = show(ready_detector(), frame, 1.0, hands=hands)

        self.assertEqual(len(objects), 1)
        self.assertAlmostEqual(objects[0].centre[1], 160, delta=20)

    def test_an_object_touching_the_arm_is_not_thrown_away_with_it(self):
        frame, hands = self.against_the_arm()
        objects, _ = show(ready_detector(), frame, 1.0, hands=hands)

        self.assertEqual(len(objects), 1)
        self.assertGreater(objects[0].centre[0], 370)     # the box, not the arm

    def test_without_the_arm_strip_it_would_be_lost(self):
        # Proves the strip is what does it: the old behaviour, for comparison.
        saved = object_tracker.arm_strip
        object_tracker.arm_strip = lambda mask, points, width=None: None
        try:
            frame, hands = self.against_the_arm()
            objects, _ = show(ready_detector(), frame, 1.0, hands=hands)
        finally:
            object_tracker.arm_strip = saved
        self.assertEqual(objects, [])

    def test_an_object_carried_across_the_desk_keeps_its_number_and_has_a_speed(self):
        detector = ready_detector()
        _, now = show(detector, with_box(desk(), 150, 120, w=110, h=80, colour=(40, 40, 45)), 1.0)

        x = 150
        for _ in range(30):                 # carried right at 4 pixels a frame
            x += 4
            frame, hands = self.scene(x)
            now += FRAME_TIME
            objects = detector.process(frame, hands, now=now)

        self.assertEqual([obj.id for obj in objects], [1])
        vx, _ = objects[0].velocity
        self.assertAlmostEqual(vx, 4 / FRAME_TIME, delta=30)


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class WorkSizeTests(unittest.TestCase):

    def test_a_640_picture_is_worked_on_at_half_size(self):
        detector = ObjectDetector(FRAME)
        self.assertEqual(detector.work_size, (320, 240))

    def test_positions_come_back_in_full_size_pixels(self):
        objects, _ = show(ready_detector(), with_box(desk(), 400, 300), 1.0)
        self.assertAlmostEqual(objects[0].centre[0], 440, delta=2)
        self.assertAlmostEqual(objects[0].centre[1], 330, delta=2)

    def test_full_size_still_works(self):
        detector = ObjectDetector(FRAME, work_width=0)
        self.assertEqual(detector.work_size, FRAME)
        detector.recapture()
        for _ in range(detector.background.capture_frames):
            detector.process(desk(), now=0.0)
        objects, _ = show(detector, with_box(desk(), 200, 150), 1.0)
        self.assertEqual(len(objects), 1)


# --------------------------------------------------------- carried objects --

class CarryTests(unittest.TestCase):
    """An object hidden in a hand goes wherever the hand goes."""

    def confirmed(self, tracker):
        now = 0.0
        while now <= APPEAR_SECONDS + 0.1:
            tracker.update([blob_at(100, 100, colour=(230, 230, 230))], now)
            now += FRAME_TIME
        return now

    def covering(self, x, y):
        hands = np.zeros((FRAME[1], FRAME[0]), dtype=np.uint8)
        hands[max(0, y - 60):y + 60, max(0, x - 60):x + 60] = 255
        return hands

    def test_a_hidden_object_moves_with_the_hand(self):
        tracker = ObjectTracker()
        now = self.confirmed(tracker)
        x = 100
        for _ in range(20):                    # the hand carries it right
            now += FRAME_TIME
            x += 10
            objects = tracker.update([], now, self.covering(x, 100),
                                     hand_motion=(10, 0, FRAME_TIME))

        self.assertEqual([obj.id for obj in objects], [1])
        self.assertAlmostEqual(objects[0].centre[0], 300, delta=1)
        self.assertTrue(objects[0].carried)
        self.assertTrue(objects[0].hidden)
        self.assertAlmostEqual(objects[0].velocity[0], 10 / FRAME_TIME, delta=1)

    def test_put_down_somewhere_else_it_keeps_its_number(self):
        tracker = ObjectTracker()
        now = self.confirmed(tracker)
        x = 100
        for _ in range(10):
            now += FRAME_TIME
            x += 10
            tracker.update([], now, self.covering(x, 100), hand_motion=(10, 0, FRAME_TIME))

        # The hand lets go further on than the hand's own movement says.
        now += FRAME_TIME
        objects = tracker.update([blob_at(330, 160, colour=(225, 228, 230))], now,
                                 self.covering(x, 100))
        self.assertEqual([obj.id for obj in objects], [1])
        self.assertEqual(objects[0].centre, (330.0, 160.0))
        self.assertFalse(objects[0].carried)
        self.assertFalse(objects[0].hidden)
        self.assertEqual(objects[0].velocity, (0.0, 0.0))

    def test_something_different_turning_up_is_not_mistaken_for_it(self):
        tracker = ObjectTracker()
        now = self.confirmed(tracker)
        now += FRAME_TIME
        tracker.update([], now, self.covering(100, 100), hand_motion=(0, 0, FRAME_TIME))
        now += FRAME_TIME
        tracker.update([blob_at(400, 300, size=90, colour=(30, 30, 30))], now,
                       self.covering(100, 100))
        self.assertEqual([obj.id for obj in tracker.objects()], [1])
        self.assertTrue(tracker.objects()[0].carried)


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class CarriedInHandTests(unittest.TestCase):
    """Painted frames: a small white block picked up right into the hand."""

    def hand_over(self, frame, x):
        hand = painted_hand((x, 300), (0, -1), 70)
        return paint(frame, hand, arm_from_bottom=True), [hand]

    def test_a_block_hidden_in_the_hand_is_carried_and_put_down_again(self):
        detector = ready_detector()
        block = with_box(desk(), 300, 200, w=40, h=40, colour=(235, 235, 235))
        objects, now = show(detector, block, 1.0)
        self.assertEqual([obj.id for obj in objects], [1])

        # The hand closes over the block (the block is gone from view) and
        # moves right 3 pixels a frame for a second.
        x = 320
        for _ in range(30):
            frame, hands = self.hand_over(desk(), x)
            now += FRAME_TIME
            objects = detector.process(frame, hands, now=now)
            x += 3
        self.assertEqual([obj.id for obj in objects], [1])
        self.assertGreater(objects[0].centre[0], 380)        # it went with the hand
        self.assertTrue(objects[0].hidden)
        self.assertEqual(objects_event(objects, FRAME)["objects"], [])   # nothing shown

        # Put down further along, the hand gone.
        objects, _ = show(detector, with_box(desk(), 450, 210, w=40, h=40, colour=(235, 235, 235)),
                          0.3, start=now)
        self.assertEqual([obj.id for obj in objects], [1])
        self.assertAlmostEqual(objects[0].centre[0], 470, delta=3)


# ------------------------------------------------- the webcam's adjustments --

@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class ExposureTests(unittest.TestCase):
    """The C270 re-chooses its exposure and colour balance all by itself."""

    def brighter(self, frame, gains):
        return np.clip(frame.astype(np.float32) * np.array(gains), 0, 255).astype(np.uint8)

    def test_the_whole_picture_brightening_is_not_everything_changed(self):
        detector = ready_detector(empty=carpet())
        frame = self.brighter(with_box(carpet(), 280, 180, w=60, h=120, colour=(40, 40, 45)),
                              (1.35, 1.35, 1.35))
        objects, _ = show(detector, frame, 1.0)

        self.assertFalse(detector.flooded)
        self.assertEqual(len(objects), 1)

    def test_the_camera_change_is_measured(self):
        detector = ready_detector(empty=carpet())
        detector.process(self.brighter(carpet(), (1.3, 1.3, 1.3)), now=0.1)
        for gain in detector.background.gain:
            self.assertAlmostEqual(gain, 1.3, delta=0.05)

    def test_a_colour_balance_shift_is_not_everything_changed(self):
        detector = ready_detector(empty=carpet())
        objects, _ = show(detector, self.brighter(carpet(), (1.2, 1.0, 0.85)), 1.0)
        self.assertFalse(detector.flooded)
        self.assertEqual(objects, [])

    def test_without_the_correction_it_was_everything_changed(self):
        # What used to happen, for comparison.
        saved = object_tracker.EXPOSURE_COMPENSATION
        object_tracker.EXPOSURE_COMPENSATION = False
        try:
            detector = ready_detector(empty=carpet())
            show(detector, self.brighter(carpet(), (1.35, 1.35, 1.35)), 0.5)
        finally:
            object_tracker.EXPOSURE_COMPENSATION = saved
        self.assertTrue(detector.flooded)


# ------------------------------------------- lessons from the real C270 clip --

def noisy(frame, sigma, seed, blob=3):
    """Webcam-like noise: in blotches a few pixels across, not single pixels,
    so - like the real thing - it survives the picture being shrunk."""
    rng = np.random.default_rng(seed)
    height, width = frame.shape[:2]
    grain = rng.normal(0, sigma, (height // blob, width // blob, 3)).astype(np.float32)
    grain = cv2.resize(grain, (width, height), interpolation=cv2.INTER_LINEAR)
    return np.clip(frame.astype(np.float32) + grain, 0, 255).astype(np.uint8)


def averaged_detector(sigma=8):
    """A detector whose empty-desk photo is an average of noisy frames - like
    the real one, which is why a live frame always looks grainier than it."""
    detector = ObjectDetector(FRAME)
    detector.recapture()
    for i in range(detector.background.capture_frames):
        detector.process(noisy(carpet(), sigma, i), now=0.0)
    return detector


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class GrainTests(unittest.TestCase):
    """On carpet, the camera turning its gain up (when a hand comes in and it
    darkens itself) made most of the desk look "changed"."""

    def darker_and_noisier(self, seed):
        # 18% darker and three times noisier: the real clip's grain went up
        # by about 1.55 times when the hand came in; this makes about 1.6.
        return noisy((carpet().astype(np.float32) * 0.82).astype(np.uint8), 24, seed)

    def test_a_grainier_darker_picture_is_not_a_changed_desk(self):
        detector = averaged_detector()
        for i in range(10):
            detector.process(self.darker_and_noisier(100 + i), now=i * FRAME_TIME)
        self.assertLess(detector.changed_fraction, 0.03)
        self.assertGreater(detector.background.texture_gain, 1.4)

    def test_without_the_correction_it_was_a_mess(self):
        saved = object_tracker.TEXTURE_COMPENSATION
        object_tracker.TEXTURE_COMPENSATION = False
        try:
            detector = averaged_detector()
            for i in range(10):
                detector.process(self.darker_and_noisier(100 + i), now=i * FRAME_TIME)
        finally:
            object_tracker.TEXTURE_COMPENSATION = saved
        self.assertGreater(detector.changed_fraction, 0.15)

    def test_a_dark_object_is_still_found_in_the_noise(self):
        detector = averaged_detector()
        frame = with_box(carpet(), 280, 180, w=60, h=120, colour=(40, 40, 45))
        objects = []
        for i in range(30):
            objects = detector.process(noisy(frame, 24, 200 + i), now=i * FRAME_TIME)
        self.assertEqual(len(objects), 1)


class PartlyHiddenTests(unittest.TestCase):
    """Fingers over part of an object: show the part that can be seen, where
    it is - not a guess at the whole outline, which drifted (the real C270
    showed the shape in a different place from the bit peeking out)."""

    def setUp(self):
        self.tracker = ObjectTracker()
        self.now = 0.0
        while self.now <= APPEAR_SECONDS + 0.1:          # seen whole, no hand near
            self.tracker.update([blob_at(100, 100, size=40)], self.now)
            self.now += FRAME_TIME
        self.hand = np.zeros((FRAME[1], FRAME[0]), dtype=np.uint8)
        self.hand[60:140, 95:200] = 255                   # fingers over its right half

    def sliver(self, x):
        """The left edge still showing: a quarter of the object's size."""
        return blob_at(x, 100, size=20)

    def test_the_visible_part_is_what_is_shown(self):
        self.now += FRAME_TIME
        objects = self.tracker.update([self.sliver(90)], self.now, self.hand)
        self.assertEqual(objects[0].centre, (90.0, 100.0))
        self.assertEqual(len(objects[0].contour), 4)            # the sliver's outline
        self.assertAlmostEqual(objects[0].contour[:, 0].max(), 100)
        self.assertTrue(objects[0].carried)
        self.assertFalse(objects[0].hidden)

    def test_its_size_on_record_stays_the_whole_size(self):
        # So it is still recognised by its looks when put down whole.
        self.now += FRAME_TIME
        objects = self.tracker.update([self.sliver(90)], self.now, self.hand)
        self.assertEqual(objects[0].area, 1600)

    def test_it_follows_the_visible_part(self):
        x = 90
        for _ in range(5):
            self.now += FRAME_TIME
            x += 4
            objects = self.tracker.update([self.sliver(x)], self.now, self.hand)
        self.assertEqual(objects[0].centre, (110.0, 100.0))
        self.assertGreater(objects[0].vx, 0)

    def test_with_no_hand_near_a_smaller_blob_is_just_smaller(self):
        self.now += FRAME_TIME
        objects = self.tracker.update([self.sliver(90)], self.now, None)
        self.assertEqual(objects[0].area, 400)

    def test_completely_hidden_it_is_not_shown_but_not_forgotten(self):
        self.now += FRAME_TIME
        objects = self.tracker.update([], self.now, self.hand)
        self.assertEqual([obj.id for obj in objects], [1])
        self.assertTrue(objects[0].hidden)
        event = objects_event(objects, FRAME)
        self.assertEqual(event["objects"], [])

    def test_a_scrap_too_small_to_be_an_object_still_shows_the_held_one(self):
        self.now += FRAME_TIME
        scrap = blob_at(92, 100, size=12)                   # 144 pixels: below MIN_AREA
        objects = self.tracker.update([], self.now, self.hand, scraps=[scrap])
        self.assertFalse(objects[0].hidden)
        self.assertEqual(objects[0].centre, (92.0, 100.0))
        self.assertEqual(self.tracker.used_scraps, [scrap])

    def test_scraps_never_become_new_objects(self):
        tracker = ObjectTracker()
        hand = np.full((FRAME[1], FRAME[0]), 255, dtype=np.uint8)
        for step in range(30):
            objects = tracker.update([], step * FRAME_TIME, hand,
                                     scraps=[blob_at(300, 300, size=12)])
        self.assertEqual(objects, [])


@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class PalmMotionTests(unittest.TestCase):

    def test_curling_fingers_do_not_count_as_the_hand_moving(self):
        detector = ObjectDetector(FRAME)
        open_hand = painted_hand((320, 300), (0, -1), 70)
        curled = list(open_hand)
        for i in (8, 12, 16, 20, 7, 11, 15, 19):          # fingertips pull in
            curled[i] = (curled[i][0], curled[i][1] + 40)
        detector._hand_motion([open_hand], 0.0)
        dx, dy, _ = detector._hand_motion([curled], FRAME_TIME)
        self.assertAlmostEqual(dx, 0, delta=0.01)
        self.assertAlmostEqual(dy, 0, delta=0.01)


# ---------------------------------------------------------- the camera view --

@unittest.skipUnless(HAS_CV2, "needs OpenCV")
class CameraViewTests(unittest.TestCase):

    def test_a_blob_touching_the_edge_is_shown_with_its_reason(self):
        detector = ready_detector()
        show(detector, with_box(desk(), 0, 200, w=200, h=80), 0.5)
        reasons = [reason for _, reason in detector.rejects]
        self.assertIn("touches the edge", reasons)

    def test_a_blob_beside_the_projection_is_shown_as_off_the_desk(self):
        matrix = desk_geometry.corners_to_homography(
            [(200, 100), (500, 100), (500, 400), (200, 400)])
        detector = ready_detector(matrix)
        show(detector, with_box(desk(), 40, 200), 0.5)
        self.assertIn("off the desk", [reason for _, reason in detector.rejects])

    def test_rejects_are_in_full_size_pixels(self):
        detector = ready_detector()
        show(detector, with_box(desk(), 0, 200, w=200, h=80), 0.5)
        outline = detector.rejects[0][0]
        self.assertGreater(outline[:, 0].max(), 180)     # not half-size (100)

    def test_the_picture_is_the_camera_size_in_both_views(self):
        detector = ready_detector()
        frame = with_box(desk(), 200, 150)
        objects, _ = show(detector, frame, 1.0)
        for view in ("camera", "mask"):
            picture = object_tracker.debug_picture(frame, detector, objects, [], view)
            self.assertEqual(picture.shape, (FRAME[1], FRAME[0], 3))

    def test_the_mask_view_is_white_where_the_object_is(self):
        detector = ready_detector()
        frame = with_box(desk(), 200, 150)
        objects, _ = show(detector, frame, 1.0)
        picture = object_tracker.debug_picture(frame, detector, objects, [], "mask")
        self.assertEqual(list(picture[195, 215]), [255, 255, 255])   # inside, away from the dot
        self.assertEqual(list(picture[400, 500]), [0, 0, 0])

    def test_without_a_detector_it_is_just_the_camera(self):
        frame = with_box(desk(), 200, 150)
        picture = object_tracker.debug_picture(frame, None, [], [], "mask")
        self.assertEqual(list(picture[300, 300]), list(frame[300, 300]))

    def test_the_status_line_says_when_everything_changed(self):
        detector = ready_detector()
        show(detector, np.full_like(desk(), 15), 0.5)
        line = object_tracker._status_line(detector, [], None)
        self.assertIn("EVERYTHING CHANGED", line)

    def test_the_status_line_shows_the_light_correction(self):
        detector = ready_detector()
        objects, _ = show(detector, with_box(desk(), 200, 150), 1.0)
        line = object_tracker._status_line(detector, objects, "tracking")
        self.assertIn("1 object", line)
        self.assertIn("light x1.00", line)


if __name__ == "__main__":
    unittest.main()
