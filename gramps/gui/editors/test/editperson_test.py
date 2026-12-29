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

"""Unittest for editperson.py"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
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
from gramps.gen.config import config
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.dbstate import DbState
from gramps.gen.errors import DatabaseError
from gramps.gen.lib import (
    Date,
    Event,
    EventRef,
    EventRoleType,
    EventType,
    Family,
    Media,
    MediaRef,
    Person,
    Surname,
)
from gramps.gen.lib.date import Today
from gramps.gen.types import PersonHandle
from gramps.gui.editors.editperson import EditPerson
from gramps.gui.managedwindow import GrampsWindowManager

BIRTH = EventType.BIRTH
DEATH = EventType.DEATH
CAUSE = EventType.CAUSE_DEATH
BURIAL = EventType.BURIAL
THIS_YEAR = Today().get_year()


# -------------------------------------------------------------------------
#
# EditPersonTestCase
#
# -------------------------------------------------------------------------
class EditPersonTestCase(unittest.TestCase):
    """
    Base class for the tests of the person editor.
    """

    def setUp(self) -> None:
        """
        Create an empty database with both options enabled.
        """
        self.set_option(True)
        self.set_option(True, "behavior.fixed-event-order")
        self.dbstate = DbState()
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.dbstate.change_database(self.db)
        self.uistate = MagicMock(window=Gtk.Window())
        self.uistate.gwm = GrampsWindowManager(MagicMock())

    def set_option(self, value: bool, key: str = "behavior.add-missing-events") -> None:
        """Set the preference, restoring its original value after the test."""
        self.addCleanup(config.set, key, config.get(key))
        config.set(key, value)

    def tearDown(self) -> None:
        """
        Close the database.
        """
        self.db.close()

    @staticmethod
    def new_person() -> Person:
        """Return a person as created by the 'Add a new person' action."""
        person = Person()
        # the editor requires a surname
        person.get_primary_name().add_surname(Surname())
        person.get_primary_name().set_primary_surname(0)
        return person

    def make_person(
        self, *events: tuple[int, int | None], role: int = EventRoleType.PRIMARY
    ) -> PersonHandle:
        """Store a person having (type, year) events."""
        person = self.new_person()
        person.set_gender(Person.MALE)
        with DbTxn("test", self.db) as trans:
            for etype, year in events:
                event = Event()
                event.set_type(etype)
                if year:
                    event.set_date_object(Date(year))
                self.db.add_event(event, trans)
                ref = EventRef()
                ref.ref = event.handle
                ref.set_role(role)
                person.add_event_ref(ref)
            self.db.set_birth_death_index(person)
            self.db.add_person(person, trans)
        return person.handle

    def open(self, person: Person | None = None) -> EditPerson:
        """
        Open the editor of a person, or of a new one.
        """
        if person is None:
            person = self.new_person()
        return EditPerson(self.dbstate, self.uistate, [], person)


# -------------------------------------------------------------------------
#
# TestMissingEvents
#
# -------------------------------------------------------------------------
class TestMissingEvents(EditPersonTestCase):
    """
    Tests for the events added and ordered by the person editor.
    """

    def types(self, person: Person) -> list[int]:
        """
        Return the types of the events of a person.
        """
        return [
            int(self.db.get_event_from_handle(ref.ref).get_type())
            for ref in person.get_event_ref_list()
        ]

    def open_stored(self, handle: PersonHandle) -> list[int]:
        """Open a stored person, cancel, and return the stored event types."""
        editor = self.open(self.db.get_person_from_handle(handle))
        self.assertFalse(editor.data_has_changed())
        editor.close()
        return self.types(self.db.get_person_from_handle(handle))

    def test_no_evidence_is_alive(self) -> None:
        """
        Only a birth is added if nothing is known.
        """
        self.assertEqual(self.open_stored(self.make_person()), [BIRTH])

    def test_within_age_limit(self) -> None:
        """
        Only a birth is expected of a person who may be alive.
        """
        handle = self.make_person((BIRTH, THIS_YEAR - 100))
        self.assertEqual(self.open_stored(handle), [BIRTH])

    def test_beyond_age_limit(self) -> None:
        """
        All events are added if the person cannot be alive.
        """
        handle = self.make_person((BIRTH, THIS_YEAR - 120))
        self.assertEqual(self.open_stored(handle), [BIRTH, DEATH, CAUSE, BURIAL])
        person = self.db.get_person_from_handle(handle)
        self.assertEqual((person.birth_ref_index, person.death_ref_index), (0, 1))

    def test_known_dead_within_age_limit(self) -> None:
        """
        A death is enough to add the events that follow it.
        """
        handle = self.make_person((BIRTH, THIS_YEAR - 60), (DEATH, THIS_YEAR - 10))
        self.assertEqual(self.open_stored(handle), [BIRTH, DEATH, CAUSE, BURIAL])

    def test_undated_death(self) -> None:
        """
        A death without a date counts too.
        """
        handle = self.make_person((DEATH, None))
        self.assertEqual(self.open_stored(handle), [BIRTH, DEATH, CAUSE, BURIAL])

    def test_events_are_added_in_order(self) -> None:
        """
        Existing and added events are in the fixed order.
        """
        handle = self.make_person((BURIAL, 1850), (DEATH, 1850))
        self.assertEqual(self.open_stored(handle), [BIRTH, DEATH, CAUSE, BURIAL])

    def test_reopen_adds_nothing(self) -> None:
        """
        Opening the editor again does not change anything.
        """
        handle = self.make_person((BIRTH, 1800))
        self.open_stored(handle)
        before = self.db.get_person_from_handle(handle).serialize()
        count = self.db.get_number_of_events()
        self.open_stored(handle)
        self.assertEqual(self.db.get_person_from_handle(handle).serialize(), before)
        self.assertEqual(self.db.get_number_of_events(), count)

    def test_witness_role_does_not_count(self) -> None:
        """
        The birth of somebody else is not the one of the person.
        """
        handle = self.make_person((BIRTH, 1800), role=EventRoleType.WITNESS)
        self.assertEqual(self.open_stored(handle).count(BIRTH), 2)

    def test_order_alone_is_no_change(self) -> None:
        """Events are shown in order without asking to save."""
        self.set_option(False)
        handle = self.make_person((BURIAL, None), (CAUSE, None), (DEATH, None))
        editor = self.open(self.db.get_person_from_handle(handle))
        self.assertEqual(self.types(editor.obj), [DEATH, CAUSE, BURIAL])
        self.assertFalse(editor.data_has_changed())
        editor.close()

    def test_order_cannot_be_changed(self) -> None:
        """
        With a fixed order an event moved goes back to its place.
        """
        self.set_option(False)
        handle = self.make_person((DEATH, None), (CAUSE, None), (BURIAL, None))
        editor = self.open(self.db.get_person_from_handle(handle))
        tab = editor.event_list
        cause = editor.obj.get_event_ref_list()[1]
        for move in (tab.up_button_clicked, tab.down_button_clicked):
            tab._select_event(cause.ref)
            move(None)
            self.assertEqual(self.types(editor.obj), [DEATH, CAUSE, BURIAL])
            self.assertEqual(tab.get_selected()[1].ref, cause.ref)
        tab._move((0, 1), (0, 0), cause)  # drag and drop
        tab.rebuild()
        self.assertEqual(self.types(editor.obj), [DEATH, CAUSE, BURIAL])
        self.assertFalse(any(col.get_clickable() for col in tab.columns))
        editor._do_close()

    def test_fixed_order_disabled(self) -> None:
        """
        Without the option the user can order the events.
        """
        self.set_option(False)
        self.set_option(False, "behavior.fixed-event-order")
        handle = self.make_person((BURIAL, 1850), (DEATH, 1840), (CAUSE, None))
        editor = self.open(self.db.get_person_from_handle(handle))
        tab = editor.event_list
        self.assertEqual(self.types(editor.obj), [BURIAL, DEATH, CAUSE])
        self.assertFalse(editor.data_has_changed())
        self.assertTrue(all(col.get_clickable() for col in tab.columns))
        tab.selection.select_path((0, 2))
        tab.up_button_clicked(None)
        self.assertEqual(self.types(editor.obj), [BURIAL, CAUSE, DEATH])
        self.assertEqual(tab.get_selected()[1], editor.obj.get_event_ref_list()[1])
        self.assertTrue(editor.data_has_changed())
        editor._do_close()

    def test_missing_events_without_fixed_order(self) -> None:
        """
        Missing events are added without changing the order of the others.
        """
        self.set_option(False, "behavior.fixed-event-order")
        handle = self.make_person((BURIAL, 1850), (DEATH, 1840))
        self.assertEqual(self.open_stored(handle), [BIRTH, BURIAL, DEATH, CAUSE])

    def test_family_events_stay_in_their_group(self) -> None:
        """
        The events of families are not mixed with the personal ones.
        """
        self.set_option(False)
        handle = self.make_person((DEATH, 1900), (BIRTH, 1800))
        with DbTxn("test", self.db) as trans:
            event = Event()
            event.set_type(EventType.MARRIAGE)
            self.db.add_event(event, trans)
            ref = EventRef()
            ref.ref = event.handle
            ref.set_role(EventRoleType.FAMILY)
            family = Family()
            family.set_father_handle(handle)
            family.add_event_ref(ref)
            self.db.add_family(family, trans)
            person = self.db.get_person_from_handle(handle)
            person.add_family_handle(family.handle)
            self.db.commit_person(person, trans)
        editor = self.open(self.db.get_person_from_handle(handle))
        groups = [
            [
                int(self.db.get_event_from_handle(row[8][1].ref).get_type())
                for row in group.iterchildren()
            ]
            for group in editor.event_list.model
        ]
        self.assertEqual(groups, [[BIRTH, DEATH], [EventType.MARRIAGE]])
        editor._do_close()

    def test_date_change_moves_event(self) -> None:
        """
        An event is moved and stays selected if its date changes.
        """
        self.set_option(False)
        occupation = EventType.OCCUPATION
        handle = self.make_person((occupation, 1820), (EventType.CENSUS, 1830))
        editor = self.open(self.db.get_person_from_handle(handle))
        ref = editor.obj.get_event_ref_list()[0]
        editor.event_list._select_event(ref.ref)
        event = self.db.get_event_from_handle(ref.ref)
        event.set_date_object(Date(1840))
        with DbTxn("test", self.db) as trans:
            self.db.commit_event(event, trans)
        self.assertEqual(self.types(editor.obj), [EventType.CENSUS, occupation])
        self.assertEqual(editor.event_list.get_selected()[1].ref, ref.ref)
        editor._do_close()

    def test_undo(self) -> None:
        """
        Adding the events can be undone in one step.
        """
        handle = self.make_person((BIRTH, 1800))
        self.open_stored(handle)
        self.db.undo()
        person = self.db.get_person_from_handle(handle)
        self.assertEqual(self.types(person), [BIRTH])
        self.assertEqual(self.db.get_number_of_events(), 1)

    def test_readonly(self) -> None:
        """
        Nothing is added to a read-only database.
        """
        handle = self.make_person()
        self.db.readonly = True
        self.assertEqual(self.open_stored(handle), [])

    def test_option_disabled(self) -> None:
        """
        Nothing is added if the option is disabled.
        """
        self.set_option(False)
        handle = self.make_person((BIRTH, 1800))
        self.assertEqual(self.open_stored(handle), [BIRTH])
        editor = self.open()
        self.assertEqual(self.types(editor.obj), [])
        self.assertTrue(editor.object_is_empty())
        editor.close()
        self.assertEqual(self.db.get_number_of_events(), 1)

    def test_ancestor_loop_still_opens(self) -> None:
        """
        The editor opens even if the tree has a loop.
        """
        handle = self.make_person()
        with patch(
            "gramps.gui.editors.editperson.probably_alive",
            side_effect=DatabaseError("loop"),
        ):
            self.assertEqual(self.open_stored(handle), [BIRTH])

    def test_new_person_cancelled(self) -> None:
        """
        The events of a new person are removed if it is not saved.
        """
        editor = self.open()
        self.assertEqual(self.types(editor.obj), [BIRTH])
        self.assertTrue(editor.object_is_empty())
        self.assertFalse(editor.data_has_changed())
        editor.close()
        self.assertEqual(self.db.get_number_of_events(), 0)
        self.assertEqual(self.db.get_number_of_people(), 0)

    def test_new_person_with_edited_event(self) -> None:
        """A filled in birth must trigger the save question."""
        editor = self.open()
        event = self.db.get_event_from_handle(editor.obj.get_event_ref_list()[0].ref)
        event.set_date_object(Date(1900))
        with DbTxn("test", self.db) as trans:
            self.db.commit_event(event, trans)
        self.assertTrue(editor.data_has_changed())
        editor._do_close()
        self.assertEqual(self.db.get_number_of_events(), 0)

    def enter_birth(self, editor: EditPerson, year: int) -> None:
        """
        Enter the year of the birth added to a new person.
        """
        (handle,) = [
            ref.ref
            for ref in editor.obj.get_event_ref_list()
            if self.db.get_event_from_handle(ref.ref).get_type() == BIRTH
        ]
        event = self.db.get_event_from_handle(handle)
        event.set_date_object(Date(year))
        with DbTxn("test", self.db) as trans:
            self.db.commit_event(event, trans)
        self.run_idle()

    @staticmethod
    def run_idle() -> None:
        """
        Run the pending callbacks.
        """
        while Gtk.events_pending():
            Gtk.main_iteration()

    def test_new_person_early_birth(self) -> None:
        """
        The other events appear after entering an early birth date.
        """
        editor = self.open()
        self.enter_birth(editor, THIS_YEAR - 120)
        self.assertEqual(self.types(editor.obj), [BIRTH, DEATH, CAUSE, BURIAL])
        self.assertEqual(len(list(editor.event_list.model[0].iterchildren())), 4)
        editor.save()
        (person,) = self.db.iter_people()
        self.assertEqual(self.types(person), [BIRTH, DEATH, CAUSE, BURIAL])
        self.assertEqual((person.birth_ref_index, person.death_ref_index), (0, 1))

    def test_new_person_early_birth_cancelled(self) -> None:
        """
        The events added later are removed too if the person is not saved.
        """
        editor = self.open()
        self.enter_birth(editor, 1800)
        self.assertEqual(self.db.get_number_of_events(), 4)
        editor._do_close()
        self.assertEqual(self.db.get_number_of_events(), 0)

    def test_new_person_recent_birth(self) -> None:
        """
        Nothing is added after entering the birth of a living person.
        """
        editor = self.open()
        self.enter_birth(editor, THIS_YEAR - 40)
        self.assertEqual(self.types(editor.obj), [BIRTH])
        editor._do_close()

    def test_new_person_removed_event_stays_removed(self) -> None:
        """
        An added event removed by the user is not added again.
        """
        editor = self.open()
        self.enter_birth(editor, 1800)
        del editor.obj.get_event_ref_list()[-1]
        self.enter_birth(editor, 1801)
        self.assertEqual(self.types(editor.obj), [BIRTH, DEATH, CAUSE])
        editor._do_close()

    def test_new_person_other_event_changed(self) -> None:
        """
        The event of somebody else does not matter.
        """
        editor = self.open()
        handle = self.make_person((BIRTH, 1800))
        self.run_idle()
        self.assertEqual(self.types(editor.obj), [BIRTH])
        self.assertEqual(self.open_stored(handle), [BIRTH, DEATH, CAUSE, BURIAL])
        self.run_idle()
        self.assertEqual(self.types(editor.obj), [BIRTH])
        editor._do_close()

    def test_new_person_closed_before_update(self) -> None:
        """
        Closing the editor right after a change adds nothing.
        """
        editor = self.open()
        handle = editor.obj.get_event_ref_list()[0].ref
        editor.cb_event_changed([handle])
        editor._do_close()
        self.run_idle()
        self.assertEqual(self.db.get_number_of_events(), 0)

    def test_new_person_saved(self) -> None:
        """
        The events of a new person are kept if it is saved.
        """
        editor = self.open()
        editor.obj.get_primary_name().set_first_name("Anna")
        editor.obj.set_gender(Person.FEMALE)
        editor.save()
        (person,) = self.db.iter_people()
        self.assertEqual(self.types(person), [BIRTH])
        self.assertEqual(person.birth_ref_index, 0)
        self.assertEqual(self.db.get_number_of_events(), 1)


# -------------------------------------------------------------------------
#
# TestControls
#
# -------------------------------------------------------------------------
class TestControls(EditPersonTestCase):
    """
    Tests for the gender, photo and surnames in the person editor.
    """

    def setUp(self) -> None:
        """
        Do not add any events.
        """
        super().setUp()
        self.set_option(False)

    def open_named(self, *surnames: str) -> EditPerson:
        """
        Open the editor of a new person having the surnames.
        """
        person = Person()
        name = person.get_primary_name()
        for text in surnames:
            surname = Surname()
            surname.set_surname(text)
            name.add_surname(surname)
        name.set_primary_surname(0)
        return self.open(person)

    @staticmethod
    def surnames(editor: EditPerson) -> list[str]:
        """
        Return the surnames of the person edited.
        """
        surnames = editor.obj.get_primary_name().get_surname_list()
        return [surname.get_surname() for surname in surnames]

    def test_unknown_gender(self) -> None:
        """
        An unknown gender is marked, but saved without asking.
        """
        editor = self.open_named("Smith")
        warning = editor.top.get_object("gender_warning")
        self.assertTrue(warning.get_visible())
        editor.gender.buttons[Person.FEMALE].clicked()
        self.assertFalse(warning.get_visible())
        editor.gender.buttons[Person.UNKNOWN].clicked()
        self.assertTrue(warning.get_visible())
        editor.save()
        (person,) = self.db.iter_people()
        self.assertEqual(person.get_gender(), Person.UNKNOWN)

    def test_every_gender(self) -> None:
        """
        Every gender is shown as it is stored.
        """
        for gender in (Person.FEMALE, Person.MALE, Person.UNKNOWN, Person.OTHER):
            person = self.new_person()
            person.set_gender(gender)
            editor = self.open(person)
            self.assertTrue(editor.gender.buttons[gender].get_active())
            self.assertEqual(editor.obj.get_gender(), gender)
            editor._do_close()

    def test_surname_list_and_back(self) -> None:
        """
        The list of surnames can be left if there is one surname.
        """
        editor = self.open_named("Smith")
        button = editor.multsurnbtn
        button.clicked()
        self.assertFalse(editor.singlesurn_active)
        self.assertTrue(editor.multsurnfr.get_visible())
        button.clicked()
        self.assertTrue(editor.singlesurn_active)
        self.assertFalse(editor.multsurnfr.get_visible())
        self.assertEqual(self.surnames(editor), ["Smith"])
        editor._do_close()

    def test_two_surnames(self) -> None:
        """
        The list stays until only one surname is left, which is then edited.
        """
        editor = self.open_named("Smith", "Jones")
        self.assertTrue(editor.multsurnbtn.get_active())
        self.assertFalse(editor.multsurnbtn.get_sensitive())
        editor.surntab.selection.select_path(0)
        editor.surntab.del_button_clicked(None)
        self.assertTrue(editor.multsurnbtn.get_sensitive())
        editor.multsurnbtn.clicked()
        self.assertEqual(editor.surname_field.get_value(), "Jones")
        editor.surname_field.set_text("Brown")
        self.assertEqual(self.surnames(editor), ["Brown"])
        editor._do_close()

    def test_empty_surname_is_dropped(self) -> None:
        """
        A surname added but not filled in does not block the way back.
        """
        editor = self.open_named("Smith")
        editor.multsurnbtn.clicked()
        editor.surntab.add_button_clicked(None)
        self.assertEqual(self.surnames(editor), ["Smith", ""])
        editor.multsurnbtn.clicked()
        self.assertEqual(self.surnames(editor), ["Smith"])
        editor._do_close()

    def test_photo_menu(self) -> None:
        """
        A photo can be added if there is none, otherwise opened or edited.
        """
        person = self.new_person()
        editor = self.open(person)
        self.assertTrue(editor.frame_photo.get_visible())
        labels = [item.get_label() for item in editor._create_photo_menu()]
        self.assertEqual(
            labels, ["Add a new Media record", "Select an existing Media record"]
        )
        with DbTxn("test", self.db) as trans:
            media = Media()
            self.db.add_media(media, trans)
        ref = MediaRef()
        ref.ref = media.handle
        editor.gallery_tab.add_callback(ref, media)
        labels = [item.get_label() for item in editor._create_photo_menu()]
        self.assertEqual(labels, ["View", "Edit Object Properties"])
        editor._do_close()

    def test_no_photo_in_readonly(self) -> None:
        """
        Nothing is offered if a photo cannot be added.
        """
        person = self.db.get_person_from_handle(self.make_person())
        self.db.readonly = True
        editor = self.open(person)
        self.assertFalse(editor.frame_photo.get_visible())
        editor._do_close()


if __name__ == "__main__":
    unittest.main()
