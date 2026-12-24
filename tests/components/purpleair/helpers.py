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

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowContext, FlowManager, FlowResult
from homeassistant.util.json import JsonObjectType

__all__ = [
    "HassClient",
    "HomeAssistantSnapshotExtension",
    "HomeAssistantSnapshotSerializer",
    "MockConfigEntry",
    "approx",
    "async_configure",
    "async_fire_time_changed",
    "get_diagnostics",
    "load_fixture",
    "mock_device_registry",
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


def approx(expected: float | None, *, rel: float | None = None) -> object:
    """Compare a float within a tolerance."""
    return pytest.approx(expected, rel=rel)  # pyright: ignore[reportUnknownMemberType]  # pytest.approx is unannotated
