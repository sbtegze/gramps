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
# GTK libraries
#
# -------------------------------------------------------------------------
from gi.repository import Gtk

# -------------------------------------------------------------------------
#
# Gramps classes
#
# -------------------------------------------------------------------------
from gramps.gen.lib.attribute import AttributeRoot


# -------------------------------------------------------------------------
#
# SrcAttrModel
#
# -------------------------------------------------------------------------
class SrcAttrModel(Gtk.ListStore):
    def __init__(self, attr_list, db):
        Gtk.ListStore.__init__(self, str, str, bool, object)
        self.db = db
        for attr in attr_list:
            self.append_attribute(attr)

    def append_attribute(self, attr: AttributeRoot) -> Gtk.TreeIter:
        """
        Add a row showing an attribute.

        :param attr: The attribute to show.
        :type attr: AttributeRoot
        :returns: The position of the new row.
        :rtype: Gtk.TreeIter
        """
        return self.append(
            row=[
                str(attr.get_type()),
                attr.get_value(),
                attr.get_privacy(),
                attr,
            ]
        )
