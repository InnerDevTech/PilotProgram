"""Play a recorded clip back through the object sensor, frame by frame.

Clips are made on the desk page: open the Desk screen, press v for the camera
view, then r. Each lands in recordings/<date and time>/. Playing one back runs
exactly those camera frames - with the same empty-desk photo and the same hand
positions - through bridge/object_tracker.py, so a change to the sensor can be
tried on a real problem moment without being at the desk.

    python bridge/replay_clip.py recordings/2026-11-20_19-30-14
    python bridge/replay_clip.py recordings/2026-11-20_19-30-14 --print
    python bridge/replay_clip.py recordings/2026-11-20_19-30-14 --save replayed

The window shows the same picture as the camera view. Keys: space to pause or
go on, . to step one frame while paused, m for the mask, q to quit.
--print just prints a line per frame. --save writes the annotated frames into
a folder instead of showing them.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

if __package__:
    from bridge import object_tracker
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from bridge import object_tracker


def load(folder):
    """The clip's details, its empty-desk photo (or None) and its calibration."""
    folder = Path(folder)
    info = json.loads((folder / "clip.json").read_text())
    photo = folder / "empty_desk.npz"
    saved = np.load(photo) if photo.exists() else None
    matrix = np.array(info["matrix"]) if info.get("matrix") else None
    return info, saved, matrix


def detector_for(saved, matrix):
    """A detector holding the clip's own empty-desk photo, ready to go."""
    width, height = (int(v) for v in saved["frame_size"])
    detector = object_tracker.ObjectDetector((width, height), matrix)
    model = detector.background
    model._background = saved["background"].astype(np.float32).copy()
    model._sharp = saved["sharp"].astype(np.float32).copy()
    model._texture = object_tracker._contrast(model._sharp, model.window)
    model.capturing = False
    if "known" in saved.files:
        detector.known = saved["known"].copy()
    return detector


def straighten(picture, hands, desk_matrix, size):
    """A moving-camera frame warped onto the desk, as the bridge did it live.

    Returns (picture, valid, hands) in the straightened picture's pixels.
    """
    out_w, out_h = size
    warp = np.array([[out_w, 0, 0], [0, out_h, 0], [0, 0, 1]], float) @ np.asarray(desk_matrix)
    height, width = picture.shape[:2]
    flat = cv2.warpPerspective(picture, warp, (out_w, out_h))
    valid = cv2.warpPerspective(np.full((height, width), 255, np.uint8), warp, (out_w, out_h),
                                flags=cv2.INTER_NEAREST)
    moved = []
    for hand in hands:
        points = []
        for x, y in hand:
            px, py, w = warp @ np.array([x, y, 1.0])
            if abs(w) > 1e-9:
                points.append((px / w, py / w))
        moved.append(points)
    return flat, valid, moved


def frames(folder, info):
    """(frame details, picture, hands) for every frame of the clip."""
    for entry in info["frames"]:
        picture = cv2.imread(str(Path(folder) / entry["file"]))
        hands = [[tuple(point) for point in hand] for hand in entry["hands"]]
        yield entry, picture, hands


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("clip", help="a folder in recordings/")
    parser.add_argument("--print", dest="print_only", action="store_true",
                        help="print a line per frame, no window")
    parser.add_argument("--save", metavar="FOLDER",
                        help="write the annotated frames into FOLDER, no window")
    args = parser.parse_args(argv)

    if cv2 is None:
        print("OpenCV is not installed. Run: python -m pip install -r requirements.txt")
        return 1

    folder = Path(args.clip)
    if not (folder / "clip.json").exists():
        print(f"No clip.json in {folder} - is that a folder from recordings/?")
        return 1

    info, saved, matrix = load(folder)
    if saved is None:
        print("This clip has no empty-desk photo: it was recorded with the Desk "
              "screen closed. Record again with Desk open.")
        return 1

    detector = detector_for(saved, matrix)
    outline = object_tracker._desk_outline(matrix)
    out = Path(args.save) if args.save else None
    if out:
        out.mkdir(parents=True, exist_ok=True)

    window = not args.print_only and out is None
    paused = False
    view = "camera"

    moving = bool(info.get("moving_camera"))
    for number, (entry, picture, hands) in enumerate(frames(folder, info), start=1):
        valid = None
        if moving:
            if entry.get("desk_matrix") is None:
                print(f"frame {number:3d}: marks lost")
                continue
            picture, valid, hands = straighten(picture, hands, entry["desk_matrix"],
                                               detector.frame_size)
        objects = detector.process(picture, hands, now=entry["time"], valid=valid)
        print(f"frame {number:3d}: {len(objects)} object(s) {[o.id for o in objects]}, "
              f"changed {detector.changed_fraction * 100:4.1f}%, "
              f"light x{sum(detector.background.gain) / 3:.2f}, "
              f"grain x{detector.background.texture_gain:.2f}, "
              f"{len(detector.rejects)} thrown away")

        if args.print_only:
            continue

        shown = object_tracker.debug_picture(picture, detector, objects, hands, view, outline)
        cv2.putText(shown, f"frame {number}/{len(info['frames'])}", (10, shown.shape[0] - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        if out:
            cv2.imwrite(str(out / f"replayed_{number:04d}.jpg"), shown)
            continue

        cv2.imshow("Jarvis Desk clip replay", shown)
        while True:
            key = cv2.waitKey(0 if paused else 66) & 0xFF
            if key == ord("q"):
                cv2.destroyAllWindows()
                return 0
            if key == ord(" "):
                paused = not paused
            if key == ord("m"):
                view = "mask" if view == "camera" else "camera"
            if not paused or key == ord("."):
                break

    if window:
        print("End of clip - press any key.")
        cv2.waitKey(0)
        cv2.destroyAllWindows()
    if out:
        print(f"Saved {len(info['frames'])} annotated frames to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
