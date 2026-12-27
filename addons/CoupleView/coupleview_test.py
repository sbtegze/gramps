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
Unittest for the couple view
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from collections.abc import Callable
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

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
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.dbstate import DbState
from gramps.gen.lib import (
    ChildRef,
    ChildRefType,
    Date,
    Event,
    EventRef,
    EventType,
    Family,
    FamilyRelType,
    Person,
    Place,
    PlaceName,
    Surname,
    Tag,
)
from gramps.gen.lib.date import Today
from gramps.gen.types import FamilyHandle, PersonHandle
from gramps.gui.displaystate import History
from coupleview import (
    CoupleView,
    get_children,
    get_columns,
)

BIRTH = EventType.BIRTH
BAPTISM = EventType.BAPTISM
DEATH = EventType.DEATH
BURIAL = EventType.BURIAL
THIS_YEAR = Today().get_year()
PARENTS = "Add a new set of parents"

# type, year and place name
_Event = tuple[int, int | None, str | None]


# -------------------------------------------------------------------------
#
# TestCoupleView
#
# -------------------------------------------------------------------------
class TestCoupleView(unittest.TestCase):
    """
    Tests for the couple view.
    """

    def setUp(self) -> None:
        """
        Create the view of an empty database.
        """
        self.dbstate = DbState()
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.dbstate.change_database(self.db)
        self.uistate = MagicMock(window=Gtk.Window(), symbols=True, death_symbol=2)
        self.history = History(self.dbstate, "Person")
        self.uistate.get_history = lambda *args: self.history
        self.uistate.get_active = lambda *args: self.history.present()
        pdata: Any = SimpleNamespace(
            id="coupleview", category=("Relationships", "Relationships")
        )
        self.view = CoupleView(pdata, self.dbstate, self.uistate)
        self.view.build_widget()
        self.view.active = True
        self.history.connect("active-changed", self.view.goto_active)

    def tearDown(self) -> None:
        """
        Close the database.
        """
        self.db.close()

    def person(
        self, name: str, *events: _Event, gender: int = Person.MALE
    ) -> PersonHandle:
        """Store a person having (type, year, place name) events."""
        person = Person()
        person.set_gender(gender)
        person.get_primary_name().set_first_name(name)
        person.get_primary_name().add_surname(Surname())
        with DbTxn("test", self.db) as trans:
            for etype, year, place_name in events:
                event = Event()
                event.set_type(etype)
                if year:
                    event.set_date_object(Date(year))
                if place_name:
                    place = Place()
                    place.set_name(PlaceName(value=place_name))
                    event.set_place_handle(self.db.add_place(place, trans))
                self.db.add_event(event, trans)
                ref = EventRef()
                ref.ref = event.handle
                person.add_event_ref(ref)
            self.db.set_birth_death_index(person)
            self.db.add_person(person, trans)
        return person.handle

    def family(
        self,
        father: PersonHandle | None,
        mother: PersonHandle | None,
        *children: PersonHandle,
        relation: int = ChildRefType.BIRTH,
    ) -> FamilyHandle:
        """Store a family. The relation is the one to the father."""
        family = Family()
        family.set_father_handle(father)
        family.set_mother_handle(mother)
        for child in children:
            ref = ChildRef()
            ref.ref = child
            ref.set_father_relation(relation)
            family.add_child_ref(ref)
        with DbTxn("test", self.db) as trans:
            self.db.add_family(family, trans)
            for handle in (father, mother):
                if handle:
                    person = self.db.get_person_from_handle(handle)
                    person.add_family_handle(family.handle)
                    self.db.commit_person(person, trans)
            for handle in children:
                person = self.db.get_person_from_handle(handle)
                person.add_parent_family_handle(family.handle)
                self.db.commit_person(person, trans)
        return family.handle

    def children(self, family_handle: FamilyHandle) -> list[tuple[PersonHandle, bool]]:
        """
        Return the children of a family, and whether they are shared.
        """
        family = self.db.get_family_from_handle(family_handle)
        couple = (family.get_father_handle(), family.get_mother_handle())
        found = get_children(self.db, family, couple)
        return [(handle, shared) for handle, _, shared in found]

    @staticmethod
    def widgets(container: Gtk.Container) -> list[Gtk.Widget]:
        """Return the children of a container in reading order."""
        children = container.get_children()
        if isinstance(container, Gtk.Grid):
            children.sort(
                key=lambda child: (
                    container.child_get_property(child, "top-attach"),
                    container.child_get_property(child, "left-attach"),
                )
            )
        return children

    @staticmethod
    def texts(widget: Gtk.Widget) -> list[str]:
        """Return the texts of all labels in a widget."""
        if isinstance(widget, Gtk.Label):
            return [widget.get_text()]
        texts = []
        if isinstance(widget, Gtk.Container):
            for child in TestCoupleView.widgets(widget):
                texts += TestCoupleView.texts(child)
        return texts

    def buttons(self, widget: Gtk.Widget, kind: str = "") -> list[Gtk.Button]:
        """Return the buttons with a tooltip, or by default those of pagers."""
        if isinstance(widget, Gtk.Button):
            tooltip = widget.get_tooltip_text() or ""
            found = tooltip.startswith(kind) if kind else not tooltip
            return [widget] if found else []
        found = []
        if isinstance(widget, Gtk.Container):
            for child in self.widgets(widget):
                found += self.buttons(child, kind)
        return found

    def names(self, cards: list[Gtk.Widget]) -> list[str]:
        """
        Return the names on the cards of persons.
        """
        texts = [self.texts(card)[0] for card in cards]
        return [text.split("  ")[0].strip("\u2640\u2642, ") for text in texts]

    def text(self, handle: PersonHandle) -> str:
        """Return the short description of a person."""
        return "\n".join(self.texts(self.view._build_card(handle, None)))

    # children

    def test_children_by_birth(self) -> None:
        """
        Children are ordered by birth or baptism, unknown ones are last.
        """
        undated = self.person("U")
        young = self.person("Y", (BIRTH, 1880, None))
        old = self.person("O", (BIRTH, None, None), (BAPTISM, 1870, None))
        family = self.family(self.person("F"), self.person("M"), undated, young, old)
        self.assertEqual(
            self.children(family), [(old, True), (young, True), (undated, True)]
        )

    def test_child_of_one_partner(self) -> None:
        """
        Children of other partners are included, but not shared.
        """
        father, wife1, wife2 = self.person("F"), self.person("W1"), self.person("W2")
        half1 = self.person("H1", (BIRTH, 1870, None))
        shared = self.person("S", (BIRTH, 1880, None))
        half2 = self.person("H2", (BIRTH, 1875, None))
        self.family(father, wife1, half1)
        family = self.family(father, wife2, shared)
        self.family(None, wife2, half2)
        self.assertEqual(
            self.children(family), [(half1, False), (half2, False), (shared, True)]
        )

    def test_parents_in_separate_families(self) -> None:
        """A child of both partners need not be in a common family."""
        father, mother, child = self.person("F"), self.person("M"), self.person("C")
        family = self.family(father, mother)
        self.family(father, None, child)
        self.family(None, mother, child)
        self.assertEqual(self.children(family), [(child, True)])

    def test_unknown_partner(self) -> None:
        """
        The children of an unknown partner are only shared in that family.
        """
        father, own, other = self.person("F"), self.person("A"), self.person("B")
        family = self.family(father, None, own)
        self.family(father, self.person("M"), other)
        self.assertEqual(self.children(family), [(own, True), (other, False)])

    def test_stepchild(self) -> None:
        """
        A stepchild of one partner is not shared.
        """
        child = self.person("C")
        family = self.family(
            self.person("F"), self.person("M"), child, relation=ChildRefType.STEPCHILD
        )
        self.assertEqual(self.children(family), [(child, False)])

    # texts

    def test_vital_events(self) -> None:
        """
        A card has the ID, the birth and the death.
        """
        text = self.text(self.person("P", (BIRTH, 1850, "Alba"), (DEATH, 1900, "Bree")))
        for part in ("I0000", "1850, Alba", "1900, Bree"):
            self.assertIn(part, text)

    def test_baptism_and_burial_replace_undated(self) -> None:
        """
        A dated fallback is better than an undated birth or death.
        """
        text = self.text(
            self.person(
                "P",
                (BIRTH, None, "Alba"),
                (BAPTISM, 1850, None),
                (DEATH, None, None),
                (BURIAL, 1900, None),
            )
        )
        self.assertIn("1850", text)
        self.assertIn("1900", text)
        self.assertNotIn("Alba", text)

    def test_age_if_alive(self) -> None:
        """
        A living person has an age instead of the death.
        """
        text = self.text(self.person("P", (BIRTH, THIS_YEAR - 30, None)))
        self.assertIn("Age", text)
        self.assertNotIn("unknown", text)

    def test_dead_without_details(self) -> None:
        """
        The death of a dead person is unknown without any details.
        """
        for person in (
            self.person("P", (BIRTH, THIS_YEAR - 30, None), (DEATH, None, None)),
            self.person("P", (BIRTH, 1700, None)),
        ):
            self.assertIn("unknown", self.text(person))
            self.assertNotIn("Age", self.text(person))

    def test_markup_is_escaped(self) -> None:
        """
        Special characters of a name are shown as they are.
        """
        self.assertIn("A <b> & C", self.text(self.person("A <b> & C")))

    def details(self, handle: PersonHandle) -> list[tuple[str, str]]:
        """
        Return the titles and texts on a partner.
        """
        person = self.db.get_person_from_handle(handle)
        return self.view._get_details(person)

    def test_details_of_dead_partner(self) -> None:
        """
        A dead partner has four events, even if they are not known.
        """
        person = self.person(
            "P", (BIRTH, None, None), (BAPTISM, 1850, "Alba"), (BURIAL, 1900, None)
        )
        self.assertEqual(
            self.details(person),
            [
                ("Birth", ""),
                ("Baptism", "1850, Alba"),
                ("Death", "unknown"),
                ("Burial", "1900"),
            ],
        )

    def test_details_of_living_partner(self) -> None:
        """
        A living partner has an age instead of death and burial.
        """
        details = self.details(self.person("P", (BIRTH, THIS_YEAR - 30, None)))
        self.assertEqual([title for title, _ in details], ["Birth", "Baptism", "Age"])

    def test_other_parent_of_half_sibling(self) -> None:
        """
        The other parent of a half-sibling is named.
        """
        father, half = self.person("F"), self.person("H")
        self.family(father, self.person("W1"), half)
        family = self.family(father, self.person("W2"), self.person("C"))
        self.view._show_person(father, family)
        # the last text is the unknown birth
        texts = [self.texts(card)[:-1] for card in self.view.child_cards]
        self.assertEqual(
            texts,
            [["\u2642 , C", "I00004"], ["\u00bd \u2642 , H", "I00001", "(, W1)"]],
        )

    def test_unknown_birth(self) -> None:
        """
        A birth without a date is marked as unknown.
        """
        for events, expected in (
            ((), "* unknown"),
            (((BIRTH, None, None),), "* unknown"),
            (((BIRTH, None, "Alba"),), "* unknown, Alba"),
            (((BIRTH, 1850, None),), "* 1850"),
            (((BIRTH, None, None), (BAPTISM, 1851, None)), "~ 1851"),
        ):
            parent, person = self.person("F", *events), self.person("P")
            child = self.person("C", *events)
            self.family(parent, None, person)
            self.family(person, None, child)
            self.view.goto_handle(person)
            for card in (self.view.parent_cards[0][0], self.view.child_cards[0]):
                self.assertEqual(self.texts(card)[2], expected)

    def test_gender_symbols(self) -> None:
        """
        Every gender has its own symbol.
        """
        for gender, symbol in (
            (Person.FEMALE, "\u2640"),
            (Person.MALE, "\u2642"),
            (Person.UNKNOWN, "\u26aa"),
            (Person.OTHER, "\u26a5"),
        ):
            text = self.text(self.person("P", gender=gender))
            self.assertTrue(text.startswith(symbol), text)

    def test_only_children_with_descendants_are_bold(self) -> None:
        """
        The name of a child is bold if there are grandchildren.
        """
        father, mother = self.person("F"), self.person("M")
        parent, childless, single = (self.person(name) for name in "ABC")
        self.family(parent, None, self.person("G"))
        self.family(childless, self.person("W"))
        self.family(father, mother, parent, childless, single)
        self.view.goto_handle(father)

        def is_bold(card: Gtk.Widget) -> bool:
            """
            Return whether the name on a card is bold.
            """
            name = self.widgets(self.widgets(card)[0])[0]
            return "<b>" in self.widgets(name)[0].get_child().get_label()

        self.assertEqual(
            [is_bold(card) for card in self.view.child_cards], [True, False, False]
        )
        # the parents of the child shown are always bold
        self.view.goto_handle(childless)
        self.assertTrue(all(map(is_bold, self.view.parent_cards[0])))

    def test_titles(self) -> None:
        """
        Married partners are titled by their gender.
        """
        male, female, unknown = Person.MALE, Person.FEMALE, Person.UNKNOWN
        married, unmarried = FamilyRelType.MARRIED, FamilyRelType.UNMARRIED
        for relation, genders, expected in (
            (married, (male, female), ["Husband", "Wife"]),
            (married, (male, male), ["Husband", "Husband"]),
            (married, (female, female), ["Wife", "Wife"]),
            (married, (male, unknown), ["Husband", "Partner"]),
            (married, (male, None), ["Husband", "Wife"]),
            (unmarried, (male, female), ["Partner", "Partner"]),
            (FamilyRelType.UNKNOWN, (male, female), ["Partner", "Partner"]),
        ):
            couple: list[Any] = [
                None if gender is None else self.person("P", gender=gender)
                for gender in genders
            ]
            family = self.db.get_family_from_handle(self.family(*couple))
            family.set_relationship(relation)
            with DbTxn("test", self.db) as trans:
                self.db.commit_family(family, trans)
            self.view.goto_handle(couple[0])
            titles = [
                text
                for text in self.texts(self.view.canvas)
                if text in ("Husband", "Wife", "Partner")
            ]
            self.assertEqual(titles, expected)

    def test_tags(self) -> None:
        """The tags are shown by priority."""
        handle = self.person("P")
        with DbTxn("test", self.db) as trans:
            person = self.db.get_person_from_handle(handle)
            for name, priority in (("Second", 1), ("First", 0)):
                tag = Tag()
                tag.set_name(name)
                tag.set_priority(priority)
                tag.set_color("#4e9a06")
                person.add_tag(self.db.add_tag(tag, trans))
            self.db.commit_person(person, trans)
        for person, expected in (
            (handle, ["First", "Second"]),
            (self.person("Q"), []),
        ):
            card = self.view._build_card(person, None)
            name = self.widgets(self.widgets(card)[0])[0]
            # between the ID and the edit button
            squares = self.widgets(name)[2:-1]
            self.assertEqual([box.get_tooltip_text() for box in squares], expected)

    def test_columns_are_filled_one_by_one(self) -> None:
        """
        A column is used if the one before it is full.
        """
        for lines, expected in (
            # four lines fit exactly
            (0, [0, 0, 0]),
            (4, [4, 0, 0]),
            (5, [4, 1, 0]),
            (12, [4, 4, 4]),
            # scrolled, with columns of the same height
            (13, [5, 5, 3]),
        ):
            self.assertEqual(get_columns([20] * lines, 95, 5, 3), expected)
        # a line higher than the panel must not leave the first column empty
        self.assertEqual(get_columns([200, 20], 95, 5, 2), [1, 1])
        self.assertEqual(get_columns([20] * 9, 95, 5, 1), [9])

    # navigation

    def test_partners_are_paged(self) -> None:
        """
        The pager shows the next partner of the same person.
        """
        father = self.person("F")
        wife1 = self.person("W1", gender=Person.FEMALE)
        wife2 = self.person("W2", gender=Person.FEMALE)
        self.family(father, wife1)
        self.family(father, wife2)
        self.view.goto_handle(wife1)
        self.assertEqual(self.names(self.view.partner_cards), ["F", "W1"])
        self.assertIn("1/2", self.texts(self.view.canvas))
        # the pager belongs to the wife, and leaves the husband in place
        self.assertEqual(self.buttons(self.view.partner_cards[0].get_parent()), [])
        self.buttons(self.view.partner_cards[1].get_parent())[1].clicked()
        self.assertEqual(self.names(self.view.partner_cards), ["F", "W2"])
        self.assertEqual(self.view.get_active(), father)
        self.assertIn("2/2", self.texts(self.view.canvas))
        self.buttons(self.view.canvas)[1].clicked()
        self.assertEqual(self.names(self.view.partner_cards), ["F", "W1"])

    def test_parents_are_paged(self) -> None:
        """
        The pager shows the next parents of a person.
        """
        child = self.person("C")
        self.family(self.person("F1"), self.person("M1"), child)
        self.family(self.person("F2"), self.person("M2"), child)
        self.view.goto_handle(child)
        self.assertEqual(self.names(self.view.parent_cards[0]), ["F1", "M1"])
        self.buttons(self.view.canvas)[1].clicked()
        self.assertEqual(self.names(self.view.parent_cards[0]), ["F2", "M2"])
        self.assertEqual(self.names(self.view.partner_cards), ["C", "Unknown"])

    def test_selecting_parent_shows_their_family(self) -> None:
        """
        A parent selected is shown with the family of the child.
        """
        child, father = self.person("C"), self.person("F")
        self.family(father, self.person("M1"))
        family = self.family(father, self.person("M2"), child)
        self.view.goto_handle(child)
        self.view._show_person(father, family)
        self.assertEqual(self.names(self.view.partner_cards), ["F", "M2"])
        self.assertEqual(self.names(self.view.child_cards), ["C"])

    def press_name(
        self,
        card: Gtk.Widget,
        index: int,
        kind: Gdk.EventType = Gdk.EventType.BUTTON_PRESS,
        button: int = 1,
    ) -> bool:
        """Press a button on the name (0) or ID (1) of a parent or child."""
        name = self.widgets(self.widgets(card)[0])[0]
        event = Gdk.Event.new(kind)
        event.button.button = button
        return self.widgets(name)[index].emit("button-press-event", event)

    def test_click_on_name(self) -> None:
        """
        A double click edits a person, a single one selects.
        """
        father, child = self.person("F"), self.person("C")
        self.family(father, None, child)
        self.view.goto_handle(father)
        with (
            patch("coupleview.EditPerson") as editor,
            patch("coupleview.GLib") as glib,
        ):
            # the events of a double click
            card = self.view.child_cards[0]
            self.assertTrue(self.press_name(card, 0))
            self.assertTrue(self.press_name(card, 0))
            self.assertTrue(self.press_name(card, 0, Gdk.EventType.DOUBLE_BUTTON_PRESS))
            self.assertEqual(editor.call_args[0][3].get_handle(), child)
            self.assertEqual(glib.source_remove.call_count, 2)
            self.assertIsNone(self.view.selection_timer)
            self.assertEqual(self.view.get_active(), father)
            # a single click selects the person when the time is over
            self.press_name(card, 0)
            self.assertEqual(self.view.get_active(), father)
            _, callback, *args = glib.timeout_add.call_args[0]
            self.assertFalse(callback(*args))
            self.assertEqual(self.view.get_active(), child)
            editor.assert_called_once()

    def test_click_on_id(self) -> None:
        """
        A click on the ID copies it.
        """
        father, child = self.person("F"), self.person("C")
        self.family(father, None, child)
        self.view.goto_handle(father)
        with patch("coupleview.text_to_clipboard") as copy:
            card = self.view.child_cards[0]
            self.assertTrue(self.press_name(card, 1))
            copy.assert_called_once_with("I00001")
            self.assertEqual(self.view.get_active(), father)
            # the right button is left to the menu of the card
            self.assertFalse(self.press_name(card, 1, button=3))
            copy.assert_called_once()

    def numbers(self) -> list[list[str]]:
        """Return the framed numbers of the bookmarks on every card."""
        texts = map(self.texts, self.view.partner_cards + self.view.child_cards)
        return [[text for text in card if text in ("1", "2")] for card in texts]

    def test_bookmarks_without_shortcuts(self) -> None:
        """
        No numbers are shown without the other addon.
        """
        person = self.person("P")
        self.db.get_bookmarks().set([person])
        self.view.goto_handle(person)
        self.assertEqual(self.numbers(), [[], []])

    def test_bookmarks_with_shortcuts(self) -> None:
        """The number of a bookmark is shown, and removes it."""
        father, first, second = self.person("F"), self.person("A"), self.person("B")
        self.family(father, None, first, second)
        shortcuts = {second: 1, father: 2}
        self.view.bookmarks = MagicMock()
        self.view.bookmarks.get_shortcuts.return_value = shortcuts
        self.view.bookmarks.remove_handles = lambda handles: [
            shortcuts.pop(handle) for handle in handles
        ]
        self.view.goto_handle(father)
        self.assertEqual(self.numbers(), [["2"], [], [], ["1"]])
        # after the name and ID
        self.assertTrue(self.press_name(self.view.child_cards[1], 2))
        self.assertEqual(shortcuts, {father: 2})
        self.assertEqual(self.view.get_active(), father)
        self.assertEqual(self.numbers(), [["2"], [], [], []])

    def test_edit_buttons(self) -> None:
        """Every known person has a button opening their editor."""
        father, person = self.person("F"), self.person("P")
        wife, child = self.person("W"), self.person("C")
        self.family(father, None, person)
        self.family(person, wife, child)
        self.view.goto_handle(person)
        cards = self.view.parent_cards[0] + self.view.parent_cards[1]
        cards += self.view.partner_cards + self.view.child_cards
        edited = []
        with patch("coupleview.EditPerson") as editor:
            for card in cards:
                for button in self.buttons(card, "Edit Person"):
                    button.clicked()
                    edited.append(editor.call_args[0][3].get_handle())
        self.assertEqual(edited, [father, person, wife, child])
        self.assertEqual(self.view.get_active(), person)

    def press(self, tooltip: str, index: int = 0) -> None:
        """Press one of the buttons with the given tooltip."""
        self.buttons(self.view.canvas, tooltip)[index].clicked()

    def add(self, tooltip: str, index: int, editor: str) -> tuple[Any, Callable]:
        """Press an add button, and return the object and callback passed on."""
        with patch("coupleview." + editor) as mock:
            self.press(tooltip, index)
        return mock.call_args[0][3], mock.call_args[1]["callback"]

    def test_add_parents(self) -> None:
        """
        New parents are added to the right partner and shown.
        """
        person, wife = self.person("P"), self.person("W")
        self.family(self.person("F1"), None, person)
        self.family(person, wife)
        self.view.goto_handle(person)
        for index, handle in enumerate((person, wife)):
            family, callback = self.add(PARENTS, index, "EditFamily")
            self.assertEqual([ref.ref for ref in family.get_child_ref_list()], [handle])
            self.assertIsNone(family.get_handle())
        # the new parents are shown at once
        new = self.family(self.person("F2"), None, person)
        self.view.build_tree()
        self.assertEqual(self.names(self.view.parent_cards[0]), ["F1", "Unknown"])
        _family, callback = self.add(PARENTS, 0, "EditFamily")
        callback(self.db.get_family_from_handle(new))
        self.assertEqual(self.names(self.view.parent_cards[0]), ["F2", "Unknown"])

    def test_add_partner(self) -> None:
        """
        A new partner is added at the side of the button.
        """
        husband = self.person("H")
        wife = self.person("W", gender=Person.FEMALE)
        self.family(husband, wife)
        self.view.goto_handle(wife)
        # the button of the husband adds another husband to the wife
        family, _callback = self.add("Add Partner", 0, "EditFamily")
        self.assertEqual(
            (family.get_father_handle(), family.get_mother_handle()), (None, wife)
        )
        family, callback = self.add("Add Partner", 1, "EditFamily")
        self.assertEqual(
            (family.get_father_handle(), family.get_mother_handle()), (husband, None)
        )
        new = self.family(husband, self.person("W2"))
        callback(self.db.get_family_from_handle(new))
        self.assertEqual(self.names(self.view.partner_cards), ["H", "W2"])

    def test_add_unknown_partner(self) -> None:
        """An unknown partner is added to the family shown."""
        husband = self.person("H")
        handle = self.family(husband, None)
        self.view.goto_handle(husband)
        self.assertEqual(len(self.buttons(self.view.canvas, "Add Partner")), 1)
        family, _callback = self.add("Add Partner", 0, "EditFamily")
        self.assertEqual(family.get_handle(), handle)
        # the menu always adds a new family
        with patch("coupleview.EditFamily") as mock:
            self.view.cb_add_active_partner()
        self.assertIsNone(mock.call_args[0][3].get_handle())
        self.assertEqual(mock.call_args[0][3].get_father_handle(), husband)

    def save_child(self) -> Person:
        """Press the button to add a child, and store that child."""
        person, callback = self.add("Add new child", 0, "EditPerson")
        with DbTxn("test", self.db) as trans:
            self.db.add_person(person, trans)
        callback(person)
        self.view.build_tree()
        return person

    def test_add_child(self) -> None:
        """
        A new child has the surname of the father and both parents.
        """
        father = self.person("F")
        person = self.db.get_person_from_handle(father)
        person.get_primary_name().get_surname_list()[0].set_surname("Smith")
        with DbTxn("test", self.db) as trans:
            self.db.commit_person(person, trans)
        family = self.family(father, self.person("M"), self.person("C1"))
        self.view.goto_handle(father)
        child = self.save_child()
        self.assertEqual(child.get_primary_name().get_surname(), "Smith")
        self.assertEqual(self.children(family)[1], (child.get_handle(), True))
        stored = self.db.get_person_from_handle(child.get_handle())
        self.assertEqual(stored.get_parent_family_handle_list(), [family])
        self.assertEqual(len(self.view.child_cards), 2)

    def test_add_child_of_single_person(self) -> None:
        """
        A family is created for the child of a single person.
        """
        mother = self.person("M", gender=Person.FEMALE)
        self.view.goto_handle(mother)
        child = self.save_child()
        (handle,) = self.db.get_person_from_handle(mother).get_family_handle_list()
        family = self.db.get_family_from_handle(handle)
        self.assertEqual(
            (family.get_father_handle(), family.get_mother_handle()), (None, mother)
        )
        self.assertEqual(self.children(handle), [(child.get_handle(), True)])
        self.assertEqual(len(self.view.child_cards), 1)

    def test_only_editors_if_readonly(self) -> None:
        """
        Nothing can be changed in a read-only database.
        """
        self.big_family()
        self.db.readonly = True
        self.addCleanup(setattr, self.db, "readonly", False)
        self.view.build_tree()
        for kind in ("Add", "Remove", "Reorder"):
            self.assertEqual(self.buttons(self.view.canvas, kind), [])
        self.assertEqual(len(self.buttons(self.view.canvas, "Edit parents")), 1)

    def big_family(self) -> None:
        """Show a person with two pairs of parents and two wives."""
        self.active, self.wife = self.person("P"), self.person("W1")
        self.child = self.person("C")
        self.parents = self.family(self.person("F1"), self.person("M1"), self.active)
        self.family(self.person("F2"), self.person("M2"), self.active)
        self.shown = self.family(self.active, self.wife, self.child)
        self.family(self.active, self.person("W2"))
        self.view.goto_handle(self.active)

    def select(self, tooltip: str, result: Any) -> list[str]:
        """Press a select button and choose the given object."""
        with patch("coupleview.SelectorFactory") as factory:
            factory.return_value.return_value.run.return_value = result
            self.press(tooltip)
        self.view.build_tree()
        return factory.return_value.call_args[1]["skip"]

    def test_edit_families(self) -> None:
        """
        The families shown can be edited.
        """
        self.big_family()
        for tooltip, handle in (
            ("Edit parents", self.parents),
            ("Edit family", self.shown),
        ):
            with patch("coupleview.EditFamily") as mock:
                self.press(tooltip)
            self.assertEqual(mock.call_args[0][3].get_handle(), handle)

    def test_reorder(self) -> None:
        """
        The parents and families of a person can be reordered.
        """
        self.big_family()
        for tooltip in ("Reorder parents", "Reorder families"):
            self.assertEqual(len(self.buttons(self.view.canvas, tooltip)), 1)
            with patch("coupleview.Reorder") as mock:
                self.press(tooltip)
            self.assertEqual(mock.call_args[0][3], self.active)

    def test_remove_parents(self) -> None:
        """
        A person can be removed from their parents.
        """
        self.big_family()
        self.press("Remove person as child")
        self.view.build_tree()
        self.assertEqual(self.names(self.view.parent_cards[0]), ["F2", "M2"])
        family = self.db.get_family_from_handle(self.parents)
        self.assertEqual(family.get_child_ref_list(), [])

    def test_remove_partner(self) -> None:
        """
        A partner can be removed from the family.
        """
        self.big_family()
        # the first button is the one of the husband
        self.press("Remove person as parent", 1)
        self.view.build_tree()
        self.assertEqual(self.names(self.view.partner_cards), ["P", "Unknown"])
        self.assertEqual(self.children(self.shown), [(self.child, True)])
        wife = self.db.get_person_from_handle(self.wife)
        self.assertEqual(wife.get_family_handle_list(), [])

    def test_remove_active_person(self) -> None:
        """
        The next family is shown if the active person is removed.
        """
        self.big_family()
        self.press("Remove person as parent", 0)
        self.view.build_tree()
        self.assertEqual(self.names(self.view.partner_cards), ["P", "W2"])

    def test_select_parents(self) -> None:
        """
        An existing family can be chosen as parents.
        """
        self.big_family()
        new = self.family(self.person("F3"), self.person("M3"))
        family = self.db.get_family_from_handle(new)
        skip = self.select("Add person as child", family)
        self.assertEqual(self.names(self.view.parent_cards[0]), ["F3", "M3"])
        person = self.db.get_person_from_handle(self.active)
        self.assertEqual(person.get_parent_family_handle_list()[-1], new)
        self.assertIn(self.parents, skip)
        self.assertIn(self.shown, skip)

    def test_select_child(self) -> None:
        """
        An existing person can be chosen as a child.
        """
        self.big_family()
        new = self.person("C2")
        skip = self.select("Add existing child", self.db.get_person_from_handle(new))
        self.assertEqual(self.names(self.view.child_cards), ["C", "C2"])
        self.assertEqual(set(skip), {self.active, self.wife, self.child})

    def test_selection_cancelled(self) -> None:
        """
        Nothing changes if no object is chosen.
        """
        self.big_family()
        self.select("Add existing child", None)
        self.select("Add person as child", None)
        self.assertEqual(self.names(self.view.child_cards), ["C"])
        self.assertEqual(self.names(self.view.parent_cards[0]), ["F1", "M1"])

    def test_single_woman(self) -> None:
        """
        A woman without a family is on the side of the wife.
        """
        self.view.goto_handle(self.person("W", gender=Person.FEMALE))
        self.assertEqual(self.names(self.view.partner_cards), ["Unknown", "W"])

    def test_no_person(self) -> None:
        """
        The view is empty without an active person.
        """
        self.view.build_tree()
        self.assertEqual(self.view.canvas.get_children(), [])

    def test_family_removed(self) -> None:
        """
        The partner disappears together with the family.
        """
        father, mother = self.person("F"), self.person("M")
        family = self.family(father, mother)
        self.view.goto_handle(father)
        with DbTxn("test", self.db) as trans:
            self.db.remove_family_relationships(family, trans)
        self.view.cb_data_changed()
        self.assertEqual(self.names(self.view.partner_cards), ["F", "Unknown"])


if __name__ == "__main__":
    unittest.main()
