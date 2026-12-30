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
import os
import tempfile
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qsl, urlsplit

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
import cairo
from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.dbstate import DbState
from gramps.gen.lib import (
    Attribute,
    ChildRef,
    ChildRefType,
    Date,
    Event,
    EventRef,
    EventRoleType,
    EventType,
    Family,
    FamilyRelType,
    Media,
    MediaRef,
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
    PersonContent,
    Photo,
    get_age_at,
    get_children,
    get_columns,
    get_search_url,
    load_photo,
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
        # the view stays connected to the preferences
        self.view.active = False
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
        texts = [(self.texts(card) or [""])[0] for card in cards]
        return [text.split("  ")[0].strip("\u2640\u2642, ") for text in texts]

    def text(self, handle: PersonHandle) -> str:
        """Return the text on the card of a person."""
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
        return [(title, text) for title, text, _ in self.view._get_details(person)]

    def test_details_of_dead_partner(self) -> None:
        """
        The birth, death and burial of a dead partner are shown even if they
        are not known, but the baptism only if there is one.
        """
        for events, expected in (
            (
                ((BIRTH, None, None), (BAPTISM, 1850, "Alba"), (BURIAL, 1900, None)),
                [
                    ("Birth", "unknown"),
                    ("Baptism", "1850, Alba"),
                    ("Death", "unknown"),
                    ("Burial", "1900"),
                ],
            ),
            (
                ((BIRTH, None, "Alba"), (DEATH, None, "Bree"), (BURIAL, None, "Bree")),
                [
                    ("Birth", "unknown, Alba"),
                    ("Death", "unknown, Bree"),
                    ("Burial", "unknown, Bree"),
                ],
            ),
            (
                ((BAPTISM, None, None), (DEATH, 1900, None)),
                [
                    ("Birth", "unknown"),
                    ("Baptism", "unknown"),
                    ("Death", "1900"),
                    ("Burial", "unknown"),
                ],
            ),
        ):
            self.assertEqual(self.details(self.person("P", *events)), expected)

    def test_details_of_living_partner(self) -> None:
        """
        A living partner has an age instead of death and burial.
        """
        details = self.details(self.person("P", (BIRTH, THIS_YEAR - 30, None)))
        self.assertEqual([title for title, _ in details], ["Birth", "Age"])

    def test_age_at_death(self) -> None:
        """
        The age is marked if the dates do not tell it exactly.
        """

        def event(etype: int, *day: int, **kwargs: int) -> Event:
            """
            Return an event on a day, with a modifier or quality of its date.
            """
            date = Date(*day)
            if "stop" in kwargs:
                date.set(
                    modifier=Date.MOD_RANGE,
                    value=(0, 0, day[0], False, 0, 0, kwargs["stop"], False),
                )
            date.set_modifier(kwargs.get("modifier", date.get_modifier()))
            date.set_quality(kwargs.get("quality", Date.QUAL_NONE))
            result = Event()
            result.set_type(etype)
            result.set_date_object(date)
            return result

        birth = event(BIRTH, 1795, 8, 22)
        death = event(DEATH, 1856, 10, 3)
        for born, died, expected in (
            (birth, death, "61 years"),
            (birth, event(DEATH, 1856, 1, 21), "60 years"),
            (birth, event(DEATH, 1795, 10, 25), "2 months"),
            # incomplete dates
            (event(BIRTH, 1795), death, "about 61 years"),
            (event(BIRTH, 1800), event(DEATH, 1850), "about 50 years"),
            (birth, event(DEATH, 1856, 2), "about 60 years"),
            (birth, event(DEATH, 1795), "less than 1 year"),
            # overlapping periods
            (event(BIRTH, 1850), event(DEATH, 1850), "less than 1 year"),
            (
                event(BIRTH, 1945, stop=1947),
                event(DEATH, 1945, stop=1947),
                "less than 3 years",
            ),
            (event(BIRTH, 1945, stop=1950), event(DEATH, 1946), "less than 2 years"),
            (event(BIRTH, 1850), event(DEATH, 1850, modifier=Date.MOD_ABOUT), ""),
            # estimated dates
            (event(BIRTH, 1800, modifier=Date.MOD_ABOUT), death, "about 56 years"),
            (
                birth,
                event(DEATH, 1840, 2, quality=Date.QUAL_ESTIMATED),
                "about 44 years",
            ),
            (event(BIRTH, 1790, stop=1800), death, "about 61 years"),
            # other events
            (event(BAPTISM, 1795, 8, 25), death, "about 61 years"),
            (birth, event(BURIAL, 1856, 10, 5), "61 years"),
            # not known
            (birth, event(DEATH, 1856, modifier=Date.MOD_BEFORE), ""),
            (event(BIRTH, 1795, modifier=Date.MOD_AFTER), death, ""),
            (death, birth, ""),
            (event(BIRTH, 1900), event(DEATH, 1850), ""),
            (birth, None, ""),
            (Event(), death, ""),
        ):
            self.assertEqual(get_age_at(born, died), expected)

        # a preference of Gramps, on by default
        died = event(DEATH, 1856, 8, 21)
        self.addCleanup(config.set, "preferences.age-rounded-year", True)
        for rounded, expected in ((True, "61 years"), (False, "60 years")):
            config.set("preferences.age-rounded-year", rounded)
            self.assertEqual(get_age_at(birth, died), expected)

    def test_age_after_death(self) -> None:
        """
        The age follows the death of parents, partners and children.
        """
        events = ((BIRTH, 1800, None), (DEATH, 1850, "Alba"), (BURIAL, 1851, None))
        parent, person, child = [self.person(name, *events) for name in "FPC"]
        self.family(parent, None, person)
        self.family(person, None, child)
        self.view.goto_handle(person)
        for card in (
            self.view.parent_cards[0][0],
            self.view.partner_cards[0],
            self.view.child_cards[0],
        ):
            texts = self.texts(card)
            age = texts.index("(about 50 years)")
            self.assertTrue(texts[age - 1].endswith("1850, Alba"))
            burial = texts.index("(about 51 years)")
            self.assertEqual(texts[burial - 1], "1851")

    def test_age_at_burial_is_optional(self) -> None:
        """
        The age at the burial follows the preference on events after death.
        """
        born, buried = (BIRTH, 1800, None), (BURIAL, 1851, None)
        dead = self.person("A", born, (DEATH, 1850, None), buried)
        undated = self.person("B", born, (DEATH, None, None), buried)
        self.addCleanup(config.set, "preferences.age-after-death", True)
        for handle, option, ages in (
            (dead, True, ["(about 50 years)", "(about 51 years)"]),
            (dead, False, ["(about 50 years)"]),
            (undated, True, ["(about 51 years)"]),
            # the only age known
            (undated, False, ["(about 51 years)"]),
        ):
            self.view.goto_handle(handle)
            config.set("preferences.age-after-death", option)
            texts = self.texts(self.view.partner_cards[0])
            self.assertEqual([text for text in texts if "years" in text], ages)

    def test_age_is_not_shortened(self) -> None:
        """
        A long place is shortened, but not the age after it.
        """
        line = self.view._build_line("1850, " + 20 * "Alba ", "50 years")
        window = Gtk.OffscreenWindow()
        window.add(line)
        window.show_all()
        area = Gdk.Rectangle()
        area.width, area.height = 200, 20
        line.size_allocate(area)
        text, age = line.get_children()
        self.assertTrue(text.get_layout().is_ellipsized())
        self.assertFalse(age.get_layout().is_ellipsized())
        place = age.get_allocation()
        self.assertGreaterEqual(place.width, age.get_preferred_width()[1])
        self.assertLessEqual(place.x + place.width, 200)
        window.destroy()

    # photos

    @staticmethod
    def allocate(
        photo_size: tuple[int, int], width: int, height: int
    ) -> tuple[Gdk.Rectangle, Gdk.Rectangle, int]:
        """
        Return the places of the texts and the photo, and the width of the
        texts, in a panel of the given size.
        """
        pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, *photo_size)
        texts = Gtk.Label(label="1 January 1850, Alba")
        photo = Photo(pixbuf, True)
        content = PersonContent(texts, photo)
        window = Gtk.OffscreenWindow()
        window.add(content)
        window.show_all()
        area = Gdk.Rectangle()
        area.width, area.height = width, height
        content.size_allocate(area)
        natural = texts.get_preferred_width()[1]
        places = (texts.get_allocation(), photo.get_allocation())
        window.destroy()
        return *places, natural

    def test_photo_fills_height(self) -> None:
        """
        A photo is as high as the panel, however wide it is.
        """
        for size, width in (((100, 200), 100), ((300, 100), 600)):
            texts, photo, _ = self.allocate(size, 1000, 200)
            self.assertEqual((photo.width, photo.height), (width, 200))
            self.assertEqual(photo.x + photo.width, 1000)
            self.assertLess(texts.x + texts.width, photo.x)

    def test_photo_leaves_texts_free(self) -> None:
        """
        A wide photo only gets the width left free by the texts.
        """
        texts, photo, natural = self.allocate((300, 100), 500, 200)
        self.assertEqual(texts.width, natural)
        self.assertEqual(photo.width, 500 - natural - 12)

    def test_photo_has_least_width(self) -> None:
        """
        A photo does not disappear beside long texts.
        """
        _, photo, natural = self.allocate((300, 100), 100, 200)
        self.assertGreater(natural, 100 - 64)
        self.assertEqual(photo.width, 64)

    def test_photo_of_everyone(self) -> None:
        """
        The parents, the partners and the children have their photos.
        """
        father = self.person("Father", (BIRTH, 1800, None))
        partner = self.person("Partner", (DEATH, None, None))
        child = self.person("Child", (BIRTH, THIS_YEAR - 30, None))
        other = self.person("Other")
        self.family(father, None, partner)
        self.family(partner, None, child, other)
        pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 30, 20)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "photo.png")
            pixbuf.savev(path, "png", [], [])
            with DbTxn("test", self.db) as trans:
                media = Media()
                media.set_path(path)
                media.set_mime_type("image/png")
                self.db.add_media(media, trans)
                for handle in (father, partner, child):
                    ref = MediaRef()
                    ref.ref = media.handle
                    person = self.db.get_person_from_handle(handle)
                    person.add_media_reference(ref)
                    self.db.commit_person(person, trans)
            self.history.push(partner)
            self.view.build_tree()
        cards = [
            self.view.parent_cards[0][0],
            self.view.partner_cards[0],
            *self.view.child_cards,
        ]
        photos = [card.get_child().photo for card in cards]
        self.assertIsNone(photos.pop())
        # probably dead, dead without a date, alive
        self.assertEqual([photo.alive for photo in photos], [False, False, True])

    def test_ribbon_of_dead(self) -> None:
        """
        A black ribbon crosses the corner of the photo of a dead person.
        """
        pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 80, 80)
        pixbuf.fill(0xFFFFFFFF)
        for alive, ribbon in ((True, 255), (False, 0)):
            photo = Photo(pixbuf, alive)
            photo.show()
            area = Gdk.Rectangle()
            area.width = area.height = 80
            photo.size_allocate(area)
            surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 80, 80)
            photo.cb_draw(photo, cairo.Context(surface))
            surface.flush()
            data, stride = surface.get_data(), surface.get_stride()
            # the corner, the middle of the ribbon, and the middle of the photo
            colors = [data[pos * stride + pos * 4] for pos in (2, 10, 40)]
            self.assertEqual(colors, [255, ribbon, 255])

    def test_load_photo(self) -> None:
        """
        Large photos are reduced, and only the selected part is used.
        """
        pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 1000, 2000)
        pixbuf.fill(0)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "photo.png")
            pixbuf.savev(path, "png", [], [])
            for rectangle, size in (
                (None, (300, 600)),
                ((20, 50, 70, 75), (500, 500)),
                ((70, 75, 20, 50), (500, 500)),
                ((10, 10, 10, 10), (300, 600)),
            ):
                photo = load_photo(path, rectangle)
                self.assertEqual((photo.get_width(), photo.get_height()), size)

    def test_other_parent_of_half_sibling(self) -> None:
        """
        The other parent of a half-sibling is named.
        """
        father, half = self.person("F"), self.person("H")
        self.family(father, self.person("W1"), half)
        family = self.family(father, self.person("W2"), self.person("C"))
        self.view._show_person(father, family)
        texts = [self.texts(card) for card in self.view.child_cards]
        for card in texts:
            self.assertEqual(card[-4:-1], ["Birth", "unknown", "Age"])
            del card[-4:]
        self.assertEqual(
            texts,
            [[", C \u2642", "I00004"], ["\u00bd , H \u2642", "I00001", "(, W1)"]],
        )

    def test_unknown_birth(self) -> None:
        """
        A birth without a date is marked as unknown.
        """
        for events, expected in (
            ((), "unknown"),
            (((BIRTH, None, None),), "unknown"),
            (((BIRTH, None, "Alba"),), "unknown, Alba"),
            (((BIRTH, 1850, None),), "1850"),
        ):
            parent, person = self.person("F", *events), self.person("P")
            child = self.person("C", *events)
            self.family(parent, None, person)
            self.family(person, None, child)
            self.view.goto_handle(person)
            for card in (self.view.parent_cards[0][0], self.view.child_cards[0]):
                self.assertEqual(self.texts(card)[2:4], ["Birth", expected])

    def test_same_details_for_everyone(self) -> None:
        """
        Parents and children have the same details as the partners.
        """
        events = (
            (BIRTH, 1800, "Alba"),
            (BAPTISM, 1801, None),
            (DEATH, 1850, "Bree"),
            (BURIAL, 1851, None),
        )
        parent, person, child = [self.person(name, *events) for name in "FPC"]
        self.family(parent, None, person)
        self.family(person, None, child)
        self.view.goto_handle(person)
        texts = self.texts(self.view.partner_cards[0])[2:]
        self.assertEqual(texts[:4], ["Birth", "1800, Alba", "Baptism", "1801"])
        height = self.view.partner_cards[0].get_preferred_height()
        for card in (self.view.parent_cards[0][0], self.view.child_cards[0]):
            self.assertEqual(self.texts(card)[2:], texts)
            self.assertEqual(card.get_preferred_height(), height)

    def test_name_line_is_aligned(self) -> None:
        """
        The texts beside a name share its baseline, and the icons their center.
        """
        self.view.goto_handle(self.person("P"))
        name, gramps_id, edit = self.widgets(
            self.widgets(self.view.partner_cards[0].get_child().texts)[0]
        )
        for widget in (name, gramps_id, edit):
            widget.set_margin_top(0)
        tag = Tag()
        tag.set_color("#4e9a06")
        square = self.view._build_tag(tag)
        fsid = self.view._build_button("", "", "ABCD-123")
        self.view._align_line([name, gramps_id, square, edit, fsid])
        baselines = []
        for widget, label in (
            (name, name),
            (gramps_id, gramps_id.get_child()),
            (fsid, fsid.get_child()),
        ):
            layout = label.get_layout()
            height = widget.get_preferred_height()[1]  # with the margin
            margin = widget.get_margin_top()
            border = (height - margin - layout.get_pixel_size()[1]) // 2
            baselines.append(margin + border + layout.get_baseline() // Pango.SCALE)
        self.assertEqual(len(set(baselines)), 1)
        centers = [
            widget.get_margin_top() + widget.get_preferred_height()[1]
            for widget in (square, edit)
        ]
        self.assertAlmostEqual(centers[0], centers[1], delta=1)
        self.assertLess(centers[0], 2 * baselines[0])

    def test_parents_are_aligned(self) -> None:
        """
        Both mothers start at the same height, whatever is known of the fathers.
        """
        person, wife = self.person("P"), self.person("W")
        events = ((BIRTH, 1800, None), (BAPTISM, 1800, None), (DEATH, 1850, None))
        self.family(self.person("F1", *events), self.person("M1"), person)
        self.family(None, self.person("M2"), wife)
        self.family(person, wife)
        self.view.goto_handle(person)
        window = Gtk.OffscreenWindow()
        window.add(self.view.scroll)
        window.show_all()
        while Gtk.events_pending():
            Gtk.main_iteration()
        for first, second in zip(*self.view.parent_cards):
            self.assertEqual(first.get_allocation().y, second.get_allocation().y)
        heights = [cards[0].get_allocated_height() for cards in self.view.parent_cards]
        self.assertGreater(heights[0], 50)
        self.assertEqual(heights[0], heights[1])
        window.destroy()

    def test_active_person_is_marked(self) -> None:
        """
        Only the panel of the active person is marked.
        """
        father, mother = self.person("F"), self.person("M")
        family = self.family(father, mother)
        for handle, expected in ((father, [True, False]), (mother, [False, True])):
            self.view._show_person(handle, family)
            marked = [
                card.get_ancestor(Gtk.Frame)
                .get_style_context()
                .has_class("active-person")
                for card in self.view.partner_cards
            ]
            self.assertEqual(marked, expected)

    def test_number_of_children_is_optional(self) -> None:
        """
        The children are numbered only if the option is on.
        """
        father = self.person("F")
        self.family(father, None, self.person("A"), self.person("B"))
        self.view.goto_handle(father)

        def numbers() -> list[str]:
            """Return the texts beside the cards of the children."""
            texts = []
            for card in self.view.child_cards:
                line = card.get_parent().get_children()
                texts += [self.texts(child)[0] for child in line if child != card]
            return texts

        dialog = MagicMock()
        (panel,) = self.view._get_configure_page_funcs()
        panel(dialog)
        option = dialog.add_checkbox.call_args_list[0].args[3]
        self.assertTrue(self.view.can_configure())
        self.assertEqual(numbers(), ["1", "2"])
        self.view._config.set(option, False)
        self.assertEqual(numbers(), [])
        self.assertEqual(self.names(self.view.child_cards), ["A", "B"])
        self.view._config.set(option, True)
        self.assertEqual(numbers(), ["1", "2"])

    def test_search_button_is_optional(self) -> None:
        """
        Everyone has a button to search for them if the option is on.
        """
        parent, father, child = [self.person(name) for name in ("P Q", "F", "C")]
        self.family(parent, None, father)
        self.family(father, None, child)
        self.view.goto_handle(father)
        self.assertEqual(self.buttons(self.view.canvas, "Search on"), [])
        option = "interface.couple-familysearch"
        self.view._config.set(option, True)
        self.addCleanup(self.view._config.set, option, False)
        buttons = self.buttons(self.view.canvas, "Search on")
        self.assertEqual(len(buttons), 3)
        with patch("coupleview.display_url") as display:
            buttons[0].clicked()
        display.assert_called_once_with(
            "https://www.familysearch.org/search/record/results?q.givenName=P%20Q"
        )

    def test_familysearch_person_button(self) -> None:
        """
        Only a person with a FamilySearch ID has a button to open their page.
        """
        parent, father, child = [self.person(name) for name in "PFC"]
        self.family(parent, None, father)
        self.family(father, None, child)
        with DbTxn("test", self.db) as trans:
            for handle, kind, value in (
                (parent, "_FSFTID", " "),
                (father, "Nickname", "ABCD-123"),
                (child, "_FSFTID", "ABCD-123 "),
            ):
                attribute = Attribute()
                attribute.set_type(kind)
                attribute.set_value(value)
                person = self.db.get_person_from_handle(handle)
                person.add_attribute(attribute)
                self.db.commit_person(person, trans)
        self.view.goto_handle(father)
        tooltip = "Open the person on"
        self.assertEqual(self.buttons(self.view.canvas, tooltip), [])
        option = "interface.couple-familysearch-person"
        self.view._config.set(option, True)
        self.addCleanup(self.view._config.set, option, False)
        (button,) = self.buttons(self.view.canvas, tooltip)
        self.assertEqual(self.buttons(self.view.child_cards[0], tooltip), [button])
        self.assertEqual(self.texts(button), ["ABCD-123"])
        # the line is not higher than one without an ID
        lines = [button.get_parent()]
        lines.append(self.widgets(self.view.partner_cards[0].get_child().texts)[0])
        heights = [line.get_preferred_height() for line in lines]
        self.assertEqual(heights[0], heights[1])
        with patch("coupleview.display_url") as display:
            for language in ("hu", "pt_BR"):
                with patch("coupleview.glocale") as locale:
                    locale.language = [language, "en"]
                    button.clicked()
        self.assertEqual(
            [call.args[0] for call in display.call_args_list],
            [
                "https://www.familysearch.org/%s/tree/person/details/ABCD-123" % part
                for part in ("hu", "pt")
            ],
        )

    def test_enter_familysearch_id(self) -> None:
        """
        A FamilySearch ID is stored when its field is left, if it is valid.
        """
        father, child, other = [self.person(name) for name in "FCO"]
        self.family(father, None, child, other)
        for name in ("entry", "person"):
            self.assertEqual(self.view.id_entries, {})
            option = "interface.couple-familysearch-" + name
            self.view._config.set(option, True)
            self.addCleanup(self.view._config.set, option, False)
        self.view.goto_handle(father)
        window = Gtk.OffscreenWindow()
        window.add(self.view.scroll)
        window.show_all()

        def entry(handle: PersonHandle) -> Gtk.Entry:
            """Return the field of a person."""
            (found,) = [
                entry
                for entry, owner in self.view.id_entries.items()
                if owner == handle
            ]
            return found

        def enter(handle: PersonHandle, text: str) -> None:
            """Enter a text in the field of a person."""
            field = entry(handle)
            self.view.cb_id_entry_pressed(field, None)
            field.grab_focus()
            field.set_text(text)

        def stored(handle: PersonHandle) -> list[tuple[str, str, bool]]:
            """Return the attributes of a person."""
            while GLib.MainContext.default().iteration(False):
                pass
            attributes = self.db.get_person_from_handle(handle).get_attribute_list()
            return [
                (str(item.get_type()), item.get_value(), item.get_privacy())
                for item in attributes
            ]

        self.assertEqual(len(self.view.id_entries), 3)
        line = entry(child).get_parent().get_parent()
        self.assertEqual(
            line.get_preferred_height(),
            self.widgets(line)[0].get_preferred_height(),
        )
        # invalid
        enter(child, "ABCD")
        entry(child).activate()
        self.assertEqual(stored(child), [])
        self.assertTrue(entry(child).get_style_context().has_class("error"))
        # empty
        enter(child, " ")
        entry(child).activate()
        self.assertEqual(stored(child), [])
        self.assertFalse(entry(child).get_style_context().has_class("error"))
        # going on with another field, which is kept when the view is redrawn
        enter(child, " abcd-123 ")
        enter(other, "EF")
        self.assertEqual(stored(child), [("_FSFTID", "ABCD-123", True)])
        self.assertNotIn(child, self.view.id_entries.values())
        self.assertTrue(entry(other).is_focus())
        self.assertEqual(entry(other).get_text(), "EF")
        # going to another person
        entry(other).set_text("EFGH-456")
        self.view.goto_handle(child)
        self.assertEqual(stored(other), [("_FSFTID", "EFGH-456", True)])
        window.destroy()

    def test_search_terms(self) -> None:
        """
        The search has the birth, or else the baptism, and the death.
        """

        def terms(handle: PersonHandle) -> dict[str, str]:
            """Return the terms of the search for a person."""
            person = self.db.get_person_from_handle(handle)
            url = get_search_url(self.db, person)
            found = dict(parse_qsl(urlsplit(url).query, strict_parsing=True))
            self.assertEqual(found.pop("q.givenName"), "\u00c1 & B")
            return {key.removeprefix("q."): value for key, value in found.items()}

        birth = {"birthLikeDate.from": "1850", "birthLikeDate.to": "1850"}
        for events, expected in (
            ((), {}),
            (((BIRTH, None, None), (BURIAL, 1900, "Alba")), {}),
            (
                (
                    (BIRTH, 1850, "Alba, Bree"),
                    (BAPTISM, 1851, "Bree"),
                    (DEATH, 1900, None),
                ),
                {
                    **birth,
                    "birthLikePlace": "Alba, Bree",
                    "deathLikeDate.from": "1900",
                    "deathLikeDate.to": "1900",
                },
            ),
            # the baptism replaces an unknown birth
            (
                ((BAPTISM, 1850, "Alba"),),
                {
                    "anyDate.from": "1850",
                    "anyDate.to": "1850",
                    "anyPlace": "Alba",
                },
            ),
            (((BIRTH, None, None), (BAPTISM, None, "Alba")), {"anyPlace": "Alba"}),
            (
                ((BIRTH, None, "Alba"), (BAPTISM, 1850, "Bree")),
                {"birthLikePlace": "Alba"},
            ),
            (((DEATH, None, "Alba"),), {"deathLikePlace": "Alba"}),
        ):
            self.assertEqual(terms(self.person("\u00c1 & B", *events)), expected)

        # dates that are not a single year
        for modifier, expected in (
            (Date.MOD_ABOUT, birth),
            (Date.MOD_BEFORE, {"birthLikeDate.to": "1850"}),
            (Date.MOD_AFTER, {"birthLikeDate.from": "1850"}),
            (
                Date.MOD_RANGE,
                {"birthLikeDate.from": "1850", "birthLikeDate.to": "1855"},
            ),
        ):
            handle = self.person("\u00c1 & B", (BIRTH, 1850, None))
            person = self.db.get_person_from_handle(handle)
            event = self.db.get_event_from_handle(person.get_event_ref_list()[0].ref)
            value: tuple[Any, ...] = (0, 0, 1850, False)
            if modifier == Date.MOD_RANGE:
                value += (0, 0, 1855, False)
            date = Date()
            date.set(modifier=modifier, value=value)
            event.set_date_object(date)
            with DbTxn("test", self.db) as trans:
                self.db.commit_event(event, trans)
            self.assertEqual(terms(handle), expected)

    def test_gender_symbols(self) -> None:
        """
        Every known gender has its own symbol.
        """
        for gender, symbol in (
            (Person.FEMALE, " \u2640"),
            (Person.MALE, " \u2642"),
            (Person.UNKNOWN, ""),
            (Person.OTHER, " \u26a5"),
        ):
            text = self.text(self.person("P", gender=gender))
            self.assertTrue(text.startswith(", P%s\n" % symbol), text)

    def test_hidden_gender_symbols(self) -> None:
        """
        The symbols of the genders can be switched off.
        """
        option = "interface.couple-gender-symbols"
        self.addCleanup(self.view._config.set, option, True)
        self.view._config.set(option, False)
        text = self.text(self.person("P"))
        self.assertTrue(text.startswith(", P\n"), text)

    def test_gender_colors(self) -> None:
        """
        The names have the colors of the genders, unless switched off.
        """
        option = "interface.couple-gender-colors"
        self.addCleanup(self.view._config.set, option, True)
        for gender, color in (
            (Person.MALE, "#0000ff"),
            (Person.FEMALE, "#ff0000"),
            (Person.UNKNOWN, None),
        ):
            person = self.db.get_person_from_handle(self.person("P", gender=gender))
            for enabled in (True, False):
                self.view._config.set(option, enabled)
                label = self.view._build_name(person).get_children()[0]
                self.assertEqual(
                    'foreground="%s"' % color in label.get_label(),
                    enabled and color is not None,
                )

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
            name = self.widgets(card.get_child().texts)[0]
            return "<b>" in self.widgets(name)[0].get_label()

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
        """The tags are shown by priority, unless switched off."""
        option = "interface.couple-show-tags"
        self.addCleanup(self.view._config.set, option, True)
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
        for person, enabled, expected in (
            (handle, True, ["First", "Second"]),
            (handle, False, []),
            (self.person("Q"), True, []),
        ):
            self.view._config.set(option, enabled)
            card = self.view._build_card(person, None)
            name = self.widgets(card.get_child().texts)[0]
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

    def test_partner_with_most_children_is_shown_first(self) -> None:
        """
        The default family is the one with the most children in common.
        """
        father = self.person("F")
        self.family(father, self.person("W1"), self.person("A"))
        self.family(father, self.person("W2"), self.person("B"), self.person("C"))
        self.family(father, self.person("W3"), self.person("D"), self.person("E"))
        self.view.goto_handle(father)
        self.assertEqual(self.names(self.view.partner_cards), ["F", "W2"])
        self.assertIn("2/3", self.texts(self.view.canvas))
        # a partner chosen with the pager stays
        self.buttons(self.view.canvas)[0].clicked()
        self.assertEqual(self.names(self.view.partner_cards), ["F", "W1"])
        self.view.build_tree()
        self.assertEqual(self.names(self.view.partner_cards), ["F", "W1"])

    def test_stepchildren_do_not_count_for_default_family(self) -> None:
        """
        Children of only one of the partners do not make a family the default.
        """
        father = self.person("F")
        self.family(
            father,
            self.person("W1"),
            self.person("A"),
            self.person("B"),
            relation=ChildRefType.STEPCHILD,
        )
        self.family(father, self.person("W2"), self.person("C"))
        self.view.goto_handle(father)
        self.assertEqual(self.names(self.view.partner_cards), ["F", "W2"])

    def test_direct_ancestors_are_shown_first(self) -> None:
        """
        An ancestor of the home person is shown with the other direct ancestor.
        """
        home, father = self.person("H"), self.person("F")
        half, grandfather = self.person("A"), self.person("G")
        wife1 = self.person("W1", gender=Person.FEMALE)
        wife2 = self.person("W2", gender=Person.FEMALE)
        other = self.family(grandfather, wife1, half, self.person("B"))
        direct = self.family(grandfather, wife2, father)
        self.family(father, self.person("M"), home)

        # without a home person the number of children decides
        self.view.goto_handle(grandfather)
        self.assertEqual(self.names(self.view.partner_cards), ["G", "W1"])
        with DbTxn("test", self.db):
            self.db.set_default_person_handle(home)
        self.view.goto_handle(half)
        self.view.goto_handle(grandfather)
        self.assertEqual(self.names(self.view.partner_cards), ["G", "W2"])

        # the family shown before does not matter
        self.view.goto_handle(wife1)
        self.assertEqual(self.names(self.view.partner_cards), ["G", "W1"])
        self.view.goto_handle(grandfather)
        self.assertEqual(self.names(self.view.partner_cards), ["G", "W2"])

        # nor does selecting him as the parent of a half sibling
        self.view.goto_handle(half)
        self.view._select_person(grandfather, other, None)
        self.assertEqual(self.view.get_active(), grandfather)
        self.assertEqual(self.view.family_handle, direct)

        # another partner can still be chosen, and the couple shown stays
        self.view._show_person(grandfather, other)
        self.assertEqual(self.names(self.view.partner_cards), ["G", "W1"])
        self.view._select_person(wife1, other, None)
        self.view._select_person(grandfather, other, None)
        self.assertEqual(self.names(self.view.partner_cards), ["G", "W1"])
        self.view.goto_handle(wife1)
        self.view._show_person(grandfather, other)
        self.assertEqual(self.names(self.view.partner_cards), ["G", "W1"])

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
        self.assertEqual(self.names(self.view.partner_cards), ["C", ""])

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
        """Press a button on the ID (1) or bookmark (2) of a parent or child."""
        name = self.widgets(card.get_child().texts)[0]
        event = Gdk.Event.new(kind)
        event.button.button = button
        return self.widgets(name)[index].emit("button-press-event", event)

    def test_double_click_selects(self) -> None:
        """
        A double click on a partner, parent or child selects the person, but a
        single one or another button does not, if set so.
        """
        self.view._config.set("interface.couple-click", 1)
        self.addCleanup(self.view._config.set, "interface.couple-click", 0)
        parent, person, wife, child = [self.person(name) for name in "PFWC"]
        self.family(parent, None, person)
        self.family(person, wife, child)
        single = Gdk.EventType.BUTTON_PRESS
        double = Gdk.EventType.DOUBLE_BUTTON_PRESS
        for cards, index, handle in (
            (lambda: self.view.parent_cards[0], 0, parent),
            (lambda: self.view.partner_cards, 1, wife),
            (lambda: self.view.child_cards, 0, child),
        ):
            self.view.goto_handle(person)
            for kind, button, expected in (
                (single, 1, person),
                (double, 2, person),
                (double, 1, handle),
            ):
                event = Gdk.Event.new(kind)
                event.button.button = button
                pressed = cards()[index].emit("button-press-event", event)
                self.assertEqual(pressed, expected == handle)
                self.assertEqual(self.view.get_active(), expected)

    def test_single_click_selects(self) -> None:
        """
        By default a double click edits a person, and a single one selects when
        the time for a second click is over.
        """
        father, child = self.person("F"), self.person("C")
        self.family(father, None, child)
        self.view.goto_handle(father)

        def press(kind: Gdk.EventType) -> bool:
            event = Gdk.Event.new(kind)
            event.button.button = 1
            return self.view.child_cards[0].emit("button-press-event", event)

        with (
            patch("coupleview.EditPerson") as editor,
            patch("coupleview.GLib") as glib,
        ):
            # the events of a double click
            self.assertTrue(press(Gdk.EventType.BUTTON_PRESS))
            self.assertTrue(press(Gdk.EventType.BUTTON_PRESS))
            self.assertTrue(press(Gdk.EventType.DOUBLE_BUTTON_PRESS))
            self.assertEqual(editor.call_args[0][3].get_handle(), child)
            self.assertEqual(glib.source_remove.call_count, 2)
            self.assertIsNone(self.view.selection_timer)
            self.assertEqual(self.view.get_active(), father)
            # a single click
            press(Gdk.EventType.BUTTON_PRESS)
            self.assertEqual(self.view.get_active(), father)
            _, callback, *args = glib.timeout_add.call_args[0]
            self.assertFalse(callback(*args))
            self.assertEqual(self.view.get_active(), child)
            editor.assert_called_once()
            # rebuilding the view forgets a waiting selection
            self.view.goto_handle(father)
            press(Gdk.EventType.BUTTON_PRESS)
            self.view.build_tree()
            self.assertIsNone(self.view.selection_timer)

    def test_double_click_on_button(self) -> None:
        """
        A double click on a button is not passed on to the card.
        """
        self.view.goto_handle(self.person("P"))
        (button,) = self.buttons(self.view.partner_cards[0], "Edit Person")
        for kind, stopped in (
            (Gdk.EventType.BUTTON_PRESS, False),
            (Gdk.EventType.DOUBLE_BUTTON_PRESS, True),
        ):
            event = Gdk.Event.new(kind)
            self.assertEqual(button.emit("button-press-event", event), stopped)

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
        self.assertEqual(self.names(self.view.partner_cards), ["", "W"])

    def test_partner_is_only_unknown_in_family(self) -> None:
        """
        Nothing is unknown about a partner who may not exist.
        """
        person = self.person("P")
        self.view.goto_handle(person)
        self.assertEqual(self.names(self.view.partner_cards), ["P", ""])
        self.assertEqual(self.names(self.view.parent_cards[0]), ["Unknown"] * 2)
        self.assertEqual(self.view.parent_cards[1], [])
        self.assertEqual(len(self.buttons(self.view.canvas, "Add Partner")), 1)

        self.family(person, None, self.person("C"))
        self.view.build_tree()
        self.assertEqual(self.names(self.view.partner_cards), ["P", "Unknown"])
        self.assertEqual(self.names(self.view.parent_cards[1]), ["Unknown"] * 2)

    def test_family_events(self) -> None:
        """
        The events of the family are listed with their types.
        """
        father = self.person("F")
        family_handle = self.family(father, self.person("M"))

        def add(etype: int | str, year: int, role: int = EventRoleType.FAMILY) -> None:
            """Add an event to the family."""
            event = Event()
            event.set_type(etype)
            if year:
                event.set_date_object(Date(year))
            with DbTxn("test", self.db) as trans:
                ref = EventRef()
                ref.ref = self.db.add_event(event, trans)
                ref.set_role(role)
                family = self.db.get_family_from_handle(family_handle)
                family.add_event_ref(ref)
                self.db.commit_family(family, trans)

        def shown() -> list[str]:
            """Return the texts of the panel of the marriage."""
            self.view.build_tree()
            return self.texts(self.view.canvas.get_child_at(0, 2))

        self.view.goto_handle(father)
        self.assertEqual(shown(), ["Marriage"])
        add(EventType.ENGAGEMENT, 1870)
        self.assertEqual(shown(), ["Marriage", "Engagement", "1870"])
        add(EventType.DIVORCE, 1880)
        add(EventType.MARRIAGE, 1871)
        add("House built", 0)
        add(EventType.CENSUS, 1875, EventRoleType.WITNESS)
        self.assertEqual(
            shown(),
            ["Marriage", "Engagement", "1870"]
            + ["Divorce", "1880", "(about 9 years)"]
            + ["Marriage", "1871", "House built", "unknown"],
        )

    def test_duration_of_marriage(self) -> None:
        """
        The marriage lasts until the divorce, the first death or today.
        """
        year = THIS_YEAR - 20
        young = (BIRTH, year - 25, None)
        old = (BIRTH, 1800, None)
        marriage, divorce = EventType.MARRIAGE, EventType.DIVORCE
        for father, mother, events, expected in (
            # still lasting
            ([young], [young], [(marriage, year)], ["(about 20 years)"]),
            # ended by a death, the first one if there are two
            (
                [young, (DEATH, year + 5, None)],
                [young],
                [(marriage, year)],
                ["(about 5 years)"],
            ),
            (
                [old, (DEATH, 1870, None)],
                [old, (DEATH, None, None), (BURIAL, 1850, None)],
                [(marriage, 1830)],
                ["(about 20 years)"],
            ),
            # ended by a divorce, even if its date is not known
            (
                [young],
                [young],
                [(marriage, year), (divorce, year + 3)],
                ["", "(about 3 years)"],
            ),
            ([young], [young], [(marriage, year), (divorce, None)], ["", ""]),
            # not known who died first
            ([old, (DEATH, 1870, None)], [old], [(marriage, 1830)], [""]),
            ([young], None, [(marriage, year)], [""]),
            # not known when it began
            ([young], [young], [(marriage, None)], [""]),
            ([young], [young], [(EventType.ENGAGEMENT, year)], [""]),
        ):
            with self.subTest(events=events, expected=expected):
                family_handle = self.family(
                    self.person("F", *father),
                    self.person("M", *mother) if mother else None,
                )
                family = self.db.get_family_from_handle(family_handle)
                found: list[Event] = []
                for etype, when in events:
                    event = Event()
                    event.set_handle("E%d" % len(found))
                    event.set_type(etype)
                    if when:
                        event.set_date_object(Date(when))
                    found.append(event)
                durations = self.view._get_durations(family, found)
                texts = [durations.get(event.handle, "") for event in found]
                self.assertEqual(
                    ["(%s)" % text if text else "" for text in texts], expected
                )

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
        self.assertEqual(self.names(self.view.partner_cards), ["F", ""])


if __name__ == "__main__":
    unittest.main()
