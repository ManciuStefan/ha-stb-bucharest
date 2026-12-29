"""Decode the TPBI live feed."""

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime

from google.transit import gtfs_realtime_pb2

from .const import MAX_AGE
from .timetable import pattern_of

_CANCELED = (
    gtfs_realtime_pb2.TripDescriptor.CANCELED,
    gtfs_realtime_pb2.TripDescriptor.DELETED,
)
_SCHEDULED = gtfs_realtime_pb2.TripUpdate.StopTimeUpdate.SCHEDULED


class StaleFeedError(Exception):
    """The feed answers, but with old data."""


@dataclass(slots=True, frozen=True)
class Arrival:
    """A predicted call of one vehicle at one stop."""

    route_id: str
    trip_id: str
    pattern: str
    time: datetime


def parse_arrivals(
    content: bytes, stop_ids: Collection[str], now: datetime
) -> dict[str, list[Arrival]]:
    """Return the predicted arrivals at the given stops, soonest first.

    Raises DecodeError for a body that is not a feed.
    """
    feed = gtfs_realtime_pb2.FeedMessage.FromString(content)
    oldest = (now - MAX_AGE).timestamp()
    if feed.header.timestamp < oldest:
        raise StaleFeedError

    result: defaultdict[str, list[Arrival]] = defaultdict(list)
    for entity in feed.entity:
        update = entity.trip_update
        trip = update.trip
        if trip.schedule_relationship in _CANCELED:
            continue
        if update.timestamp and update.timestamp < oldest:
            continue
        for call in update.stop_time_update:
            if call.stop_id not in stop_ids or call.schedule_relationship != _SCHEDULED:
                continue
            # The first stop of a trip has only a departure.
            if not (time := call.arrival.time or call.departure.time):
                continue
            result[call.stop_id].append(
                Arrival(
                    route_id=trip.route_id,
                    trip_id=trip.trip_id,
                    pattern=pattern_of(trip.trip_id, trip.route_id),
                    time=datetime.fromtimestamp(time, UTC),
                )
            )
    for arrivals in result.values():
        arrivals.sort(key=lambda arrival: arrival.time)
    return dict(result)
