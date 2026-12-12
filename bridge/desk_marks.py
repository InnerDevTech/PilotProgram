"""Find the projection in every camera frame, for a camera that moves.

The camera rides on an arm and can move while the desk is in use, so a
calibration clicked once (calibration.json) goes stale the moment the arm
moves. The projector does not move. So the Desk screen projects a few marks
of its own - four white corner dots, two of them with small "satellite" dots
so the corners can be told apart - and this file finds them in each frame and
works out a fresh homography: camera pixels -> desk coordinates.

    TL ●  ·                       ·  ·  ● TR      ● corner dot
                                                  · satellite dot
                                                  TL has one satellite,
                                                  TR has two, BL and BR none
    BL ●                                  ● BR

The layout below must match drawDeskMarks() in web/index.html. Positions are
in DESK HEIGHTS from the top-left corner (the page's height is 1, its width
is the aspect ratio), so the dots stay round on any shape of projection.

Run it on its own to see what it finds, camera only:

    python bridge/desk_marks.py --preview

The heavy lifting is OpenCV; the pattern matching is plain Python, so
tests/test_desk_marks.py can check it on painted frames.
"""

import argparse
import math
import sys
from pathlib import Path

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

if __package__:
    from bridge import camera
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from bridge import camera


# ------------------------------------------------------------- the layout --
# Keep in step with DESK_MARKS in web/index.html.

INSET = 0.06          # corner dot centres, in from both edges
DOT_RADIUS = 0.022
SATELLITE_RADIUS = 0.010
SATELLITE_GAP = 0.07   # satellite centres, spaced along the top edge towards the middle

DEFAULT_ASPECT = 16 / 9


def layout(aspect=DEFAULT_ASPECT):
    """Every mark's centre in desk coordinates (0 to 1 both ways).

    {"TL": (x, y), "TR": ..., "BR": ..., "BL": ..., "TL1": ..., "TR1": ..., "TR2": ...}
    """
    def desk(x_heights, y_heights):
        return (x_heights / aspect, y_heights)

    right = aspect - INSET
    bottom = 1 - INSET
    return {
        "TL": desk(INSET, INSET),
        "TR": desk(right, INSET),
        "BR": desk(right, bottom),
        "BL": desk(INSET, bottom),
        "TL1": desk(INSET + SATELLITE_GAP, INSET),
        "TR1": desk(right - SATELLITE_GAP, INSET),
        "TR2": desk(right - 2 * SATELLITE_GAP, INSET),
    }


# ------------------------------------------------------------ the finding --

# A spot counts as a dot when it is this much brighter than its surroundings
# (0-255) and roughly round.
BRIGHTER_BY = 40
MIN_DOT_PIXELS = 5
ROUNDNESS = 0.55          # 4*pi*area / perimeter^2: 1 for a circle
SATELLITE_SIZE = (0.25, 0.75)     # a satellite's radius as a share of its corner dot's
# Where satellites sit, in corner-dot radii from their corner dot. The layout
# puts the first at SATELLITE_GAP / DOT_RADIUS = 3.2 and TR's second at 6.4;
# the windows are wide for a tilted camera.
NEAR_SATELLITE = (2.1, 4.4)
FAR_SATELLITE = (4.8, 8.4)
IN_A_ROW = math.radians(15)       # TR's two satellites point the same way within this
CORNER_SIZE = (0.55, 1.8)         # BL/BR's radius compared with TL/TR's
MAX_FIT_ERROR = 0.35              # satellites' miss, in corner-dot radii, to trust a fit


class Dot:
    def __init__(self, x, y, radius):
        self.x, self.y, self.radius = float(x), float(y), float(radius)

    def gap(self, other):
        return math.hypot(self.x - other.x, self.y - other.y)


def find_dots(frame):
    """Every small, bright, round spot in a camera frame."""
    grey = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    size = max(grey.shape[:2])
    # The surroundings: a wide blur. A dot is a spot well above it.
    sigma = max(4.0, size / 60)
    around = cv2.GaussianBlur(grey, (0, 0), sigma)
    lift = cv2.subtract(grey, around)
    _, bright = cv2.threshold(lift, BRIGHTER_BY, 255, cv2.THRESH_BINARY)

    contours, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    dots = []
    for contour in contours:
        area = cv2.contourArea(contour)
        pixels = max(area, len(contour))
        if pixels < MIN_DOT_PIXELS:
            continue
        perimeter = cv2.arcLength(contour, True)
        if area > 12 and 4 * math.pi * area / max(perimeter * perimeter, 1) < ROUNDNESS:
            continue                     # a line, a letter, a bracket: not a dot
        moments = cv2.moments(contour)
        if moments["m00"] > 0:
            x, y = moments["m10"] / moments["m00"], moments["m01"] / moments["m00"]
        else:
            x, y = contour.reshape(-1, 2).mean(axis=0)
        dots.append(Dot(x, y, math.sqrt(max(area, 1) / math.pi)))
    return dots


