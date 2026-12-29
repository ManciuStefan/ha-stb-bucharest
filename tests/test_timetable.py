"""The timetable index."""

import json

from custom_components.stb_bucuresti.timetable import Line, Timetable, parse_timetable

from .conftest import make_timetable


def test_lines_leave_out_the_ones_that_end_at_the_stop() -> None:
    timetable = parse_timetable(make_timetable(), None)
    assert timetable.lines_at("A") == {"57": ["Progresul"]}
    # This trip's rows are out of order in the file.
    assert timetable.lines_at("C") == {"57": ["Piata Unirii"]}
    assert timetable.lines_at("B") == {"57": ["Progresul"], "184": ["Clabucet"]}


def test_metro_and_arrival_only_stops_are_dropped() -> None:
    timetable = parse_timetable(make_timetable(), None)
    assert set(timetable.stops) == {"A", "B", "B2", "C"}
    assert set(timetable.lines) == {"57", "184"}


def test_destination_of_short_and_unknown_trips() -> None:
    timetable = parse_timetable(make_timetable(), None)
    assert timetable.destination("TRIP_LV_57_0_1", "57/0") == "Progresul"
    assert timetable.destination("TRIP_LV_57_0_3", "57/0") == "Depou"
    assert timetable.destination("TRIP_LV_57_0_99", "57/0") == "Progresul"
    assert timetable.destination("TRIP_LV_57_5_99", "57/5") is None


def test_survives_the_cache() -> None:
    timetable = parse_timetable(make_timetable(), '"tag"')
    assert Timetable.from_dict(json.loads(json.dumps(timetable.as_dict()))) == timetable


def test_title_says_where_the_chosen_lines_go() -> None:
    timetable = parse_timetable(make_timetable(), None)
    assert timetable.stop_title("B", ["57"]) == "Eroii Revolutiei → Progresul"
    assert timetable.stop_title("B2", ["57"]) == "Eroii Revolutiei → Piata Unirii"
    both = timetable.stop_title("B", ["184", "57"])
    assert both == "Eroii Revolutiei → Progresul / Clabucet"
    timetable.stops["B"].patterns.append("57/x")
    timetable.lines["58"] = Line("8", "tram")
    timetable.stops["B"].patterns.append("58/0")
    timetable.destinations |= {"57/x": "Depou", "58/0": "Zetari"}
    assert timetable.stop_title("B", ["57", "58", "184"]).endswith("Zetari +1")


def test_night_lines_come_last() -> None:
    timetable = parse_timetable(make_timetable(), None)
    timetable.lines["57"] = Line("N101", "bus")
    assert list(timetable.lines_at("B")) == ["184", "57"]
