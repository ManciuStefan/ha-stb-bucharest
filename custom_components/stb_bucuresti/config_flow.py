"""Setup screens for STB București."""

from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
from homeassistant.util.location import distance
import voluptuous as vol

from .const import CONF_LINES, CONF_STOP_ID, DOMAIN, SUBENTRY_TYPE_STOP
from .coordinator import TimetableError, async_download_timetable, async_load_timetable
from .timetable import Timetable

MAX_LINES_IN_LABEL = 5


class StbConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add the integration. There is nothing to fill in: stops are added after."""

    VERSION = 1
    MINOR_VERSION = 2

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm, then check that the timetable can be downloaded."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await async_download_timetable(
                    self.hass, await async_load_timetable(self.hass)
                )
            except TimetableError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(title="STB București", data={})
        return self.async_show_form(step_id="user", errors=errors)

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the things that can be added to the integration."""
        return {SUBENTRY_TYPE_STOP: StopFlow}


class StopFlow(ConfigSubentryFlow):
    """Add a stop, or change its lines."""

    _stop_id: str

    @property
    def _timetable(self) -> Timetable:
        return self._get_entry().runtime_data.timetable

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Pick the stop."""
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")

        if user_input is not None:
            self._stop_id = user_input[CONF_STOP_ID]
            if any(s.unique_id == self._stop_id for s in entry.subentries.values()):
                return self.async_abort(reason="already_configured")
            return await self.async_step_lines()

        schema = vol.Schema(
            {
                vol.Required(CONF_STOP_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=self._stop_options(), mode=SelectSelectorMode.DROPDOWN
                    )
                )
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_lines(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Pick the lines and name the stop."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_LINES]:
                return self.async_create_entry(
                    title=self._title(user_input),
                    data={
                        CONF_STOP_ID: self._stop_id,
                        CONF_LINES: user_input[CONF_LINES],
                    },
                    unique_id=self._stop_id,
                )
            errors[CONF_LINES] = "no_lines"

        return self.async_show_form(
            step_id="lines",
            data_schema=self._lines_schema(None, []),
            errors=errors,
            description_placeholders={
                "stop": self._timetable.stops[self._stop_id].name
            },
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change the lines or the name of a stop."""
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")

        subentry = self._get_reconfigure_subentry()
        self._stop_id = subentry.data[CONF_STOP_ID]
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_LINES]:
                return self.async_update_and_abort(
                    entry,
                    subentry,
                    title=self._title(user_input),
                    data_updates={CONF_LINES: user_input[CONF_LINES]},
                )
            errors[CONF_LINES] = "no_lines"

        # A name made from the lines is left blank, so that it follows the new lines.
        lines = subentry.data[CONF_LINES]
        automatic = (
            self._stop_id in self._timetable.stops
            and subentry.title == self._timetable.stop_title(self._stop_id, lines)
        )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self._lines_schema(
                None if automatic else subentry.title, lines
            ),
            errors=errors,
            description_placeholders={"stop": subentry.title},
        )

    def _title(self, user_input: dict[str, Any]) -> str:
        """Return the name typed by the user, or the stop and its direction."""
        return user_input.get(CONF_NAME, "").strip() or self._timetable.stop_title(
            self._stop_id, user_input[CONF_LINES]
        )

    def _lines_schema(self, name: str | None, selected: list[str]) -> vol.Schema:
        timetable = self._timetable
        served = timetable.lines_at(self._stop_id)
        options = [
            SelectOptionDict(
                value=route_id,
                label=f"{timetable.lines[route_id].name} → {' / '.join(destinations)}",
            )
            for route_id, destinations in served.items()
        ]
        return vol.Schema(
            {
                vol.Required(
                    CONF_LINES, default=[line for line in selected if line in served]
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=options, multiple=True, mode=SelectSelectorMode.LIST
                    )
                ),
                vol.Optional(
                    CONF_NAME, description={"suggested_value": name}
                ): TextSelector(),
            }
        )

    def _stop_options(self) -> list[SelectOptionDict]:
        """Return every stop, nearest to home first."""
        home = self.hass.config
        timetable = self._timetable
        stops = sorted(
            timetable.stops.items(),
            key=lambda item: (
                distance(
                    home.latitude, home.longitude, item[1].latitude, item[1].longitude
                )
                or 0
            ),
        )
        return [
            SelectOptionDict(value=stop_id, label=_stop_label(timetable, stop_id))
            for stop_id, _ in stops
        ]


def _stop_label(timetable: Timetable, stop_id: str) -> str:
    """Describe a stop by its lines, which is what tells two platforms apart."""
    stop = timetable.stops[stop_id]
    served = [
        f"{timetable.lines[route_id].name} → {destinations[0]}"
        for route_id, destinations in timetable.lines_at(stop_id).items()
    ]
    label = f"{stop.name} ({stop.street}): {', '.join(served[:MAX_LINES_IN_LABEL])}"
    if (more := len(served) - MAX_LINES_IN_LABEL) > 0:
        label += f" +{more}"
    return label
