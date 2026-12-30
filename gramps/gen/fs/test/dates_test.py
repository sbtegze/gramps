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

"""Unittest for the FamilySearch date conversion"""

# ------------------------
# Python modules
# ------------------------
import unittest

# ------------------------
# Gramps modules
# ------------------------
from gramps.gen.fs.utils import gramps_date_to_formal
from gramps.gen.lib import Date


# ------------------------------------------------------------
#
# FormalDateTest
#
# ------------------------------------------------------------
class FormalDateTest(unittest.TestCase):
    """
    Tests for writing Gramps dates as formal dates.
    """

    def check(self, modifier: int, value: tuple, expected: str) -> None:
        """
        Check the formal date of a Gramps date.

        :param modifier: The date modifier.
        :type modifier: int
        :param value: The date value.
        :type value: tuple
        :param expected: The expected formal date.
        :type expected: str
        """
        date = Date()
        date.set(modifier=modifier, value=value)
        self.assertEqual(gramps_date_to_formal(date), expected)

    def test_regular(self) -> None:
        """
        A regular date has no separator.
        """
        self.check(Date.MOD_NONE, (4, 5, 1980, False), "+1980-05-04")

    def test_compound(self) -> None:
        """
        Both dates of ranges and spans are kept.
        """
        value = (1, 1, 1900, False, 4, 5, 1980, False)
        for modifier in (Date.MOD_RANGE, Date.MOD_SPAN):
            with self.subTest(modifier=modifier):
                self.check(modifier, value, "+1900-01-01/+1980-05-04")

    def test_open_ended(self) -> None:
        """
        Dates without a start or a stop are open ended.
        """
        for modifier, expected in (
            (Date.MOD_AFTER, "+1980/"),
            (Date.MOD_FROM, "+1980/"),
            (Date.MOD_BEFORE, "/+1980"),
            (Date.MOD_TO, "/+1980"),
        ):
            with self.subTest(modifier=modifier):
                self.check(modifier, (0, 0, 1980, False), expected)


if __name__ == "__main__":
    unittest.main()
