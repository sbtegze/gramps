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
Couple View

A couple in the middle, the parents of both partners above them, and their
marriage and children below.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from collections.abc import Callable, Sequence
from html import escape
from itertools import islice
import os
from typing import Any
from urllib.parse import quote, urlencode

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Gtk
from gi.repository import Pango

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.const import CUSTOM_FILTERS, SIZE_LARGE
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.datehandler import get_date
from gramps.gen.db import DbTxn
from gramps.gen.db.base import DbReadBase
from gramps.gen.dbstate import DbState
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.display.place import displayer as place_displayer
from gramps.gen.errors import DatabaseError, WindowActiveError
from gramps.gen.fs.search import person_id_from_text
from gramps.gen.fs.utils.linking import link_gramps_fs_id
from gramps.gen.lib import (
    ChildRef,
    ChildRefType,
    Date,
    Event,
    EventType,
    Family,
    FamilyRelType,
    Name,
    Person,
    Surname,
    Tag,
)
from gramps.gen.lib.date import Today
from gramps.gen.plug import PluginData
from gramps.gen.types import FamilyHandle, PersonGrampsID, PersonHandle
from gramps.gen.utils.alive import probably_alive
from gramps.gen.utils.db import get_primary_event_ref_list, preset_name
from gramps.gen.utils.file import media_path_full
from gramps.gen.utils.symbols import Symbols
from gramps.gen.utils.thumbnails import get_thumbnail_image
from gramps.gui.display import display_url
from gramps.gui.displaystate import DisplayState
from gramps.gui.editors import EditFamily, EditPerson, FilterEditor
from gramps.gui.selectors import SelectorFactory
from gramps.gui.uimanager import ActionGroup
from gramps.gui.utils import text_to_clipboard
from gramps.gui.views.bookmarks import PersonBookmarks
from gramps.gui.views.navigationview import NavigationView
from gramps.gui.widgets.reorderfam import Reorder

try:
    _trans = glocale.get_addon_translator(__file__)
except ValueError:
    # the addon is not translated to this language
    _trans = glocale.translation
_ = _trans.sgettext
ngettext = _trans.ngettext

_LEFT_BUTTON = 1
_RIGHT_BUTTON = 3

_SPACING = 12
# below the title of a panel, and between the persons in it
_LINE_SPACING = 8
# between the lines on a person
_ROW_SPACING = 4
_PADDING = 16
_FADED = 0.5
_COLUMN_WIDTH = 480
_CHILDREN_HEIGHT = 150
_PHOTO_WIDTH = 64
# photos are loaded in at most this height, enough for high resolution screens
_PHOTO_HEIGHT = 600
_TAG_SIZE = 10

# dates telling only one end of a period
_OPEN_ENDED = (Date.MOD_BEFORE, Date.MOD_AFTER, Date.MOD_FROM, Date.MOD_TO)

# the site redirects to the language of the browser
_SEARCH_URL = "https://www.familysearch.org/search/record/results?"
# language of Gramps, and ID of the person
_PERSON_URL = "https://www.familysearch.org/%s/tree/person/details/%s"
# attributes that Gramps stores the FamilySearch ID of a person in
_FAMILYSEARCH_IDS = ("_FSFTID", "_FSTID", "FamilySearch ID")

# icons of the buttons
_ADD = "list-add"
_SELECT = "gtk-index"
_EDIT = "gtk-edit"
_REMOVE = "list-remove"
_REORDER = "view-sort-ascending"
_SEARCH = "edit-find"

# icon, tooltip and callback
_Button = tuple[str, str, Callable[[], None]]
# father and mother, None for an unknown one
_Couple = tuple[PersonHandle | None, PersonHandle | None]

# types of the events that start and end a marriage
_MARRIAGES = (EventType.MARRIAGE, EventType.MARR_ALT)
_DIVORCES = (EventType.DIVORCE, EventType.ANNULMENT)

# the same as in the lists of people
_GENDER_COLORS = {Person.MALE: "#0000ff", Person.FEMALE: "#ff0000"}


# -------------------------------------------------------------------------
#
# Functions collecting the data to show
#
# -------------------------------------------------------------------------
def get_vital_event(
    db: DbReadBase,
    person: Person,
    main_type: int,
    is_fallback: Callable[[EventType], bool],
) -> Event | None:
    """
    Return the event telling most about the birth or death of a person.

    A date is preferred to a place, and the main event to its fallbacks. An
    empty main event does not hide a baptism or burial that has a date.
    """
    best = None
    best_rank = None
    for ref in person.get_primary_event_ref_list():
        event = db.get_event_from_handle(ref.ref)
        etype = event.get_type()
        if etype != main_type and not is_fallback(etype):
            continue
        dated = bool(get_date(event))
        rank = (dated, dated or bool(event.get_place_handle()), etype == main_type)
        if best_rank is None or rank > best_rank:
            best, best_rank = event, rank
    return best


def get_birth(db: DbReadBase, person: Person) -> Event | None:
    """
    Return the birth event of a person, or a fallback such as the baptism.
    """
    return get_vital_event(db, person, EventType.BIRTH, EventType.is_birth_fallback)


def get_death(db: DbReadBase, person: Person) -> Event | None:
    """
    Return the death event of a person, or a fallback such as the burial.
    """
    return get_vital_event(db, person, EventType.DEATH, EventType.is_death_fallback)


def get_search_url(db: DbReadBase, person: Person) -> str:
    """
    Return the address of a FamilySearch search for the historical records of a
    person, with the primary name and what is known of the birth and death. The
    baptism replaces an unknown birth. Only the years of the dates are used.
    """
    name = person.get_primary_name()
    terms = {"q.givenName": name.get_first_name(), "q.surname": name.get_surname()}

    def add(term: str, main_type: int, *others: int) -> bool:
        """Add an event, and return whether anything is known of it."""
        event = get_vital_event(db, person, main_type, lambda etype: etype in others)
        if not event:
            return False
        date = event.get_date_object().to_calendar("gregorian")
        modifier = date.get_modifier()
        first = date.get_year()
        last = date.get_stop_year() if date.is_compound() else first
        found = {
            "Date.from": first if modifier not in (Date.MOD_BEFORE, Date.MOD_TO) else 0,
            "Date.to": last if modifier not in (Date.MOD_AFTER, Date.MOD_FROM) else 0,
            "Place": place_displayer.display_event(db, event),
        }
        terms.update({term + key: str(value) for key, value in found.items() if value})
        return any(found.values())

    if not add("q.birthLike", EventType.BIRTH, EventType.STILLBIRTH):
        # there is no field for the baptism, only for any event
        add("q.any", EventType.BAPTISM, EventType.CHRISTEN)
    add("q.deathLike", EventType.DEATH)
    return _SEARCH_URL + urlencode(
        {key: value for key, value in terms.items() if value}, quote_via=quote
    )


def get_familysearch_id(person: Person) -> str:
    """
    Return the FamilySearch ID of a person, or an empty string.
    """
    for attribute in person.get_attribute_list():
        value = attribute.get_value().strip()
        if value and str(attribute.get_type()) in _FAMILYSEARCH_IDS:
            return value
    return ""


def get_age_at(birth: Event | None, event: Event | None) -> str:
    """
    Return the age at an event, marked if it is only known roughly. It is empty if
    a date is missing or open-ended, or if the dates contradict each other.

    :param birth: the birth, or the marriage to get the duration of
    """
    if not birth or not event:
        return ""
    dates = (birth.get_date_object(), event.get_date_object())
    for date in dates:
        if not (date.get_valid() and date.get_sort_value()):
            return ""
        if date.get_modifier() in _OPEN_ENDED:
            return ""
    if all(date.is_regular() for date in dates) and birth.get_type() in (
        EventType.BIRTH,
        EventType.STILLBIRTH,
        *_MARRIAGES,
    ):
        if dates[1].get_sort_value() < dates[0].get_sort_value():
            return ""
        return (dates[1] - dates[0]).format(
            precision=config.get("preferences.age-display-precision")
        )

    def describe(years: int) -> str:
        """Return a number of years as text."""
        return ngettext("{number_of} year", "{number_of} years", years).format(
            number_of=years
        )

    # the first and last days that the dates may mean
    born, reached = [
        [Date(*day).get_sort_value() for day in date.get_start_stop_range()]
        for date in dates
    ]
    # between the middles of the two periods
    years = round((sum(reached) - sum(born)) / 2 / 365.25)
    if years > 0:
        return _("about %s") % describe(years)
    # the periods overlap, so that only the greatest age possible is known
    longest = reached[1] - born[0]
    if longest < 0 or any(
        date.get_modifier() == Date.MOD_ABOUT
        or date.get_quality() == Date.QUAL_ESTIMATED
        for date in dates
    ):
        return ""
    return "%s %s" % (_("less than"), describe(int(longest / 365.25) + 1))


