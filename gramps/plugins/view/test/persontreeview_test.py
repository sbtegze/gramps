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
Unittest for the grouped people view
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
from gramps.plugins.lib.libpersonview import BasePersonView
from gramps.plugins.view.persontreeview import PersonTreeView

ROW_HEIGHT = 20


# -------------------------------------------------------------------------
#
# OpenFittingGroupsTest
#
# -------------------------------------------------------------------------
class OpenFittingGroupsTest(unittest.TestCase):
    """
    Test when the groups are opened automatically.
    """

    def get_view(self, groups: int, people: int, visible_rows: int) -> PersonTreeView:
        """
        Return a view with the given content and room for the given rows.
        """
        view = PersonTreeView.__new__(PersonTreeView)
        view.active = True
        view.dbstate = MagicMock()
        view.columns = [MagicMock()]
        view.model = MagicMock()
        view.model.iter_n_children.return_value = groups
        view.model.displayed.return_value = people
        view.list = MagicMock()
        view.list.get_background_area.return_value.height = ROW_HEIGHT
        view.list.get_visible_rect.return_value.height = visible_rows * ROW_HEIGHT
        return view

    def is_opened(self, view: PersonTreeView) -> bool:
        """
        Return True if the view opens its groups.
        """
        self.assertFalse(view.cb_open_fitting_groups())
        return view.list.expand_all.called

    def test_single_group_is_opened_even_if_it_does_not_fit(self) -> None:
        """
        A single group is always opened.
        """
        self.assertTrue(self.is_opened(self.get_view(1, 100, 10)))

    def test_groups_that_just_fit_are_opened(self) -> None:
        """
        The rows of the groups and of the people may fill the screen.
        """
        self.assertTrue(self.is_opened(self.get_view(3, 7, 10)))

    def test_groups_that_do_not_fit_stay_closed(self) -> None:
        """
        One row too many keeps the groups closed.
        """
        self.assertFalse(self.is_opened(self.get_view(3, 8, 10)))

    def test_empty_list(self) -> None:
        """
        There is nothing to open in an empty list.
        """
        self.assertFalse(self.is_opened(self.get_view(0, 0, 10)))

    def test_unknown_row_height(self) -> None:
        """
        The groups stay closed while the list has no size.
        """
        view = self.get_view(3, 7, 10)
        view.list.get_background_area.return_value.height = 0
        self.assertFalse(self.is_opened(view))

    def test_view_that_was_left(self) -> None:
        """
        Nothing is opened after leaving the view or closing the database.
        """
        view = self.get_view(1, 1, 10)
        view.active = False
        self.assertFalse(self.is_opened(view))
        view = self.get_view(1, 1, 10)
        view.dbstate.is_open.return_value = False
        self.assertFalse(self.is_opened(view))

    def test_queued_after_build_and_sort(self) -> None:
        """
        Building and sorting the tree both check the groups again.
        """
        view = self.get_view(1, 1, 10)
        with (
            patch.object(BasePersonView, "build_tree"),
            patch.object(BasePersonView, "column_clicked"),
            patch("gramps.plugins.view.persontreeview.GLib.idle_add") as idle_add,
        ):
            view.build_tree()
            idle_add.assert_called_once_with(view.cb_open_fitting_groups)
            view.column_clicked(MagicMock(), 0)
            self.assertEqual(idle_add.call_count, 2)
            view.active = False
            view.build_tree()
            self.assertEqual(idle_add.call_count, 2)


if __name__ == "__main__":
    unittest.main()
