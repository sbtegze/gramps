#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2026       sbtegze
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

"""
Compare two persons item by item to choose what a merged person consists of.
"""

# -------------------------------------------------------------------------
#
# Python modules
#
# -------------------------------------------------------------------------
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import zip_longest
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from ..const import GRAMPS_LOCALE as glocale
from ..datehandler import get_date
from ..db.base import DbReadBase
from ..display.name import displayer as name_displayer
from ..display.place import displayer as place_displayer
from ..lib import Event, EventRef, Name, Person
from ..types import EventHandle, FamilyHandle, PersonHandle
from ..utils.db import get_marriage_or_fallback
from ..utils.string import gender as gender_names
from .mergepersonquery import MergePersonQuery

_ = glocale.translation.sgettext

LEFT, RIGHT = 0, 1

NOTE_LENGTH = 200


# -------------------------------------------------------------------------
#
# MergeItem
#
# -------------------------------------------------------------------------
@dataclass(eq=False)
class MergeItem:
    """
    One item of a person. The items of a list with the same kind belong
    together. The extras are the handles of everything attached to an event.
    The keys tell which items are likely to mean the same although their texts
    differ, the strongest first; an empty key matches nothing.
    """

    text: str
    kind: str = ""
    index: int = -1
    sort_value: int = 0
    data: Any = None
    extras: set[str] = field(default_factory=set)
    keys: tuple[Any, ...] = ()


# -------------------------------------------------------------------------
#
# MergeRow
#
# -------------------------------------------------------------------------
@dataclass(eq=False)
class MergeRow:
    """
    The items of the two persons that are shown side by side.
    """

    items: tuple[MergeItem | None, MergeItem | None]

    def is_same(self) -> bool:
        """
        Return whether it makes no difference which side is chosen.

        :returns: True if the items are alike or both are missing.
        :rtype: bool
        """
        left, right = self.items
        if left is None or right is None:
            return left is right
        return left.text == right.text and left.extras == right.extras


# -------------------------------------------------------------------------
#
# MergeSection
#
# -------------------------------------------------------------------------
@dataclass(eq=False)
class MergeSection:
    """
    The rows of one field. If the field is single, only one side of its only
    row can be chosen; otherwise each item can be kept or left out.
    """

    name: str
    title: str
    rows: list[MergeRow]
    single: bool = False


# -------------------------------------------------------------------------
#
# MergeChoices
#
# -------------------------------------------------------------------------
@dataclass
class MergeChoices:
    """
    What the merged person consists of: the side of the surviving record and of
    each single field, and the items of the lists that are left out.
    """

    survivor: int
    gramps_id: int
    single: dict[str, int]
    dropped: set[MergeItem] = field(default_factory=set)


