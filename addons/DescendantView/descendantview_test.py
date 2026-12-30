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
Unittest for the descendant view
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import csv
import os
import tempfile
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import Gtk

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.dbstate import DbState
from gramps.gen.lib import (
    ChildRef,
    ChildRefType,
    Date,
    Event,
    EventRef,
    EventType,
    Family,
    Person,
    Surname,
    Tag,
)
from gramps.gen.types import PersonHandle
from gramps.gui.displaystate import History
from descendantview import DescendantView

_ = glocale.translation.sgettext


# -------------------------------------------------------------------------
#
# TestDescendantView
#
# -------------------------------------------------------------------------
class TestDescendantView(unittest.TestCase):
    """
    Tests for the descendant view.
    """

    def setUp(self) -> None:
        """
        Create the view of an empty database.
        """
        self.dbstate = DbState()
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.dbstate.change_database(self.db)
        uistate = MagicMock(window=Gtk.Window())
        self.history = History(self.dbstate, "Person")
        uistate.get_history = lambda *args: self.history
        uistate.get_active = lambda *args: self.history.present()
        pdata: Any = SimpleNamespace(id="descendantview", category=("People", "People"))
        self.view = DescendantView(pdata, self.dbstate, uistate)
        # the table is destroyed with its container
        self.widget = self.view.build_widget()
        # the columns may have been saved by the program
        self.view._config.reset("columns.visible")
        self.view.active = True
        self.history.connect("active-changed", self.view.goto_active)

    def tearDown(self) -> None:
        """
        Close the database.
        """
        self.view.active = False
        self.db.close()

    def person(
        self, name: str, *events: tuple[int, int], gender: int = Person.MALE
    ) -> PersonHandle:
        """Store a person having (type, year) events, 0 for no date."""
        person = Person()
        person.set_gender(gender)
        person.get_primary_name().set_first_name(name)
        person.get_primary_name().add_surname(Surname())
        with DbTxn("test", self.db) as trans:
            for etype, year in events:
                event = Event()
                event.set_type(etype)
                if year:
                    event.set_date_object(Date(year))
                self.db.add_event(event, trans)
                ref = EventRef()
                ref.ref = event.handle
                person.add_event_ref(ref)
            self.db.set_birth_death_index(person)
            self.db.add_person(person, trans)
        return person.handle

    def family(
        self,
        father: PersonHandle | None,
        mother: PersonHandle | None,
        *children: PersonHandle,
        relation: int = ChildRefType.BIRTH,
    ) -> None:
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
            for handle in (father, mother):
                if handle:
                    person = self.db.get_person_from_handle(handle)
                    person.add_family_handle(family.handle)
                    self.db.commit_person(person, trans)
            for handle in children:
                person = self.db.get_person_from_handle(handle)
                person.add_parent_family_handle(family.handle)
                self.db.commit_person(person, trans)

    def names(self) -> list[str]:
        """
        Return the first column, with a dot for each space of the indentation.
        """
        return [
            row[0].replace("\u00a0", ".").replace(", ", "").strip()
            for row in self.view.model.get_flat_copy()
        ]

    def test_children_below_their_parents(self) -> None:
        """
        Every child is below the spouse it was born to, one level deeper.
        """
        root = self.person("Root")
        wife1, wife2 = self.person("Wife1"), self.person("Wife2")
        child1, child2 = self.person("Child1"), self.person("Child2")
        self.family(root, wife1, child1)
        self.family(root, wife2, child2)
        self.family(self.person("Husband"), child1, self.person("Grandchild"))
        self.history.push(root)
        self.assertEqual(
            self.names(),
            [
                "1-Root",
                ".+Wife1",
                ".....2-Child1",
                "......+Husband",
                "..........3-Grandchild",
                ".+Wife2",
                ".....2-Child2",
            ],
        )

    def test_unknown_spouse(self) -> None:
        """
        Children of an unknown spouse are not below the previous spouse.
        """
        root = self.person("Root")
        self.family(root, self.person("Wife"))
        self.family(root, None, self.person("Child"))
        self.family(root, None)
        self.history.push(root)
        names = self.names()
        self.assertEqual(len(names), 4)
        self.assertTrue(names[2].startswith(".+"))
        self.assertEqual(names[3], ".....2-Child")
        # a new person is selected at the top
        self.assertEqual(self.view.selected_handles(), [root])
        # nobody to edit or to go to
        self.view.list.set_cursor(Gtk.TreePath("0:1"))
        self.assertEqual(self.view.selected_handles(), [])
        self.view.list.row_activated(Gtk.TreePath("0:1"), self.view.list.get_column(0))
        self.assertEqual(self.history.present(), root)

    def test_stepchild(self) -> None:
        """
        A stepchild is a descendant of the other parent only.
        """
        father, mother = self.person("Father"), self.person("Mother")
        child = self.person("Child")
        self.family(father, mother, child, relation=ChildRefType.STEPCHILD)
        self.history.push(father)
        self.assertEqual(self.names(), ["1-Father", ".+Mother"])
        self.history.push(mother)
        self.assertEqual(self.names(), ["1-Mother", ".+Father", ".....2-Child"])

    def test_loop(self) -> None:
        """
        A person among the own descendants does not hang the view.
        """
        root, child = self.person("Root"), self.person("Child")
        self.family(root, None, child)
        self.family(child, None, root)
        self.history.push(root)
        self.assertEqual(self.names()[-1], "..........3-Root")

    def test_dates_and_colors(self) -> None:
        """
        The columns have the dates of their own events.
        """
        root = self.person(
            "Root",
            (EventType.BIRTH, 1800),
            (EventType.CHRISTEN, 0),
            (EventType.BAPTISM, 1801),
            (EventType.DEATH, 1870),
            (EventType.BURIAL, 1871),
        )
        self.family(
            root, self.person("Wife", (EventType.BURIAL, 1880), gender=Person.FEMALE)
        )
        self.history.push(root)
        self.assertEqual(
            [
                [row[column] for column in self.view._config.get("columns.visible")][1:]
                + [row[self.view.model.COL_GENDER_COLOR]]
                for row in self.view.model.get_flat_copy()
            ],
            [
                [_("male"), "1800", "1801", "1870", "1871", "#0000ff"],
                # the burial replaces an unknown death, like in the other views
                [_("female"), "", "", "<i>1880</i>", "1880", "#ff0000"],
            ],
        )

    def test_activated_row(self) -> None:
        """
        A double click shows the descendants of that person.
        """
        root, child = self.person("Root"), self.person("Child")
        self.family(root, None, child)
        self.history.push(root)
        self.view.list.row_activated(
            Gtk.TreePath("0:0:0"), self.view.list.get_column(0)
        )
        self.assertEqual(self.history.present(), child)
        self.assertEqual(self.names(), ["1-Child"])

    def test_edit_selected(self) -> None:
        """
        The person in the selected row is edited, not the active one.
        """
        root, wife = self.person("Root"), self.person("Wife")
        self.family(root, wife)
        self.history.push(root)
        self.view.list.set_cursor(Gtk.TreePath("0:0"))
        with patch("gramps.plugins.lib.libpersonview.EditPerson") as editor:
            self.view.edit()
        self.assertEqual(editor.call_args.args[3].handle, wife)

    def test_selection_after_change(self) -> None:
        """
        The same person stays selected if a row is added above.
        """
        root, wife = self.person("Root"), self.person("Wife")
        child = self.person("Child")
        self.family(root, wife, child)
        self.history.push(root)
        self.view.list.set_cursor(Gtk.TreePath("0:0:0"))
        self.family(root, self.person("Wife2"))
        person = self.db.get_person_from_handle(root)
        person.set_family_handle_list(person.get_family_handle_list()[::-1])
        with DbTxn("test", self.db) as trans:
            self.db.commit_person(person, trans)
        self.view.build_tree()
        self.assertEqual(self.names()[1], ".+Wife2")
        self.assertEqual(self.view.selected_handles(), [child])

    def test_go_to_parents(self) -> None:
        """
        The parents of the selected person can be reached, unknown ones not.
        """
        father, mother = self.person("Father"), self.person("Mother")
        root, wife = self.person("Root"), self.person("Wife")
        self.family(father, mother, root)
        self.family(root, wife)
        wife_mother = self.person("WifeMother")
        self.family(None, wife_mother, wife)
        self.history.push(root)
        self.view.cb_go_to_father()
        self.assertEqual(self.names()[0], "1-Father")
        self.history.push(root)
        self.view.cb_go_to_mother()
        self.assertEqual(self.names()[0], "1-Mother")
        self.history.push(root)
        self.view.list.set_cursor(Gtk.TreePath("0:0"))
        self.view.cb_go_to_father()
        self.assertEqual(self.history.present(), root)
        self.view.cb_go_to_mother()
        self.assertEqual(self.history.present(), wife_mother)

    def test_selection_keeps_root(self) -> None:
        """
        Selecting a row does not change whose descendants are shown.
        """
        root, wife = self.person("Root"), self.person("Wife")
        self.family(root, wife)
        self.history.push(root)
        self.view.list.set_cursor(Gtk.TreePath("0:0"))
        self.assertEqual(self.view.selected_handles(), [wife])
        self.assertEqual(self.history.present(), root)
        self.view.set_default_person()
        self.assertEqual(self.db.get_default_handle(), wife)

    def test_same_person_in_two_rows(self) -> None:
        """
        A person selected in two rows cannot be merged with itself.
        """
        root, son = self.person("Root"), self.person("Son")
        daughter, child = self.person("Daughter"), self.person("Child")
        self.family(root, None, son, daughter)
        self.family(son, daughter, child)
        self.history.push(root)
        self.assertEqual(sum("Child" in name for name in self.names()), 2)
        self.view.selection.select_all()
        self.assertCountEqual(
            self.view.selected_handles(), [root, son, daughter, child]
        )

    def test_tag(self) -> None:
        """
        A tag can be added to and removed from a person.
        """
        root = self.person("Root")
        tag = Tag()
        tag.set_name("Tag")
        with DbTxn("test", self.db) as trans:
            self.db.add_tag(tag, trans)
            self.view.add_tag(trans, root, tag.handle)
        person = self.db.get_person_from_handle(root)
        self.assertEqual(person.get_tag_list(), [tag.handle])
        with DbTxn("test", self.db) as trans:
            self.view.remove_tag(trans, root, tag.handle)
        self.assertEqual(self.db.get_person_from_handle(root).get_tag_list(), [])

    def test_columns(self) -> None:
        """
        The columns chosen in the configuration are shown and filled.
        """
        self.view._config.set("columns.visible", [0, 1])
        self.history.push(self.person("Root", (EventType.BURIAL, 1880)))
        self.view.set_column_order()
        self.assertEqual(
            [column.get_title() for column in self.view.list.get_columns()],
            [_("Name"), _("ID")],
        )
        self.assertEqual(self.view.model[0][1], "I00000")

    def visible(self) -> list[str]:
        """
        Return the plain names in the rows that are not in a closed branch.
        """
        names: list[str] = []

        def add(iter_: Gtk.TreeIter | None) -> None:
            """Add the row and the following ones of the same level."""
            while iter_:
                names.append(self.view.model.get_value(iter_, 0).split(", ")[1])
                if self.view.list.row_expanded(self.view.model.get_path(iter_)):
                    add(self.view.model.iter_children(iter_))
                iter_ = self.view.model.iter_next(iter_)

        add(self.view.model.get_iter_first())
        return names

    def three_generations(self) -> PersonHandle:
        """
        Show a person with a wife, a son, his wife and their child.
        """
        root, son = self.person("Root"), self.person("Son")
        self.family(root, self.person("Wife"), son)
        self.family(son, self.person("SonWife"), self.person("Child"))
        self.history.push(root)
        return root

    def test_all_open_at_first(self) -> None:
        """
        All descendants are visible when a person is shown.
        """
        self.three_generations()
        self.assertEqual(self.visible(), ["Root", "Wife", "Son", "SonWife", "Child"])

    def test_closed_branch(self) -> None:
        """
        A branch stays closed if the table is rebuilt, or if a branch around it is
        closed and opened.
        """
        root = self.three_generations()
        table = self.view.list
        table.collapse_row(Gtk.TreePath("0:0:0"))
        expected = ["Root", "Wife", "Son"]
        self.assertEqual(self.visible(), expected)
        self.view.build_tree()
        self.assertEqual(self.visible(), expected)
        table.collapse_row(Gtk.TreePath("0"))
        self.assertEqual(self.visible(), ["Root"])
        self.view.build_tree()
        self.assertEqual(self.visible(), ["Root"])
        table.expand_row(Gtk.TreePath("0"), False)
        self.assertEqual(self.visible(), expected)
        self.history.push(self.person("Other"))
        self.history.push(root)
        self.assertEqual(self.visible(), expected)
        table.expand_row(Gtk.TreePath("0:0:0"), False)
        self.assertEqual(len(self.visible()), 5)

    def test_open_and_close_all(self) -> None:
        """
        After closing everything, a branch opens by one generation.
        """
        self.three_generations()
        self.view.close_all_nodes()
        self.assertEqual(self.visible(), ["Root"])
        self.view.list.expand_row(Gtk.TreePath("0"), False)
        self.assertEqual(self.visible(), ["Root", "Wife", "Son"])
        self.view.open_all_nodes()
        self.assertEqual(len(self.visible()), 5)
        self.view.build_tree()
        self.assertEqual(len(self.visible()), 5)

    def test_export_closed_branch(self) -> None:
        """
        All rows are exported, with the names indented in a single column.
        """
        self.three_generations()
        self.view.close_all_nodes()
        with tempfile.TemporaryDirectory() as folder:
            name = os.path.join(folder, "export.csv")
            self.view.write_tabbed_file(name, 0)
            with open(name, encoding="utf-8-sig", newline="") as file:
                rows = [row for row in csv.reader(file) if row]
        self.assertEqual(len(rows), 6)
        self.assertEqual({len(row) for row in rows}, {len(rows[0])})
        self.assertEqual(rows[5][0], "\u00a0" * 10 + "3-, Child")
        self.assertEqual(self.visible(), ["Root"])

    def test_nobody_active(self) -> None:
        """
        The table is empty without an active person.
        """
        self.view.build_tree()
        self.assertEqual(self.names(), [])


if __name__ == "__main__":
    unittest.main()
