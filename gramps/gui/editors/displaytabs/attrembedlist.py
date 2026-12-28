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
from gi.repository import Gdk, GLib, GObject, Gtk, Pango

# -------------------------------------------------------------------------
#
# Gramps classes
#
# -------------------------------------------------------------------------
from gramps.gen.lib import Attribute, AttributeType, SrcAttributeType
from gramps.gen.lib.attribute import AttributeRoot
from gramps.gen.errors import WindowActiveError
from ...ddtargets import DdTargets
from .attrmodel import AttrModel
from .embeddedlist import EmbeddedList, TEXT_COL, TEXT_EDIT_COL, ICON_COL
from ...dialog import ErrorDialog
from ...widgets import MonitoredDataType, MonitoredEntry

_NEXT_KEYS = (Gdk.KEY_Tab, Gdk.KEY_Return, Gdk.KEY_KP_Enter)


# -------------------------------------------------------------------------
#
# AttrEmbedList
#
# -------------------------------------------------------------------------
class AttrEmbedList(EmbeddedList):
    """
    List of attributes. The type and the value can be entered in the list, the
    other data in the attribute editor.
    """

    _ATTR_CLASS: type[AttributeRoot] = Attribute
    _MODEL_CLASS: type[Gtk.ListStore] = AttrModel
    _TYPE_COL = 0
    _VALUE_COL = 1
    _HANDLE_COL = 4
    _DND_TYPE = DdTargets.ATTRIBUTE

    _MSG = {
        "add": _("Create and add a new attribute"),
        "del": _("Remove the existing attribute"),
        "edit": _("Edit the selected attribute"),
        "up": _("Move the selected attribute upwards"),
        "down": _("Move the selected attribute downwards"),
    }

    # index = column in model. Value =
    #  (name, sortcol in model, width, markup/text, weigth_col
    _column_names = [
        (_("Type"), 0, 250, TEXT_COL, -1, None),
        (_("Value"), 1, 200, TEXT_EDIT_COL, -1, None),
        (_("Source"), 2, 30, ICON_COL, -1, "gramps-source"),
        (_("Private"), 3, 30, ICON_COL, -1, "gramps-lock"),
    ]

    def __init__(self, dbstate, uistate, track, data, config_key):
        """
        Initialize the displaytab. The dbstate and uistate is needed
        track is the list of parent windows
        data is an attribute_list (as obtained by AttributeBase) to display and
            edit
        """
        self.data = data
        # the attribute of the new row, until it has a type
        self.new_attr: AttributeRoot | None = None
        # the attribute added last in the list
        self.added_attr: AttributeRoot | None = None
        # the attribute being edited in the list, and its type
        self.edited_attr: AttributeRoot | None = None
        self.edited_type: AttributeType | SrcAttributeType | None = None
        EmbeddedList.__init__(
            self,
            dbstate,
            uistate,
            track,
            _("_Attributes"),
            self._MODEL_CLASS,
            config_key,
            move_buttons=True,
        )

    def get_editor(self):
        from .. import EditAttribute

        return EditAttribute

    def get_user_values(self):
        return self.dbstate.db.get_person_attribute_types()

    def get_icon_name(self):
        return "gramps-attribute"

    def get_data(self):
        return self.data

    def column_order(self):
        return ((1, 2), (1, 3), (1, 0), (1, 1))

    def get_selected(self) -> AttributeRoot | None:
        """
        Return the selected attribute, unless it is a new one without a type.

        :returns: The selected attribute.
        :rtype: AttributeRoot | None
        """
        attr = EmbeddedList.get_selected(self)
        return None if attr is self.new_attr else attr

    def setup_editable_col(self) -> None:
        """
        Set the functions called when a value is edited in the list.
        """
        self.edit_col_funcs = {
            self._VALUE_COL: {
                "edit_start": self.cb_value_edit_start,
                "edited": self.cb_value_edited,
            }
        }

    def build_columns(self) -> None:
        """
        Build the columns, with a list of the types in the type column.
        """
        EmbeddedList.build_columns(self)
        shown = [col for visible, col in self.column_order() if visible]
        self.type_column = self.columns[shown.index(self._TYPE_COL)]
        self.value_column = self.columns[shown.index(self._VALUE_COL)]

        renderer = Gtk.CellRendererCombo()
        renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
        # the types are filled in when the editing starts
        renderer.set_property("model", Gtk.ListStore(int, str))
        renderer.set_property("text-column", 1)
        renderer.set_property("editable", not self.dbstate.db.readonly)
        renderer.connect("editing-started", self.cb_type_edit_start)
        renderer.connect("edited", self.cb_type_edited)
        renderer.connect("editing-canceled", self.cb_type_canceled)
        self.type_column.clear()
        self.type_column.pack_start(renderer, True)
        self.type_column.add_attribute(renderer, "text", self._TYPE_COL)

    def double_click(self, obj: Gtk.TreeView, event: Gdk.EventButton) -> None:
        """
        Open the attribute editor, unless a cell editable in the list is clicked.

        :param obj: The list.
        :type obj: Gtk.TreeView
        :param event: The mouse event.
        :type event: Gdk.EventButton
        """
        if not self.dbstate.db.readonly:
            place = self.tree.get_path_at_pos(int(event.x), int(event.y))
            if place and place[1] in (self.type_column, self.value_column):
                return
        EmbeddedList.double_click(self, obj, event)

    def post_rebuild(self, prebuildpath: Gtk.TreePath | None) -> None:
        """
        Forget the new row, which is not in the rebuilt list.

        :param prebuildpath: The path selected before the rebuild.
        :type prebuildpath: Gtk.TreePath | None
        """
        self.new_attr = None

    def _get_row(self, attr: AttributeRoot | None) -> Gtk.TreeModelRow | None:
        """
        Return the row of an attribute.

        :param attr: The attribute to look for.
        :type attr: AttributeRoot | None
        :returns: The row, or ``None`` if the attribute is not in the list.
        :rtype: Gtk.TreeModelRow | None
        """
        for row in self.model:
            if row[self._HANDLE_COL] is attr:
                return row
        return None

    def _edit_cell(
        self, attr: AttributeRoot | None, column: Gtk.TreeViewColumn
    ) -> None:
        """
        Start editing a cell in the list.

        :param attr: The attribute to edit.
        :type attr: AttributeRoot | None
        :param column: The column to edit.
        :type column: Gtk.TreeViewColumn
        """
        row = self._get_row(attr)
        if row:
            self.tree.set_cursor(row.path, column, True)

    def _remove_new_row(self, attr: AttributeRoot | None) -> bool:
        """
        Remove the new row if it did not get a type.

        :param attr: The attribute of the new row.
        :type attr: AttributeRoot | None
        :returns: ``False``, to be called only once when idle.
        :rtype: bool
        """
        if attr and attr is self.new_attr:
            row = self._get_row(attr)
            self.new_attr = None
            if row:
                self.model.remove(row.iter)
        return False

    def add_button_clicked(self, obj: Gtk.Widget | None) -> None:
        """
        Add a row to the list, and start editing its type.

        :param obj: The widget used.
        :type obj: Gtk.Widget | None
        """
        self._remove_new_row(self.new_attr)
        self.new_attr = self._ATTR_CLASS()
        node = self.model.append_attribute(self.new_attr)
        self.model.set_value(node, self._TYPE_COL, "")
        self._edit_cell(self.new_attr, self.type_column)

    def cb_type_edit_start(
        self, renderer: Gtk.CellRendererCombo, combo: Gtk.ComboBox, path: str
    ) -> None:
        """
        Offer the same types as the attribute editor.

        :param renderer: The renderer of the cell.
        :type renderer: Gtk.CellRendererCombo
        :param combo: The widget editing the cell.
        :type combo: Gtk.ComboBox
        :param path: The path of the row.
        :type path: str
        """
        attr = self.model[path][self._HANDLE_COL]
        edited_type = type(attr.get_type())(attr.get_type())
        self.edited_attr = attr
        self.edited_type = edited_type
        MonitoredDataType(
            combo,
            edited_type.set,
            lambda: edited_type,
            custom_values=self.get_user_values(),
        )
        # as low as the row, to keep the baseline of the text
        combo.get_style_context().add_class("cell-editor")
        entry = combo.get_child()
        if attr is self.new_attr:
            entry.set_text("")
        entry.connect("key-press-event", self.cb_type_key_press, combo)
        entry.connect("focus-out-event", self.cb_focus_out, combo)

    def cb_focus_out(
        self, entry: Gtk.Entry, event: Gdk.EventFocus, widget: Gtk.CellEditable
    ) -> bool:
        """
        Finish the editing when the cell is left. GTK would leave it open, and
        the type would be lost.

        :param entry: The entry in the cell.
        :type entry: Gtk.Entry
        :param event: The focus event.
        :type event: Gdk.EventFocus
        :param widget: The widget editing the cell.
        :type widget: Gtk.CellEditable
        :returns: ``False``, to continue with the event.
        :rtype: bool
        """

        def cb_left() -> bool:
            """
            Finish, unless another window or the list of types was opened.
            """
            inside = entry.is_focus()
            if isinstance(widget, Gtk.ComboBox):
                inside = widget.props.popup_shown or widget.get_focus_child()
            if widget.get_parent() and not inside:
                widget.editing_done()
                widget.remove_widget()
            return False

        # wait until it is known which widget has the focus
        GLib.idle_add(cb_left)
        return False

    def cb_type_key_press(
        self, entry: Gtk.Entry, event: Gdk.EventKey, combo: Gtk.ComboBox
    ) -> bool:
        """
        Continue with the value when the type is finished.

        :param entry: The entry of the type.
        :type entry: Gtk.Entry
        :param event: The key event.
        :type event: Gdk.EventKey
        :param combo: The widget editing the cell.
        :type combo: Gtk.ComboBox
        :returns: Whether the key was handled.
        :rtype: bool
        """
        if event.keyval not in _NEXT_KEYS:
            return False
        combo.editing_done()
        combo.remove_widget()
        if str(self.edited_type):
            self._edit_cell(self.edited_attr, self.value_column)
        return True

    def cb_type_edited(
        self, renderer: Gtk.CellRendererCombo, path: str, text: str
    ) -> None:
        """
        Store the type. A new attribute is added to the data when it has a type.

        :param renderer: The renderer of the cell.
        :type renderer: Gtk.CellRendererCombo
        :param path: The path of the row.
        :type path: str
        :param text: The text entered.
        :type text: str
        """
        attr = self.edited_attr
        row = self._get_row(attr)
        if attr is None or row is None:
            return
        if not str(self.edited_type):
            if attr is self.new_attr:
                # the row can not be removed while its editing is being finished
                GLib.idle_add(self._remove_new_row, self.new_attr)
            else:
                GLib.idle_add(self._show_type_error)
            return
        if attr is self.new_attr:
            self.new_attr = None
            self.added_attr = attr
            self.get_data().append(attr)
        elif attr.get_type() == self.edited_type:
            return
        attr.set_type(self.edited_type)
        self.changed = True
        row[self._TYPE_COL] = str(self.edited_type)
        self._set_label()
        self._selection_changed()

    def cb_type_canceled(self, renderer: Gtk.CellRendererCombo) -> None:
        """
        Remove the new row if the editing of its type is canceled.

        :param renderer: The renderer of the cell.
        :type renderer: Gtk.CellRendererCombo
        """
        GLib.idle_add(self._remove_new_row, self.edited_attr)

    def _show_type_error(self) -> bool:
        """
        Tell that the type is required. The attribute keeps its former type.

        :returns: ``False``, to be called only once when idle.
        :rtype: bool
        """
        ErrorDialog(
            _("Cannot save attribute"),
            _("The attribute type cannot be empty"),
            parent=self.get_toplevel(),
        )
        return False

    def cb_value_edit_start(
        self, renderer: Gtk.CellRendererText, entry: Gtk.Entry, path: str, colnr: int
    ) -> None:
        """
        Store the value while it is typed, as the attribute editor does.

        :param renderer: The renderer of the cell.
        :type renderer: Gtk.CellRendererText
        :param entry: The widget editing the cell.
        :type entry: Gtk.Entry
        :param path: The path of the row.
        :type path: str
        :param colnr: The column in the model.
        :type colnr: int
        """
        attr = self.model[path][self._HANDLE_COL]
        self.edited_attr = attr
        entry.get_style_context().add_class("cell-editor")
        MonitoredEntry(entry, attr.set_value, attr.get_value)
        entry.connect("key-press-event", self.cb_value_key_press, attr.get_value())
        entry.connect("focus-out-event", self.cb_focus_out, entry)

    def cb_value_key_press(
        self, entry: Gtk.Entry, event: Gdk.EventKey, value: str
    ) -> bool:
        """
        Continue with a new row when the value of an added attribute is finished.

        :param entry: The entry of the value.
        :type entry: Gtk.Entry
        :param event: The key event.
        :type event: Gdk.EventKey
        :param value: The value before the editing.
        :type value: str
        :returns: Whether the key was handled.
        :rtype: bool
        """
        if event.keyval == Gdk.KEY_Escape:
            # the renderer may restore the text of the row drawn last
            entry.set_text(value)
            return False
        back = event.keyval == Gdk.KEY_ISO_Left_Tab
        if not back and event.keyval not in _NEXT_KEYS:
            return False
        attr = self.edited_attr
        entry.editing_done()
        entry.remove_widget()
        # the renderer only tells it if the window is active
        self._store_value(entry.get_text())
        if back:
            self._edit_cell(attr, self.type_column)
        elif attr is self.added_attr:
            self.add_button_clicked(None)
        return True

    def cb_value_edited(
        self, renderer: Gtk.CellRendererText, path: str, text: str, colnr: int
    ) -> None:
        """
        Show the new value in the list.

        :param renderer: The renderer of the cell.
        :type renderer: Gtk.CellRendererText
        :param path: The path of the row.
        :type path: str
        :param text: The text entered.
        :type text: str
        :param colnr: The column in the model.
        :type colnr: int
        """
        self._store_value(text)

    def _store_value(self, text: str) -> None:
        """
        Store the value of the edited attribute, and show it in the list.

        :param text: The text entered.
        :type text: str
        """
        attr = self.edited_attr
        row = self._get_row(attr)
        if attr is None or row is None:
            return
        attr.set_value(text.strip())
        if row[self._VALUE_COL] != attr.get_value():
            row[self._VALUE_COL] = attr.get_value()
            self.changed = True

    def edit_button_clicked(self, obj):
        attr = self.get_selected()
        if attr:
            pname = ""
            try:
                self.get_editor()(
                    self.dbstate,
                    self.uistate,
                    self.track,
                    attr,
                    pname,
                    self.get_user_values(),
                    self.edit_callback,
                )
            except WindowActiveError:
                pass

    def edit_callback(self, name):
        self.changed = True
        self.rebuild()
