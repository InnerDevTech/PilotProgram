"""Find the things sitting on the desk, with no markers stuck to them.

This is the Sprint 3 object sensor. The original plan put a printed marker on
every object; this does it by background subtraction instead, so anything you
put down is found - a mug, a phone, a roll of tape - and it gets its real
outline, not a ring.

What happens to one frame, in order:

    webcam frame  ->  compare it with a picture of the EMPTY desk
                  ->  whatever is different is "foreground"
                  ->  cut the hand out (MediaPipe already knows where it is)
                  ->  each blob that is left is a possible object
                  ->  a blob that sits still for half a second becomes a real
                      object with a number, and keeps that number as it moves

Run it on its own, camera only - no bridge, no projector:

    python bridge/object_tracker.py --preview      # camera window with outlines
    python bridge/object_tracker.py --print        # just print what comes and goes

It photographs the empty desk when it starts, so start it with the desk clear.
Press c in the preview window to photograph the empty desk again.

The bridge runs it inside the hand tracker's camera loop (hand_tracker.py),
only while the page shows the Desk screen, and sends objects_event() to the
page the same way the hand dot travels. Names come from object_names.py.
"""

import argparse
import math
import sys
import time
from pathlib import Path

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

if __package__:
    from bridge import camera, desk_geometry
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from bridge import camera, desk_geometry


# ---------------------------------------------------------------- settings --

# Every distance below is in camera pixels for a 640-pixel-wide picture.
# ObjectDetector scales them if the camera runs at another size.
REFERENCE_WIDTH = 640

# Objects are looked for in a smaller copy of each frame, this many pixels
# wide. Objects are big, so little is lost, and it is about four times
# quicker - quick enough to keep up with a mug being slid. 0 = full size.
WORK_WIDTH = 320

# How different a pixel has to be from the empty desk (0 to 255) to count.
# Too low and shadows become objects; too high and a pale object on a pale
# desk is missed. This is the first knob to turn.
DIFF_THRESHOLD = 28

# SHADOWS. A shadow is not an object, but it does change the picture. What
# gives a shadow away is that it only DIMS the desk: every pixel gets darker
# by about the same fraction, the colour stays the same, and the grain of the
# surface (carpet speckle, wood, scratches) is all still there underneath.
# An object replaces the surface with something else.
#
# So a changed pixel is forgiven as "just the light" when all three hold:
#   * its brightness is between SHADOW_DARKEST and HIGHLIGHT_BRIGHTEST times
#     what the empty desk was (0.45 = a shadow may take away up to 55%),
#   * its colour mix has moved by less than COLOUR_TOLERANCE, and
#   * its texture has changed by less than TEXTURE_TOLERANCE.
# The same test forgives the webcam's auto-exposure nudging the whole picture
# a little brighter or darker when a hand comes into view.
SHADOW_DARKEST = 0.45
HIGHLIGHT_BRIGHTEST = 1.25
COLOUR_TOLERANCE = 0.035
TEXTURE_TOLERANCE = 0.05

# THE WEBCAM'S OWN ADJUSTMENTS. The C270 keeps re-choosing its exposure and
# colour balance: an arm or a dark object comes into view and the whole
# picture brightens by a third. Compared with the empty-desk photo, that is
# "everything changed". So before comparing, the whole frame is scaled back:
# the typical (median) change across the picture is the camera's doing,
# since objects and hands never cover most of it. Up to MAX_EXPOSURE_GAIN
# times brighter or darker is undone. Set EXPOSURE_COMPENSATION = False to
# see what it was like without.
EXPOSURE_COMPENSATION = True
MAX_EXPOSURE_GAIN = 2.0

# The same goes for the GRAIN of the surface. Every live frame is grainier
# than the empty-desk photo - that photo averages 30 frames, which smooths
# the camera's noise away - and when the camera darkens itself it turns its
# gain up and the noise grows. On carpet that made most of the desk look
# "changed" the moment a hand came in. So the typical change in grain across
# the picture is divided out too, and only places whose texture changed
# differently from everywhere else count.
TEXTURE_COMPENSATION = True

# Texture is measured as contrast (how much pixels vary, divided by how bright
# they are) inside a square this many pixels across.
TEXTURE_WINDOW = 11

# Blobs smaller than this many pixels are ignored: crumbs, noise, a pen cap.
# 900 is a 30 x 30 pixel square.
MIN_AREA = 900

# Blobs thinner than this are ignored too. The edge of a sharp shadow can
# show up as a long thin strip; a real object is thicker than that. (The
# thickness is worked out as 2 x area / outline length, which is the width
# for a long strip and about the diameter for a round thing.)
MIN_THICKNESS = 14

# ARMS. The hand is cut out of the picture, and so is a strip from the wrist
# out towards the arm, ARM_WIDTH times as wide as the palm. Without it, an
# object held in the hand joins up with the arm, the arm touches the edge of
# the picture, and the object is thrown away with it.
ARM_WIDTH = 1.6

# How far past the hand's outline to cut. Bigger hides more of the wrist and
# the hand's shadow, but also hides more of an object the hand is touching.
HAND_PADDING = 22

# If this much of the picture is "different", it is not an object - the
# lights changed or the camera moved. Time to photograph the desk again.
FLOOD_FRACTION = 0.5

# A blob must sit still (within STILL_DISTANCE) for this long to become an
# object. This is what stops a sleeve passing over the desk being one.
APPEAR_SECONDS = 0.5
STILL_DISTANCE = 6

# An object that cannot be seen is kept for this long before it is dropped,
# so a few bad frames do not blink its outline off.
VANISH_SECONDS = 1.0

# A blob this close to where an object was last frame IS that object.
MAX_JUMP = 90

# MOVING OBJECTS. Each object's speed is worked out from frame to frame and
# smoothed over about VELOCITY_SMOOTHING seconds, so one jittery frame does
# not fling a ball. Slower than STILL_SPEED (pixels a second) counts as still.
VELOCITY_SMOOTHING = 0.08
STILL_SPEED = 20

# HELD OBJECTS. A hand counts as "over" an object when it is within
# NEAR_HAND times the hand padding of it - the part of a held object that is
# still visible sits just outside the fingers.
#
# What is shown for a held object is only what the camera can actually see:
# the part peeking out of the fingers, or nothing at all when it is hidden
# completely - the hand is a collider itself, so it stands in for the object.
# Guessing at the hidden part (an earlier version kept the whole outline and
# slid it along) drifted, and could not know when the object turned.
#
# Bits next to a hand too small to be an object on their own still count as
# the visible part of an object already being followed, down to SCRAP_AREA
# of the smallest object size.
NEAR_HAND = 1.0
PARTLY_HIDDEN = 0.7
SCRAP_AREA = 0.25

