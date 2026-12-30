"""Test PurpleAir diagnostics."""

import json

import pytest
from syrupy.assertion import SnapshotAssertion
from syrupy.filters import props

from custom_components.ptr727_purpleair.const import (
    CONF_SENSOR_INDEX,
    CONF_SENSOR_READ_KEY,
)
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant

from .const import TEST_SENSOR_INDEX1, TEST_SENSOR_READ_KEY
from .helpers import HassClient, MockConfigEntry, get_diagnostics


async def test_diagnostics(
    hass: HomeAssistant,
    hass_client: HassClient,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    snapshot: SnapshotAssertion,
) -> None:
    """Diagnostics dump redacts the API key and captures coordinator state."""
    diagnostics = await get_diagnostics(hass, hass_client, config_entry)
    # Volatile keys (timestamps, random ids) are excluded from the snapshot.
    assert diagnostics == snapshot(
        exclude=props(
            "created_at",
            "modified_at",
            "entry_id",
            "subentry_id",
            "last_exception",
        )
    )


@pytest.mark.parametrize(
    "config_subentry_data",
    [
        {
            CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1,
            CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY,
        }
    ],
)
async def test_diagnostics_redacts_sensor_read_key(
    hass: HomeAssistant,
    hass_client: HassClient,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
) -> None:
    """Diagnostics dump redacts a private sensor's read key."""
    assert config_subentry.data[CONF_SENSOR_READ_KEY] == TEST_SENSOR_READ_KEY
    dump = json.dumps(await get_diagnostics(hass, hass_client, config_entry))
    assert CONF_SENSOR_READ_KEY in dump
    assert TEST_SENSOR_READ_KEY not in dump


async def test_diagnostics_before_refresh(
    hass: HomeAssistant,
    hass_client: HassClient,
    config_entry: MockConfigEntry,
    setup_config_entry: None,
    snapshot: SnapshotAssertion,
) -> None:
    """Diagnostics must not crash when the coordinator has no subentries yet."""
    diagnostics = await get_diagnostics(hass, hass_client, config_entry)
    # `JsonObjectType` values are `JsonValueType` (a union including ints,
    # bools, lists, etc.), so each nested subscript needs a concrete narrow
    # before the next one type-checks.
    assert diagnostics["data"] is not None
    coordinator = diagnostics["coordinator"]
    assert isinstance(coordinator, dict)
    assert coordinator["last_update_success"] is True
