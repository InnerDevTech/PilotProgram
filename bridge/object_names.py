"""Names for the things on the desk, kept in objects.json.

The object sensor (object_tracker.py) finds anything on the desk, but it
only knows THAT something is there - it gives it a number, not a name. This
file is how names get in: click an object on the Desk screen, type a name,
and it is saved here with what the object looks like (its size and colour).
From then on, anything that looks like that gets the name, so a mug is still
"Mug" after it is picked up and put down, or after the bridge restarts.

This plays the part of the plan's objects.json (Sprint 3), where marker IDs
were mapped to names. With no markers, an object is known by its looks.

    objects.json:
    {"objects": [
        {"name": "Mug", "size": 0.031, "colour": [52, 61, 140]},
        ...
    ]}

size    the object's area as a fraction of the desk's area, so it means the
        same thing wherever the camera is - only roughly, so re-name an
        object after the camera moves a lot (the stand, the arm)
colour  its average colour, blue-green-red, 0 to 255 each

Pure logic: no camera and no OpenCV, so tests/test_object_names.py can check
all of it with made-up objects. You can also edit objects.json by hand -
change a name, or delete a line to forget it.
"""

import json
from pathlib import Path

# Next to calibration.json, in the project root.
DEFAULT_NAMES_PATH = Path(__file__).resolve().parent.parent / "objects.json"

# How alike two things must be to count as the same object. A little looser
# than the tracker's own "looks alike" test, because a name is matched across
# sessions: the light, and where on the desk the object sits, both change.
SAME_SIZE = 0.4            # sizes within 40% of each other
SAME_COLOUR = 45           # average colours this close, per channel

MAX_NAME_LENGTH = 30


class Looks:
    """What one object looks like right now: its number, size and colour."""

    def __init__(self, obj_id, size, colour=None):
        self.id = obj_id
        self.size = float(size)
        self.colour = tuple(float(c) for c in colour) if colour is not None else None


def looks_alike(size_a, colour_a, size_b, colour_b,
                same_size=SAME_SIZE, same_colour=SAME_COLOUR):
    """True when two size-and-colour pairs could be the same object."""
    small, large = sorted((float(size_a), float(size_b)))
    if large <= 0 or small / large < 1 - same_size:
        return False
    if colour_a is not None and colour_b is not None:
        if max(abs(a - b) for a, b in zip(colour_a, colour_b)) > same_colour:
            return False
    return True


def _difference(size_a, colour_a, size_b, colour_b):
    """How different two looks are, for picking the closest. 0 is identical."""
    small, large = sorted((float(size_a), float(size_b)))
    size_gap = 1 - small / large if large > 0 else 1.0
    colour_gap = 0.0
    if colour_a is not None and colour_b is not None:
        colour_gap = max(abs(a - b) for a, b in zip(colour_a, colour_b)) / 255.0
    return size_gap + colour_gap


def clean_name(text):
    """A name as it will be saved: trimmed, one line, not too long."""
    text = " ".join(str(text or "").split())
    return text[:MAX_NAME_LENGTH]


class NameBook:
    """The saved names, and which object on the desk has which one.

    label() is called with every frame's objects and answers {id: name}.
    Once an object has a name it keeps it for as long as it keeps its number,
    so a name does not flicker when the light or a hand changes how big the
    object looks for a moment. Each name goes to one object at a time.
    """

    def __init__(self, path=DEFAULT_NAMES_PATH):
        self.path = Path(path) if path is not None else None
        self.entries = []          # [{"name", "size", "colour"}]
        self._given = {}           # object number -> name, while it is on the desk
        self.problem = None        # why objects.json could not be read, if it could not
        self.load()

    # ---- the file ----

    def load(self):
        self.entries = []
        if self.path is None or not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for item in data.get("objects", []):
                name = clean_name(item.get("name"))
                size = float(item["size"])
                colour = item.get("colour")
                if colour is not None:
                    colour = [float(c) for c in colour][:3]
                if name and size > 0:
                    self.entries.append({"name": name, "size": size, "colour": colour})
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            # A hand-edit gone wrong must not stop the desk: start with no
            # names, say why, and leave the file alone until the next save.
            self.entries = []
            self.problem = "objects.json could not be read ({}), so no names are loaded".format(error)

    def save(self):
        if self.path is None:
            return
        data = {"objects": [
            {"name": e["name"], "size": round(e["size"], 5),
             "colour": [round(c) for c in e["colour"]] if e["colour"] is not None else None}
            for e in self.entries]}
        self.path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    # ---- naming ----

    def name(self, looks, name):
        """Give the object `looks` (a Looks) a name, and save it.

        A name already used by something else moves to this object - names
        are unique. An empty name forgets this object's name. Returns the
        name as saved, or "" when it was forgotten.
        """
        name = clean_name(name)

        # Forget whatever this object was called, and anything else that
        # has the new name.
        old = self._given.pop(looks.id, None)
        self.entries = [e for e in self.entries
                        if e["name"] != name and e["name"] != old]
        self._given = {n: given for n, given in self._given.items() if given != name}

        if name:
            self.entries.append({"name": name, "size": looks.size,
                                 "colour": list(looks.colour) if looks.colour else None})
            self._given[looks.id] = name
        self.save()
        return name

    def label(self, objects):
        """{object number: name} for this frame's objects (a list of Looks).

        Objects that already have a name keep it. The rest are matched
        against the saved names by size and colour, closest pairs first.
        """
        here = {obj.id for obj in objects}
        known = {e["name"] for e in self.entries}
        # Objects that went away, or names that were deleted, are let go.
        self._given = {n: name for n, name in self._given.items()
                       if n in here and name in known}

        taken = set(self._given.values())
        pairs = []
        for obj in objects:
            if obj.id in self._given:
                continue
            for entry in self.entries:
                if entry["name"] in taken:
                    continue
                if looks_alike(obj.size, obj.colour, entry["size"], entry["colour"]):
                    gap = _difference(obj.size, obj.colour, entry["size"], entry["colour"])
                    pairs.append((gap, obj.id, entry["name"]))

        for _, obj_id, name in sorted(pairs, key=lambda p: p[0]):
            if obj_id in self._given or name in taken:
                continue
            self._given[obj_id] = name
            taken.add(name)

        return dict(self._given)
