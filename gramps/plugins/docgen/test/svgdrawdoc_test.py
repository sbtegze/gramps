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


"""Unittest for the coordinates of the SVG docgen"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import os
import re
import tempfile
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.plug.docgen import GraphicsStyle, PaperSize, PaperStyle, StyleSheet
from gramps.plugins.docgen.svgdrawdoc import SvgDrawDoc, units


# -------------------------------------------------------------------------
#
# TestUnits
#
# -------------------------------------------------------------------------
class TestUnits(unittest.TestCase):
    """
    Tests for the conversion of cm to user units.
    """

    def test_inch(self) -> None:
        """
        An inch has 96 user units.
        """
        for value, expected in zip(units((2.54, 5.08)), (96, 192)):
            self.assertAlmostEqual(value, expected)

    def test_polygon(self) -> None:
        """
        A polygon is where a line given in cm with the same position is.
        """
        styles = StyleSheet()
        styles.add_draw_style("Test", GraphicsStyle())
        paper = PaperStyle(PaperSize("A4", 29.7, 21.0), 0, 1.0, 1.0, 1.0, 1.0)
        doc = SvgDrawDoc(styles, paper)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "test.svg")
            doc.open(path)
            doc.start_page()
            doc.draw_path("Test", [(4.08, 1.54), (6.62, 1.54), (6.62, 4.08)])
            doc.end_page()
            doc.close()
            with open(path, encoding="utf-8") as file:
                content = file.read()
        match = re.search(r'points="([^"]*)"', content)
        assert match
        # the margins are 1 cm
        self.assertEqual(
            match.group(1).split(), ["192.00,96.00", "288.00,96.00", "288.00,192.00"]
        )


if __name__ == "__main__":
    unittest.main()
