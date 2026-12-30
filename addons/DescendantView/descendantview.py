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
Descendant View

The descendants of the active person in a table, one generation indented below
the other, with the children below the parent they were born to.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from html import escape
from typing import Any, NamedTuple

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import Gdk
from gi.repository import Gtk

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.datehandler import get_date
from gramps.gen.db.base import DbReadBase
from gramps.gen.dbstate import DbState
from gramps.gen.lib import ChildRefType, EventType, Person
from gramps.gen.plug import PluginData
from gramps.gen.types import PersonHandle
from gramps.gui.displaystate import DisplayState
from gramps.gui.uimanager import ActionGroup
from gramps.gui.utils import is_right_click
from gramps.gui.views.listview import MARKUP
from gramps.gui.views.treemodels.peoplemodel import PeopleBaseModel
from gramps.plugins.lib.libpersonview import BasePersonView

try:
    _trans = glocale.get_addon_translator(__file__)
except ValueError:
    # the addon is not translated to this language
    _trans = glocale.translation
_ = _trans.sgettext

# non-breaking spaces before the name in an export, for each generation
_INDENT = "\u00a0" * 5

# types of the events in the columns added to those of the people views
_EVENT_COLUMNS = (
    (EventType.CHRISTEN, EventType.BAPTISM),
    (EventType.BURIAL,),
)

# columns of the model after the ones that can be shown
_CHRISTENING = len(BasePersonView.COLUMNS)
_BURIAL = _CHRISTENING + 1
_HANDLE = _BURIAL + 1
_PLAIN_NAME = _BURIAL + 2
_COLOR = _BURIAL + 3


# handles of the people from the first row to another one
Branch = tuple[PersonHandle | None, ...]


# -------------------------------------------------------------------------
#
# Row
#
# -------------------------------------------------------------------------
class Row(NamedTuple):
    """
    A line of the table.
    """

    generation: int  # a spouse has the one of the descendant
    handle: PersonHandle | None  # None for an unknown spouse
    is_spouse: bool


# -------------------------------------------------------------------------
#
# Functions collecting the data to show
#
# -------------------------------------------------------------------------
def get_rows(db: DbReadBase, handle: PersonHandle) -> list[Row]:
    """
    Return a person and all descendants. Each one is followed by the spouses,
    and each spouse by the children of the two. Stepchildren of the descendant
    are left out, because they are not descendants.
    """
    rows: list[Row] = []

    def add_person(
        handle: PersonHandle, generation: int, ancestors: frozenset[PersonHandle]
    ) -> None:
        """Add a descendant with the spouses and children."""
        rows.append(Row(generation, handle, False))
        if handle in ancestors:
            # wrong data, somebody is among the own ancestors
            return
        ancestors |= {handle}
        person = db.get_person_from_handle(handle)
        for family_handle in person.get_family_handle_list():
            family = db.get_family_from_handle(family_handle)
            is_father = family.get_father_handle() == handle
            if is_father:
                spouse = family.get_mother_handle()
            else:
                spouse = family.get_father_handle()
            children = [
                ref.ref
                for ref in family.get_child_ref_list()
                if (
                    ref.get_father_relation()
                    if is_father
                    else ref.get_mother_relation()
                )
                not in (ChildRefType.NONE, ChildRefType.STEPCHILD)
            ]
            if spouse or children:
                rows.append(Row(generation, spouse or None, True))
            for child in children:
                add_person(child, generation + 1, ancestors)

    add_person(handle, 1, frozenset())
    return rows


def get_event_date(db: DbReadBase, person: Person, types: tuple[int, ...]) -> str:
    """
    Return the date of the first dated event having one of the types.
    """
    for ref in person.get_primary_event_ref_list():
        event = db.get_event_from_handle(ref.ref)
        if event.get_type() in types:
            date = get_date(event)
            if date:
                return date
    return ""


# -------------------------------------------------------------------------
#
# PersonColumns
#
# -------------------------------------------------------------------------
class PersonColumns(PeopleBaseModel):
    """
    Provides the contents of the columns of the people views.
    """

    # values are not cached, because each one is only used once
    _in_build = True


