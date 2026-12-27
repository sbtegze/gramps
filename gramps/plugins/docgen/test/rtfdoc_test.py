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


"""Unittest for the fonts of the RTF docgen"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import os
import tempfile
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.plug.docgen import (
    FONT_MONOSPACE,
    FONT_SANS_SERIF,
    FONT_SERIF,
    FontStyle,
    PaperSize,
    PaperStyle,
    ParagraphStyle,
    StyleSheet,
)
from gramps.plugins.docgen.rtfdoc import RTFDoc


# -------------------------------------------------------------------------
#
# TestFonts
#
# -------------------------------------------------------------------------
class TestFonts(unittest.TestCase):
    """
    Tests for the font used by a paragraph.
    """

    def write(self, type_face: int) -> str:
        """
        Return a document having one paragraph with the type face.
        """
        font = FontStyle()
        font.set_type_face(type_face)
        style = ParagraphStyle()
        style.set_font(font)
        styles = StyleSheet()
        styles.add_paragraph_style("Test", style)
        doc = RTFDoc(styles, PaperStyle(PaperSize("A4", 29.7, 21.0), 0))
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "test.rtf")
            doc.open(path)
            doc.start_paragraph("Test")
            doc.write_text("text")
            doc.end_paragraph()
            doc.close()
            with open(path, encoding="cp1252") as file:
                return file.read()

    def test_type_faces(self) -> None:
        """
        Every type face uses its own font of the font table.
        """
        for type_face, number, name in (
            (FONT_SERIF, 0, "Times New Roman"),
            (FONT_SANS_SERIF, 1, "Arial"),
            (FONT_MONOSPACE, 2, "Courier New"),
        ):
            with self.subTest(name=name):
                table, body = self.write(type_face).split("{\\colortbl")
                self.assertRegex(table, r"\\f%d\\[^;]* %s;" % (number, name))
                self.assertIn("{\\f%d\\fs" % number, body)


if __name__ == "__main__":
    unittest.main()
