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
The model of the references to an event.
"""

# -------------------------------------------------------------------------
#
# Gramps classes
#
# -------------------------------------------------------------------------
from __future__ import annotations

from collections.abc import Iterable
from copy import deepcopy
from typing import Any

from gi.repository import Gtk

from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db.base import DbReadBase
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.lib import Event, EventRef, Person
from gramps.gen.lib.primaryobj import PrimaryObject
from gramps.gen.types import AnyHandle, PersonHandle
from .backrefmodel import BackRefModel

_ = glocale.translation.gettext


# -------------------------------------------------------------------------
#
# EventBackRefModel
#
# -------------------------------------------------------------------------
class EventBackRefModel(BackRefModel):
    """
    The references to an event, with a row for each role of a person.

    The rows of the people hold a copy of their event reference, which can be
    changed, and the reference as it is stored in the database, or None if it is
    new. Nothing is changed in the database here, see get_changes.
    """

    _COLUMN_TYPES = BackRefModel._COLUMN_TYPES + (str, object, object)

    COL_HANDLE = 3
    COL_ROLE = 5  # only for sorting, does not follow the changes
    COL_REF = 6
    COL_STORED_REF = 7

    def __init__(
        self, sref_list: Iterable[tuple[str, AnyHandle]], db: DbReadBase, event: Event
    ) -> None:
        """
        Create the model.

        :param sref_list: Class name and handle of the referencing objects.
        :type sref_list: iterable
        :param db: The database.
        :type db: DbReadBase
        :param event: The event that is referenced.
        :type event: Event
        """
        self.event = event
        self.removed: list[tuple[PersonHandle, EventRef]] = []
        BackRefModel.__init__(self, sref_list, db)

    def add_row(self, values: list[Any], obj: PrimaryObject) -> None:
        """
        Add a row for each reference of a person, or the row of another object.
        """
        if not isinstance(obj, Person):
            BackRefModel.add_row(self, [*values, "", None, None], obj)
            return
        for ref in obj.get_event_ref_list():
            if ref.ref == self.event.get_handle():
                self._add_person_row(obj, ref, deepcopy(ref))

    def _add_person_row(
        self, person: Person, ref: EventRef, stored: EventRef | None
    ) -> Gtk.TreeIter:
        """
        Add the row of an event reference of a person.
        """
        return self.append(
            row=[
                _("Person"),
                person.get_gramps_id(),
                name_displayer.display(person),
                person.get_handle(),
                "Person",
                str(ref.get_role()),
                ref,
                stored,
            ]
        )

    def add_reference(self, person: Person, ref: EventRef) -> Gtk.TreeIter:
        """
        Add a new reference.

        :param person: The person who takes part in the event.
        :type person: Person
        :param ref: The reference to the event, holding the role.
        :type ref: EventRef
        :returns: The iter of the new row.
        :rtype: Gtk.TreeIter
        """
        self.count += 1
        return self._add_person_row(person, ref, None)

    def remove_reference(self, node: Gtk.TreeIter) -> None:
        """
        Remove the reference of a person.
        """
        stored = self.get_value(node, self.COL_STORED_REF)
        if stored:
            self.removed.append((self.get_value(node, self.COL_HANDLE), stored))
        self.remove(node)

    def get_changes(
        self,
    ) -> list[tuple[PersonHandle, EventRef | None, EventRef | None]]:
        """
        Return the changes to be made in the database.

        :returns: The person handle, the stored reference (None if it is new) and
                  the changed reference (None if it is removed) of each change.
        :rtype: list
        """
        changes: list[tuple[PersonHandle, EventRef | None, EventRef | None]] = [
            (handle, stored, None) for handle, stored in self.removed
        ]
        for row in self:
            ref, stored = row[self.COL_REF], row[self.COL_STORED_REF]
            if ref and not (stored and ref.is_equal(stored)):
                changes.append((row[self.COL_HANDLE], stored, ref))
        return changes

    def update_people(self, handles: list[PersonHandle]) -> None:
        """
        Show the stored references of people changed elsewhere again. This drops
        the changes made here, except for the new references.
        """
        stored_rows = [row for row in self if row[self.COL_STORED_REF]]
        known = {row[self.COL_HANDLE] for row in stored_rows}
        known.update(handle for handle, stored in self.removed)
        changed = known.intersection(handles)
        self.removed = [item for item in self.removed if item[0] not in changed]
        for row in stored_rows:
            if row[self.COL_HANDLE] in changed:
                self.remove(row.iter)
        for handle in changed:
            self.add_row([], self.db.get_person_from_handle(handle))

    def delete_row(self, hndl_list: list[AnyHandle]) -> None:
        """
        Remove the rows of deleted objects, with all changes of deleted people.
        """
        BackRefModel.delete_row(self, hndl_list)
        self.removed = [item for item in self.removed if item[0] not in hndl_list]
        for row in list(self):
            if row[self.COL_REF] and row[self.COL_HANDLE] in hndl_list:
                self.remove(row.iter)
