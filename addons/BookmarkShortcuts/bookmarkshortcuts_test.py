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
Tests for the Bookmark Shortcuts addon.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from typing import Any
import unittest
from unittest.mock import MagicMock, patch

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
from gramps.gen.lib import Person
from gramps.gui.views import bookmarks
from gramps.gui.views.bookmarks import PersonBookmarks
from gramps.gui.views.navigationview import NavigationView
from bookmarkshortcuts import get_shortcut_accel, get_shortcut_label, load_on_reg

# more than once, as when the plugins are registered again
load_on_reg(None, None, None)
load_on_reg(None, None, None)


# -------------------------------------------------------------------------
#
# TestShortcuts
#
# -------------------------------------------------------------------------
class TestShortcuts(unittest.TestCase):
    """
    Tests for the numbered bookmarks.
    """

    def setUp(self) -> None:
        """
        Create a database with ten people.
        """
        self.dbstate = DbState()
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.dbstate.change_database(self.db)
        self.uistate = MagicMock(window=Gtk.Window())
        self.change_active = MagicMock()
        self.bookmarks: Any = PersonBookmarks(
            self.dbstate, self.uistate, self.change_active
        )
        with DbTxn("test", self.db) as trans:
            self.handles = [self.db.add_person(Person(), trans) for _ in range(10)]

    def tearDown(self) -> None:
        """
        Close the database.
        """
        self.db.close()

    def numbers(self) -> list[tuple[int, int | None]]:
        """Return the number of every bookmark in the order of the list."""
        shortcuts = self.bookmarks.get_shortcuts()
        return [
            (self.handles.index(handle), shortcuts.get(handle))
            for handle in self.db.get_bookmarks().get()
        ]

    def test_old_bookmarks_are_numbered(self) -> None:
        """
        Bookmarks made without the addon get the first numbers.
        """
        self.db.get_bookmarks().set(self.handles)
        expected = [(index, index + 1) for index in range(9)] + [(9, None)]
        self.assertEqual(self.numbers(), expected)

    def test_press_shortcut(self) -> None:
        """
        A shortcut adds, goes to or removes a bookmark.
        """
        press = self.bookmarks.press_shortcut
        first, second, third = self.handles[:3]
        press(5, first)
        press(2, second)
        self.assertEqual(self.numbers(), [(1, 2), (0, 5)])
        # already bookmarked with another number, or nobody is active
        press(3, first)
        press(3, "")
        self.assertEqual(self.numbers(), [(1, 2), (0, 5)])
        self.change_active.assert_not_called()
        # used by another person
        press(5, second)
        self.change_active.assert_called_once_with(first)
        # used by the active person: the others keep their number
        press(2, second)
        self.assertEqual(self.numbers(), [(0, 5)])
        # the first free number
        self.bookmarks.add(third)
        self.assertEqual(self.numbers(), [(2, 1), (0, 5)])

    def test_more_bookmarks_than_shortcuts(self) -> None:
        """
        The bookmarks after the ninth have no number until one is free.
        """
        for handle in self.handles:
            self.bookmarks.add(handle)
        self.assertEqual(self.numbers()[8:], [(8, 9), (9, None)])
        self.bookmarks.remove_handles([self.handles[3]])
        self.assertEqual(self.numbers()[-1], (9, None))
        self.bookmarks.press_shortcut(4, self.handles[9])
        self.assertEqual(self.numbers()[2:5], [(2, 3), (9, 4), (4, 5)])

    def test_accelerators(self) -> None:
        """
        Every number has its own accelerator, not on the number pad.
        """
        accels = {get_shortcut_accel(number) for number in range(1, 10)}
        self.assertEqual(len(accels), 9)
        self.assertNotIn("KP_", "".join(accels))
        self.assertIn("1", get_shortcut_label(1))

    def test_view_actions(self) -> None:
        """
        The views have an action for every number.
        """
        view = MagicMock(title="Test")
        NavigationView.bookmark_actions(view)
        groups = [call[0][0] for call in view._add_action_group.call_args_list]
        names = [item[0] for group in groups for item in group.actionlist]
        self.assertEqual(names[:2], ["AddBook", "EditBook"])
        self.assertEqual(names[2:], ["BookShortcut-%d" % n for n in range(1, 10)])
        view.get_history().present.return_value = "active"
        action = MagicMock()
        action.get_name.return_value = "BookShortcut-3"
        extended: Any = NavigationView
        extended.cb_press_bookmark_shortcut(view, action, None)
        view.bookmarks.press_shortcut.assert_called_once_with(3, "active")

    def test_dialog(self) -> None:
        """
        The dialog shows the numbers and keeps them in order.
        """
        for handle, number in zip(self.handles, (2, 5, 7)):
            self.bookmarks.press_shortcut(number, handle)
        with (
            patch.object(bookmarks.BookmarksDialog, "__init__", return_value=None),
            patch.object(bookmarks, "PersistentTreeView") as tree,
        ):
            tree.return_value = Gtk.TreeView()
            tree.return_value.restore_column_size = MagicMock()
            dialog = bookmarks.BookmarksDialog(self.bookmarks)
            dialog.bm_class = self.bookmarks
            dialog.bookmarks = self.bookmarks.bookmarks
            dialog.make_label = self.bookmarks.make_label
            dialog.uistate = self.uistate
            dialog.parent_window = None
            dialog.draw_window()
            with patch.object(
                dialog.top, "run", return_value=Gtk.ResponseType.DELETE_EVENT
            ):
                dialog.edit()

        def shown() -> list[str]:
            """
            Return the texts in the column of the shortcuts.
            """
            column = dialog.namelist.get_column(1)
            texts = []
            for row in dialog.namemodel.model:
                column.cell_set_cell_data(row.model, row.iter, False, False)
                texts.append(column.get_cells()[0].get_property("text"))
            return texts

        labels = [get_shortcut_label(number) for number in (2, 5, 7)]
        self.assertEqual(shown(), labels)
        dialog.namemodel.select_row(1)
        dialog.up_clicked(None)
        self.assertEqual(self.numbers(), [(1, 2), (0, 5), (2, 7)])
        self.assertEqual(shown(), labels)
        dialog.delete_clicked(None)
        self.assertEqual(self.numbers(), [(0, 5), (2, 7)])
        self.assertEqual(shown(), labels[1:])


if __name__ == "__main__":
    unittest.main()
