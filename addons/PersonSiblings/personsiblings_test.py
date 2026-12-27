#
# Gramps - a GTK+/GNOME based genealogy program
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
Tests for the Person Siblings gramplet.
"""

import unittest
from types import SimpleNamespace

from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import ChildRef, ChildRefType, Family, Person, Surname
from personsiblings import PersonSiblings


class TestPersonSiblings(unittest.TestCase):
    def setUp(self):
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.gramplet = PersonSiblings.__new__(PersonSiblings)
        self.gramplet.dbstate = SimpleNamespace(db=self.db)

    def tearDown(self):
        self.db.close()

    def person(self, name):
        person = Person()
        person.get_primary_name().set_first_name(name)
        person.get_primary_name().add_surname(Surname())
        with DbTxn("test", self.db) as trans:
            self.db.add_person(person, trans)
        return person.handle

    def family(self, father, mother, *children, relation=ChildRefType.BIRTH):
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
            for handle in filter(None, (father, mother)):
                person = self.db.get_person_from_handle(handle)
                person.add_family_handle(family.handle)
                self.db.commit_person(person, trans)
            for handle in children:
                person = self.db.get_person_from_handle(handle)
                person.add_parent_family_handle(family.handle)
                self.db.commit_person(person, trans)

    def siblings(self, handle):
        found = self.gramplet.get_siblings(self.db.get_person_from_handle(handle))
        return [
            (
                self.db.get_person_from_handle(sibling)
                .get_primary_name()
                .get_first_name(),
                other_parent.strip(", "),
            )
            for sibling, other_parent in found
        ]

    def test_full_siblings(self):
        child = self.person("C")
        self.family(
            self.person("F"),
            self.person("M"),
            self.person("A"),
            child,
            self.person("B"),
        )
        self.assertEqual(self.siblings(child), [("A", ""), ("B", "")])

    def test_half_siblings_of_both_sides(self):
        father, mother, child = self.person("F"), self.person("M"), self.person("C")
        self.family(father, self.person("W"), self.person("A"))
        self.family(father, mother, child, self.person("B"))
        self.family(None, mother, self.person("D"))
        self.assertEqual(
            self.siblings(child), [("B", ""), ("A", "W"), ("D", "Unknown")]
        )

    def test_children_of_stepfather_are_left_out(self):
        father, child = self.person("F"), self.person("C")
        self.family(father, self.person("W"), self.person("A"))
        self.family(father, self.person("M"), child, relation=ChildRefType.STEPCHILD)
        self.assertEqual(self.siblings(child), [])

    def test_stepchildren_of_father_are_left_out(self):
        father, child = self.person("F"), self.person("C")
        self.family(father, self.person("M"), child)
        self.family(
            father,
            self.person("W"),
            self.person("A"),
            relation=ChildRefType.STEPCHILD,
        )
        self.assertEqual(self.siblings(child), [])

    def test_no_siblings(self):
        child = self.person("C")
        self.assertEqual(self.siblings(child), [])
        self.family(self.person("F"), None, child)
        self.assertEqual(self.siblings(child), [])
        self.assertEqual(self.gramplet.get_siblings(None), [])

    def test_rows(self):
        child = self.person("C")
        father = self.person("F")
        self.family(father, self.person("M"), child, self.person("B"))
        self.family(father, self.person("W"), self.person("A"))
        self.gramplet.uistate = None
        self.gramplet.set_tooltip = lambda tip: None
        self.gramplet.get_active = lambda nav_type: child
        has_data = []
        self.gramplet.set_has_data = has_data.append
        self.addCleanup(self.gramplet.build_gui().destroy)
        self.gramplet.main()
        rows = [
            (row[1].strip(", "), row[6].strip(", "))
            for row in self.gramplet.model.model
        ]
        self.assertEqual(rows, [("B", ""), ("A", "W")])
        self.gramplet.update_has_data()
        self.assertEqual(has_data, [True, True])


if __name__ == "__main__":
    unittest.main()
