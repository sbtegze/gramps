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
Gramplet showing the siblings of a person.
"""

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
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.lib import ChildRef, ChildRefType, Family, Person
from gramps.gen.plug.report.utils import find_spouse
from gramps.gen.types import PersonHandle
from gramps.gen.utils.db import get_birth_or_fallback, get_death_or_fallback
from gramps.gui.listmodel import ListModel, NOSORT
from gramps.gui.widgets.persistenttreeview import PersistentTreeView
from gramps.plugins.gramplet.children import Children

_ = glocale.translation.gettext


# -------------------------------------------------------------------------
#
# PersonSiblings
#
# -------------------------------------------------------------------------
class PersonSiblings(Children):
    """
    Displays the siblings of a person, including the half-siblings.
    """

    def build_gui(self) -> Gtk.Widget:
        """
        Build the GUI interface.
        """
        tip = _("Double-click on a row to edit the selected sibling.")
        self.set_tooltip(tip)
        top = PersistentTreeView(self.uistate, "siblings")
        titles = [
            (
                "",
                NOSORT,
                50,
            ),
            (_("Sibling"), 1, 250),
            (_("Birth Date"), 3, 100),
            ("", 3, 100),
            (_("Death Date"), 5, 100),
            ("", 5, 100),
            (_("Other Parent"), 6, 250),
        ]
        self.model = ListModel(top, titles, event_func=self.edit_person)
        return top

    def db_changed(self) -> None:
        """
        Update the siblings when a person or family changes.
        """
        self.connect(self.dbstate.db, "person-update", self.update)
        self.connect(self.dbstate.db, "family-update", self.update)

    def active_changed(self, handle: PersonHandle) -> None:
        """
        Show the siblings of the new active person.
        """
        self.update()

    def main(self) -> None:
        """
        Fill the list with the siblings of the active person.
        """
        active_handle = self.get_active("Person")
        self.model.clear()
        if active_handle:
            active = self.dbstate.db.get_person_from_handle(active_handle)
            for handle, other_parent in self.get_siblings(active):
                self.add_sibling(handle, other_parent)
        self.set_has_data(self.model.count > 0)

    def update_has_data(self) -> None:
        """
        Mark the gramplet as empty if there are no siblings.
        """
        active_handle = self.get_active("Person")
        if active_handle:
            active = self.dbstate.db.get_person_from_handle(active_handle)
            self.set_has_data(bool(self.get_siblings(active)))
        else:
            self.set_has_data(False)

    def get_siblings(
        self, active_person: Person | None
    ) -> list[tuple[PersonHandle, str]]:
        """
        Return the siblings as (handle, other parent) tuples. The other parent
        is the name of the parent a half-sibling does not share with the active
        person, and empty for the children of the same family.
        """
        if active_person is None:
            return []
        db = self.dbstate.db
        siblings: dict[PersonHandle, str] = {}
        parents: list[PersonHandle] = []
        for family_handle in active_person.get_parent_family_handle_list():
            family = db.get_family_from_handle(family_handle)
            for child_ref in family.get_child_ref_list():
                if child_ref.ref == active_person.handle:
                    parents += self.get_parents(family, child_ref)
                else:
                    siblings[child_ref.ref] = ""

        for parent_handle in parents:
            parent = db.get_person_from_handle(parent_handle)
            for family_handle in parent.get_family_handle_list():
                family = db.get_family_from_handle(family_handle)
                spouse_handle = find_spouse(parent, family)
                if spouse_handle:
                    spouse = db.get_person_from_handle(spouse_handle)
                    other_parent = name_displayer.display(spouse)
                else:
                    other_parent = _("Unknown")
                for child_ref in family.get_child_ref_list():
                    if (
                        child_ref.ref != active_person.handle
                        and parent_handle in self.get_parents(family, child_ref)
                    ):
                        siblings.setdefault(child_ref.ref, other_parent)
        return list(siblings.items())

    @staticmethod
    def get_parents(family: Family, child_ref: ChildRef) -> list[PersonHandle]:
        """
        Return the handles of the parents in a family, without step-parents.
        """
        return [
            handle
            for handle, relation in (
                (family.get_father_handle(), child_ref.get_father_relation()),
                (family.get_mother_handle(), child_ref.get_mother_relation()),
            )
            if handle and relation not in (ChildRefType.NONE, ChildRefType.STEPCHILD)
        ]

    def add_sibling(self, handle: PersonHandle, other_parent: str) -> None:
        """
        Add a sibling to the model.
        """
        sibling = self.dbstate.db.get_person_from_handle(handle)
        name = name_displayer.display(sibling)
        birth = get_birth_or_fallback(self.dbstate.db, sibling)
        birth_date, birth_sort, birth_place = self.get_date_place(birth)
        death = get_death_or_fallback(self.dbstate.db, sibling)
        death_date, death_sort, death_place = self.get_date_place(death)
        self.model.add(
            (
                handle,
                name,
                birth_date,
                birth_sort,
                death_date,
                death_sort,
                other_parent,
            )
        )
