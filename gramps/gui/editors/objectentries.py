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
# Standard python modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale

_ = glocale.translation.gettext
import pickle
import re
from typing import Any

import logging

_LOG = logging.getLogger(".objectentries")

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.lib import Person, Place, Source, Media, Note
from gramps.gen.types import PlaceHandle
from .editperson import EditPerson
from .editplace import EditPlace
from .editsource import EditSource
from .editmedia import EditMedia
from .editnote import EditNote
from ..selectors import SelectorFactory
from ..ddtargets import DdTargets
from gramps.gen.errors import WindowActiveError
from gramps.gen.display.place import displayer as place_displayer
from gramps.gen.display.name import displayer as name_displayer


# -------------------------------------------------------------------------
#
# ObjEntry
#
# -------------------------------------------------------------------------
class ObjEntry:
    """
    Handles the selection of a existing or new Object. Supports Drag and Drop
    to select the object.
    This is the base class to create a real entry
    """

    EMPTY_TEXT = ""
    EMPTY_TEXT_RED = ""
    EDIT_STR = ""
    SHARE_STR = ""
    ADD_STR = ""
    DEL_STR = ""
    _DND_TYPE = None
    _DND_ICON = ""

    def __init__(
        self,
        dbstate,
        uistate,
        track,
        label,
        label_event_box,
        set_val,
        get_val,
        add_edt,
        share,
        callback=None,
    ):
        """Pass the dbstate and uistate and present track.
        label is a Gtk.Label that shows the persent value
        label_event_box is a Gtk.EventBox used for allowing drag from the label
        set_val is function that is called when handle changes, use it
            to update the calling module
        get_val is function that is called to obtain handle from calling
            module
        share is the Gtk.Button to call the object selector or del connect
        add_edt is the Gtk.Button with add or edit value. Pass None if
            this button should not be present.
        """
        self.label = label
        self.label_event_box = label_event_box
        self.add_edt = add_edt
        self.share = share
        self.dbstate = dbstate
        self.db = dbstate.db
        self.get_val = get_val
        self.set_val = set_val
        self.uistate = uistate
        self.track = track
        self.callback = callback

        # set the object specific code
        self._init_object()

        # check if valid object:
        handle = self.get_val()
        if handle:
            obj = self.get_from_handle(handle)
            if not obj:
                # invalid val, set it to None
                self.set_val(None)
        if self.get_val():
            self.set_button(True)
            obj = self.get_from_handle(self.get_val())
            name = self.get_label(obj)
        else:
            name = ""
            self.set_button(False)

        if self.db.readonly:
            if self.add_edt is not None:
                self.add_edt.set_sensitive(False)
            self.share.set_sensitive(False)
        else:
            if self.add_edt is not None:
                self.add_edt.set_sensitive(True)
            self.share.set_sensitive(True)

        if self.add_edt is not None:
            self.add_edt.connect("clicked", self.add_edt_clicked)
        self.share.connect("clicked", self.share_clicked)

        if not self.db.readonly and not name:
            if self.add_edt is None:
                self.label.set_text(self.EMPTY_TEXT_RED)
            else:
                self.label.set_text(self.EMPTY_TEXT)
            self.label.set_use_markup(True)
        else:
            self.label.set_text(name)
        self.label.set_ellipsize(Pango.EllipsizeMode.END)
        if self.callback:
            self.callback()

    def _update_dnd_capability(self):
        """
        Connect drag and drop of object entry
            Drop is always allowed
            Drag only allowed when object is set
        """
        if not self._DND_TYPE:
            return
        if not self.label.drag_dest_get_target_list():
            self.label.drag_dest_set(
                Gtk.DestDefaults.ALL, [self._DND_TYPE.target()], Gdk.DragAction.COPY
            )
            self.label.connect("drag_data_received", self.drag_data_received)
        # Set the drag action from this box
        if self.get_val():
            if not self.label.drag_source_get_target_list():
                self.label_event_box.drag_source_set(
                    Gdk.ModifierType.BUTTON1_MASK,
                    [self._DND_TYPE.target()],
                    Gdk.DragAction.COPY,
                )
                if self._DND_ICON:
                    self.label_event_box.drag_source_set_icon_name(self._DND_ICON)
                self.label_event_box.connect("drag_data_get", self.drag_data_get)
        else:
            if self.label.drag_source_get_target_list():
                self.label_event_box.drag_source_unset()

    def _init_object(self):
        """inheriting objects can use this to set extra variables"""
        pass

    def get_from_handle(self, handle):
        """return the object given the hande
        inheriting objects must set this
        """
        pass

    def get_label(self, object):
        """return the label
        inheriting objects must set this
        """
        pass

    def after_edit(self, obj):
        name = self.get_label(obj)
        self.label.set_text(name)
        if self.callback:
            self.callback()

    def add_edt_clicked(self, obj):
        """if value, edit, if no value, call editor on new object"""
        if self.get_val():
            obj = self.get_from_handle(self.get_val())
            self.call_editor(obj)
        else:
            self.call_editor()

    def call_editor(self, obj):
        """inheriting objects must set this"""
        pass

    def call_selector(self):
        """inheriting objects must set this"""
        pass

    def drag_data_received(self, widget, context, x, y, selection, info, time):
        drag_type, idval, obj, val = pickle.loads(selection.get_data())
        data = self.get_from_handle(obj)
        self.obj_added(data)

    def drag_data_get(self, widget, context, sel_data, info, time):
        # get the selected object, returning if not is defined
        if info == self._DND_TYPE.app_id:
            data = (self._DND_TYPE.drag_type, id(self), self.get_val(), 0)
            sel_data.set(self._DND_TYPE.atom_drag_type, 8, pickle.dumps(data))

    def obj_added(self, data):
        """callback from adding an object to the entry"""
        self.set_val(data.handle)
        self.label.set_text(self.get_label(data))
        self.set_button(True)
        if self.callback:
            self.callback()

    def share_clicked(self, obj):
        """if value, delete connect, in no value, select existing object"""
        if self.get_val():
            self.set_val(None)
            self.label.set_text(self.EMPTY_TEXT)
            self.label.set_use_markup(True)
            self.set_button(False)
            if self.callback:
                self.callback()
        else:
            select = self.call_selector()
            obj = select.run()
            if obj:
                self.obj_added(obj)

    def set_button(self, use_add):
        """This sets the correct image to the two buttons.
        If False: select icon and add icon
        If True:  remove icon and edit icon
        """
        if self.add_edt is not None:
            list(map(self.add_edt.remove, self.add_edt.get_children()))
        for i in self.share.get_children():
            self.share.remove(i)

        if use_add:
            image = Gtk.Image()
            image.set_from_icon_name("list-remove", Gtk.IconSize.BUTTON)
            image.show()
            self.share.add(image)
            self.share.set_tooltip_text(self.DEL_STR)
            if self.add_edt is not None:
                image = Gtk.Image()
                image.set_from_icon_name("gtk-edit", Gtk.IconSize.BUTTON)
                image.show()
                self.add_edt.add(image)
                self.add_edt.set_tooltip_text(self.EDIT_STR)
        else:
            image = Gtk.Image()
            image.set_from_icon_name("gtk-index", Gtk.IconSize.BUTTON)
            image.show()
            self.share.add(image)
            self.share.set_tooltip_text(self.SHARE_STR)
            if self.add_edt is not None:
                image = Gtk.Image()
                image.set_from_icon_name("list-add", Gtk.IconSize.BUTTON)
                image.show()
                self.add_edt.add(image)
                self.add_edt.set_tooltip_text(self.ADD_STR)
        self._update_dnd_capability()