# An object that went away and comes back within QUICK_RETURN_SECONDS (picked
# up and put down, or carried) is trusted after QUICK_RETURN_APPEAR seconds,
# even while it is still moving, instead of waiting to sit still.
QUICK_RETURN_SECONDS = 3
QUICK_RETURN_APPEAR = 0.1

# Picking an object up and putting it down somewhere else makes it vanish
# and reappear, which on its own would give it a new number. So an object
# that vanished is remembered for this long, and a new object that looks
# like it - about the same size and colour - gets its old number back.
REMEMBER_SECONDS = 15
SAME_SIZE = 0.35          # sizes within 35% of each other count as the same
SAME_COLOUR = 40          # average colours this close (0-255 per channel) too

# The empty-desk picture: how many frames to average, and how quickly it
# drifts to follow slow changes in the room light (0 = never, 1 = instantly).
# Only pixels within LEARN_ONLY_WITHIN of the remembered brightness are
# learnt: slow light changes are, a shadow parked on the desk is not.
BACKGROUND_FRAMES = 30
LEARN_RATE = 0.02
LEARN_ONLY_WITHIN = 0.08

# Let the webcam's auto-exposure settle before trusting what it shows.
WARMUP_FRAMES = 30


# ------------------------------------------------------------- empty desk --

def _odd(n):
    """The nearest odd whole number, at least 3: OpenCV brush sizes must be odd."""
    n = max(3, int(round(n)))
    return n if n % 2 else n + 1


def _soften(frame, size=5):
    """Blur a frame slightly, so single noisy pixels do not count as change."""
    return cv2.GaussianBlur(frame, (size, size), 0).astype(np.float32)


def _grey(frame):
    return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)


def _contrast(grey, window=TEXTURE_WINDOW):
    """How grainy the picture is around each pixel.

    It is the spread of brightness in a small window divided by the average
    brightness there. Dividing is the point: a shadow makes the spread AND the
    average smaller by the same fraction, so the answer does not change. The
    +16 stops very dark patches, where it is all camera noise, blowing up.
    """
    window = (window, window)
    mean = cv2.blur(grey, window)
    mean_of_squares = cv2.blur(grey * grey, window)
    spread = np.sqrt(np.maximum(mean_of_squares - mean * mean, 0))
    return spread / (mean + 16)


class BackgroundModel:
    """Remembers what the empty desk looks like.

    capture: call start_capture(), then feed() frames until it returns True.
    The frames are averaged, which takes the camera noise out.

    After that, changed() says which pixels of a new frame are not the empty
    desk any more (and are not just a shadow), and learn() nudges the memory
    towards the new frame so that the sun moving round the room does not
    slowly turn into objects.
    """

    def __init__(self, capture_frames=BACKGROUND_FRAMES, learn_rate=LEARN_RATE,
                 scale=1.0):
        self.capture_frames = capture_frames
        self.learn_rate = learn_rate
        # Brush sizes, shrunk to match a smaller working picture.
        self.blur = _odd(5 * scale)
        self.window = _odd(TEXTURE_WINDOW * scale)
        self._background = None     # the empty desk, softened, in colour
        self._sharp = None          # the empty desk, NOT softened, in grey
        self._texture = None        # _contrast() of the empty desk
        self._sums = None
        self._count = 0
        self.capturing = False
        # From the last changed(): white where brightness is near what it
        # was, so it is safe to learn there. A shadow is not.
        self.steady = None
        # From the last changed(): how much brighter the camera made each of
        # blue, green and red than in the empty-desk photo (1 = no change),
        # and how much grainier the picture is than the photo.
        self.gain = (1.0, 1.0, 1.0)
        self.texture_gain = 1.0

    @property
    def ready(self):
        return self._background is not None and not self.capturing

    def start_capture(self):
        self._sums = None
        self._count = 0
        self.capturing = True

    def feed(self, frame):
        """Add one frame of the empty desk. True once enough have arrived."""
        soft, sharp = _soften(frame, self.blur), _grey(frame)
        if self._sums is None:
            self._sums = [soft, sharp]
        else:
            self._sums[0] += soft
            self._sums[1] += sharp
        self._count += 1

        if self._count < self.capture_frames:
            return False

        self._background = self._sums[0] / self._count
        self._sharp = self._sums[1] / self._count
        self._texture = _contrast(self._sharp, self.window)
        self._sums = None
        self.capturing = False
        return True

    def difference(self, frame):
        """How different each pixel is from the empty desk, 0 to 255.

        The biggest of the blue, green and red differences is used, so a red
        mug on a grey desk of the same brightness still shows up.
        """
        gap = cv2.absdiff(_soften(frame, self.blur), self._background)
        return gap.max(axis=2).astype(np.uint8)

    def texture_change(self, frame):
        """How much the grain of the surface has changed at each pixel.

        With TEXTURE_COMPENSATION, measured against the picture as a whole:
        the typical (median) change in grain is the camera's doing.
        """
        now = _contrast(_grey(frame), self.window)
        if TEXTURE_COMPENSATION:
            then = self._texture[::4, ::4]
            usable = then > 0.01
            if usable.sum() >= 50:
                ratio = float(np.median(now[::4, ::4][usable] / then[usable]))
                self.texture_gain = min(max(ratio, 0.5), 3.0)
                now = now / self.texture_gain
        return cv2.absdiff(now, self._texture)

    def changed(self, frame, threshold=DIFF_THRESHOLD):
        """A mask, white where the frame is no longer the empty desk.

        Two ways for a pixel to count:
          * its texture changed - smooth plastic where there was carpet. This
            is what finds a dark object on a dark desk;
          * its colour or brightness changed by more than `threshold`, and it
            does not pass the "just the light" test described in the settings.
        """
        soft = _soften(frame, self.blur)
        texture_changed = self.texture_change(frame) > TEXTURE_TOLERANCE

        if EXPOSURE_COMPENSATION:
            gain = self.exposure_gain(soft)
            soft = soft / gain
            self.gain = tuple(float(g) for g in gain)

        gap = cv2.absdiff(soft, self._background).max(axis=2)

        # Brightness as a fraction of what the empty desk was.
        now_total = soft.sum(axis=2) + 1.0
        then_total = self._background.sum(axis=2) + 1.0
        ratio = now_total / then_total
        dimmed = (ratio > SHADOW_DARKEST) & (ratio < HIGHLIGHT_BRIGHTEST)
        steady = np.abs(ratio - 1.0) < LEARN_ONLY_WITHIN
        self.steady = steady.astype(np.uint8) * 255

        # Colour mix: each channel's share of the total. A shadow leaves the
        # shares alone; a red mug does not.
        shares_now = soft / now_total[..., None]
        shares_then = self._background / then_total[..., None]
        same_colour = np.abs(shares_now - shares_then).max(axis=2) < COLOUR_TOLERANCE

        just_the_light = dimmed & same_colour & ~texture_changed
        different = texture_changed | ((gap > threshold) & ~just_the_light)
        return different.astype(np.uint8) * 255

    def exposure_gain(self, soft):
        """How much the camera has brightened each colour since the photo.

        The median over a sample of the picture: objects, hands and shadows
        only cover part of it, so the middle value is the camera's change.
        Texture needs no help - it is a ratio, so brightness cancels out.
        """
        now = soft[::4, ::4].reshape(-1, 3)
        then = self._background[::4, ::4].reshape(-1, 3)
        usable = then.min(axis=1) > 12          # near-black is all noise
        if usable.sum() < 50:
            return np.ones(3, dtype=np.float32)
        gain = np.median(now[usable] / then[usable], axis=0)
        return np.clip(gain, 1 / MAX_EXPOSURE_GAIN, MAX_EXPOSURE_GAIN).astype(np.float32)

    def learn(self, frame, allowed):
        """Drift towards this frame, but only where `allowed` is non-zero.

        Objects and hands must be kept out of `allowed`, or a mug left on the
        desk would slowly be learnt as "empty desk" and its outline would fade.
        """
        if self.learn_rate > 0:
            cv2.accumulateWeighted(_soften(frame, self.blur), self._background,
                                   self.learn_rate, mask=allowed)
            cv2.accumulateWeighted(_grey(frame), self._sharp,
                                   self.learn_rate, mask=allowed)
            self._texture = _contrast(self._sharp, self.window)