def _satellites(corner, dots, reach):
    """Dots the right size to be satellites of `corner`, `reach` radii away."""
    low, high = SATELLITE_SIZE
    near, far = reach
    return [d for d in dots if d is not corner
            and low * corner.radius <= d.radius <= high * corner.radius
            and near * corner.radius <= d.gap(corner) <= far * corner.radius]


def _same_way(corner, a, b):
    """True when a and b lie in the same direction from corner."""
    angle_a = math.atan2(a.y - corner.y, a.x - corner.x)
    angle_b = math.atan2(b.y - corner.y, b.x - corner.x)
    turn = abs((angle_a - angle_b + math.pi) % (2 * math.pi) - math.pi)
    return turn <= IN_A_ROW


def match_marks(dots, aspect=DEFAULT_ASPECT):
    """Pick the marks out of a list of dots: {"TL": Dot, ...} or None.

    TL is a big dot with one satellite next to it; TR a big dot with two in a
    row. Stray specks nearby do not matter: every arrangement that could be
    the marks is tried, and the one that fits best wins - the four corners
    must predict where the satellites really are.
    """
    tl_options, tr_options = [], []
    for dot in dots:
        nears = _satellites(dot, dots, NEAR_SATELLITE)
        fars = _satellites(dot, dots, FAR_SATELLITE)
        for near in nears:
            in_row = [far for far in fars if _same_way(dot, near, far)]
            for far in in_row:
                tr_options.append((dot, near, far))
            if not in_row:
                tl_options.append((dot, near))
            else:
                # A TL with a speck behind its satellite still counts as TL.
                tl_options.append((dot, near))
    if not tl_options or not tr_options:
        return None

    marks_at = layout(aspect)
    best = None
    for tl, tl1 in tl_options:
        for tr, tr1, tr2 in tr_options:
            if len({id(tl), id(tl1), id(tr), id(tr1), id(tr2)}) < 5:
                continue
            size = (tl.radius + tr.radius) / 2
            low, high = CORNER_SIZE
            used = {id(tl), id(tl1), id(tr), id(tr1), id(tr2)}
            others = [d for d in dots if id(d) not in used
                      and low * size <= d.radius <= high * size]
            for bl in others:
                for br in others:
                    if bl is br:
                        continue
                    found = {"TL": tl, "TR": tr, "BL": bl, "BR": br,
                             "TL1": tl1, "TR1": tr1, "TR2": tr2}
                    error = _fit_error(found, marks_at, size)
                    if error is not None and (best is None or error < best[0]):
                        best = (error, found)

    if best is None or best[0] > MAX_FIT_ERROR:
        return None
    return best[1]


def _fit_error(found, marks_at, size):
    """How badly the four corners predict the satellites, in corner-dot radii."""
    corners = ("TL", "TR", "BR", "BL")
    src = np.float32([marks_at[c] for c in corners])
    dst = np.float32([(found[c].x, found[c].y) for c in corners])
    # The four must make a proper four-sided shape - convex, not a bow tie -
    # going round the same way as on the desk.
    if not _convex(dst) or _signed_area(dst) * _signed_area(src) <= 0:
        return None
    try:
        desk_to_image = cv2.getPerspectiveTransform(src, dst)
    except cv2.error:
        return None
    worst = 0.0
    for name in ("TL1", "TR1", "TR2"):
        x, y = marks_at[name]
        px, py, w = desk_to_image @ np.array([x, y, 1.0])
        if abs(w) < 1e-9:
            return None
        miss = math.hypot(px / w - found[name].x, py / w - found[name].y)
        worst = max(worst, miss / max(size, 1.0))
    return worst


def _convex(points):
    """True when the corners, in order, turn the same way at every corner."""
    turns = []
    for i in range(len(points)):
        ax, ay = points[i - 2]
        bx, by = points[i - 1]
        cx, cy = points[i]
        turns.append((bx - ax) * (cy - by) - (by - ay) * (cx - bx))
    return all(t > 0 for t in turns) or all(t < 0 for t in turns)


def _signed_area(points):
    total = 0.0
    for i in range(len(points)):
        x1, y1 = points[i - 1]
        x2, y2 = points[i]
        total += x1 * y2 - x2 * y1
    return total / 2


