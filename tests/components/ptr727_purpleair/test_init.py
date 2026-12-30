"""PurpleAir init tests."""

import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
import logging
from types import MappingProxyType
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

from freezegun.api import FrozenDateTimeFactory
from ptr727_aiopurpleair.const import ChannelState
from ptr727_aiopurpleair.errors import InvalidApiKeyError, RequestError
from ptr727_aiopurpleair.models.sensors import GetSensorsResponse
import pytest

from custom_components.ptr727_purpleair import (
    async_remove_config_entry_device,
    async_setup,
)
from custom_components.ptr727_purpleair.const import (
    CONF_SENSOR,
    CONF_SENSOR_INDEX,
    CONF_SENSOR_READ_KEY,
    DOMAIN,
    SCHEMA_VERSION,
    TITLE,
)
from custom_components.ptr727_purpleair.coordinator import (
    STATIC_REFRESH_INTERVAL,
    UPDATE_INTERVAL,
)
from homeassistant.config_entries import ConfigEntryState, ConfigSubentry
from homeassistant.const import CONF_API_KEY, CONF_SHOW_ON_MAP, STATE_UNAVAILABLE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)

from .const import (
    TEST_API_KEY,
    TEST_SENSOR_INDEX1,
    TEST_SENSOR_INDEX2,
    TEST_SENSOR_INDEX_NO_LOCATION,
    TEST_SENSOR_READ_KEY,
)
from .helpers import MockConfigEntry, async_fire_time_changed, runtime_data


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


def add_sensor(
    hass: HomeAssistant, entry: MockConfigEntry, sensor_index: int, title: str
) -> None:
    """Add a sensor to the entry, as the subentry flow does."""
    hass.config_entries.async_add_subentry(
        entry,
        ConfigSubentry(
            data=MappingProxyType(
                {CONF_SENSOR_INDEX: sensor_index, CONF_SENSOR_READ_KEY: None}
            ),
            subentry_type=CONF_SENSOR,
            title=title,
            unique_id=str(sensor_index),
        ),
    )


def temperature_id(hass: HomeAssistant, sensor_index: int) -> str:
    """Return the entity ID of a sensor's temperature entity."""
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{sensor_index}-temperature"
    )
    assert entity_id is not None
    return entity_id


def state_value(hass: HomeAssistant, entity_id: str) -> str:
    """Return the state value of an entity that has to exist."""
    state = hass.states.get(entity_id)
    assert state is not None
    return state.state


@asynccontextmanager
async def held_reload(
    hass: HomeAssistant, entry: MockConfigEntry, api: Mock
) -> AsyncGenerator[None]:
    """Reload the entry, and run the body while the first data request waits."""
    get_sensors: Callable[..., Any] = api.sensors.async_get_sensors.side_effect
    started = asyncio.Event()
    release = asyncio.Event()

    async def held_get_sensors(*args: Any, **kwargs: Any) -> GetSensorsResponse:
        started.set()
        await release.wait()
        response: GetSensorsResponse = await get_sensors(*args, **kwargs)
        return response

    with patch.object(api.sensors.async_get_sensors, "side_effect", held_get_sensors):
        reload = hass.async_create_task(
            hass.config_entries.async_reload(entry.entry_id)
        )
        # Bounded so a reload that sends no request fails rather than hangs.
        async with asyncio.timeout(5):
            await started.wait()
        assert entry.state is ConfigEntryState.SETUP_IN_PROGRESS
        yield
        release.set()
        assert await reload
        await hass.async_block_till_done()


