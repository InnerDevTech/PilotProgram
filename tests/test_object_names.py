"""Tests for bridge/object_names.py: naming objects and finding the names again.

Pure logic - no camera, no OpenCV. Objects are made-up Looks (a number, a
size and a colour), and objects.json goes in a temporary folder.

    python -m pytest tests
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bridge.object_names import Looks, NameBook, clean_name, looks_alike  # noqa: E402

RED_MUG = (40, 40, 160)
BLUE_BOX = (170, 90, 30)


def temp_path():
    return Path(tempfile.mkdtemp()) / "objects.json"


class LooksAlikeTests(unittest.TestCase):

    def test_same_size_and_colour(self):
        self.assertTrue(looks_alike(0.03, RED_MUG, 0.03, RED_MUG))

    def test_a_little_bigger_still_counts(self):
        self.assertTrue(looks_alike(0.03, RED_MUG, 0.04, RED_MUG))

    def test_twice_the_size_does_not(self):
        self.assertFalse(looks_alike(0.03, RED_MUG, 0.06, RED_MUG))

    def test_a_different_colour_does_not(self):
        self.assertFalse(looks_alike(0.03, RED_MUG, 0.03, BLUE_BOX))

    def test_an_unknown_colour_goes_by_size_alone(self):
        self.assertTrue(looks_alike(0.03, None, 0.03, BLUE_BOX))


class CleanNameTests(unittest.TestCase):

    def test_spaces_are_tidied(self):
        self.assertEqual(clean_name("  coffee   mug \n"), "coffee mug")

    def test_long_names_are_cut(self):
        self.assertEqual(len(clean_name("x" * 100)), 30)

    def test_none_is_empty(self):
        self.assertEqual(clean_name(None), "")


class NamingTests(unittest.TestCase):

    def test_a_named_object_is_labelled(self):
        book = NameBook(None)
        mug = Looks(1, 0.03, RED_MUG)
        book.name(mug, "Mug")
        self.assertEqual(book.label([mug]), {1: "Mug"})

    def test_an_unnamed_object_has_no_label(self):
        book = NameBook(None)
        self.assertEqual(book.label([Looks(1, 0.03, RED_MUG)]), {})

    def test_the_name_comes_back_on_a_new_number(self):
        # Picked up and put down far away: the tracker may give it a new
        # number, but it looks the same, so it is still the mug.
        book = NameBook(None)
        book.name(Looks(1, 0.03, RED_MUG), "Mug")
        book.label([])                               # it went away
        self.assertEqual(book.label([Looks(7, 0.032, (45, 38, 150))]), {7: "Mug"})

    def test_something_that_looks_different_is_not_given_the_name(self):
        book = NameBook(None)
        book.name(Looks(1, 0.03, RED_MUG), "Mug")
        book.label([])
        self.assertEqual(book.label([Looks(2, 0.03, BLUE_BOX)]), {})

    def test_a_name_goes_to_one_object_at_a_time(self):
        book = NameBook(None)
        book.name(Looks(1, 0.03, RED_MUG), "Mug")
        book.label([])
        labels = book.label([Looks(2, 0.03, RED_MUG), Looks(3, 0.031, RED_MUG)])
        self.assertEqual(list(labels.values()), ["Mug"])

    def test_the_closest_lookalike_gets_the_name(self):
        book = NameBook(None)
        book.name(Looks(1, 0.03, RED_MUG), "Mug")
        book.label([])
        labels = book.label([Looks(2, 0.038, (60, 50, 140)), Looks(3, 0.03, RED_MUG)])
        self.assertEqual(labels, {3: "Mug"})

    def test_a_name_sticks_while_the_object_keeps_its_number(self):
        # A hand over it makes it look smaller for a moment: no flicker.
        book = NameBook(None)
        book.name(Looks(1, 0.03, RED_MUG), "Mug")
        self.assertEqual(book.label([Looks(1, 0.012, RED_MUG)]), {1: "Mug"})

    def test_renaming_replaces_the_old_name(self):
        book = NameBook(None)
        mug = Looks(1, 0.03, RED_MUG)
        book.name(mug, "Mug")
        book.name(mug, "Coffee")
        self.assertEqual(book.label([mug]), {1: "Coffee"})
        self.assertEqual([e["name"] for e in book.entries], ["Coffee"])

    def test_an_empty_name_forgets_it(self):
        book = NameBook(None)
        mug = Looks(1, 0.03, RED_MUG)
        book.name(mug, "Mug")
        self.assertEqual(book.name(mug, "   "), "")
        self.assertEqual(book.label([mug]), {})
        self.assertEqual(book.entries, [])

    def test_using_a_name_again_moves_it(self):
        book = NameBook(None)
        book.name(Looks(1, 0.03, RED_MUG), "Thing")
        book.name(Looks(2, 0.05, BLUE_BOX), "Thing")
        labels = book.label([Looks(1, 0.03, RED_MUG), Looks(2, 0.05, BLUE_BOX)])
        self.assertEqual(labels, {2: "Thing"})


class FileTests(unittest.TestCase):

    def test_names_are_saved_and_read_back(self):
        path = temp_path()
        NameBook(path).name(Looks(1, 0.03, RED_MUG), "Mug")

        again = NameBook(path)          # the bridge was restarted
        self.assertEqual(again.label([Looks(4, 0.03, RED_MUG)]), {4: "Mug"})

    def test_the_file_is_readable_and_editable(self):
        path = temp_path()
        NameBook(path).name(Looks(1, 0.03, RED_MUG), "Mug")
        data = json.loads(path.read_text())
        self.assertEqual(data["objects"][0]["name"], "Mug")
        self.assertEqual(data["objects"][0]["colour"], [40, 40, 160])

    def test_a_name_deleted_from_the_file_is_gone(self):
        path = temp_path()
        NameBook(path).name(Looks(1, 0.03, RED_MUG), "Mug")
        path.write_text('{"objects": []}')
        self.assertEqual(NameBook(path).label([Looks(1, 0.03, RED_MUG)]), {})

    def test_no_file_means_no_names(self):
        book = NameBook(temp_path())
        self.assertEqual(book.entries, [])
        self.assertIsNone(book.problem)

    def test_a_broken_file_is_reported_not_fatal(self):
        path = temp_path()
        path.write_text("{ this is not json")
        book = NameBook(path)
        self.assertEqual(book.entries, [])
        self.assertIn("objects.json", book.problem)
        self.assertEqual(path.read_text(), "{ this is not json")   # left alone


if __name__ == "__main__":
    unittest.main()
