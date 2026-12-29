"""The integration inside Home Assistant."""

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.config_entries import (
    SOURCE_USER,
    ConfigEntryState,
    ConfigSubentryData,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.stb_bucuresti.const import (
    DOMAIN,
    TIMETABLE_URL,
    TRIP_UPDATES_URL,
)

from .conftest import NOW, make_feed, make_timetable

TRAM = "sensor.acasa_tram_7"
BUS = "sensor.acasa_bus_381"
FEED = make_feed(
    ("TRIP_LV_57_0_1", "57", {"B": 4.5, "C": 9}),
    ("TRIP_LV_57_0_3", "57", {"B": 12}),
    ("TRIP_LV_57_0_2", "57", {"B": -2}),
    ("TRIP_LV_57_1_1", "57", {"B2": 1}),
)


@pytest.fixture(autouse=True)
async def _clock_and_home(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)
    hass.config.latitude, hass.config.longitude = 44.4026, 26.0926


def mock_server(
    aioclient_mock: AiohttpClientMocker, feed: bytes = FEED, **timetable: Any
) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(TIMETABLE_URL, **({"content": make_timetable()} | timetable))
    aioclient_mock.get(TRIP_UPDATES_URL, content=feed)


def stop(stop_id: str = "B", lines: tuple[str, ...] = ("57", "184")) -> Any:
    return ConfigSubentryData(
        data={"stop_id": stop_id, "lines": list(lines)},
        subentry_type="stop",
        title="Acasa",
        unique_id=stop_id,
    )


async def setup(hass: HomeAssistant, *stops: Any) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="STB", subentries_data=stops)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