async def test_added_sensor_costs_one_request(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """Setup sends one data request, and adding a sensor sends one more."""
    assert api.sensors.async_get_sensors.await_count == 1

    add_sensor(hass, config_entry, TEST_SENSOR_INDEX2, "Test Sensor 2 (567890)")
    await hass.async_block_till_done()

    assert api.sensors.async_get_sensors.await_count == 2
    entity_id = temperature_id(hass, TEST_SENSOR_INDEX2)
    assert entity_id == "sensor.test_sensor_2_temperature"
    assert float(state_value(hass, entity_id)) > 0


async def test_sensors_added_during_reload_get_data(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """Sensors added while a reload waits for its data get values without a further refresh cycle.

    Their entity IDs are the ones a sensor added at any other time gets.
    """
    api.sensors.async_get_sensors.reset_mock()

    async with held_reload(hass, config_entry, api):
        add_sensor(hass, config_entry, TEST_SENSOR_INDEX2, "Test Sensor 2 (567890)")
        add_sensor(
            hass, config_entry, TEST_SENSOR_INDEX_NO_LOCATION, "Test Sensor 3 (678901)"
        )

    assert state_of(config_entry) is ConfigEntryState.LOADED
    for sensor_index, entity_id in (
        (TEST_SENSOR_INDEX1, "sensor.test_sensor_temperature"),
        (TEST_SENSOR_INDEX2, "sensor.test_sensor_2_temperature"),
        (TEST_SENSOR_INDEX_NO_LOCATION, "sensor.test_sensor_3_temperature"),
    ):
        assert temperature_id(hass, sensor_index) == entity_id
        assert float(state_value(hass, entity_id)) > 0
    # The held request, then one reload for each added sensor.
    assert api.sensors.async_get_sensors.await_count == 3


async def test_read_key_changed_during_reload_is_used(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """A read key set while a reload waits for its data is sent without a further refresh cycle."""
    async with held_reload(hass, config_entry, api):
        hass.config_entries.async_update_subentry(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
            config_entry,
            config_subentry,
            data={
                **config_subentry.data,
                CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY,
            },
        )

    assert api.sensors.async_get_sensors.await_args.kwargs["read_keys"] == [
        TEST_SENSOR_READ_KEY
    ]


@pytest.mark.parametrize(
    ("title", "entity_id"),
    [
        ("Quiet Sensor (999999)", "sensor.quiet_sensor_temperature"),
        # The user can edit the title.
        ("Back Yard", "sensor.back_yard_temperature"),
    ],
)
async def test_sensor_missing_from_first_response(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    mock_aiopurpleair: Mock,
    api: Mock,
    title: str,
    entity_id: str,
) -> None:
    """A sensor PurpleAir leaves out costs no second request and is named after its title."""
    add_sensor(hass, config_entry, 999999, title)

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert api.sensors.async_get_sensors.await_count == 1
    assert temperature_id(hass, 999999) == entity_id
    assert state_value(hass, entity_id) == STATE_UNAVAILABLE


async def test_sensor_missing_after_restart_keeps_device_name(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    get_sensors_response: GetSensorsResponse,
    device_registry: dr.DeviceRegistry,
) -> None:
    """A device keeps its name, not its subentry's title, when PurpleAir leaves the sensor out."""
    identifier = (DOMAIN, str(TEST_SENSOR_INDEX1))
    before = device_registry.async_get_device_by_identifier(
        identifier, config_entry.entry_id
    )
    assert before is not None
    assert before.name == "Test Sensor"
    assert not config_subentry.title.startswith("Test Sensor")

    with patch.object(
        api.sensors,
        "async_get_sensors",
        AsyncMock(return_value=get_sensors_response.model_copy(update={"data": {}})),
    ):
        assert await hass.config_entries.async_reload(config_entry.entry_id)
        await hass.async_block_till_done()

    entity_id = temperature_id(hass, TEST_SENSOR_INDEX1)
    assert entity_id == "sensor.test_sensor_temperature"
    assert state_value(hass, entity_id) == STATE_UNAVAILABLE
    after = device_registry.async_get_device_by_identifier(
        identifier, config_entry.entry_id
    )
    assert after is not None
    assert after.name == before.name
    assert after.model == before.model


def sensor_device(
    hass: HomeAssistant, entry: MockConfigEntry, sensor_index: int
) -> dr.DeviceEntry:
    """Return the device of a sensor."""
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, str(sensor_index)), entry.entry_id
    )
    assert device is not None
    return device


def device_updates(
    hass: HomeAssistant,
) -> list[Event[dr.EventDeviceRegistryUpdatedData]]:
    """Return a list that collects every device registry event from now on."""
    events: list[Event[dr.EventDeviceRegistryUpdatedData]] = []

    @callback
    def collect(event: Event[dr.EventDeviceRegistryUpdatedData]) -> None:
        events.append(event)

    hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, collect)
    return events


