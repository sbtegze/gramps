#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2000-2006  Donald N. Allingham
# Copyright (C) 2009       B. Malengier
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
# Standard Python modules
#
# -------------------------------------------------------------------------
from collections.abc import Callable

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import GObject
from gi.repository import GLib

# -------------------------------------------------------------------------
#
# Gramps classes
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale

_ = glocale.translation.gettext
from gramps.gen.lib import Event, EventRef, EventRoleType, EventType
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.config import config
from .eventembedlist import EventEmbedList
from .eventrefmodel import EventRefModel
from gramps.gen.errors import WindowActiveError
from gramps.gen.types import EventHandle
from gramps.gen.utils.eventsort import sort_event_refs


# -------------------------------------------------------------------------
#
# PersonEventEmbedList
#
# -------------------------------------------------------------------------
class PersonEventEmbedList(EventEmbedList):
    _WORKNAME = _("Personal")
    # _FAMNAME = _("With %(namepartner)s (%(famid)s)")
    _FAMNAME = _("Family")
    _UNKNOWNNAME = _("<Unknown>")

    _MSG = {
        "add": _("Add a new personal event"),
        "del": _("Remove the selected personal event"),
        "edit": _("Edit the selected personal event or edit family"),
        "share": _("Select an existing event"),
        "up": _("Move the selected event upwards or change family order"),
        "down": _("Move the selected event downwards or change family order"),
    }

    def __init__(
        self,
        dbstate,
        uistate,
        track,
        obj,
        config_key,
        build_model=EventRefModel,
        **kwargs,
    ):
        self.dbstate = dbstate
        self.fixed_order = config.get("behavior.fixed-event-order")
        EventEmbedList.__init__(
            self, dbstate, uistate, track, obj, config_key, build_model, **kwargs
        )

    def get_data(self):
        if not self._data or self.changed:
            if self.fixed_order:
                sort_event_refs(self.dbstate.db, self.obj.get_event_ref_list())
            self._data = [self.obj.get_event_ref_list()]
            self._groups = [(self.obj.get_handle(), self._WORKNAME, "")]
            # own family events
            family_handle_list = self.obj.get_family_handle_list()
            if family_handle_list:
                for family_handle in family_handle_list:
                    family = self.dbstate.db.get_family_from_handle(family_handle)
                    if family is None:
                        continue
                    father_handle = family.get_father_handle()
                    mother_handle = family.get_mother_handle()
                    if self.obj.get_handle() == father_handle:
                        handlepartner = mother_handle
                    else:
                        handlepartner = father_handle
                    if handlepartner:
                        partner = self.dbstate.db.get_person_from_handle(handlepartner)
                        groupname = name_displayer.display(partner)
                    else:
                        groupname = self._UNKNOWNNAME
                    self._data.append(family.get_event_ref_list())
                    self._groups.append((family_handle, self._FAMNAME, groupname))
            # we register all events that need to be tracked
            for group in self._data:
                self.callman.register_handles({"event": [eref.ref for eref in group]})
            self.changed = False

        return self._data

    def build_columns(self) -> None:
        """
        Do not sort by column if the order of the events is fixed.
        """
        EventEmbedList.build_columns(self)
        if not self.fixed_order:
            return
        for column in self.columns:
            column.set_sort_column_id(-1)
            column.set_clickable(False)

    def rebuild(self) -> None:
        """
        Keep the same event selected, as sorting can change its position.
        """
        selected = self.get_selected()
        EventEmbedList.rebuild(self)
        if selected and selected[0] == self._WORKGROUP and selected[1]:
            self._select_event(selected[1].ref)

    def _select_event(self, handle: EventHandle) -> None:
        """
        Select the personal event with the given handle, wherever the fixed
        order has put it.
        """
        if not self.fixed_order:
            return
        self.selection.unselect_all()
        for index, ref in enumerate(self.get_data()[self._WORKGROUP]):
            if ref.ref == handle:
                path = (self._WORKGROUP, index)
                self.selection.select_path(path)
                GLib.idle_add(self.tree.scroll_to_cell, path)
                break

    def object_added(self, reference: EventRef, primary: Event) -> None:
        """
        Show the new event at its place in the list.
        """
        EventEmbedList.object_added(self, reference, primary)
        self._select_event(primary.handle)

    def _move_up(
        self,
        row_from: tuple[int, int],
        obj: EventRef,
        selmethod: Callable | None = None,
    ) -> None:
        """
        With a fixed order the event can go back to where it was.
        """
        EventEmbedList._move_up(self, row_from, obj, selmethod)
        if row_from[0] == self._WORKGROUP:
            self._select_event(obj.ref)

    def _move_down(
        self,
        row_from: tuple[int, int],
        obj: EventRef,
        selmethod: Callable | None = None,
    ) -> None:
        """
        With a fixed order the event can go back to where it was.
        """
        EventEmbedList._move_down(self, row_from, obj, selmethod)
        if row_from[0] == self._WORKGROUP:
            self._select_event(obj.ref)

    def default_role(self):
        return EventRoleType(EventRoleType.PRIMARY)

    def default_types(self):
        return [
            EventType(EventType.BIRTH),
            EventType(EventType.DEATH),
            EventType(EventType.BURIAL),
        ]

    def get_ref_editor(self):
        from .. import EditEventRef

        return EditEventRef

    def editnotworkgroup(self, key):
        """
        Edit non native event in own editor
        """
        family = self.dbstate.db.get_family_from_handle(key)
        try:
            from .. import EditFamily

            EditFamily(self.dbstate, self.uistate, [], family)
        except WindowActiveError:
            pass

    def _non_native_change(self):
        """
        handle change request of non native data
        """
        from ...dialog import WarningDialog

        WarningDialog(
            _("Cannot change Family"),
            _("You cannot change Family events in the Person Editor"),
            parent=self.uistate.window,
        )

    def _move_up_group(self, groupindex):
        """
        move up pressed on the group
        If on a family group, allow to reorder the order of families
        as connected to this person.
        """
        ref = self.get_selected()
        if not ref or ref[1]:
            return
        if ref[0] == 0:
            # the workgroup: person events, cannot move up
            return
        if ref[0] == 1:
            # cannot move up, already first family
            return
        # change family list and rebuild the tabpage
        index = ref[0] - 1
        flist = self.obj.get_family_handle_list()
        handle = flist.pop(index)
        flist.insert(index - 1, handle)
        self.changed = True
        self.rebuild()
        # select the row
        # New index is index-1 but for path, add another 1 for person events.
        path = (index,)
        self.tree.get_selection().select_path(path)
        GLib.idle_add(self.tree.scroll_to_cell, path)

    def _move_down_group(self, groupindex):
        """
        move down pressed on the group
        If on a family group, allow to reorder the order of families
        as connected to this person.
        """
        ref = self.get_selected()
        if not ref or ref[1]:
            return
        if ref[0] == 0:
            # person events, cannot move down
            return
        if ref[0] == len(self._groups) - 1:
            # cannot move down, already last family
            return
        # change family list and rebuild the tabpage
        index = ref[0] - 1
        flist = self.obj.get_family_handle_list()
        handle = flist.pop(index)
        flist.insert(index + 1, handle)
        self.changed = True
        self.rebuild()
        # select the row
        # New index is index+1 but for path, add another 1 for person events.
        path = (index + 2,)
        self.tree.get_selection().select_path(path)
        GLib.idle_add(self.tree.scroll_to_cell, path)
