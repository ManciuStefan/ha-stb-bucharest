"""Fetch the live feed and keep the timetable current."""

import csv
from datetime import datetime
from http import HTTPStatus
import zipfile

from aiohttp import ClientError, ClientSession, ClientTimeout
from google.protobuf.message import DecodeError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .arrivals import Arrival, StaleFeedError, parse_arrivals
from .const import (
    CONF_STOP_ID,
    DOMAIN,
    LOGGER,
    SUBENTRY_TYPE_STOP,
    TIMETABLE_URL,
    TRIP_UPDATES_URL,
    UPDATE_INTERVAL,
)
from .timetable import Timetable, parse_timetable

type StbConfigEntry = ConfigEntry[StbCoordinator]

STORAGE_VERSION = 1


class TimetableError(Exception):
    """The timetable cannot be downloaded or read."""


def timetable_store(hass: HomeAssistant) -> Store[dict]:
    """Return the cache for the timetable index."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.timetable")


async def async_load_timetable(hass: HomeAssistant) -> Timetable | None:
    """Return the cached timetable."""
    if (data := await timetable_store(hass).async_load()) is None:
        return None
    return await hass.async_add_executor_job(Timetable.from_dict, data)


async def async_download_timetable(
    hass: HomeAssistant, current: Timetable | None = None
) -> Timetable:
    """Return the published timetable, or the current one if nothing changed."""
    session = async_get_clientsession(hass)
    headers = {"If-None-Match": current.etag} if current and current.etag else {}
    try:
        async with session.get(
            TIMETABLE_URL, headers=headers, timeout=ClientTimeout(total=120)
        ) as response:
            if current and response.status == HTTPStatus.NOT_MODIFIED:
                return current
            response.raise_for_status()
            etag = response.headers.get("ETag")
            content = await response.read()
        timetable = await hass.async_add_executor_job(parse_timetable, content, etag)
    except (ClientError, TimeoutError) as err:
        raise TimetableError(f"Cannot download the timetable: {err!r}") from err
    except (zipfile.BadZipFile, csv.Error, KeyError, ValueError) as err:
        raise TimetableError(f"Cannot read the timetable: {err!r}") from err
    if not timetable.stops:
        raise TimetableError("The timetable has no stops")
    await timetable_store(hass).async_save(timetable.as_dict())
    return timetable


class StbCoordinator(DataUpdateCoordinator[dict[str, list[Arrival]]]):
    """Poll the live feed once for all configured stops."""

    config_entry: StbConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: StbConfigEntry, timetable: Timetable
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.timetable = timetable
        self._session: ClientSession = async_get_clientsession(hass)
        self._stop_ids = frozenset(
            subentry.data[CONF_STOP_ID]
            for subentry in entry.get_subentries_of_type(SUBENTRY_TYPE_STOP)
        )

    async def async_refresh_timetable(self, _now: datetime | None = None) -> None:
        """Pick up a new timetable. A failure keeps the one in use."""
        try:
            self.timetable = await async_download_timetable(self.hass, self.timetable)
        except TimetableError as err:
            LOGGER.warning("%s; still using the previous one", err)

    async def _async_update_data(self) -> dict[str, list[Arrival]]:
        try:
            async with self._session.get(
                TRIP_UPDATES_URL, timeout=ClientTimeout(total=20)
            ) as response:
                response.raise_for_status()
                content = await response.read()
            return await self.hass.async_add_executor_job(
                parse_arrivals, content, self._stop_ids, dt_util.utcnow()
            )
        except (ClientError, TimeoutError) as err:
            raise UpdateFailed(f"Cannot reach the live feed: {err!r}") from err
        except DecodeError as err:
            raise UpdateFailed("The live feed cannot be read") from err
        except StaleFeedError as err:
            raise UpdateFailed("The live feed has stopped updating") from err
