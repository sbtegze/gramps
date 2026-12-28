#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2000-2007  Donald N. Allingham
# Copyright (C) 2010       Michiel D. Nauta
# Copyright (C) 2010       Jakim Friant
# Copyright (C) 2026       sbtegze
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
Provide merge capabilities for persons.
"""

# -------------------------------------------------------------------------
#
# Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import Gtk, Pango

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.const import URL_MANUAL_SECT3
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.errors import MergeError
from gramps.gen.lib import MediaRef, Person
from gramps.gen.merge.personcomparison import (
    LEFT,
    RIGHT,
    MergeItem,
    MergeSection,
    PersonComparison,
)
from gramps.gen.types import PersonHandle
from gramps.gen.utils.file import media_path_full
from gramps.gen.utils.thumbnails import get_thumbnail_image

from ..dialog import ErrorDialog, WarningDialog
from ..display import display_help
from ..managedwindow import ManagedWindow

if TYPE_CHECKING:
    from gramps.gen.dbstate import DbState

    from ..displaystate import DisplayState

_ = glocale.translation.sgettext

# -------------------------------------------------------------------------
#
# Gramps constants
#
# -------------------------------------------------------------------------
WIKI_HELP_PAGE = URL_MANUAL_SECT3
WIKI_HELP_SEC = _("Merge_People", "manual")

SPACING = 6
INDENT = 24
INDICATOR_SIZE = 18


# -------------------------------------------------------------------------
#
# MergePerson
#
# -------------------------------------------------------------------------
class MergePerson(ManagedWindow):
    """
    Displays the data of two persons side by side and combines the persons into
    one, which consists of the data chosen.
    """

    def __init__(
        self,
        dbstate: DbState,
        uistate: DisplayState,
        track: list,
        handle1: PersonHandle,
        handle2: PersonHandle,
        cb_update: Callable[[], None] | None = None,
    ) -> None:
        """
        Open the window.

        :param dbstate: The database state.
        :type dbstate: DbState
        :param uistate: The display state.
        :type uistate: DisplayState
        :param track: The track of the parent window.
        :type track: list
        :param handle1: The handle of the person on the left side.
        :type handle1: PersonHandle
        :param handle2: The handle of the person on the right side.
        :type handle2: PersonHandle
        :param cb_update: Called after the merge.
        :type cb_update: Callable[[], None] | None
        """
        ManagedWindow.__init__(self, uistate, track, self.__class__)
        self.database = dbstate.db
        self.update = cb_update
        self.comparison = PersonComparison(
            self.database,
            self.database.get_person_from_handle(handle1),
            self.database.get_person_from_handle(handle2),
        )
        self.survivor_buttons: list[Gtk.RadioButton] = []
        self.id_buttons: list[Gtk.RadioButton] = []
        self.single_buttons: dict[str, list[Gtk.RadioButton]] = {}
        self.item_buttons: dict[MergeItem, Gtk.CheckButton] = {}
        # The buttons to make an alternate name of the name not preferred
        self.name_buttons: dict[int, Gtk.CheckButton] = {}

        self.set_window(self.__create_dialog(), None, _("Merge People"))
        self.setup_configs("interface.merge-person", 900, 700)
        self.__set_defaults(LEFT)
        self.show()

    def build_menu_names(self, obj: object) -> tuple[str, None]:
        """
        Return the name of the window for the Windows menu.

        :param obj: Not used.
        :type obj: object
        :returns: The name of the window and that of its submenu.
        :rtype: tuple[str, None]
        """
        return (_("Merge People"), None)

    # ---------------------------------------------------------------------
    # Widgets
    # ---------------------------------------------------------------------
    def __create_dialog(self) -> Gtk.Dialog:
        """
        Create the window.

        :returns: The window.
        :rtype: Gtk.Dialog
        """
        dialog = Gtk.Dialog()
        for label, callback in (
            (_("_Help"), self.cb_help),
            (_("_Cancel"), self.close),
            (_("_Merge"), self.cb_merge),
        ):
            button = Gtk.Button.new_with_mnemonic(label)
            button.connect("clicked", callback)
            dialog.get_action_area().add(button)
        dialog.get_action_area().set_child_secondary(
            dialog.get_action_area().get_children()[0], True
        )

        header = self.__create_grid()
        for side in (LEFT, RIGHT):
            header.attach(self.__create_header(side), side, 0, 1, 1)

        grid = self.__create_grid()
        line = 0
        for section in self.comparison.sections:
            title = self.__create_label(section.title, bold=True)
            title.set_margin_top(SPACING)
            grid.attach(title, LEFT, line, 2, 1)
            line = self.__add_rows(grid, section, line + 1)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.add(grid)
        content = dialog.get_content_area()
        content.pack_start(header, False, True, 0)
        content.pack_start(Gtk.Separator(), False, True, 0)
        content.pack_start(scrolled, True, True, 0)
        return dialog

    @staticmethod
    def __create_grid() -> Gtk.Grid:
        """
        Create a grid with two columns of the same width.

        :returns: The grid.
        :rtype: Gtk.Grid
        """
        grid = Gtk.Grid()
        grid.set_column_homogeneous(True)
        grid.set_column_spacing(2 * SPACING)
        grid.set_row_spacing(SPACING)
        grid.set_border_width(2 * SPACING)
        return grid

    @staticmethod
    def __create_label(text: str, bold: bool = False) -> Gtk.Label:
        """
        Create a label that wraps its text.

        :param text: The text.
        :type text: str
        :param bold: Whether to show the text in bold.
        :type bold: bool
        :returns: The label.
        :rtype: Gtk.Label
        """
        label = Gtk.Label(label=text)
        label.set_xalign(0)
        label.set_line_wrap(True)
        label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        if bold:
            attributes = Pango.AttrList()
            attributes.insert(Pango.attr_weight_new(Pango.Weight.BOLD))
            label.set_attributes(attributes)
        return label

    def __create_header(self, side: int) -> Gtk.Box:
        """
        Create the buttons that choose the surviving record and the ID.

        :param side: The side of the person.
        :type side: int
        :returns: The box of the buttons.
        :rtype: Gtk.Box
        """
        person = self.comparison.persons[side]
        survivor = Gtk.RadioButton.new_from_widget(
            self.survivor_buttons[LEFT] if side else None
        )
        survivor.add(self.__create_label(name_displayer.display(person), bold=True))
        survivor.set_tooltip_text(
            _(
                "The person that is kept. Choosing the other person resets all "
                "choices below."
            )
        )
        survivor.connect("toggled", self.cb_survivor_toggled, side)
        self.survivor_buttons.append(survivor)

        id_button = Gtk.RadioButton.new_with_label_from_widget(
            self.id_buttons[LEFT] if side else None, person.get_gramps_id()
        )
        id_button.set_tooltip_text(_("The Gramps ID that is kept"))
        id_button.set_margin_start(INDENT)
        self.id_buttons.append(id_button)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACING)
        box.add(survivor)
        box.add(id_button)
        return box

    def __add_rows(self, grid: Gtk.Grid, section: MergeSection, line: int) -> int:
        """
        Add the rows of a section to the grid. Items that are the same for both
        persons get an equals sign instead of a button.

        :param grid: The grid.
        :type grid: Gtk.Grid
        :param section: The section.
        :type section: MergeSection
        :param line: The first free line of the grid.
        :type line: int
        :returns: The next free line of the grid.
        :rtype: int
        """
        for row in section.rows:
            for side, item in enumerate(row.items):
                if row.is_same():
                    box = Gtk.Box(spacing=SPACING)
                    sign = Gtk.Label()
                    sign.set_markup('<span size="x-large" weight="bold">=</span>')
                    sign.set_size_request(INDICATOR_SIZE, -1)
                    box.add(sign)
                    box.add(self.__create_item_box(section, item))
                    grid.attach(box, side, line, 1, 1)
                    continue
                if section.single:
                    buttons = self.single_buttons.setdefault(section.name, [])
                    button = Gtk.RadioButton.new_from_widget(
                        buttons[LEFT] if buttons else None
                    )
                    buttons.append(button)
                    if section.name == "primary_name":
                        button.connect("toggled", self.cb_name_toggled, side)
                elif item:
                    button = Gtk.CheckButton()
                    self.item_buttons[item] = button
                    if item.index == -1:
                        self.name_buttons[side] = button
                    elif section.name in ("parent_family_list", "family_list"):
                        button.set_tooltip_text(
                            _(
                                "If this is not chosen, the person is removed "
                                "from the family."
                            )
                        )
                else:
                    continue
                button.add(self.__create_item_box(section, item))
                button.set_valign(Gtk.Align.START)
                button.connect("toggled", self.cb_button_toggled)
                self.cb_button_toggled(button)
                grid.attach(button, side, line, 1, 1)
            line += 1
        return line

    def __create_item_box(
        self, section: MergeSection, item: MergeItem | None
    ) -> Gtk.Box:
        """
        Create the content of the button of an item.

        :param section: The section of the item.
        :type section: MergeSection
        :param item: The item, or ``None`` if it is missing.
        :type item: MergeItem | None
        :returns: The box with the text and the picture of the item.
        :rtype: Gtk.Box
        """
        text = item.text if item and item.text else "–"
        if item and item.kind and not section.single:
            text = f"{item.kind}: {text}"
        box = Gtk.Box(spacing=SPACING)
        if item and isinstance(item.data, MediaRef):
            media = self.database.get_media_from_handle(item.data.ref)
            box.add(
                Gtk.Image.new_from_pixbuf(
                    get_thumbnail_image(
                        media_path_full(self.database, media.get_path()),
                        media.get_mime_type(),
                        item.data.get_rectangle(),
                    )
                )
            )
        box.add(self.__create_label(text))
        return box

    # ---------------------------------------------------------------------
    # Choices
    # ---------------------------------------------------------------------
    def __set_defaults(self, survivor: int) -> None:
        """
        Set all buttons as suggested for a surviving record.

        :param survivor: The side of the surviving record.
        :type survivor: int
        """
        choices = self.comparison.get_default_choices(survivor)
        self.id_buttons[choices.gramps_id].set_active(True)
        for item, button in self.item_buttons.items():
            button.set_active(item not in choices.dropped)
        for name, side in choices.single.items():
            if name in self.single_buttons:
                self.single_buttons[name][side].set_active(True)
        self.__update_name_buttons()

    def __update_name_buttons(self) -> None:
        """
        Only offer the name that is not preferred as an alternate name.
        """
        for side, button in self.name_buttons.items():
            preferred = self.single_buttons["primary_name"][side].get_active()
            button.set_sensitive(not preferred)
            button.set_opacity(0 if preferred else 1)

    def cb_survivor_toggled(self, button: Gtk.RadioButton, side: int) -> None:
        """
        Set the defaults when another surviving record is chosen.

        :param button: The button of the record.
        :type button: Gtk.RadioButton
        :param side: The side of the record.
        :type side: int
        """
        if button.get_active():
            self.__set_defaults(side)

    def cb_name_toggled(self, button: Gtk.RadioButton, side: int) -> None:
        """
        Offer the other name as an alternate name when a name is preferred.

        :param button: The button of the name.
        :type button: Gtk.RadioButton
        :param side: The side of the name.
        :type side: int
        """
        if button.get_active():
            other = self.name_buttons.get(1 - side)
            if other:
                other.set_active(True)
            self.__update_name_buttons()

    @staticmethod
    def cb_button_toggled(button: Gtk.ToggleButton) -> None:
        """
        Dim the items that are not chosen.

        :param button: The button of the item.
        :type button: Gtk.ToggleButton
        """
        context = button.get_child().get_style_context()
        if button.get_active():
            context.remove_class("dim-label")
        else:
            context.add_class("dim-label")

    # ---------------------------------------------------------------------
    # Actions
    # ---------------------------------------------------------------------
    def cb_help(self, _button: Gtk.Button) -> None:
        """
        Display the relevant portion of the Gramps manual.

        :param _button: Not used.
        :type _button: Gtk.Button
        """
        display_help(webpage=WIKI_HELP_PAGE, section=WIKI_HELP_SEC)

    def cb_merge(self, _button: Gtk.Button) -> None:
        """
        Merge the persons as chosen.

        :param _button: Not used.
        :type _button: Gtk.Button
        """
        survivor = int(self.survivor_buttons[RIGHT].get_active())
        choices = self.comparison.get_default_choices(survivor)
        choices.gramps_id = int(self.id_buttons[RIGHT].get_active())
        for name, buttons in self.single_buttons.items():
            choices.single[name] = int(buttons[RIGHT].get_active())
        for item, button in self.item_buttons.items():
            if button.get_active():
                choices.dropped.discard(item)
            else:
                choices.dropped.add(item)

        self.uistate.set_busy_cursor(True)
        try:
            query = self.comparison.create_query(choices)
            if not query.execute():
                WarningDialog(
                    _("Warning"),
                    _(
                        "The persons have been merged.\nHowever, the families "
                        "for this merge were too complex to automatically "
                        "handle.  We recommend that you go to Relationships "
                        "view and see if additional manual merging of families "
                        "is necessary."
                    ),
                    parent=self.window,
                )
            # Add the selected handle to history so that when merge is complete,
            # phoenix is the selected row.
            phoenix: Person = self.comparison.persons[survivor]
            self.uistate.set_active(phoenix.get_handle(), "Person")
        except MergeError as err:
            ErrorDialog(_("Cannot merge people"), str(err), parent=self.window)
        self.uistate.set_busy_cursor(False)
        self.close()
        if self.update:
            self.update()
