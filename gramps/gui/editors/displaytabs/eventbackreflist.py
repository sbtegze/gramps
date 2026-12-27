#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2000-2006  Donald N. Allingham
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

# -------------------------------------------------------------------------
#
# Gramps classes
#
# -------------------------------------------------------------------------
from __future__ import annotations

# -------------------------------------------------------------------------
#
# Python modules
#
# -------------------------------------------------------------------------
from collections.abc import Callable, Iterable
from typing import Any

# -------------------------------------------------------------------------
#
# GTK libraries
#
# -------------------------------------------------------------------------
from gi.repository import GLib, Gtk, Pango

# -------------------------------------------------------------------------
#
# Gramps classes
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.lib import Event, EventRef, EventRoleType, EventType, Person
from gramps.gen.types import AnyHandle, PersonHandle
from ...autocomp import set_completion
from ...dialog import ErrorDialog
from ...selectors import SelectorFactory
from .backreflist import BackRefList
from .buttontab import ButtonTab
from .eventbackrefmodel import EventBackRefModel

_ = glocale.translation.gettext

# -------------------------------------------------------------------------
#
# Constants
#
# -------------------------------------------------------------------------

# The role offered for a new participant, by the type of the event. The role is
# unknown for the types not listed.
DEFAULT_ROLES = {
    EventType.BAPTISM: EventRoleType.GODPARENT,
    EventType.CHRISTEN: EventRoleType.GODPARENT,
    EventType.ADULT_CHRISTEN: EventRoleType.GODPARENT,
    EventType.MARRIAGE: EventRoleType.WITNESS,
    EventType.MARR_ALT: EventRoleType.WITNESS,
}


