#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2000-2006  Donald N. Allingham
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
# You should have received a copy of the GNU General Public License along
# with this program; if not, see <https://www.gnu.org/licenses/>.
#

# -------------------------------------------------------------------------
#
# Python classes
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale

_ = glocale.translation.gettext

# -------------------------------------------------------------------------
#
# Gramps classes
#
# -------------------------------------------------------------------------
from gramps.gen.lib import SrcAttribute
from ...ddtargets import DdTargets
from .srcattrmodel import SrcAttrModel
from .attrembedlist import AttrEmbedList
from .embeddedlist import TEXT_COL, ICON_COL, TEXT_EDIT_COL


# -------------------------------------------------------------------------
#
# SrcAttrEmbedList
#
# -------------------------------------------------------------------------
class SrcAttrEmbedList(AttrEmbedList):
    """
    List of the attributes of a source or a citation.
    """

    _ATTR_CLASS = SrcAttribute
    _MODEL_CLASS = SrcAttrModel
    _HANDLE_COL = 3
    _DND_TYPE = DdTargets.SRCATTRIBUTE

    # index = column in model. Value =
    #  (name, sortcol in model, width, markup/text, weigth_col, icon
    _column_names = [
        (_("Type"), 0, 250, TEXT_COL, -1, None),
        (_("Value"), 1, 200, TEXT_EDIT_COL, -1, None),
        (_("Private"), 2, 30, ICON_COL, -1, "gramps-lock"),
    ]

    def get_editor(self):
        from .. import EditSrcAttribute

        return EditSrcAttribute

    def get_user_values(self):
        return self.dbstate.db.get_source_attribute_types()

    def column_order(self):
        return ((1, 2), (1, 0), (1, 1))
