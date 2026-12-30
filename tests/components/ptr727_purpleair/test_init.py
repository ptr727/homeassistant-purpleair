"""PurpleAir init tests."""

import logging
from unittest.mock import Mock

import pytest

from custom_components.ptr727_purpleair import (
    async_remove_config_entry_device,
    async_setup,
)
from custom_components.ptr727_purpleair.const import DOMAIN, SCHEMA_VERSION, TITLE
from homeassistant.config_entries import ConfigEntryState, ConfigSubentry
from homeassistant.const import CONF_API_KEY, CONF_SHOW_ON_MAP
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)

from .const import TEST_API_KEY, TEST_SENSOR_INDEX1
from .helpers import MockConfigEntry


def state_of(entry: MockConfigEntry) -> ConfigEntryState:
    """Return the entry's state, which mypy would otherwise keep narrowed to an earlier one."""
    return entry.state


async def test_load_unload(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
) -> None:
    """Load and unload the integration."""
    assert config_entry.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert state_of(config_entry) is ConfigEntryState.NOT_LOADED


async def test_setup_leaves_built_in_integration_unchanged(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_aiopurpleair: Mock,
) -> None:
    """The built-in integration's entry, device, entity, and issue survive our setup.

    They use the same sensor index and entity key as ours. The entity is
    disabled by its integration, the state our entity-defaults pass acts on.
    """
    built_in = MockConfigEntry(
        domain="purpleair",
        version=1,
        data={CONF_API_KEY: TEST_API_KEY},
        options={"sensor_indices": [TEST_SENSOR_INDEX1]},
        title="PurpleAir",
    )
    built_in.add_to_hass(hass)
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    device = device_registry.async_get_or_create(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
        config_entry_id=built_in.entry_id,
        identifiers={("purpleair", str(TEST_SENSOR_INDEX1))},
    )
    entity = entity_registry.async_get_or_create(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
        "sensor",
        "purpleair",
        f"{TEST_SENSOR_INDEX1}-last_seen",
        config_entry=built_in,
        device_id=device.id,
        disabled_by=er.RegistryEntryDisabler.INTEGRATION,
    )
    ir.async_create_issue(
        hass,
        "purpleair",
        "built_in_issue",
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="built_in_issue",
    )
    issue_registry = ir.async_get(hass)
    issue = issue_registry.async_get_issue("purpleair", "built_in_issue")
    assert issue is not None
    entry_before = built_in.as_dict()

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert built_in.as_dict() == entry_before
    assert device_registry.async_get(device.id) == device
    assert entity_registry.async_get(entity.entity_id) == entity
    assert issue_registry.async_get_issue("purpleair", "built_in_issue") == issue
    assert er.async_entries_for_config_entry(entity_registry, config_entry.entry_id)


async def test_options_update_reloads_entry(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
) -> None:
    """Changing options fires the update listener and reloads the entry."""
    assert config_entry.state is ConfigEntryState.LOADED

    hass.config_entries.async_update_entry(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
        config_entry, options={CONF_SHOW_ON_MAP: False}
    )
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert config_entry.options == {CONF_SHOW_ON_MAP: False}


async def test_remove_config_entry_device_blocks_active_sensor(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Devices for sensors still configured cannot be removed."""
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, str(TEST_SENSOR_INDEX1)), config_entry.entry_id
    )
    assert device is not None
    assert await async_remove_config_entry_device(hass, config_entry, device) is False


async def test_remove_config_entry_device_allows_stale_sensor(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    device_registry: dr.DeviceRegistry,
) -> None:
    """A device whose sensor index is no longer configured can be removed."""
    # Craft a device for a sensor index that is not in any subentry.
    stale = device_registry.async_get_or_create(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, "999999")},
    )
    assert await async_remove_config_entry_device(hass, config_entry, stale) is True


def _add_entity(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    unique_id: str,
    disabled_by: er.RegistryEntryDisabler | None,
) -> er.RegistryEntry:
    return er.async_get(hass).async_get_or_create(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
        "sensor",
        DOMAIN,
        unique_id,
        config_entry=entry,
        disabled_by=disabled_by,
        original_name=unique_id,
    )


async def test_reconcile_entity_defaults_reenables_default_true_entities(
    hass: HomeAssistant,
) -> None:
    """INTEGRATION-disabled entries flip to None when the current default is True.

    `entity_registry_enabled_default` applies only at first registration.
    Without this pass, an existing install keeps an entity disabled after a
    later version turns it on by default.
    """
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=SCHEMA_VERSION,
        data={CONF_API_KEY: TEST_API_KEY},
        title=TITLE,
    )
    entry.add_to_hass(hass)
    sensor_entity = _add_entity(
        hass,
        entry,
        f"{TEST_SENSOR_INDEX1}-last_seen",
        er.RegistryEntryDisabler.INTEGRATION,
    )
    org_entity = _add_entity(
        hass,
        entry,
        f"{entry.entry_id}-organization-consumption_rate",
        er.RegistryEntryDisabler.INTEGRATION,
    )

    assert await async_setup(hass, {})
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    sensor_after = registry.async_get(sensor_entity.entity_id)
    org_after = registry.async_get(org_entity.entity_id)
    assert sensor_after is not None
    assert org_after is not None
    assert sensor_after.disabled_by is None
    assert org_after.disabled_by is None


async def test_reconcile_entity_defaults_preserves_user_disabled(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """USER-disabled entries are never re-enabled, even if current default is True."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=SCHEMA_VERSION,
        data={CONF_API_KEY: TEST_API_KEY},
        title=TITLE,
    )
    entry.add_to_hass(hass)
    user_entity = _add_entity(
        hass,
        entry,
        f"{TEST_SENSOR_INDEX1}-confidence",
        er.RegistryEntryDisabler.USER,
    )

    with caplog.at_level(logging.DEBUG, logger="custom_components.ptr727_purpleair"):
        assert await async_setup(hass, {})
        await hass.async_block_till_done()

    user_after = er.async_get(hass).async_get(user_entity.entity_id)
    assert user_after is not None
    assert user_after.disabled_by is er.RegistryEntryDisabler.USER
    assert any("disabled_by=" in record.message for record in caplog.records)