def get_children(
    db: DbReadBase, family: Family | None, couple: _Couple
) -> list[tuple[PersonHandle, FamilyHandle, bool]]:
    """
    Return the children of both partners as (handle, family handle, shared)
    tuples, in the order of their birth. Children without a date come last.

    :param family: the family shown, or None
    :param couple: handles of the two partners, None for an unknown one
    :returns: shared is False for a child of only one of the partners
    """
    family_handles = [family.get_handle()] if family else []
    for handle in couple:
        if handle:
            person = db.get_person_from_handle(handle)
            for family_handle in person.get_family_handle_list():
                if family_handle not in family_handles:
                    family_handles.append(family_handle)

    parents: dict[PersonHandle, set[PersonHandle | None]] = {}
    families: dict[PersonHandle, FamilyHandle] = {}
    for family_handle in family_handles:
        current = db.get_family_from_handle(family_handle)
        for ref in current.get_child_ref_list():
            families.setdefault(ref.ref, family_handle)
            known = parents.setdefault(ref.ref, set())
            for handle, relation in (
                (current.get_father_handle(), ref.get_father_relation()),
                (current.get_mother_handle(), ref.get_mother_relation()),
            ):
                if handle is None:
                    # only here it is the same unknown partner as the one shown
                    if family and family_handle == family.get_handle():
                        known.add(None)
                elif relation not in (ChildRefType.NONE, ChildRefType.STEPCHILD):
                    known.add(handle)

    def birth_order(handle: PersonHandle) -> tuple[bool, int]:
        """
        Return the key to sort by, with unknown births at the end.
        """
        birth = get_birth(db, db.get_person_from_handle(handle))
        value = birth.get_date_object().get_sort_value() if birth else 0
        return (not value, value)

    return [
        (handle, families[handle], parents[handle].issuperset(couple))
        for handle in sorted(parents, key=birth_order)
    ]


def get_columns(
    heights: list[int], available: int, spacing: int, count: int
) -> list[int]:
    """
    Return the number of lines in each of the given number of columns.

    A column is only used if the one before it is full. If all of them are full
    they get the same height, just enough for all lines, and are scrolled.
    """
    available = max([available] + heights)
    while True:
        columns = [0] * count
        index = used = 0
        for height in heights:
            if columns[index] and used + spacing + height > available:
                index += 1
                used = 0
                if index == count:
                    break
            used += height + (spacing if columns[index] else 0)
            columns[index] += 1
        else:
            return columns
        available += 5


