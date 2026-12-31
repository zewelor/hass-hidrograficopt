from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.hidrograficopt.api import TideStation, TideType
from custom_components.hidrograficopt.api.parsers import parse_stations, parse_tide_events


def test_parse_funchal_fuso_zero_timestamp_as_utc() -> None:
    events = parse_tide_events(
        [
            {
                "date": "2026-07-12 18:18:00",
                "height": 0.53,
                "tide": "BM",
            }
        ]
    )

    assert len(events) == 1
    event = events[0]
    assert event.time == datetime(2026, 7, 12, 18, 18, tzinfo=UTC)
    assert event.time.astimezone(ZoneInfo("Atlantic/Madeira")) == datetime(
        2026,
        7,
        12,
        19,
        18,
        tzinfo=ZoneInfo("Atlantic/Madeira"),
    )
    assert event.height_m == 0.53
    assert event.tide_type is TideType.LOW


def test_parse_fuso_zero_timestamp_is_utc_in_winter() -> None:
    events = parse_tide_events([{"date": "2026-12-01 18:18", "height": 0.6, "tide": "PM"}])

    assert events[0].time == datetime(2026, 12, 1, 18, 18, tzinfo=UTC)
    assert events[0].time.astimezone(ZoneInfo("Atlantic/Madeira")).hour == 18


def test_parse_offset_aware_timestamp_normalizes_to_utc() -> None:
    events = parse_tide_events([{"date": "2026-07-12T18:18:00+01:00", "height": 0.6, "tide": "PM"}])

    assert events[0].time == datetime(2026, 7, 12, 17, 18, tzinfo=UTC)


@pytest.mark.parametrize("payload", [[], {"features": {}}, None])
def test_parse_stations_rejects_malformed_collections(payload: object) -> None:
    assert parse_stations(payload) == []


def test_parse_stations_filters_invalid_features_and_sorts() -> None:
    stations = parse_stations(
        {
            "features": [
                None,
                {"properties": None},
                {"properties": {"CODP": "123", "PORTO": "Invalid"}},
                {
                    "properties": {"CODP": 112, "PORTO": "Funchal", "MAREGRAPH": "1"},
                    "geometry": {"coordinates": [-16, 32.6]},
                },
                {
                    "properties": {"CODP": 2, "PORTO": "funchal"},
                    "geometry": {"coordinates": ["unknown", 32.6]},
                },
                {"properties": {"CODP": 3, "PORTO": "Aveiro"}},
            ],
        }
    )
    assert stations == [
        TideStation(port_id=3, name="Aveiro", maregraph=None, longitude=None, latitude=None),
        TideStation(port_id=2, name="funchal", maregraph=None, longitude=None, latitude=None),
        TideStation(port_id=112, name="Funchal", maregraph="1", longitude=-16.0, latitude=32.6),
    ]


def test_parse_events_filters_bad_rows_and_orders_tides() -> None:
    events = parse_tide_events(
        [
            {"date": "2026-07-12 18:18:00", "height": 0.53, "tide": "BM"},
            None,
            {"date": "2026-07-12 18:18:00", "height": None, "tide": None},
            {"date": "2026-07-12 18:18:00", "height": 0.5, "tide": "unknown"},
            {"date": "2026-02-31T12:15:00Z", "height": 0.5, "tide": "PM"},
            {"date": "invalid", "height": 0.5, "tide": "PM"},
            {"date": "2026-07-12 18:18:00", "height": "invalid", "tide": "PM"},
            {"date": "2026-07-12 14:55:00", "height": "2.345", "tide": "PM"},
        ]
    )
    assert [(event.tide_type, event.height_m) for event in events] == [
        (TideType.HIGH, 2.35),
        (TideType.LOW, 0.53),
    ]


def test_parse_events_rejects_nonfinite_heights() -> None:
    assert (
        parse_tide_events(
            [
                {"date": "2026-07-12 18:18:00", "height": "NaN", "tide": "PM"},
                {"date": "2026-07-12 18:18:00", "height": "Infinity", "tide": "BM"},
            ]
        )
        == []
    )


def test_parse_events_rejects_non_list() -> None:
    assert parse_tide_events({"error": "Service unavailable"}) == []


def test_forecast_does_not_invent_midnight_or_boolean_heights() -> None:
    """Missing times and malformed heights cannot be used as tide predictions."""
    assert (
        parse_tide_events(
            [
                {"date": "2026-07-12", "height": 2.1, "tide": "PM"},
                {"date": "2026-07-12 17:00", "height": True, "tide": "BM"},
            ]
        )
        == []
    )


def test_station_requires_a_name_and_integer_code() -> None:
    """A boolean station ID must never become port 1."""
    assert (
        parse_stations(
            {
                "features": [
                    {"properties": {"CODP": True, "PORTO": "Funchal"}},
                    {"properties": {"CODP": 112, "PORTO": "  "}},
                ]
            }
        )
        == []
    )
