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
Keyboard shortcuts for bookmarks.

Ctrl+Shift and a number goes to the bookmark with that number. It removes the
bookmark if that is the active object, and bookmarks the active object if the
number is free.

Gramps has no interface to extend its bookmarks, so the classes are changed
when the addon is loaded, which is before any view is created.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from collections.abc import Callable
from typing import Any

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
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gui.uimanager import ActionGroup
from gramps.gui.views import bookmarks
from gramps.gui.views.navigationview import NavigationView

_ = glocale.translation.sgettext

# the numbers of the keyboard shortcuts
SHORTCUTS = range(1, 10)


def get_shortcut_label(number: int) -> str:
    """
    Return the keyboard shortcut with a number as shown to the user.
    """
    return Gtk.accelerator_get_label(
        *Gtk.accelerator_parse("<PRIMARY><shift>%d" % number)
    )


def get_shortcut_accel(number: int) -> str:
    """
    Return the accelerator of the keyboard shortcut with a number.

    Shift and a number key give another character, depending on the keyboard
    layout. Gtk only recognizes the shortcut by that character.
    """
    keymap = Gdk.Keymap.get_for_display(Gdk.Display.get_default())
    dummy_found, keys = keymap.get_entries_for_keyval(Gdk.KEY_0 + number)
    for key in keys:
        if key.level == 0:
            keyval = keymap.translate_keyboard_state(
                key.keycode, Gdk.ModifierType.SHIFT_MASK, key.group
            )[1]
            name = Gdk.keyval_name(keyval)
            # not the number pad, or a key without a character
            if Gdk.keyval_to_unicode(keyval) and not name.startswith("KP_"):
                return "<PRIMARY>%s" % name
    return "<PRIMARY><shift>%d" % number


# -------------------------------------------------------------------------
#
# Methods of Bookmarks
#
# -------------------------------------------------------------------------
def get_shortcuts(self: Any) -> dict[str, int]:
    """
    Return the numbers of the keyboard shortcuts by the bookmarked handle.

    If they have never been set, the first bookmarks have one.
    """
    handles = self.get_bookmarks().get()
    shortcuts = self.dbstate.db._get_metadata(_get_key(self), None)
    if shortcuts is None:
        return dict(zip(handles, SHORTCUTS))
    return {handle: number for handle, number in shortcuts.items() if handle in handles}


def set_shortcuts(self: Any, shortcuts: dict[str, int]) -> None:
    """
    Store the numbers of the keyboard shortcuts by the bookmarked handle.
    """
    if not self.dbstate.db.readonly:
        self.dbstate.db._set_metadata(_get_key(self), shortcuts)


def _get_key(self: Any) -> str:
    """
    Return the name the shortcuts are stored with in the database.
    """
    return "%s_shortcuts" % type(self).__name__


def press_shortcut(self: Any, number: int, active_handle: str) -> None:
    """
    Go to the bookmark with a shortcut. If it is the active object, remove the
    bookmark. If the shortcut is free, give it to the active object.
    """
    shortcuts = self.get_shortcuts()
    for handle, used in shortcuts.items():
        if used == number:
            if handle == active_handle:
                self.remove_handles([handle])
            else:
                self.change_active(handle)
            return
    if active_handle and active_handle not in shortcuts:
        self.add(active_handle, number)


def add(self: Any, handle: str, number: int | None = None) -> None:
    """
    Bookmark an object, with the first free shortcut by default.

    The bookmarks are kept in the order of the shortcuts, followed by those
    without any.
    """
    bookmarked = handle in self.bookmarks.get()
    if bookmarked and number is None:
        return
    shortcuts = self.get_shortcuts()
    if number is None:
        free = set(SHORTCUTS).difference(shortcuts.values())
        number = min(free, default=None)
    if bookmarked:
        self.bookmarks.remove(handle)
    if number is None:
        self.bookmarks.append(handle)
    else:
        position = sum(used < number for used in shortcuts.values())
        self.bookmarks.insert(position, handle)
        shortcuts[handle] = number
    self.set_shortcuts(shortcuts)
    self.redraw_and_report_change()


def _extend_remove_handles(remove_handles: Callable) -> Callable:
    """
    Let the other bookmarks keep their shortcuts when some are removed.
    """

    def extended(self: Any, handle_list: list[str]) -> None:
        """
        Do the same as before, and take care of the shortcuts.
        """
        shortcuts = self.get_shortcuts()
        remaining = {
            handle: number
            for handle, number in shortcuts.items()
            if handle not in handle_list
        }
        if remaining != shortcuts:
            self.set_shortcuts(remaining)
        remove_handles(self, handle_list)

    return extended