# -------------------------------------------------------------------------
#
# PersonComparison
#
# -------------------------------------------------------------------------
class PersonComparison:
    """
    The data of two persons arranged in sections and rows.
    """

    def __init__(self, database: DbReadBase, person1: Person, person2: Person) -> None:
        """
        Compare two persons.

        :param database: The database of the persons.
        :type database: DbReadBase
        :param person1: The person on the left side.
        :type person1: Person
        :param person2: The person on the right side.
        :type person2: Person
        """
        self.database = database
        self.persons = (person1, person2)
        self.sections = self.__get_single_sections() + self.__get_list_sections()

    # ---------------------------------------------------------------------
    # Choices
    # ---------------------------------------------------------------------
    def get_default_choices(self, survivor: int) -> MergeChoices:
        """
        Suggest what to keep. A single field comes from the survivor, unless it
        is only known of the other person. Everything is kept from the lists,
        except an event that adds nothing to the same event of the survivor.

        :param survivor: The side of the surviving record.
        :type survivor: int
        :returns: The suggested choices.
        :rtype: MergeChoices
        """
        choices = MergeChoices(survivor, survivor, {})
        for section in self.sections:
            if section.single:
                own, other = self.__get_pair(section.rows[0], survivor)
                use_other = other is not None and (own is None or not own.text)
                choices.single[section.name] = 1 - survivor if use_other else survivor
            elif section.name == "event_ref_list":
                for row in section.rows:
                    own, other = self.__get_pair(row, survivor)
                    if (
                        own
                        and other
                        and own.text == other.text
                        and own.data != other.data
                        and other.extras <= own.extras
                    ):
                        choices.dropped.add(other)
            elif section.name == "person_ref_list":
                # The persons cannot be associated with each other any more.
                handles = [person.get_handle() for person in self.persons]
                for row in section.rows:
                    choices.dropped.update(
                        item for item in row.items if item and item.data in handles
                    )
        return choices

    @staticmethod
    def __get_pair(
        row: MergeRow, survivor: int
    ) -> tuple[MergeItem | None, MergeItem | None]:
        """
        Return the items of a row, that of the survivor first.

        :param row: The row.
        :type row: MergeRow
        :param survivor: The side of the surviving record.
        :type survivor: int
        :returns: The item of the survivor and that of the other person.
        :rtype: tuple[MergeItem | None, MergeItem | None]
        """
        return row.items[survivor], row.items[1 - survivor]

    def create_query(self, choices: MergeChoices) -> MergePersonQuery:
        """
        Prepare the merge. The persons are changed, so this can be done only
        once.

        :param choices: What the merged person consists of.
        :type choices: MergeChoices
        :returns: The query that merges the persons when executed.
        :rtype: MergePersonQuery
        """
        phoenix = self.persons[choices.survivor]
        titanic = self.persons[1 - choices.survivor]
        query = MergePersonQuery(self.database, phoenix, titanic)

        dropped: dict[tuple[int, str], set[int]] = {}
        keep_name = True
        for section in self.sections:
            for row in section.rows:
                for side, item in enumerate(row.items):
                    if item is None:
                        continue
                    if section.name in ("birth", "death"):
                        if choices.single[section.name] != side:
                            key = (side, "event_ref_list")
                            dropped.setdefault(key, set()).add(item.index)
                    elif section.single or item not in choices.dropped:
                        continue
                    elif item.index == -1:
                        if side != choices.single["primary_name"]:
                            keep_name = False
                    else:
                        key = (side, section.name)
                        dropped.setdefault(key, set()).add(item.index)
        for (side, list_name), indexes in dropped.items():
            query.drop_items(self.persons[side], list_name, indexes)

        self.__set_single_fields(choices, phoenix, titanic, keep_name)
        return query

    def __set_single_fields(
        self,
        choices: MergeChoices,
        phoenix: Person,
        titanic: Person,
        keep_name: bool,
    ) -> None:
        """
        Set the single fields of the persons as chosen.

        :param choices: What the merged person consists of.
        :type choices: MergeChoices
        :param phoenix: The person that survives.
        :type phoenix: Person
        :param titanic: The person that is deleted.
        :type titanic: Person
        :param keep_name: Whether the other name becomes an alternate name.
        :type keep_name: bool
        """
        side = choices.single["primary_name"]
        name = self.persons[side].get_primary_name()
        other_name = self.persons[1 - side].get_primary_name()
        phoenix.set_primary_name(name)
        # A name that is the same as that of the phoenix is not added.
        titanic.set_primary_name(other_name if keep_name else Name(name))

        phoenix.set_gender(self.persons[choices.single["gender"]].get_gender())
        if "private" in choices.single:
            private = self.persons[choices.single["private"]].get_privacy()
            phoenix.set_privacy(private)
            titanic.set_privacy(private)
        if "familysearch_sync" in choices.single:
            source = self.persons[choices.single["familysearch_sync"]]
            phoenix.set_familysearch_sync(source.get_familysearch_sync())

        if choices.gramps_id != choices.survivor:
            gramps_id = phoenix.get_gramps_id()
            phoenix.set_gramps_id(titanic.get_gramps_id())
            titanic.set_gramps_id(gramps_id)

    # ---------------------------------------------------------------------
    # Sections
    # ---------------------------------------------------------------------
    def __get_single_sections(self) -> list[MergeSection]:
        """
        Return the fields that a person has only once.

        :returns: The sections.
        :rtype: list[MergeSection]
        """
        left, right = self.persons

        def create_section(
            name: str, title: str, get_item: Callable[[Person], MergeItem | None]
        ) -> MergeSection:
            """Create a section with a single row."""
            row = MergeRow((get_item(left), get_item(right)))
            return MergeSection(name, title, [row], single=True)

        sections = [
            create_section(
                "primary_name",
                _("Preferred Name"),
                lambda person: self.__get_name_item(person.get_primary_name(), -1),
            ),
            create_section(
                "gender",
                _("Gender"),
                lambda person: (
                    None
                    if person.get_gender() == Person.UNKNOWN
                    else MergeItem(gender_names[person.get_gender()])
                ),
            ),
            create_section(
                "birth",
                _("Birth"),
                lambda person: self.__get_vital_item(person, person.birth_ref_index),
            ),
            create_section(
                "death",
                _("Death"),
                lambda person: self.__get_vital_item(person, person.death_ref_index),
            ),
            create_section(
                "familysearch_sync",
                _("FamilySearch ID"),
                lambda person: (
                    MergeItem(person.get_familysearch_sync().fsid or "")
                    if person.has_familysearch_sync_data()
                    else None
                ),
            ),
        ]
        if left.get_privacy() != right.get_privacy():
            sections.append(
                create_section(
                    "private",
                    _("Privacy"),
                    lambda person: MergeItem(
                        _("Private") if person.get_privacy() else _("Public")
                    ),
                )
            )
        return [
            section
            for section in sections
            if section.name in ("primary_name", "gender") or any(section.rows[0].items)
        ]

    def __get_list_sections(self) -> list[MergeSection]:
        """
        Return the lists that are not empty for both persons.

        :returns: The sections.
        :rtype: list[MergeSection]
        """
        # The rest of the fields: name of the list, title, text of an item
        fields: list[tuple[str, str, Callable[[Person, int, Any], MergeItem]]] = [
            (
                "alternate_names",
                _("Alternate Names"),
                lambda _person, idx, name: self.__get_name_item(name, idx),
            ),
            (
                "event_ref_list",
                _("Events"),
                lambda _person, idx, ref: self.__get_event_item(ref, idx),
            ),
            ("parent_family_list", _("Parents"), self.__get_parents_item),
            ("family_list", _("Families"), self.__get_family_item),
            ("person_ref_list", _("Associations"), self.__get_association_item),
            ("attribute_list", _("Attributes"), self.__get_attribute_item),
            ("address_list", _("Addresses"), self.__get_address_item),
            ("lds_ord_list", _("LDS Ordinances"), self.__get_lds_item),
            ("media_list", _("Media"), self.__get_media_item),
            ("urls", _("Internet Addresses"), self.__get_url_item),
            ("note_list", _("Notes"), self.__get_note_item),
            ("citation_list", _("Citations"), self.__get_citation_item),
            ("tag_list", _("Tags"), self.__get_tag_item),
        ]
        sections = []
        for list_name, title, get_item in fields:
            sides: list[list[MergeItem]] = []
            for person in self.persons:
                skipped = (
                    (person.birth_ref_index, person.death_ref_index)
                    if list_name == "event_ref_list"
                    else ()
                )
                sides.append(
                    [
                        get_item(person, idx, item)
                        for idx, item in enumerate(getattr(person, list_name))
                        if idx not in skipped
                    ]
                )
            rows = self.__get_rows(*sides)
            if list_name == "event_ref_list":
                rows.sort(key=lambda row: min(i.sort_value for i in row.items if i))
            elif list_name == "alternate_names":
                # The name that is not preferred can become an alternate name.
                left, right = (person.get_primary_name() for person in self.persons)
                row = MergeRow(
                    (self.__get_name_item(left, -1), self.__get_name_item(right, -1))
                )
                texts = {item.text for item in row.items if item and item.text}
                if len(texts) == 2:
                    rows.insert(0, row)
            if rows:
                sections.append(MergeSection(list_name, title, rows))
        return sections

    @staticmethod
    def __get_rows(left: list[MergeItem], right: list[MergeItem]) -> list[MergeRow]:
        """
        Arrange the items so that those belonging together get in one row: the
        same ones first, then those with a common key, then those of the same
        kind.

        :param left: The items of the person on the left side.
        :type left: list[MergeItem]
        :param right: The items of the person on the right side.
        :type right: list[MergeItem]
        :returns: The rows.
        :rtype: list[MergeRow]
        """
        rows = []
        for kind in dict.fromkeys(item.kind for item in left + right):
            rest = [item for item in left if item.kind == kind]
            others = [item for item in right if item.kind == kind]
            levels = max(len(item.keys) for item in rest + others)
            for level in range(-1, levels):
                for item in list(rest):
                    for other in others:
                        if (
                            item.text == other.text
                            if level < 0
                            else item.keys[level]
                            and item.keys[level] == other.keys[level]
                        ):
                            rows.append(MergeRow((item, other)))
                            rest.remove(item)
                            others.remove(other)
                            break
            rows.extend(MergeRow(pair) for pair in zip_longest(rest, others))
        return rows

    # ---------------------------------------------------------------------
    # Items
    # ---------------------------------------------------------------------
    def __get_person_text(self, handle: PersonHandle | None) -> str:
        """
        Return the name and the ID of a person.

        :param handle: The handle of the person.
        :type handle: PersonHandle | None
        :returns: The text, "Unknown" without a person.
        :rtype: str
        """
        if not handle:
            return _("Unknown")
        person = self.database.get_person_from_handle(handle)
        return f"{name_displayer.display(person)} [{person.get_gramps_id()}]"

    def __get_name_key(self, handle: PersonHandle | None) -> str:
        """
        Return the name of a person for finding the same person under another
        ID.

        :param handle: The handle of the person.
        :type handle: PersonHandle | None
        :returns: The name, empty if there is no person or no name.
        :rtype: str
        """
        if not handle:
            return ""
        person = self.database.get_person_from_handle(handle)
        return name_displayer.display(person).strip(" ,").casefold()

    def __get_event_text(self, event: Event) -> str:
        """
        Return the date, the place and the description of an event.

        :param event: The event.
        :type event: Event
        :returns: The text, empty if nothing is known.
        :rtype: str
        """
        place = place_displayer.display_event(self.database, event)
        first_line = ", ".join(filter(None, (get_date(event), place)))
        return "\n".join(filter(None, (first_line, event.get_description())))

    @staticmethod
    def __get_name_item(name: Name, index: int) -> MergeItem:
        """
        Describe a name.

        :param name: The name.
        :type name: Name
        :param index: The position of an alternate name, or -1.
        :type index: int
        :returns: The item.
        :rtype: MergeItem
        """
        text = name_displayer.display_name(name)
        details = [str(name.get_type())] if text else []
        if name.get_call_name():
            details.append(_("Call name: %s") % name.get_call_name())
        if name.get_nick_name():
            details.append(_("Nickname: %s") % name.get_nick_name())
        date = get_date(name)
        if date:
            details.append(date)
        if details:
            text += "\n" + ", ".join(details)
        return MergeItem(
            text,
            index=index,
            extras=set(name.get_citation_list() + name.get_note_list()),
        )

    def __get_event_item(self, event_ref: EventRef, index: int) -> MergeItem:
        """
        Describe an event of a person.

        :param event_ref: The reference to the event.
        :type event_ref: EventRef
        :param index: The position of the reference.
        :type index: int
        :returns: The item.
        :rtype: MergeItem
        """
        handle: EventHandle = event_ref.ref
        event = self.database.get_event_from_handle(handle)
        kind = str(event.get_type())
        if not event_ref.get_role().is_primary():
            kind = f"{kind} ({event_ref.get_role()})"
        extras = set()
        for source in (event, event_ref):
            extras.update(source.get_citation_list() + source.get_note_list())
            extras.update(
                repr(attr.serialize()) for attr in source.get_attribute_list()
            )
        extras.update(media_ref.ref for media_ref in event.get_media_list())
        return MergeItem(
            self.__get_event_text(event),
            kind,
            index,
            event.get_date_object().get_sort_value() or 10**9,
            handle,
            extras,
        )

    def __get_vital_item(self, person: Person, index: int) -> MergeItem | None:
        """
        Describe the birth or the death of a person.

        :param person: The person.
        :type person: Person
        :param index: The position of the reference to the event, or -1.
        :type index: int
        :returns: The item, or ``None`` if the person has no such event.
        :rtype: MergeItem | None
        """
        event_refs = person.get_event_ref_list()
        if not 0 <= index < len(event_refs):
            return None
        return self.__get_event_item(event_refs[index], index)

    def __get_parents_item(
        self, _person: Person, index: int, handle: FamilyHandle
    ) -> MergeItem:
        """
        Describe the parents of a person.

        :param _person: Not used.
        :type _person: Person
        :param index: The position of the family.
        :type index: int
        :param handle: The handle of the family.
        :type handle: FamilyHandle
        :returns: The item.
        :rtype: MergeItem
        """
        family = self.database.get_family_from_handle(handle)
        father = family.get_father_handle()
        mother = family.get_mother_handle()
        lines = [
            f'{_("Father")}: {self.__get_person_text(father)}',
            f'{_("Mother")}: {self.__get_person_text(mother)}',
        ]
        names = (self.__get_name_key(father), self.__get_name_key(mother))
        kind = f'{_("Family")} [{family.get_gramps_id()}]'
        return MergeItem(
            "\n".join([kind] + lines),
            index=index,
            data=handle,
            keys=(
                (father, mother) if father and mother else None,
                father,
                mother,
                names if all(names) else None,
                *names,
            ),
        )

    def __get_family_item(
        self, person: Person, index: int, handle: FamilyHandle
    ) -> MergeItem:
        """
        Describe the partner and the children of a person.

        :param person: The person.
        :type person: Person
        :param index: The position of the family.
        :type index: int
        :param handle: The handle of the family.
        :type handle: FamilyHandle
        :returns: The item.
        :rtype: MergeItem
        """
        family = self.database.get_family_from_handle(handle)
        partner = family.get_father_handle()
        if partner == person.get_handle():
            partner = family.get_mother_handle()
        lines = [
            f'{_("Family")} [{family.get_gramps_id()}]',
            f'{_("Spouse")}: {self.__get_person_text(partner)}',
        ]
        marriage = get_marriage_or_fallback(self.database, family)
        text = ""
        if marriage:
            text = self.__get_event_text(marriage).replace("\n", ", ")
            if text:
                lines.append(f"{marriage.get_type()}: {text}")
        lines.extend(
            f'{_("Child")}: {self.__get_person_text(child_ref.ref)}'
            for child_ref in family.get_child_ref_list()
        )
        name = self.__get_name_key(partner)
        return MergeItem(
            "\n".join(lines),
            index=index,
            data=handle,
            keys=(
                (partner, text) if partner and text else None,
                partner,
                (name, text) if name and text else None,
                text,
                name,
            ),
        )

    def __get_association_item(
        self, _person: Person, index: int, person_ref: Any
    ) -> MergeItem:
        """
        Describe an association.

        :param _person: Not used.
        :type _person: Person
        :param index: The position of the association.
        :type index: int
        :param person_ref: The association.
        :type person_ref: PersonRef
        :returns: The item.
        :rtype: MergeItem
        """
        return MergeItem(
            self.__get_person_text(person_ref.ref),
            person_ref.get_relation(),
            index,
            data=person_ref.ref,
        )

    @staticmethod
    def __get_attribute_item(_person: Person, index: int, attribute: Any) -> MergeItem:
        """
        Describe an attribute.

        :param _person: Not used.
        :type _person: Person
        :param index: The position of the attribute.
        :type index: int
        :param attribute: The attribute.
        :type attribute: Attribute
        :returns: The item.
        :rtype: MergeItem
        """
        return MergeItem(attribute.get_value(), str(attribute.get_type()), index)

    @staticmethod
    def __get_address_item(_person: Person, index: int, address: Any) -> MergeItem:
        """
        Describe an address.

        :param _person: Not used.
        :type _person: Person
        :param index: The position of the address.
        :type index: int
        :param address: The address.
        :type address: Address
        :returns: The item.
        :rtype: MergeItem
        """
        parts = [get_date(address)] + address.get_text_data_list()
        return MergeItem(", ".join(filter(None, parts)), index=index)

    @staticmethod
    def __get_url_item(_person: Person, index: int, url: Any) -> MergeItem:
        """
        Describe an internet address.

        :param _person: Not used.
        :type _person: Person
        :param index: The position of the internet address.
        :type index: int
        :param url: The internet address.
        :type url: Url
        :returns: The item.
        :rtype: MergeItem
        """
        lines = filter(None, (url.get_path(), url.get_description()))
        return MergeItem("\n".join(lines), str(url.get_type()), index)

    def __get_lds_item(self, _person: Person, index: int, ordinance: Any) -> MergeItem:
        """
        Describe an LDS ordinance.

        :param _person: Not used.
        :type _person: Person
        :param index: The position of the ordinance.
        :type index: int
        :param ordinance: The ordinance.
        :type ordinance: LdsOrd
        :returns: The item.
        :rtype: MergeItem
        """
        parts = [
            get_date(ordinance),
            place_displayer.display_event(self.database, ordinance),
            ordinance.get_temple(),
            ordinance.status2str() if ordinance.get_status() else "",
        ]
        return MergeItem(", ".join(filter(None, parts)), ordinance.type2str(), index)

    def __get_media_item(
        self, _person: Person, index: int, media_ref: Any
    ) -> MergeItem:
        """
        Describe a media object. The data is the reference.

        :param _person: Not used.
        :type _person: Person
        :param index: The position of the media object.
        :type index: int
        :param media_ref: The reference to the media object.
        :type media_ref: MediaRef
        :returns: The item.
        :rtype: MergeItem
        """
        media = self.database.get_media_from_handle(media_ref.ref)
        text = f"{media.get_description()} [{media.get_gramps_id()}]"
        return MergeItem(text, index=index, data=media_ref)

    def __get_note_item(self, _person: Person, index: int, handle: Any) -> MergeItem:
        """
        Describe a note with the beginning of its text.

        :param _person: Not used.
        :type _person: Person
        :param index: The position of the note.
        :type index: int
        :param handle: The handle of the note.
        :type handle: NoteHandle
        :returns: The item.
        :rtype: MergeItem
        """
        note = self.database.get_note_from_handle(handle)
        text = note.get().strip()
        if len(text) > NOTE_LENGTH:
            text = text[:NOTE_LENGTH] + "…"
        text = f"{text} [{note.get_gramps_id()}]"
        return MergeItem(text, str(note.get_type()), index, data=handle)

    def __get_citation_item(
        self, _person: Person, index: int, handle: Any
    ) -> MergeItem:
        """
        Describe a citation.

        :param _person: Not used.
        :type _person: Person
        :param index: The position of the citation.
        :type index: int
        :param handle: The handle of the citation.
        :type handle: CitationHandle
        :returns: The item.
        :rtype: MergeItem
        """
        citation = self.database.get_citation_from_handle(handle)
        source = self.database.get_source_from_handle(citation.get_reference_handle())
        parts = (source.get_title(), get_date(citation), citation.get_page())
        text = f'{", ".join(filter(None, parts))} [{citation.get_gramps_id()}]'
        return MergeItem(text, index=index, data=handle)

    def __get_tag_item(self, _person: Person, index: int, handle: Any) -> MergeItem:
        """
        Describe a tag.

        :param _person: Not used.
        :type _person: Person
        :param index: The position of the tag.
        :type index: int
        :param handle: The handle of the tag.
        :type handle: TagHandle
        :returns: The item.
        :rtype: MergeItem
        """
        tag = self.database.get_tag_from_handle(handle)
        return MergeItem(tag.get_name(), index=index, data=handle)
