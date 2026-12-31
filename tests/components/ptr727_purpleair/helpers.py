"""The one place tests import or call what upstream leaves untyped."""

from collections.abc import Callable, Coroutine
from typing import Any, cast

from aiohttp import web
from aiohttp.test_utils import TestClient
import pytest
from pytest_homeassistant.common import (  # pyright: ignore[reportMissingTypeStubs]  # pytest_homeassistant.common has no py.typed marker
    MockConfigEntry,
    async_fire_time_changed,
    load_fixture,
    snapshot_platform,
)
from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry  # pyright: ignore[reportMissingTypeStubs, reportUnknownVariableType]  # pytest_homeassistant.components.diagnostics has no py.typed marker, and this helper takes a bare TestClient
from pytest_homeassistant.syrupy import (  # pyright: ignore[reportMissingTypeStubs]  # pytest_homeassistant.syrupy has no py.typed marker
    HomeAssistantSnapshotExtension,
    HomeAssistantSnapshotSerializer,
)

from custom_components.ptr727_purpleair.coordinator import PurpleAirRuntimeData
from homeassistant.config_entries import ConfigEntry, SubentryFlowResult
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
    "runtime_data",
    "snapshot_platform",
    "start_subentry_reconfigure",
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


async def start_subentry_reconfigure(
    hass: HomeAssistant, entry: MockConfigEntry, subentry_id: str
) -> SubentryFlowResult:
    """Start a subentry reconfigure flow, whose result MockConfigEntry types as a config flow's."""
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    return cast(SubentryFlowResult, result)


async def get_diagnostics(
    hass: HomeAssistant, hass_client: HassClient, config_entry: ConfigEntry
) -> JsonObjectType:
    """Return the diagnostics of a config entry."""
    return await get_diagnostics_for_config_entry(hass, hass_client, config_entry)


def runtime_data(entry: MockConfigEntry) -> PurpleAirRuntimeData:
    """Return the entry's runtime data with its real type, not MockConfigEntry's Any."""
    data: PurpleAirRuntimeData = entry.runtime_data
    return data


async def async_update_data[_DataT](
    coordinator: DataUpdateCoordinator[_DataT],
) -> _DataT:
    """Run one update, letting its exception reach the test."""
    return await coordinator._async_update_data()  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]  # homeassistant DataUpdateCoordinator._async_update_data is the protected update hook


def clear_data(coordinator: DataUpdateCoordinator[Any]) -> None:
    """Return the coordinator to its state before the first refresh, which its type leaves out."""
    coordinator.data = None


def approx(expected: float | None, *, rel: float | None = None) -> object:
    """Compare a float within a tolerance."""
    return pytest.approx(expected, rel=rel)
