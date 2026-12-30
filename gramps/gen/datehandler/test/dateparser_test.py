# -*- coding: utf-8 -*-
#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2013       Vassilii Khachaturov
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

"""
Deeper testing of some DateParser internals.
"""

import unittest

from ...utils.grampslocale import GrampsLocale
from ...lib.date import Date


class DateParserTest(unittest.TestCase):
    def setUp(self):
        from .._dateparser import DateParser

        self.parser = DateParser()
        self.parser_RU = GrampsLocale(lang="ru").date_parser

    def assert_map_key_val(self, m, k, v):
        try:
            self.assertEqual(m[k], v)
        except KeyError:
            self.assertTrue(False, list(m.items()))

    def test_month_to_int_jan_is_1(self):
        self.assert_map_key_val(self.parser.month_to_int, "jan", 1)

    def test_prefix_table_for_RU_built(self):
        self.assertIn("ru_RU", self.parser._langs)

    def test_month_to_int_septem_RU_is_9(self):
        self.assert_map_key_val(self.parser.month_to_int, "сентяб", 9)

    def test_hebrew_to_int_av_is_12(self):
        self.assert_map_key_val(self.parser.hebrew_to_int, "av", 12)
        self.assert_map_key_val(self.parser.hebrew_to_int, "ав", 12)  # RU

    def test_french_to_int_thermidor_is_11(self):
        self.assert_map_key_val(self.parser.french_to_int, "thermidor", 11)
        self.assert_map_key_val(self.parser.french_to_int, "термидор", 11)  # RU

    def test_islamic_to_int_ramadan_is_9(self):
        self.assert_map_key_val(self.parser.islamic_to_int, "ramadan", 9)
        self.assert_map_key_val(self.parser.islamic_to_int, "рамадан", 9)  # RU

    def test_persian_to_int_tir_is_4(self):
        self.assert_map_key_val(self.parser.persian_to_int, "tir", 4)
        self.assert_map_key_val(self.parser.persian_to_int, "тир", 4)  # RU

    def test_calendar_to_int_gregorian(self):
        self.assert_map_key_val(
            self.parser.calendar_to_int, "gregorian", Date.CAL_GREGORIAN
        )
        self.assert_map_key_val(self.parser.calendar_to_int, "g", Date.CAL_GREGORIAN)
        self.assert_map_key_val(
            self.parser.calendar_to_int, "григорианский", Date.CAL_GREGORIAN
        )
        self.assert_map_key_val(self.parser.calendar_to_int, "г", Date.CAL_GREGORIAN)

    def test_calendar_to_int_julian(self):
        self.assert_map_key_val(self.parser.calendar_to_int, "julian", Date.CAL_JULIAN)
        self.assert_map_key_val(self.parser.calendar_to_int, "j", Date.CAL_JULIAN)
        self.assert_map_key_val(
            self.parser.calendar_to_int, "юлианский", Date.CAL_JULIAN
        )
        self.assert_map_key_val(self.parser.calendar_to_int, "ю", Date.CAL_JULIAN)

    def test_quarter_1(self):
        date = self.parser.parse("q1 1900")
        self.assertTrue(date.is_equal(self.parser.parse("Q1 1900")))
        self.assertEqual(date.get_ymd(), (1900, 1, 1))
        self.assertEqual(date.get_stop_ymd(), (1900, 3, 31))
        self.assertEqual(date.get_modifier(), Date.MOD_RANGE)

    def test_quarter_2(self):
        date = self.parser.parse("q2 1900")
        self.assertTrue(date.is_equal(self.parser.parse("Q2 1900")))
        self.assertEqual(date.get_ymd(), (1900, 4, 1))
        self.assertEqual(date.get_stop_ymd(), (1900, 6, 30))
        self.assertEqual(date.get_modifier(), Date.MOD_RANGE)

    def test_quarter_3(self):
        date = self.parser.parse("q3 1900")
        self.assertTrue(date.is_equal(self.parser.parse("Q3 1900")))
        self.assertEqual(date.get_ymd(), (1900, 7, 1))
        self.assertEqual(date.get_stop_ymd(), (1900, 9, 30))
        self.assertEqual(date.get_modifier(), Date.MOD_RANGE)

    def test_quarter_4(self):
        date = self.parser.parse("q4 1900")
        self.assertTrue(date.is_equal(self.parser.parse("Q4 1900")))
        self.assertEqual(date.get_ymd(), (1900, 10, 1))
        self.assertEqual(date.get_stop_ymd(), (1900, 12, 31))
        self.assertEqual(date.get_modifier(), Date.MOD_RANGE)

    def test_quarter_quality_calendar(self):
        date = self.parser.parse("calc q1 1900 (julian)")
        self.assertEqual(date.get_quality(), Date.QUAL_CALCULATED)
        self.assertEqual(date.get_calendar(), Date.CAL_JULIAN)


