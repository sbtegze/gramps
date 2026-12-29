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
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#

"""
Unit tests for the Hungarian relationship calculator.
"""

# ------------------------
# Python modules
# ------------------------
import unittest

# ------------------------
# Gramps modules
# ------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import ChildRef, Family, Person

# ------------------------
# Gramps specific
# ------------------------
from ..rel_hu import RelationshipCalculator


# ------------------------------------------------------------
#
# HungarianRelationshipTest
#
# ------------------------------------------------------------
class HungarianRelationshipTest(unittest.TestCase):
    """
    Test the Hungarian names of blood relationships.
    """

    def check(self, dist_orig: int, dist_other: int, male: str, female: str) -> None:
        """
        Check the names of a male and a female relative.

        :param dist_orig: Generations from the home person to the common ancestor.
        :type dist_orig: int
        :param dist_other: Generations from the relative to the common ancestor.
        :type dist_other: int
        :param male: The expected name of a male relative.
        :type male: str
        :param female: The expected name of a female relative.
        :type female: str
        """
        calc = RelationshipCalculator()
        for gender, expected in ((Person.MALE, male), (Person.FEMALE, female)):
            with self.subTest(orig=dist_orig, other=dist_other, gender=gender):
                self.assertEqual(
                    calc.get_single_relationship_string(
                        dist_orig, dist_other, Person.MALE, gender, "", ""
                    ),
                    expected,
                )

    def test_ancestors(self) -> None:
        """Ancestors have their own names up to the sixth generation."""
        self.check(4, 0, "ükapa", "ükanya")
        self.check(5, 0, "szépapa", "szépanya")
        self.check(6, 0, "óapa", "óanya")
        self.check(7, 0, "7. ükapa", "7. ükanya")

    def test_descendants(self) -> None:
        """Granddaughters are named like grandsons."""
        self.check(0, 1, "fiú", "lány")
        self.check(0, 2, "unoka", "unoka")
        self.check(0, 3, "dédunoka", "dédunoka")

    def test_siblings_of_ancestors(self) -> None:
        """Only the siblings of a parent are uncles and aunts."""
        self.check(2, 1, "nagybácsi", "nagynéni")
        self.check(3, 1, *["nagyszülő testvére"] * 2)
        self.check(4, 1, *["dédszülő testvére"] * 2)
        self.check(6, 1, *["szépszülő testvére"] * 2)
        self.check(7, 1, *["ószülő testvére"] * 2)
        self.check(8, 1, *["7. ükszülő testvére"] * 2)

    def test_descendants_of_siblings(self) -> None:
        """Nephews and nieces are not grandchildren."""
        self.check(1, 2, "unokaöcs", "unokahúg")
        self.check(1, 3, *["testvér unokája"] * 2)

    def test_same_generation_cousins(self) -> None:
        """Persons of the same generation are cousins."""
        self.check(2, 2, *["unokatestvér"] * 2)
        self.check(3, 3, *["másodunokatestvér"] * 2)
        self.check(4, 4, *["harmadunokatestvér"] * 2)
        self.check(23, 23, *["22. unokatestvér"] * 2)

    def test_cousins_of_ancestors(self) -> None:
        """The cousin of an ancestor is not a cousin."""
        self.check(3, 2, *["szülő unokatestvére"] * 2)
        self.check(4, 2, *["nagyszülő unokatestvére"] * 2)
        self.check(4, 3, *["szülő másodunokatestvére"] * 2)

    def test_descendants_of_cousins(self) -> None:
        """The descendant of a cousin is not a cousin."""
        self.check(2, 3, "unokatestvér fia", "unokatestvér lánya")
        self.check(2, 4, *["unokatestvér unokája"] * 2)
        self.check(3, 4, "másodunokatestvér fia", "másodunokatestvér lánya")

    def test_siblings_and_in_laws(self) -> None:
        """Siblings and in-laws are in the nominative case too."""
        self.check(1, 1, "testvér", "testvér")
        calc = RelationshipCalculator()
        for dist_orig, dist_other, gender, expected in (
            (0, 0, Person.MALE, "após"),
            (0, 0, Person.FEMALE, "anyós"),
            (0, 1, Person.MALE, "vő"),
            (1, 1, Person.MALE, "sógor"),
            (1, 1, Person.FEMALE, "sógornő"),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(
                    calc.get_single_relationship_string(
                        dist_orig,
                        dist_other,
                        Person.MALE,
                        gender,
                        "",
                        "",
                        in_law_a=True,
                    ),
                    expected,
                )

    def test_status_bar_direction(self) -> None:
        """The name describes the selected person as seen from the home person."""
        db = make_database("sqlite")
        db.load(":memory:")
        self.addCleanup(db.close)
        with DbTxn("Add persons", db) as trans:

            def add_child(father: Person | None) -> Person:
                """
                Add a man to the database.

                :param father: The father of the man, if any.
                :type father: Person | None
                :returns: The new person.
                :rtype: Person
                """
                person = Person()
                person.set_gender(Person.MALE)
                db.add_person(person, trans)
                if father:
                    family = Family()
                    family.set_father_handle(father.handle)
                    ref = ChildRef()
                    ref.ref = person.handle
                    family.add_child_ref(ref)
                    db.add_family(family, trans)
                    father.add_family_handle(family.handle)
                    db.commit_person(father, trans)
                    person.add_parent_family_handle(family.handle)
                    db.commit_person(person, trans)
                return person

            ancestor = add_child(None)
            grandfather = add_child(ancestor)
            father = add_child(grandfather)
            uncle = add_child(grandfather)
            home = add_child(father)
            cousin_of_father = add_child(add_child(ancestor))

        calc = RelationshipCalculator()
        for orig, other, expected in (
            (home, uncle, "nagybácsi"),
            (uncle, home, "unokaöcs"),
            (home, cousin_of_father, "szülő unokatestvére"),
            (cousin_of_father, home, "unokatestvér fia"),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(calc.get_one_relationship(db, orig, other), expected)


if __name__ == "__main__":
    unittest.main()
