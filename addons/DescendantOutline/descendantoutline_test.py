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
Unittest for the tree drawn by the Descendant Outline
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.config import config
from gramps.gen.lib import Date, Event, EventType, Person
from gramps.gen.plug.docgen import IndexMark
from gramps.gen.utils.symbols import Symbols
from gramps.plugins.lib.libcairodoc import CairoDoc
from descendantoutline import Outline, OutlinePrintinfo, get_event_symbols

MARK = IndexMark("Person")

ROWS = [
    (1, True, "1. Root"),
    (1, False, "sp. First"),
    (2, True, "2. Ann"),
    (2, False, "sp. Bob"),
    (3, True, "3. Cid"),
    (1, False, "sp. Second"),
    (2, True, "2. Dan"),
    (3, True, "3. Eve"),
    (1, False, "sp. Third"),
]

TREE = """\
1. Root
|   sp. First
|-- 2. Ann
|   |   sp. Bob
|   `-- 3. Cid
|   sp. Second
`-- 2. Dan
    `-- 3. Eve
    sp. Third"""


# -------------------------------------------------------------------------
#
# DescendantTreeTest
#
# -------------------------------------------------------------------------
class DescendantTreeTest(unittest.TestCase):
    """Check the lines connecting the generations"""

    def write_tree(self, rows: list[tuple[int, bool, str]], doc: MagicMock) -> None:
        """write the rows to a mock document"""
        outline = Outline()
        for level, is_descendant, text in rows:
            if is_descendant:
                number, text = text.split(" ", 1)
                outline.start_paragraph("DR-Level%d" % level, number)
            else:
                outline.start_paragraph("DR-Spouse%d" % level)
            outline.write_text(text, MARK)
            outline.end_paragraph()
        outline.write(doc)

    def get_plain_text(
        self, rows: list[tuple[int, bool, str]], plain_length: int = 72
    ) -> str:
        """return the text written to a plain text document"""
        doc = MagicMock(_cpl=plain_length)
        self.write_tree(rows, doc)
        doc.write_text.assert_not_called()
        return str(doc.write_styled_note.call_args[0][0])

    def test_several_families(self) -> None:
        """
        The lines connect the children of all the families.
        """
        self.assertEqual(self.get_plain_text(ROWS), TREE)

    def test_wrapped_lines_keep_the_connection(self) -> None:
        """
        The lines go on next to the wrapped text.
        """
        rows = [
            (1, True, "1. Root"),
            (2, True, "2. aaaaaaaaaa bbbbbbbbbb 1839-03-02"),
            (3, True, "3. Cid"),
            (2, True, "2. aaaaaaaaaa bbbbbbbbbb cccccccccc"),
        ]
        self.assertEqual(
            self.get_plain_text(rows, 32),
            "1. Root\n"
            "|-- 2. aaaaaaaaaa bbbbbbbbbb\n"
            "|   |   1839-03-02\n"
            "|   `-- 3. Cid\n"
            "`-- 2. aaaaaaaaaa bbbbbbbbbb\n"
            "        cccccccccc",
        )

    def test_pages(self) -> None:
        """each line is a paragraph, so that the people are in the index"""
        doc = MagicMock(spec=CairoDoc)
        self.write_tree(ROWS, doc)
        doc.write_styled_note.assert_not_called()
        calls = [call[0] for call in doc.write_text.call_args_list]
        self.assertEqual("\n".join(text for text, _mark in calls), TREE)
        self.assertEqual({mark for _text, mark in calls}, {MARK})

    def test_event_symbols(self) -> None:
        """only birth, marriage and death have a symbol"""

        def event(event_type: int, year: int) -> Event:
            """
            return an event of a year
            """
            result = Event()
            result.set_type(event_type)
            date = Date()
            date.set_yr_mon_day(year, 0, 0)
            result.set_date_object(date)
            return result

        def dump(usesymbols: bool, birth_type: int) -> str:
            """
            return the text of a person and a marriage
            """
            doc = MagicMock()
            info = OutlinePrintinfo(
                doc, None, None, 1, 1, 1, 1, None, glocale, False, -1
            )
            if usesymbols:
                info.event_symbols = get_event_symbols()
            module = "descendantoutline."
            with (
                patch(module + "get_birth_or_fallback") as birth,
                patch(module + "get_death_or_fallback") as death,
                patch(module + "get_marriage_or_fallback") as marriage,
                patch(module + "get_divorce_or_fallback", return_value=None),
            ):
                birth.return_value = event(birth_type, 1850)
                death.return_value = event(EventType.DEATH, 1900)
                marriage.return_value = event(EventType.MARRIAGE, 1875)
                info.dump_string(Person(), MagicMock())
            return doc.write_text.call_args[0][0]

        self.addCleanup(config.set, "utf8.in-use", config.get("utf8.in-use"))
        self.addCleanup(
            config.set, "utf8.death-symbol", config.get("utf8.death-symbol")
        )
        config.set("utf8.death-symbol", Symbols.DEATH_SYMBOL_ORTHODOX_CROSS)

        config.set("utf8.in-use", False)
        cross = config.get("utf8.dead-symbol")
        self.assertEqual(
            dump(True, EventType.BIRTH), " (* 1850, %s 1900), \u26ad 1875" % cross
        )
        self.assertNotIn("*", dump(True, EventType.BAPTISM))
        self.assertNotIn(cross, dump(False, EventType.BIRTH))

        config.set("utf8.in-use", True)
        self.assertEqual(
            dump(True, EventType.BIRTH), " (* 1850, \u2626 1900), \u26ad 1875"
        )


if __name__ == "__main__":
    unittest.main()