# -------------------------------------------------------------------------
#
# EventBackRefList
#
# -------------------------------------------------------------------------
class EventBackRefList(BackRefList):
    """
    The references to an event, with the roles of the people.

    If allowed, participants can be added and removed, and their roles changed.
    The changes are only collected here, the editor has to store them.
    """

    _MSG = {
        **BackRefList._MSG,
        "add": _("Create a new person and add as participant"),
        "share": _("Add an existing person as participant"),
        "edit": _("Edit the role of the selected participant"),
        "del": _("Remove the selected participant"),
        "jump": _("Open the selected person or family"),
    }

    _column_role = (_("Role"), 150)  # name, width

    def __init__(
        self,
        dbstate: Any,
        uistate: Any,
        track: list,
        obj: Iterable[tuple[str, AnyHandle]],
        event: Event,
        config_key: str,
        callback: Callable[[], None] | None = None,
        can_edit: bool = False,
    ) -> None:
        """
        Create the tab.

        :param obj: Class name and handle of the objects referencing the event.
        :type obj: iterable
        :param event: The event that is referenced.
        :type event: Event
        :param callback: Called if the event has more than one reference.
        :type callback: callable
        :param can_edit: Whether participants can be added, changed and removed.
        :type can_edit: bool
        """
        self.event = event
        self.can_edit = can_edit
        self.role_combo: Gtk.ComboBox | None = None
        BackRefList.__init__(
            self, dbstate, uistate, track, obj, EventBackRefModel, config_key, callback
        )
        self.db_connect.append(
            dbstate.db.connect("person-update", self.model.update_people)
        )

    def get_icon_name(self):
        return "gramps-event"

    def construct_model(self) -> EventBackRefModel:
        """
        Create the model, which also needs the event.
        """
        return EventBackRefModel(self.get_data(), self.dbstate.db, self.event)

    def _create_buttons(
        self,
        share_button: bool = False,
        move_buttons: bool = False,
        jump_button: bool = False,
        top_label: str | None = None,
    ) -> None:
        """
        Create the buttons to change the participants too, if allowed.
        """
        # without write access the edit button has to open the person
        if self.can_edit and not self.dbstate.db.readonly:
            ButtonTab._create_buttons(self, True, False, True, None)
        else:
            BackRefList._create_buttons(self)

    def build_columns(self) -> None:
        """
        Add the column of the roles.
        """
        BackRefList.build_columns(self)
        role = EventRoleType()
        names = sorted(role.get_standard_names(), key=glocale.sort_key)
        names += self.dbstate.db.get_event_roles()
        self.role_model = Gtk.ListStore(str)
        for name in names:
            self.role_model.append(row=[name])

        renderer = Gtk.CellRendererCombo()
        renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
        renderer.set_property("model", self.role_model)
        renderer.set_property("text-column", 0)
        renderer.connect("editing-started", self.cb_role_editing_started)

        name, width = self._column_role
        column = Gtk.TreeViewColumn(name, renderer, text=EventBackRefModel.COL_ROLE)
        column.set_cell_data_func(renderer, self.cb_role_data)
        column.set_resizable(True)
        column.set_sort_column_id(EventBackRefModel.COL_ROLE)
        column.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
        column.set_fixed_width(width)
        self.columns.append(column)
        self.tree.append_column(column)

    def cb_role_data(
        self,
        column: Gtk.TreeViewColumn,
        renderer: Gtk.CellRenderer,
        model: Gtk.TreeModel,
        node: Gtk.TreeIter,
        data: Any = None,
    ) -> None:
        """
        Show the role as edited, and allow editing it if possible.
        """
        ref = model.get_value(node, EventBackRefModel.COL_REF)
        renderer.set_property(
            "editable",
            ref is not None
            and self.del_btn is not None
            and not self._is_open(model.get_value(node, EventBackRefModel.COL_HANDLE)),
        )
        if ref:
            renderer.set_property("text", str(ref.get_role()))

    def cb_role_editing_started(
        self, renderer: Gtk.CellRenderer, combo: Gtk.ComboBox, path: str
    ) -> None:
        """
        Complete the role while typing, and store every change.

        The "edited" signal is not enough, as Gtk only sends it for the Enter
        key: the role would be lost when clicking the OK button of the editor.
        """
        # without a reference the widget is destroyed when this method returns
        self.role_combo = combo
        entry = combo.get_child()
        # do not become wider than the column
        entry.set_width_chars(10)
        set_completion(entry, [row[0] for row in self.role_model])
        ref = self.model[path][EventBackRefModel.COL_REF]
        combo.connect("changed", self.cb_role_changed, ref, str(ref.get_role()))

    def cb_role_changed(self, combo: Gtk.ComboBox, ref: EventRef, role: str) -> None:
        """
        Store the role in the reference, or the previous one if it is empty.
        """
        ref.set_role(combo.get_child().get_text().strip() or role)

    def is_empty(self) -> bool:
        """
        Return whether there are no references left.
        """
        return len(self.model) == 0

    def _get_selected_person(self) -> Gtk.TreeIter | None:
        """
        Return the iter of the selected row if it is the reference of a person.
        """
        model, node = self.selection.get_selected()
        if node and model.get_value(node, EventBackRefModel.COL_REF):
            return node
        return None

    def _selection_changed(self, obj: Any = None) -> None:
        """
        Only people can be removed, but any object can be opened.
        """
        BackRefList._selection_changed(self, obj)
        if self.del_btn and not self.dirty_selection:
            self.del_btn.set_sensitive(self._get_selected_person() is not None)
            self.jump_btn.set_sensitive(self.get_selected() is not None)

    def _edit_role(self, node: Gtk.TreeIter) -> None:
        """
        Start editing the role of a person.
        """
        self.tree.grab_focus()
        self.tree.set_cursor(self.model.get_path(node), self.columns[-1], True)

    def add_button_clicked(self, obj: Any) -> None:
        """
        Create a new person, who is added after being saved.
        """
        from .. import EditPerson

        EditPerson(
            self.dbstate, self.uistate, self.track, Person(), self.add_participant
        )

    def share_button_clicked(self, obj: Any) -> None:
        """
        Select an existing person to add.
        """
        selector = SelectorFactory("Person")(self.dbstate, self.uistate, self.track)
        person = selector.run()
        if person and not self.is_being_edited(person.get_handle()):
            self.add_participant(person)

    def edit_button_clicked(self, obj: Any) -> None:
        """
        Edit the role of a person, or open another object.
        """
        node = self._get_selected_person()
        if not node or not self.del_btn:
            BackRefList.edit_button_clicked(self, obj)
        elif not self.is_being_edited(self.get_selected()):
            self._edit_role(node)

    def jump_button_clicked(self, obj: Any) -> None:
        """
        Open the selected person or family.
        """
        BackRefList.edit_button_clicked(self, obj)

    def del_button_clicked(self, obj: Any) -> None:
        """
        Remove the selected person from the participants.
        """
        node = self._get_selected_person()
        if node and not self.is_being_edited(self.get_selected()):
            self.model.remove_reference(node)
            self._set_label()

    def add_participant(self, person: Person) -> None:
        """
        Add the person with the default role, and let the role be changed.

        :param person: The person who takes part in the event.
        :type person: Person
        """
        ref = EventRef()
        ref.set_role(
            DEFAULT_ROLES.get(int(self.event.get_type()), EventRoleType.UNKNOWN)
        )
        node = self.model.add_reference(person, ref)
        self.selection.select_iter(node)
        # the window has to get the focus back first
        GLib.idle_add(self.cb_edit_new_role, ref)

    def cb_edit_new_role(self, ref: EventRef) -> bool:
        """
        Start editing the role of the reference, if it is still there.
        """
        if self.get_realized():
            for row in self.model:
                if row[EventBackRefModel.COL_REF] is ref:
                    self._edit_role(row.iter)
                    break
        return GLib.SOURCE_REMOVE

    def _is_open(self, handle: PersonHandle) -> bool:
        """
        Return whether the person is open in an editor.
        """
        return self.uistate.gwm.get_item_from_id(handle) is not None

    def is_being_edited(self, handle: PersonHandle) -> bool:
        """
        Tell the user if the person is open in an editor.

        That editor has its own copy of the person, and saving it would undo
        the changes made here.

        :param handle: The handle of the person to check.
        :type handle: PersonHandle
        :returns: Whether the person is open in an editor.
        :rtype: bool
        """
        if not self._is_open(handle):
            return False
        person = self.dbstate.db.get_person_from_handle(handle)
        ErrorDialog(
            _("Cannot change the participation of %s") % name_displayer.display(person),
            _(
                "This person is being edited at this time. Make the change there, "
                "or close the editor of the person first."
            ),
            parent=self.get_toplevel(),
        )
        return True

    def get_changes(
        self,
    ) -> list[tuple[PersonHandle, EventRef | None, EventRef | None]]:
        """
        Return the changes of the participants, see EventBackRefModel.
        """
        return self.model.get_changes()