# ------------------------------------------------------------------ blobs --

class Blob:
    """One patch of foreground in one frame: where it is and its outline.

    `colour` is its average blue, green and red, or None when not known.
    """

    def __init__(self, centre, area, contour, colour=None):
        self.centre = (float(centre[0]), float(centre[1]))
        self.area = float(area)
        self.contour = contour          # N x 2 array of camera pixels
        self.colour = colour


def clean_mask(mask, scale=1.0):
    """Tidy a raw changed-pixels mask into solid shapes.

    "Open" removes specks smaller than the brush; "close" fills the holes and
    gaps inside an object, so a mug is one blob and not a rim and a handle.
    `scale` shrinks the brushes for a smaller working picture.
    """
    small = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_odd(5 * scale),) * 2)
    large = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_odd(11 * scale),) * 2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, small)
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, large)


# MediaPipe's numbering of the 21 hand landmarks, for the ones used here.
WRIST, INDEX_KNUCKLE, MIDDLE_KNUCKLE, PINKY_KNUCKLE = 0, 5, 9, 17
PALM_POINTS = (0, 5, 9, 13, 17)          # wrist and the four knuckles


def hand_mask(shape, hands, padding=HAND_PADDING):
    """A mask that is white over every hand, plus `padding` pixels all round.

    `hands` is a list of hands; each hand is a list of (x, y) camera pixels,
    one per MediaPipe landmark. With all 21 landmarks, the arm is cut out
    too - see arm_strip().
    """
    mask = np.zeros(shape[:2], dtype=np.uint8)
    for points in hands:
        hull = cv2.convexHull(np.array(points, dtype=np.int32))
        cv2.fillConvexPoly(mask, hull, 255)
        arm_strip(mask, points)

    if hands and padding > 0:
        size = 2 * int(padding) + 1
        brush = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
        mask = cv2.dilate(mask, brush)
    return mask


def arm_strip(mask, points, width=ARM_WIDTH):
    """Paint the arm onto `mask`: a thick line from the wrist out of the picture.

    The arm goes the opposite way to the fingers, so the line runs from the
    middle knuckle through the wrist and on past the edge. It is `width`
    times as thick as the palm (index knuckle to pinky knuckle), which is
    about as wide as a forearm seen from above, with a little to spare.

    Nothing happens without all 21 landmarks: there is no wrist to go by.
    """
    if len(points) < 21:
        return

    wrist = np.array(points[WRIST], dtype=float)
    knuckle = np.array(points[MIDDLE_KNUCKLE], dtype=float)
    direction = wrist - knuckle
    length = float(np.hypot(*direction))
    if length < 1:
        return
    direction /= length

    palm = float(np.hypot(*(np.array(points[INDEX_KNUCKLE], dtype=float) -
                            np.array(points[PINKY_KNUCKLE], dtype=float))))
    thickness = max(4, int(round(palm * width)))

    far = wrist + direction * (mask.shape[0] + mask.shape[1])   # well off the picture
    cv2.line(mask, (int(wrist[0]), int(wrist[1])), (int(far[0]), int(far[1])),
             255, thickness)


def find_blobs(mask, min_area=MIN_AREA, min_thickness=MIN_THICKNESS, frame=None,
               rejects=None, rim=None):
    """Every blob in the mask that could be an object.

    Two kinds are thrown away: blobs that are too small, and blobs that touch
    the edge of the picture. An arm always comes in from the edge, so that one
    rule gets rid of arms even on frames where MediaPipe missed the hand.
    (The cost: an object poking out of the camera's view is ignored too.)
    Too-thin blobs go as well - see MIN_THICKNESS.

    With `frame` given, each blob also gets its average colour. With a
    `rejects` list given, each blob thrown away is added to it as
    (outline, reason), so the camera view can show why.
    """
    height, width = mask.shape[:2]
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    blobs = []
    def reject(reason):
        if rejects is not None:
            rejects.append((contour.reshape(-1, 2), reason))

    for contour in contours:
        area = cv2.contourArea(contour)
        if area < min_area:
            if area >= min_area * SCRAP_AREA:  # tiny specks are not worth showing
                reject("too small")
            continue

        x, y, w, h = cv2.boundingRect(contour)
        if x <= 0 or y <= 0 or x + w >= width or y + h >= height:
            reject("touches the edge")
            continue

        if rim is not None:
            points = contour.reshape(-1, 2)
            if rim[points[:, 1], points[:, 0]].any():
                reject("out of view")
                continue

        if 2 * area / max(cv2.arcLength(contour, True), 1) < min_thickness:
            reject("too thin")
            continue

        colour = None
        if frame is not None:
            inside = np.zeros(mask.shape[:2], dtype=np.uint8)
            cv2.drawContours(inside, [contour], -1, 255, -1)
            colour = tuple(float(c) for c in cv2.mean(frame, mask=inside)[:3])

        moments = cv2.moments(contour)
        centre = (moments["m10"] / moments["m00"], moments["m01"] / moments["m00"])

        # Drop the points that add nothing: fewer numbers to send to the page.
        outline = cv2.approxPolyDP(contour, 2.0, True).reshape(-1, 2)
        blobs.append(Blob(centre, area, outline, colour))

    return blobs


