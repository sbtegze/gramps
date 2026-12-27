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
Fixed ordering of the events in a person's life.
"""

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from ..db.base import DbReadBase
from ..lib.event import Event
from ..lib.eventref import EventRef
from ..lib.eventtype import EventType

# -------------------------------------------------------------------------
#
# Constants
#
# -------------------------------------------------------------------------
_BIRTH = 0
_BAPTISM = 1
_MARRIAGE = 2
_OTHER = 3
_DEATH = 4
_CAUSE_DEATH = 5
_BURIAL = 6
_PROBATE = 7

_RANKS = {
    EventType.BIRTH: _BIRTH,
    EventType.BAPTISM: _BAPTISM,
    EventType.CHRISTEN: _BAPTISM,
    EventType.MARRIAGE: _MARRIAGE,
    EventType.MARR_ALT: _MARRIAGE,
    EventType.DEATH: _DEATH,
    EventType.CAUSE_DEATH: _CAUSE_DEATH,
    EventType.BURIAL: _BURIAL,
    EventType.CREMATION: _BURIAL,
    EventType.PROBATE: _PROBATE,
}


def _get_rank(event_ref: EventRef, event: Event) -> int:
    """
    Return the position of an event in the default order.
    """
    if not event_ref.get_role().is_primary():
        # e.g. witness of the birth of somebody else
        return _OTHER
    return _RANKS.get(int(event.get_type()), _OTHER)


def _get_sort_value(rank: int, event: Event) -> int:
    """
    Return the sort value of the date of an event, 0 if there is no date.
    """
    date = event.get_date_object()
    if not date.is_valid():
        return 0
    value = date.get_sort_value()
    if rank >= _DEATH and not date.get_day():
        # an imprecise date must not put the death before the other events of
        # the same month or year
        value += 30 if date.get_month() else 365
    return value


def sort_event_refs(db: DbReadBase, event_refs: list[EventRef]) -> None:
    """
    Sort the list of event references of a person in place.

    Events are ordered by date. Events without a date are placed according to
    the default order: birth, baptism, marriage, other events, death, cause of
    death, burial.

    Some positions do not depend on the date at all: birth is always first,
    baptism is never before birth, and death, cause of death and burial always
    follow each other in this order.
    """
    ranked = []
    for ref in event_refs:
        event = db.get_event_from_handle(ref.ref)
        rank = _get_rank(ref, event)
        ranked.append((rank, _get_sort_value(rank, event), ref))

    births = [value for rank, value, ref in ranked if rank == _BIRTH]
    deaths = [value for rank, value, ref in ranked if rank == _DEATH]
    burials = [value for rank, value, ref in ranked if rank == _BURIAL]

    dated = []
    placed = []  # events placed by the default order
    for item in ranked:
        rank, value, ref = item
        if (
            not value
            or rank == _BIRTH
            or (rank == _BAPTISM and value < max(births, default=0))
            or (rank == _CAUSE_DEATH and (deaths or burials))
            or (rank == _BURIAL and value < max(deaths, default=0))
        ):
            placed.append(item)
        else:
            dated.append(item)

    result = sorted(dated, key=lambda item: (item[1], item[0]))
    for item in sorted(placed, key=lambda item: (item[0], item[1])):
        rank = item[0]
        if rank == _CAUSE_DEATH and deaths:
            # directly after the death, or after the previous cause of death
            index = 1 + max(
                pos
                for pos, other in enumerate(result)
                if other[0] in (_DEATH, _CAUSE_DEATH)
            )
        else:
            index = next(
                (pos for pos, other in enumerate(result) if other[0] > rank),
                len(result),
            )
        result.insert(index, item)
    event_refs[:] = [ref for rank, value, ref in result]
