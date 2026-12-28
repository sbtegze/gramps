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

"""Unittest for attrembedlist.py and srcattrembedlist.py"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest
from unittest.mock import MagicMock, patch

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
from gramps.gen.db.utils import make_database
from gramps.gen.dbstate import DbState
from gramps.gen.lib import Attribute, AttributeType, SrcAttribute
from gramps.gen.lib.attribute import AttributeRoot
from gramps.gui.editors.displaytabs import AttrEmbedList, SrcAttrEmbedList

MODULE = "gramps.gui.editors.displaytabs.attrembedlist."


# -------------------------------------------------------------------------
#
# TestAttrEmbedList
#
# -------------------------------------------------------------------------
class TestAttrEmbedList(unittest.TestCase):
    """
    Tests for editing the attributes in the list.
    """

    def setUp(self) -> None:
        """
        Show a list with two attributes.
        """
        self.dbstate = DbState()
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.addCleanup(self.db.close)
        self.dbstate.change_database(self.db)
        self.data: list[AttributeRoot] = []
        for number, value in ((AttributeType.AGE, "5"), (AttributeType.CASTE, "x")):
            attr = Attribute()
            attr.set_type(number)
            attr.set_value(value)
            self.data.append(attr)
        self.show(AttrEmbedList)

    def show(self, list_class: type[AttrEmbedList]) -> None:
        """
        Show the list in a window.
        """
        self.tab = list_class(self.dbstate, MagicMock(), [], self.data, "test_attrs")
        window = Gtk.Window()
        self.addCleanup(window.destroy)
        window.add(self.tab)
        window.show_all()
        self.widget: Gtk.Widget | None = None
        for column in (self.tab.type_column, self.tab.value_column):
            column.get_cells()[0].connect("editing-started", self.cb_editing_started)
        self.pump()

    def cb_editing_started(
        self, renderer: Gtk.CellRenderer, widget: Gtk.Widget, path: str, *args: int
    ) -> None:
        """
        Store the widget editing the cell.
        """
        self.widget = widget

    @staticmethod
    def pump() -> None:
        """
        Handle the pending events.
        """
        while Gtk.events_pending():
            Gtk.main_iteration()

    def entry(self) -> Gtk.Entry:
        """
        Return the entry editing the cell.
        """
        assert self.widget is not None
        if isinstance(self.widget, Gtk.ComboBox):
            return self.widget.get_child()
        return self.widget

    def enter(self, text: str, keyval: int = Gdk.KEY_Tab) -> None:
        """
        Replace the text of the edited cell, and press a key.
        """
        entry = self.entry()
        entry.set_text(text)
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.window = self.tab.get_window()
        event.keyval = keyval
        entry.emit("key-press-event", event)
        self.pump()

    def rows(self) -> list[tuple[str, str]]:
        """
        Return the texts in the list.
        """
        return [(row[0], row[1]) for row in self.tab.model]

    def stored(self) -> list[tuple[str, str]]:
        """
        Return the texts in the data.
        """
        return [(str(attr.get_type()), attr.get_value()) for attr in self.data]

    def test_add_several(self) -> None:
        """
        Attributes can be entered one after the other.
        """
        self.tab.add_button_clicked(None)
        self.assertEqual(self.entry().get_text(), "")
        self.assertEqual(len(self.data), 2)
        self.enter("Nickname")
        self.enter(" Bob ")
        self.enter("My type", Gdk.KEY_Return)
        self.enter("y", Gdk.KEY_Return)
        self.assertEqual(self.data[2].get_type(), AttributeType.NICKNAME)
        self.assertTrue(self.data[3].get_type().is_custom())
        self.assertEqual(self.stored()[2:], [("Nickname", "Bob"), ("My type", "y")])
        self.assertTrue(self.tab.changed)
        # nothing entered in the last row
        self.assertEqual(len(self.rows()), 5)
        self.enter("")
        self.assertEqual(self.rows(), self.stored())

    def test_cancel_new_row(self) -> None:
        """
        A new row is removed if it is canceled.
        """
        self.tab.add_button_clicked(None)
        self.assertIsNone(self.tab.get_selected())
        self.enter("Nick", Gdk.KEY_Escape)
        self.assertEqual(len(self.rows()), 2)
        self.assertEqual(len(self.data), 2)
        self.assertFalse(self.tab.changed)

    def leave(self) -> None:
        """
        Leave the cell, as by clicking on another widget.
        """
        entry = self.entry()
        self.tab.add_btn.grab_focus()
        entry.emit("focus-out-event", Gdk.Event.new(Gdk.EventType.FOCUS_CHANGE))
        self.pump()

    def test_leave_type(self) -> None:
        """
        The type is not lost if the cell is left without a key.
        """
        self.tab.add_button_clicked(None)
        self.entry().set_text("Nickname")
        self.leave()
        self.assertEqual(self.stored()[2:], [("Nickname", "")])
        self.assertEqual(self.rows(), self.stored())

    def test_leave_new_row(self) -> None:
        """
        A new row without a type is removed if it is left.
        """
        self.tab.add_button_clicked(None)
        self.leave()
        self.assertEqual(len(self.rows()), 2)

    def test_add_while_editing(self) -> None:
        """
        The new row stays if the editing of another type is interrupted by it.
        """
        self.tab._edit_cell(self.data[0], self.tab.type_column)
        self.tab.add_button_clicked(None)
        self.pump()
        self.assertEqual(len(self.rows()), 3)

    def test_edit_existing(self) -> None:
        """
        The type and the value of an attribute can be changed.
        """
        self.tab._edit_cell(self.data[0], self.tab.type_column)
        self.enter("Nickname")
        self.enter("Bob")
        self.assertEqual(self.stored(), [("Nickname", "Bob"), ("Caste", "x")])
        self.assertEqual(self.rows(), self.stored())

    def test_unchanged(self) -> None:
        """
        Passing through the cells is not a change.
        """
        self.tab._edit_cell(self.data[0], self.tab.type_column)
        self.enter("Age")
        self.enter("5")
        self.assertFalse(self.tab.changed)

    def test_escape_restores_value(self) -> None:
        """
        The former value is restored by the Escape key.
        """
        self.tab._edit_cell(self.data[0], self.tab.value_column)
        self.enter("77", Gdk.KEY_Escape)
        self.assertEqual(self.stored()[0], ("Age", "5"))

    def test_value_stored_while_typing(self) -> None:
        """
        The value is not lost if the editor is saved during the editing.
        """
        self.tab._edit_cell(self.data[0], self.tab.value_column)
        self.entry().set_text("6")
        self.assertEqual(self.data[0].get_value(), "6")

    def test_empty_type(self) -> None:
        """
        The type is required, as in the attribute editor.
        """
        self.tab._edit_cell(self.data[0], self.tab.type_column)
        with patch(MODULE + "ErrorDialog") as dialog:
            self.enter(" ")
        dialog.assert_called_once()
        self.assertEqual(self.stored()[0], ("Age", "5"))
        self.assertEqual(self.rows(), self.stored())

    def test_sorted_list(self) -> None:
        """
        The right attribute is edited if the list is sorted.
        """
        self.tab.model.set_sort_column_id(0, Gtk.SortType.DESCENDING)
        self.tab._edit_cell(self.data[0], self.tab.value_column)
        self.enter("6")
        self.assertEqual(self.stored(), [("Age", "6"), ("Caste", "x")])

    def test_custom_types_offered(self) -> None:
        """
        The types already used in the database are in the list.
        """
        with patch.object(self.tab, "get_user_values", return_value=["Shoe size"]):
            self.tab.add_button_clicked(None)
        assert isinstance(self.widget, Gtk.ComboBox)
        types = [row[1] for row in self.widget.get_model()]
        self.assertIn("Shoe size", types)
        self.assertIn("Nickname", types)

    def test_readonly(self) -> None:
        """
        Nothing can be edited in a read-only database.
        """
        self.db.readonly = True
        self.show(AttrEmbedList)
        self.tab._edit_cell(self.data[0], self.tab.type_column)
        self.tab._edit_cell(self.data[0], self.tab.value_column)
        self.assertIsNone(self.widget)

    def test_source_attribute(self) -> None:
        """
        The attributes of sources are entered the same way.
        """
        self.data = []
        self.show(SrcAttrEmbedList)
        self.tab.add_button_clicked(None)
        self.enter("Shelf")
        self.enter("12")
        self.enter("")
        self.assertIsInstance(self.data[0], SrcAttribute)
        self.assertEqual(self.stored(), [("Shelf", "12")])
        self.assertEqual(self.rows(), self.stored())


if __name__ == "__main__":
    unittest.main()
