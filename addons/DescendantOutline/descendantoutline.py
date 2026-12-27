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
Reports/Text Reports/Descendant Outline.

The Descendant Report with lines of characters connecting the generations.
"""

# ------------------------------------------------------------------------
#
# Standard Python modules
#
# ------------------------------------------------------------------------
import textwrap
from typing import Any

# ------------------------------------------------------------------------
#
# Gramps modules
#
# ------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db.base import DbReadBase
from gramps.gen.display.place import displayer as _pd
from gramps.gen.lib import (
    Event,
    EventType,
    Family,
    Person,
    StyledText,
    StyledTextTag,
    StyledTextTagType,
)
from gramps.gen.plug.docgen import FONT_MONOSPACE, IndexMark, StyleSheet
from gramps.gen.plug.menu import BooleanOption, Menu
from gramps.gen.plug.report import MenuReportOptions
from gramps.gen.user import User
from gramps.gen.utils.db import (
    get_birth_or_fallback,
    get_death_or_fallback,
    get_divorce_or_fallback,
    get_marriage_or_fallback,
)
from gramps.gen.utils.symbols import Symbols
from gramps.plugins.lib.libcairodoc import CairoDoc
from gramps.plugins.textreport.descendreport import (
    DescendantOptions,
    DescendantReport,
    Printinfo,
)

_ = glocale.translation.sgettext

# ------------------------------------------------------------------------
#
# Constants
#
# ------------------------------------------------------------------------
LINE_LENGTH = 72  # characters fitting on a portrait page with the default style
MIN_TEXT_LENGTH = 20  # keep some room for the text of very deep generations


def get_event_symbols() -> dict[int, str]:
    """
    Return the genealogical symbols of birth, marriage and death in a dictionary
    with the event types as keys. The one for death is the same as in the views.
    """
    symbols = Symbols()
    if config.get("utf8.in-use"):
        death = symbols.get_death_symbol_for_char(config.get("utf8.death-symbol"))
    else:
        death = symbols.get_death_symbol_fallback(symbols.DEATH_SYMBOL_LATIN_CROSS)
    return {
        EventType.BIRTH: symbols.get_symbol_for_string(symbols.SYMBOL_BIRTH),
        EventType.MARRIAGE: symbols.get_symbol_for_string(symbols.SYMBOL_MARRIAGE),
        EventType.DEATH: death,
    }


# ------------------------------------------------------------------------
#
# Outline
#
# ------------------------------------------------------------------------
class Outline:
    """
    Takes the place of the document while the people are printed.

    The paragraphs are collected in rows first, because the lines connecting the
    generations depend on the rows that follow.
    """

    def __init__(self) -> None:
        """
        Create an empty outline.
        """
        self.rows: list[list] = []  # [style name, text, mark]

    def start_paragraph(self, style_name: str, leader: str | None = None) -> None:
        """start a new row"""
        self.rows.append([style_name, leader + " " if leader else "", None])

    def write_text(self, text: str, mark: IndexMark | None = None) -> None:
        """add text to the last row"""
        self.rows[-1][1] += text
        self.rows[-1][2] = self.rows[-1][2] or mark

    def end_paragraph(self) -> None:
        """nothing to do, the next row starts with a new paragraph"""

    def __get_prefixes(self) -> list[tuple[str, str]]:
        """
        Return the connecting lines of each row as a list of tuples: the prefix
        of the first line and the prefix of the continuation lines.
        """
        prefixes = []
        # Going backwards, the levels at which another sibling follows
        following: set[int] = set()

        def bars(count: int) -> str:
            """the vertical lines below the ancestors of the first levels"""
            return "".join(
                "|   " if level + 1 in following else "    "
                for level in range(1, count + 1)
            )

        for style_name, _text, _mark in reversed(self.rows):
            if style_name.startswith("DR-Level"):
                level = int(style_name.removeprefix("DR-Level"))
                first = ""
                if level > 1:
                    first = bars(level - 2)
                    first += "|-- " if level in following else "`-- "
                prefixes.append((first, bars(level)))
                following = {num for num in following if num < level} | {level}
            else:
                level = int(style_name.removeprefix("DR-Spouse"))
                prefixes.append((bars(level), bars(level) + "  "))
        prefixes.reverse()
        return prefixes

    def get_lines(self, line_length: int) -> list[tuple[str, str, IndexMark | None]]:
        """return the wrapped lines as (style name, text, mark) tuples"""
        result = []
        for row, (first, rest) in zip(self.rows, self.__get_prefixes()):
            style_name, text, mark = row
            length = max(line_length - max(len(first), len(rest)), MIN_TEXT_LENGTH)
            for line in textwrap.wrap(text, length, break_on_hyphens=False):
                result.append((style_name, first + line, mark))
                first = rest
                mark = None
        return result

    def write(self, doc: Any) -> None:
        """write the rows with lines connecting the generations"""
        if isinstance(doc, CairoDoc):
            for style_name, line, mark in self.get_lines(LINE_LENGTH):
                doc.start_paragraph(style_name)
                doc.write_text(line, mark)
                doc.end_paragraph()
            return

        # The other formats separate paragraphs, collapse spaces or ignore the
        # font of the style. Only preformatted text keeps the lines connected.
        # A plain text document has its own line length.
        lines = self.get_lines(getattr(doc, "_cpl", LINE_LENGTH))
        text = "\n".join(line for _style_name, line, _mark in lines)
        # LaTeX only knows the general name, HTML and ODF need the one of a font
        tags = [
            StyledTextTag(StyledTextTagType.FONTFACE, face, [(0, len(text))])
            for face in ("Courier New", "Monospace")
        ]
        doc.write_styled_note(StyledText(text, tags), 1, "DR-Level1")


# ------------------------------------------------------------------------
#
# OutlinePrintinfo
#
# ------------------------------------------------------------------------
class OutlinePrintinfo(Printinfo):
    """Prints the events with symbols"""

    event_symbols: dict[int, str] = {}

    def get_event_text(self, event: Event | None) -> str:
        """return the symbol, the date and the place of an event"""
        if not event:
            return ""
        # events without a symbol, like a baptism, keep their abbreviation
        text = self.event_symbols.get(
            event.type.value, event.type.get_abbreviation(self._)
        )
        text += " " + self._get_date(event.get_date_object())
        if event.get_place_handle():
            text += " - " + _pd.display_event(self.database, event, self.pformat)
        return text

    def dump_string(self, person: Person, family: Family | None = None) -> None:
        """generate a descriptive string for a person"""
        string = ""
        if self.showlifespan:
            events = (
                self.get_event_text(get_birth_or_fallback(self.database, person)),
                self.get_event_text(get_death_or_fallback(self.database, person)),
            )
            string = self._(", ").join(filter(None, events))  # Arabic OK
            if string:
                string = " (" + string + ")"

        for show, get_event in (
            (self.showmarriage, get_marriage_or_fallback),
            (self.showdivorce, get_divorce_or_fallback),
        ):
            if family and show:
                text = self.get_event_text(get_event(self.database, family))
                if text:
                    string += self._(", ") + text  # Arabic OK

        if family and self.want_ids:
            string += " (%s)" % family.get_gramps_id()

        self.doc.write_text(string)


# ------------------------------------------------------------------------
#
# DescendantOutline
#
# ------------------------------------------------------------------------
class DescendantOutline(DescendantReport):
    """Descendant Outline"""

    def __init__(
        self, database: DbReadBase, options: MenuReportOptions, user: User
    ) -> None:
        """
        Create the object that produces the report. The arguments are the same as
        those of the Descendant Report.
        """
        DescendantReport.__init__(self, database, options, user)
        self.outline = Outline()
        info = self.obj_print
        self.obj_print = OutlinePrintinfo(
            self.outline,
            self.database,
            info.numbering,
            info.showgender,
            info.showmarriage,
            info.showdivorce,
            info.showlifespan,
            self._name_display,
            self._locale,
            self.want_ids,
            info.pformat,
        )
        if options.menu.get_option_by_name("usesymbols").get_value():
            self.obj_print.event_symbols = get_event_symbols()

    def write_report(self) -> None:
        """write the title and the outline"""
        DescendantReport.write_report(self)
        self.outline.write(self.doc)


# ------------------------------------------------------------------------
#
# DescendantOutlineOptions
#
# ------------------------------------------------------------------------
class DescendantOutlineOptions(DescendantOptions):
    """
    Defines options and provides handling interface.
    """

    def add_menu_options(self, menu: Menu) -> None:
        """Add the options of the report to the menu."""
        DescendantOptions.add_menu_options(self, menu)
        usesymbols = BooleanOption(_("Show symbols for events"), False)
        usesymbols.set_help(
            _("Show genealogical symbols for birth, marriage and death events.")
        )
        menu.add_option(_("Report Options"), "usesymbols", usesymbols)

    def make_default_style(self, default_style: StyleSheet) -> None:
        """Make the default output style for the Descendant Outline."""
        DescendantOptions.make_default_style(self, default_style)
        for level in range(1, 33):
            for name in ("DR-Level%d" % level, "DR-Spouse%d" % level):
                style = default_style.get_paragraph_style(name)
                font = style.get_font()
                font.set_type_face(FONT_MONOSPACE)
                style.set_font(font)
                # the characters do the indentation, without gaps in the lines
                style.set_first_indent(0)
                style.set_left_margin(0)
                style.set_top_margin(0)
                style.set_bottom_margin(0)
                default_style.add_paragraph_style(name, style)
