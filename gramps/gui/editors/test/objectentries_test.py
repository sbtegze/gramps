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


"""Unittest for the event place entry of objectentries.py"""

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
from gi.repository import Gdk, Gtk

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.dbstate import DbState
from gramps.gen.lib import Event, EventRef, Place, PlaceName, PlaceRef
from gramps.gen.types import PlaceHandle
from gramps.gui.editors.editevent import EditEvent
from gramps.gui.editors.editeventref import EditEventRef
from gramps.gui.editors.objectentries import EventPlaceEntry
from gramps.gui.managedwindow import GrampsWindowManager


# -------------------------------------------------------------------------
#
# TestEventPlaceEntry
#
# -------------------------------------------------------------------------
class TestEventPlaceEntry(unittest.TestCase):
    """
    Tests for typing the place of an event.
    """

    def setUp(self) -> None:
        """
        Create a database with some places.
        """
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
        self.editor: EditEvent | EditEventRef | None = None

    def tearDown(self) -> None:
        """
        Close the editor and the database.
        """
        if self.editor:
            self.editor.close()
        self.db.close()

    def set_option(self, value: bool) -> None:
        """Set the preference, restoring its original value after the test."""
        key = "behavior.simple-event-place"
        self.addCleanup(config.set, key, config.get(key))
        config.set(key, value)

    def add_place(self, name: str, parent: PlaceHandle | None = None) -> PlaceHandle:
        """
        Store a place enclosed by the parent.
        """
        place = Place()
        place.set_name(PlaceName(value=name))
        if parent:
            ref = PlaceRef()
            ref.ref = parent
            place.add_placeref(ref)
        with DbTxn("test", self.db) as trans:
            self.db.add_place(place, trans)
        return place.handle

    def open(self, place: PlaceHandle | None = None) -> EventPlaceEntry:
        """Open the editor of a new event, return its place field."""
        event = Event()
        event.set_place_handle(place)
        self.event = event
        editor = EditEventRef(self.dbstate, self.uistate, [], event, EventRef(), None)
        self.editor = editor
        self.field = editor.place_field
        if self.field.entry:
            self.field.entry.grab_focus()
        return self.field

    def press(self, keyval: int) -> None:
        """
        Press a key in the entry.
        """
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.window = self.field.entry.get_window()
        event.keyval = keyval
        event.set_device(Gdk.Display.get_default().get_default_seat().get_keyboard())
        self.field.entry.event(event)
        self.process_events()

    @staticmethod
    def process_events() -> None:
        """
        Let Gtk handle the waiting events.
        """
        while Gtk.events_pending():
            Gtk.main_iteration()

    def type(self, text: str) -> None:
        """Replace the selection, character by character."""
        for char in text:
            self.field.entry.delete_selection()
            self.field.entry.emit("insert-at-cursor", char)
            self.process_events()

    def backspace(self) -> None:
        """
        Delete the selection or the last character.
        """
        self.field.entry.emit("backspace")
        self.process_events()

    def selected(self) -> str:
        """
        Return the selected text, which is the suggested part.
        """
        bounds = self.field.entry.get_selection_bounds()
        return self.field.entry.get_text()[slice(*bounds)] if bounds else ""

    def options(self) -> list[str]:
        """Return the places offered in the list."""
        model = self.field.completion.get_model()
        match = self.field.cb_match
        completion = self.field.completion
        return [row[0] for row in model if match(completion, "", row.iter)]

    def test_suggestions_are_narrowed(self) -> None:
        """
        Every character typed narrows the places offered.
        """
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
        self.assertEqual(self.options(), ["91., Andrássy út, Budapest, Magyarország"])
        self.assertEqual(self.selected(), "rássy út, Budapest, Magyarország")
        self.assertIsNone(self.event.get_place_handle() or None)

    def test_tab_accepts(self) -> None:
        """
        Tab uses the suggested place.
        """
        self.open()
        self.type("91. ü")
        self.press(Gdk.KEY_Tab)
        self.assertEqual(self.event.get_place_handle(), self.other)
        self.assertFalse(self.field.entry.get_visible())
        self.assertTrue(self.field.label_event_box.get_visible())
        self.assertIn("Üllői út", self.field.label.get_text())

    def test_enter_accepts(self) -> None:
        """
        Enter uses the suggested place.
        """
        self.open()
        self.type("91., andrássy")
        self.press(Gdk.KEY_Return)
        self.assertEqual(self.event.get_place_handle(), self.house)

    def test_removed_place_can_be_typed_again(self) -> None:
        """
        The entry is shown again if the place is removed.
        """
        self.open(self.house)
        self.assertFalse(self.field.entry.get_visible())
        self.field.share_clicked(None)
        self.assertTrue(self.field.entry.get_visible())
        self.assertFalse(self.field.label_event_box.get_visible())
        self.assertEqual(self.field.entry.get_text(), "")

    def test_deleting_does_not_suggest(self) -> None:
        """
        Deleted text is not suggested again.
        """
        self.open()
        self.type("91. A")
        self.backspace()
        self.assertEqual(self.field.entry.get_text(), "91. A")
        self.backspace()
        self.assertEqual(self.field.entry.get_text(), "91. ")
        self.assertEqual(len(self.options()), 2)

    def test_unknown_place(self) -> None:
        """
        A warning is shown for an unknown place, which is not created.
        """
        self.open()
        self.type("92")
        self.assertEqual(self.options(), [])
        self.assertEqual(self.field.entry.get_text(), "92")
        icon = self.field.entry.get_icon_name(Gtk.EntryIconPosition.SECONDARY)
        self.assertEqual(icon, "dialog-warning")
        count = self.db.get_number_of_places()
        self.field.cb_focus_out(self.field.entry, None)
        self.assertFalse(self.event.get_place_handle())
        self.assertEqual(self.db.get_number_of_places(), count)

    def test_leaving_the_field(self) -> None:
        """
        A place is used on leaving the field if only one matches.
        """
        self.open()
        self.type("91")  # ambiguous
        self.field.cb_focus_out(self.field.entry, None)
        self.assertFalse(self.event.get_place_handle())
        self.type(". An")
        self.field.cb_focus_out(self.field.entry, None)
        self.assertEqual(self.event.get_place_handle(), self.house)

    def test_leaving_with_complete_title(self) -> None:
        """The title of an enclosing place is no ambiguity."""
        self.open()
        self.type("budapest, magyarország")
        self.field.cb_focus_out(self.field.entry, None)
        place = self.db.get_place_from_handle(self.event.get_place_handle())
        self.assertEqual(place.get_name().get_value(), "Budapest")

    def test_equal_titles_must_be_chosen(self) -> None:
        """
        Places with equal titles are told apart in the list.
        """
        self.open()
        self.type("Fő")
        self.press(Gdk.KEY_Tab)
        self.assertFalse(self.event.get_place_handle())
        self.assertEqual(self.field.entry.get_text(), "Fő tér, Budapest, Magyarország")
        options = self.options()
        self.assertEqual(len(set(options)), 2)
        self.assertTrue(all("[P" in option for option in options))
        model = self.field.completion.get_model()
        row = next(row for row in model if row[0] == options[1])
        handle = row[2]
        self.field.completion.emit("match-selected", model, row.iter)
        self.assertEqual(self.event.get_place_handle(), handle)

    def test_disabled(self) -> None:
        """
        There is no entry if the option is disabled.
        """
        self.set_option(False)
        self.open()
        self.assertIsNone(self.field.entry)
        self.assertTrue(self.field.label_event_box.get_visible())

    def test_edit_event(self) -> None:
        """
        The editor of a shared event has the entry too.
        """
        editor = EditEvent(self.dbstate, self.uistate, [], Event())
        self.editor = editor
        self.assertTrue(editor.place_field.entry.get_visible())


if __name__ == "__main__":
    unittest.main()
