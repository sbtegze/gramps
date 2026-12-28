#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2026       sbtegze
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

"""Unittest for personcomparison.py and the dropping of items in a merge"""

# -------------------------------------------------------------------------
#
# Python modules
#
# -------------------------------------------------------------------------
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.errors import MergeError
from gramps.gen.lib import (
    Attribute,
    ChildRef,
    Date,
    Event,
    EventRef,
    EventType,
    Family,
    Name,
    Note,
    Person,
    PersonRef,
    Surname,
)
from gramps.gen.merge.personcomparison import (
    LEFT,
    RIGHT,
    MergeItem,
    MergeSection,
    PersonComparison,
)


# -------------------------------------------------------------------------
#
# PersonComparisonTest
#
# -------------------------------------------------------------------------
class PersonComparisonTest(unittest.TestCase):
    """
    Tests for comparing two persons and for merging them as chosen.
    """

    def setUp(self) -> None:
        """
        Create a database with two persons.
        """
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.addCleanup(self.db.close)
        self.persons = [Person(), Person()]
        with DbTxn("test", self.db) as trans:
            for person, given in zip(self.persons, ("Anna", "Anna Maria")):
                person.set_primary_name(self.create_name(given))
                person.set_gender(Person.FEMALE)
                self.db.add_person(person, trans)
        self.ids = [person.get_gramps_id() for person in self.persons]

    @staticmethod
    def create_name(given: str) -> Name:
        """
        Create a name.
        """
        name = Name()
        name.set_first_name(given)
        surname = Surname()
        surname.set_surname("Smith")
        name.add_surname(surname)
        return name

    def add_event(
        self, side: int, event_type: int, year: int = 0, note: str = ""
    ) -> str:
        """
        Add an event to one of the persons and return its handle.
        """
        event = Event()
        event.set_type(EventType(event_type))
        if year:
            event.set_date_object(Date(year))
        event_ref = EventRef()
        person = self.persons[side]
        with DbTxn("test", self.db) as trans:
            if note:
                event.add_note(self.db.add_note(Note(note), trans))
            event_ref.ref = self.db.add_event(event, trans)
            if event_type == EventType.BIRTH:
                person.set_birth_ref(event_ref)
            elif event_type == EventType.DEATH:
                person.set_death_ref(event_ref)
            else:
                person.add_event_ref(event_ref)
            self.db.commit_person(person, trans)
        return event_ref.ref

    def add_family(self, parents: list[Person], children: list[Person]) -> str:
        """
        Add a family and return its handle.
        """
        family = Family()
        with DbTxn("test", self.db) as trans:
            handle = self.db.add_family(family, trans)
            for person, set_handle in zip(
                parents, (family.set_mother_handle, family.set_father_handle)
            ):
                if not person.get_handle():
                    self.db.add_person(person, trans)
                set_handle(person.get_handle())
                person.add_family_handle(handle)
                self.db.commit_person(person, trans)
            for person in children:
                if not person.get_handle():
                    self.db.add_person(person, trans)
                child_ref = ChildRef()
                child_ref.ref = person.get_handle()
                family.add_child_ref(child_ref)
                person.add_parent_family_handle(handle)
                self.db.commit_person(person, trans)
            self.db.commit_family(family, trans)
        return handle

    def compare(self) -> PersonComparison:
        """
        Compare the persons as they are in the database.
        """
        left, right = (
            self.db.get_person_from_handle(person.get_handle())
            for person in self.persons
        )
        return PersonComparison(self.db, left, right)

    @staticmethod
    def get_section(comparison: PersonComparison, name: str) -> MergeSection:
        """
        Return the section with the given name.
        """
        return next(s for s in comparison.sections if s.name == name)

    def get_item(
        self, comparison: PersonComparison, name: str, side: int, line: int = 0
    ) -> MergeItem:
        """
        Return an item, which must exist.
        """
        item = self.get_section(comparison, name).rows[line].items[side]
        assert item is not None
        return item

    def get_merged(self, side: int = LEFT) -> Person:
        """
        Return the merged person after checking that the other is deleted.
        """
        self.assertEqual(
            self.db.get_number_of_people(), len(self.db.get_person_handles())
        )
        self.assertFalse(self.db.has_person_handle(self.persons[1 - side].get_handle()))
        return self.db.get_person_from_handle(self.persons[side].get_handle())

    def test_same_kinds_share_a_row(self) -> None:
        """
        Events of the same type are in the same row, the others alone.
        """
        self.add_event(LEFT, EventType.BAPTISM, 1801)
        self.add_event(LEFT, EventType.BURIAL, 1850)
        self.add_event(RIGHT, EventType.OCCUPATION, 1830)
        self.add_event(RIGHT, EventType.BAPTISM, 1802)
        rows = self.get_section(self.compare(), "event_ref_list").rows
        self.assertEqual(
            [tuple(item and item.text for item in row.items) for row in rows],
            [("1801", "1802"), (None, "1830"), ("1850", None)],
        )

    def test_same_items_are_matched_first(self) -> None:
        """
        Of more events of the same type the same ones are in the same row.
        """
        for year in (1801, 1802):
            self.add_event(LEFT, EventType.RESIDENCE, year)
        self.add_event(RIGHT, EventType.RESIDENCE, 1802)
        rows = self.get_section(self.compare(), "event_ref_list").rows
        self.assertEqual(
            [tuple(item and item.text for item in row.items) for row in rows],
            [("1801", None), ("1802", "1802")],
        )

    def get_family_rows(self, name: str) -> list[tuple[str | None, ...]]:
        """
        Return the handles of the families that are side by side.
        """
        rows = self.get_section(self.compare(), name).rows
        return [
            tuple(item.data if item else None for item in row.items) for row in rows
        ]

    def create_person(self, given: str) -> Person:
        """
        Create a person who is not in the database yet.
        """
        person = Person()
        person.set_primary_name(self.create_name(given))
        return person

    def test_families_of_the_same_spouse(self) -> None:
        """
        Families with the same spouse are side by side, in any order.
        """
        spouse = self.create_person("John")
        other = self.add_family([self.persons[LEFT], Person()], [])
        left = self.add_family([self.persons[LEFT], spouse], [])
        right = self.add_family([self.persons[RIGHT], spouse], [])
        self.assertEqual(
            self.get_family_rows("family_list"), [(left, right), (other, None)]
        )

    def test_families_of_duplicate_spouses(self) -> None:
        """
        Spouses with the same name count as the same, those without one do not.
        """
        nameless = self.add_family([self.persons[LEFT], Person()], [])
        left = self.add_family([self.persons[LEFT], self.create_person("John")], [])
        right = self.add_family([self.persons[RIGHT], self.create_person("John")], [])
        other = self.add_family([self.persons[RIGHT], Person()], [])
        self.add_family([self.persons[RIGHT], self.create_person("Paul")], [])
        rows = self.get_family_rows("family_list")
        self.assertEqual(rows[:2], [(left, right), (nameless, other)])

    def test_parents_with_the_same_father(self) -> None:
        """
        Parents are side by side if one of them is the same.
        """
        father = self.create_person("John")
        other = self.add_family([Person(), Person()], [self.persons[LEFT]])
        left = self.add_family([Person(), father], [self.persons[LEFT]])
        right = self.add_family([Person(), father], [self.persons[RIGHT]])
        self.assertEqual(
            self.get_family_rows("parent_family_list"), [(left, right), (other, None)]
        )

    def test_empty_lists_are_not_shown(self) -> None:
        """
        Fields without data have no section.
        """
        self.assertEqual(
            [section.name for section in self.compare().sections],
            ["primary_name", "gender", "alternate_names"],
        )

    def test_default_uses_known_data(self) -> None:
        """
        The death comes from the other person if it is empty for the survivor.
        """
        self.add_event(LEFT, EventType.BIRTH, 1800)
        self.add_event(RIGHT, EventType.BIRTH, 1801)
        self.add_event(LEFT, EventType.DEATH)
        self.add_event(RIGHT, EventType.DEATH, 1850)
        single = self.compare().get_default_choices(LEFT).single
        self.assertEqual((single["birth"], single["death"]), (LEFT, RIGHT))
        single = self.compare().get_default_choices(RIGHT).single
        self.assertEqual((single["birth"], single["death"]), (RIGHT, RIGHT))

    def test_default_drops_duplicate_events(self) -> None:
        """
        A duplicate event is left out only if it has nothing to add.
        """
        self.add_event(LEFT, EventType.BAPTISM, 1801, "source")
        self.add_event(RIGHT, EventType.BAPTISM, 1801)
        comparison = self.compare()
        self.assertEqual(
            comparison.get_default_choices(LEFT).dropped,
            {self.get_item(comparison, "event_ref_list", RIGHT)},
        )
        self.assertEqual(comparison.get_default_choices(RIGHT).dropped, set())

    def test_merge_of_vital_events(self) -> None:
        """
        The chosen birth and death become those of the merged person, the
        others are deleted, and everything can be undone.
        """
        births = [self.add_event(side, EventType.BIRTH, 1800) for side in (0, 1)]
        deaths = [self.add_event(side, EventType.DEATH, 1850) for side in (0, 1)]
        baptism = self.add_event(LEFT, EventType.BAPTISM, 1800)
        comparison = self.compare()
        choices = comparison.get_default_choices(LEFT)
        choices.single.update(birth=RIGHT, death=LEFT)
        self.assertTrue(comparison.create_query(choices).execute())
        merged = self.get_merged()
        self.assertEqual(merged.get_birth_ref().ref, births[RIGHT])
        self.assertEqual(merged.get_death_ref().ref, deaths[LEFT])
        self.assertCountEqual(
            [ref.ref for ref in merged.get_event_ref_list()],
            [births[RIGHT], deaths[LEFT], baptism],
        )
        self.assertFalse(self.db.has_event_handle(births[LEFT]))
        self.assertFalse(self.db.has_event_handle(deaths[RIGHT]))

        self.db.undo()
        self.assertEqual(self.db.get_number_of_people(), 2)
        self.assertEqual(self.db.get_number_of_events(), 5)
        for side in (LEFT, RIGHT):
            person = self.db.get_person_from_handle(self.persons[side].get_handle())
            self.assertEqual(person.get_birth_ref().ref, births[side])

    def test_shared_event_is_not_deleted(self) -> None:
        """
        An event left out is kept if another person refers to it.
        """
        handle = self.add_event(RIGHT, EventType.CENSUS, 1820)
        other = Person()
        event_ref = EventRef()
        event_ref.ref = handle
        other.add_event_ref(event_ref)
        with DbTxn("test", self.db) as trans:
            self.db.add_person(other, trans)
        comparison = self.compare()
        choices = comparison.get_default_choices(LEFT)
        choices.dropped.add(self.get_item(comparison, "event_ref_list", RIGHT))
        comparison.create_query(choices).execute()
        self.assertEqual(self.get_merged().get_event_ref_list(), [])
        self.assertTrue(self.db.has_event_handle(handle))

    def test_merge_of_names(self) -> None:
        """
        The other name becomes an alternate name unless it is left out.
        """
        for keep in (True, False):
            with self.subTest(keep=keep):
                self.setUp()
                comparison = self.compare()
                choices = comparison.get_default_choices(LEFT)
                choices.single["primary_name"] = RIGHT
                if not keep:
                    choices.dropped.add(
                        self.get_item(comparison, "alternate_names", LEFT)
                    )
                comparison.create_query(choices).execute()
                merged = self.get_merged()
                self.assertEqual(
                    merged.get_primary_name().get_first_name(), "Anna Maria"
                )
                self.assertEqual(
                    [name.get_first_name() for name in merged.get_alternate_names()],
                    ["Anna"] if keep else [],
                )

    def test_merge_of_ids(self) -> None:
        """
        The ID can be chosen independently of the surviving record.
        """
        comparison = self.compare()
        choices = comparison.get_default_choices(LEFT)
        choices.gramps_id = RIGHT
        comparison.create_query(choices).execute()
        merged = self.get_merged()
        self.assertEqual(merged.get_gramps_id(), self.ids[RIGHT])
        self.assertEqual(
            [attribute.get_value() for attribute in merged.get_attribute_list()],
            [self.ids[LEFT]],
        )

    def test_merge_of_gender_and_privacy(self) -> None:
        """
        The gender and the privacy come from the chosen side.
        """
        self.persons[RIGHT].set_gender(Person.UNKNOWN)
        self.persons[RIGHT].set_privacy(True)
        with DbTxn("test", self.db) as trans:
            self.db.commit_person(self.persons[RIGHT], trans)
        comparison = self.compare()
        choices = comparison.get_default_choices(RIGHT)
        self.assertEqual(choices.single["gender"], LEFT)
        choices.single["private"] = LEFT
        comparison.create_query(choices).execute()
        merged = self.get_merged(RIGHT)
        self.assertEqual(merged.get_gender(), Person.FEMALE)
        self.assertFalse(merged.get_privacy())

    def test_merge_of_attributes(self) -> None:
        """
        Attributes are left out from both sides.
        """
        with DbTxn("test", self.db) as trans:
            for side, person in enumerate(self.persons):
                for value in ("a", "b"):
                    attribute = Attribute()
                    attribute.set_type("Test")
                    attribute.set_value(f"{side}{value}")
                    person.add_attribute(attribute)
                self.db.commit_person(person, trans)
        comparison = self.compare()
        choices = comparison.get_default_choices(LEFT)
        choices.dropped.add(self.get_item(comparison, "attribute_list", LEFT, 0))
        choices.dropped.add(self.get_item(comparison, "attribute_list", RIGHT, 1))
        comparison.create_query(choices).execute()
        self.assertCountEqual(
            [attr.get_value() for attr in self.get_merged().get_attribute_list()],
            ["0b", "1a", self.ids[RIGHT]],
        )

    def test_merge_of_siblings(self) -> None:
        """
        Two children of the same family become one child.
        """
        handle = self.add_family([Person()], self.persons)
        comparison = self.compare()
        choices = comparison.get_default_choices(LEFT)
        comparison.create_query(choices).execute()
        self.assertEqual(self.get_merged().get_parent_family_handle_list(), [handle])
        family = self.db.get_family_from_handle(handle)
        self.assertEqual(
            [ref.ref for ref in family.get_child_ref_list()],
            [self.persons[LEFT].get_handle()],
        )

    def test_merge_leaving_families(self) -> None:
        """
        The merged person leaves the families that were left out on either
        side. An empty family is deleted, the others keep their members.
        """
        child, partner = Person(), Person()
        parents = self.add_family([Person()], [self.persons[RIGHT]])
        kept = self.add_family([self.persons[LEFT], partner], [])
        left = self.add_family([self.persons[LEFT]], [child])
        empty = self.add_family([self.persons[RIGHT]], [])
        comparison = self.compare()
        choices = comparison.get_default_choices(LEFT)
        choices.dropped.update(
            (
                self.get_item(comparison, "parent_family_list", RIGHT),
                self.get_item(comparison, "family_list", LEFT, 1),
                self.get_item(comparison, "family_list", RIGHT, 0),
            )
        )
        query = comparison.create_query(choices)
        self.assertTrue(query.execute())
        merged = self.get_merged()
        self.assertEqual(merged.get_family_handle_list(), [kept])
        self.assertEqual(merged.get_parent_family_handle_list(), [])
        self.assertFalse(self.db.has_family_handle(empty))
        self.assertEqual(
            self.db.get_family_from_handle(parents).get_child_ref_list(), []
        )
        family = self.db.get_family_from_handle(left)
        self.assertIsNone(family.get_mother_handle())
        self.assertEqual(len(family.get_child_ref_list()), 1)

    def test_merge_of_families(self) -> None:
        """
        The families with the same partner are merged with their children.
        """
        partner = Person()
        families = [self.add_family([p, partner], [Person()]) for p in self.persons]
        comparison = self.compare()
        choices = comparison.get_default_choices(LEFT)
        self.assertTrue(comparison.create_query(choices).execute())
        self.assertEqual(self.get_merged().get_family_handle_list(), families[:1])
        family = self.db.get_family_from_handle(families[0])
        self.assertEqual(len(family.get_child_ref_list()), 2)

    def test_association_with_each_other(self) -> None:
        """
        The merged person is not associated with itself.
        """
        person_ref = PersonRef()
        person_ref.ref = self.persons[RIGHT].get_handle()
        self.persons[LEFT].add_person_ref(person_ref)
        with DbTxn("test", self.db) as trans:
            self.db.commit_person(self.persons[LEFT], trans)
        comparison = self.compare()
        choices = comparison.get_default_choices(LEFT)
        comparison.create_query(choices).execute()
        self.assertEqual(self.get_merged().get_person_ref_list(), [])

    def test_partners_are_not_merged(self) -> None:
        """
        Partners cannot be merged.
        """
        self.add_family(self.persons, [])
        comparison = self.compare()
        with self.assertRaises(MergeError):
            comparison.create_query(comparison.get_default_choices(LEFT))


if __name__ == "__main__":
    unittest.main()
