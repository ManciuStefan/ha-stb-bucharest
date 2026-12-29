"""Decoding the live feed."""

from google.protobuf.message import DecodeError
from google.transit import gtfs_realtime_pb2
import pytest

from custom_components.stb_bucuresti.arrivals import StaleFeedError, parse_arrivals

from .conftest import NOW, make_feed


def test_only_the_wanted_stops_soonest_first() -> None:
    feed = make_feed(
        ("TRIP_LV_57_0_2", "57", {"A": 9, "B": 14}),
        ("TRIP_LV_57_0_1", "57", {"A": 3}),
    )
    arrivals = parse_arrivals(feed, {"A"}, NOW)
    assert set(arrivals) == {"A"}
    assert [a.trip_id for a in arrivals["A"]] == ["TRIP_LV_57_0_1", "TRIP_LV_57_0_2"]
    assert arrivals["A"][0].pattern == "57/0"


def test_departure_is_used_at_the_first_stop() -> None:
    feed = gtfs_realtime_pb2.FeedMessage.FromString(
        make_feed(("TRIP_LV_57_0_1", "57", {"A": 3}))
    )
    call = feed.entity[0].trip_update.stop_time_update[0]
    call.departure.time = call.arrival.time
    call.ClearField("arrival")
    assert len(parse_arrivals(feed.SerializeToString(), {"A"}, NOW)["A"]) == 1


def test_canceled_trips_and_skipped_stops_are_ignored() -> None:
    feed = gtfs_realtime_pb2.FeedMessage.FromString(
        make_feed(
            ("TRIP_LV_57_0_1", "57", {"A": 3}), ("TRIP_LV_57_0_2", "57", {"A": 5})
        )
    )
    feed.entity[
        0
    ].trip_update.trip.schedule_relationship = gtfs_realtime_pb2.TripDescriptor.CANCELED
    feed.entity[1].trip_update.stop_time_update[
        0
    ].schedule_relationship = gtfs_realtime_pb2.TripUpdate.StopTimeUpdate.SKIPPED
    assert parse_arrivals(feed.SerializeToString(), {"A"}, NOW) == {}


def test_silent_vehicles_and_a_frozen_feed() -> None:
    trip = ("TRIP_LV_57_0_1", "57", {"A": 3})
    assert parse_arrivals(make_feed(trip, trip_age=601), {"A"}, NOW) == {}
    with pytest.raises(StaleFeedError):
        parse_arrivals(make_feed(trip, age=601), {"A"}, NOW)


def test_a_web_page_is_not_a_feed() -> None:
    with pytest.raises(DecodeError):
        parse_arrivals(b"<!DOCTYPE html><html></html>", {"A"}, NOW)