# ---------------------------------------------------------------- tracking --

class TrackedObject:
    """One thing on the desk, followed from frame to frame."""

    def __init__(self, blob, now):
        self.id = None                  # given a number once it is confirmed
        self.confirmed = False
        self.centre = blob.centre
        self.area = blob.area
        self.contour = blob.contour
        self.colour = blob.colour
        self.last_seen = now
        self.vx = 0.0                   # camera pixels a second, smoothed
        self.vy = 0.0
        self.first_seen = now
        self._still_since = now
        self._still_at = blob.centre
        self._quick = None              # a lookalike that just went, if any
        self.carried = False            # held: in a hand, moving with it
        self.hidden = False             # held and completely out of sight
        self.whole_area = None          # its size when last seen with no hand near
        self._sliver = None             # centre of the still-visible part, when partly hidden

    @property
    def velocity(self):
        """(vx, vy), or (0, 0) when it is slower than STILL_SPEED."""
        if math.hypot(self.vx, self.vy) < self._still_speed:
            return 0.0, 0.0
        return self.vx, self.vy

    _still_speed = STILL_SPEED


def _distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


class ObjectTracker:
    """Turns each frame's blobs into steady, numbered objects.

    Pure logic - no camera, no OpenCV - so the tests can drive it with made-up
    blobs and a made-up clock. Four rules:

      * a new blob must sit still for `appear_seconds` before it counts;
      * a blob near where an object was last frame is that same object, so a
        mug keeps its number while it is slid about;
      * an object that goes missing is kept for `vanish_seconds` - and for as
        long as a hand is over it, because a hand covering a mug has not
        made the mug go away;
      * an object that does go is remembered for `remember_seconds`, and a
        new object that looks like it (same size and colour) gets its old
        number back - that is a mug picked up and put down somewhere else;
      * an object hidden under a hand moves WITH the hand (`hand_motion`),
        because a small thing picked up right into the hand is still there.
        When something that looks like it shows up again, that is it.
    """

    def __init__(self, appear_seconds=APPEAR_SECONDS, vanish_seconds=VANISH_SECONDS,
                 max_jump=MAX_JUMP, still_distance=STILL_DISTANCE,
                 remember_seconds=REMEMBER_SECONDS, still_speed=STILL_SPEED):
        self.appear_seconds = appear_seconds
        self.vanish_seconds = vanish_seconds
        self.max_jump = max_jump
        self.still_distance = still_distance
        self.remember_seconds = remember_seconds
        self.still_speed = still_speed
        self._objects = []
        self._gone = []           # (time it went, the object), newest last
        self._next_id = 1

    def reset(self):
        """Forget everything (the empty desk was photographed again)."""
        self._objects = []
        self._gone = []

    def update(self, blobs, now, hands=None, mask_scale=1.0, hand_motion=None,
               scraps=()):
        """Feed in this frame's blobs. Returns the confirmed objects.

        `hands` is the hand mask for this frame, or None for "no hands".
        `mask_scale` is how much smaller that mask is than the blobs' pixels.
        `hand_motion` is (dx, dy, dt): how far the hand moved since the last
        frame, in the blobs' pixels, and over how many seconds - or None.
        `scraps` are bits next to a hand too small to count as objects; they
        can only be the visible part of an object already being followed.
        Returns the confirmed objects, hidden ones included (see .hidden).
        """
        self.used_scraps = []
        self._hands, self._mask_scale, self._hand_motion = hands, mask_scale, hand_motion
        # Pair each object with its nearest blob, closest pairs first.
        pairs = sorted(
            (_distance(obj.centre, blob.centre), o, b)
            for o, obj in enumerate(self._objects)
            for b, blob in enumerate(blobs))

        matched_objects = set()
        matched_blobs = set()
        for gap, o, b in pairs:
            if gap > self.max_jump:
                break
            if o in matched_objects or b in matched_blobs:
                continue
            matched_objects.add(o)
            matched_blobs.add(b)
            self._see(self._objects[o], blobs[b], now)

        # A held object with nothing big enough showing may still be peeking
        # out of the fingers as a scrap: the nearest scrap is that.
        free = list(scraps)
        for o, obj in enumerate(self._objects):
            if o in matched_objects or not obj.confirmed or not free:
                continue
            if not _covered(obj, hands, mask_scale):
                continue
            nearest = min(free, key=lambda scrap: _distance(scrap.centre, obj.centre))
            if _distance(nearest.centre, obj.centre) <= self.max_jump:
                free.remove(nearest)
                self.used_scraps.append(nearest)
                matched_objects.add(o)
                self._see(obj, nearest, now)

        kept = []
        for o, obj in enumerate(self._objects):
            if o not in matched_objects:
                # Not seen this frame, so not known to be moving...
                obj.vx = obj.vy = 0.0
                obj.carried = False
                if obj.confirmed and _covered(obj, hands, mask_scale):
                    # ...unless a hand is over it: then it is in the hand, or
                    # under it. Either way it is still there - out of sight,
                    # so not shown, but followed along with the palm so it
                    # gets its number back when it is put down.
                    obj.last_seen = now
                    obj.carried = True
                    obj.hidden = True
                    obj._sliver = None
                    if hand_motion is not None:
                        _move_with_hand(obj, hand_motion)
                # A blob that never became an object gets no second chances.
                patience = self.vanish_seconds if obj.confirmed else 0.0
                if now - obj.last_seen > patience:
                    if obj.confirmed:
                        self._gone.append((now, obj))
                    continue
            kept.append(obj)

        self._gone = [(when, obj) for when, obj in self._gone
                      if now - when <= self.remember_seconds]

        # Something carried in a hand turning up again - put down, or the
        # hand opened - may be a long way from where the hand took it, so
        # match it by its looks instead of by distance.
        for b, blob in enumerate(blobs):
            if b in matched_blobs:
                continue
            for obj in kept:
                if obj.carried and _looks_alike(blob, obj):
                    self._see(obj, blob, now)
                    obj.vx = obj.vy = 0.0      # it jumped; that was not a speed
                    obj.carried = False
                    obj.hidden = False
                    matched_blobs.add(b)
                    break

        for b, blob in enumerate(blobs):
            if b not in matched_blobs:
                new = TrackedObject(blob, now)
                new._still_speed = self.still_speed
                new._quick = self._quick_match(new, now)
                kept.append(new)

        self._objects = kept
        return self.objects()

    def objects(self):
        return [obj for obj in self._objects if obj.confirmed]

    def _see(self, obj, blob, now):
        hands = getattr(self, "_hands", None)
        scale = getattr(self, "_mask_scale", 1.0)
        near = hands is not None and _covered(blob, hands, scale)

        # Partly hidden by fingers: show just the part still showing, where it
        # is. Its size on record stays the whole size, so it is still known
        # by its looks when it is put down and seen whole again.
        if (obj.confirmed and near and obj.whole_area
                and blob.area < PARTLY_HIDDEN * obj.whole_area):
            dt = now - obj.last_seen
            if obj._sliver is not None and dt > 0:
                blend = 1 - math.exp(-dt / VELOCITY_SMOOTHING)
                obj.vx += blend * ((blob.centre[0] - obj._sliver[0]) / dt - obj.vx)
                obj.vy += blend * ((blob.centre[1] - obj._sliver[1]) / dt - obj.vy)
            obj._sliver = blob.centre
            obj.centre = blob.centre
            obj.contour = blob.contour
            obj.last_seen = now
            obj.carried = True
            obj.hidden = False
            return

        obj._sliver = None
        obj.hidden = False
        if not near:
            obj.whole_area = blob.area
            obj.carried = False

        dt = now - obj.last_seen
        if dt > 0:
            # Smooth the speed: move part of the way towards this frame's.
            blend = 1 - math.exp(-dt / VELOCITY_SMOOTHING)
            obj.vx += blend * ((blob.centre[0] - obj.centre[0]) / dt - obj.vx)
            obj.vy += blend * ((blob.centre[1] - obj.centre[1]) / dt - obj.vy)

        obj.centre = blob.centre
        obj.area = blob.area
        obj.contour = blob.contour
        obj.colour = blob.colour
        obj.last_seen = now

        if obj.confirmed:
            return

        # Something that just went and looks like this: it is back, so trust
        # it quickly, moving or not, and give it its old number.
        if obj._quick is not None and now - obj.first_seen >= QUICK_RETURN_APPEAR:
            if obj._quick in [entry for _, entry in self._gone]:
                obj.confirmed = True
                obj.id = obj._quick.id
                self._gone = [(when, g) for when, g in self._gone if g is not obj._quick]
                return

        if _distance(blob.centre, obj._still_at) > self.still_distance:
            # Still moving: start the stillness clock again from here.
            obj._still_at = blob.centre
            obj._still_since = now
        elif now - obj._still_since >= self.appear_seconds:
            obj.confirmed = True
            obj.id = self._number_for(obj)

    def _quick_match(self, obj, now):
        """A confirmed object that went in the last few seconds and looks like obj."""
        in_use = {other.id for other in self._objects if other.confirmed}
        best = None
        for when, gone in self._gone:
            if now - when > QUICK_RETURN_SECONDS or gone.id in in_use:
                continue
            if not _looks_alike(obj, gone):
                continue
            gap = _distance(obj.centre, gone.centre)
            if best is None or gap < best[0]:
                best = (gap, gone)
        return best[1] if best else None

    def _number_for(self, obj):
        """An old number if this looks like something that just went, else a new one."""
        in_use = {other.id for other in self._objects if other.confirmed}
        best = None
        for index, (_, gone) in enumerate(self._gone):
            if gone.id in in_use or not _looks_alike(obj, gone):
                continue
            gap = _distance(obj.centre, gone.centre)
            if best is None or gap < best[0]:
                best = (gap, index)

        if best is not None:
            return self._gone.pop(best[1])[1].id

        number = self._next_id
        self._next_id += 1
        return number


