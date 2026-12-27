#
# Gramps - a GTK+/GNOME based genealogy program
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


"""Unittest for the event place entry of objectentries.py"""

import unittest
from unittest.mock import MagicMock

from gi.repository import Gdk, Gtk

from gramps.gen.config import config
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.dbstate import DbState
from gramps.gen.lib import Event, EventRef, Place, PlaceName, PlaceRef
from gramps.gui.editors.editevent import EditEvent
from gramps.gui.editors.editeventref import EditEventRef
from gramps.gui.managedwindow import GrampsWindowManager


class TestEventPlaceEntry(unittest.TestCase):
    def setUp(self):
        self.set_option(True)
        self.dbstate = DbState()
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.dbstate.change_database(self.db)
        self.uistate = MagicMock(window=Gtk.Window())
        self.uistate.gwm = GrampsWindowManager(MagicMock())
        country = self.add_place("Magyarország")
        city = self.add_place("Budapest", country)
        street = self.add_place("Andrássy út", city)
        self.add_place("Váci út", city)
        self.house = self.add_place("91.", street)
        self.other = self.add_place("91.", self.add_place("Üllői út", city))
        self.add_place("Fő tér", city)
        self.add_place("Fő tér", city)
        self.editor = None

    def tearDown(self):
        if self.editor:
            self.editor.close()
        self.db.close()

    def set_option(self, value):
        """Set the preference, restoring its original value after the test."""
        key = "behavior.simple-event-place"
        self.addCleanup(config.set, key, config.get(key))
        config.set(key, value)

    def add_place(self, name, parent=None):
        place = Place()
        place.set_name(PlaceName(value=name))
        if parent:
            ref = PlaceRef()
            ref.ref = parent
            place.add_placeref(ref)
        with DbTxn("test", self.db) as trans:
            self.db.add_place(place, trans)
        return place.handle

    def open(self, place=None):
        """Open the editor of a new event, return its place field."""
        event = Event()
        event.set_place_handle(place)
        self.event = event
        self.editor = EditEventRef(
            self.dbstate, self.uistate, [], event, EventRef(), None
        )
        self.field = self.editor.place_field
        if self.field.entry:
            self.field.entry.grab_focus()
        return self.field

    def press(self, keyval):
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.window = self.field.entry.get_window()
        event.keyval = keyval
        event.set_device(Gdk.Display.get_default().get_default_seat().get_keyboard())
        self.field.entry.event(event)
        self.process_events()

    @staticmethod
    def process_events():
        while Gtk.events_pending():
            Gtk.main_iteration()

    def type(self, text):
        """Replace the selection, character by character."""
        for char in text:
            self.field.entry.delete_selection()
            self.field.entry.emit("insert-at-cursor", char)
            self.process_events()

    def backspace(self):
        self.field.entry.emit("backspace")
        self.process_events()

    def selected(self):
        bounds = self.field.entry.get_selection_bounds()
        return self.field.entry.get_text()[slice(*bounds)] if bounds else ""

    def options(self):
        """Return the places offered in the list."""
        model = self.field.completion.get_model()
        match = self.field._match
        completion = self.field.completion
        return [row[0] for row in model if match(completion, "", row.iter)]

    def test_suggestions_are_narrowed(self):
        self.open()
        self.type("91")
        self.assertEqual(
            self.options(),
            [
                "91., Andrássy út, Budapest, Magyarország",
                "91., Üllői út, Budapest, Magyarország",
            ],
        )
        self.assertEqual(
            self.field.entry.get_text(), "91., Andrássy út, Budapest, Magyarország"
        )
        self.assertEqual(self.selected(), "., Andrássy út, Budapest, Magyarország")
        self.type(". And")
        self.assertEqual(
            self.options(), ["91., Andrássy út, Budapest, Magyarország"]
        )
        self.assertEqual(self.selected(), "rássy út, Budapest, Magyarország")
        self.assertIsNone(self.event.get_place_handle() or None)

    def test_tab_accepts(self):
        self.open()
        self.type("91. ü")
        self.press(Gdk.KEY_Tab)
        self.assertEqual(self.event.get_place_handle(), self.other)
        self.assertFalse(self.field.entry.get_visible())
        self.assertTrue(self.field.label_event_box.get_visible())
        self.assertIn("Üllői út", self.field.label.get_text())

    def test_enter_accepts(self):
        self.open()
        self.type("91., andrássy")
        self.press(Gdk.KEY_Return)
        self.assertEqual(self.event.get_place_handle(), self.house)

    def test_removed_place_can_be_typed_again(self):
        self.open(self.house)
        self.assertFalse(self.field.entry.get_visible())
        self.field.share_clicked(None)
        self.assertTrue(self.field.entry.get_visible())
        self.assertFalse(self.field.label_event_box.get_visible())
        self.assertEqual(self.field.entry.get_text(), "")

    def test_deleting_does_not_suggest(self):
        self.open()
        self.type("91. A")
        self.backspace()
        self.assertEqual(self.field.entry.get_text(), "91. A")
        self.backspace()
        self.assertEqual(self.field.entry.get_text(), "91. ")
        self.assertEqual(len(self.options()), 2)

    def test_unknown_place(self):
        self.open()
        self.type("92")
        self.assertEqual(self.options(), [])
        self.assertEqual(self.field.entry.get_text(), "92")
        icon = self.field.entry.get_icon_name(Gtk.EntryIconPosition.SECONDARY)
        self.assertEqual(icon, "dialog-warning")
        count = self.db.get_number_of_places()
        self.field._focus_out(self.field.entry, None)
        self.assertFalse(self.event.get_place_handle())
        self.assertEqual(self.db.get_number_of_places(), count)

    def test_leaving_the_field(self):
        self.open()
        self.type("91")  # ambiguous
        self.field._focus_out(self.field.entry, None)
        self.assertFalse(self.event.get_place_handle())
        self.type(". An")
        self.field._focus_out(self.field.entry, None)
        self.assertEqual(self.event.get_place_handle(), self.house)

    def test_leaving_with_complete_title(self):
        """The title of an enclosing place is no ambiguity."""
        self.open()
        self.type("budapest, magyarország")
        self.field._focus_out(self.field.entry, None)
        place = self.db.get_place_from_handle(self.event.get_place_handle())
        self.assertEqual(place.get_name().get_value(), "Budapest")

    def test_equal_titles_must_be_chosen(self):
        self.open()
        self.type("Fő")
        self.press(Gdk.KEY_Tab)
        self.assertFalse(self.event.get_place_handle())
        self.assertEqual(
            self.field.entry.get_text(), "Fő tér, Budapest, Magyarország"
        )
        options = self.options()
        self.assertEqual(len(set(options)), 2)
        self.assertTrue(all("[P" in option for option in options))
        model = self.field.completion.get_model()
        row = next(row for row in model if row[0] == options[1])
        handle = row[2]
        self.field.completion.emit("match-selected", model, row.iter)
        self.assertEqual(self.event.get_place_handle(), handle)

    def test_disabled(self):
        self.set_option(False)
        self.open()
        self.assertIsNone(self.field.entry)
        self.assertTrue(self.field.label_event_box.get_visible())

    def test_edit_event(self):
        self.editor = EditEvent(self.dbstate, self.uistate, [], Event())
        self.assertTrue(self.editor.place_field.entry.get_visible())


if __name__ == "__main__":
    unittest.main()
