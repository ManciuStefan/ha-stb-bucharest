"""The names of lines, stops and destinations, taken from the TPBI timetable.

The live feed only carries IDs. The timetable is about 70 MB unpacked, so it is
read once and reduced to a small index that Home Assistant can cache.
"""

from collections import Counter, defaultdict
from collections.abc import Collection
import csv
from dataclasses import asdict, dataclass
import io
from typing import Any, Self
import zipfile

# GTFS route types. The metro is left out: it has no live arrivals.
VEHICLE_TYPES = {
    "0": "tram",
    "900": "tram",
    "3": "bus",
    "700": "bus",
    "11": "trolleybus",
    "800": "trolleybus",
}

MAX_DESTINATIONS_IN_TITLE = 2


def pattern_of(trip_id: str, route_id: str) -> str:
    """Return the line and variant of a trip, such as "1013/0".

    Trip IDs end in "_<variant>_<number>". The live feed has no direction field
    and runs trips the timetable lacks, so the ID is the only link to a direction.
    """
    parts = trip_id.rsplit("_", 2)
    return f"{route_id}/{parts[1] if len(parts) == 3 else ''}"


def route_of(pattern: str) -> str:
    """Return the line ID of a pattern."""
    return pattern.rpartition("/")[0]


@dataclass(slots=True, frozen=True)
class Line:
    """A bus, tram or trolleybus line."""

    name: str
    vehicle: str


@dataclass(slots=True, frozen=True)
class Stop:
    """One platform. The two sides of a street are two stops."""

    name: str
    street: str
    latitude: float
    longitude: float
    # The patterns that continue from here; those that only end here are left out.
    patterns: list[str]


@dataclass(slots=True)
class Timetable:
    """The parts of the timetable the integration needs."""

    etag: str | None
    lines: dict[str, Line]
    stops: dict[str, Stop]
    # The usual destination of each pattern, then the trips that differ from it.
    destinations: dict[str, str]
    trip_destinations: dict[str, str]

    def destination(self, trip_id: str, pattern: str) -> str | None:
        """Return where a trip is going."""
        return self.trip_destinations.get(trip_id) or self.destinations.get(pattern)

    def lines_at(self, stop_id: str) -> dict[str, list[str]]:
        """Return the lines that leave from a stop, each with its destinations."""
        result: dict[str, list[str]] = {}
        if stop := self.stops.get(stop_id):
            for pattern in stop.patterns:
                destinations = result.setdefault(route_of(pattern), [])
                destination = self.destinations[pattern]
                if destination not in destinations:
                    destinations.append(destination)
        return dict(sorted(result.items(), key=lambda item: self._sort_key(item[0])))

    def stop_title(self, stop_id: str, route_ids: Collection[str]) -> str:
        """Name a stop by where the chosen lines go, such as "Eroii → Progresul".

        The two sides of a street share a name, so the name alone is not enough.
        """
        served = self.lines_at(stop_id)
        destinations = list(
            dict.fromkeys(
                served[route_id][0] for route_id in served if route_id in route_ids
            )
        )
        title = self.stops[stop_id].name
        if destinations:
            title += f" → {' / '.join(destinations[:MAX_DESTINATIONS_IN_TITLE])}"
        if (more := len(destinations) - MAX_DESTINATIONS_IN_TITLE) > 0:
            title += f" +{more}"
        return title

    def _sort_key(self, route_id: str) -> tuple[bool, int, str]:
        """Order by number, with the night lines and special lines last."""
        name = self.lines[route_id].name
        digits = "".join(char for char in name if char.isdigit())
        return not name[:1].isdigit(), int(digits or 0), name

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable copy."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Load a copy made by as_dict."""
        return cls(
            etag=data["etag"],
            lines={key: Line(**value) for key, value in data["lines"].items()},
            stops={key: Stop(**value) for key, value in data["stops"].items()},
            destinations=data["destinations"],
            trip_destinations=data["trip_destinations"],
        )


def parse_timetable(content: bytes, etag: str | None) -> Timetable:
    """Reduce the timetable archive to an index. Slow: run it in an executor."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        lines = {
            row["route_id"]: Line(row["route_short_name"], vehicle)
            for row in _rows(archive, "routes.txt")
            if (vehicle := VEHICLE_TYPES.get(row["route_type"]))
        }

        trip_patterns: dict[str, str] = {}
        headsigns: dict[str, str] = {}
        counts: defaultdict[str, Counter[str]] = defaultdict(Counter)
        for row in _rows(archive, "trips.txt"):
            if row["route_id"] not in lines:
                continue
            trip_id = row["trip_id"]
            pattern = pattern_of(trip_id, row["route_id"])
            trip_patterns[trip_id] = pattern
            headsigns[trip_id] = row["trip_headsign"]
            counts[pattern][row["trip_headsign"]] += 1
        destinations = {
            pattern: counter.most_common(1)[0][0] for pattern, counter in counts.items()
        }

        stop_patterns = _continuing_patterns(archive, trip_patterns)
        stops = {
            row["stop_id"]: Stop(
                name=row["stop_name"],
                street=row["stop_desc"].removesuffix(", Bucuresti"),
                latitude=float(row["stop_lat"]),
                longitude=float(row["stop_lon"]),
                patterns=sorted(patterns),
            )
            for row in _rows(archive, "stops.txt")
            if (patterns := stop_patterns.get(row["stop_id"]))
        }

    return Timetable(
        etag=etag,
        lines=lines,
        stops=stops,
        destinations=destinations,
        trip_destinations={
            trip_id: headsign
            for trip_id, headsign in headsigns.items()
            if headsign != destinations[trip_patterns[trip_id]]
        },
    )


def _rows(archive: zipfile.ZipFile, name: str) -> csv.DictReader[str]:
    return csv.DictReader(io.TextIOWrapper(archive.open(name), "utf-8-sig"))


def _continuing_patterns(
    archive: zipfile.ZipFile, trip_patterns: dict[str, str]
) -> dict[str, set[str]]:
    """Return the patterns that call at each stop and go on to another one."""
    # Plain rows: this file has about 1.5 million of them.
    reader = csv.reader(io.TextIOWrapper(archive.open("stop_times.txt"), "utf-8-sig"))
    header = next(reader)
    trip_column = header.index("trip_id")
    stop_column = header.index("stop_id")
    sequence_column = header.index("stop_sequence")

    result: defaultdict[str, set[str]] = defaultdict(set)
    # The furthest stop seen on each trip. A stop counts once a later one shows up.
    furthest: dict[str, tuple[int, str]] = {}
    for row in reader:
        trip_id = row[trip_column]
        if (pattern := trip_patterns.get(trip_id)) is None:
            continue
        call = (int(row[sequence_column]), row[stop_column])
        previous = furthest.get(trip_id)
        if previous is None:
            furthest[trip_id] = call
        elif call > previous:
            result[previous[1]].add(pattern)
            furthest[trip_id] = call
        else:
            result[call[1]].add(pattern)
    return result