# -------------------------------------------------------------------------
#
# ShortcutsDialog
#
# -------------------------------------------------------------------------
class ShortcutsDialog(bookmarks.BookmarksDialog):
    """
    The dialog to organize bookmarks, with a column for the shortcuts.
    """

    def draw_window(self) -> None:
        """Draw the bookmark dialog box."""
        super().draw_window()
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn(_("Shortcut"), renderer)
        column.set_resizable(True)
        column.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
        column.set_fixed_width(85)
        column.set_cell_data_func(renderer, self.cb_show_shortcut)
        self.namelist.insert_column(column, 1)
        self.namelist.restore_column_size()

    def cb_show_shortcut(
        self,
        column: Gtk.TreeViewColumn,
        renderer: Gtk.CellRendererText,
        model: Gtk.TreeModel,
        the_iter: Gtk.TreeIter,
        data: Any = None,
    ) -> None:
        """Show the shortcut of a bookmark, the handle is in the last column."""
        number = self.bm_class.get_shortcuts().get(model.get_value(the_iter, 2))
        renderer.set_property("text", get_shortcut_label(number) if number else "")

    def edit(self) -> None:
        """Display the bookmark editor."""
        super().edit()
        # this is not done if the window is closed by its title bar
        if self.response == Gtk.ResponseType.DELETE_EVENT and self.modified:
            self.bm_class.redraw_and_report_change()

    def exchange_shortcuts(self, move: Callable[[Any], None], obj: Any) -> None:
        """Exchange the shortcuts of the bookmarks that change places."""
        shortcuts = self.bm_class.get_shortcuts()
        before = list(self.bookmarks.get())
        move(obj)
        new = {
            handle: shortcuts[old_handle]
            for old_handle, handle in zip(before, self.bookmarks.get())
            if old_handle in shortcuts
        }
        if new != shortcuts:
            self.bm_class.set_shortcuts(new)
            self.namelist.queue_draw()

    def up_clicked(self, obj: Any) -> None:
        """Move the current selection up one row."""
        self.exchange_shortcuts(super().up_clicked, obj)

    def down_clicked(self, obj: Any) -> None:
        """Move the current selection down one row."""
        self.exchange_shortcuts(super().down_clicked, obj)

    def delete_clicked(self, obj: Any) -> None:
        """Remove the current selection from the list."""
        # the numbers are stored first, because they could still be the default
        self.bm_class.set_shortcuts(self.bm_class.get_shortcuts())
        super().delete_clicked(obj)


# -------------------------------------------------------------------------
#
# Methods of NavigationView
#
# -------------------------------------------------------------------------
def cb_press_bookmark_shortcut(self: Any, action: Any, value: Any) -> None:
    """
    Go to a bookmark, or add or remove the one of the active object.
    """
    number = int(action.get_name()[-1])
    self.bookmarks.press_shortcut(number, self.get_history().present())


def _extend_bookmark_actions(bookmark_actions: Callable) -> Callable:
    """
    Add the shortcuts to the bookmark actions of a view.
    """

    def extended(self: Any) -> None:
        """
        Do the same as before, and take care of the shortcuts.
        """
        bookmark_actions(self)
        group = ActionGroup(name=self.title + "/BookmarkShortcuts")
        group.add_actions(
            [
                (
                    "BookShortcut-%d" % number,
                    self.cb_press_bookmark_shortcut,
                    get_shortcut_accel(number),
                )
                for number in SHORTCUTS
            ]
        )
        self._add_action_group(group)

    return extended


# -------------------------------------------------------------------------
#
# Loading
#
# -------------------------------------------------------------------------
def load_on_reg(dbstate: Any, uistate: Any, plugin: Any) -> None:
    """
    Add the shortcuts to the classes of Gramps when the addon is registered.
    """
    # the types do not allow to extend the classes
    cls: Any = bookmarks.Bookmarks
    view: Any = NavigationView
    module: Any = bookmarks
    if hasattr(cls, "get_shortcuts"):
        # the plugins are registered again
        return
    cls.get_shortcuts = get_shortcuts
    cls.set_shortcuts = set_shortcuts
    cls.press_shortcut = press_shortcut
    cls.get_shortcut_label = staticmethod(get_shortcut_label)
    cls.add = add
    cls.remove_handles = _extend_remove_handles(cls.remove_handles)
    module.BookmarksDialog = ShortcutsDialog
    view.cb_press_bookmark_shortcut = cb_press_bookmark_shortcut
    view.bookmark_actions = _extend_bookmark_actions(view.bookmark_actions)
