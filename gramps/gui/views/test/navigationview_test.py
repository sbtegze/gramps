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
Unittest for the views with a history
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
from gramps.gui.views import navigationview
from gramps.gui.views.navigationview import NavigationView


# -------------------------------------------------------------------------
#
# RecentItemsTest
#
# -------------------------------------------------------------------------
class RecentItemsTest(unittest.TestCase):
    """
    Test the keyboard shortcuts of the recently viewed items.
    """

    def get_shortcuts(self, count: int) -> dict[str, str]:
        """
        Return the item each shortcut goes to after viewing some items.
        """
        view = MagicMock()
        view.navigation_type.return_value = "Person"
        push = view.get_history.return_value.push
        shortcuts = {}
        with (
            patch.object(navigationview, "navigation_label", return_value=("", None)),
            patch.object(navigationview, "ActionGroup") as group,
            patch.object(navigationview, "mod_key", return_value="<alt>"),
        ):
            items = ["item%d" % number for number in range(1, count + 1)]
            NavigationView.update_mru_menu(view, items)
        for _name, callback, accel in group.return_value.add_actions.call_args[0][0]:
            callback(None, None)
            shortcuts[accel] = push.call_args[0][0]
        return shortcuts

    def test_only_the_current_item(self) -> None:
        """
        The current item has no shortcut.
        """
        self.assertEqual(self.get_shortcuts(1), {})

    def test_few_items(self) -> None:
        """
        The previous item is the first one.
        """
        self.assertEqual(self.get_shortcuts(3), {"<alt>0": "item2", "<alt>1": "item1"})

    def test_many_items(self) -> None:
        """
        Only the last ten items before the current one have a shortcut.
        """
        self.assertEqual(
            self.get_shortcuts(20),
            {"<alt>%d" % number: "item%d" % (19 - number) for number in range(10)},
        )


if __name__ == "__main__":
    unittest.main()
