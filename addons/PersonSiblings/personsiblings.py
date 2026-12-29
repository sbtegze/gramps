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
Gramplet showing the parents, spouses, children, siblings, cousins, aunts,
uncles, nephews and nieces of a person.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from collections.abc import Iterable, Iterator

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
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.lib import (
    ChildRef,
    ChildRefType,
    Date,
    Event,
    Family,
    FamilyRelType,
    Person,
)
from gramps.gen.plug.menu import BooleanListOption
from gramps.gen.plug.report.utils import find_spouse
from gramps.gen.types import PersonHandle
from gramps.gen.utils.db import (
    get_birth_or_fallback,
    get_death_or_fallback,
    get_marriage_or_fallback,
)
from gramps.gui.listmodel import INTEGER, ListModel, NOSORT
from gramps.gui.widgets.persistenttreeview import PersistentTreeView
from gramps.plugins.gramplet.children import Children

try:
    _trans = glocale.get_addon_translator(__file__)
except ValueError:
    # the addon is not translated to this language
    _trans = glocale.translation
_ = _trans.gettext

# Sorts the people without a birth date after all others
NO_DATE = "9" * 12
NO_DIFFERENCE = 10**9

# The groups of relatives which can be hidden. The keys are saved.
GROUPS = {
    "parents": _("Parents"),
    "step-parents": _("Step-parents"),
    "spouses": _("Spouses and partners"),
    "children": _("Children"),
    "stepchildren": _("Stepchildren"),
    "siblings": _("Siblings"),
    "half-siblings": _("Half-siblings"),
    "step-siblings": _("Step-siblings"),
    "siblings-in-law": _("Siblings-in-law"),
    "aunts": _("Uncles and aunts"),
    "nephews": _("Nephews and nieces"),
    "first cousins": _("First cousins"),
    "second cousins": _("Second cousins"),
    "third cousins": _("Third cousins"),
}