def _move_with_hand(obj, hand_motion):
    """Slide a carried object along by however far the hand went."""
    dx, dy, dt = hand_motion
    obj.centre = (obj.centre[0] + dx, obj.centre[1] + dy)
    obj.contour = obj.contour + np.array([dx, dy])
    if dt > 0:
        obj.vx, obj.vy = dx / dt, dy / dt


def _looks_alike(a, b):
    """About the same size, and - when both colours are known - the same colour."""
    small, large = sorted((a.area, b.area))
    if large <= 0 or small / large < 1 - SAME_SIZE:
        return False
    if a.colour is not None and b.colour is not None:
        if max(abs(x - y) for x, y in zip(a.colour, b.colour)) > SAME_COLOUR:
            return False
    return True


def _covered(obj, hands, mask_scale=1.0):
    """True when a hand is over any part of the object's last known outline."""
    if hands is None:
        return False
    height, width = hands.shape[:2]
    points = (np.vstack([obj.contour, [obj.centre]]) * mask_scale).astype(int)
    xs = np.clip(points[:, 0], 0, width - 1)
    ys = np.clip(points[:, 1], 0, height - 1)
    return bool(hands[ys, xs].any())


# ------------------------------------------------------------ the detector --

class ObjectDetector:
    """The whole pipeline for one camera: frame in, list of objects out.

    It does not own the camera. Whoever does (the preview below, and later
    the bridge's camera loop) calls process() once per frame:

        detector = ObjectDetector((width, height), matrix)
        detector.recapture()                       # desk must be empty
        objects = detector.process(frame, hands)   # every frame

    `matrix` is the homography from calibration.json. With it, only blobs on
    the projection count. Without it (None) the whole picture is the desk.
    """

    def __init__(self, frame_size, matrix=None, work_width=WORK_WIDTH):
        self.frame_size = (int(frame_size[0]), int(frame_size[1]))
        self.matrix = matrix

        # The picture is shrunk by `shrink` before looking at it (1 = not at
        # all). Settings for the picture are scaled to the SMALL size; the
        # tracker works in full-size camera pixels, like everything outside.
        width = self.frame_size[0]
        self.shrink = work_width / width if 0 < work_width < width else 1.0
        self.work_size = (max(1, int(round(width * self.shrink))),
                          max(1, int(round(self.frame_size[1] * self.shrink))))

        small = self.work_size[0] / REFERENCE_WIDTH
        self.work_scale = small
        self.min_area = MIN_AREA * small * small
        self.min_thickness = MIN_THICKNESS * small
        self.hand_padding = HAND_PADDING * small
        self.background = BackgroundModel(scale=small)

        full = width / REFERENCE_WIDTH
        self.tracker = ObjectTracker(max_jump=MAX_JUMP * full,
                                     still_distance=STILL_DISTANCE * full,
                                     still_speed=STILL_SPEED * full)

        # Left over from the last frame, for the camera view to draw. The two
        # masks are at the small working size; rejects are full-size pixels.
        self.mask = None
        self.hand_area = None
        self.rejects = []
        self.changed_fraction = 0.0
        self.flooded = False
        self._hand_was = None           # (x, y, time) of the hand last frame
        # A moving camera (desk_marks.py): the frame is the camera picture
        # straightened onto the desk, and only part of the desk may be in
        # view. `known` is where the empty-desk photo saw the desk (working
        # size); None means everywhere.
        self.known = None
        self._capture_seen = None

    @property
    def ready(self):
        return self.background.ready

    def recapture(self):
        """Photograph the empty desk again, over the next few frames."""
        self.background.start_capture()
        self.tracker.reset()
        self.flooded = False
        self.known = None
        self._capture_seen = None

    def process(self, frame, hands=(), now=None, valid=None, ignore=None):
        """One frame in, the confirmed objects out.

        `hands` is a list of hands, each a list of (x, y) camera pixels.
        `valid` (moving camera only) is a mask the size of `frame`, white
        where the camera can see the desk this frame. Everywhere else is
        treated as "no change", and an object cut off by the edge of the view
        is left until it is wholly in sight.
        `ignore` (moving camera only) is white where the page itself is
        projecting something - the ring round each outline, the balls. Those
        pixels never count as changed, but unlike `valid` an object next to
        them is not "out of view".
        """
        if now is None:
            now = time.perf_counter()

        motion = self._hand_motion(hands, now)

        if self.shrink != 1.0:
            frame = cv2.resize(frame, self.work_size, interpolation=cv2.INTER_AREA)
            hands = [[(x * self.shrink, y * self.shrink) for x, y in hand]
                     for hand in hands]
            if valid is not None:
                valid = cv2.resize(valid, self.work_size, interpolation=cv2.INTER_NEAREST)
            if ignore is not None:
                ignore = cv2.resize(ignore, self.work_size, interpolation=cv2.INTER_NEAREST)

        if self.background.capturing:
            if ignore is not None and valid is not None:
                # What is projected while photographing the empty desk is not desk.
                valid = cv2.bitwise_and(valid, cv2.bitwise_not(ignore))
            if valid is not None:
                self._capture_seen = valid.copy() if self._capture_seen is None \
                    else cv2.bitwise_and(self._capture_seen, valid)
            if self.background.feed(frame) and self._capture_seen is not None:
                self.known = cv2.erode(self._capture_seen, np.ones((5, 5), np.uint8))
            return []
        if not self.background.ready:
            return []

        seen = None
        if valid is not None:
            seen = valid if self.known is None else cv2.bitwise_and(valid, self.known)
            seen = cv2.erode(seen, np.ones((3, 3), np.uint8))
            # Fill what the camera cannot see with the empty desk itself, so
            # it never counts as changed - and does not throw off the
            # exposure and grain corrections either.
            frame = frame.copy()
            empty = np.clip(self.background._background, 0, 255).astype(np.uint8)
            frame[seen == 0] = empty[seen == 0]
            if ignore is not None:
                frame[ignore > 0] = empty[ignore > 0]

        mask = clean_mask(self.background.changed(frame), self.work_scale)
        if seen is not None:
            mask[seen == 0] = 0
        if ignore is not None:
            mask[ignore > 0] = 0
        hand_area = hand_mask(frame.shape, hands, self.hand_padding)
        mask[hand_area > 0] = 0
        self.mask = mask
        self.hand_area = hand_area

        area = mask.size if seen is None else max(cv2.countNonZero(seen), 1)
        self.changed_fraction = cv2.countNonZero(mask) / area
        self.flooded = self.changed_fraction > FLOOD_FRACTION
        self.rejects = []
        if self.flooded:
            return []

        rejects = []
        rim = None
        if seen is not None:
            # A band just inside the edge of what is in view: a blob touching
            # it is only partly in sight, like a blob touching the picture's edge.
            rim = cv2.subtract(seen, cv2.erode(seen, np.ones((5, 5), np.uint8)))
        found = find_blobs(mask, self.min_area, self.min_thickness, frame, rejects, rim=rim)
        grow = 1.0 / self.shrink
        self.rejects = [(outline * grow, reason) for outline, reason in rejects]

        blobs = []
        for blob in (self._full_size(b) for b in found):
            if self._on_desk(blob.centre):
                blobs.append(blob)
            else:
                self.rejects.append((blob.contour, "off the desk"))

        # Bits too small or thin to be objects, but right next to a hand:
        # they may be the visible part of something being held.
        scraps = []
        if hands:
            for outline, reason in rejects:
                if reason not in ("too small", "too thin"):
                    continue
                area = cv2.contourArea(outline.astype(np.float32))
                if area < self.min_area * SCRAP_AREA:
                    continue
                moments = cv2.moments(outline.astype(np.float32))
                if moments["m00"] <= 0:
                    continue
                centre = (moments["m10"] / moments["m00"], moments["m01"] / moments["m00"])
                scraps.append(self._full_size(Blob(centre, area, outline.astype(np.float64))))
        near_hand = None
        if hands:
            reach = _odd(2 * self.hand_padding * NEAR_HAND + 1)
            near_hand = cv2.dilate(hand_area, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (reach, reach)))
        objects = self.tracker.update(blobs, now, near_hand,
                                      mask_scale=self.shrink, hand_motion=motion,
                                      scraps=scraps)

        # Scraps that turned out to be part of a held object are not "thrown
        # away": take them off the camera view's red list.
        used = [scrap.centre for scrap in self.tracker.used_scraps]
        if used:
            def is_used(outline):
                middle = outline.mean(axis=0)
                return any(abs(middle[0] - u[0]) < 8 and abs(middle[1] - u[1]) < 8 for u in used)
            self.rejects = [(o, r) for o, r in self.rejects if not is_used(o)]

        # Learn the slow changes, keeping well clear of anything that is
        # there - and of shadows, which are not part of the empty desk.
        brush = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_odd(15 * self.work_scale),) * 2)
        busy = cv2.bitwise_or(cv2.dilate(mask, brush), hand_area)
        allowed = cv2.bitwise_and(cv2.bitwise_not(busy), self.background.steady)
        if seen is not None:
            allowed = cv2.bitwise_and(allowed, seen)
        if ignore is not None:
            allowed = cv2.bitwise_and(allowed, cv2.bitwise_not(ignore))
        self.background.learn(frame, allowed)

        return objects

    def _hand_motion(self, hands, now):
        """How far the (first) hand moved since last frame: (dx, dy, dt) or None.

        Measured at the palm - the wrist and the knuckles - which stays put
        while the fingers curl round something; the fingertips do not.
        """
        if not hands or len(hands[0]) == 0:
            self._hand_was = None
            return None
        points = hands[0]
        if len(points) >= 21:
            points = [points[i] for i in PALM_POINTS]
        xs = [x for x, _ in points]
        ys = [y for _, y in points]
        here = (sum(xs) / len(xs), sum(ys) / len(ys), now)
        was, self._hand_was = self._hand_was, here
        if was is None:
            return None
        return here[0] - was[0], here[1] - was[1], here[2] - was[2]

    def _full_size(self, blob):
        """A blob found in the small picture, in full-size camera pixels."""
        if self.shrink == 1.0:
            return blob
        grow = 1.0 / self.shrink
        return Blob((blob.centre[0] * grow, blob.centre[1] * grow),
                    blob.area * grow * grow, blob.contour * grow, blob.colour)

    def _on_desk(self, pixel):
        if self.matrix is None:
            return True
        try:
            point = desk_geometry.apply_homography(self.matrix, pixel)
        except ValueError:
            return False
        return desk_geometry.on_desk(point, margin=0.02)