async def test_reconcile_entity_defaults_preserves_default_false_entities(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """INTEGRATION-disabled entries whose current default is False stay disabled.

    `rssi` and unknown-key orphans must not be touched by the reconciliation.
    """
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=SCHEMA_VERSION,
        data={CONF_API_KEY: TEST_API_KEY},
        title=TITLE,
    )
    entry.add_to_hass(hass)
    rssi_entity = _add_entity(
        hass,
        entry,
        f"{TEST_SENSOR_INDEX1}-rssi",
        er.RegistryEntryDisabler.INTEGRATION,
    )
    orphan_entity = _add_entity(
        hass,
        entry,
        f"{TEST_SENSOR_INDEX1}-removed_from_code_long_ago",
        er.RegistryEntryDisabler.INTEGRATION,
    )

    with caplog.at_level(logging.DEBUG, logger="custom_components.ptr727_purpleair"):
        assert await async_setup(hass, {})
        await hass.async_block_till_done()

    registry = er.async_get(hass)
    rssi_after = registry.async_get(rssi_entity.entity_id)
    orphan_after = registry.async_get(orphan_entity.entity_id)
    assert rssi_after is not None
    assert orphan_after is not None
    assert rssi_after.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert orphan_after.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert any("unknown key=" in record.message for record in caplog.records)


async def test_reconcile_entity_defaults_logs_info_on_reenable(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Re-enabling at least one entity emits an INFO summary.

    Pins the logging contract: operators must be able to see which entries
    were affected and how many were re-enabled without enabling DEBUG.
    """
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=SCHEMA_VERSION,
        data={CONF_API_KEY: TEST_API_KEY},
        title=TITLE,
    )
    entry.add_to_hass(hass)
    _add_entity(
        hass,
        entry,
        f"{TEST_SENSOR_INDEX1}-last_seen",
        er.RegistryEntryDisabler.INTEGRATION,
    )

    with caplog.at_level(logging.INFO, logger="custom_components.ptr727_purpleair"):
        assert await async_setup(hass, {})
        await hass.async_block_till_done()

    assert any(
        "Re-enabled 1 entity registry entries" in record.message
        for record in caplog.records
    )


async def test_reconcile_entity_defaults_logs_debug_on_skip_default_false(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """INTEGRATION-disabled entity whose default is still False emits a DEBUG skip.

    Pins the tracing contract: operators can identify why an entity was not
    re-enabled by setting the logger to DEBUG.
    """
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=SCHEMA_VERSION,
        data={CONF_API_KEY: TEST_API_KEY},
        title=TITLE,
    )
    entry.add_to_hass(hass)
    _add_entity(
        hass,
        entry,
        f"{TEST_SENSOR_INDEX1}-rssi",
        er.RegistryEntryDisabler.INTEGRATION,
    )

    with caplog.at_level(logging.DEBUG, logger="custom_components.ptr727_purpleair"):
        assert await async_setup(hass, {})
        await hass.async_block_till_done()

    assert any("default=False" in record.message for record in caplog.records)


async def test_reconcile_entity_defaults_logs_debug_scan_summary(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Reconciliation always emits a DEBUG scan-summary regardless of re-enable count.

    Pins the tracing contract: the total-scanned / total-re-enabled counts
    must be logged on every run so operators can confirm the pass executed.
    """
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=SCHEMA_VERSION,
        data={CONF_API_KEY: TEST_API_KEY},
        title=TITLE,
    )
    entry.add_to_hass(hass)
    _add_entity(
        hass,
        entry,
        f"{TEST_SENSOR_INDEX1}-last_seen",
        er.RegistryEntryDisabler.INTEGRATION,
    )

    with caplog.at_level(logging.DEBUG, logger="custom_components.ptr727_purpleair"):
        assert await async_setup(hass, {})
        await hass.async_block_till_done()

    assert any(
        "Default reconciliation scanned" in record.message for record in caplog.records
    )
