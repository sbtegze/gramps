#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2026       sbtegze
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
# You should have received a copy of the GNU General Public License along
# with this program; if not, see <https://www.gnu.org/licenses/>.
#

"""Unittest for mergeperson.py"""

# -------------------------------------------------------------------------
#
# Python modules
#
# -------------------------------------------------------------------------
import unittest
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
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.dbstate import DbState
from gramps.gen.lib import Date, Event, EventRef, EventType, Person
from gramps.gen.merge.personcomparison import LEFT, RIGHT
from gramps.gen.types import PersonHandle
from gramps.gui.managedwindow import GrampsWindowManager
from gramps.gui.merge import MergePerson


# -------------------------------------------------------------------------
#
# MergePersonTest
#
# -------------------------------------------------------------------------
class MergePersonTest(unittest.TestCase):
    """
    Tests for the window that merges two persons.
    """

    def setUp(self) -> None:
        """
        Open the window for two persons.
        """
        self.dbstate = DbState()
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.addCleanup(self.db.close)
        self.dbstate.change_database(self.db)
        uistate = MagicMock(window=Gtk.Window())
        uistate.gwm = GrampsWindowManager(MagicMock())
        self.handles: list[PersonHandle] = []
        with DbTxn("test", self.db) as trans:
            for given in ("Anna", "Maria"):
                person = Person()
                person.get_primary_name().set_first_name(given)
                for event_type, year in (
                    (EventType.BIRTH, 1800),
                    (EventType.BAPTISM, 1801),
                ):
                    event = Event()
                    event.set_type(EventType(event_type))
                    event.set_date_object(Date(year + len(self.handles)))
                    event_ref = EventRef()
                    event_ref.ref = self.db.add_event(event, trans)
                    if event_type == EventType.BIRTH:
                        person.set_birth_ref(event_ref)
                    else:
                        person.add_event_ref(event_ref)
                self.handles.append(self.db.add_person(person, trans))
        self.update = MagicMock()
        self.window = MergePerson(
            self.dbstate,
            uistate,
            [],
            self.handles[LEFT],
            self.handles[RIGHT],
            self.update,
        )
        while Gtk.events_pending():
            Gtk.main_iteration()

    def test_same_height(self) -> None:
        """
        The buttons of the two sides are at the same height.
        """
        buttons = list(self.window.item_buttons.values())
        for left, right in list(self.window.single_buttons.values()) + [buttons[-2:]]:
            self.assertEqual(left.get_allocation().y, right.get_allocation().y)
            self.assertLess(left.get_allocation().x, right.get_allocation().x)
        self.window.close()

    def test_survivor_sets_defaults(self) -> None:
        """
        Choosing the other person chooses its data as well.
        """
        self.window.survivor_buttons[RIGHT].set_active(True)
        self.assertTrue(self.window.id_buttons[RIGHT].get_active())
        for buttons in self.window.single_buttons.values():
            self.assertTrue(buttons[RIGHT].get_active())
        self.window.close()

    def test_same_data_has_no_buttons(self) -> None:
        """
        There is nothing to choose if the data of the persons is the same.
        """
        self.assertEqual(set(self.window.single_buttons), {"primary_name", "birth"})
        self.window.close()

    def test_alternate_name(self) -> None:
        """
        Only the name that is not preferred is offered as an alternate name.
        """
        buttons = self.window.name_buttons
        self.assertFalse(buttons[LEFT].get_sensitive())
        self.assertTrue(buttons[RIGHT].get_sensitive())
        self.window.single_buttons["primary_name"][RIGHT].set_active(True)
        self.assertTrue(buttons[LEFT].get_sensitive())
        self.assertFalse(buttons[RIGHT].get_sensitive())
        self.window.close()

    def test_merge(self) -> None:
        """
        The merged person consists of what was chosen in the window.
        """
        gramps_id = self.db.get_person_from_handle(self.handles[RIGHT]).gramps_id
        self.window.id_buttons[RIGHT].set_active(True)
        self.window.single_buttons["birth"][RIGHT].set_active(True)
        self.window.name_buttons[RIGHT].set_active(False)
        for item, button in self.window.item_buttons.items():
            if item.text == "1801":
                button.set_active(False)
        self.window.cb_merge(MagicMock())
        self.assertEqual(self.db.get_person_handles(), [self.handles[LEFT]])
        person = self.db.get_person_from_handle(self.handles[LEFT])
        self.assertEqual(person.get_gramps_id(), gramps_id)
        self.assertEqual(person.get_primary_name().get_first_name(), "Anna")
        self.assertEqual(person.get_alternate_names(), [])
        birth = self.db.get_event_from_handle(person.get_birth_ref().ref)
        self.assertEqual(birth.get_date_object().get_year(), 1801)
        self.assertEqual(self.db.get_number_of_events(), 2)
        self.update.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