class PersonEntry(ObjEntry):
    """
    Handles the selection of a existing or new Person. Supports Drag and Drop
    to select a person.
    """

    EMPTY_TEXT = "<i>%s</i>" % _(
        "To select a person, use drag-and-drop " "or use the buttons"
    )
    EMPTY_TEXT_RED = "<i>%s</i>" % _("No person given, click button to select one")
    EDIT_STR = _("Edit person")
    SHARE_STR = _("Select an existing person")
    ADD_STR = _("Add a new person")
    DEL_STR = _("Remove person")
    _DND_TYPE = DdTargets.PERSON_LINK
    _DND_ICON = "gramps-person"

    def __init__(
        self,
        dbstate,
        uistate,
        track,
        label,
        label_event_box,
        set_val,
        get_val,
        add_edt,
        share,
        skip=[],
    ):
        ObjEntry.__init__(
            self,
            dbstate,
            uistate,
            track,
            label,
            label_event_box,
            set_val,
            get_val,
            add_edt,
            share,
        )
        self.skip = skip

    def get_from_handle(self, handle):
        """return the object given the hande"""
        return self.db.get_person_from_handle(handle)

    def get_label(self, person):
        person_name = name_displayer.display(person)
        return "%s \u2068[%s]\u200e\u2069" % (person_name, person.gramps_id)

    def call_editor(self, obj=None):
        if obj is None:
            person = Person()
            func = self.obj_added
        else:
            person = obj
            func = self.after_edit
        try:
            EditPerson(self.dbstate, self.uistate, self.track, person, func)
        except WindowActiveError:
            pass

    def call_selector(self):
        cls = SelectorFactory("Person")
        return cls(self.dbstate, self.uistate, self.track, skip=self.skip)


