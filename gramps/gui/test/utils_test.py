# -*- coding: utf-8 -*-

"""Unittest for utils.py"""

import unittest

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk

from ..utils import clear_selection_on_leave, get_contrast_color


class Test_get_contrast_color(unittest.TestCase):
    def setUp(self):
        self.black = (0, 0, 0)
        self.white = (1, 1, 1)

    def test_contrast_black_returns_white(self):
        contrast_color = get_contrast_color(self.black)
        self.assertEqual(
            contrast_color,
            self.white,
            "Contrasting color for black did not return white",
        )

    def test_contrast_white_returns_black(self):
        contrast_color = get_contrast_color(self.white)
        self.assertEqual(
            contrast_color,
            self.black,
            "Contrasting color for white did not return black",
        )


# -------------------------------------------------------------------------
#
# TestClearSelection
#
# -------------------------------------------------------------------------
class TestClearSelection(unittest.TestCase):
    """
    Tests for the selection of an entry that was left.
    """

    @classmethod
    def setUpClass(cls) -> None:
        """
        Install the hook once, as it stays for the whole program.
        """
        clear_selection_on_leave()

    def setUp(self) -> None:
        """
        Show two entries, the first one having its text selected.
        """
        self.window = Gtk.Window()
        self.addCleanup(self.window.destroy)
        box = Gtk.Box()
        self.window.add(box)
        self.first = Gtk.Entry(text="first")
        self.second = Gtk.Entry(text="second")
        box.add(self.first)
        box.add(self.second)
        self.window.show_all()
        self.first.grab_focus()
        self.assertTrue(self.first.get_selection_bounds())

    @staticmethod
    def leave(entry: Gtk.Entry) -> None:
        """
        Send the event of losing the focus and wait for its effect.
        """
        event = Gdk.Event.new(Gdk.EventType.FOCUS_CHANGE)
        event.window = entry.get_window()
        event.in_ = False
        entry.send_focus_change(event)
        context = GLib.MainContext.default()
        while context.pending():
            context.iteration(False)

    def test_other_widget(self) -> None:
        """
        Only the entry having the focus has a selection.
        """
        self.second.grab_focus()
        self.leave(self.first)
        self.assertFalse(self.first.get_selection_bounds())
        self.assertTrue(self.second.get_selection_bounds())

    def test_other_window(self) -> None:
        """
        The selection is kept if the user switches to another window.
        """
        self.leave(self.first)
        self.assertTrue(self.first.get_selection_bounds())


if __name__ == "__main__":
    unittest.main()