# ------------------------------------------------------- what the page gets --

def objects_event(objects, frame_size, matrix=None, names=None):
    """The message for the browser: every object, in desk coordinates.

        {"type": "objects", "objects": [
            {"id": 1, "x": 0.42, "y": 0.61, "vx": 0.3, "vy": 0.0,
             "name": "Mug", "outline": [[0.40, 0.58], ...]}]}

    `names` is {object number: name} from object_names.NameBook; an object
    with no name gets "name": null, and the page draws it amber.

    vx and vy are how fast it is moving, in desk widths and heights a second
    (0 when still), so the page can keep the outline moving between updates.

    Desk coordinates are 0 to 1 across the projection, the same as the hand
    dot. Without calibration (matrix None) they are 0 to 1 across the camera
    picture instead, which is enough to test with.
    """
    width, height = frame_size

    def to_desk(pixel):
        if matrix is None:
            return pixel[0] / width, pixel[1] / height
        return desk_geometry.apply_homography(matrix, pixel)

    listed = []
    for obj in objects:
        if getattr(obj, "hidden", False):
            continue              # out of sight in a hand: the hand stands in for it
        x, y = to_desk(obj.centre)
        outline = [[round(px, 4), round(py, 4)]
                   for px, py in (to_desk(point) for point in obj.contour)]

        # Speed on the desk: where it will be a tenth of a second from now,
        # minus where it is, times ten. That takes the camera's tilt into
        # account, which a plain scale would not.
        vx = vy = 0.0
        speed = getattr(obj, "velocity", (0.0, 0.0))
        if speed != (0.0, 0.0):
            ahead = to_desk((obj.centre[0] + speed[0] * 0.1, obj.centre[1] + speed[1] * 0.1))
            vx, vy = (ahead[0] - x) * 10, (ahead[1] - y) * 10

        listed.append({"id": obj.id, "x": round(x, 4), "y": round(y, 4),
                       "vx": round(vx, 4), "vy": round(vy, 4),
                       "name": (names or {}).get(obj.id),
                       "outline": outline})

    return {"type": "objects", "objects": listed}