def homography_from_marks(found, aspect=DEFAULT_ASPECT):
    """Camera pixels -> desk coordinates, from all seven marks (least squares)."""
    marks_at = layout(aspect)
    names = sorted(found)
    image = np.float64([(found[n].x, found[n].y) for n in names])
    desk = np.float64([marks_at[n] for n in names])
    matrix, _ = cv2.findHomography(image, desk, 0)
    return matrix


# ------------------------------------------------------------ frame to frame --

# Hold on to the last good homography this long when the marks go missing
# (a hand over a corner, a blurry frame mid-move).
HOLD_SECONDS = 0.5
# Below this much movement (pixels) the marks are treated as still and
# smoothed, which takes out the jitter; above it they are followed at once.
STILL_PIXELS = 1.5
STILL_SMOOTHING = 0.3


class MarkTracker:
    """Finds the marks frame after frame and keeps a steady homography.

    update(frame, now) returns camera pixels -> desk coordinates, or None
    when the marks have been missing for longer than HOLD_SECONDS.
    """

    def __init__(self, aspect=DEFAULT_ASPECT):
        self.aspect = aspect
        self.matrix = None
        self.found = None          # {"TL": (x, y), ...} as last used
        self.seen_at = None
        self.dots = []             # every dot in the last frame, for the camera view
        self.lost = True

    def set_aspect(self, aspect):
        if aspect and aspect > 0 and abs(aspect - self.aspect) > 1e-3:
            self.aspect = float(aspect)
            self.matrix = None
            self.found = None

    def update(self, frame, now):
        self.dots = find_dots(frame)
        marks = match_marks(self.dots, self.aspect)

        if marks is None:
            if self.seen_at is None or now - self.seen_at > HOLD_SECONDS:
                self.matrix = None
                self.found = None
                self.lost = True
            return self.matrix

        points = {name: (dot.x, dot.y) for name, dot in marks.items()}
        if self.found is not None:
            moved = max(math.hypot(points[n][0] - self.found[n][0],
                                   points[n][1] - self.found[n][1]) for n in points)
            if moved < STILL_PIXELS:
                points = {n: (self.found[n][0] + STILL_SMOOTHING * (points[n][0] - self.found[n][0]),
                              self.found[n][1] + STILL_SMOOTHING * (points[n][1] - self.found[n][1]))
                          for n in points}

        self.found = points
        self.seen_at = now
        self.lost = False
        self.matrix = homography_from_marks(
            {n: Dot(x, y, 1) for n, (x, y) in points.items()}, self.aspect)
        return self.matrix


# ------------------------------------------------------------------- main --

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--camera", default=camera.DEFAULT_CAMERA)
    parser.add_argument("--aspect", type=float, default=DEFAULT_ASPECT)
    parser.add_argument("--preview", action="store_true", help="show a camera window")
    args = parser.parse_args(argv)
    if cv2 is None:
        print("OpenCV is not installed. Run: python -m pip install -r requirements.txt")
        return 1

    capture = cv2.VideoCapture(camera.resolve(args.camera), cv2.CAP_DSHOW
                               if sys.platform == "win32" else cv2.CAP_ANY)
    tracker = MarkTracker(args.aspect)
    import time
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        matrix = tracker.update(frame, time.perf_counter())
        picture = draw_marks(frame, tracker)
        if args.preview:
            cv2.imshow("Jarvis desk marks (q quits)", picture)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
        else:
            print("found" if matrix is not None else "lost", len(tracker.dots), "dots")
    capture.release()
    cv2.destroyAllWindows()
    return 0


def draw_marks(picture, tracker):
    """The camera picture with the dots, the marks and the projection's edge."""
    picture = picture.copy()
    for dot in tracker.dots:
        cv2.circle(picture, (int(dot.x), int(dot.y)), int(dot.radius) + 3, (0, 165, 255), 1)
    if tracker.found:
        for name, (x, y) in tracker.found.items():
            cv2.circle(picture, (int(x), int(y)), 5, (80, 220, 80), -1)
            cv2.putText(picture, name, (int(x) + 6, int(y) - 6),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (80, 220, 80), 1)
    if tracker.matrix is not None:
        back = np.linalg.inv(tracker.matrix)
        edge = []
        for x, y in ((0, 0), (1, 0), (1, 1), (0, 1)):
            px, py, w = back @ np.array([x, y, 1.0])
            edge.append((int(px / w), int(py / w)))
        cv2.polylines(picture, [np.int32(edge)], True, (255, 255, 255), 2)
    text = "marks: lost - is the Desk screen on the projector?" if tracker.lost else "marks: found"
    cv2.rectangle(picture, (0, 0), (picture.shape[1], 26), (0, 0, 0), -1)
    cv2.putText(picture, text, (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    return picture


if __name__ == "__main__":
    sys.exit(main())
