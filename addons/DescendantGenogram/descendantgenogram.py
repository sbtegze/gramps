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
Reports/Graphical Reports/Descendant Genogram.
"""

# ------------------------------------------------------------------------
#
# Standard Python modules
#
# ------------------------------------------------------------------------
from __future__ import annotations

from collections.abc import Iterable, Iterator
from math import cos, pi, sin

# ------------------------------------------------------------------------
#
# Gramps modules
#
# ------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db.base import DbReadBase
from gramps.gen.display.name import displayer as _nd
from gramps.gen.errors import ReportError
from gramps.gen.lib import Event, EventType, Person
from gramps.gen.plug.docgen import (
    FONT_SANS_SERIF,
    INDEX_TYPE_TOC,
    PARA_ALIGN_CENTER,
    FontStyle,
    GraphicsStyle,
    IndexMark,
    ParagraphStyle,
    StyleSheet,
)
from gramps.gen.plug.menu import BooleanOption, Menu, NumberOption, PersonOption
from gramps.gen.plug.report import MenuReportOptions, Report, stdoptions, utils
from gramps.gen.proxy import CacheProxyDb
from gramps.gen.user import User
from gramps.gen.utils.db import (
    get_birth_or_fallback,
    get_death_or_fallback,
    get_marriage_or_fallback,
)
from gramps.gen.utils.symbols import Symbols

_ = glocale.translation.sgettext

# ------------------------------------------------------------------------
#
# Constants, all sizes are in cm
#
# ------------------------------------------------------------------------
BOX_WIDTH = 3.6
PADDING = 0.15  # between the border and the text of a box
LINE_HEIGHT = 1.3  # relative to the font size
COUPLE_GAP = 0.8  # shortest line between spouses
MARRIAGE_WIDTH = 2.0  # longest line of the marriage text
SIBLING_GAP = 0.5
FAMILY_GAP = COUPLE_GAP  # between the children of different spouses
GENERATION_GAP = 1.4
LINE_STEP = 0.25  # between parallel lines
CORNER = 0.35  # radius of the rounded corners
EDGE = 0.05  # keeps the borders at the sides of the tree on the page
MAX_PAGE_SIZE = 500.0  # a PDF page can not be larger than 508 cm
COMMAS = " ,\N{ARABIC COMMA}"
MORE = "\N{HORIZONTAL ELLIPSIS}"  # there are children that are not shown here


# ------------------------------------------------------------------------
#
# Layout
#
# ------------------------------------------------------------------------
class Box:
    """A person in the chart"""

    def __init__(
        self,
        person: Person,
        lines: list[tuple[str, str]],
        mark: IndexMark | None = None,
    ) -> None:
        """
        Create the box of a person with the lines of its text.
        """
        self.person = person
        self.lines = lines  # (draw style, text) tuples
        self.mark = mark
        self.x = 0.0  # left side, relative to the couple


# -------------------------------------------------------------------------
#
# Union
#
# -------------------------------------------------------------------------
class Union:
    """A family of a descendant"""

    def __init__(
        self,
        spouse: Box,
        marriage: Iterable[str] = (),
        children: Iterable[Couple] = (),
        more: bool = False,
    ) -> None:
        """
        Create the family with a spouse, it is placed by the Couple.
        """
        self.spouse = spouse  # Box
        self.marriage = list(marriage)  # lines of the marriage text
        self.children = list(children)  # Couple objects
        self.more = more  # has children that are not shown here
        self.gap = COUPLE_GAP  # length of the line between the spouses
        self.stem = 0.0  # where the children descend from, relative to the couple
        self.depth = 0  # >0: the line runs below the boxes of other spouses
        self.level = 0  # of the line above the children, 0 is the highest one


# -------------------------------------------------------------------------
#
# Couple
#
# -------------------------------------------------------------------------
class Couple:
    """
    A descendant with all the spouses, the root of a subtree.

    The first spouse of several ones stands on the left side, the others on the
    right side. A single couple has the husband on the left side.
    """

    def __init__(self, box: Box, unions: Iterable[Union] = ()) -> None:
        """
        Place the spouses next to the descendant.
        """
        self.box = box
        self.x = 0.0  # left side, relative to the parents and later absolute
        self.boxes = [box]
        left = []
        right = list(unions)
        if len(right) > 1 or (right and box.person.get_gender() == Person.FEMALE):
            left.append(right.pop(0))

        pos = 0.0
        for union in left:
            self.boxes.append(union.spouse)
            union.stem = BOX_WIDTH + union.gap / 2
            pos = BOX_WIDTH + union.gap
        box.x = pos
        for depth, union in enumerate(right):
            union.depth = depth
            union.stem = pos + BOX_WIDTH + union.gap / 2
            pos += BOX_WIDTH + union.gap
            union.spouse.x = pos
            self.boxes.append(union.spouse)
        self.width = pos + BOX_WIDTH
        # in the order of the stems, the lines of the children do not cross then
        self.unions = left + right

    def get_anchor(self) -> float:
        """where the line of the parents arrives, relative to the parents"""
        return self.x + self.box.x + BOX_WIDTH / 2

    def layout(self) -> list[tuple[float, float]]:
        """
        Place the subtrees of the children next to each other as close as
        possible, and the couple above the middle of the whole subtree.

        Return the outline of the subtree relative to the couple as a list of
        (left, right) tuples: one for the boxes and one for the lines below them
        in each generation. Nothing is reserved below a couple without lines.
        """
        outline: list[tuple[float, float]] = []
        parents = [union for union in self.unions if union.children]
        for union in parents:
            gap = FAMILY_GAP
            for child in union.children:
                child_outline = child.layout()
                child.x = max(
                    (
                        done[1] + gap - new[0]
                        for done, new in zip(outline, child_outline)
                    ),
                    default=0.0,
                )
                gap = SIBLING_GAP
                for level, (start, stop) in enumerate(child_outline):
                    start += child.x
                    stop += child.x
                    if level < len(outline):
                        start = min(start, outline[level][0])
                        stop = max(stop, outline[level][1])
                        outline[level] = (start, stop)
                    else:
                        outline.append((start, stop))

        # make everything relative to this couple
        shift = 0.0
        if parents:
            middle = min(start for start, _stop in outline) / 2
            middle += max(stop for _start, stop in outline) / 2
            # but do not leave the area above the children
            middle = max(middle, parents[0].children[0].get_anchor())
            middle = min(middle, parents[-1].children[-1].get_anchor())
            shift = middle - sum(union.stem for union in parents) / len(parents)
        ends = []
        for union in self.unions:
            if union.children or union.more:
                ends.append(union.stem)
            if union.depth:
                ends += [self.box.x, union.spouse.x + BOX_WIDTH]
        for union in parents:
            for child in union.children:
                child.x -= shift
                ends.append(child.get_anchor())
        self.__set_levels(parents)
        outline = [(start - shift, stop - shift) for start, stop in outline]
        lines = [(min(ends), max(ends))] if ends else []
        return [(0.0, self.width)] + lines + outline

    @staticmethod
    def __set_levels(unions: list[Union]) -> None:
        """
        Choose the heights of the lines above the children, so that the lines of
        different spouses do not cross: the farther the children are on one side
        of the couple, the higher their line is.
        """
        for number, union in enumerate(unions):
            if union.children[0].get_anchor() > union.stem:
                union.level = len(unions) - 1 - number
            elif union.children[-1].get_anchor() < union.stem:
                union.level = number
            else:
                union.level = len(unions) - 1

    def walk(
        self, x: float = 0.0, generation: int = 0
    ) -> Iterator[tuple[Couple, float, int]]:
        """yield the absolute position and the generation of all the couples"""
        x += self.x
        yield self, x, generation
        for union in self.unions:
            for child in union.children:
                yield from child.walk(x, generation + 1)


# ------------------------------------------------------------------------
#
# DescendantGenogram
#
# ------------------------------------------------------------------------
class DescendantGenogram(Report):
    """Descendant Genogram"""

    def __init__(
        self, database: DbReadBase, options: MenuReportOptions, user: User
    ) -> None:
        """
        Create the DescendantGenogram object that produces the report.

        The arguments are:

        database        - the Gramps database instance
        options         - instance of the Options class for this report
        user            - a gen.user.User() instance
        """
        Report.__init__(self, database, options, user)

        menu = options.menu
        self.set_locale(menu.get_option_by_name("trans").get_value())
        stdoptions.run_date_format_option(self, menu)
        stdoptions.run_private_data_option(self, menu)
        stdoptions.run_living_people_option(self, menu, self._locale)
        self.database = CacheProxyDb(self.database)
        stdoptions.run_name_format_option(self, menu)

        self.max_generations = menu.get_option_by_name("maxgen").get_value()
        self.show_marriage = menu.get_option_by_name("marrs").get_value()

        pid = menu.get_option_by_name("pid").get_value()
        person = self.database.get_person_from_gramps_id(pid)
        if person is None:
            raise ReportError(_("Person %s is not in the Database") % pid)

        # feature request 2356: avoid genitive form
        self.title = self._("Descendants of %s") % self.get_name(person)
        self.symbols = self.get_event_symbols()

        style_sheet = self.doc.get_style_sheet()
        self.fonts = {}
        self.line_heights = {}
        for style_name in ("DG-title", "DG-name", "DG-text"):
            para_name = style_sheet.get_draw_style(style_name).get_paragraph_style()
            font = style_sheet.get_paragraph_style(para_name).get_font()
            self.fonts[style_name] = font
            self.line_heights[style_name] = utils.pt2cm(font.get_size()) * LINE_HEIGHT

        self.shown_families: set[str] = set()
        self.root = self.get_couple(person, 1)

        self.scale = 1.0
        self.__place_everything()
        self.__fit_page(menu.get_option_by_name("resize_page").get_value())

    # --------------------------------------------------------------------
    #
    # Collect the people
    #
    # --------------------------------------------------------------------
    def get_text_width(self, style_name: str, text: str) -> float:
        """return the width of a text line"""
        return utils.pt2cm(self.doc.string_width(self.fonts[style_name], text))

    def wrap(self, style_name: str, text: str, width: float) -> list[str]:
        """split the text into lines of the given width"""
        lines: list[str] = []
        for word in text.split():
            line = lines[-1] + " " + word if lines else word
            if lines and self.get_text_width(style_name, line) <= width:
                lines[-1] = line
            else:
                lines.append(word)
        return lines

    def get_name(self, person: Person) -> str:
        """return the name without the separator of a missing surname or given name"""
        name = self._name_display.display(person).strip(COMMAS)
        return name or self._("Unknown")

    @staticmethod
    def get_event_symbols() -> dict[int, str]:
        """return the symbols of the events, the one for death as in the views"""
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

    def get_event_text(self, event: Event | None) -> str:
        """return the symbol and the date of an event"""
        if not event:
            return ""
        date = self._get_date(event.get_date_object())
        if not date:
            return ""
        symbol = self.symbols.get(event.type.value, event.type.get_abbreviation(self._))
        return "%s %s" % (symbol, date)

    def get_box(self, person: Person) -> Box:
        """return the box of a person"""
        width = BOX_WIDTH - 2 * PADDING
        name = self.get_name(person)
        lines = [("DG-name", line) for line in self.wrap("DG-name", name, width)]
        for event in (
            get_birth_or_fallback(self.database, person),
            get_death_or_fallback(self.database, person),
        ):
            text = self.get_event_text(event)
            lines += [("DG-text", line) for line in self.wrap("DG-text", text, width)]
        return Box(person, lines, utils.get_person_mark(self.database, person))

    def get_couple(self, person: Person, generation: int) -> Couple:
        """return the subtree of a person"""
        unions = []
        for family_handle in person.get_family_handle_list():
            family = self.database.get_family_from_handle(family_handle)
            spouse_handle = utils.find_spouse(person, family)
            child_refs = family.get_child_ref_list()
            if not spouse_handle and not child_refs:
                continue

            if spouse_handle:
                spouse = self.database.get_person_from_handle(spouse_handle)
                union = Union(self.get_box(spouse))
            else:
                # the children have another parent, even if nothing is known
                spouse = Person()
                has_father = family.get_father_handle()
                spouse.set_gender(Person.FEMALE if has_father else Person.MALE)
                union = Union(Box(spouse, [("DG-name", self._("Unknown"))]))
            if self.show_marriage:
                text = self.get_event_text(
                    get_marriage_or_fallback(self.database, family)
                )
                union.marriage = self.wrap("DG-text", text, MARRIAGE_WIDTH)
                for line in union.marriage:
                    width = self.get_text_width("DG-text", line) + PADDING
                    union.gap = max(union.gap, width)

            # Show the children only once when descendant cousins marry
            if generation < self.max_generations and (
                family_handle not in self.shown_families
            ):
                self.shown_families.add(family_handle)
                union.children = [
                    self.get_couple(
                        self.database.get_person_from_handle(child_ref.ref),
                        generation + 1,
                    )
                    for child_ref in child_refs
                ]
            union.more = bool(child_refs) and not union.children
            unions.append(union)
        return Couple(self.get_box(person), unions)

    # --------------------------------------------------------------------
    #
    # Calculate the sizes
    #
    # --------------------------------------------------------------------
    def __place_everything(self) -> None:
        """calculate the position of the couples and the size of the tree"""
        outline = self.root.layout()
        left = min(start for start, _stop in outline)
        self.root.x = EDGE - left
        self.couples = list(self.root.walk())

        self.box_height = 2 * PADDING + max(
            sum(self.line_heights[style] for style, _text in box.lines)
            for couple, _x, _generation in self.couples
            for box in couple.boxes
        )
        # room for the parallel lines of the people with the most families
        self.gap_height = GENERATION_GAP + LINE_STEP * max(
            2 * len(couple.unions) for couple, _x, _generation in self.couples
        )
        self.top = 2 * self.line_heights["DG-title"]

        self.tree_width = max(stop for _start, stop in outline) - left + 2 * EDGE
        self.width = max(self.tree_width, self.get_text_width("DG-title", self.title))
        rows = 1 + max(generation for _couple, _x, generation in self.couples)
        self.height = self.top + rows * self.box_height + EDGE
        self.height += (rows - 1) * self.gap_height
        if any(
            union.more
            for couple, _x, _generation in self.couples
            for union in couple.unions
        ):
            self.height += self.gap_height

    def __fit_page(self, resize_page: bool) -> None:
        """make the page as large as the tree or the tree as small as the page"""
        paper = self.doc.paper
        if resize_page:
            max_width = max_height = MAX_PAGE_SIZE
        else:
            max_width = self.doc.get_usable_width()
            max_height = self.doc.get_usable_height()
        self.scale = min(1.0, max_width / self.width, max_height / self.height)

        if resize_page:
            size = paper.get_size()
            size.name = "custom"
            size.set_width(
                self.width * self.scale
                + paper.get_left_margin()
                + paper.get_right_margin()
            )
            size.set_height(
                self.height * self.scale
                + paper.get_top_margin()
                + paper.get_bottom_margin()
            )

        if self.scale < 1.0:
            style_sheet = self.doc.get_style_sheet()
            for name in ("DG-Title", "DG-Name", "DG-Text"):
                style = style_sheet.get_paragraph_style(name)
                font = style.get_font()
                font.set_size(font.get_size() * self.scale)
                style.set_font(font)
                style_sheet.add_paragraph_style(name, style)
            for name in ("DG-male", "DG-female", "DG-unknown", "DG-line"):
                style = style_sheet.get_draw_style(name)
                style.set_line_width(style.get_line_width() * self.scale)
                style_sheet.add_draw_style(name, style)
            self.doc.set_style_sheet(style_sheet)

    # --------------------------------------------------------------------
    #
    # Draw
    #
    # --------------------------------------------------------------------
    def write_report(self) -> None:
        """draw the tree on a single page"""
        self.left = (self.width - self.tree_width) / 2
        self.doc.start_page()
        mark = IndexMark(self.title, INDEX_TYPE_TOC, 1)
        self.__text("DG-title", self.title, self.width / 2 - self.left, 0, mark)
        for couple, x, generation in self.couples:
            y = self.top + generation * (self.box_height + self.gap_height)
            self.__draw_unions(couple, x, y)
            for box in couple.boxes:
                self.__draw_box(box, x + box.x, y)
        self.doc.end_page()

    def __line(self, x1: float, y1: float, x2: float, y2: float) -> None:
        """draw a line"""
        self.doc.draw_line(
            "DG-line",
            (x1 + self.left) * self.scale,
            y1 * self.scale,
            (x2 + self.left) * self.scale,
            y2 * self.scale,
        )

    def __text(
        self, style: str, text: str, x: float, y: float, mark: IndexMark | None = None
    ) -> None:
        """draw a centered text"""
        self.doc.center_text(
            style, text, (x + self.left) * self.scale, y * self.scale, mark
        )

    def __draw_unions(self, couple: Couple, x: float, y: float) -> None:
        """draw the lines between the spouses and to the children"""
        bottom = y + self.box_height
        count = len(couple.unions)
        for union in couple.unions:
            stem = x + union.stem
            if not union.depth:
                start = y + self.box_height / 2
                self.__line(stem - union.gap / 2, start, stem + union.gap / 2, start)
            else:
                # pass below the spouses standing between them
                start = bottom + union.depth * LINE_STEP
                person_x = x + couple.box.x + BOX_WIDTH / 2 + union.depth * LINE_STEP
                spouse_x = x + union.spouse.x + BOX_WIDTH / 2
                self.__line(person_x, bottom, person_x, start)
                self.__line(person_x, start, spouse_x, start)
                self.__line(spouse_x, start, spouse_x, bottom)

            height = self.line_heights["DG-text"]
            text_y = y + self.box_height / 2 - len(union.marriage) * height
            for line in union.marriage:
                self.__text("DG-text", line, stem, text_y)
                text_y += height

            if union.more:
                stop = max(start, bottom) + LINE_STEP
                self.__line(stem, start, stem, stop)
                self.__text("DG-text", MORE, stem, stop)
            if union.children:
                bar = bottom + (count + union.level + 1) * LINE_STEP
                anchors = [x + child.get_anchor() for child in union.children]
                self.__line(stem, start, stem, bar)
                self.__line(min(anchors + [stem]), bar, max(anchors + [stem]), bar)
                for anchor in anchors:
                    self.__line(anchor, bar, anchor, bottom + self.gap_height)

    def __draw_box(self, box: Box, x: float, y: float) -> None:
        """draw a person, women have rounded corners"""
        gender = box.person.get_gender()
        left = (x + self.left) * self.scale
        right = left + BOX_WIDTH * self.scale
        top = y * self.scale
        bottom = top + self.box_height * self.scale
        if gender == Person.FEMALE:
            style = "DG-female"
            radius = CORNER * self.scale
            path = []
            for quarter, (center_x, center_y) in enumerate(
                (
                    (right - radius, bottom - radius),
                    (left + radius, bottom - radius),
                    (left + radius, top + radius),
                    (right - radius, top + radius),
                )
            ):
                for step in range(7):
                    angle = (quarter + step / 6) * pi / 2
                    path.append(
                        (center_x + radius * cos(angle), center_y + radius * sin(angle))
                    )
        else:
            style = "DG-male" if gender == Person.MALE else "DG-unknown"
            path = [(left, top), (right, top), (right, bottom), (left, bottom)]
        self.doc.draw_path(style, path)

        text_height = sum(self.line_heights[style] for style, _text in box.lines)
        y += (self.box_height - text_height) / 2
        mark = box.mark
        for style, text in box.lines:
            self.__text(style, text, x + BOX_WIDTH / 2, y, mark)
            mark = None
            y += self.line_heights[style]


# ------------------------------------------------------------------------
#
# DescendantGenogramOptions
#
# ------------------------------------------------------------------------
class DescendantGenogramOptions(MenuReportOptions):
    """
    Defines options and provides handling interface.
    """

    def __init__(self, name: str, dbase: DbReadBase) -> None:
        """
        Create the options of the report.
        """
        self.__db = dbase
        self.__pid = PersonOption(_("Center Person"))
        MenuReportOptions.__init__(self, name, dbase)

    def get_subject(self) -> str:
        """Return a string that describes the subject of the report."""
        gid = self.__pid.get_value()
        person = self.__db.get_person_from_gramps_id(gid)
        return _nd.display(person)

    def add_menu_options(self, menu: Menu) -> None:
        """Add the options of the report to the menu."""
        category_name = _("Report Options")

        self.__pid.set_help(_("The center person for the report"))
        menu.add_option(category_name, "pid", self.__pid)

        gen = NumberOption(_("Generations"), 10, 1, 50)
        gen.set_help(_("The number of generations to include in the report"))
        menu.add_option(category_name, "maxgen", gen)

        marrs = BooleanOption(_("Show marriage info"), True)
        marrs.set_help(_("Whether to show marriage information in the report."))
        menu.add_option(category_name, "marrs", marrs)

        resize = BooleanOption(
            _(
                "Resize Page to Fit Tree size\n"
                "\n"
                "Note: Overrides options in the 'Paper Option' tab"
            ),
            True,
        )
        resize.set_help(
            _(
                "Whether to make the page as large as the tree. Otherwise the "
                "tree is scaled down to fit the selected paper."
            )
        )
        menu.add_option(category_name, "resize_page", resize)

        category_name = _("Report Options (2)")

        stdoptions.add_name_format_option(menu, category_name)
        stdoptions.add_private_data_option(menu, category_name)
        stdoptions.add_living_people_option(menu, category_name)
        locale_opt = stdoptions.add_localization_option(menu, category_name)
        stdoptions.add_date_format_option(menu, category_name, locale_opt)

    def make_default_style(self, default_style: StyleSheet) -> None:
        """Make the default output style for the Descendant Genogram."""
        title = _("The style used for the title.")
        bold_text = _("The bold style used for the text display.")
        basic_text = _("The basic style used for the text display.")
        for name, draw_name, size, bold, description in (
            ("DG-Title", "DG-title", 16, True, title),
            ("DG-Name", "DG-name", 8, True, bold_text),
            ("DG-Text", "DG-text", 8, False, basic_text),
        ):
            font = FontStyle()
            font.set_size(size)
            font.set_bold(bold)
            font.set_type_face(FONT_SANS_SERIF)
            para_style = ParagraphStyle()
            para_style.set_font(font)
            para_style.set_alignment(PARA_ALIGN_CENTER)
            para_style.set_description(description)
            default_style.add_paragraph_style(name, para_style)

            graph_style = GraphicsStyle()
            graph_style.set_paragraph_style(name)
            graph_style.set_description(_("Cannot edit this reference"))
            default_style.add_draw_style(draw_name, graph_style)

        lines = _("The style for the connection lines and report border.")
        for name, color, fill_color, description in (
            ("DG-male", (74, 127, 181), (221, 235, 248), _("Males")),
            ("DG-female", (200, 100, 140), (252, 228, 236), _("Females")),
            ("DG-unknown", (128, 128, 128), (238, 238, 238), _("Unknown")),
            ("DG-line", (90, 90, 90), (255, 255, 255), lines),
        ):
            graph_style = GraphicsStyle()
            graph_style.set_color(color)
            graph_style.set_fill_color(fill_color)
            graph_style.set_line_width(0.8)
            graph_style.set_description(description)
            default_style.add_draw_style(name, graph_style)
