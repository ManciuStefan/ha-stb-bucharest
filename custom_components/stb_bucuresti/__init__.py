"""Live STB arrivals for Home Assistant."""

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import (
    CONF_LINES,
    CONF_STOP_ID,
    DOMAIN,
    SUBENTRY_TYPE_STOP,
    TIMETABLE_CHECK_INTERVAL,
)
from .coordinator import (
    StbConfigEntry,
    StbCoordinator,
    TimetableError,
    async_download_timetable,
    async_load_timetable,
    timetable_store,
)

PLATFORMS = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

CARD_URL = f"/{DOMAIN}/stb-departures-card.js"
CARD_PATH = Path(__file__).parent / "www" / "stb-departures-card.js"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Make the departure board card available on every dashboard."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(CARD_PATH), cache_headers=True)]
    )
    # Browsers keep the file for a month, so the address changes with each version.
    integration = await async_get_integration(hass, DOMAIN)
    add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: StbConfigEntry) -> bool:
    """Set up the integration."""
    cached = await async_load_timetable(hass)
    try:
        timetable = cached or await async_download_timetable(hass)
    except TimetableError as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = StbCoordinator(hass, entry, timetable)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    if cached:
        entry.async_create_background_task(
            hass, coordinator.async_refresh_timetable(), "stb_bucuresti timetable"
        )
    entry.async_on_unload(
        async_track_time_interval(
            hass, coordinator.async_refresh_timetable, TIMETABLE_CHECK_INTERVAL
        )
    )
    _add_direction_to_titles(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: StbConfigEntry) -> bool:
    """Unload the integration."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: StbConfigEntry) -> None:
    """Delete the cached timetable."""
    await timetable_store(hass).async_remove()


def _add_direction_to_titles(hass: HomeAssistant, entry: StbConfigEntry) -> None:
    """Rename, once, the stops that version 0.1.0 named without a direction."""
    if entry.minor_version >= 2:
        return
    timetable = entry.runtime_data.timetable
    for subentry in entry.get_subentries_of_type(SUBENTRY_TYPE_STOP):
        stop_id = subentry.data[CONF_STOP_ID]
        stop = timetable.stops.get(stop_id)
        if stop and subentry.title == stop.name:
            hass.config_entries.async_update_subentry(
                entry,
                subentry,
                title=timetable.stop_title(stop_id, subentry.data[CONF_LINES]),
            )
    hass.config_entries.async_update_entry(entry, minor_version=2)


async def _async_reload(hass: HomeAssistant, entry: StbConfigEntry) -> None:
    """Reload after a stop is added, changed or removed."""
    await hass.config_entries.async_reload(entry.entry_id)
