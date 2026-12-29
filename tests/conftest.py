"""A two-line timetable and a live feed to match."""

from datetime import UTC, datetime
import io
import zipfile

from google.transit import gtfs_realtime_pb2
import pytest

NOW = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)

# Tram 7 (route 57) runs Unirii -> Eroii -> Progresul and back. Bus 381 passes Eroii.
TIMETABLE = {
    "routes.txt": """route_id,agency_id,route_short_name,route_type
57,1,7,0
184,1,381,3
M1,2,M1,1
""",
    "trips.txt": """route_id,service_id,trip_id,trip_headsign,direction_id
57,LV,TRIP_LV_57_0_1,Progresul,0
57,LV,TRIP_LV_57_0_2,Progresul,0
57,LV,TRIP_LV_57_0_3,Depou,0
57,LV,TRIP_LV_57_1_1,Piata Unirii,1
184,LV,TRIP_LV_184_0_1,Clabucet,0
M1,LV,METRO_M1_0_1,Preciziei,0
""",
    "stop_times.txt": """trip_id,arrival_time,departure_time,stop_id,stop_sequence
TRIP_LV_57_0_1,05:00:00,05:00:00,A,0
TRIP_LV_57_0_1,05:05:00,05:05:00,B,1
TRIP_LV_57_0_1,05:10:00,05:10:00,C,2
TRIP_LV_57_1_1,05:20:00,05:20:00,A,2
TRIP_LV_57_1_1,05:15:00,05:15:00,B2,1
TRIP_LV_57_1_1,05:10:00,05:10:00,C,0
TRIP_LV_184_0_1,05:00:00,05:00:00,B,0
TRIP_LV_184_0_1,05:10:00,05:10:00,D,1
METRO_M1_0_1,05:00:00,05:00:00,M,0
METRO_M1_0_1,05:10:00,05:10:00,N,1
""",
    "stops.txt": """stop_id,stop_name,stop_desc,stop_lat,stop_lon
A,Piata Unirii,"Bd. Regina Maria, Bucuresti",44.4266,26.1002
B,Eroii Revolutiei,"Sos. Giurgiului, Bucuresti",44.4026,26.0926
B2,Eroii Revolutiei,"Sos. Giurgiului, Bucuresti",44.4027,26.0927
C,Progresul,"Sos. Giurgiului, Bucuresti",44.3666,26.0892
D,Clabucet,"Str. Clabucet, Bucuresti",44.4566,26.0692
M,Unirii 1,"Metrou, Bucuresti",44.4270,26.1030
N,Preciziei,"Metrou, Bucuresti",44.4300,25.9900
""",
}


def make_timetable() -> bytes:
    """Return the timetable archive."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in TIMETABLE.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def make_feed(
    *trips: tuple[str, str, dict[str, float]], age: float = 0, trip_age: float = 0
) -> bytes:
    """Return a live feed. Each trip is (trip ID, line ID, minutes to each stop)."""
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = int(NOW.timestamp() - age)
    for number, (trip_id, route_id, stops) in enumerate(trips):
        entity = feed.entity.add(id=str(number))
        entity.trip_update.trip.trip_id = trip_id
        entity.trip_update.trip.route_id = route_id
        entity.trip_update.timestamp = int(NOW.timestamp() - trip_age)
        for stop_id, minutes in stops.items():
            call = entity.trip_update.stop_time_update.add(stop_id=stop_id)
            call.arrival.time = int(NOW.timestamp() + minutes * 60)
    return feed.SerializeToString()


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration under test."""