# ------------------------------------------------------------------- main --

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--camera", default=camera.DEFAULT_CAMERA,
                        help=f"camera name or number (default {camera.DEFAULT_CAMERA})")
    parser.add_argument("--preview", action="store_true",
                        help="show the camera window with the objects outlined")
    parser.add_argument("--print", dest="print_only", action="store_true",
                        help="print objects as they come and go, no window")
    parser.add_argument("--no-hands", action="store_true",
                        help="do not look for hands (quicker to start; your "
                             "arm is still ignored, your hand may not be)")
    args = parser.parse_args(argv)

    if cv2 is None:
        print("OpenCV is not installed. "
              "Run: python -m pip install -r requirements.txt")
        return 1

    return run(args.camera, window=not args.print_only, use_hands=not args.no_hands)


def _load_hands(use_hands):
    """MediaPipe's hand finder, or None with a printed reason.

    Imported here and not at the top: it takes seconds, and the detector
    itself (and its tests) never needs it.
    """
    if not use_hands:
        return None, None

    from bridge import hand_tracker
    if hand_tracker.mp is None:
        print("MediaPipe is not installed - carrying on without hand masking.")
        return None, None
    if hand_tracker.model_is_missing():
        print(hand_tracker.model_help())
        print("Carrying on without hand masking.")
        return None, None

    options = hand_tracker.mp_vision.HandLandmarkerOptions(
        base_options=hand_tracker.mp_tasks.BaseOptions(
            model_asset_path=str(hand_tracker.MODEL_PATH)),
        running_mode=hand_tracker.mp_vision.RunningMode.VIDEO,
        num_hands=2,
        min_hand_detection_confidence=hand_tracker.MIN_DETECTION_CONFIDENCE,
        min_hand_presence_confidence=hand_tracker.MIN_PRESENCE_CONFIDENCE,
        min_tracking_confidence=hand_tracker.MIN_TRACKING_CONFIDENCE,
    )
    return hand_tracker.mp, hand_tracker.mp_vision.HandLandmarker.create_from_options(options)


def _open_camera(choice):
    index = camera.resolve(choice)
    capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if not capture.isOpened():
        capture = cv2.VideoCapture(index)
    if not capture.isOpened():
        return None, 0, 0
    return (capture,
            int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
            int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)))


def run(camera_choice, window=True, use_hands=True):
    """The camera loop for --preview and --print."""
    try:
        matrix, _ = desk_geometry.load_calibration()
    except (FileNotFoundError, ValueError):
        matrix = None
        print("No calibration - treating the whole camera picture as the desk.")

    try:
        capture, width, height = _open_camera(camera_choice)
    except LookupError as err:
        print(err)
        return 1
    if capture is None:
        print(f"Cannot open {camera.describe(camera_choice)}. "
              "Is another program (the bridge?) using it?")
        return 1

    mp, landmarker = _load_hands(use_hands)
    detector = ObjectDetector((width, height), matrix)
    desk_outline = _desk_outline(matrix)

    print("Keep the desk CLEAR for a moment - photographing it empty...")
    if window:
        print("Keys: c = photograph the empty desk again, m = show the mask, q = quit.")
    else:
        print("Ctrl+C to stop.")

    started = time.perf_counter()
    last_stamp = -1
    warmup = WARMUP_FRAMES
    show_mask = False
    known = {}

    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                time.sleep(0.05)
                continue

            # The first frames are the webcam still choosing its exposure.
            if warmup > 0:
                warmup -= 1
                if warmup == 0:
                    detector.recapture()
                continue

            hands = []
            if landmarker is not None:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                stamp_ms = max(int((time.perf_counter() - started) * 1000),
                               last_stamp + 1)
                last_stamp = stamp_ms
                result = landmarker.detect_for_video(image, stamp_ms)
                hands = [[(mark.x * width, mark.y * height) for mark in hand]
                         for hand in result.hand_landmarks]

            was_capturing = detector.background.capturing
            objects = detector.process(frame, hands)
            if was_capturing and detector.ready:
                print("Empty desk photographed. Put something down.")

            known = _report(objects, known, detector, matrix)

            if window:
                picture = _draw(frame, detector, objects, hands, desk_outline, show_mask)
                cv2.imshow("Jarvis Desk object preview", picture)
                key = cv2.waitKey(1) & 0xFF
                if key == ord("q"):
                    break
                if key == ord("c"):
                    print("Keep the desk CLEAR - photographing it empty...")
                    detector.recapture()
                    known = {}
                if key == ord("m"):
                    show_mask = not show_mask
    except KeyboardInterrupt:
        pass
    finally:
        capture.release()
        if landmarker is not None:
            landmarker.close()
        if window:
            cv2.destroyAllWindows()

    return 0