# -------------------------------------------------------------------------
#
# PersonSiblings
#
# -------------------------------------------------------------------------
class PersonSiblings(Children):
    """
    Displays the parents, spouses, children and siblings of a person, including
    the step-parents, half-siblings and step-siblings, and the siblings-in-law,
    aunts, uncles, nephews, nieces and cousins up to the third degree.
    """

    hidden: frozenset[str] = frozenset()

    def on_load(self) -> None:
        """
        Load the hidden groups. Those are saved instead of the visible ones, so
        that a group added later is visible.
        """
        self.hidden = frozenset(self.gui.data)

    def build_options(self) -> None:
        """
        Build the check boxes of the groups for the configuration dialog.
        """
        option = BooleanListOption(_("Relatives shown"))
        for group, label in GROUPS.items():
            option.add_button(label, group not in self.hidden)
        self.add_option(option)

    def save_update_options(self, obj: Gtk.Widget) -> None:
        """
        Save the hidden groups and refresh the list.
        """
        values = self.get_option(_("Relatives shown")).get_value().split(",")
        self.gui.data = [
            group for group, value in zip(GROUPS, values) if value != "True"
        ]
        self.hidden = frozenset(self.gui.data)
        self.update()

    def build_gui(self) -> Gtk.Widget:
        """
        Build the GUI interface.
        """
        tip = _(
            "Double-click a row to make the person active.\n"
            "Right-click a row to edit the person.\n"
            "Age difference: + is older, - is younger than the active person."
        )
        self.set_tooltip(tip)
        top = PersistentTreeView(self.uistate, "personrelatives")
        titles = [
            (
                "",
                NOSORT,
                50,
            ),
            (_("Name"), 1, 250),
            (_("Degree of Relationship"), 3, 120),
            ("", 3, 100),
            (_("Age Difference"), 5, 100),
            ("", 5, 100, INTEGER),
            (_("Birth Date"), 7, 100),
            ("", 7, 100),
            (_("Death Date"), 9, 100),
            ("", 9, 100),
        ]
        self.model = ListModel(top, titles, right_click=self.cb_right_click)
        top.connect("row-activated", self.cb_row_activated)
        self.model.model.set_sort_column_id(3, Gtk.SortType.ASCENDING)
        return top

    def cb_row_activated(
        self, tree: Gtk.TreeView, path: Gtk.TreePath, _column: Gtk.TreeViewColumn
    ) -> None:
        """
        Make the person in the row active.
        """
        self.set_active("Person", tree.get_model()[path][0])

    def cb_right_click(self, tree: Gtk.TreeView, event: Gdk.EventButton) -> None:
        """
        Edit the person in the row under the mouse pointer.
        """
        row = tree.get_path_at_pos(int(event.x), int(event.y))
        if row:
            tree.get_selection().select_path(row[0])
            self.edit_person(tree)

    def db_changed(self) -> None:
        """
        Update the relatives when a person or family changes.
        """
        self.connect(self.dbstate.db, "person-update", self.update)
        self.connect(self.dbstate.db, "family-update", self.update)

    def active_changed(self, handle: PersonHandle) -> None:
        """
        Show the relatives of the new active person.
        """
        self.update()

    def main(self) -> None:
        """
        Fill the list with the relatives of the active person.
        """
        active_handle = self.get_active("Person")
        self.model.clear()
        if active_handle:
            active = self.dbstate.db.get_person_from_handle(active_handle)
            birth = get_birth_or_fallback(self.dbstate.db, active)
            for relative in self.get_relatives(active):
                self.add_relative(birth, *relative)
        self.set_has_data(self.model.count > 0)

    def update_has_data(self) -> None:
        """
        Mark the gramplet as empty if there are no relatives.
        """
        active_handle = self.get_active("Person")
        if active_handle:
            active = self.dbstate.db.get_person_from_handle(active_handle)
            self.set_has_data(next(self.get_relatives(active), None) is not None)
        else:
            self.set_has_data(False)

    def get_relatives(
        self, active_person: Person | None
    ) -> Iterator[tuple[PersonHandle, int, str]]:
        """
        Yield the relatives as (handle, rank, relationship) tuples, the closest
        ones first. Somebody related in several ways is only returned with the
        closest relationship, and not at all if that group is hidden.
        """
        if active_person is None:
            return
        # the active person, the parents, grandparents and great-grandparents
        generations: list[list[PersonHandle]] = [[active_person.handle]]
        while len(generations) < 4:
            generations.append(self.get_all_parents(generations[-1]))
        seen = {handle for generation in generations for handle in generation}
        seen.difference_update(generations[1])

        partners = self.get_partners(active_person)
        spouses = self.get_spouses(generations[0])
        siblings = self.get_siblings(active_person)
        half_siblings = [handle for handle, half in siblings.items() if half]
        full_siblings = [handle for handle, half in siblings.items() if not half]
        in_laws = self.get_all_siblings(spouses) + self.get_spouses(siblings)
        aunts = self.get_all_siblings(generations[1])
        nephews = self.get_descendants(siblings, 1)
        cousins = [
            self.get_descendants(aunts, 1),
            self.get_descendants(self.get_all_siblings(generations[2]), 2),
            self.get_descendants(self.get_all_siblings(generations[3]), 3),
        ]
        groups: list[tuple[str, Iterable[PersonHandle], tuple[str, ...]]] = [
            ("parents", generations[1], (_("Father"), _("Mother"), _("Parent"))),
            (
                "step-parents",
                self.get_step_parents(active_person),
                (_("Stepfather"), _("Stepmother"), _("Step-parent")),
            ),
            ("spouses", spouses, (_("Husband"), _("Wife"), _("Spouse"))),
            ("spouses", partners, (_("Partner"),) * 3),
            (
                "children",
                self.get_descendants(generations[0], 1),
                (_("Child"),) * 3,
            ),
            # the own children have been returned before
            (
                "stepchildren",
                self.get_family_children(active_person),
                (_("Stepchild"),) * 3,
            ),
            ("siblings", full_siblings, (_("Sibling"),) * 3),
            ("half-siblings", half_siblings, (_("Half-sibling"),) * 3),
            (
                "step-siblings",
                self.get_step_siblings(active_person),
                (_("Step-sibling"),) * 3,
            ),
            (
                "siblings-in-law",
                in_laws,
                (
                    _("Brother-in-law"),
                    _("Sister-in-law"),
                    _("Brother-in-law or sister-in-law"),
                ),
            ),
            ("aunts", aunts, (_("Uncle"), _("Aunt"), _("Uncle or aunt"))),
            ("nephews", nephews, (_("Nephew"), _("Niece"), _("Nephew or niece"))),
            ("first cousins", cousins[0], (_("First cousin"),) * 3),
            ("second cousins", cousins[1], (_("Second cousin"),) * 3),
            ("third cousins", cousins[2], (_("Third cousin"),) * 3),
        ]
        for rank, (group, handles, (male, female, other)) in enumerate(groups):
            for handle in handles:
                if handle in seen:
                    continue
                seen.add(handle)
                if group in self.hidden:
                    continue
                person = self.dbstate.db.get_person_from_handle(handle)
                relationship = {Person.MALE: male, Person.FEMALE: female}.get(
                    person.get_gender(), other
                )
                yield handle, rank, relationship

    def get_partners(self, active_person: Person) -> dict[PersonHandle, bool]:
        """
        Return the handles of the partners, with True for a spouse.
        """
        partners: dict[PersonHandle, bool] = {}
        for family_handle in active_person.get_family_handle_list():
            family = self.dbstate.db.get_family_from_handle(family_handle)
            handle = find_spouse(active_person, family)
            if handle:
                married = family.get_relationship() == FamilyRelType.MARRIED
                partners[handle] = married or partners.get(handle, False)
        return partners

    def get_spouses(self, handles: Iterable[PersonHandle]) -> list[PersonHandle]:
        """
        Return the spouses of all given people, without unmarried partners.
        """
        spouses: dict[PersonHandle, None] = {}
        for handle in handles:
            person = self.dbstate.db.get_person_from_handle(handle)
            for partner, married in self.get_partners(person).items():
                if married:
                    spouses[partner] = None
        return list(spouses)

    def get_family_children(self, active_person: Person) -> Iterator[PersonHandle]:
        """
        Yield all children in the families of a person, including stepchildren.
        """
        for family_handle in active_person.get_family_handle_list():
            family = self.dbstate.db.get_family_from_handle(family_handle)
            for child_ref in family.get_child_ref_list():
                yield child_ref.ref

    def get_all_parents(self, handles: Iterable[PersonHandle]) -> list[PersonHandle]:
        """
        Return the parents of all given people, without step-parents.
        """
        db = self.dbstate.db
        parents: dict[PersonHandle, None] = {}
        for handle in handles:
            person = db.get_person_from_handle(handle)
            for family_handle in person.get_parent_family_handle_list():
                family = db.get_family_from_handle(family_handle)
                for child_ref in family.get_child_ref_list():
                    if child_ref.ref == handle:
                        parents.update(
                            dict.fromkeys(self.get_parents(family, child_ref))
                        )
        return list(parents)

    def get_all_siblings(self, handles: Iterable[PersonHandle]) -> list[PersonHandle]:
        """
        Return the siblings of all given people.
        """
        siblings: dict[PersonHandle, bool] = {}
        for handle in handles:
            person = self.dbstate.db.get_person_from_handle(handle)
            siblings.update(self.get_siblings(person))
        return list(siblings)

    def get_descendants(
        self, handles: Iterable[PersonHandle], generations: int
    ) -> Iterator[PersonHandle]:
        """
        Yield the descendants the given number of generations below the given
        people, without stepchildren.
        """
        db = self.dbstate.db
        if not generations:
            yield from handles
            return
        for handle in self.get_descendants(handles, generations - 1):
            person = db.get_person_from_handle(handle)
            for family_handle in person.get_family_handle_list():
                family = db.get_family_from_handle(family_handle)
                for child_ref in family.get_child_ref_list():
                    if handle in self.get_parents(family, child_ref):
                        yield child_ref.ref

    def get_siblings(self, active_person: Person) -> dict[PersonHandle, bool]:
        """
        Return the handles of the siblings, with True for a half-sibling from
        another family of a parent. Step-siblings are left out.
        """
        db = self.dbstate.db
        siblings: dict[PersonHandle, bool] = {}
        parents: list[PersonHandle] = []
        for family_handle in active_person.get_parent_family_handle_list():
            family = db.get_family_from_handle(family_handle)
            for child_ref in family.get_child_ref_list():
                if child_ref.ref == active_person.handle:
                    parents += self.get_parents(family, child_ref)
                elif not self.is_step_sibling(family, active_person, child_ref):
                    siblings[child_ref.ref] = False

        for parent_handle in parents:
            parent = db.get_person_from_handle(parent_handle)
            for family_handle in parent.get_family_handle_list():
                family = db.get_family_from_handle(family_handle)
                for child_ref in family.get_child_ref_list():
                    if (
                        child_ref.ref != active_person.handle
                        and parent_handle in self.get_parents(family, child_ref)
                    ):
                        siblings.setdefault(child_ref.ref, True)
        return siblings

    def get_step_siblings(self, active_person: Person) -> Iterator[PersonHandle]:
        """
        Yield the step-siblings recorded in the same family, followed by the
        children of the step-parents. These may include half-siblings.
        """
        for family_handle in active_person.get_parent_family_handle_list():
            family = self.dbstate.db.get_family_from_handle(family_handle)
            for child_ref in family.get_child_ref_list():
                if self.is_step_sibling(family, active_person, child_ref):
                    yield child_ref.ref
        yield from self.get_descendants(self.get_step_parents(active_person), 1)

    def get_step_parents(self, active_person: Person) -> list[PersonHandle]:
        """
        Return the step-parents. They are in the family of the active person, or
        became the partner of a parent during the life of the active person.
        Former partners and those without a known date are left out.
        """
        db = self.dbstate.db
        parents = self.get_all_parents([active_person.handle])
        families = [
            db.get_family_from_handle(handle)
            for handle in active_person.get_parent_family_handle_list()
        ]
        birth = self.get_sort_value(get_birth_or_fallback(db, active_person)) or max(
            (self.get_family_start(family) for family in families), default=0
        )
        death = self.get_sort_value(get_death_or_fallback(db, active_person))
        for parent_handle in parents:
            parent = db.get_person_from_handle(parent_handle)
            for family_handle in parent.get_family_handle_list():
                family = db.get_family_from_handle(family_handle)
                start = self.get_family_start(family)
                if birth and start > birth and not 0 < death < start:
                    families.append(family)
        step_parents: dict[PersonHandle, None] = {}
        for family in families:
            for handle in (family.get_father_handle(), family.get_mother_handle()):
                if handle and handle not in parents:
                    step_parents[handle] = None
        return list(step_parents)

    def get_family_start(self, family: Family) -> int:
        """
        Return the sort value of the marriage or of the birth of the first common
        child, whichever is earlier, or 0 if none of them is known.
        """
        db = self.dbstate.db
        events = [get_marriage_or_fallback(db, family)]
        for child_ref in family.get_child_ref_list():
            if len(self.get_parents(family, child_ref)) == 2:
                child = db.get_person_from_handle(child_ref.ref)
                events.append(get_birth_or_fallback(db, child))
        return min(filter(None, map(self.get_sort_value, events)), default=0)

    @staticmethod
    def get_sort_value(event: Event | None) -> int:
        """
        Return the sort value of the date of an event, or 0 if it is not known or
        only known to be before another date.
        """
        if not event or event.get_date_object().get_modifier() == Date.MOD_BEFORE:
            return 0
        return event.get_date_object().get_sort_value()

    def is_step_sibling(
        self, family: Family, active_person: Person, child_ref: ChildRef
    ) -> bool:
        """
        Return True if a child of the family of the active person does not share
        any of the known parents with the active person.
        """
        if child_ref.ref == active_person.handle:
            return False
        if not (family.get_father_handle() or family.get_mother_handle()):
            return False
        parents = self.get_parents(family, child_ref)
        return not any(
            handle in parents
            for own_ref in family.get_child_ref_list()
            if own_ref.ref == active_person.handle
            for handle in self.get_parents(family, own_ref)
        )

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

    @staticmethod
    def get_age_difference(
        active_birth: Event | None, birth: Event | None
    ) -> tuple[str, int]:
        """
        Return the age difference as a text and in days. It is positive if the
        relative is older than the active person.
        """
        if not active_birth or not birth:
            return "", NO_DIFFERENCE
        active_date, date = active_birth.get_date_object(), birth.get_date_object()
        days = active_date.get_sort_value() - date.get_sort_value()
        span = active_date - date if days > 0 else date - active_date
        modifiers = {active_date.get_modifier(), date.get_modifier()}
        # nothing is known about the order of two dates before or after others
        if not span.is_valid() or modifiers in ({Date.MOD_BEFORE}, {Date.MOD_AFTER}):
            return "", NO_DIFFERENCE
        text = span.format(precision=1, as_age=False)
        if days:
            text = ("+ " if days > 0 else "- ") + text
        return text, days

    def add_relative(
        self,
        active_birth: Event | None,
        handle: PersonHandle,
        rank: int,
        relationship: str,
    ) -> None:
        """
        Add a relative to the model.
        """
        person = self.dbstate.db.get_person_from_handle(handle)
        name = name_displayer.display(person)
        birth = get_birth_or_fallback(self.dbstate.db, person)
        birth_date, birth_sort, birth_place = self.get_date_place(birth)
        # the youngest come first within the same relationship, the undated last
        rank_sort = f"{rank:02d}{10**12 - int(birth_sort):013d}"
        if not int(birth_sort):
            birth_sort = NO_DATE
        death = get_death_or_fallback(self.dbstate.db, person)
        death_date, death_sort, death_place = self.get_date_place(death)
        self.model.add(
            (
                handle,
                name,
                relationship,
                rank_sort,
                *self.get_age_difference(active_birth, birth),
                birth_date,
                birth_sort,
                death_date,
                death_sort,
            )
        )
