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
Unittest for the layout of the Descendant Genogram
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from collections.abc import Iterable
import unittest
from unittest.mock import MagicMock

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.lib import ChildRef, Family, Person
from descendantgenogram import (
    BOX_WIDTH,
    COUPLE_GAP,
    SIBLING_GAP,
    Box,
    Couple,
    DescendantGenogram,
    Union,
)


def box(gender: int = Person.MALE) -> Box:
    """return the box of a new person"""
    person = Person()
    person.set_gender(gender)
    return Box(person, [])


def couple(children: Iterable[Couple] = (), gender: int = Person.MALE) -> Couple:
    """return a descendant with one spouse"""
    return Couple(box(gender), [Union(box(1 - gender), children=children)])


# -------------------------------------------------------------------------
#
# DescendantGenogramTest
#
# -------------------------------------------------------------------------
class DescendantGenogramTest(unittest.TestCase):
    """Check the positions calculated by the layout"""

    def check_rows(self, root: Couple) -> None:
        """check that no boxes of a generation overlap"""
        rows: dict[int, list[float]] = {}
        for item, x, generation in root.walk():
            rows.setdefault(generation, []).extend(x + one.x for one in item.boxes)
        for row in rows.values():
            row.sort()
            for left, right in zip(row, row[1:]):
                self.assertGreaterEqual(right - left - BOX_WIDTH, SIBLING_GAP - 1e-6)

    def check_lines(self, root: Couple) -> None:
        """check that the lines to the children of different spouses do not cross"""
        for item, _x, _generation in root.walk():
            parents = [union for union in item.unions if union.children]
            for union in parents:
                anchors = [child.get_anchor() for child in union.children]
                start = min(anchors + [union.stem])
                stop = max(anchors + [union.stem])
                for other in parents:
                    if other is union:
                        continue
                    if other.level >= union.level:
                        # the line down to the other children passes this level
                        self.assertFalse(start <= other.stem <= stop)
                    if other.level <= union.level:
                        for child in other.children:
                            self.assertFalse(start <= child.get_anchor() <= stop)

    def test_husband_is_on_the_left(self) -> None:
        """
        the husband is on the left side of his wife
        """
        for gender in (Person.MALE, Person.FEMALE):
            item = couple(gender=gender)
            husband, wife = item.boxes
            if gender == Person.FEMALE:
                husband, wife = wife, husband
            self.assertEqual(husband.x, 0)
            self.assertEqual(wife.x, BOX_WIDTH + COUPLE_GAP)

    def test_couple_is_above_the_middle_of_the_children(self) -> None:
        """
        the lines from a couple start in the middle of the children
        """
        children = [Couple(box()), couple(), Couple(box())]
        root = couple(children)
        root.layout()
        middle = (children[0].get_anchor() + children[2].get_anchor()) / 2
        self.assertAlmostEqual(root.unions[0].stem, middle)
        self.check_rows(root)

    def test_several_spouses(self) -> None:
        """
        the spouses are in order, with the first one on the left side
        """
        spouses = [box(Person.FEMALE) for _number in range(3)]
        unions = [Union(spouse, children=[Couple(box())]) for spouse in spouses]
        root = Couple(box(), unions)
        root.layout()
        self.assertLess(spouses[0].x, root.box.x)
        self.assertLess(root.box.x, spouses[1].x)
        self.assertLess(spouses[1].x, spouses[2].x)
        # only the line to the last spouse has to avoid another box
        self.assertEqual([union.depth for union in unions], [0, 0, 1])
        # stems and children are in the same order
        stems = [union.stem for union in root.unions]
        anchors = [union.children[0].get_anchor() for union in root.unions]
        self.assertEqual(stems, sorted(stems))
        self.assertEqual(anchors, sorted(anchors))
        self.check_rows(root)

    def test_unknown_spouse(self) -> None:
        """the other parent of a child is shown, even if nothing is known"""
        parent = Person()
        family = Family()
        family.set_handle("family")
        report = MagicMock()
        report._ = str
        report.max_generations = 1
        report.shown_families = set()
        report.show_marriage = False
        report.database.get_family_from_handle.return_value = family
        report.get_box.side_effect = lambda person: Box(person, [])
        parent.set_handle("parent")
        parent.set_family_handle_list(["family"])

        for gender, setter, unknown in (
            (Person.MALE, family.set_father_handle, Person.FEMALE),
            (Person.FEMALE, family.set_mother_handle, Person.MALE),
        ):
            family.set_father_handle(None)
            family.set_mother_handle(None)
            family.set_child_ref_list([])
            setter("parent")
            parent.set_gender(gender)
            # a family without a spouse and children has nothing to show
            result = DescendantGenogram.get_couple(report, parent, 1)
            self.assertEqual(result.unions, [])

            family.set_child_ref_list([ChildRef()])
            result = DescendantGenogram.get_couple(report, parent, 1)
            spouse = result.unions[0].spouse
            self.assertEqual(spouse.lines, [("DG-name", "Unknown")])
            self.assertEqual(spouse.person.get_gender(), unknown)
            self.assertEqual(spouse.x < result.box.x, unknown == Person.MALE)

    def test_name_without_surname(self) -> None:
        """no separator is left when a part of the name is missing"""
        report = MagicMock()
        report._ = str
        for name, expected in (
            ("Garner, Anita", "Garner, Anita"),
            (", Anita", "Anita"),
            ("Garner,", "Garner"),
            (",", "Unknown"),
            ("", "Unknown"),
        ):
            report._name_display.display.return_value = name
            self.assertEqual(DescendantGenogram.get_name(report, Person()), expected)

    def test_unequal_families(self) -> None:
        """a small second family does not move the couple to the side"""

        def get_root(sizes: tuple[int, ...], big: int) -> Couple:
            """
            return a descendant with families of the given sizes
            """
            unions = []
            for number, size in enumerate(sizes):
                children = [couple([couple()]) for _number in range(size)]
                if number == big:
                    children[0] = couple([couple() for _number in range(12)])
                unions.append(Union(box(Person.FEMALE), children=children))
            return Couple(box(), unions)

        two = ((7, 1), (1, 7), (1, 1))
        three = ((1, 1, 1), (5, 1, 1), (1, 1, 5), (2, 6, 1))
        for sizes in two + three:
            for big in range(len(sizes)):
                with self.subTest(sizes=sizes, big=big):
                    child = get_root(sizes, big)
                    root = Couple(box(), [Union(box(), children=[child])])
                    root.layout()
                    self.check_rows(root)
                    self.check_lines(root)

        root = get_root((7, 1), 0)
        outline = root.layout()
        left = min(start for start, _stop in outline)
        right = max(stop for _start, stop in outline)
        self.assertAlmostEqual(root.box.x + BOX_WIDTH / 2, (left + right) / 2)

    def test_no_room_below_childless_siblings(self) -> None:
        """siblings without children stand next to a couple with a wide subtree"""
        wide = couple([Couple(box()) for _number in range(9)])
        before = [Couple(box()), couple()]
        after = [Couple(box()), couple(), Couple(box())]
        siblings = before + [wide] + after
        root = couple(siblings)
        root.layout()
        for left, right in zip(siblings, siblings[1:]):
            self.assertAlmostEqual(right.x - left.x - left.width, SIBLING_GAP)
        self.check_rows(root)

    def test_subtrees_do_not_overlap(self) -> None:
        """
        subtrees of different depth and width have room next to each other
        """
        wide = couple([couple([couple(), couple()]), couple()], Person.FEMALE)
        deep = couple([couple([couple([couple(), couple(), couple()])])])
        root = couple([couple(), wide, Couple(box()), deep, couple([couple()])])
        root.layout()
        self.check_rows(root)


if __name__ == "__main__":
    unittest.main()
