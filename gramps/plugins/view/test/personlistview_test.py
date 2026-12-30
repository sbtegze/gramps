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
Unittest for the look of the names in the people views
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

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
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.dbstate import DbState
from gramps.gen.lib import Person, Surname, Tag
from gramps.gui.displaystate import History
from gramps.plugins.lib.libpersonview import BasePersonView
from gramps.plugins.view.personlistview import PersonListView
from gramps.plugins.view.persontreeview import PersonTreeView

COLORS = "interface.person-gender-colors"
TAGS = "interface.person-show-tags"
SYMBOLS = "interface.person-gender-symbols"

RED = "#ff0000"
BLUE = "#0000ff"
SQUARE = ' <span foreground="%s">\u25a0</span>'


# -------------------------------------------------------------------------
#
# PersonLookTest
#
# -------------------------------------------------------------------------
class PersonLookTest(unittest.TestCase):
    """
    Test how the options change the names.
    """

    def setUp(self) -> None:
        """
        Create a database with people of all genders.
        """
        self.dbstate = DbState()
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.addCleanup(self.db.close)
        self.dbstate.change_database(self.db)
        self.uistate = MagicMock(window=Gtk.Window())
        history = History(self.dbstate, "Person")
        self.uistate.get_history = lambda *args: history
        self.uistate.get_active = lambda *args: history.present()
        with DbTxn("test", self.db) as trans:
            tags = []
            # the second one is more important
            for priority, color in ((1, "#111111"), (0, "#222222")):
                tag = Tag()
                tag.set_name(color)
                tag.set_color(color)
                tag.set_priority(priority)
                self.db.add_tag(tag, trans)
                tags.append(tag.handle)
            for name, gender in (
                ("A&B", Person.MALE),
                ("C", Person.FEMALE),
                ("D", Person.UNKNOWN),
            ):
                person = Person()
                person.set_gender(gender)
                person.get_primary_name().set_first_name(name)
                person.get_primary_name().add_surname(Surname())
                if gender != Person.FEMALE:
                    person.set_tag_list(tags)
                self.db.add_person(person, trans)

    def get_view(self, view_class: type, *options: str) -> BasePersonView:
        """
        Return a view with only the given options switched on.
        """
        pdata: Any = SimpleNamespace(id="test", category=("People", "People"))
        view = view_class(pdata, self.dbstate, self.uistate)
        # the rows are destroyed with the container
        self.widget = view.build_widget()
        for option in (COLORS, TAGS, SYMBOLS):
            view._config.set(option, option in options)
            self.addCleanup(view._config.reset, option)
        view.active = True
        view.build_tree()
        self.addCleanup(setattr, view, "active", False)
        return view

    def get_look(
        self, view: BasePersonView, iter_: Gtk.TreeIter
    ) -> tuple[str, str | None]:
        """
        Return the markup of a name, or its text without any, and its color.
        """
        renderer = MagicMock()
        view.show_name(view.columns[0], renderer, view.model, iter_)
        values = dict(call.args for call in renderer.set_property.call_args_list)
        text = view.model.get_value(iter_, view.COL_NAME)
        return values.get("markup", text), values["foreground"]

    def get_looks(self, *options: str) -> list[tuple[str, str | None]]:
        """
        Return the look of all people in the list.
        """
        view = self.get_view(PersonListView, *options)
        return [self.get_look(view, row.iter) for row in view.model]

    def test_default(self) -> None:
        """
        Without the options, the color is the one of the most important tag.
        """
        self.assertEqual(
            self.get_looks(),
            [(", A&B", "#222222"), (", C", None), (", D", "#222222")],
        )

    def test_gender_colors(self) -> None:
        """
        The color of the gender replaces the one of the tag.
        """
        self.assertEqual(
            self.get_looks(COLORS), [(", A&B", BLUE), (", C", RED), (", D", None)]
        )

    def test_tags(self) -> None:
        """
        The tags are shown after the name, the most important one first.
        """
        squares = SQUARE % "#222222" + SQUARE % "#111111"
        self.assertEqual(
            self.get_looks(COLORS, TAGS),
            [(", A&amp;B" + squares, BLUE), (", C", RED), (", D" + squares, None)],
        )

    def test_tags_without_gender_colors(self) -> None:
        """
        The tags can be shown without the colors of the genders.
        """
        squares = SQUARE % "#222222" + SQUARE % "#111111"
        self.assertEqual(
            self.get_looks(TAGS),
            [
                (", A&amp;B" + squares, "#222222"),
                (", C", None),
                (", D" + squares, "#222222"),
            ],
        )

    def test_gender_symbols(self) -> None:
        """
        The symbol is between the name and the tags, whatever the colors are.
        """
        self.assertEqual(
            [look[0] for look in self.get_looks(SYMBOLS)],
            [", A&amp;B \u2642", ", C \u2640", ", D"],
        )
        self.assertEqual(
            self.get_looks(COLORS, TAGS, SYMBOLS)[0][0],
            ", A&amp;B \u2642" + SQUARE % "#222222" + SQUARE % "#111111",
        )

    def test_groups(self) -> None:
        """
        The groups of people have no gender and no tags.
        """
        view = self.get_view(PersonTreeView, COLORS, TAGS, SYMBOLS)
        group = view.model.get_iter_first()
        self.assertIsNone(view.model.get_handle_from_iter(group))
        name = view.model.get_value(group, view.COL_NAME)
        self.assertEqual(self.get_look(view, group), (name, None))
        person = view.model.iter_children(group)
        self.assertEqual(self.get_look(view, person)[1], BLUE)


if __name__ == "__main__":
    unittest.main()
