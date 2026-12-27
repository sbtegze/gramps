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

"""Unittest for selectperson.py"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest
from typing import Any
from unittest.mock import MagicMock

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
from gramps.gen.config import config
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.dbstate import DbState
from gramps.gen.lib import Person, Surname
from gramps.gui.managedwindow import GrampsWindowManager
from gramps.gui.selectors.selectperson import SelectPerson

WIDTHS = "spacing.selectperson"


# -------------------------------------------------------------------------
#
# TestSelectPerson
#
# -------------------------------------------------------------------------
class TestSelectPerson(unittest.TestCase):
    """
    Tests for the groups and the column widths of the person selector.
    """

    def setUp(self) -> None:
        """
        Create a database with two small families and a large one.
        """
        if not config.is_set(WIDTHS):
            config.register(WIDTHS, [])
        self.addCleanup(config.set, WIDTHS, config.get(WIDTHS))
        config.set(WIDTHS, [])
        self.dbstate = DbState()
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.dbstate.change_database(self.db)
        self.uistate = MagicMock(window=Gtk.Window())
        self.uistate.gwm = GrampsWindowManager(MagicMock())
        with DbTxn("test", self.db) as trans:
            for name, count in (("Smith", 2), ("Smithers", 2), ("Large", 60)):
                for _index in range(count):
                    person = Person()
                    surname = Surname()
                    surname.set_surname(name)
                    person.get_primary_name().add_surname(surname)
                    self.db.add_person(person, trans)

    def tearDown(self) -> None:
        """
        Close the database.
        """
        self.process_events()
        self.db.close()

    @staticmethod
    def process_events() -> None:
        """
        Let Gtk handle the waiting events.
        """
        while Gtk.events_pending():
            Gtk.main_iteration()

    def get_open_groups(self, search: str) -> list[bool]:
        """
        Search for a name and return whether each group is open.
        """
        selector: Any = SelectPerson(
            self.dbstate, self.uistate, search_or_filter=(0, search)
        )
        self.process_events()
        result = [selector.tree.row_expanded(row.path) for row in selector.model]
        selector.close()
        return result

    def test_open_groups(self) -> None:
        """
        A single group is opened, more groups only if all rows fit.
        """
        self.assertEqual(self.get_open_groups("Large"), [True])
        self.assertEqual(self.get_open_groups("Smith"), [True, True])
        self.assertEqual(self.get_open_groups(""), [False, False, False])
        self.assertEqual(self.get_open_groups("nobody"), [])

    def test_closed_before_drawn(self) -> None:
        """
        The widths are not saved if the columns were not drawn yet.
        """
        SelectPerson(self.dbstate, self.uistate).close()
        self.process_events()
        self.assertEqual(config.get(WIDTHS), [])

    def test_widths_are_kept(self) -> None:
        """
        A changed width is saved and restored.
        """
        for width in (123, 123):
            selector: Any = SelectPerson(self.dbstate, self.uistate)
            if not config.get(WIDTHS):
                selector.tree.get_column(0).set_fixed_width(width)
            self.process_events()
            self.assertAlmostEqual(
                selector.tree.get_column(0).get_width(), width, delta=1
            )
            selector.close()
            self.process_events()

    def test_minimal_widths_are_ignored(self) -> None:
        """
        Widths that were saved before the columns were drawn are not restored.
        """
        config.set(WIDTHS, [2] * 8)
        selector: Any = SelectPerson(self.dbstate, self.uistate)
        self.process_events()
        self.assertEqual(selector.tree.get_column(0).get_width(), 250)
        selector.close()


if __name__ == "__main__":
    unittest.main()
