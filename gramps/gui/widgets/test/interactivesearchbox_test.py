#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2026  sbtegze
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, see <https://www.gnu.org/licenses/>.
#


"""
Unittest for the interactive search in lists and trees
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import Gtk

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gui.widgets.interactivesearchbox import InteractiveSearchBox


# -------------------------------------------------------------------------
#
# InteractiveSearchBoxTest
#
# -------------------------------------------------------------------------
class InteractiveSearchBoxTest(unittest.TestCase):
    """
    Test which rows are found.
    """

    def setUp(self) -> None:
        """
        Create a tree of people grouped by surname.
        """
        self.model = Gtk.TreeStore(str)
        for surname, names in (
            ("Kiss", ("Kiss, Anna", "Kiss, Bela Nagy")),
            ("Nagy", ("Nagy, Adam", "Nagy, Janos Bela")),
        ):
            group = self.model.append(None, [surname])
            for name in names:
                self.model.append(group, [name])
        self.tree = Gtk.TreeView(model=self.model)
        self.tree.set_search_column(0)
        self.box = InteractiveSearchBox(self.tree)

    def find(self, text: str) -> list[str]:
        """
        Return the values of the rows found.
        """
        return [self.model[path][0] for path in self.box.find_rows(text)]

    def test_start_comes_first(self) -> None:
        """
        Rows starting with the text come before the others.
        """
        self.assertEqual(
            self.find("nagy"),
            ["Nagy", "Nagy, Adam", "Nagy, Janos Bela", "Kiss, Bela Nagy"],
        )

    def test_any_part(self) -> None:
        """
        The text can be anywhere, also inside a word.
        """
        self.assertEqual(self.find("BELA"), ["Kiss, Bela Nagy", "Nagy, Janos Bela"])
        self.assertEqual(self.find("dam"), ["Nagy, Adam"])

    def test_words_in_any_order(self) -> None:
        """
        All words have to be found, but the order and the comma do not matter.
        """
        for text in ("nagy janos", "bela janos", "janos nagy "):
            self.assertEqual(self.find(text), ["Nagy, Janos Bela"])
        self.assertEqual(self.find("nagy, j"), ["Nagy, Janos Bela"])
        self.assertEqual(self.find("anna nagy"), [])

    def test_no_words(self) -> None:
        """
        Spaces alone find nothing.
        """
        self.assertEqual(self.find(" "), [])

    def test_select_match(self) -> None:
        """
        The matches are selected one by one, opening their groups.
        """
        self.assertTrue(self.box.select_match("bela", 1))
        self.assertEqual(self.tree.get_cursor()[0].to_string(), "0:1")
        self.assertTrue(self.tree.row_expanded(Gtk.TreePath("0")))
        self.assertTrue(self.box.select_match("bela", 2))
        self.assertEqual(self.tree.get_cursor()[0].to_string(), "1:1")
        self.assertFalse(self.box.select_match("bela", 3))

    def test_empty_model(self) -> None:
        """
        Nothing is found in an empty list.
        """
        self.model.clear()
        self.assertFalse(self.box.select_match("a", 1))


if __name__ == "__main__":
    unittest.main()