async def pass_time(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, interval: timedelta
) -> None:
    """Move time past an interval and let the refresh it causes finish."""
    freezer.tick(interval + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


@pytest.mark.parametrize("name_by_user", [None, "Porch"])
async def test_late_sensor_fills_in_device(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    mock_aiopurpleair: Mock,
    api: Mock,
    get_sensors_response: GetSensorsResponse,
    freezer: FrozenDateTimeFactory,
    name_by_user: str | None,
) -> None:
    """A sensor that arrives with a refresh fills in its device once, and keeps its entity IDs."""
    add_sensor(hass, config_entry, TEST_SENSOR_INDEX2, "Old Name (567890)")
    first = {TEST_SENSOR_INDEX1: get_sensors_response.data[TEST_SENSOR_INDEX1]}
    with patch.object(
        api.sensors,
        "async_get_sensors",
        AsyncMock(return_value=get_sensors_response.model_copy(update={"data": first})),
    ):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
    device = sensor_device(hass, config_entry, TEST_SENSOR_INDEX2)
    assert device.name == "Old Name"
    dr.async_get(hass).async_update_device(device.id, name_by_user=name_by_user)  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
    updates = device_updates(hass)

    await pass_time(hass, freezer, UPDATE_INTERVAL)

    device = sensor_device(hass, config_entry, TEST_SENSOR_INDEX2)
    assert device.name == "Test Sensor 2"
    assert device.name_by_user == name_by_user
    assert device.model == "PA-II"
    assert device.hw_version == "2.0+BME280+PMSX003-B+PMSX003-A"
    assert device.sw_version == "7.02"
    assert [event.data["action"] for event in updates] == ["update"]
    entity_id = temperature_id(hass, TEST_SENSOR_INDEX2)
    assert entity_id == "sensor.old_name_temperature"
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.name == f"{name_by_user or 'Test Sensor 2'} Temperature"


async def test_firmware_update_reaches_device(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    get_sensors_response: GetSensorsResponse,
    freezer: FrozenDateTimeFactory,
) -> None:
    """New firmware updates the device once, and a sensor that then goes missing clears nothing."""
    updates = device_updates(hass)
    sensor = get_sensors_response.data[TEST_SENSOR_INDEX1]
    for data in (
        {TEST_SENSOR_INDEX1: sensor.model_copy(update={"firmware_version": "8.00"})},
        {},
    ):
        response = get_sensors_response.model_copy(update={"data": data})
        with patch.object(
            api.sensors, "async_get_sensors", AsyncMock(return_value=response)
        ):
            await pass_time(hass, freezer, STATIC_REFRESH_INTERVAL)

        device = sensor_device(hass, config_entry, TEST_SENSOR_INDEX1)
        assert device.sw_version == "8.00"
        assert device.model == "PA-II-ZEN"
        assert len(updates) == 1


async def test_unhealthy_sensor_without_health_entities_updates_device(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    get_sensors_response: GetSensorsResponse,
    freezer: FrozenDateTimeFactory,
) -> None:
    """New firmware reaches the device although every enabled entity is unavailable."""
    entity_registry = er.async_get(hass)
    for key in ("confidence", "channel_state", "last_seen"):
        entity_id = entity_registry.async_get_entity_id(
            "sensor", DOMAIN, f"{TEST_SENSOR_INDEX1}-{key}"
        )
        assert entity_id is not None
        entity_registry.async_update_entity(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
            entity_id, disabled_by=er.RegistryEntryDisabler.USER
        )
    assert await hass.config_entries.async_reload(config_entry.entry_id)

    sensor = get_sensors_response.data[TEST_SENSOR_INDEX1].model_copy(
        update={"channel_state": ChannelState.NO_PM, "firmware_version": "8.00"}
    )
    response = get_sensors_response.model_copy(
        update={"data": {TEST_SENSOR_INDEX1: sensor}}
    )
    with patch.object(
        api.sensors, "async_get_sensors", AsyncMock(return_value=response)
    ):
        await pass_time(hass, freezer, STATIC_REFRESH_INTERVAL)

    device = sensor_device(hass, config_entry, TEST_SENSOR_INDEX1)
    states = [
        state
        for entity in er.async_entries_for_device(entity_registry, device.id)
        if (state := hass.states.get(entity.entity_id)) is not None
    ]
    assert states
    assert {state.state for state in states} == {STATE_UNAVAILABLE}
    assert device.sw_version == "8.00"


async def test_unchanged_refresh_leaves_device_registry_alone(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Refreshes without new device details cause no device registry event."""
    updates = device_updates(hass)
    requests = api.sensors.async_get_sensors.await_count

    await pass_time(hass, freezer, UPDATE_INTERVAL)
    await pass_time(hass, freezer, STATIC_REFRESH_INTERVAL)

    assert api.sensors.async_get_sensors.await_count == requests + 2
    assert not updates


async def test_update_after_device_removal(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    get_sensors_response: GetSensorsResponse,
) -> None:
    """Removing a device stops its entities, so later details neither fail nor bring it back."""
    sensor = get_sensors_response.data[TEST_SENSOR_INDEX1]
    changed = sensor.model_copy(update={"firmware_version": "8.00"})
    device_registry = dr.async_get(hass)
    device = sensor_device(hass, config_entry, TEST_SENSOR_INDEX1)

    device_registry.async_remove_device(device.id)
    runtime_data(config_entry).sensors.async_set_updated_data(
        get_sensors_response.model_copy(update={"data": {TEST_SENSOR_INDEX1: changed}})
    )
    await hass.async_block_till_done()

    assert device_registry.async_get(device.id) is None


@pytest.mark.parametrize(
    ("error", "state"),
    [
        (RequestError("offline"), ConfigEntryState.SETUP_RETRY),
        (InvalidApiKeyError("rejected"), ConfigEntryState.SETUP_ERROR),
    ],
)
async def test_failed_setup_removes_update_listener(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    mock_aiopurpleair: Mock,
    api: Mock,
    error: Exception,
    state: ConfigEntryState,
) -> None:
    """A failed setup leaves no listener, and the next setup adds only one."""
    with patch.object(api.sensors, "async_get_sensors", AsyncMock(side_effect=error)):
        assert not await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
    assert config_entry.state is state
    assert not config_entry.update_listeners

    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert len(config_entry.update_listeners) == 1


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
