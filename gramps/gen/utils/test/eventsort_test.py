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


"""Unittest for eventsort.py"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import random
import unittest
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.lib import Date, Event, EventRef, EventRoleType, EventType
from gramps.gen.utils.eventsort import sort_event_refs

BIRTH = EventType.BIRTH
BAPTISM = EventType.BAPTISM
MARRIAGE = EventType.MARRIAGE
OCCUPATION = EventType.OCCUPATION
DEATH = EventType.DEATH
CAUSE = EventType.CAUSE_DEATH
BURIAL = EventType.BURIAL


# -------------------------------------------------------------------------
#
# FakeDb
#
# -------------------------------------------------------------------------
class FakeDb(dict):
    """The only part of the database that is needed."""

    def get_event_from_handle(self, handle: int) -> Event:
        """
        Return a stored event.
        """
        return self[handle]


# -------------------------------------------------------------------------
#
# TestEventSort
#
# -------------------------------------------------------------------------
class TestEventSort(unittest.TestCase):
    """
    Tests for sort_event_refs.
    """

    def sort(
        self, *events: tuple[int, ...], role: int = EventRoleType.PRIMARY
    ) -> list[tuple[int, ...]]:
        """Sort (type, *date) tuples, date being year, month, day."""
        db: Any = FakeDb()
        refs = []
        for number, (etype, *date) in enumerate(events):
            event = Event()
            event.set_type(etype)
            if date:
                event.set_date_object(Date(*date))
            db[number] = event
            ref = EventRef()
            ref.ref = number
            ref.set_role(role)
            refs.append(ref)
        sort_event_refs(db, refs)
        return [events[ref.ref] for ref in refs]

    def check(self, *expected: tuple[int, ...]) -> None:
        """The events must get in the expected order from any order."""
        for seed in range(30):
            events = list(expected)
            random.Random(seed).shuffle(events)
            self.assertEqual(self.sort(*events), list(expected))

    def test_default_order(self) -> None:
        """
        Events without a date follow the default order.
        """
        self.check(
            (BIRTH,),
            (BAPTISM,),
            (MARRIAGE,),
            (OCCUPATION,),
            (DEATH,),
            (CAUSE,),
            (BURIAL,),
        )

    def test_by_date(self) -> None:
        """
        Events with a date are ordered by it.
        """
        self.check(
            (BIRTH, 1800, 1, 1),
            (BAPTISM, 1800, 1, 3),
            (OCCUPATION, 1820),
            (MARRIAGE, 1825),
            (OCCUPATION, 1830),
            (DEATH, 1870, 5, 1),
            (CAUSE,),
            (BURIAL, 1870, 5, 3),
        )

    def test_undated_between_dated(self) -> None:
        """
        Events without a date are placed among those with one.
        """
        self.check((BIRTH,), (BAPTISM, 1800), (OCCUPATION, 1820), (DEATH,), (CAUSE,))
        self.check((BIRTH, 1800), (BAPTISM,), (OCCUPATION, 1820), (BURIAL,))
        self.check((OCCUPATION, 1820), (DEATH,), (CAUSE,), (BURIAL, 1870))

    def test_date_does_not_break_fixed_positions(self) -> None:
        """
        Birth is first, and death, cause of death and burial stay together.
        """
        self.check((DEATH, 1870), (CAUSE, 1860), (BURIAL, 1880))
        self.check((DEATH, 1870), (CAUSE, 1890), (BURIAL, 1880))
        self.check((DEATH, 1870), (CAUSE,), (BURIAL, 1860))
        self.check((BIRTH, 1800), (BAPTISM, 1790))

    def test_imprecise_dates(self) -> None:
        """
        A date without a day does not put events in the wrong order.
        """
        self.check((BIRTH, 1800, 5, 3), (BAPTISM, 1800))
        self.check((OCCUPATION, 1870, 5, 3), (DEATH, 1870), (BURIAL, 1870, 6, 1))
        self.check((DEATH, 1870, 6, 1), (CAUSE,), (BURIAL, 1870))

    def test_other_role_has_no_fixed_position(self) -> None:
        """
        The birth of somebody else is ordered like any other event.
        """
        events = [(OCCUPATION, 1820), (BIRTH, 1830)]
        self.assertEqual(self.sort(*events, role=EventRoleType.WITNESS), events)

    def test_undefined_order_is_kept(self) -> None:
        """
        Events of equal rank without a date are not moved.
        """
        events = [(OCCUPATION,), (EventType.CENSUS,), (EventType.RESIDENCE,)]
        self.assertEqual(self.sort(*events), events)

    def test_random(self) -> None:
        """Fixed positions hold for any combination, sorting is repeatable."""
        rand = random.Random(1)
        types = [BIRTH, BAPTISM, MARRIAGE, OCCUPATION, DEATH, CAUSE, BURIAL]
        for dummy in range(3000):
            events = [
                (rand.choice(types), *rand.choice([(), (rand.randint(1800, 1805),)]))
                for dummy in range(rand.randint(1, 8))
            ]
            result = self.sort(*events)
            self.assertEqual(sorted(result), sorted(events))
            self.assertEqual(self.sort(*result), result)
            order = [event[0] for event in result]
            for first, second in (
                (BIRTH, BAPTISM),
                (BIRTH, OCCUPATION),
                (DEATH, CAUSE),
                (DEATH, BURIAL),
                (CAUSE, BURIAL),
            ):
                if first in order and second in order:
                    last = len(order) - 1 - order[::-1].index(first)
                    self.assertLess(last, order.index(second), result)


if __name__ == "__main__":
    unittest.main()