def _report(objects, known, detector, matrix):
    """Print one line when an object appears or goes. Returns the new list."""
    event = objects_event(objects, detector.frame_size, matrix)
    now = {item["id"]: item for item in event["objects"]}

    for number, item in now.items():
        if number not in known:
            print(f"object {number} appeared at ({item['x']:.3f}, {item['y']:.3f})")
    for number in known:
        if number not in now:
            print(f"object {number} gone")
    return now


def _desk_outline(matrix):
    """The projection's four corners in camera pixels, for drawing."""
    if matrix is None:
        return None
    back = np.linalg.inv(matrix)
    corners = [desk_geometry.apply_homography(back, corner)
               for corner in desk_geometry.DESK_CORNERS]
    return np.array(corners, dtype=np.int32)


# Colours for the camera view, in OpenCV's blue-green-red order.
_GREEN = (120, 240, 120)
_RED = (80, 80, 255)
_ORANGE = (60, 170, 250)
_WHITE = (255, 255, 255)


def debug_picture(frame, detector, objects, hands, view="camera",
                  desk_outline=None, state=None):
    """The camera picture, with everything the object sensor decided on it.

        green outline + #number    an object it is tracking (arrow: moving)
        red outline + reason       a blob it threw away, and why
        orange shading             the hand and arm, cut out on purpose
        white box                  the edge of the projection (calibration)

    The bar along the top says what the sensor is doing, how much of the
    picture differs from the empty desk (50% means "everything changed"), and
    how much it is correcting for the webcam's own brightness changes.

    view "mask" shows the black-and-white mask instead of the camera: white is
    "not the empty desk". `detector` may be None (the Desk screen is not open):
    then it is just the camera, the hands and the desk edge.
    """
    height, width = frame.shape[:2]

    def full(small_mask):
        return cv2.resize(small_mask, (width, height), interpolation=cv2.INTER_NEAREST)

    if view == "mask" and detector is not None and detector.mask is not None:
        picture = cv2.cvtColor(full(detector.mask), cv2.COLOR_GRAY2BGR)
    else:
        picture = frame.copy()

    if detector is not None and detector.hand_area is not None and detector.hand_area.any():
        cut = full(detector.hand_area) > 0
        picture[cut] = (picture[cut] * 0.55 + np.array(_ORANGE) * 0.45).astype(np.uint8)

    if desk_outline is not None:
        cv2.polylines(picture, [desk_outline], True, _WHITE, 1)

    for points in hands:
        if len(points) >= 3:
            hull = cv2.convexHull(np.array(points, dtype=np.int32))
            cv2.polylines(picture, [hull], True, _ORANGE, 2)

    font = cv2.FONT_HERSHEY_SIMPLEX
    if detector is not None:
        for outline, reason in detector.rejects:
            outline = outline.astype(np.int32)
            cv2.polylines(picture, [outline], True, _RED, 2)
            (text_w, _), _ = cv2.getTextSize(reason, font, 0.5, 2)
            x = min(int(outline[:, 0].min()), width - text_w - 4)    # keep it on screen
            y = max(48, int(outline[:, 1].min()) - 6)
            cv2.putText(picture, reason, (max(4, x), y), font, 0.5, _RED, 2)

    for obj in objects:
        if getattr(obj, "hidden", False):
            spot = (int(obj.centre[0]), int(obj.centre[1]))
            cv2.putText(picture, f"#{obj.id} in hand", spot, font, 0.5, (190, 190, 190), 2)
            continue
        cv2.polylines(picture, [obj.contour.astype(np.int32)], True, _GREEN, 2)
        spot = (int(obj.centre[0]), int(obj.centre[1]))
        cv2.circle(picture, spot, 4, _GREEN, -1)
        cv2.putText(picture, f"#{obj.id}", (spot[0] + 8, spot[1] - 8), font, 0.6, _GREEN, 2)
        vx, vy = getattr(obj, "velocity", (0.0, 0.0))
        if vx or vy:                     # where it will be in a quarter second
            tip = (int(spot[0] + vx * 0.25), int(spot[1] + vy * 0.25))
            cv2.arrowedLine(picture, spot, tip, _GREEN, 2, tipLength=0.25)

    cv2.rectangle(picture, (0, 0), (width, 34), (0, 0, 0), -1)
    cv2.putText(picture, _status_line(detector, objects, state), (10, 23), font, 0.55, _WHITE, 1)
    return picture


def _status_line(detector, objects, state):
    if detector is None:
        return "camera only - open the Desk screen to look for objects"
    if detector.background.capturing or not detector.ready:
        return "photographing the empty desk - keep it clear"

    gain = detector.background.gain
    light = sum(gain) / 3
    seen = [obj for obj in objects if not getattr(obj, "hidden", False)]
    count = f"{len(seen)} object" + ("" if len(seen) == 1 else "s")
    if len(seen) < len(objects):
        count += f" (+{len(objects) - len(seen)} in hand)"
    changed = f"changed {detector.changed_fraction * 100:.0f}%"
    camera = f"light x{light:.2f} grain x{detector.background.texture_gain:.2f}"
    if detector.flooded or state == "flooded":
        return f"EVERYTHING CHANGED ({changed}) - clear the desk, press 3 | {camera}"
    return f"{count} | {changed} (50% = everything) | {camera}"


def _draw(frame, detector, objects, hands, desk_outline, show_mask):
    """The --preview window: the same picture the desk page's camera view shows."""
    return debug_picture(frame, detector, objects, hands,
                         "mask" if show_mask else "camera", desk_outline)


if __name__ == "__main__":
    raise SystemExit(main())