class Test_generate_variants(unittest.TestCase):
    def setUp(self):
        from .. import _datestrings
        from .._dateparser import _generate_variants

        self.ds = ds = _datestrings.DateStrings(GrampsLocale(languages=("ru")))
        self.month_variants = list(
            _generate_variants(
                zip(ds.long_months, ds.short_months, ds.swedish_SV, ds.alt_long_months)
            )
        )

    def testVariantsSameLengthAsLongMonths(self):
        self.assertEqual(len(self.ds.long_months), len(self.month_variants))

    def testRussianHasDifferentVariantsForEachMonth(self):
        for i in range(1, 13):
            mvi = self.month_variants[i]
            self.assertTrue(len(mvi) > 1, msg=mvi)

    def testNoEmptyStringInVariants(self):
        for i in range(1, 13):
            mvi = self.month_variants[i]
            self.assertNotIn("", mvi)

    def testLongMonthsAppearInVariants(self):
        for i in range(1, 13):
            lmi = self.ds.long_months[i]
            mvi = self.month_variants[i]
            self.assertIn("{}".format(lmi), mvi)

    def testShortMonthsAppearInVariants(self):
        for i in range(1, 13):
            smi = self.ds.short_months[i]
            mvi = self.month_variants[i]
            self.assertIn("{}".format(smi), mvi)

    def testLongMonthVariantsUnique(self):
        for i in range(1, 13):
            mvi = self.month_variants[i]
            self.assertEqual(len(mvi), len(set(mvi)), msg=mvi)

    def testRuMayVariantsContainSvMaj(self):
        v = self.month_variants[5]
        self.assertIn("Maj", v)


# ------------------------------------------------------------
#
# DotRangeTest
#
# ------------------------------------------------------------
class DotRangeTest(unittest.TestCase):
    """
    Test the language independent ".." notation of date ranges.
    """

    def setUp(self) -> None:
        """
        Create English, Hungarian and German parsers.
        """
        self.parsers = [
            GrampsLocale(lang=lang).date_parser for lang in ("en", "hu", "de")
        ]

    def check(
        self,
        text: str,
        modifier: int,
        start: tuple[int, int, int],
        stop: tuple[int, int, int] = (0, 0, 0),
    ) -> None:
        """
        Check the result of parsing the text with each parser.

        :param text: The text to parse.
        :type text: str
        :param modifier: The expected date modifier.
        :type modifier: int
        :param start: The expected year, month and day of the start date.
        :type start: tuple[int, int, int]
        :param stop: The expected year, month and day of the stop date.
        :type stop: tuple[int, int, int]
        """
        for parser in self.parsers:
            with self.subTest(text=text, parser=type(parser).__name__):
                date = parser.parse(text)
                self.assertEqual(date.get_modifier(), modifier)
                self.assertEqual(date.get_ymd(), start)
                self.assertEqual(date.get_stop_ymd(), stop)

    def test_closed(self) -> None:
        """
        Two dates give a range.
        """
        for text in (
            "1900-01-01..1980-05-04",
            "1900-01-01 .. 1980-05-04",
            "19000101..19800504",
        ):
            self.check(text, Date.MOD_RANGE, (1900, 1, 1), (1980, 5, 4))

    def test_years(self) -> None:
        """
        Incomplete dates are accepted.
        """
        self.check("1900..1980-05", Date.MOD_RANGE, (1900, 0, 0), (1980, 5, 0))

    def test_open_end(self) -> None:
        """
        A missing stop date gives an "after" date.
        """
        self.check("1900-01-01..", Date.MOD_AFTER, (1900, 1, 1))
        self.check("19000101..", Date.MOD_AFTER, (1900, 1, 1))

    def test_open_start(self) -> None:
        """
        A missing start date gives a "before" date.
        """
        self.check("..1980-05-04", Date.MOD_BEFORE, (1980, 5, 4))
        self.check("..19800504", Date.MOD_BEFORE, (1980, 5, 4))

    def test_trailing_period(self) -> None:
        """
        The period closing a Hungarian date is not part of the separator.
        """
        date = GrampsLocale(lang="hu").date_parser.parse("1900. 01. 01...1980. 05. 04.")
        self.assertEqual(date.get_modifier(), Date.MOD_RANGE)
        self.assertEqual(date.get_ymd(), (1900, 1, 1))
        self.assertEqual(date.get_stop_ymd(), (1980, 5, 4))

    def test_quality_calendar_and_bce(self) -> None:
        """
        Quality, calendar and era are kept.
        """
        parser = self.parsers[0]
        date = parser.parse("est 1700..1710 (julian)")
        self.assertEqual(date.get_modifier(), Date.MOD_RANGE)
        self.assertEqual(date.get_quality(), Date.QUAL_ESTIMATED)
        self.assertEqual(date.get_calendar(), Date.CAL_JULIAN)
        date = parser.parse("50 BCE..20")
        self.assertEqual(date.get_ymd(), (-50, 0, 0))
        self.assertEqual(date.get_stop_ymd(), (20, 0, 0))

    def test_hungarian_display(self) -> None:
        """
        The Hungarian text uses the modifiers, and gives the same date again.
        """
        locale = GrampsLocale(lang="hu")
        for text, expected in (
            ("1980..", "1980 után"),
            ("..1980", "1980 előtt"),
            ("1980..1990", "1980 és 1990 között"),
        ):
            with self.subTest(text=text):
                date = locale.date_parser.parse(text)
                shown = locale.date_displayer.display(date)
                self.assertEqual(shown, expected)
                self.assertTrue(locale.date_parser.parse(shown).is_equal(date))

    def test_invalid(self) -> None:
        """
        Text that is not a valid range stays text.
        """
        for text in (
            "..",
            "...",
            "foo..1980",
            "1900..foo",
            "1900-13-01..",
            "1900..1950..1980",
        ):
            self.check(text, Date.MOD_TEXTONLY, (0, 0, 0))

    def test_compact_date_without_validity_check(self) -> None:
        """
        A compact date is accepted in calendars that have no validity check.
        """
        date = self.parsers[0].parse("57000101.. (hebrew)")
        self.assertEqual(date.get_modifier(), Date.MOD_AFTER)
        self.assertEqual(date.get_calendar(), Date.CAL_HEBREW)


if __name__ == "__main__":
    unittest.main()