# -------------------------------------------------------------------------
#
# DescendantModel
#
# -------------------------------------------------------------------------
class DescendantModel(Gtk.TreeStore):
    """
    The rows of the table, with the methods that a list view needs. The spouses are
    below the person, and the children below the spouse.
    """

    # a selected row does not become the active person
    dont_change_active = True

    COL_GENDER_COLOR = _COLOR + 1
    COL_GENDER_SYMBOL = _COLOR + 2
    COL_TAG_COLORS = _COLOR + 3

    def __init__(
        self, db: DbReadBase, handle: PersonHandle | None, columns: list[int]
    ) -> None:
        """
        Create the rows for a person, or none.

        :param columns: the columns shown, only these are filled
        """
        count = self.COL_TAG_COLORS + 1
        Gtk.TreeStore.__init__(self, *[str] * count)
        self.people_count = db.get_number_of_people()
        self.row_count = 0
        if not handle:
            return
        people = PersonColumns(db)
        # the last row of each level, starting with the parent of the first one
        parents: list[Gtk.TreeIter | None] = [None]
        for row in get_rows(db, handle):
            prefix = "+" if row.is_spouse else f"{row.generation}-"
            values: list[str | None] = [""] * count
            values[_HANDLE] = row.handle
            name = _("Unknown")
            if row.handle:
                data = db.get_raw_person_data(row.handle)
                person = db.get_person_from_handle(row.handle)
                name = people.column_name(data)
                for column in columns:
                    if column < _CHRISTENING:
                        values[column] = people.fmap[column](data)
                    else:
                        types = _EVENT_COLUMNS[column - _CHRISTENING]
                        values[column] = escape(get_event_date(db, person, types))
                values[_COLOR] = people.column_tag_color(data)
                values[self.COL_GENDER_COLOR] = people.column_gender_color(data)
                values[self.COL_GENDER_SYMBOL] = people.column_gender_symbol(data)
                values[self.COL_TAG_COLORS] = people.column_tag_colors(data)
            values[BasePersonView.COL_NAME] = prefix + name
            values[_PLAIN_NAME] = name
            level = 2 * (row.generation - 1) + row.is_spouse
            parents[level + 1 :] = [self.append(parents[level], values)]
            self.row_count += 1

    def destroy(self) -> None:
        """
        Do nothing, there is nothing that prevents garbage collection.
        """

    def color_column(self) -> int:
        """
        Return the column with the color of the tag.
        """
        return _COLOR

    def get_handle_from_iter(self, iter_: Gtk.TreeIter) -> PersonHandle | None:
        """
        Return the handle of the person in a row, None for an unknown spouse.
        """
        return self.get_value(iter_, _HANDLE)

    def get_branch(self, iter_: Gtk.TreeIter) -> Branch:
        """
        Return the handles from the first row to the given one, which identify the
        row even if somebody descends in two ways, or if the table is rebuilt.
        """
        handles = []
        parent: Gtk.TreeIter | None = iter_
        while parent:
            handles.append(self.get_handle_from_iter(parent))
            parent = self.iter_parent(parent)
        return tuple(reversed(handles))

    def get_iters(self) -> list[Gtk.TreeIter]:
        """
        Return all rows from top to bottom, including those in closed branches.
        """
        iters: list[Gtk.TreeIter] = []
        self.foreach(lambda model, path, iter_: iters.append(iter_.copy()))
        return iters

    def get_flat_copy(self) -> Gtk.ListStore:
        """
        Return the rows as a list with indented names.
        """
        flat = Gtk.ListStore(*[str] * self.get_n_columns())
        for iter_ in self.get_iters():
            values = list(self[iter_])
            generations, is_spouse = divmod(self.iter_depth(iter_), 2)
            values[BasePersonView.COL_NAME] = (
                _INDENT * generations
                + "\u00a0" * is_spouse
                + values[BasePersonView.COL_NAME]
            )
            flat.append(values)
        return flat

    def displayed(self) -> int:
        """
        Return the number of rows.
        """
        return self.row_count

    def total(self) -> int:
        """
        Return the number of people in the database.
        """
        return self.people_count