def load_photo(
    path: str, rectangle: tuple[int, int, int, int] | None
) -> GdkPixbuf.Pixbuf:
    """
    Return an image, or the part of it selected by the corners of a rectangle.

    :param rectangle: left, top, right and bottom in percents, None for all
    """
    left, top, right, bottom = rectangle or (0, 0, 100, 100)
    left, right = sorted((left, right))
    top, bottom = sorted((top, bottom))
    if left == right or top == bottom:
        left, top, right, bottom = 0, 0, 100, 100
    try:
        height = GdkPixbuf.Pixbuf.get_file_info(path)[2]
        height = min(height, _PHOTO_HEIGHT * 100 // (bottom - top))
        # thumbnails are too small to fill the panel
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, -1, height, True)
    except GLib.Error:
        return get_thumbnail_image(path, rectangle=rectangle)
    width, height = pixbuf.get_width(), pixbuf.get_height()
    return pixbuf.new_subpixbuf(
        width * left // 100,
        height * top // 100,
        max(1, width * (right - left) // 100),
        max(1, height * (bottom - top) // 100),
    )


# -------------------------------------------------------------------------
#
# ChildColumns
#
# -------------------------------------------------------------------------
class ChildColumns(Gtk.Box):
    """
    The children below each other, in columns that are filled one by one. The
    number and width of the columns only depend on the width available.
    """

    def __init__(self) -> None:
        """
        Create a single empty column.
        """
        Gtk.Box.__init__(self, spacing=2 * _SPACING, homogeneous=True)
        self.lines: list[Gtk.Widget] = []
        self.size = (0, 0)
        self.layout: list[int] | None = None
        self.pending = False
        self.columns: list[Gtk.Box] = []
        self._add_column()

    def _add_column(self) -> None:
        """
        Add an empty column.
        """
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=_LINE_SPACING)
        self.columns.append(column)
        self.pack_start(column, True, True, 0)
        column.show()

    def add_line(self, line: Gtk.Widget) -> None:
        """
        Add a child as the last one.
        """
        self.lines.append(line)
        self.columns[0].pack_start(line, False, False, 0)

    def cb_size_changed(
        self, scroll: Gtk.ScrolledWindow, allocation: Gdk.Rectangle
    ) -> None:
        """
        Arrange the children again if the size available has changed.
        """
        size = (allocation.width, allocation.height)
        if size != self.size:
            self.size = size
            if not self.pending:
                # the widgets cannot be moved while sizes are being allocated
                self.pending = True
                GLib.idle_add(self.cb_arrange, priority=GLib.PRIORITY_HIGH_IDLE)

    def cb_arrange(self) -> bool:
        """
        Distribute the children among the columns.
        """
        self.pending = False
        if self.get_parent() is None:
            return False
        width, height = self.size
        gap = 2 * _SPACING
        count = max(1, (width + gap) // (_COLUMN_WIDTH + gap))
        heights = [line.get_preferred_height()[1] for line in self.lines]
        layout = get_columns(heights, height, _LINE_SPACING, count)
        if layout == self.layout:
            return False
        self.layout = layout
        toplevel = self.get_toplevel()
        focus = toplevel.get_focus() if toplevel.is_toplevel() else None
        for line in self.lines:
            line.get_parent().remove(line)
        while len(self.columns) > count:
            self.columns.pop().destroy()
        while len(self.columns) < count:
            self._add_column()
        lines = iter(self.lines)
        for column, length in zip(self.columns, layout):
            for line in islice(lines, length):
                column.pack_start(line, False, False, 0)
        if focus and focus.is_ancestor(self):
            # moving a field takes the focus from it
            toplevel.set_focus(focus)
        return False


# -------------------------------------------------------------------------
#
# Photo
#
# -------------------------------------------------------------------------
class Photo(Gtk.DrawingArea):
    """
    A photo scaled to the space allocated, at the top of it. A black ribbon
    in the corner marks the dead, like in the pedigree view.
    """

    def __init__(self, pixbuf: GdkPixbuf.Pixbuf, alive: bool) -> None:
        """
        Create the widget of the photo of a person.
        """
        Gtk.DrawingArea.__init__(self)
        # clicks belong to the card of the person
        self.set_has_window(False)
        self.pixbuf = pixbuf
        self.alive = alive
        self.connect("draw", self.cb_draw)

    def get_width(self, height: int) -> int:
        """
        Return the width of the photo if it has the given height.
        """
        return max(1, height * self.pixbuf.get_width() // self.pixbuf.get_height())

    def cb_draw(self, widget: Gtk.Widget, context: Any) -> bool:
        """
        Draw the photo, keeping its proportions.
        """
        width, height = self.pixbuf.get_width(), self.pixbuf.get_height()
        scale = min(
            self.get_allocated_width() / width, self.get_allocated_height() / height
        )
        context.scale(scale, scale)
        Gdk.cairo_set_source_pixbuf(context, self.pixbuf, 0, 0)
        context.paint()
        if not self.alive:
            size = min(width, height) / 4
            context.rectangle(0, 0, width, height)
            context.clip()
            context.set_source_rgb(0, 0, 0)
            context.set_line_width(size / 4)
            # the ends are outside of the photo, and are cut off at its edges
            context.move_to(-size, 2 * size)
            context.line_to(2 * size, -size)
            context.stroke()
        return False


# -------------------------------------------------------------------------
#
# PersonContent
#
# -------------------------------------------------------------------------
class PersonContent(Gtk.Box):
    """
    The texts on a person, and a photo at the side that is as high as the
    space of the person, unless it had to cover the texts.
    """

    def __init__(self, texts: Gtk.Widget, photo: Photo | None) -> None:
        """
        Create the contents of the card of a person.
        """
        Gtk.Box.__init__(self, spacing=_SPACING)
        self.texts = texts
        self.photo = photo
        self.pack_start(texts, True, True, 0)
        if photo:
            # the least width, kept even if the texts have to be shortened
            photo.set_size_request(_PHOTO_WIDTH, -1)
            self.pack_end(photo, False, False, 0)

    def do_size_allocate(self, allocation: Gdk.Rectangle) -> None:
        """
        Give the photo the width it needs, or the one left free by the texts.
        """
        Gtk.Box.do_size_allocate(self, allocation)
        if not self.photo:
            return
        free = allocation.width - self.texts.get_preferred_width()[1] - _SPACING
        width = min(self.photo.get_width(allocation.height), max(_PHOTO_WIDTH, free))
        area = Gdk.Rectangle()
        area.x, area.y = allocation.x, allocation.y
        area.width = max(1, allocation.width - width - _SPACING)
        area.height = allocation.height
        photo_area = Gdk.Rectangle()
        photo_area.x, photo_area.y = area.x + area.width + _SPACING, area.y
        photo_area.width, photo_area.height = width, area.height
        if self.get_direction() == Gtk.TextDirection.RTL:
            photo_area.x = area.x
            area.x += width + _SPACING
        self.texts.size_allocate(area)
        self.photo.size_allocate(photo_area)


# -------------------------------------------------------------------------
#
# CoupleView
#
# -------------------------------------------------------------------------
class CoupleView(NavigationView):
    """
    View showing a couple with their parents and children.
    """

    CONFIGSETTINGS = (
        ("interface.couple-number-children", True),
        ("interface.couple-gender-colors", True),
        ("interface.couple-show-tags", True),
        ("interface.couple-gender-symbols", True),
        ("interface.couple-familysearch", False),
        ("interface.couple-familysearch-person", False),
        ("interface.couple-familysearch-entry", False),
        # 0: a click selects and a double click edits, 1: a double click selects
        ("interface.couple-click", 0),
    )

    def __init__(
        self,
        pdata: PluginData,
        dbstate: DbState,
        uistate: DisplayState,
        nav_group: int = 0,
    ) -> None:
        """
        Create the view, which is built when it is shown.
        """
        NavigationView.__init__(
            self, _("Couple"), pdata, dbstate, uistate, PersonBookmarks, nav_group
        )
        dbstate.connect("database-changed", self.cb_change_db)
        uistate.connect("nameformat-changed", self.cb_data_changed)
        uistate.connect("placeformat-changed", self.cb_data_changed)
        uistate.connect("font-changed", self.cb_data_changed)
        config.connect("preferences.age-after-death", self.cb_data_changed)

        self.additional_uis.append(self.additional_ui)
        self.symbols = Symbols()

        # family of the couple shown
        self.family_handle: FamilyHandle | None = None
        self.family_chosen = False  # going to a person with a family chosen
        # the parent family chosen of a person
        self.parent_families: dict[PersonHandle, FamilyHandle] = {}
        self.shown_handle = None
        self.selection_timer: int | None = None  # waiting for a second click
        self.couple: _Couple = (None, None)
        self.person_action: ActionGroup | None = None
        self.order_action: ActionGroup | None = None

        # widgets of the persons shown
        self.partner_cards: list[Gtk.Widget] = []
        self.parent_cards: list[list[Gtk.Widget]] = []
        self.child_cards: list[Gtk.Widget] = []
        # fields to enter a FamilySearch ID, and the persons they belong to
        self.id_entries: dict[Gtk.Entry, PersonHandle] = {}
        self.detail_titles = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)

    def _connect_db_signals(self) -> None:
        """
        Register the database signals that change what is shown.
        """
        for name in ("person", "family", "event", "place", "tag"):
            for action in ("add", "update", "delete", "rebuild"):
                self.callman.add_db_signal(
                    "%s-%s" % (name, action), self.cb_data_changed
                )

    def config_connect(self) -> None:
        """
        Redraw the view when an option is changed.
        """
        for option, _default in self.CONFIGSETTINGS:
            self._config.connect(option, self.cb_data_changed)

    def can_configure(self) -> bool:
        """
        Return that the view has a configuration dialog.
        """
        return True

    def _get_configure_page_funcs(self) -> list[Callable[[Any], tuple[str, Gtk.Grid]]]:
        """
        Return the functions building the pages of the configuration dialog.
        """
        return [self.config_panel]

    def config_panel(self, configdialog: Any) -> tuple[str, Gtk.Grid]:
        """
        Return the title and the contents of the page of options.
        """
        grid = Gtk.Grid(border_width=12, column_spacing=6, row_spacing=6)
        configdialog.add_checkbox(
            grid, _("Number the children"), 0, "interface.couple-number-children"
        )
        configdialog.add_checkbox(
            grid,
            _("Show the FamilySearch search button"),
            1,
            "interface.couple-familysearch",
        )
        person_button = configdialog.add_checkbox(
            grid,
            _("Show the FamilySearch person button"),
            2,
            "interface.couple-familysearch-person",
        )
        quick_entry = configdialog.add_checkbox(
            grid,
            _("Quick entry of the FamilySearch ID"),
            3,
            "interface.couple-familysearch-entry",
        )
        # the ID is entered in the place of the button
        person_button.bind_property(
            "active", quick_entry, "sensitive", GObject.BindingFlags.SYNC_CREATE
        )
        configdialog.add_combo(
            grid,
            _("Mouse clicks"),
            4,
            "interface.couple-click",
            (
                (0, _("Single click selects, double click edits")),
                (1, _("Double click selects")),
            ),
        )
        configdialog.add_checkbox(
            grid, _("Color people by gender"), 5, "interface.couple-gender-colors"
        )
        configdialog.add_checkbox(grid, _("Show tags"), 6, "interface.couple-show-tags")
        configdialog.add_checkbox(
            grid, _("Show gender symbols"), 7, "interface.couple-gender-symbols"
        )
        return _("Layout"), grid

    def navigation_type(self) -> str:
        """
        Return the type of the objects in the history.
        """
        return "Person"

    def get_stock(self) -> str:
        """
        Return the icon of the category.
        """
        return "gramps-relation"

    def get_viewtype_stock(self) -> str:
        """
        Return the icon of this view in the category.
        """
        return "gramps-family"

    def get_handle_from_gramps_id(self, gid: PersonGrampsID) -> PersonHandle | None:
        """
        Return the handle of the person with the given Gramps ID.
        """
        person = self.dbstate.db.get_person_from_gramps_id(gid)
        return person.get_handle() if person else None

    def build_widget(self) -> Gtk.Widget:
        """
        Build the container of the view.
        """
        self.canvas = Gtk.Grid(column_homogeneous=True)
        self.canvas.set_column_spacing(_SPACING)
        self.canvas.set_row_spacing(_SPACING)
        self.canvas.set_border_width(_SPACING)

        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.scroll.add(self.canvas)
        # sees a click before the widget that is clicked
        self.click_gesture = Gtk.GestureMultiPress(
            widget=self.scroll, propagation_phase=Gtk.PropagationPhase.CAPTURE
        )
        self.click_gesture.connect("pressed", self.cb_view_pressed)
        return self.scroll

    additional_ui = [  # Defines the UI string for UIManager
        """
      <placeholder id="CommonGo">
      <section>
        <item>
          <attribute name="action">win.Back</attribute>
          <attribute name="label" translatable="yes">_Back</attribute>
        </item>
        <item>
          <attribute name="action">win.Forward</attribute>
          <attribute name="label" translatable="yes">_Forward</attribute>
        </item>
      </section>
      <section>
        <item>
          <attribute name="action">win.HomePerson</attribute>
          <attribute name="label" translatable="yes">_Home</attribute>
        </item>
      </section>
      </placeholder>
""",
        """
      <section id="AddEditBook">
        <item>
          <attribute name="action">win.AddBook</attribute>
          <attribute name="label" translatable="yes">_Add Bookmark</attribute>
        </item>
        <item>
          <attribute name="action">win.EditBook</attribute>
          <attribute name="label" translatable="no">%s...</attribute>
        </item>
      </section>
""" % _("Organize Bookmarks"),
        """
      <placeholder id='otheredit'>
        <item>
          <attribute name="action">win.Edit</attribute>
          <attribute name="label" translatable="yes">Edit...</attribute>
        </item>
        <item>
          <attribute name="action">win.AddParents</attribute>
          <attribute name="label" translatable="yes">"""
        """Add New Parents...</attribute>
        </item>
        <item>
          <attribute name="action">win.ShareFamily</attribute>
          <attribute name="label" translatable="yes">"""
        """Add Existing Parents...</attribute>
        </item>
        <item>
          <attribute name="action">win.AddSpouse</attribute>
          <attribute name="label" translatable="yes">Add Partner...</attribute>
        </item>
        <item>
          <attribute name="action">win.ChangeOrder</attribute>
          <attribute name="label" translatable="yes">_Reorder</attribute>
        </item>
        <item>
          <attribute name="action">win.FilterEdit</attribute>
          <attribute name="label" translatable="yes">"""
        """Person Filter Editor</attribute>
        </item>
      </placeholder>
""",  # Following are the Toolbar items
        """
    <placeholder id='CommonNavigation'>
    <child groups='RO'>
      <object class="GtkToolButton">
        <property name="icon-name">go-previous</property>
        <property name="action-name">win.Back</property>
        <property name="tooltip_text" translatable="yes">"""
        """Go to the previous object in the history</property>
        <property name="label" translatable="yes">_Back</property>
        <property name="use-underline">True</property>
      </object>
      <packing>
        <property name="homogeneous">False</property>
      </packing>
    </child>
    <child groups='RO'>
      <object class="GtkToolButton">
        <property name="icon-name">go-next</property>
        <property name="action-name">win.Forward</property>
        <property name="tooltip_text" translatable="yes">"""
        """Go to the next object in the history</property>
        <property name="label" translatable="yes">_Forward</property>
        <property name="use-underline">True</property>
      </object>
      <packing>
        <property name="homogeneous">False</property>
      </packing>
    </child>
    <child groups='RO'>
      <object class="GtkToolButton">
        <property name="icon-name">go-home</property>
        <property name="action-name">win.HomePerson</property>
        <property name="tooltip_text" translatable="yes">"""
        """Go to the home person</property>
        <property name="label" translatable="yes">_Home</property>
        <property name="use-underline">True</property>
      </object>
      <packing>
        <property name="homogeneous">False</property>
      </packing>
    </child>
    </placeholder>
    """,
        """
    <placeholder id='BarCommonEdit'>
    <child groups='RW'>
      <object class="GtkToolButton">
        <property name="icon-name">gtk-edit</property>
        <property name="action-name">win.Edit</property>
        <property name="tooltip_text" translatable="yes">"""
        """Edit the active person</property>
        <property name="label" translatable="yes">Edit...</property>
      </object>
      <packing>
        <property name="homogeneous">False</property>
      </packing>
    </child>
    <child groups='RW'>
      <object class="GtkToolButton">
        <property name="icon-name">gramps-parents-add</property>
        <property name="action-name">win.AddParents</property>
        <property name="tooltip_text" translatable="yes">"""
        """Add a new set of parents</property>
        <property name="label" translatable="yes">Add</property>
      </object>
      <packing>
        <property name="homogeneous">False</property>
      </packing>
    </child>
    <child groups='RW'>
      <object class="GtkToolButton">
        <property name="icon-name">gramps-parents-open</property>
        <property name="action-name">win.ShareFamily</property>
        <property name="tooltip_text" translatable="yes">"""
        """Add person as child to an existing family</property>
        <property name="label" translatable="yes">Share</property>
      </object>
      <packing>
        <property name="homogeneous">False</property>
      </packing>
    </child>
    <child groups='RW'>
      <object class="GtkToolButton">
        <property name="icon-name">gramps-spouse</property>
        <property name="action-name">win.AddSpouse</property>
        <property name="tooltip_text" translatable="yes">"""
        """Add a new family with person as parent</property>
        <property name="label" translatable="yes">Partner</property>
      </object>
      <packing>
        <property name="homogeneous">False</property>
      </packing>
    </child>
    <child groups='RW'>
      <object class="GtkToolButton">
        <property name="icon-name">view-sort-ascending</property>
        <property name="action-name">win.ChangeOrder</property>
        <property name="tooltip_text" translatable="yes">"""
        """Change order of parents and families</property>
        <property name="label" translatable="yes">_Reorder</property>
        <property name="use-underline">True</property>
      </object>
      <packing>
        <property name="homogeneous">False</property>
      </packing>
    </child>
    </placeholder>
""",
    ]

    def define_actions(self) -> None:
        """
        Define the actions of the view.
        """
        NavigationView.define_actions(self)
        self.order_action = ActionGroup(name=self.title + "/ChangeOrder")
        self.order_action.add_actions(
            [("ChangeOrder", lambda *obj: self._reorder(self.get_active()))]
        )
        self.person_action = ActionGroup(name=self.title + "/Person")
        self.person_action.add_actions(
            [
                ("Edit", self.cb_edit_active, "<PRIMARY>Return"),
                ("AddSpouse", self.cb_add_active_partner),
                ("AddParents", lambda *obj: self._add_parents(self.get_active())),
                ("ShareFamily", lambda *obj: self._select_parents(self.get_active())),
            ]
        )
        self._add_action_group(self.order_action)
        self._add_action_group(self.person_action)
        self._set_sensitive(None)
        self._add_action("FilterEdit", self.cb_edit_filters)
        self._add_action("PRIMARY-J", self.jump, "<PRIMARY>J")

    def _set_sensitive(self, person: Person | None) -> None:
        """
        Enable the actions possible for the active person, or None.
        """
        if self.person_action:
            uimanager = self.uistate.uimanager
            uimanager.set_actions_sensitive(self.person_action, person is not None)
            uimanager.set_actions_sensitive(
                self.order_action,
                person is not None
                and max(
                    len(person.get_family_handle_list()),
                    len(person.get_parent_family_handle_list()),
                )
                > 1,
            )

    # ---------------------------------------------------------------------
    # Navigation
    # ---------------------------------------------------------------------
    def cb_change_db(self, db: DbReadBase) -> None:
        """
        Called when another database is opened.
        """
        self._change_db(db)
        self.family_handle = None
        self.parent_families = {}
        if self.active:
            self.bookmarks.redraw()
        self.cb_data_changed()

    def cb_data_changed(self, *args: Any) -> None:
        """
        Redraw the view now, or when it is shown again.
        """
        if self.active:
            self.build_tree()
        else:
            self.dirty = True

    def goto_handle(self, handle: PersonHandle) -> None:
        """
        Show the given person.
        """
        self._leave_id_entry()
        self.change_active(handle)
        self.build_tree()

    def _show_person(
        self, handle: PersonHandle, family_handle: FamilyHandle | None = None
    ) -> None:
        """
        Make a person active, showing the given family if it is one of theirs.
        """
        if family_handle:
            self.family_handle = family_handle
        if handle == self.get_active():
            self.build_tree()
        else:
            self.family_chosen = bool(family_handle)
            self.change_active(handle)
            self.family_chosen = False

    def _show_parents(self, handle: PersonHandle, family_handle: FamilyHandle) -> None:
        """
        Show another pair of parents of a partner.
        """
        self.parent_families[handle] = family_handle
        self.build_tree()

    # ---------------------------------------------------------------------
    # Building the display
    # ---------------------------------------------------------------------
    def build_tree(self) -> None:
        """
        Rebuild the display for the active person.
        """
        self._cancel_selection()
        edited = self._get_edited_id()
        self.id_entries = {}
        handle = self.get_active()
        database = self.dbstate.db
        for child in self.canvas.get_children():
            child.destroy()
        self.partner_cards = []
        self.parent_cards = []
        self.child_cards = []
        self.dirty = False
        if not handle or not database.has_person_handle(handle):
            self._set_sensitive(None)
            return

        person = database.get_person_from_handle(handle)
        if handle != self.shown_handle:
            self.shown_handle = handle
            self.scroll.get_vadjustment().set_value(0)
            if not self.family_chosen:
                self.family_handle = (
                    self._get_direct_family(person) or self.family_handle
                )

        family = self._get_family(person)
        if family:
            couple = (family.get_father_handle(), family.get_mother_handle())
        elif person.get_gender() == Person.FEMALE:
            couple = (None, handle)
        else:
            couple = (handle, None)
        self.couple = couple
        self._set_sensitive(person)

        # equal headers keep the panels aligned if only one has a pager
        self.headers = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
        # equal fathers keep the mothers below them aligned
        self.fathers = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
        self.detail_titles = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        for column, partner in enumerate(couple):
            other = couple[1 - column]
            self.canvas.attach(self._build_parents(partner), column, 0, 1, 1)
            self.canvas.attach(
                self._build_partner(
                    self._get_title(family, partner, column), partner, other, column
                ),
                column,
                1,
                1,
                1,
            )
        self.canvas.attach(self._build_marriage(family), 0, 2, 2, 1)
        children = get_children(database, family, couple)
        self.canvas.attach(self._build_children(children, couple), 0, 3, 2, 1)
        self.canvas.show_all()
        if edited:
            self._restore_edited_id(*edited)
        self.uistate.modify_statusbar(self.dbstate)

    def _get_title(
        self, family: Family | None, handle: PersonHandle | None, slot: int
    ) -> str:
        """
        Return the title of a partner, by the same rule as the web report.

        :param handle: handle of the partner, None for an unknown one
        :param slot: 0 for the father, 1 for the mother
        """
        if not family or family.get_relationship() != FamilyRelType.MARRIED:
            return _("Partner")
        if handle:
            gender = self.dbstate.db.get_person_from_handle(handle).get_gender()
        else:
            gender = (Person.MALE, Person.FEMALE)[slot]
        if gender == Person.FEMALE:
            return _("Wife")
        if gender == Person.MALE:
            return _("Husband")
        return _("Partner")

    def _get_family(self, person: Person) -> Family | None:
        """
        Return the family to show: the one chosen, the one the home person
        descends from, or the one where the partners have the most children in
        common. The first one wins a tie.
        """
        handles = person.get_family_handle_list()
        if self.family_handle not in handles:
            self.family_handle = self._get_direct_family(person) or max(
                handles, key=self._count_shared, default=None
            )
        if self.family_handle:
            return self.dbstate.db.get_family_from_handle(self.family_handle)
        return None

    def _get_direct_family(self, person: Person) -> FamilyHandle | None:
        """
        Return the family of the person that the home person descends from, or
        None. It is only searched for if the person has several families.
        """
        handles = person.get_family_handle_list()
        if len(handles) < 2:
            return None
        database = self.dbstate.db
        home = database.get_default_person()
        pending = [home.get_main_parents_family_handle()] if home else []
        direct: set[FamilyHandle] = set()
        while pending:
            family_handle = pending.pop()
            if not family_handle or family_handle in direct:
                continue
            direct.add(family_handle)
            family = database.get_family_from_handle(family_handle)
            for parent in (family.get_father_handle(), family.get_mother_handle()):
                if parent:
                    ancestor = database.get_person_from_handle(parent)
                    pending.append(ancestor.get_main_parents_family_handle())
        return max(direct.intersection(handles), key=self._count_shared, default=None)

    def _count_shared(self, family_handle: FamilyHandle) -> int:
        """
        Return the number of children the partners of a family have in common.
        """
        database = self.dbstate.db
        family = database.get_family_from_handle(family_handle)
        couple = (family.get_father_handle(), family.get_mother_handle())
        return sum(shared for _, _, shared in get_children(database, family, couple))

    def _build_panel(
        self,
        title: str,
        pager: Gtk.Widget | None = None,
        buttons: Sequence[_Button] = (),
        padding: int = 8,
    ) -> tuple[Gtk.Frame, Gtk.Box]:
        """
        Return a framed panel with a title, and the box for its contents.

        :param buttons: icon, tooltip and callback of the buttons
        :param padding: space around the contents
        """
        frame = Gtk.Frame()
        frame.get_style_context().add_class("view")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=_LINE_SPACING)
        box.set_border_width(padding)
        frame.add(box)
        header = Gtk.Box()
        label = Gtk.Label(xalign=0)
        label.set_markup("<b>%s</b>" % escape(title))
        header.pack_start(label, False, False, 0)
        for icon, tooltip, callback in reversed(buttons):
            if self.dbstate.db.readonly and icon != _EDIT:
                continue
            button = self._build_button(icon, tooltip)
            button.connect("clicked", lambda obj, func=callback: func())
            header.pack_end(button, False, False, 0)
        if pager:
            header.pack_end(pager, False, False, 0)
        self.headers.add_widget(header)
        box.pack_start(header, False, False, 0)
        return frame, box

    @staticmethod
    def _build_button(icon: str, tooltip: str, label: str = "") -> Gtk.Button:
        """
        Return a small button showing an icon, or a label if there is one.
        """
        if label:
            button = Gtk.Button(label=label)
            # not higher than an icon
            button.get_child().set_markup("<small>%s</small>" % escape(label))
        else:
            button = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.MENU)
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.set_tooltip_text(tooltip)
        # a double click on a button does not belong to the card around it
        button.connect(
            "button-press-event",
            lambda obj, event: event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS,
        )
        provider = Gtk.CssProvider()
        provider.load_from_data(b"* { padding: 0 2px; min-height: 0; min-width: 0; }")
        button.get_style_context().add_provider(
            provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        return button

    def _build_parents(self, handle: PersonHandle | None) -> Gtk.Widget:
        """
        Return the panel with the parents of a partner.
        """
        parents = (None, None)
        family_handle = None
        pager = None
        buttons = []
        if handle:
            person = self.dbstate.db.get_person_from_handle(handle)
            handles = person.get_parent_family_handle_list()
            family_handle = self.parent_families.get(handle)
            if family_handle not in handles:
                family_handle = handles[0] if handles else None
            if len(handles) > 1:
                pager = self._build_pager(
                    handles,
                    family_handle,
                    _("Parents"),
                    lambda new: self._show_parents(handle, new),
                )
                buttons.append(
                    (_REORDER, _("Reorder parents"), lambda: self._reorder(handle))
                )
            buttons += [
                (
                    _ADD,
                    _("Add a new set of parents"),
                    lambda: self._add_parents(handle),
                ),
                (
                    _SELECT,
                    _("Add person as child to an existing family"),
                    lambda: self._select_parents(handle),
                ),
            ]
        if family_handle:
            family = self.dbstate.db.get_family_from_handle(family_handle)
            parents = (family.get_father_handle(), family.get_mother_handle())
            buttons += [
                (_EDIT, _("Edit parents"), lambda: self._edit_family(family)),
                (
                    _REMOVE,
                    _("Remove person as child of these parents"),
                    lambda: self.dbstate.db.remove_child_from_family(
                        handle, family_handle
                    ),
                ),
            ]
        frame, box = self._build_panel(_("Parents"), pager, buttons, _PADDING)
        cards = []
        # without a family there may be no partner, who could have parents
        if handle or self.family_handle:
            cards = [self._build_card(parent, family_handle) for parent in parents]
            self.fathers.add_widget(cards[0])
        for card in cards:
            box.pack_start(card, False, False, 0)
        self.parent_cards.append(cards)
        return frame

    def _build_partner(
        self,
        title: str,
        handle: PersonHandle | None,
        other: PersonHandle | None,
        slot: int,
    ) -> Gtk.Widget:
        """
        Return the panel with all details of a partner.

        :param other: handle of the other partner, whose families are paged
        :param slot: 0 for the father, 1 for the mother
        """
        database = self.dbstate.db
        pager = None
        buttons = []
        if other:
            person = database.get_person_from_handle(other)
            handles = person.get_family_handle_list()
            if len(handles) > 1:
                pager = self._build_pager(
                    handles,
                    self.family_handle,
                    _("Partners of %s") % name_displayer.display(person),
                    lambda new: self._show_person(other, new),
                )
                buttons.append(
                    (_REORDER, _("Reorder families"), lambda: self._reorder(other))
                )
            buttons.append(
                (
                    _ADD,
                    _("Add Partner..."),
                    lambda: self._add_partner(other, slot, not handle),
                )
            )
        if handle and self.family_handle:
            family_handle = self.family_handle
            buttons.append(
                (
                    _REMOVE,
                    _("Remove person as parent in this family"),
                    lambda: database.remove_parent_from_family(handle, family_handle),
                )
            )
        frame, box = self._build_panel(title, pager, buttons, _PADDING)
        card = Gtk.EventBox(visible_window=False)
        self.partner_cards.append(card)
        box.pack_start(card, True, True, 0)
        grid = Gtk.Grid(
            column_spacing=16, row_spacing=_ROW_SPACING, valign=Gtk.Align.START
        )
        if not handle:
            card.add(grid)
            # without a family there may be no partner at all
            if self.family_handle:
                grid.add(self._build_label("<i>%s</i>" % escape(_("Unknown"))))
            return frame

        select = (handle, self.family_handle, None)
        card.connect("button-press-event", self.cb_card_pressed, *select)
        person = database.get_person_from_handle(handle)
        self._fill_card(grid, person, self._build_name(person))
        if handle == self.get_active():
            self._mark_active(frame)
        card.add(PersonContent(grid, self._build_photo(person)))
        return frame

    def _fill_card(self, grid: Gtk.Grid, person: Person, name: Gtk.Widget) -> None:
        """
        Add the name, and the titles and texts on the life of a person to a grid.
        """
        grid.attach(name, 0, 0, 2, 1)
        for row, detail in enumerate(self._get_details(person), 1):
            self.detail_titles.add_widget(self._attach_detail(grid, row, *detail))

    def _attach_detail(
        self, grid: Gtk.Grid, row: int, title: str, text: str, age: str = ""
    ) -> Gtk.Label:
        """
        Add the title and text on an event to a row of a grid. Return the title.
        """
        title_label = Gtk.Label(label=title, xalign=1, yalign=0)
        title_label.get_style_context().add_class("dim-label")
        grid.attach(title_label, 0, row, 1, 1)
        line = self._build_line(text, age)
        line.set_hexpand(True)
        grid.attach(line, 1, row, 1, 1)
        return title_label

    @staticmethod
    def _mark_active(frame: Gtk.Frame) -> None:
        """
        Mark the panel of the active person with a thick line on its left edge.
        """
        provider = Gtk.CssProvider()
        # unlike a border, a shadow does not move the contents
        provider.load_from_data(
            b"* { box-shadow: inset 6px 0 @theme_selected_bg_color; }"
        )
        context = frame.get_style_context()
        context.add_class("active-person")
        context.add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def _build_photo(self, person: Person, small: bool = False) -> Photo | None:
        """
        Return the first image of a person, or None.

        :param small: use the thumbnail, which is fast even for many persons
        """
        for ref in person.get_media_list()[:1]:
            media = self.dbstate.db.get_media_from_handle(ref.ref)
            path = media_path_full(self.dbstate.db, media.get_path())
            if media.get_mime_type().startswith("image") and os.path.isfile(path):
                rectangle = ref.get_rectangle()
                if small:
                    pixbuf = get_thumbnail_image(
                        path, rectangle=rectangle, size=SIZE_LARGE
                    )
                else:
                    pixbuf = load_photo(path, rectangle)
                return Photo(pixbuf, self._is_alive(person))
        return None

    def _build_marriage(self, family: Family | None) -> Gtk.Widget:
        """
        Return the panel with the marriage and the other events of the family.
        """
        database = self.dbstate.db
        buttons = []
        if family:
            buttons.append((_EDIT, _("Edit family"), lambda: self._edit_family(family)))
        frame, box = self._build_panel(_("Marriage"), buttons=buttons)
        refs = get_primary_event_ref_list(database, family) if family else []
        if family and refs:
            grid = Gtk.Grid(
                column_spacing=16, row_spacing=_ROW_SPACING, halign=Gtk.Align.CENTER
            )
            events = [database.get_event_from_handle(ref.ref) for ref in refs]
            durations = self._get_durations(family, events)
            for row, event in enumerate(events):
                text = self._describe_vital_event(event)
                duration = durations.get(event.handle, "")
                self._attach_detail(grid, row, str(event.get_type()), text, duration)
            box.pack_start(grid, False, False, 0)
        return frame

    def _get_durations(self, family: Family, events: list[Event]) -> dict[str, str]:
        """
        Return the duration of the marriage by the handle of the event to show it
        at: the divorce, or without one the marriage.
        """
        marriages = [
            event
            for event in events
            if event.get_type() in _MARRIAGES and get_date(event)
        ]
        if not marriages:
            return {}
        marriage = min(
            marriages, key=lambda event: event.get_date_object().get_sort_value()
        )
        divorces = [event for event in events if event.get_type() in _DIVORCES]
        if divorces:
            return {event.handle: get_age_at(marriage, event) for event in divorces}
        return {marriage.handle: get_age_at(marriage, self._get_end(family))}

    def _get_end(self, family: Family) -> Event | None:
        """
        Return the first death in a couple, or an event of today if both are alive.
        It is None if it is not known who died first, or when.
        """
        database = self.dbstate.db
        deaths = []
        for handle in (family.get_father_handle(), family.get_mother_handle()):
            if not handle:
                return None
            person = database.get_person_from_handle(handle)
            if self._is_alive(person):
                continue
            death = get_vital_event(
                database,
                person,
                EventType.DEATH,
                lambda etype: etype in (EventType.BURIAL, EventType.CREMATION),
            )
            if not death or not get_date(death):
                return None
            deaths.append(death)
        if deaths:
            return min(
                deaths, key=lambda event: event.get_date_object().get_sort_value()
            )
        today = Event()
        today.set_date_object(Today())
        return today

    def _build_children(
        self, children: list[tuple[PersonHandle, FamilyHandle, bool]], couple: _Couple
    ) -> Gtk.Widget:
        """
        Return the panel with the children, numbered if chosen so.
        """
        buttons = [
            (_ADD, _("Add new child to family"), lambda: self._add_child(couple)),
            (
                _SELECT,
                _("Add existing child to family"),
                lambda: self._select_child(couple),
            ),
        ]
        frame, box = self._build_panel(_("Children"), buttons=buttons)
        columns = ChildColumns()
        numbered = self._config.get("interface.couple-number-children")
        for index, (handle, parent_family, shared) in enumerate(children):
            line = Gtk.Box(spacing=8)
            if numbered:
                number = Gtk.Label(label=str(index + 1), xalign=0, yalign=0)
                number.set_width_chars(len(str(len(children))))
                line.pack_start(number, False, False, 0)
            prefix = suffix = ""
            if not shared:
                prefix = "\u00bd "
                other = self._describe_other_parent(parent_family, couple)
                if other:
                    suffix = "(%s)" % other
                line.set_opacity(_FADED)
            card = self._build_card(
                handle,
                None,
                parent_family,
                prefix=prefix,
                suffix=suffix,
                bold=self._has_children(handle),
            )
            line.pack_start(card, True, True, 0)
            self.child_cards.append(card)
            columns.add_line(line)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(_CHILDREN_HEIGHT)
        scroll.add(columns)
        scroll.connect("size-allocate", columns.cb_size_changed)
        box.pack_start(scroll, True, True, 0)
        return frame

    def _has_children(self, handle: PersonHandle) -> bool:
        """
        Return whether a person has any children.
        """
        database = self.dbstate.db
        person = database.get_person_from_handle(handle)
        return any(
            database.get_family_from_handle(family_handle).get_child_ref_list()
            for family_handle in person.get_family_handle_list()
        )

    def _describe_other_parent(
        self, family_handle: FamilyHandle, couple: _Couple
    ) -> str:
        """
        Return the name of the parent who is not one of the couple.
        """
        database = self.dbstate.db
        family = database.get_family_from_handle(family_handle)
        for handle in (family.get_father_handle(), family.get_mother_handle()):
            if handle and handle not in couple:
                return name_displayer.display(database.get_person_from_handle(handle))
        return ""

    def _build_pager(
        self,
        handles: list[FamilyHandle],
        current: FamilyHandle | None,
        title: str,
        callback: Callable[[FamilyHandle], None],
    ) -> Gtk.Widget:
        """
        Return the buttons used to step through the given families.
        """
        index = handles.index(current) if current else 0
        box = Gtk.Box()
        box.set_tooltip_text(title)
        label = Gtk.Label(label="%d/%d" % (index + 1, len(handles)))
        for icon, step in (("go-previous", -1), ("go-next", 1)):
            button = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.MENU)
            button.set_relief(Gtk.ReliefStyle.NONE)
            target = handles[(index + step) % len(handles)]
            button.connect("clicked", lambda obj, new=target: callback(new))
            box.pack_start(button, False, False, 0)
            if step < 0:
                box.pack_start(label, False, False, 6)
        return box

    @staticmethod
    def _build_label(markup: str) -> Gtk.Label:
        """
        Return a label that is shortened if needed, with a tooltip.
        """
        label = Gtk.Label(xalign=0)
        label.set_markup(markup)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_tooltip_markup(markup)
        return label

    def _build_line(self, text: str, age: str) -> Gtk.Widget:
        """
        Return a line on an event, of which only the text is shortened.

        :param age: age at the event to show after the text, or empty
        """
        label = self._build_label(escape(text))
        if not age:
            return label
        age_label = Gtk.Label(label="(%s)" % age)
        box = Gtk.Box(spacing=4)
        box.pack_start(label, False, True, 0)
        box.pack_start(age_label, False, False, 0)
        return box

    def _build_card(
        self,
        handle: PersonHandle | None,
        family_handle: FamilyHandle | None,
        parent_family: FamilyHandle | None = None,
        prefix: str = "",
        suffix: str = "",
        bold: bool = True,
    ) -> Gtk.Widget:
        """
        Return the name and details of a parent or child.

        :param prefix: text before the name of the person
        :param suffix: text after the ID of the person
        :param bold: write the name in bold
        """
        card = Gtk.EventBox(visible_window=False)
        grid = Gtk.Grid(
            column_spacing=16, row_spacing=_ROW_SPACING, valign=Gtk.Align.START
        )
        photo = None
        if handle:
            person = self.dbstate.db.get_person_from_handle(handle)
            select = (handle, family_handle, parent_family)
            name = self._build_name(person, prefix, suffix, bold)
            self._fill_card(grid, person, name)
            photo = self._build_photo(person, small=True)
            card.connect("button-press-event", self.cb_card_pressed, *select)
        else:
            grid.add(self._build_label("<i>%s</i>" % escape(_("Unknown"))))
        card.add(PersonContent(grid, photo))
        return card

    def _build_name(
        self,
        person: Person,
        prefix: str = "",
        suffix: str = "",
        bold: bool = True,
    ) -> Gtk.Widget:
        """
        Return the name and ID of a person, followed by the colors of the tags
        and the buttons to edit the person, and to use FamilySearch.
        """
        name = escape(name_displayer.display(person))
        markup = "<b>%s</b>" % name if bold else name
        gender = person.get_gender()
        if gender != Person.UNKNOWN and self._config.get(
            "interface.couple-gender-symbols"
        ):
            symbol = self.symbols.get_symbol_for_string(gender)
            markup += " " + symbol
        color = _GENDER_COLORS.get(person.get_gender())
        if color and self._config.get("interface.couple-gender-colors"):
            markup = '<span foreground="%s">%s</span>' % (color, markup)
        markup = escape(prefix) + markup
        gramps_id = person.get_gramps_id()
        id_label = Gtk.Label(margin_start=4)
        id_label.set_markup("<small>%s</small>" % escape(gramps_id))
        id_label.set_tooltip_text(_("Copy to clipboard"))

        id_area = Gtk.EventBox(visible_window=False)
        id_area.add(id_label)
        id_area.connect("button-press-event", self.cb_id_pressed, gramps_id)

        box = Gtk.Box(spacing=4)
        box.pack_start(self._build_label(markup), False, True, 0)
        box.pack_start(id_area, False, True, 0)
        if suffix:
            box.pack_start(self._build_label(escape(suffix)), False, True, 0)
        if self._config.get("interface.couple-show-tags"):
            tags = map(self.dbstate.db.get_tag_from_handle, person.get_tag_list())
            for tag in sorted(tags, key=lambda tag: tag.get_priority()):
                box.pack_start(self._build_tag(tag), False, False, 0)
        # only if the Bookmark Shortcuts addon is installed
        if hasattr(self.bookmarks, "get_shortcuts"):
            number = self.bookmarks.get_shortcuts().get(person.get_handle())
            if number:
                bookmark = self._build_bookmark(number, person.get_handle())
                box.pack_start(bookmark, False, False, 0)
        button = self._build_button(
            _EDIT, _("Edit Person (%s)") % name_displayer.display(person)
        )
        button.connect("clicked", self.cb_edit_person, person.get_handle())
        box.pack_start(button, False, False, 0)
        if self._config.get("interface.couple-familysearch"):
            button = self._build_button(_SEARCH, _("Search on FamilySearch"))
            button.connect("clicked", self.cb_search_person, person.get_handle())
            box.pack_start(button, False, False, 0)
        if self._config.get("interface.couple-familysearch-person"):
            fsid = get_familysearch_id(person)
            if fsid:
                tooltip = _("Open the person on FamilySearch")
                button = self._build_button("", tooltip, fsid)
                button.connect("clicked", self.cb_open_person, fsid)
                box.pack_start(button, False, False, 0)
            elif (
                self._config.get("interface.couple-familysearch-entry")
                and not self.dbstate.db.readonly
            ):
                entry = self._build_id_entry(person.get_handle())
                box.pack_start(entry, False, False, 0)
        self._align_line(box.get_children())
        return box

    def _build_id_entry(self, handle: PersonHandle) -> Gtk.Widget:
        """
        Return a small field to enter the FamilySearch ID of a person. It is only
        an empty frame until it is clicked.
        """
        entry = Gtk.Entry(width_chars=8, max_width_chars=8, can_focus=False)
        entry.set_tooltip_text(_("Enter the FamilySearch ID, such as ABCD-123"))
        provider = Gtk.CssProvider()
        # not higher than the text beside it
        provider.load_from_data(
            b"* { padding: 0 2px; margin: -1px 0 -3px; min-height: 0; font-size: smaller; }"
        )
        entry.get_style_context().add_provider(
            provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        entry.connect("button-press-event", self.cb_id_entry_pressed)
        entry.connect("activate", lambda obj: self._leave_id_entry())
        # unlike the focus-out event, not sent on switching to another window
        entry.connect("notify::is-focus", self.cb_id_entry_left)
        self.id_entries[entry] = handle
        # a click on the field does not belong to the card around it
        area = Gtk.EventBox(visible_window=False)
        area.connect("button-press-event", lambda obj, event: True)
        area.add(entry)
        return area

    @staticmethod
    def _align_line(widgets: list[Gtk.Widget]) -> None:
        """
        Put the texts of a line on the baseline of the first one, and center the
        icons on its capital letters. Gtk can not do this, because an event box
        hides the baseline of its label, and icons are centered on the line.
        """
        capital = widgets[0].create_pango_layout("H").get_pixel_extents()[0].height
        tops = []  # above the baseline
        for widget in widgets:
            widget.show_all()  # nothing hidden has a height
            height = widget.get_preferred_height()[1]
            label = widget
            if isinstance(widget, Gtk.Bin):
                label = widget.get_child()
            if isinstance(label, Gtk.Label):
                layout = label.get_layout()
                border = (height - layout.get_pixel_size()[1]) // 2
                tops.append(border + layout.get_baseline() // Pango.SCALE)
            else:
                tops.append((height + capital + 1) // 2)
        for widget, top in zip(widgets, tops):
            widget.set_valign(Gtk.Align.START)
            widget.set_margin_top(max(tops) - top)

    def _build_bookmark(self, number: int, handle: PersonHandle) -> Gtk.Widget:
        """
        Return the framed shortcut number of a bookmark. A click removes it.
        """
        label = Gtk.Label()
        label.set_markup("<small>%d</small>" % number)
        provider = Gtk.CssProvider()
        provider.load_from_data(b"* { border: 1px solid; padding: 0 4px; }")
        label.get_style_context().add_provider(
            provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        area = Gtk.EventBox(visible_window=False)
        shortcut = self.bookmarks.get_shortcut_label(number)
        area.set_tooltip_text("%s (%s)" % (_("Remove bookmark"), shortcut))
        area.add(label)
        area.connect("button-press-event", self.cb_bookmark_pressed, handle)
        return area

    @staticmethod
    def _build_tag(tag: Tag) -> Gtk.Widget:
        """
        Return a small square in the color of a tag.
        """
        square = Gtk.Box()
        square.set_size_request(_TAG_SIZE, _TAG_SIZE)
        square.set_tooltip_text(tag.get_name())
        color = Gdk.RGBA()
        color.parse(tag.get_color())
        provider = Gtk.CssProvider()
        provider.load_from_data(
            ("* { background: %s; }" % color.to_string()).encode("utf-8")
        )
        square.get_style_context().add_provider(
            provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        return square

    def _is_alive(self, person: Person) -> bool:
        """
        Return whether a person may be alive.
        """
        if get_death(self.dbstate.db, person):
            return False
        try:
            return probably_alive(person, self.dbstate.db)
        except DatabaseError:
            # loop in the tree
            return True

    @staticmethod
    def _describe_age(birth: Event | None) -> str:
        """
        Return the present age of a person born at the given event.
        """
        date = birth.get_date_object() if birth else None
        if date and date.get_valid() and date.get_sort_value():
            return (Today() - date).format(
                precision=config.get("preferences.age-display-precision")
            )
        return ""

    def _get_details(self, person: Person) -> list[tuple[str, str, str]]:
        """
        Return the (title, text, age) tuples on the birth and death of a person.
        The baptism is left out if there is none.
        """
        database = self.dbstate.db

        def find(main_type: int, *others: int) -> Event | None:
            """Return the best event of the given types."""
            return get_vital_event(
                database, person, main_type, lambda etype: etype in others
            )

        def describe(
            event: Event | None, main_type: int, age: str = ""
        ) -> tuple[str, str, str]:
            """Return the tuple of an event, or of an unknown one of the type."""
            title = str(event.get_type() if event else EventType(main_type))
            return title, self._describe_vital_event(event), age

        birth = get_birth(database, person)
        details = [
            describe(
                find(EventType.BIRTH, EventType.STILLBIRTH),
                EventType.BIRTH,
            )
        ]
        baptism = find(EventType.BAPTISM, EventType.CHRISTEN)
        if baptism:
            details.append(describe(baptism, EventType.BAPTISM))
        if self._is_alive(person):
            age = self._describe_age(birth)
            return details + [(_("Age"), age, "")]
        death = find(EventType.DEATH)
        burial = find(EventType.BURIAL, EventType.CREMATION)
        # without the date of the death the burial is not known to be after it
        after_death = config.get("preferences.age-after-death")
        show_age = after_death or not death or not get_date(death)
        return details + [
            describe(death, EventType.DEATH, get_age_at(birth, death)),
            describe(
                burial,
                EventType.BURIAL,
                get_age_at(birth, burial) if show_age else "",
            ),
        ]

    def _describe_vital_event(self, event: Event | None) -> str:
        """
        Return the date and place of an event, marking an unknown date.
        """
        text = self._describe_event(event)
        if event and get_date(event):
            return text
        return ", ".join(filter(None, (_("unknown"), text)))

    def _describe_event(self, event: Event | None) -> str:
        """
        Return the date and place of an event.
        """
        if not event:
            return ""
        place = place_displayer.display_event(self.dbstate.db, event)
        return ", ".join(part for part in (get_date(event), place) if part)

    # ---------------------------------------------------------------------
    # Callbacks
    # ---------------------------------------------------------------------
    def cb_card_pressed(
        self,
        obj: Any,
        event: Gdk.Event,
        handle: PersonHandle,
        family_handle: FamilyHandle | None,
        parent_family: FamilyHandle | None,
    ) -> bool:
        """
        Select or edit the person as set in the options, or open the menu with
        the right button.

        If a double click edits, the selection has to wait for the second click,
        because it replaces the widgets.
        """
        double = event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS
        if event.button == _LEFT_BUTTON:
            selection = (handle, family_handle, parent_family)
            if self._config.get("interface.couple-click"):
                if double:
                    self._select_person(*selection)
                return double
            self._cancel_selection()
            if double:
                self.cb_edit_person(obj, handle)
            elif event.type == Gdk.EventType.BUTTON_PRESS:
                self.selection_timer = GLib.timeout_add(
                    Gtk.Settings.get_default().get_property("gtk-double-click-time"),
                    self.cb_selection_timeout,
                    *selection,
                )
            return True
        if event.type == Gdk.EventType.BUTTON_PRESS and event.button == _RIGHT_BUTTON:
            person = self.dbstate.db.get_person_from_handle(handle)
            name = name_displayer.display(person)
            self.menu = Gtk.Menu()
            self.menu.set_reserve_toggle_size(False)
            item = Gtk.MenuItem(label=_("Edit Person (%s)") % name)
            item.connect("activate", self.cb_edit_person, handle)
            self.menu.append(item)
            self.menu.show_all()
            self.menu.popup_at_pointer(event)
            return True
        return False

    def cb_selection_timeout(self, *selection: Any) -> bool:
        """
        Select a person, because there was no second click.
        """
        self.selection_timer = None
        self._select_person(*selection)
        return False

    def _cancel_selection(self) -> None:
        """
        Forget a selection that is waiting for a second click.
        """
        if self.selection_timer:
            GLib.source_remove(self.selection_timer)
            self.selection_timer = None

    def _get_edited_id(self) -> tuple[PersonHandle, str] | None:
        """
        Return the person whose FamilySearch ID is being entered, and the text.
        """
        for entry, handle in self.id_entries.items():
            if entry.is_focus():
                return handle, entry.get_text()
        return None

    def _restore_edited_id(self, handle: PersonHandle, text: str) -> None:
        """
        Continue entering a FamilySearch ID after the widgets are replaced.
        """
        for entry, owner in self.id_entries.items():
            if owner == handle:
                entry.set_can_focus(True)
                entry.set_text(text)
                entry.grab_focus_without_selecting()
                entry.set_position(-1)
                return

    def _leave_id_entry(self) -> None:
        """
        Finish entering a FamilySearch ID.
        """
        if self._get_edited_id():
            self.scroll.get_toplevel().set_focus(None)

    def cb_view_pressed(
        self, gesture: Gtk.Gesture, count: int, left: float, top: float
    ) -> None:
        """
        Finish entering a FamilySearch ID on a click beside the field. The cards
        do not take the focus from it.
        """
        for entry in self.id_entries:
            if entry.is_focus():
                x, y = self.scroll.translate_coordinates(entry, int(left), int(top))
                size = entry.get_allocation()
                if not (0 <= x < size.width and 0 <= y < size.height):
                    self._leave_id_entry()
                return

    def cb_id_entry_pressed(self, entry: Gtk.Entry, event: Gdk.Event) -> bool:
        """
        Let a FamilySearch ID be entered in a field.
        """
        entry.set_can_focus(True)
        return False

    def cb_id_entry_left(self, entry: Gtk.Entry, param: GObject.ParamSpec) -> None:
        """
        Finish entering a FamilySearch ID. Storing it replaces the widgets, so
        another field clicked has to get the focus first.
        """
        # a field that is being replaced is not in the list any more
        if not entry.is_focus() and entry in self.id_entries:
            handle = self.id_entries[entry]
            GLib.idle_add(self._store_id, entry, handle, entry.get_text().strip())

    def _store_id(self, entry: Gtk.Entry, handle: PersonHandle, text: str) -> None:
        """
        Add the FamilySearch ID entered to a person, or mark it if it is not
        valid. The address of the page of the person is accepted, too.
        """
        if entry.is_focus():
            # the children were only arranged again
            return
        fsid = person_id_from_text(text)
        style = entry.get_style_context()
        if text and not fsid:
            style.add_class(Gtk.STYLE_CLASS_ERROR)
        else:
            style.remove_class(Gtk.STYLE_CLASS_ERROR)
        database = self.dbstate.db
        if not fsid or not database.has_person_handle(handle):
            return
        person = database.get_person_from_handle(handle)
        name = name_displayer.display(person)
        with DbTxn(_("Edit Person (%s)") % name, database):
            link_gramps_fs_id(database, person, fsid)

    def cb_search_person(self, obj: Any, handle: PersonHandle) -> None:
        """
        Search for a person on FamilySearch in the browser.
        """
        database = self.dbstate.db
        display_url(get_search_url(database, database.get_person_from_handle(handle)))

    def cb_open_person(self, obj: Any, fsid: str) -> None:
        """
        Open the page of a person in the tree of FamilySearch in the browser.
        """
        language = glocale.language[0][:2]
        display_url(_PERSON_URL % (language, quote(fsid, safe="")))

    def _select_person(
        self,
        handle: PersonHandle,
        family_handle: FamilyHandle | None,
        parent_family: FamilyHandle | None,
    ) -> None:
        """
        Show a person with the given family and parents. Unless it is the couple
        already shown, the family the home person descends from comes first.
        """
        if family_handle != self.family_handle:
            person = self.dbstate.db.get_person_from_handle(handle)
            family_handle = self._get_direct_family(person) or family_handle
        if parent_family:
            self.parent_families[handle] = parent_family
        self._show_person(handle, family_handle)

    def cb_id_pressed(
        self, obj: Any, event: Gdk.Event, gramps_id: PersonGrampsID
    ) -> bool:
        """
        Copy the ID of a person to the clipboard.
        """
        if event.button != _LEFT_BUTTON:
            return False
        if event.type == Gdk.EventType.BUTTON_PRESS:
            text_to_clipboard(gramps_id)
            self.uistate.push_message(
                self.dbstate, _("%s copied to clipboard") % gramps_id
            )
        return True

    def cb_bookmark_pressed(
        self, obj: Any, event: Gdk.Event, handle: PersonHandle
    ) -> bool:
        """
        Remove the bookmark of a person.
        """
        if event.button != _LEFT_BUTTON:
            return False
        if event.type == Gdk.EventType.BUTTON_PRESS:
            self.bookmarks.remove_handles([handle])
            self.build_tree()
        return True

    def cb_press_bookmark_shortcut(self, *obj: Any) -> None:
        """
        Go to, add or remove a bookmark, and show the numbers again. This is
        only used by the Bookmark Shortcuts addon.
        """
        super().cb_press_bookmark_shortcut(*obj)  # type: ignore[misc]
        self.build_tree()

    def add_bookmark(self, *obj: Any) -> None:
        """
        Bookmark the active person, and show the number of the bookmark.
        """
        NavigationView.add_bookmark(self, *obj)
        self.build_tree()

    def edit_bookmarks(self, *obj: Any) -> None:
        """
        Organize the bookmarks, and show their new numbers.
        """
        NavigationView.edit_bookmarks(self, *obj)
        self.build_tree()

    def cb_edit_active(self, *obj: Any) -> None:
        """
        Edit the active person.
        """
        handle = self.get_active()
        if handle:
            self.cb_edit_person(None, handle)

    def cb_edit_person(self, obj: Any, handle: PersonHandle) -> None:
        """
        Open the editor of a person.
        """
        person = self.dbstate.db.get_person_from_handle(handle)
        try:
            EditPerson(self.dbstate, self.uistate, [], person)
        except WindowActiveError:
            pass

    # ---------------------------------------------------------------------
    # Changing relationships
    # ---------------------------------------------------------------------
    def cb_edit_filters(self, *obj: Any) -> None:
        """
        Open the editor of the person filters.
        """
        try:
            FilterEditor("Person", CUSTOM_FILTERS, self.dbstate, self.uistate)
        except WindowActiveError:
            pass

    def _reorder(self, handle: PersonHandle) -> None:
        """
        Change the order of the parents and families of a person.
        """
        try:
            Reorder(self.dbstate, self.uistate, [], handle)
        except WindowActiveError:
            pass

    def _edit_family(
        self, family: Family, callback: Callable[[Family], None] | None = None
    ) -> None:
        """
        Open the editor of a family. The callback gets the saved family.
        """
        try:
            EditFamily(self.dbstate, self.uistate, [], family, callback=callback)
        except WindowActiveError:
            pass

    def _add_parents(self, handle: PersonHandle) -> None:
        """
        Add a new pair of parents to a partner.
        """
        ref = ChildRef()
        ref.ref = handle
        family = Family()
        family.add_child_ref(ref)
        self._edit_family(
            family, lambda saved: self._show_parents(handle, saved.get_handle())
        )

    def _select_parents(self, handle: PersonHandle) -> None:
        """
        Add a partner as a child to an existing family.
        """
        database = self.dbstate.db
        person = database.get_person_from_handle(handle)
        skip = set(
            person.get_family_handle_list() + person.get_parent_family_handle_list()
        )
        select_family = SelectorFactory("Family")
        family = select_family(self.dbstate, self.uistate, skip=skip).run()
        if family:
            self.parent_families[handle] = family.get_handle()
            database.add_child_to_family(
                family, database.get_person_from_handle(handle)
            )

    def _add_partner(
        self, other: PersonHandle, slot: int, complete: bool = False
    ) -> None:
        """
        Add a partner in the given slot, 0 being the father and 1 the mother.

        :param other: handle of the person who gets the partner
        :param complete: add the partner to the family shown, if there is one,
                         and not to a new family
        """
        if complete and self.family_handle:
            family = self.dbstate.db.get_family_from_handle(self.family_handle)
        else:
            family = Family()
            if slot:
                family.set_father_handle(other)
            else:
                family.set_mother_handle(other)
        self._edit_family(
            family, lambda saved: self._show_person(other, saved.get_handle())
        )

    def cb_add_active_partner(self, *obj: Any) -> None:
        """
        Add a new family with the active person as parent.
        """
        handle = self.get_active()
        self._add_partner(handle, 1 - self.couple.index(handle))

    def _select_child(self, couple: _Couple) -> None:
        """
        Add an existing person as a child of the couple.
        """
        family_handle = self.family_handle
        skip = [handle for handle in couple if handle]
        if family_handle:
            family = self.dbstate.db.get_family_from_handle(family_handle)
            skip += [ref.ref for ref in family.get_child_ref_list()]
        select_person = SelectorFactory("Person")
        child = select_person(
            self.dbstate, self.uistate, [], _("Select Child"), skip=skip
        ).run()
        if child:
            self.cb_child_saved(child, family_handle, couple)

    def _add_child(self, couple: _Couple) -> None:
        """
        Add a new person as a child of the couple.
        """
        family_handle = self.family_handle
        name = Name()
        # the editor requires a surname
        name.add_surname(Surname())
        name.set_primary_surname(0)
        if couple[0]:
            preset_name(self.dbstate.db.get_person_from_handle(couple[0]), name)
        person = Person()
        person.set_primary_name(name)
        try:
            EditPerson(
                self.dbstate,
                self.uistate,
                [],
                person,
                callback=lambda child: self.cb_child_saved(
                    child, family_handle, couple
                ),
            )
        except WindowActiveError:
            pass

    def cb_child_saved(
        self, child: Person, family_handle: FamilyHandle | None, couple: _Couple
    ) -> None:
        """
        Add a saved person to the family, creating it for a single person.
        """
        database = self.dbstate.db
        with DbTxn(_("Add Child to Family"), database) as trans:
            if family_handle:
                family = database.get_family_from_handle(family_handle)
            else:
                family = Family()
                family.set_father_handle(couple[0])
                family.set_mother_handle(couple[1])
                family_handle = database.add_family(family, trans)
                for handle in filter(None, couple):
                    parent = database.get_person_from_handle(handle)
                    parent.add_family_handle(family_handle)
                    database.commit_person(parent, trans)
            ref = ChildRef()
            ref.ref = child.get_handle()
            family.add_child_ref(ref)
            child.add_parent_family_handle(family_handle)
            database.commit_person(child, trans)
            database.commit_family(family, trans)
