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

"""Unittest for the participants in editeventref.py"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest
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
from gramps.gen.config import config
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.dbstate import DbState
from gramps.gen.lib import (
    Date,
    Event,
    EventRef,
    EventRoleType,
    EventType,
    Family,
    Person,
    Surname,
)
from gramps.gen.types import EventHandle
from gramps.gui.editors.editevent import EditEvent
from gramps.gui.editors.editeventref import EditEventRef
from gramps.gui.editors.editperson import EditPerson
from gramps.gui.managedwindow import GrampsWindowManager

LIST_MODULE = "gramps.gui.editors.displaytabs.eventbackreflist"
EDIT_OBJECT = "gramps.gui.editors.displaytabs.backreflist.edit_object"


# -------------------------------------------------------------------------
#
# TestEventParticipants
#
# -------------------------------------------------------------------------
class TestEventParticipants(unittest.TestCase):
    """
    Tests for showing and adding the participants of an event.
    """

    def setUp(self) -> None:
        """
        Create a database with a baptism and some people.
        """
        self.set_option("behavior.add-missing-events", False)
        self.set_option("behavior.fixed-event-order", False)
        self.dbstate = DbState()
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.dbstate.change_database(self.db)
        self.uistate = MagicMock(window=Gtk.Window())
        self.uistate.gwm = GrampsWindowManager(MagicMock())
        self.baptism = self.add_event(EventType.BAPTISM, 1900)
        self.child = self.add_person("Child", self.baptism, EventRoleType.PRIMARY)
        self.other = self.add_person("Other")
        self.editor: Any = None
        self.update = MagicMock()

    def tearDown(self) -> None:
        """
        Close the editor and the database.
        """
        if self.editor and self.editor.db:
            self.editor.close()
        self.process_events()
        self.db.close()

    def set_option(self, key: str, value: bool) -> None:
        """Set a preference, restoring its original value after the test."""
        self.addCleanup(config.set, key, config.get(key))
        config.set(key, value)

    def add_event(self, event_type: int, year: int) -> EventHandle:
        """
        Store an event.
        """
        event = Event()
        event.set_type(event_type)
        event.set_date_object(Date(year))
        with DbTxn("test", self.db) as trans:
            return self.db.add_event(event, trans)

    def add_person(
        self,
        name: str,
        event: EventHandle | None = None,
        role: int = EventRoleType.PRIMARY,
    ) -> Person:
        """
        Store a person, who may take part in an event.
        """
        person = Person()
        surname = Surname()
        surname.set_surname(name)
        person.get_primary_name().add_surname(surname)
        if event:
            ref = EventRef()
            ref.ref = event
            ref.set_role(role)
            person.add_event_ref(ref)
        with DbTxn("test", self.db) as trans:
            self.db.add_person(person, trans)
        return person

    @staticmethod
    def process_events() -> None:
        """
        Let Gtk handle the waiting events.
        """
        while Gtk.events_pending():
            Gtk.main_iteration()

    def open(self, event: Event | None = None) -> EditEventRef:
        """
        Open the reference editor of the event, the baptism by default.
        """
        event = event or self.db.get_event_from_handle(self.baptism)
        self.editor = EditEventRef(
            self.dbstate, self.uistate, [], event, EventRef(), self.update
        )
        self.process_events()
        return self.editor

    def share(self, person: Person) -> None:
        """
        Add an existing person using the button.
        """
        with patch(LIST_MODULE + ".SelectorFactory") as factory:
            factory.return_value.return_value.run.return_value = person
            self.editor.backref_tab.share_btn.clicked()
        self.process_events()

    def rows(self) -> list[tuple[str, str]]:
        """
        Return the type and the role of the listed references.
        """
        tab = getattr(self.editor, "backref_tab", None) or self.editor.backref_list
        return [(row[4], str(row[6].get_role()) if row[6] else "") for row in tab.model]

    def select(self, person: Person | Family) -> None:
        """
        Select the first row of the person or family.
        """
        tab = self.editor.backref_tab
        row = next(row for row in tab.model if row[3] == person.handle)
        tab.selection.select_iter(row.iter)

    def refs(self, person: Person) -> list[tuple[EventHandle, str]]:
        """
        Return the stored event references of the person.
        """
        stored = self.db.get_person_from_handle(person.handle)
        return [
            (ref.ref, ref.get_role().xml_str()) for ref in stored.get_event_ref_list()
        ]

    def test_roles_are_shown(self) -> None:
        """
        The roles are shown for people but not for families.
        """
        self.add_person("Priest", self.baptism, EventRoleType.CLERGY)
        family = Family()
        ref = EventRef()
        ref.ref = self.baptism
        ref.set_role(EventRoleType.FAMILY)
        family.add_event_ref(ref)
        with DbTxn("test", self.db) as trans:
            self.db.add_family(family, trans)
        expected = [
            ("Family", ""),
            ("Person", str(EventRoleType(EventRoleType.CLERGY))),
            ("Person", str(EventRoleType(EventRoleType.PRIMARY))),
        ]
        self.open()
        self.assertEqual(sorted(self.rows()), expected)
        self.editor.close()
        self.editor = EditEvent(
            self.dbstate,
            self.uistate,
            [],
            self.db.get_event_from_handle(self.baptism),
        )
        self.process_events()
        self.assertEqual(sorted(self.rows()), expected)
        self.assertIsNone(self.editor.backref_list.add_btn)

    def test_default_roles(self) -> None:
        """
        The default role depends on the present type of the event.
        """
        tab = self.open().backref_tab
        for event_type, role in (
            (EventType.BAPTISM, EventRoleType.GODPARENT),
            (EventType.CHRISTEN, EventRoleType.GODPARENT),
            (EventType.MARRIAGE, EventRoleType.WITNESS),
            (EventType.CENSUS, EventRoleType.UNKNOWN),
        ):
            self.editor.source.set_type(event_type)
            self.share(self.other)
            self.assertEqual(int(tab.get_changes()[-1][2].get_role()), role)

    def test_add_existing_person(self) -> None:
        """
        The reference is stored in the person by the OK button only.
        """
        self.open()
        self.share(self.other)
        self.assertEqual(self.refs(self.other), [])
        self.editor.ok_clicked(None)
        self.assertEqual(self.refs(self.other), [(self.baptism, "Godparent")])
        self.assertEqual(self.refs(self.child), [(self.baptism, "Primary")])
        self.update.assert_called_once()

    def test_undo_is_one_step(self) -> None:
        """
        The changed event and the new participant are stored together.
        """
        self.open()
        self.editor.source.set_description("changed")
        self.share(self.other)
        self.editor.ok_clicked(None)
        self.db.undo()
        event = self.db.get_event_from_handle(self.baptism)
        self.assertEqual(event.get_description(), "")
        self.assertEqual(self.refs(self.other), [])

    def open_tab(self) -> Any:
        """
        Open the editor of the baptism with the references visible.
        """
        tab = self.open().backref_tab
        notebook = self.editor.top.get_object("notebook")
        notebook.set_current_page(notebook.page_num(tab))
        self.process_events()
        return tab

    def test_change_role(self) -> None:
        """
        The role can be edited at once after adding, without the Enter key.
        """
        tab = self.open_tab()
        godparent = str(EventRoleType(EventRoleType.GODPARENT))
        for text, xml in (
            (str(EventRoleType(EventRoleType.WITNESS)), "Witness"),
            ("Midwife", "Midwife"),
            (" ", "Godparent"),
        ):
            self.share(self.other)
            self.assertIs(tab.role_combo.get_parent(), tab.tree)
            entry = tab.role_combo.get_child()
            self.assertEqual(entry.get_text(), godparent)
            entry.set_text(text)
            role = tab.get_changes()[-1][2].get_role()
            self.assertEqual(role.xml_str(), xml)
        self.editor.ok_clicked(None)
        self.assertEqual(
            self.refs(self.other),
            [(self.baptism, xml) for xml in ("Witness", "Midwife", "Godparent")],
        )

    def test_edit_button(self) -> None:
        """
        The edit button edits the role of a new reference.
        """
        tab = self.open_tab()
        self.share(self.other)
        first = tab.role_combo
        tab.edit_btn.clicked()
        self.assertIsNot(tab.role_combo, first)
        self.assertIs(tab.role_combo.get_parent(), tab.tree)

    def test_change_stored_role(self) -> None:
        """
        The role of a stored reference can be changed, keeping its other data.
        """
        person = self.add_person("Priest", self.baptism, EventRoleType.CLERGY)
        person.get_event_ref_list()[0].set_privacy(True)
        with DbTxn("test", self.db) as trans:
            self.db.commit_person(person, trans)
        tab = self.open_tab()
        self.assertEqual(tab.get_changes(), [])
        self.select(person)
        tab.edit_btn.clicked()
        self.assertIs(tab.role_combo.get_parent(), tab.tree)
        tab.role_combo.get_child().set_text(str(EventRoleType(EventRoleType.WITNESS)))
        self.assertEqual(self.refs(person), [(self.baptism, "Clergy")])
        self.editor.ok_clicked(None)
        self.assertEqual(self.refs(person), [(self.baptism, "Witness")])
        stored = self.db.get_person_from_handle(person.handle)
        self.assertTrue(stored.get_event_ref_list()[0].get_privacy())
        self.assertEqual(self.refs(self.child), [(self.baptism, "Primary")])

    def test_remove_stored(self) -> None:
        """
        Only the selected role of the person is removed, by the OK button.
        """
        person = self.add_person("Priest", self.baptism, EventRoleType.CLERGY)
        with DbTxn("test", self.db) as trans:
            for event, role in (
                (self.add_birth(), EventRoleType.PRIMARY),
                (self.baptism, EventRoleType.WITNESS),
            ):
                ref = EventRef()
                ref.ref = event
                ref.set_role(role)
                person.add_event_ref(ref)
            self.db.set_birth_death_index(person)
            self.db.commit_person(person, trans)
        before = self.refs(person)
        tab = self.open().backref_tab
        self.assertEqual(len(tab.model), 3)
        self.select(person)
        tab.del_btn.clicked()
        self.assertEqual(len(tab.model), 2)
        self.assertEqual(self.refs(person), before)
        self.editor.ok_clicked(None)
        self.assertEqual(self.refs(person), before[1:])
        stored = self.db.get_person_from_handle(person.handle)
        self.assertEqual(stored.get_birth_ref().ref, before[1][0])
        self.db.undo()
        self.assertEqual(self.refs(person), before)

    def add_birth(self) -> EventHandle:
        """
        Store a birth within the running transaction of the caller.
        """
        event = Event()
        event.set_type(EventType.BIRTH)
        return self.db.add_event(event, self.db.transaction)

    def test_family_is_read_only(self) -> None:
        """
        The reference of a family can only be opened.
        """
        family = Family()
        ref = EventRef()
        ref.ref = self.baptism
        family.add_event_ref(ref)
        with DbTxn("test", self.db) as trans:
            self.db.add_family(family, trans)
        tab = self.open().backref_tab
        self.select(family)
        self.assertFalse(tab.del_btn.get_sensitive())
        with patch(EDIT_OBJECT) as edit:
            tab.edit_btn.clicked()
            tab.jump_btn.clicked()
            self.select(self.child)
            tab.jump_btn.clicked()
        self.assertEqual(
            [call.args[2:] for call in edit.call_args_list],
            [("Family", family.handle)] * 2 + [("Person", self.child.handle)],
        )
        self.select(family)
        tab.del_button_clicked(None)
        self.assertEqual(tab.get_changes(), [])

    def test_editable_roles(self) -> None:
        """
        The role is editable in the list unless the person is being edited.
        """
        tab = self.open().backref_tab
        self.share(self.other)
        window = EditPerson(
            self.dbstate,
            self.uistate,
            [],
            self.db.get_person_from_handle(self.child.handle),
        )
        self.assertEqual(self.editable(), [False, True])
        self.select(self.child)
        with patch(LIST_MODULE + ".ErrorDialog") as dialog:
            tab.edit_btn.clicked()
            tab.del_btn.clicked()
            self.assertEqual(dialog.call_count, 2)
        self.assertEqual(len(tab.model), 2)
        window.close()
        self.assertEqual(self.editable(), [True, True])

    def editable(self) -> list[bool]:
        """
        Return whether the roles of the rows are editable.
        """
        tab = self.editor.backref_tab
        column = tab.columns[-1]
        result = []
        for row in tab.model:
            column.cell_set_cell_data(tab.model, row.iter, False, False)
            result.append(column.get_cells()[0].get_property("editable"))
        return result

    def test_person_changed_elsewhere(self) -> None:
        """
        The stored references are shown again if the person was changed.
        """
        tab = self.open().backref_tab
        self.share(self.other)
        self.select(self.child)
        tab.del_btn.clicked()
        self.child.get_event_ref_list()[0].set_role(EventRoleType.CHILD)
        with DbTxn("test", self.db) as trans:
            self.db.commit_person(self.child, trans)
        child = str(EventRoleType(EventRoleType.CHILD))
        self.assertEqual(sorted(self.rows())[0], ("Person", child))
        self.assertEqual([c[0] for c in tab.get_changes()], [self.other.handle])
        self.editor.ok_clicked(None)
        self.assertEqual(self.refs(self.child), [(self.baptism, "Child")])

    def test_cancel(self) -> None:
        """
        Nothing is stored if the editor is cancelled.
        """
        self.open()
        self.share(self.other)
        self.editor.close()
        self.assertEqual(self.refs(self.other), [])

    def test_remove_new(self) -> None:
        """
        Nothing is stored for a new reference that is removed again.
        """
        tab = self.open().backref_tab
        self.share(self.other)
        self.assertTrue(tab.del_btn.get_sensitive())
        tab.del_btn.clicked()
        self.assertEqual(len(tab.model), 1)
        self.assertEqual(tab.get_changes(), [])
        self.editor.ok_clicked(None)
        self.assertEqual(self.refs(self.other), [])

    def test_new_event(self) -> None:
        """
        Participants can be added to an event that is not stored yet.
        """
        event = Event()
        event.set_type(EventType.MARRIAGE)
        self.open(event)
        self.share(self.other)
        self.editor.ok_clicked(None)
        self.assertTrue(event.handle)
        self.assertEqual(self.refs(self.other), [(event.handle, "Witness")])

    def test_add_new_person(self) -> None:
        """
        A person created from the tab is added after being saved.
        """
        tab = self.open().backref_tab
        tab.add_btn.clicked()
        window = next(
            item
            for item in self.uistate.gwm.id2item.values()
            if isinstance(item, EditPerson)
        )
        window.obj.get_primary_name().set_first_name("New")
        person = window.obj
        window.save()
        self.process_events()
        self.assertEqual(len(tab.get_changes()), 1)
        self.editor.ok_clicked(None)
        self.assertEqual(self.refs(person), [(self.baptism, "Godparent")])

    def test_person_being_edited(self) -> None:
        """
        A person open in an editor cannot be added nor stored.
        """
        tab = self.open().backref_tab
        self.share(self.other)
        window = EditPerson(
            self.dbstate,
            self.uistate,
            [],
            self.db.get_person_from_handle(self.other.handle),
        )
        with patch(LIST_MODULE + ".ErrorDialog") as dialog:
            self.share(self.other)
            self.assertEqual(len(tab.get_changes()), 1)
            self.editor.ok_clicked(None)
            self.assertEqual(dialog.call_count, 2)
        self.assertEqual(self.refs(self.other), [])
        window.close()
        self.editor.ok_clicked(None)
        self.assertEqual(self.refs(self.other), [(self.baptism, "Godparent")])

    def test_person_deleted(self) -> None:
        """
        The new reference of a deleted person is dropped.
        """
        tab = self.open().backref_tab
        self.share(self.other)
        with DbTxn("test", self.db) as trans:
            self.db.remove_person(self.other.handle, trans)
        self.assertEqual(tab.get_changes(), [])
        self.editor.ok_clicked(None)

    def test_fixed_event_order(self) -> None:
        """
        The events of the person are sorted if they have a fixed order.
        """
        self.set_option("behavior.fixed-event-order", True)
        census = self.add_event(EventType.CENSUS, 1950)
        person = self.add_person("Old", census)
        self.open()
        self.share(person)
        self.editor.ok_clicked(None)
        self.assertEqual(
            self.refs(person), [(self.baptism, "Godparent"), (census, "Primary")]
        )


if __name__ == "__main__":
    unittest.main()