class PlaceEntry(ObjEntry):
    """
    Handles the selection of a existing or new Place. Supports Drag and Drop
    to select a place.
    """

    EMPTY_TEXT = "<i>%s</i>" % _(
        "To select a place, use drag-and-drop " "or use the buttons"
    )
    EMPTY_TEXT_RED = "<i>%s</i>" % _("No place given, click button to select one")
    EDIT_STR = _("Edit place")
    SHARE_STR = _("Select an existing place")
    ADD_STR = _("Add a new place")
    DEL_STR = _("Remove place")
    _DND_TYPE = DdTargets.PLACE_LINK
    _DND_ICON = "gramps-place"

    def __init__(
        self,
        dbstate,
        uistate,
        track,
        label,
        label_event_box,
        set_val,
        get_val,
        add_edt,
        share,
        skip=[],
    ):
        ObjEntry.__init__(
            self,
            dbstate,
            uistate,
            track,
            label,
            label_event_box,
            set_val,
            get_val,
            add_edt,
            share,
        )
        self.skip = skip

    def get_from_handle(self, handle):
        """return the object given the hande"""
        return self.db.get_place_from_handle(handle)

    def get_label(self, place):
        place_title = place_displayer.display(self.db, place)
        # When part of the place title contains RTL text, the gramps_id gets
        # messed up; so use Unicode FSI/PDI and LRM chars to isolate it.
        # see bug 10124 and PR924
        return "%s \u2068[%s]\u200e\u2069" % (place_title, place.gramps_id)

    def call_editor(self, obj=None):
        if obj is None:
            place = Place()
            func = self.obj_added
        else:
            place = obj
            func = self.after_edit
        try:
            EditPlace(self.dbstate, self.uistate, self.track, place, func)
        except WindowActiveError:
            pass

    def call_selector(self):
        cls = SelectorFactory("Place")
        return cls(self.dbstate, self.uistate, self.track, skip=self.skip)


