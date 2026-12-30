"""Diagnostics support for PurpleAir."""

from __future__ import annotations

from typing import Any

from homeassistant.components import diagnostics as ha_diagnostics
from homeassistant.const import (
    CONF_API_KEY,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_UNIQUE_ID,
)
from homeassistant.core import HomeAssistant

from .const import CONF_SENSOR_READ_KEY
from .coordinator import PurpleAirConfigEntry, coordinator_data

CONF_TITLE = "title"
CONF_ORGANIZATION_ID = "organization_id"
CONF_ORGANIZATION_NAME = "organization_name"

TO_REDACT = {
    CONF_API_KEY,
    CONF_SENSOR_READ_KEY,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    # Config entry title and unique ID contain the API key (whole or part):
    CONF_TITLE,
    CONF_UNIQUE_ID,
    # Account-level identifiers from GET /v1/organization. Not an API key,
    # but enough to identify the user's PurpleAir org in shared diagnostics.
    CONF_ORGANIZATION_ID,
    CONF_ORGANIZATION_NAME,
}


def _redact(data: dict[str, Any]) -> dict[str, Any]:
    """Return the data with the TO_REDACT keys redacted."""
    return ha_diagnostics.async_redact_data(data, TO_REDACT)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]  # homeassistant.components.diagnostics.async_redact_data takes a bare dict


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PurpleAirConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    sensors_coordinator = entry.runtime_data.sensors
    organization_coordinator = entry.runtime_data.organization
    sensors_data = coordinator_data(sensors_coordinator)
    sensors_data_dump: dict[str, Any] | None = (
        sensors_data.model_dump() if sensors_data is not None else None
    )
    organization_data = coordinator_data(organization_coordinator)
    organization_data_dump: dict[str, Any] | None = (
        organization_data.model_dump() if organization_data is not None else None
    )
    return _redact(
        {
            "entry": entry.as_dict(),
            "coordinator": {
                "last_update_success": sensors_coordinator.last_update_success,
                "last_exception": (
                    repr(sensors_coordinator.last_exception)
                    if sensors_coordinator.last_exception is not None
                    else None
                ),
                "update_interval": str(sensors_coordinator.update_interval),
            },
            "organization_coordinator": {
                "last_update_success": organization_coordinator.last_update_success,
                "last_exception": (
                    repr(organization_coordinator.last_exception)
                    if organization_coordinator.last_exception is not None
                    else None
                ),
                "update_interval": str(organization_coordinator.update_interval),
            },
            "data": sensors_data_dump,
            "organization_data": organization_data_dump,
        }
    )
