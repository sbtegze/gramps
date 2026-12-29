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
Tests for the Extended family gramplet.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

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
from gramps.gen.lib import (
    ChildRef,
    ChildRefType,
    Date,
    Event,
    EventRef,
    EventRoleType,
    EventType,
    Family,
    FamilyRelType,
    Person,
    Surname,
)
from gramps.gen.types import PersonHandle
from gramps.gui.plug import make_gui_option
from personsiblings import GROUPS, PersonSiblings


# -------------------------------------------------------------------------
#
# TestPersonSiblings
#
# -------------------------------------------------------------------------
class TestPersonSiblings(unittest.TestCase):
    """
    Tests for finding and showing the relatives.
    """

    def setUp(self) -> None:
        """
        Create an empty database and a gramplet without its window.
        """
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.gramplet: Any = PersonSiblings.__new__(PersonSiblings)
        self.gramplet.dbstate = SimpleNamespace(db=self.db)

    def tearDown(self) -> None:
        """
        Close the database.
        """
        self.db.close()

    def person(
        self,
        name: str,
        birth: int | None = None,
        gender: int = Person.UNKNOWN,
        death: int | None = None,
    ) -> PersonHandle:
        """
        Store a person with a given name and maybe the years of birth and death.
        """
        person = Person()
        person.set_gender(gender)
        person.get_primary_name().set_first_name(name)
        person.get_primary_name().add_surname(Surname())
        with DbTxn("test", self.db) as trans:
            if birth:
                event = Event()
                event.set_type(EventType.BIRTH)
                event.set_date_object(Date(birth))
                self.db.add_event(event, trans)
                ref = EventRef()
                ref.ref = event.handle
                person.set_birth_ref(ref)
            if death:
                event = Event()
                event.set_type(EventType.DEATH)
                event.set_date_object(Date(death))
                self.db.add_event(event, trans)
                ref = EventRef()
                ref.ref = event.handle
                person.set_death_ref(ref)
            self.db.add_person(person, trans)
        return person.handle

    def family(
        self,
        father: PersonHandle | None,
        mother: PersonHandle | None,
        *children: PersonHandle,
        relation: int = ChildRefType.BIRTH,
        steps: tuple[PersonHandle, ...] = (),
        marriage: Date | None = None,
        family_type: int = FamilyRelType.MARRIED,
    ) -> None:
        """
        Store a family. The relation is the one to the father, and the steps are
        the children who are stepchildren of the mother.
        """
        family = Family()
        family.set_relationship(family_type)
        family.set_father_handle(father)
        family.set_mother_handle(mother)
        for child in children:
            ref = ChildRef()
            ref.ref = child
            ref.set_father_relation(relation)
            if child in steps:
                ref.set_mother_relation(ChildRefType.STEPCHILD)
            family.add_child_ref(ref)
        with DbTxn("test", self.db) as trans:
            if marriage:
                event = Event()
                event.set_type(EventType.MARRIAGE)
                event.set_date_object(marriage)
                self.db.add_event(event, trans)
                event_ref = EventRef()
                event_ref.ref = event.handle
                event_ref.set_role(EventRoleType.FAMILY)
                family.add_event_ref(event_ref)
            self.db.add_family(family, trans)
            for handle in filter(None, (father, mother)):
                person = self.db.get_person_from_handle(handle)
                person.add_family_handle(family.handle)
                self.db.commit_person(person, trans)
            for handle in children:
                person = self.db.get_person_from_handle(handle)
                person.add_parent_family_handle(family.handle)
                self.db.commit_person(person, trans)

    def siblings(self, handle: PersonHandle) -> list[tuple[str, bool]]:
        """
        Return the given name of the siblings, and if they are half-siblings.
        """
        found = self.gramplet.get_siblings(self.db.get_person_from_handle(handle))
        return [
            (
                self.db.get_person_from_handle(sibling)
                .get_primary_name()
                .get_first_name(),
                half,
            )
            for sibling, half in found.items()
        ]

    def test_full_siblings(self) -> None:
        """
        Children of the same family are full siblings.
        """
        child = self.person("C")
        self.family(
            self.person("F"),
            self.person("M"),
            self.person("A"),
            child,
            self.person("B"),
        )
        self.assertEqual(self.siblings(child), [("A", False), ("B", False)])

    def test_half_siblings_of_both_sides(self) -> None:
        """
        Half-siblings follow the children of the same family.
        """
        father, mother, child = self.person("F"), self.person("M"), self.person("C")
        self.family(father, self.person("W"), self.person("A"))
        self.family(father, mother, child, self.person("B"))
        self.family(None, mother, self.person("D"))
        self.assertEqual(self.siblings(child), [("B", False), ("A", True), ("D", True)])

    def test_children_of_stepfather_are_left_out(self) -> None:
        """
        The own children of a stepfather are no siblings.
        """
        father, child = self.person("F"), self.person("C")
        self.family(father, self.person("W"), self.person("A"))
        self.family(father, self.person("M"), child, relation=ChildRefType.STEPCHILD)
        self.assertEqual(self.siblings(child), [])

    def test_stepchildren_of_father_are_left_out(self) -> None:
        """
        The stepchildren of the father are no siblings.
        """
        father, child = self.person("F"), self.person("C")
        self.family(father, self.person("M"), child)
        self.family(
            father,
            self.person("W"),
            self.person("A"),
            relation=ChildRefType.STEPCHILD,
        )
        self.assertEqual(self.siblings(child), [])

    def test_no_siblings(self) -> None:
        """
        A person may have no parents, or no other children in the family.
        """
        child = self.person("C")
        self.assertEqual(self.siblings(child), [])
        self.family(self.person("F"), None, child)
        self.assertEqual(self.siblings(child), [])

    def relatives(self, handle: PersonHandle) -> list[tuple[str, str]]:
        """
        Return the given name and the relationship of the relatives, without the
        parents and step-parents.
        """
        return [
            (name, relationship)
            for name, relationship in self.all_relatives(handle)
            if relationship not in ("Parent", "Step-parent")
        ]

    def all_relatives(self, handle: PersonHandle) -> list[tuple[str, str]]:
        """
        Return the given name and the relationship of the relatives.
        """
        found = self.gramplet.get_relatives(self.db.get_person_from_handle(handle))
        return [
            (
                self.db.get_person_from_handle(relative)
                .get_primary_name()
                .get_first_name(),
                relationship,
            )
            for relative, _rank, relationship in found
        ]

    def line(self, ancestor: PersonHandle, *names: str) -> list[PersonHandle]:
        """
        Store a line of descendants, one in each generation.
        """
        line = []
        for name in names:
            child = self.person(name)
            self.family(ancestor, None, child)
            line.append(child)
            ancestor = child
        return line

    def test_all_relationships(self) -> None:
        """
        Cousins up to the third degree are found, but none removed.
        """
        top = self.person("Top")
        great, grand, parent, child = self.line(top, "Great", "Grand", "Parent", "C")
        self.line(top, "G1", "G2", "G3", "Third", "G5")
        self.line(great, "H1", "H2", "Second", "H4")
        self.line(grand, "Aunt", "First", "I3")
        self.line(parent, "Sib", "Nephew", "Grandnephew")
        self.line(child, "Own", "Grandchild")
        self.assertEqual(
            self.relatives(child),
            [
                ("Own", "Child"),
                ("Sib", "Half-sibling"),
                ("Aunt", "Uncle or aunt"),
                ("Nephew", "Nephew or niece"),
                ("First", "First cousin"),
                ("Second", "Second cousin"),
                ("Third", "Third cousin"),
            ],
        )

    def test_relationship_by_gender(self) -> None:
        """
        Aunts, uncles, nephews and nieces are told apart.
        """
        grand, parent, child = self.person("G"), self.person("P"), self.person("C")
        sibling = self.person("S")
        uncle = self.person("U", gender=Person.MALE)
        aunt = self.person("A", gender=Person.FEMALE)
        self.family(grand, None, parent, uncle, aunt)
        self.family(parent, None, child, sibling)
        nephew = self.person("N", gender=Person.MALE)
        niece = self.person("I", gender=Person.FEMALE)
        self.family(sibling, None, nephew, niece)
        self.assertEqual(
            self.relatives(child),
            [
                ("S", "Sibling"),
                ("U", "Uncle"),
                ("A", "Aunt"),
                ("N", "Nephew"),
                ("I", "Niece"),
            ],
        )

    def test_closest_relationship_wins(self) -> None:
        """
        A child of two first cousins is related to others in several ways.
        """
        top = self.person("Top")
        father = self.line(top, "G1", "Father")[1]
        grandmother, mother = self.line(top, "G2", "Mother")
        self.line(grandmother, "Aunt", "First")
        child, sibling = self.person("C"), self.person("S")
        self.family(father, mother, child, sibling)
        self.assertEqual(
            self.relatives(child),
            [("S", "Sibling"), ("Aunt", "Uncle or aunt"), ("First", "First cousin")],
        )

    def test_stepchildren_are_no_relatives(self) -> None:
        """
        The stepchildren of a sibling are no nephews or nieces.
        """
        child, sibling = self.person("C"), self.person("S")
        self.family(self.person("F"), None, child, sibling)
        self.family(sibling, None, self.person("N"), relation=ChildRefType.STEPCHILD)
        self.assertEqual(self.relatives(child), [("S", "Sibling")])

    def test_step_siblings_in_same_family(self) -> None:
        """
        Children who share no parent are step-siblings, and their children and
        the step-siblings of a parent are no relatives.
        """
        mother, child, step = self.person("M"), self.person("C"), self.person("S")
        aunt = self.person("A")
        self.family(None, self.person("G"), mother, aunt, steps=(aunt,))
        self.family(None, mother, child, self.person("B"), step, steps=(step,))
        self.family(step, None, self.person("N"))
        self.assertEqual(
            self.relatives(child), [("B", "Sibling"), ("S", "Step-sibling")]
        )
        self.assertEqual(
            self.relatives(step),
            [("N", "Child"), ("C", "Step-sibling"), ("B", "Step-sibling")],
        )

    def test_children_of_step_parent_in_own_family(self) -> None:
        """
        The children a step-parent has in another family are step-siblings.
        """
        father, child = self.person("F"), self.person("C")
        step = self.person("S")
        self.family(father, self.person("W"), step)
        self.family(father, self.person("M"), child, relation=ChildRefType.STEPCHILD)
        self.family(step, None, self.person("N"))
        self.assertEqual(self.relatives(child), [("S", "Step-sibling")])

    def test_children_of_partner_of_parent(self) -> None:
        """
        The partner of a parent is a step-parent without a common family, but
        the common children of the two are half-siblings.
        """
        mother, partner = self.person("M"), self.person("P")
        child = self.person("C", 1850)
        self.family(self.person("F"), mother, child)
        self.family(partner, mother, self.person("H", 1860))
        self.family(partner, self.person("W"), self.person("S"))
        self.assertEqual(
            self.relatives(child), [("H", "Half-sibling"), ("S", "Step-sibling")]
        )

    def test_stepchild_of_partner_is_no_step_sibling(self) -> None:
        """
        The stepchildren of a step-parent from another family are left out.
        """
        mother, partner = self.person("M"), self.person("P")
        child = self.person("C", 1850)
        self.family(None, mother, child)
        self.family(partner, mother, marriage=Date(1860))
        self.family(
            partner,
            self.person("W"),
            self.person("S"),
            relation=ChildRefType.STEPCHILD,
        )
        self.assertEqual(self.relatives(child), [])

    def test_children_sharing_one_parent_are_no_step_siblings(self) -> None:
        """
        A stepchild of only one of the parents is still a sibling.
        """
        child, other = self.person("C"), self.person("O")
        self.family(self.person("F"), self.person("M"), child, other, steps=(other,))
        self.assertEqual(self.relatives(child), [("O", "Sibling")])

    def test_family_without_known_parents(self) -> None:
        """
        The children of unknown parents are siblings.
        """
        child = self.person("C")
        self.family(None, None, child, self.person("B"))
        self.assertEqual(self.relatives(child), [("B", "Sibling")])

    def test_parents_and_step_parents(self) -> None:
        """
        The parents come first, then the step-parents of the own family and the
        partners of the parents.
        """
        father = self.person("F", gender=Person.MALE)
        mother = self.person("M", gender=Person.FEMALE)
        child = self.person("C", 1850)
        later = Date(1860)
        self.family(father, mother, child)
        self.family(father, self.person("W", gender=Person.FEMALE), marriage=later)
        self.family(self.person("H", gender=Person.MALE), mother, marriage=later)
        self.family(self.person("X"), mother, marriage=later)
        self.assertEqual(
            self.all_relatives(child),
            [
                ("F", "Father"),
                ("M", "Mother"),
                ("W", "Stepmother"),
                ("H", "Stepfather"),
                ("X", "Step-parent"),
            ],
        )

    def test_unrelated_partners_are_no_step_parents(self) -> None:
        """
        The partners a parent had before the birth or after the death of the
        child, and those without a known date, have nothing to do with the child.
        """
        before = Date(1860)
        before.set_modifier(Date.MOD_BEFORE)
        father, wife = self.person("F"), self.person("W", death=1845)
        self.family(father, wife, marriage=Date(1840))
        self.family(father, self.person("D"), self.person("H", 1845))
        self.family(self.person("X"), wife, self.person("S"))
        child = self.person("C", 1850, death=1870)
        self.family(father, self.person("M"), child, marriage=Date(1848))
        self.family(father, self.person("L"), marriage=Date(1880))
        self.family(father, self.person("U"))
        self.family(father, self.person("B"), marriage=before)
        self.assertEqual(
            self.all_relatives(child),
            [("F", "Parent"), ("M", "Parent"), ("H", "Half-sibling")],
        )

    def test_step_parent_of_child_without_birth(self) -> None:
        """
        The start of the own family is used if the birth is not known.
        """
        father, child = self.person("F"), self.person("C")
        self.family(father, self.person("W"), marriage=Date(1840))
        self.family(father, self.person("M"), child, marriage=Date(1850))
        self.family(father, self.person("L"), marriage=Date(1860))
        self.assertEqual(
            self.all_relatives(child),
            [("F", "Parent"), ("M", "Parent"), ("L", "Step-parent")],
        )

    def test_step_parent_in_own_family(self) -> None:
        """
        A father with the relation of a stepchild is a stepfather.
        """
        child = self.person("C")
        self.family(
            self.person("F", gender=Person.MALE),
            self.person("M"),
            child,
            relation=ChildRefType.STEPCHILD,
        )
        self.assertEqual(
            self.all_relatives(child), [("M", "Parent"), ("F", "Stepfather")]
        )

    def test_spouses_and_children(self) -> None:
        """
        Married and other partners are told apart, as are children and
        stepchildren.
        """
        man, wife = self.person("P"), self.person("W", gender=Person.FEMALE)
        husband = self.person("H", gender=Person.MALE)
        self.family(man, wife, self.person("A"), self.person("B"))
        self.family(man, husband)
        self.family(man, self.person("S"))
        self.family(
            man,
            self.person("U"),
            self.person("T"),
            relation=ChildRefType.STEPCHILD,
            family_type=FamilyRelType.UNMARRIED,
        )
        self.assertEqual(
            self.relatives(man),
            [
                ("W", "Wife"),
                ("H", "Husband"),
                ("S", "Spouse"),
                ("U", "Partner"),
                ("A", "Child"),
                ("B", "Child"),
                ("T", "Stepchild"),
            ],
        )

    def test_siblings_in_law(self) -> None:
        """
        The siblings of a spouse and the spouses of the siblings are included,
        but not the relatives of unmarried partners or the spouses of in-laws.
        """
        father, man, wife = self.person("F"), self.person("P"), self.person("W")
        brother, half = self.person("B"), self.person("H")
        self.family(father, self.person("M"), man, brother)
        self.family(father, self.person("N"), half)
        self.family(man, wife)
        wife_brother = self.person("WB", gender=Person.MALE)
        self.family(self.person("WF"), None, wife, wife_brother)
        self.family(wife_brother, self.person("X"))
        self.family(brother, self.person("BW", gender=Person.FEMALE))
        self.family(half, self.person("HS"))
        unmarried = FamilyRelType.UNMARRIED
        self.family(brother, self.person("BP"), family_type=unmarried)
        partner = self.person("U")
        self.family(man, partner, family_type=unmarried)
        self.family(self.person("UF"), None, partner, self.person("UB"))
        self.assertEqual(
            [item for item in self.relatives(man) if "in-law" in item[1]],
            [
                ("WB", "Brother-in-law"),
                ("BW", "Sister-in-law"),
                ("HS", "Brother-in-law or sister-in-law"),
            ],
        )
        names = [name for name, _relationship in self.relatives(man)]
        for name in ("X", "BP", "UB"):
            self.assertNotIn(name, names)

    def test_hidden_groups(self) -> None:
        """
        Relatives of a hidden group are left out, and do not appear with another
        relationship.
        """
        father, man, wife = self.person("F"), self.person("P"), self.person("W")
        self.family(father, self.person("M"), man, self.person("B"))
        self.family(man, wife, self.person("C"))
        self.gramplet.hidden = frozenset(["parents", "children"])
        self.assertEqual(self.relatives(man), [("W", "Spouse"), ("B", "Sibling")])
        self.gramplet.hidden = frozenset(GROUPS)
        self.assertEqual(self.relatives(man), [])

    def test_options(self) -> None:
        """
        The groups unchecked in the configuration are hidden and saved.
        """
        gramplet = self.gramplet
        gramplet.gui = SimpleNamespace(
            data=["children"],
            add_gui_option=lambda option: make_gui_option(option, None, None, []),
        )
        gramplet.option_dict, gramplet.option_order = {}, []
        updates: list[bool] = []
        gramplet.update = lambda: updates.append(True)
        gramplet.on_load()
        gramplet.build_options()
        (label,) = gramplet.option_order
        buttons = {
            button.get_label(): button
            for column in gramplet.get_option_widget(label).get_children()
            for button in column.get_children()
        }
        self.assertEqual(list(buttons), list(GROUPS.values()))
        self.assertEqual(
            [name for name, button in buttons.items() if not button.get_active()],
            [GROUPS["children"]],
        )
        buttons[GROUPS["children"]].set_active(True)
        buttons[GROUPS["aunts"]].set_active(False)
        buttons[GROUPS["third cousins"]].set_active(False)
        self.assertEqual(gramplet.hidden, {"children"})
        gramplet.save_update_options(None)
        self.assertEqual(gramplet.gui.data, ["aunts", "third cousins"])
        self.assertEqual(gramplet.hidden, {"aunts", "third cousins"})
        self.assertEqual(updates, [True])

    def test_clicks(self) -> None:
        """
        A double-click makes the person active, a right-click edits the person.
        """
        child, father = self.person("C"), self.person("F")
        self.family(father, None, child)
        self.gramplet.uistate = None
        self.gramplet.set_tooltip = lambda tip: None
        self.gramplet.get_active = lambda nav_type: child
        self.gramplet.set_has_data = lambda has_data: None
        active: list[tuple[str, str]] = []
        self.gramplet.set_active = lambda *args: active.append(args)
        tree = self.gramplet.build_gui()
        self.addCleanup(tree.destroy)
        self.gramplet.main()
        self.assertFalse(tree.get_activate_on_single_click())
        tree.row_activated(Gtk.TreePath(0), tree.get_column(0))
        self.assertEqual(active, [("Person", father)])

        event = SimpleNamespace(x=1.0, y=1.0)
        with patch("gramps.plugins.gramplet.children.EditPerson") as editor:
            with patch.object(tree, "get_path_at_pos", return_value=None):
                self.gramplet.cb_right_click(tree, event)
            editor.assert_not_called()
            row = (Gtk.TreePath(0), None, 0, 0)
            with patch.object(tree, "get_path_at_pos", return_value=row):
                self.gramplet.cb_right_click(tree, event)
        self.assertEqual(editor.call_args.args[3].handle, father)

    def test_no_relatives(self) -> None:
        """
        A single person has no relatives.
        """
        self.assertEqual(self.relatives(self.person("C")), [])
        self.assertEqual(list(self.gramplet.get_relatives(None)), [])

    def test_age_difference(self) -> None:
        """
        The difference is positive for older relatives, and empty if unknown.
        """

        def birth(*ymd: int, modifier: int = Date.MOD_NONE) -> Event:
            """
            Return a birth event.
            """
            event = Event()
            if ymd:
                date = Date(*ymd)
                date.set_modifier(modifier)
                event.set_date_object(date)
            return event

        active = birth(1900, 5, 10)
        for other, expected in (
            (birth(1895, 5, 10), "+ 5 years"),
            (birth(1902, 6, 1), "- 2 years"),
            (birth(1900, 8, 10), "- 3 months"),
            (birth(1900, 5, 10), "0 days"),
            (birth(1750, 5, 10), "+ 150 years"),
            (birth(1890, 5, 10, modifier=Date.MOD_ABOUT), "+ about 10 years"),
            (birth(), ""),
            (None, ""),
        ):
            with self.subTest(expected=expected):
                text, days = self.gramplet.get_age_difference(active, other)
                self.assertEqual(text, expected)
                if expected[:1] in "+-" and expected:
                    self.assertEqual(days > 0, expected[0] == "+")
        self.assertEqual(self.gramplet.get_age_difference(None, active)[0], "")
        before = birth(1900, modifier=Date.MOD_BEFORE)
        earlier = birth(1890, modifier=Date.MOD_BEFORE)
        self.assertEqual(self.gramplet.get_age_difference(before, earlier)[0], "")

    def test_rows(self) -> None:
        """
        The rows are sorted by the relationship and then from the youngest to the
        oldest, the ones without a birth date come last.
        """
        child = self.person("C", 1870)
        father = self.person("F", 1820)
        half, late = self.person("A", 1850), self.person("L", 1890)
        early, undated = self.person("E", 1860), self.person("B")
        self.family(father, self.person("M", 1830), child, undated, early, late)
        self.family(father, self.person("W", 1825), half)
        self.family(late, None, self.person("N", 1880))
        self.gramplet.uistate = None
        self.gramplet.set_tooltip = lambda tip: None
        self.gramplet.get_active = lambda nav_type: child
        has_data: list[bool] = []
        self.gramplet.set_has_data = has_data.append
        self.addCleanup(self.gramplet.build_gui().destroy)
        for _count in range(2):  # the order is kept when filled again
            self.gramplet.main()
            rows = [
                (row[1].strip(", "), row[2], row[4], row[6])
                for row in self.gramplet.model.model
            ]
            self.assertEqual(
                rows,
                [
                    ("M", "Parent", "+ 40 years", "1830"),
                    ("F", "Parent", "+ 50 years", "1820"),
                    ("L", "Sibling", "- 20 years", "1890"),
                    ("E", "Sibling", "+ 10 years", "1860"),
                    ("B", "Sibling", "", ""),
                    ("A", "Half-sibling", "+ 20 years", "1850"),
                    ("N", "Nephew or niece", "- 10 years", "1880"),
                ],
            )
        self.gramplet.update_has_data()
        self.assertEqual(has_data, [True, True, True])


if __name__ == "__main__":
    unittest.main()