# -------------------------------------------------------------------------
#
# DescendantView
#
# -------------------------------------------------------------------------
class DescendantView(BasePersonView):
    """
    View showing the descendants of the active person in a table.

    It works like the other views of people, but the rows have a fixed order, and
    selecting one does not make the person active, because that would replace the
    rows.
    """

    COLUMNS = BasePersonView.COLUMNS + [
        (_("Christening"), MARKUP, None),
        (_("Burial"), MARKUP, None),
    ]
    # default setting with visible columns, order of the col, and their size
    CONFIGSETTINGS = (
        (
            "columns.visible",
            [
                BasePersonView.COL_NAME,
                BasePersonView.COL_GEN,
                BasePersonView.COL_BDAT,
                _CHRISTENING,
                BasePersonView.COL_DDAT,
                _BURIAL,
            ],
        ),
        (
            "columns.rank",
            [
                BasePersonView.COL_NAME,
                BasePersonView.COL_ID,
                BasePersonView.COL_GEN,
                BasePersonView.COL_BDAT,
                BasePersonView.COL_BPLAC,
                _CHRISTENING,
                BasePersonView.COL_DDAT,
                BasePersonView.COL_DPLAC,
                _BURIAL,
                BasePersonView.COL_SPOUSE,
                BasePersonView.COL_PARENTS,
                BasePersonView.COL_MARRIAGES,
                BasePersonView.COL_CHILDREN,
                BasePersonView.COL_TODO,
                BasePersonView.COL_PRIV,
                BasePersonView.COL_TAGS,
                BasePersonView.COL_CHAN,
            ],
        ),
        (
            "columns.size",
            [400, 75, 75, 125, 175, 100, 125, 175, 100]
            + [100, 30, 30, 30, 30, 30, 100, 100],
        ),
        ("interface.person-gender-colors", True),
        ("interface.person-show-tags", False),
        ("interface.person-gender-symbols", False),
    )

    # the menu of the people views, with a section above the others
    additional_ui = BasePersonView.additional_ui[:-1] + [
        BasePersonView.additional_ui[-1].replace(
            '<menu id="Popup">',
            """<menu id="Popup">
      <section>
        <item>
          <attribute name="action">win.GoToFather</attribute>
          <attribute name="label">%s</attribute>
        </item>
        <item>
          <attribute name="action">win.GoToMother</attribute>
          <attribute name="label">%s</attribute>
        </item>
      </section>""" % (_("Go to Father"), _("Go to Mother")),
        ),
        # these are translated by Gramps
        """
      <section id="PopUpTree">
        <item>
          <attribute name="action">win.OpenAllNodes</attribute>
          <attribute name="label" translatable="yes">Expand all Nodes</attribute>
        </item>
        <item>
          <attribute name="action">win.CloseAllNodes</attribute>
          <attribute name="label" translatable="yes">Collapse all Nodes</attribute>
        </item>
      </section>
    """,
    ]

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
        # person whose descendants are shown
        self.root_handle: PersonHandle | None = None
        # rows whose branches are closed, the others are open
        self.closed: set[Branch] = set()
        BasePersonView.__init__(
            self,
            pdata,
            dbstate,
            uistate,
            _("Descendant"),
            DescendantModel,
            nav_group=nav_group,
        )

    def get_config_name(self) -> str:
        """
        Return the name that the widths of the columns are saved with.
        """
        return __name__

    def get_viewtype_stock(self) -> str:
        """
        Return the icon of this view in the category.
        """
        return "gramps-tree-select"

    def get_default_gramplets(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """
        Return no gramplets, because they do not follow the selected row.
        """
        return ((), ())

    def build_widget(self) -> Gtk.Widget:
        """
        Build the table.
        """
        widget = BasePersonView.build_widget(self)
        # typing finds the names without the indentation
        self.list.set_search_column(_PLAIN_NAME)
        self.list.connect("row-activated", self.cb_row_activated)
        self.list.connect("row-collapsed", self.cb_row_collapsed)
        self.list.connect("row-expanded", self.cb_row_expanded)
        return widget

    def sidebar_toggled(self, active: bool, data: Any = None) -> None:
        """
        Keep the search bar hidden, because the rows are not filtered.
        """
        self.search_bar.hide()

    def define_actions(self) -> None:
        """
        Define the actions of the view.
        """
        BasePersonView.define_actions(self)
        self.action_list.extend(
            [
                ("OpenAllNodes", self.open_all_nodes),
                ("CloseAllNodes", self.close_all_nodes),
            ]
        )
        self.father_action = ActionGroup(name=self.title + "/Father")
        self.father_action.add_actions([("GoToFather", self.cb_go_to_father)])
        self.mother_action = ActionGroup(name=self.title + "/Mother")
        self.mother_action.add_actions([("GoToMother", self.cb_go_to_mother)])
        self._add_action_group(self.father_action)
        self._add_action_group(self.mother_action)

    # ---------------------------------------------------------------------
    # Navigation
    # ---------------------------------------------------------------------
    def goto_handle(self, handle: PersonHandle) -> None:
        """
        Show the descendants of the given person.
        """
        if handle != self.root_handle:
            self.build_tree()

    def cb_row_activated(
        self, table: Gtk.TreeView, path: Gtk.TreePath, column: Gtk.TreeViewColumn
    ) -> None:
        """
        Show the descendants of the person double clicked.
        """
        self.change_active(self.model[path][_HANDLE])

    def _get_parents(self) -> tuple[PersonHandle | None, PersonHandle | None]:
        """
        Return the father and the mother of the person in the selected row.
        """
        handle = self.first_selected()
        if handle:
            person = self.dbstate.db.get_person_from_handle(handle)
            family_handle = person.get_main_parents_family_handle()
            if family_handle:
                family = self.dbstate.db.get_family_from_handle(family_handle)
                return family.get_father_handle(), family.get_mother_handle()
        return None, None

    def cb_go_to_father(self, *obj: Any) -> None:
        """
        Show the descendants of the father of the selected person.
        """
        self.change_active(self._get_parents()[0])

    def cb_go_to_mother(self, *obj: Any) -> None:
        """
        Show the descendants of the mother of the selected person.
        """
        self.change_active(self._get_parents()[1])

    def set_default_person(self, *obj: Any) -> None:
        """
        Make the selected person the home person.
        """
        handle = self.first_selected()
        if handle:
            self.dbstate.db.set_default_person_handle(handle)

    def selected_handles(self) -> list[PersonHandle]:
        """
        Return the selected people. Somebody descending in two ways has several
        rows, but is only returned once.
        """
        return list(dict.fromkeys(BasePersonView.selected_handles(self)))

    # ---------------------------------------------------------------------
    # Branches
    # ---------------------------------------------------------------------
    def cb_row_collapsed(
        self, table: Gtk.TreeView, iter_: Gtk.TreeIter, path: Gtk.TreePath
    ) -> None:
        """
        Remember that the branch is closed.
        """
        self.closed.add(self.model.get_branch(iter_))

    def cb_row_expanded(
        self, table: Gtk.TreeView, iter_: Gtk.TreeIter, path: Gtk.TreePath
    ) -> None:
        """
        Open the branches inside as well, except those that were closed before.
        """
        self.closed.discard(self.model.get_branch(iter_))
        child = self.model.iter_children(iter_)
        while child:
            if self.model.get_branch(child) not in self.closed:
                table.expand_row(self.model.get_path(child), False)
            child = self.model.iter_next(child)

    def open_all_nodes(self, *obj: Any) -> None:
        """
        Open all branches.
        """
        self.closed.clear()
        BasePersonView.open_all_nodes(self, *obj)

    def close_all_nodes(self, *obj: Any) -> None:
        """
        Close the branches of all people. Those of the spouses stay open, so that
        opening the one of a person shows the children.
        """
        for iter_ in self.model.get_iters():
            is_spouse = self.model.iter_depth(iter_) % 2
            if self.model.iter_has_child(iter_) and not is_spouse:
                self.closed.add(self.model.get_branch(iter_))
        BasePersonView.close_all_nodes(self, *obj)

    # ---------------------------------------------------------------------
    # Mouse
    # ---------------------------------------------------------------------
    def column_clicked(self, obj: Gtk.TreeViewColumn, data: int) -> None:
        """
        Do nothing, because sorting would separate the families.
        """

    def _button_press(self, obj: Gtk.TreeView, event: Gdk.Event) -> bool:
        """
        Open the menu for the row clicked with the right button. A double click
        activates the row.
        """
        if event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
            return False
        if is_right_click(event) and self.dbstate.is_open():
            found = self.list.get_path_at_pos(int(event.x), int(event.y))
            if found and not self.selection.path_is_selected(found[0]):
                self.list.set_cursor(found[0])
            father, mother = self._get_parents()
            self.uimanager.set_actions_sensitive(self.father_action, bool(father))
            self.uimanager.set_actions_sensitive(self.mother_action, bool(mother))
        return BasePersonView._button_press(self, obj, event)

    # ---------------------------------------------------------------------
    # Export
    # ---------------------------------------------------------------------
    def write_tabbed_file(self, name: str, type: int) -> None:
        """
        Export all rows as a list, because a tree has a column for each level.
        """
        model = self.model
        self.model = model.get_flat_copy()
        try:
            BasePersonView.write_tabbed_file(self, name, type)
        finally:
            self.model = model

    # ---------------------------------------------------------------------
    # Building the display
    # ---------------------------------------------------------------------
    def object_build(self, *args: Any) -> None:
        """
        Redraw the view now, or when it is shown again.
        """
        self.dirty = True
        if self.active:
            self.bookmarks.redraw()
            self.build_tree()

    # any change can add or remove descendants
    row_add = row_update = row_delete = related_update = object_build

    def build_tree(
        self, force_sidebar: bool = False, preserve_col: bool = True
    ) -> None:
        """
        Rebuild the table for the active person, keeping the selected row if the
        person is the same as before.
        """
        if not self.active:
            self.dirty = True
            return
        if self.list.get_columns()[0].get_width() > 0:
            self.list.save_column_info(self.list)
        db = self.dbstate.db
        handle = self.get_active()
        if not (handle and db.has_person_handle(handle)):
            handle = None
        selected: Branch = (handle,)
        if handle == self.root_handle:
            path = self.list.get_cursor()[0]
            if path:
                selected = self.model.get_branch(self.model.get_iter(path))
        self.root_handle = handle
        self.dirty = False

        self.model = self.make_model(
            db,
            handle,
            [column for shown, column, _size in self.column_order() if shown],
        )
        self.build_columns(preserve_col)
        self.list.restore_column_size()
        self.list.set_model(self.model)
        # setting the model chooses another column
        self.list.set_search_column(_PLAIN_NAME)
        if handle:
            if (handle,) not in self.closed:
                self.list.expand_row(Gtk.TreePath.new_first(), False)
            self._select_branch(selected)
        self.uistate.show_filter_results(
            self.dbstate, self.model.displayed(), self.model.total()
        )

    def _select_branch(self, selected: Branch) -> None:
        """
        Select a row, or another one of the same person if it does not exist any
        more, or the first row.
        """
        path = Gtk.TreePath.new_first()
        for iter_ in self.model.get_iters():
            branch = self.model.get_branch(iter_)
            if branch == selected:
                path = self.model.get_path(iter_)
                break
            if branch[-1] and branch[-1] == selected[-1]:
                path = self.model.get_path(iter_)
        parent = path.copy()
        if parent.up() and parent.get_depth():
            self.list.expand_to_path(parent)
        self.list.set_cursor(path)
