"""The one place tests import or call what upstream leaves untyped."""

from collections.abc import Callable, Coroutine
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestClient
import pytest
from pytest_homeassistant_custom_component.common import (  # pyright: ignore[reportMissingTypeStubs]  # pytest_homeassistant_custom_component.common ships no types
    MockConfigEntry,
    async_fire_time_changed,
    load_fixture,
    mock_device_registry,
    snapshot_platform,
)
from pytest_homeassistant_custom_component.components.diagnostics import (  # pyright: ignore[reportMissingTypeStubs]  # pytest_homeassistant_custom_component.components.diagnostics ships no types
    get_diagnostics_for_config_entry,  # pyright: ignore[reportUnknownVariableType]  # pytest_homeassistant_custom_component get_diagnostics_for_config_entry takes a bare TestClient
)
from pytest_homeassistant_custom_component.syrupy import (  # pyright: ignore[reportMissingTypeStubs]  # pytest_homeassistant_custom_component.syrupy ships no types
    HomeAssistantSnapshotExtension,
    HomeAssistantSnapshotSerializer,
)

from custom_components.purpleair.coordinator import PurpleAirRuntimeData
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowContext, FlowManager, FlowResult
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util.json import JsonObjectType

__all__ = [
    "HassClient",
    "HomeAssistantSnapshotExtension",
    "HomeAssistantSnapshotSerializer",
    "MockConfigEntry",
    "approx",
    "async_configure",
    "async_fire_time_changed",
    "async_update_data",
    "clear_data",
    "get_diagnostics",
    "load_fixture",
    "mock_device_registry",
    "runtime_data",
    "snapshot_platform",
]

type HassClient = Callable[
    ..., Coroutine[Any, Any, TestClient[web.Request, web.Application]]
]


async def async_configure[
    _ContextT: FlowContext,
    _ResultT: FlowResult[Any, Any],
    _HandlerT,
](
    manager: FlowManager[_ContextT, _ResultT, _HandlerT],
    flow_id: str,
    user_input: dict[str, Any] | None = None,
) -> _ResultT:
    """Continue a data entry flow."""
    return await manager.async_configure(flow_id, user_input)  # pyright: ignore[reportUnknownMemberType]  # homeassistant FlowManager.async_configure takes a bare dict


async def get_diagnostics(
    hass: HomeAssistant, hass_client: HassClient, config_entry: ConfigEntry
) -> JsonObjectType:
    """Return the diagnostics of a config entry."""
    return await get_diagnostics_for_config_entry(hass, hass_client, config_entry)


def runtime_data(entry: MockConfigEntry) -> PurpleAirRuntimeData:
    """Return the entry's runtime data with its real type, not MockConfigEntry's Any."""
    return entry.runtime_data


async def async_update_data[_DataT](
    coordinator: DataUpdateCoordinator[_DataT],
) -> _DataT:
    """Run one update, letting its exception reach the test."""
    return await coordinator._async_update_data()  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]  # homeassistant DataUpdateCoordinator._async_update_data is the protected update hook


def clear_data[_DataT](coordinator: DataUpdateCoordinator[_DataT]) -> None:
    """Return the coordinator to its state before the first refresh."""
    coordinator.data = None  # pyright: ignore[reportAttributeAccessIssue]  # homeassistant DataUpdateCoordinator.data is typed as never None


def approx(expected: float | None, *, rel: float | None = None) -> object:
    """Compare a float within a tolerance."""
    return pytest.approx(expected, rel=rel)  # pyright: ignore[reportUnknownMemberType]  # pytest.approx is unannotated