# -------------------------------------------------------------------------
#
# EventPlaceEntry
#
# -------------------------------------------------------------------------
class EventPlaceEntry(PlaceEntry):
    """
    Handles the place of an event. If enabled in the preferences, an existing
    place can be typed as long as the event has no place.
    """

    def _init_object(self) -> None:
        """Create the entry, shown instead of the label if there is no place"""
        self.entry: Any = None
        if self.db.readonly or not config.get("behavior.simple-event-place"):
            return
        # search key, title and handle
        self._places: list[tuple[str, str, PlaceHandle]] | None = None
        self._typed = ""  # the text without the suggested part
        # the place suggested in the entry, and the one selected in the list
        self._suggested: PlaceHandle | None = None
        self._highlighted: PlaceHandle | None = None
        self._idle_id = 0
        self._updating = False

        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text(_("Type the beginning of an existing place"))
        self.entry.set_no_show_all(True)
        self.label_event_box.set_no_show_all(True)
        box = self.label_event_box.get_parent()
        box.pack_start(self.entry, True, True, 0)
        box.reorder_child(self.entry, 0)

        # must be connected before the completion connects its own handler
        self.entry.connect("key-press-event", self.cb_key_pressed)
        self.entry.connect("changed", self.cb_entry_changed)
        self.entry.connect("focus-in-event", self.cb_focus_in)
        self.entry.connect("focus-out-event", self.cb_focus_out)
        self.entry.connect("destroy", self.cb_entry_destroyed)

        self.completion = Gtk.EntryCompletion()
        self.completion.set_model(Gtk.ListStore(str, str, str))
        self.completion.set_text_column(0)
        self.completion.set_match_func(self.cb_match)
        self.completion.set_inline_selection(True)
        self.completion.connect("cursor-on-match", self.cb_cursor_on_match)
        self.completion.connect("match-selected", self.cb_match_selected)
        self.entry.set_completion(self.completion)

        self.entry.drag_dest_set(
            Gtk.DestDefaults.ALL, [self._DND_TYPE.target()], Gdk.DragAction.COPY
        )
        self.entry.connect("drag_data_received", self.cb_entry_drag_data_received)

    def set_button(self, use_add: bool) -> None:
        """Show the entry if there is no place, otherwise the label"""
        PlaceEntry.set_button(self, use_add)
        if self.entry:
            self._set_text("")
            self._typed = ""
            self.entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, None)
            self.entry.set_visible(not use_add)
            self.label_event_box.set_visible(use_add)

    @staticmethod
    def _search_key(text: str) -> str:
        """Ignore case and the kind of separator: '91. and' is '91., And'"""
        return re.sub(r"[\s.,]+", " ", text.lstrip()).casefold()

    def _load_places(self) -> list[tuple[str, str, PlaceHandle]]:
        """Get the titles of all places, telling apart those with equal title"""
        places = []
        for place in self.db.iter_places():
            title = place_displayer.display(self.db, place)
            key = self._search_key(title)
            places.append((key, title, place.handle, self.get_label(place)))
        places.sort(key=lambda item: (item[0], item[3]))
        titles = [item[1] for item in places]
        duplicates = {
            title for title, following in zip(titles, titles[1:]) if title == following
        }
        model = Gtk.ListStore(str, str, str)
        for key, title, handle, label in places:
            model.append((label if title in duplicates else title, key, handle))
        self.completion.set_model(model)
        return [item[:3] for item in places]

    def _get_matches(self, text: str) -> list[tuple[str, str, PlaceHandle]]:
        """Return the places starting with the text"""
        key = self._search_key(text)
        if not key.strip():
            return []
        if self._places is None:
            self._places = self._load_places()
        return [item for item in self._places if item[0].startswith(key)]

    def cb_match(
        self, completion: Gtk.EntryCompletion, dummy: str, row: Gtk.TreeIter
    ) -> bool:
        """
        Return whether the place in a row starts with the typed text
        """
        key = self._search_key(self._typed)
        return bool(key.strip()) and completion.get_model()[row][1].startswith(key)

    def _set_text(self, text: str) -> None:
        """Set the text without treating it as typed by the user"""
        self._updating = True
        self.entry.set_text(text)
        self._updating = False
        self._suggested = None
        self._highlighted = None

    def cb_entry_changed(self, entry: Gtk.Entry) -> None:
        """Suggest a place if text is added, but not while deleting"""
        if self._updating:
            return
        text = entry.get_text()
        added = len(text) > len(self._typed)
        self._typed = text
        self._suggested = None
        self._highlighted = None
        matches = self._get_matches(text)
        unknown = bool(text.strip()) and not matches
        entry.set_icon_from_icon_name(
            Gtk.EntryIconPosition.SECONDARY, "dialog-warning" if unknown else None
        )
        if unknown:
            entry.set_icon_tooltip_text(
                Gtk.EntryIconPosition.SECONDARY, _("There is no such place")
            )
        if self._idle_id:
            GLib.source_remove(self._idle_id)
            self._idle_id = 0
        if added and matches:
            # the entry still moves the cursor after this signal
            self._idle_id = GLib.idle_add(self.cb_suggest, priority=GLib.PRIORITY_HIGH)

    def cb_suggest(self) -> bool:
        """Show the rest of the first matching place as selected text"""
        self._idle_id = 0
        typed = self._typed
        if self.entry.get_position() != len(typed):
            return False  # typing in the middle of the text
        dummy, title, handle = self._get_matches(typed)[0]
        key = self._search_key(typed)
        rest = next(
            title[pos:]
            for pos in range(len(title) + 1)
            if self._search_key(title[:pos]).startswith(key)
        )
        if typed[-1].isspace():
            rest = rest.lstrip(" .,")
        self._set_text(typed + rest)
        self._suggested = handle
        self.entry.select_region(len(typed), -1)
        return False

    def _suggestion_visible(self) -> bool:
        """Return True if the suggested text is still shown as such"""
        return bool(self._suggested) and self.entry.get_selection_bounds() == (
            len(self._typed),
            self.entry.get_text_length(),
        )

    def cb_key_pressed(self, entry: Gtk.Entry, event: Gdk.Event) -> bool:
        """Accept the suggestion with Tab or Enter"""
        if event.keyval not in (Gdk.KEY_Tab, Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            return False
        if self._idle_id:
            GLib.source_remove(self._idle_id)
            self.cb_suggest()
        if self._highlighted:
            handle = self._highlighted
        elif self._suggested and (self._suggestion_visible() or self._is_complete()):
            handle = self._suggested
            title = place_displayer.display(self.db, self.get_from_handle(handle))
            if len([item for item in self._places or [] if item[1] == title]) > 1:
                # complete the text, but let the user choose from the list
                self._typed = title
                self._set_text(title)
                self.entry.set_position(-1)
                return True
        else:
            return False
        self._accept(handle)
        return True

    def _is_complete(self) -> bool:
        """Return True if the suggestion adds nothing to the typed text"""
        return bool(self._suggested) and self.entry.get_text() == self._typed

    def _accept(self, handle: PlaceHandle) -> None:
        """Use the place for the event"""
        self.obj_added(self.get_from_handle(handle))
        if self.add_edt.get_window():
            self.add_edt.grab_focus()

    def cb_cursor_on_match(
        self,
        completion: Gtk.EntryCompletion,
        model: Gtk.TreeModel,
        treeiter: Gtk.TreeIter,
    ) -> bool:
        """
        Remember the place highlighted in the list
        """
        self._highlighted = model[treeiter][2]
        return True  # leave the typed text alone

    def cb_match_selected(
        self,
        completion: Gtk.EntryCompletion,
        model: Gtk.TreeModel,
        treeiter: Gtk.TreeIter,
    ) -> bool:
        """
        Use the place chosen from the list
        """
        self._accept(model[treeiter][2])
        return True

    def cb_focus_in(self, entry: Gtk.Entry, event: Gdk.Event) -> bool:
        """Places can have been changed in the meantime"""
        self._places = None
        return False

    def cb_focus_out(self, entry: Gtk.Entry, event: Gdk.Event) -> bool:
        """Use the place if the text can only mean that one"""
        if self.get_val():
            return False
        text = self._typed if self._suggestion_visible() else entry.get_text()
        matches = self._get_matches(text)
        key = self._search_key(text)
        exact = [item for item in matches if item[0] == key]
        if len(exact) == 1 or (not exact and len(matches) == 1):
            self.obj_added(self.get_from_handle((exact or matches)[0][2]))
        return False

    def cb_entry_destroyed(self, entry: Gtk.Entry) -> None:
        """
        Do not suggest anything after the editor is closed
        """
        if self._idle_id:
            GLib.source_remove(self._idle_id)
            self._idle_id = 0

    def cb_entry_drag_data_received(self, widget: Gtk.Entry, *args: Any) -> None:
        """Take the dropped place, do not let the entry handle it as text"""
        widget.stop_emission_by_name("drag_data_received")
        self.drag_data_received(widget, *args)


class SourceEntry(ObjEntry):
    """
    Handles the selection of a existing or new Source. Supports Drag and Drop
    to select a source.
    """

    EMPTY_TEXT = "<i>%s</i>" % _(
        "To select a source, use drag-and-drop " "or use the buttons"
    )
    EMPTY_TEXT_RED = "<i>%s</i>" % _("First add a source using the button")
    EDIT_STR = _("Edit source")
    SHARE_STR = _("Select an existing source")
    ADD_STR = _("Add a new source")
    DEL_STR = _("Remove source")
    _DND_TYPE = DdTargets.SOURCE_LINK
    _DND_ICON = "gramps-source"

    def __init__(
        self,
        dbstate,
        uistate,
        track,
        label,
        label_event_box,
        set_val,
        get_val,
        add_edt,
        share,
        callback,
    ):
        ObjEntry.__init__(
            self,
            dbstate,
            uistate,
            track,
            label,
            label_event_box,
            set_val,
            get_val,
            add_edt,
            share,
            callback,
        )

    def get_from_handle(self, handle):
        """return the object given the handle"""
        return self.db.get_source_from_handle(handle)

    def get_label(self, source):
        return "%s \u2068[%s]\u200e\u2069" % (source.get_title(), source.gramps_id)

    def call_editor(self, obj=None):
        if obj is None:
            source = Source()
            func = self.obj_added
        else:
            source = obj
            func = self.after_edit
        try:
            EditSource(self.dbstate, self.uistate, self.track, source, func)
        except WindowActiveError:
            pass

    def call_selector(self):
        cls = SelectorFactory("Source")
        return cls(self.dbstate, self.uistate, self.track)


# FIXME isn't used anywhere
class MediaEntry(ObjEntry):
    """
    Handles the selection of a existing or new media. Supports Drag and Drop
    to select a media object.
    """

    EMPTY_TEXT = "<i>%s</i>" % _(
        "To select a media object, use drag-and-drop " "or use the buttons"
    )
    EMPTY_TEXT_RED = "<i>%s</i>" % _("No image given, click button to select one")
    EDIT_STR = _("Edit media object")
    SHARE_STR = _("Select an existing media object")
    ADD_STR = _("Add a new media object")
    DEL_STR = _("Remove media object")
    _DND_TYPE = DdTargets.MEDIAOBJ
    _DND_ICON = "gramps-media"

    def __init__(
        self,
        dbstate,
        uistate,
        track,
        label,
        label_event_box,
        set_val,
        get_val,
        add_edt,
        share,
    ):
        ObjEntry.__init__(
            self,
            dbstate,
            uistate,
            track,
            label,
            label_event_box,
            set_val,
            get_val,
            add_edt,
            share,
        )

    def get_from_handle(self, handle):
        """return the object given the hande"""
        return self.db.get_media_from_handle(handle)

    def get_label(self, object):
        return "%s \u2068[%s]\u200e\u2069" % (
            object.get_description(),
            object.gramps_id,
        )

    def call_editor(self, obj=None):
        if obj is None:
            object = Media()
            func = self.obj_added
        else:
            object = obj
            func = self.after_edit
        try:
            EditMedia(self.dbstate, self.uistate, self.track, object, func)
        except WindowActiveError:
            pass

    def call_selector(self):
        cls = SelectorFactory("Media")
        return cls(self.dbstate, self.uistate, self.track)


# FIXME isn't used anywhere
class NoteEntry(ObjEntry):
    """
    Handles the selection of a existing or new Note. Supports Drag and Drop
    to select a Note.
    """

    EMPTY_TEXT = "<i>%s</i>" % _(
        "To select a note, use drag-and-drop " "or use the buttons"
    )
    EMPTY_TEXT_RED = "<i>%s</i>" % _("No note given, click button to select one")
    EDIT_STR = _("Edit Note")
    SHARE_STR = _("Select an existing note")
    ADD_STR = _("Add a new note")
    DEL_STR = _("Remove note")
    _DND_TYPE = DdTargets.NOTE_LINK
    _DND_ICON = "gramps-notes"

    def __init__(
        self,
        dbstate,
        uistate,
        track,
        label,
        label_event_box,
        set_val,
        get_val,
        add_edt,
        share,
    ):
        ObjEntry.__init__(
            self,
            dbstate,
            uistate,
            track,
            label,
            label_event_box,
            set_val,
            get_val,
            add_edt,
            share,
        )
        self.notetype = None

    def set_notetype(self, type):
        """set a notetype to use in new notes"""
        self.notetype = type

    def get_notetype(self):
        """return the set notetype"""
        return self.notetype

    def get_from_handle(self, handle):
        """return the object given the hande"""
        return self.db.get_note_from_handle(handle)

    def get_label(self, note):
        txt = " ".join(note.get().split())
        if len(txt) > 35:
            txt = txt[:35] + "..."
        return "%s \u2068[%s]\u200e\u2069" % (txt, note.gramps_id)

    def call_editor(self, obj=None):
        if obj is None:
            note = Note()
            note.set_type(self.get_notetype())
            func = self.obj_added
        else:
            note = obj
            func = self.after_edit
        try:
            EditNote(self.dbstate, self.uistate, self.track, note, func)
        except WindowActiveError:
            pass

    def call_selector(self):
        cls = SelectorFactory("Note")
        return cls(self.dbstate, self.uistate, self.track)