async def tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_full_setup(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_server(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED

    flows = hass.config_entries.subentries
    result = await flows.async_init(
        (entry.entry_id, "stop"), context={"source": SOURCE_USER}
    )
    options = result["data_schema"].schema["stop_id"].config["options"]
    # Nearest to home first; the terminus D and the metro are not offered.
    assert [option["value"] for option in options] == ["B", "B2", "A", "C"]
    assert options[0]["label"] == (
        "Eroii Revolutiei (Sos. Giurgiului): 7 → Progresul, 381 → Clabucet"
    )

    result = await flows.async_configure(result["flow_id"], {"stop_id": "B"})
    assert result["step_id"] == "lines"
    result = await flows.async_configure(
        result["flow_id"], {"lines": [], "name": "Acasa"}
    )
    assert result["errors"] == {"lines": "no_lines"}
    result = await flows.async_configure(
        result["flow_id"], {"lines": ["57"], "name": "Acasa"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(TRAM).state == "4"
    assert hass.states.get(BUS) is None

    result = await flows.async_init(
        (entry.entry_id, "stop"), context={"source": SOURCE_USER}
    )
    result = await flows.async_configure(result["flow_id"], {"stop_id": "B"})
    assert result["reason"] == "already_configured"


async def test_no_connection_during_setup(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_server(aioclient_mock, status=503)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "cannot_connect"}


async def test_change_lines_removes_the_old_sensor(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_server(aioclient_mock)
    entry = await setup(hass, stop())
    assert hass.states.get(BUS).state == "unknown"

    subentry_id = next(iter(entry.subentries))
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"lines": ["57"], "name": "Acasa"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert er.async_get(hass).async_get(BUS) is None
    assert hass.states.get(TRAM).state == "4"


async def test_state_and_countdown(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    mock_server(aioclient_mock)
    await setup(hass, stop())
    state = hass.states.get(TRAM)
    assert state.state == "4"
    assert state.attributes["line"] == "7"
    assert state.attributes["destination"] == "Progresul"
    # The vehicle that left two minutes ago is gone; the short trip says where it ends.
    assert [
        (arrival["minutes"], arrival["destination"])
        for arrival in state.attributes["next_arrivals"]
    ] == [(4, "Progresul"), (12, "Depou")]

    await tick(hass, freezer)
    assert hass.states.get(TRAM).state == "3"


async def test_vehicles_that_end_at_the_stop_are_hidden(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_server(
        aioclient_mock,
        make_feed(
            ("TRIP_LV_57_1_1", "57", {"A": 1}),
            ("TRIP_LV_57_0_1", "57", {"A": 6}),
            ("TRIP_LV_57_7_1", "57", {"A": 8}),
        ),
    )
    await setup(hass, stop("A", ("57",)))
    arrivals = hass.states.get(TRAM).attributes["next_arrivals"]
    # The third one is a variant the timetable does not know, so it stays.
    assert [arrival["minutes"] for arrival in arrivals] == [6, 8]
    assert arrivals[1]["destination"] is None


async def test_outage_and_recovery(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    mock_server(aioclient_mock)
    await setup(hass, stop())
    for broken in (b"<html>maintenance</html>", make_feed(age=900)):
        mock_server(aioclient_mock, broken)
        await tick(hass, freezer)
        assert hass.states.get(TRAM).state == "unavailable"
        mock_server(aioclient_mock)
        await tick(hass, freezer)
        assert hass.states.get(TRAM).state != "unavailable"


async def test_restart_uses_the_cache_when_the_timetable_is_down(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_server(aioclient_mock)
    entry = await setup(hass, stop())
    mock_server(aioclient_mock, status=503)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(TRAM).state == "4"


async def test_first_start_retries_without_a_timetable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_server(aioclient_mock, status=503)
    entry = await setup(hass, stop())
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_unchanged_timetable_is_not_read_again(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_server(aioclient_mock, headers={"ETag": '"one"'})
    entry = await setup(hass, stop())
    before = entry.runtime_data.timetable
    mock_server(aioclient_mock, status=304)
    await entry.runtime_data.async_refresh_timetable()
    assert entry.runtime_data.timetable is before
    request = next(c for c in aioclient_mock.mock_calls if str(c[1]) == TIMETABLE_URL)
    assert request[3]["If-None-Match"] == '"one"'


async def test_stop_is_named_after_its_direction(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_server(aioclient_mock)
    entry = await setup(hass)
    flows = hass.config_entries.subentries
    for stop_id in ("B", "B2"):
        result = await flows.async_init(
            (entry.entry_id, "stop"), context={"source": SOURCE_USER}
        )
        await flows.async_configure(result["flow_id"], {"stop_id": stop_id})
        await flows.async_configure(result["flow_id"], {"lines": ["57"]})
        await hass.async_block_till_done(wait_background_tasks=True)
    assert [s.title for s in entry.subentries.values()] == [
        "Eroii Revolutiei → Progresul",
        "Eroii Revolutiei → Piata Unirii",
    ]
    assert hass.states.get("sensor.eroii_revolutiei_progresul_tram_7").state == "4"
    assert hass.states.get("sensor.eroii_revolutiei_piata_unirii_tram_7").state == "1"

    # An automatic name follows the lines.
    subentry_id = next(iter(entry.subentries))
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    await flows.async_configure(result["flow_id"], {"lines": ["184"]})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.subentries[subentry_id].title == "Eroii Revolutiei → Clabucet"


async def test_old_plain_names_gain_the_direction_once(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_server(aioclient_mock)
    plain = stop("B", ("57",)) | {"title": "Eroii Revolutiei"}
    # The sensor that version 0.1.0 made keeps its ID, so dashboards keep working.
    er.async_get(hass).async_get_or_create(
        "sensor", DOMAIN, "B_57", suggested_object_id="eroii_revolutiei_tram_7"
    )
    entry = await setup(hass, plain, stop("B2", ("57",)))
    assert [s.title for s in entry.subentries.values()] == [
        "Eroii Revolutiei → Progresul",
        "Acasa",
    ]
    subentry = next(iter(entry.subentries.values()))
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert {device.name for device in devices} == {
        "Eroii Revolutiei → Progresul",
        "Acasa",
    }

    assert hass.states.get("sensor.eroii_revolutiei_tram_7").state == "4"

    # Someone who then chooses the plain name keeps it.
    hass.config_entries.async_update_subentry(entry, subentry, title="Eroii Revolutiei")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.subentries[subentry.subentry_id].title == "Eroii Revolutiei"


async def test_departure_board_card_is_loaded_on_dashboards(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    hass_client_no_auth: ClientSessionGenerator,
) -> None:
    mock_server(aioclient_mock)
    await setup(hass, stop())
    [url] = [url for url in hass.data[DATA_EXTRA_MODULE_URL].urls if DOMAIN in url]
    assert url.startswith("/stb_bucuresti/stb-departures-card.js?v=")
    response = await (await hass_client_no_auth()).get(url)
    assert response.status == 200
    assert "javascript" in response.headers["Content-Type"]
    assert 'const CARD = "stb-departures-card"' in await response.text()
