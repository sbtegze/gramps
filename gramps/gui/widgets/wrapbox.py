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
A box moving the widgets that do not fit to the next line.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import cairo

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import Gdk
from gi.repository import Gtk


# -------------------------------------------------------------------------
#
# WrapBox class
#
# -------------------------------------------------------------------------
class WrapBox(Gtk.Box):
    """
    A box placing its children one after the other in as many lines as needed.
    Unlike in a Gtk.FlowBox, the children are not aligned in columns.
    """

    __gtype_name__ = "WrapBox"

    def _get_positions(self, width: int) -> tuple[list[Gdk.Rectangle], int]:
        """
        Calculate the positions of the visible children.

        :param width: The width available.
        :type width: int
        :returns: The positions and the height needed.
        :rtype: tuple[list[Gdk.Rectangle], int]
        """
        spacing = self.get_spacing()
        positions = []
        left = top = line_height = 0
        for child in self.get_children():
            if not child.get_visible():
                continue
            rect = Gdk.Rectangle()
            rect.width = min(child.get_preferred_width()[1], width)
            rect.height = child.get_preferred_height_for_width(rect.width)[1]
            if left and left + rect.width > width:
                left = 0
                top += line_height + spacing
                line_height = 0
            rect.x = left
            rect.y = top
            left += rect.width + spacing
            line_height = max(line_height, rect.height)
            positions.append(rect)
        return positions, top + line_height

    def do_get_request_mode(self) -> Gtk.SizeRequestMode:
        """
        The height depends on the width.
        """
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self) -> tuple[int, int]:
        """
        Return the width of the widest child and the width of a single line.
        """
        widths = [
            child.get_preferred_width()
            for child in self.get_children()
            if child.get_visible()
        ]
        if not widths:
            return 0, 0
        spacing = self.get_spacing() * (len(widths) - 1)
        return (
            max(item[0] for item in widths),
            sum(item[1] for item in widths) + spacing,
        )

    def do_get_preferred_width_for_height(self, height: int) -> tuple[int, int]:
        """
        The width does not depend on the height.
        """
        return self.do_get_preferred_width()

    def do_get_preferred_height_for_width(self, width: int) -> tuple[int, int]:
        """
        Return the height of all lines.
        """
        height = self._get_positions(width)[1]
        return height, height

    def do_get_preferred_height(self) -> tuple[int, int]:
        """
        Return the height needed if the width is the smallest possible.
        """
        return self.do_get_preferred_height_for_width(self.do_get_preferred_width()[0])

    def do_size_allocate(self, allocation: Gdk.Rectangle) -> None:
        """
        Place the children.
        """
        self.set_allocation(allocation)
        children = [child for child in self.get_children() if child.get_visible()]
        for child, rect in zip(children, self._get_positions(allocation.width)[0]):
            rect.x += allocation.x
            rect.y += allocation.y
            child.size_allocate(rect)

    def do_draw(self, context: cairo.Context) -> bool:
        """
        Only draw the children, as the box has no look of its own.
        """
        for child in self.get_children():
            self.propagate_draw(child, context)
        return False
