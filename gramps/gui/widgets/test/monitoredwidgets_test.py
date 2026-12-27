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

"""Unittest for monitoredwidgets.py and wrapbox.py"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest
from unittest.mock import MagicMock

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import Gdk
from gi.repository import Gtk

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Person, Tag
from gramps.gui.widgets import MonitoredRadioButtons, MonitoredTagList
from gramps.gui.widgets.wrapbox import WrapBox


# -------------------------------------------------------------------------
#
# TestTagList
#
# -------------------------------------------------------------------------
class TestTagList(unittest.TestCase):
    """
    Tests for the tags shown and chosen in an editor.
    """

    def setUp(self) -> None:
        """
        Create a person having two of three tags.
        """
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.addCleanup(self.db.close)
        self.handles = []
        with DbTxn("test", self.db) as trans:
            for name in ("Alpha", "Beta", "Gamma"):
                tag = Tag()
                tag.set_name(name)
                self.handles.append(self.db.add_tag(tag, trans))
        self.person = Person()
        self.person.set_tag_list([self.handles[0], self.handles[2]])
        self.window = Gtk.Window()
        self.addCleanup(self.window.destroy)

    def make_list(self, readonly: bool = False) -> MonitoredTagList:
        """
        Create the widgets for the tags of the person.
        """
        hbox = Gtk.Box()
        box = Gtk.Box()
        button = Gtk.Button()
        hbox.add(box)
        hbox.add(button)
        self.window.add(hbox)
        return MonitoredTagList(
            box,
            button,
            self.person.set_tag_list,
            self.person.get_tag_list,
            self.db,
            MagicMock(),
            [],
            readonly,
        )

    @staticmethod
    def shown(tags: MonitoredTagList) -> list[str]:
        """
        Return the names of the tags shown.
        """
        return [chip.get_children()[0].get_text() for chip in tags.box.get_children()]

    def test_remove(self) -> None:
        """
        A tag is removed with its own button.
        """
        tags = self.make_list()
        self.assertEqual(self.shown(tags), ["Alpha", "Gamma"])
        tags.box.get_children()[0].get_children()[1].clicked()
        self.assertEqual(self.shown(tags), ["Gamma"])
        self.assertEqual(self.person.get_tag_list(), [self.handles[2]])

    def test_choose(self) -> None:
        """
        Tags are added and removed in the list, keeping their order.
        """
        tags = self.make_list()
        tags.button.clicked()
        self.assertEqual(
            [check.get_active() for check in tags.checks], [True, False, True]
        )
        tags.checks[1].set_active(True)
        self.assertEqual(self.person.get_tag_list(), self.handles)
        self.assertEqual(self.shown(tags), ["Alpha", "Beta", "Gamma"])
        tags.checks[0].set_active(False)
        self.assertEqual(self.person.get_tag_list(), self.handles[1:])

    def test_search(self) -> None:
        """
        The list only shows the tags searched for, Enter chooses the first.
        """
        tags = self.make_list()
        tags.button.clicked()
        assert tags.popover
        search = tags.popover.get_child().get_children()[0]
        search.set_text("ET")
        search.emit("activate")
        self.assertEqual(
            [check.get_visible() for check in tags.checks], [False, True, False]
        )
        self.assertEqual(self.person.get_tag_list(), self.handles)

    def test_enter_without_search(self) -> None:
        """
        Enter does not change anything if no text was typed.
        """
        tags = self.make_list()
        tags.button.clicked()
        assert tags.popover
        tags.popover.get_child().get_children()[0].emit("activate")
        self.assertEqual(self.shown(tags), ["Alpha", "Gamma"])

    def test_readonly(self) -> None:
        """
        The tags cannot be changed in a read only database.
        """
        tags = self.make_list(readonly=True)
        self.assertFalse(tags.button.get_sensitive())
        for chip in tags.box.get_children():
            self.assertEqual(len(chip.get_children()), 1)


# -------------------------------------------------------------------------
#
# TestRadioButtons
#
# -------------------------------------------------------------------------
class TestRadioButtons(unittest.TestCase):
    """
    Tests for choosing a value with a row of buttons.
    """

    def setUp(self) -> None:
        """
        Create the buttons for the gender of a person.
        """
        self.person = Person()
        self.person.set_gender(Person.MALE)
        self.changed = MagicMock()
        self.box = Gtk.Box()
        self.buttons = MonitoredRadioButtons(
            self.box,
            self.person.set_gender,
            self.person.get_gender,
            (("female", Person.FEMALE), ("male", Person.MALE)),
            changed=self.changed,
        )

    def test_initial_value(self) -> None:
        """
        The value of the object is chosen without changing the object.
        """
        self.assertTrue(self.buttons.buttons[Person.MALE].get_active())
        self.assertEqual(self.person.get_gender(), Person.MALE)
        self.changed.assert_not_called()

    def test_choose(self) -> None:
        """
        The value is stored once if another button is clicked.
        """
        self.buttons.buttons[Person.FEMALE].clicked()
        self.assertEqual(self.person.get_gender(), Person.FEMALE)
        self.changed.assert_called_once_with()


# -------------------------------------------------------------------------
#
# TestWrapBox
#
# -------------------------------------------------------------------------
class TestWrapBox(unittest.TestCase):
    """
    Tests for the lines of a box.
    """

    def test_lines(self) -> None:
        """
        A widget that does not fit goes to the next line.
        """
        box = WrapBox(spacing=5)
        for width in (40, 50, 60):
            child = Gtk.DrawingArea()
            child.set_size_request(width, 10)
            box.add(child)
        box.show_all()
        self.assertEqual(tuple(box.get_preferred_width()), (60, 160))
        self.assertEqual(box.get_preferred_height_for_width(160)[0], 10)
        self.assertEqual(box.get_preferred_height_for_width(100)[0], 25)
        self.assertEqual(box.get_preferred_height_for_width(60)[0], 40)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = 7, 3, 100, 25
        box.size_allocate(rect)
        places = [child.get_allocation() for child in box.get_children()]
        self.assertEqual(
            [(place.x, place.y) for place in places], [(7, 3), (52, 3), (7, 18)]
        )

    def test_empty(self) -> None:
        """
        A box without widgets needs no space.
        """
        box = WrapBox()
        self.assertEqual(tuple(box.get_preferred_width()), (0, 0))
        self.assertEqual(box.get_preferred_height_for_width(50)[0], 0)


if __name__ == "__main__":
    unittest.main()
