"""Live STB arrivals for Home Assistant."""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.event import async_track_time_interval

from .const import TIMETABLE_CHECK_INTERVAL
from .coordinator import (
    StbConfigEntry,
    StbCoordinator,
    TimetableError,
    async_download_timetable,
    async_load_timetable,
    timetable_store,
)

PLATFORMS = [Platform.SENSOR]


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
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: StbConfigEntry) -> bool:
    """Unload the integration."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: StbConfigEntry) -> None:
    """Delete the cached timetable."""
    await timetable_store(hass).async_remove()


async def _async_reload(hass: HomeAssistant, entry: StbConfigEntry) -> None:
    """Reload after a stop is added, changed or removed."""
    await hass.config_entries.async_reload(entry.entry_id)
