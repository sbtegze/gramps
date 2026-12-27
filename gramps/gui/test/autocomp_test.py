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

"""Unittest for autocomp.py"""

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
from gramps.gen.lib import NameType
from gramps.gui.autocomp import StandardCustomSelector, fill_combo, fill_entry


# -------------------------------------------------------------------------
#
# TestCompletion
#
# -------------------------------------------------------------------------
class TestCompletion(unittest.TestCase):
    """
    Tests for the values suggested while typing.
    """

    @staticmethod
    def suggested(entry: Gtk.Entry, text: str) -> list[str]:
        """
        Type a text and return the values suggested.
        """
        entry.set_text(text)
        return [row[0] for row in entry.get_completion().get_model()]

    def test_text_inside_value(self) -> None:
        """
        A value is found by any part of it, but its beginning comes first.
        """
        entry = Gtk.Entry()
        fill_entry(entry, ["Blacksmith", "Jones", "McSmith", "Smith", ""])
        self.assertEqual(
            self.suggested(entry, "smith"), ["Smith", "Blacksmith", "McSmith"]
        )
        self.assertEqual(self.suggested(entry, "BLACK"), ["Blacksmith"])

    def test_accents(self) -> None:
        """
        The case of letters with accents is ignored too.
        """
        entry = Gtk.Entry()
        fill_entry(entry, ["Élise Ősz"])
        self.assertEqual(self.suggested(entry, "ősz"), ["Élise Ősz"])

    def test_nothing_found(self) -> None:
        """
        Nothing is suggested for an unknown text or for no text.
        """
        entry = Gtk.Entry()
        fill_entry(entry, ["Smith"])
        for text in ("x", " ", ""):
            self.assertEqual(self.suggested(entry, text), [])

    def test_combo(self) -> None:
        """
        A combo box suggests values, but still lists all of them.
        """
        combo = Gtk.ComboBox(has_entry=True)
        fill_combo(combo, ["One", "Two", ""])
        self.assertEqual(self.suggested(combo.get_child(), "w"), ["Two"])
        self.assertEqual(len(combo.get_model()), 2)

    def test_choose_suggested_type(self) -> None:
        """
        A suggested type is the predefined one, any other text is custom.
        """
        selector = StandardCustomSelector(
            NameType().get_map(), None, NameType.CUSTOM, NameType.BIRTH
        )
        entry = selector.selector.get_child()
        married = str(NameType(NameType.MARRIED))
        self.assertIn(married, self.suggested(entry, married[2:5]))
        completion = entry.get_completion()
        model = completion.get_model()
        row = next(row.iter for row in model if row[0] == married)
        completion.emit("match-selected", model, row)
        self.assertEqual(selector.get_values(), (NameType.MARRIED, married))
        entry.set_text("Stage")
        self.assertEqual(selector.get_values(), (NameType.CUSTOM, "Stage"))


if __name__ == "__main__":
    unittest.main()
