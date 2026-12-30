"""Tests for the PurpleAir data update coordinator."""

from datetime import timedelta
from types import MappingProxyType
from unittest.mock import AsyncMock, Mock, patch

from freezegun.api import FrozenDateTimeFactory
from ptr727_aiopurpleair.errors import (
    InvalidApiKeyError,
    InvalidRequestError,
    PaymentRequiredError,
    PurpleAirError,
)
from ptr727_aiopurpleair.models.organizations import GetOrganizationResponse
from ptr727_aiopurpleair.models.sensors import GetSensorsResponse
import pytest

from custom_components.ptr727_purpleair.const import (
    CONF_SENSOR,
    CONF_SENSOR_INDEX,
    CONF_SENSOR_READ_KEY,
    DOMAIN,
)
from custom_components.ptr727_purpleair.coordinator import (
    ISSUE_LOW_API_POINTS,
    ISSUE_OUT_OF_API_POINTS,
    ORGANIZATION_UPDATE_INTERVAL,
    UPDATE_INTERVAL,
)
from homeassistant.config_entries import SOURCE_REAUTH, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.update_coordinator import UpdateFailed

from .const import (
    CONF_CONTEXT,
    CONF_HANDLER,
    CONF_SOURCE,
    TEST_SENSOR_INDEX1,
    TEST_SENSOR_INDEX2,
    TEST_SENSOR_READ_KEY,
)
from .helpers import (
    MockConfigEntry,
    async_fire_time_changed,
    async_update_data,
    runtime_data,
)


async def test_coordinator_calls_api_with_configured_indices(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """The coordinator must forward sensor_indices and read_keys to aiopurpleair."""
    api.sensors.async_get_sensors.assert_awaited()
    call = api.sensors.async_get_sensors.await_args
    assert call.kwargs["sensor_indices"] == [TEST_SENSOR_INDEX1]
    # The default subentry has no read_key, so read_keys must be None (not []).
    assert call.kwargs["read_keys"] is None


async def test_coordinator_handles_mixed_public_and_private_sensors(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """Mixed public (no read_key) + private (read_key) sensors in one entry.

    The from-map flow creates subentries without a read_key (public sensor);
    the from-index flow creates subentries with one (private sensor). Both
    can coexist within the same config entry, and the coordinator must
    forward only the non-None read_keys to aiopurpleair.
    """
    private_subentry = ConfigSubentry(
        data=MappingProxyType(
            {
                CONF_SENSOR_INDEX: TEST_SENSOR_INDEX2,
                CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY,
            }
        ),
        subentry_type=CONF_SENSOR,
        title=f"Private sensor ({TEST_SENSOR_INDEX2})",
        unique_id=str(TEST_SENSOR_INDEX2),
    )
    hass.config_entries.async_add_subentry(config_entry, private_subentry)
    await hass.async_block_till_done()

    coordinator = runtime_data(config_entry).sensors
    api.sensors.async_get_sensors.reset_mock()
    await async_update_data(coordinator)

    call = api.sensors.async_get_sensors.await_args
    assert set(call.kwargs["sensor_indices"]) == {
        TEST_SENSOR_INDEX1,
        TEST_SENSOR_INDEX2,
    }
    # Only the private sensor's read_key is forwarded - the public sensor
    # contributes nothing to read_keys.
    assert call.kwargs["read_keys"] == [TEST_SENSOR_READ_KEY]


async def test_coordinator_requests_only_enabled_entity_fields(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """Disabled entities must not contribute fields to the API request.

    This is the contract that keeps API point cost proportional to what the
    user is actually using.
    """
    fields = api.sensors.async_get_sensors.await_args.args[0]
    # Availability fields are always present.
    assert "last_seen" in fields
    assert "confidence" in fields
    assert "channel_state" in fields
    # Enabled-by-default entity fields are present.
    assert "temperature" in fields
    assert "humidity" in fields
    assert "pm2.5" in fields
    # Disabled-by-default entity fields are absent.
    assert "pm2.5_alt" not in fields
    assert "pm2.5_24hour" not in fields
    assert "uptime" not in fields
    assert "rssi" not in fields
    # location_type is unused client-side and must not be requested.
    assert "location_type" not in fields


async def test_coordinator_first_refresh_includes_static_fields(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """First refresh must fetch STATIC_DEVICE_FIELDS so DeviceInfo is populated."""
    # The first call has static fields.
    first_fields = api.sensors.async_get_sensors.await_args_list[0].args[0]
    for field in (
        "name",
        "hardware",
        "model",
        "firmware_version",
        "latitude",
        "longitude",
    ):
        assert field in first_fields


async def test_coordinator_adds_hardware_gated_field_after_entity_enabled(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Hardware-gated field appears in the request once its entity is enabled.

    Positive counterpart to test_coordinator_first_refresh_skips_hardware_gated_fields.
    The first refresh skips gated descriptions (no hardware known yet); subsequent
    refreshes must add the field via the registry walk once the gate-survived entity
    is registered AND enabled. Without this assertion, a regression that drops the
    registry-walk path for gated fields would only surface as silently missing data.
    """
    api.sensors.async_get_sensors.reset_mock()

    voc_entity = entity_registry.async_get(
        "sensor.test_sensor_volatile_organic_compounds_iaq"
    )
    assert voc_entity is not None
    entity_registry.async_update_entity(voc_entity.entity_id, disabled_by=None)  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
    await hass.async_block_till_done()

    fields = api.sensors.async_get_sensors.await_args.args[0]
    assert "voc" in fields


async def test_coordinator_first_refresh_skips_hardware_gated_fields(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """First refresh must not request api_fields of hardware-gated descriptions.

    Hardware isn't known yet on the first call, so the fallback path
    excludes any description with a gate set. Subsequent refreshes pick the
    field up via the registry walk, but only if the entity ends up
    registered AND enabled.
    """
    first_fields = api.sensors.async_get_sensors.await_args_list[0].args[0]
    assert "voc" not in first_fields


async def test_coordinator_subsequent_refresh_skips_static_fields(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """After first refresh, static fields are not requested again within 24 h."""
    api.sensors.async_get_sensors.reset_mock()
    freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    fields = api.sensors.async_get_sensors.await_args.args[0]
    for field in (
        "name",
        "hardware",
        "model",
        "firmware_version",
        "latitude",
        "longitude",
    ):
        assert field not in fields, f"{field} should not be in follow-up refresh"
    # Availability + entity fields must still be there.
    assert "last_seen" in fields
    assert "temperature" in fields


async def test_coordinator_refetches_static_after_24h(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """After 24 h, the next refresh must re-include static fields."""
    api.sensors.async_get_sensors.reset_mock()
    freezer.tick(timedelta(hours=24, seconds=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    fields = api.sensors.async_get_sensors.await_args.args[0]
    assert "name" in fields
    assert "firmware_version" in fields


async def test_coordinator_merges_cached_static_values(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    get_sensors_response: GetSensorsResponse,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Sensors in follow-up responses must report cached static values."""
    # Simulate a follow-up response that omits static fields (as would happen
    # because we didn't request them).
    stripped_sensors = {
        idx: sensor.model_copy(
            update={
                "name": None,
                "hardware": None,
                "model": None,
                "firmware_version": None,
                "latitude": None,
                "longitude": None,
            }
        )
        for idx, sensor in get_sensors_response.data.items()
    }
    stripped = get_sensors_response.model_copy(update={"data": stripped_sensors})
    api.sensors.async_get_sensors = AsyncMock(return_value=stripped)

    freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    # DeviceInfo values came from the cached (initial) response.
    coordinator = runtime_data(config_entry).sensors
    merged = coordinator.data.data[TEST_SENSOR_INDEX1]
    assert merged.name == "Test Sensor"
    assert (
        merged.hardware == "3.0+OPENLOG+NO-DISK+RV3028+BME68X+KX122+PMSX003-A+PMSX003-B"
    )
    assert merged.model == "PA-II-ZEN"


async def test_coordinator_refreshes_when_entity_enabled(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Enabling a previously-disabled entity must trigger a refresh with its field."""
    api.sensors.async_get_sensors.reset_mock()

    disabled_entity = next(
        e
        for e in entity_registry.entities.values()
        if e.config_entry_id == config_entry.entry_id
        and e.unique_id.endswith("-pm2.5_24hour")
    )
    entity_registry.async_update_entity(disabled_entity.entity_id, disabled_by=None)  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
    await hass.async_block_till_done()

    # The registry listener should have triggered a refresh with the new field.
    assert api.sensors.async_get_sensors.await_count >= 1
    fields = api.sensors.async_get_sensors.await_args.args[0]
    assert "pm2.5_24hour" in fields


async def test_derived_sensors_dont_cost_points_while_disabled(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """EPA and AQI sensors' fields are absent from the default request.

    The PM2.5 EPA sensor is derived from pm2.5 + humidity and the AQI sensor
    is derived from pm2.5_24hour. When both are disabled-by-default (the
    default state):

    - pm2.5 and humidity ARE in the request, but that is because the
      baseline pm2.5_mass_concentration and humidity entities are also
      enabled by default - not because the EPA entity demands them.
    - pm2.5_24hour must NOT be in the request, since nothing else needs it.
    """
    fields = api.sensors.async_get_sensors.await_args.args[0]
    assert "pm2.5_24hour" not in fields


async def test_aqi_enables_its_field(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Enabling only the AQI sensor pulls in pm2.5_24hour on the next refresh."""
    api.sensors.async_get_sensors.reset_mock()
    aqi_entity = next(
        e
        for e in entity_registry.entities.values()
        if e.config_entry_id == config_entry.entry_id
        and e.unique_id.endswith("-pm2.5_aqi")
    )
    entity_registry.async_update_entity(aqi_entity.entity_id, disabled_by=None)  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
    await hass.async_block_till_done()

    fields = api.sensors.async_get_sensors.await_args.args[0]
    assert "pm2.5_24hour" in fields


async def test_epa_sensor_pulls_both_fields_when_baselines_disabled(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Enabling only the EPA sensor pulls in pm2.5 and humidity.

    With the default pm2.5 and humidity entities disabled, enabling the EPA
    entity must still cause pm2.5 and humidity to be requested. This is the
    self-sufficiency contract for derived sensors - they carry their own
    api_fields so users can enable a single derived entity without having
    to keep the baselines on for the points-cost side-effect.
    """
    # Disable the two baseline entities that normally pull these fields.
    for unique_id_tail in ("-pm2.5_mass_concentration", "-humidity"):
        entity = next(
            e
            for e in entity_registry.entities.values()
            if e.config_entry_id == config_entry.entry_id
            and e.unique_id.endswith(unique_id_tail)
        )
        entity_registry.async_update_entity(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
            entity.entity_id,
            disabled_by=er.RegistryEntryDisabler.USER,
        )

    # Enable the EPA derived entity.
    epa_entity = next(
        e
        for e in entity_registry.entities.values()
        if e.config_entry_id == config_entry.entry_id
        and e.unique_id.endswith("-pm2.5_epa_mass_concentration")
    )
    entity_registry.async_update_entity(epa_entity.entity_id, disabled_by=None)  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
    await hass.async_block_till_done()

    # Force a refresh so we get a deterministic final call (the registry
    # listener uses async_request_refresh which is debounced).
    api.sensors.async_get_sensors.reset_mock()
    await runtime_data(config_entry).sensors.async_refresh()
    await hass.async_block_till_done()

    fields = api.sensors.async_get_sensors.await_args.args[0]
    assert "pm2.5" in fields
    assert "humidity" in fields


async def test_coordinator_empty_subentries_skips_api(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """With no subentries, the coordinator returns an empty response without calling the API."""
    api.sensors.async_get_sensors.assert_not_called()
    coordinator = runtime_data(config_entry).sensors
    assert coordinator.data is not None
    assert coordinator.data.data == {}


async def test_coordinator_map_url(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
) -> None:
    """async_get_map_url delegates to the underlying API object."""
    coordinator = runtime_data(config_entry).sensors
    assert coordinator.async_get_map_url(TEST_SENSOR_INDEX1) == "http://example.com"


async def test_coordinator_refresh_invalid_api_key_triggers_reauth(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A scheduled refresh that 401s must open a reauth flow."""
    with patch.object(
        api.sensors,
        "async_get_sensors",
        AsyncMock(side_effect=InvalidApiKeyError),
    ):
        freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    flows = [
        flow
        for flow in hass.config_entries.flow.async_progress()
        if flow[CONF_HANDLER] == DOMAIN
        and flow.get(CONF_CONTEXT, {}).get(CONF_SOURCE) == SOURCE_REAUTH
    ]
    assert len(flows) == 1


@pytest.mark.parametrize(
    "side_effect",
    [
        PurpleAirError("boom"),
        InvalidRequestError("bad request"),
        RuntimeError("surprise"),
    ],
)
async def test_coordinator_refresh_update_failures_are_reported(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    freezer: FrozenDateTimeFactory,
    side_effect: Exception,
) -> None:
    """Non-auth failures surface as last_update_success = False."""
    coordinator = runtime_data(config_entry).sensors

    with patch.object(
        api.sensors,
        "async_get_sensors",
        AsyncMock(side_effect=side_effect),
    ):
        freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    assert coordinator.last_update_success is False


async def test_static_refresh_when_new_subentry_is_cache_miss(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """New subentry triggers a static-fields refresh on its next update.

    Covers the "sensor missing from static_cache" branch in
    should_fetch_static and the "no cache entry yet for this sensor"
    branch in merge_static_cache. Verified by driving ``_async_update_data``
    directly after mutating cache / subentry state, which is how the
    DataUpdateCoordinator ultimately invokes it.
    """
    coordinator = runtime_data(config_entry).sensors

    # Add a second subentry and evict its cache entry to simulate a fresh add.
    new_subentry = ConfigSubentry(
        data=MappingProxyType({CONF_SENSOR_INDEX: TEST_SENSOR_INDEX2}),
        subentry_type=CONF_SENSOR,
        title=f"Extra sensor ({TEST_SENSOR_INDEX2})",
        unique_id=str(TEST_SENSOR_INDEX2),
    )
    hass.config_entries.async_add_subentry(config_entry, new_subentry)
    await hass.async_block_till_done()
    coordinator.static_cache.pop(TEST_SENSOR_INDEX2, None)

    # The should_fetch_static check must detect the cache miss.
    assert coordinator.should_fetch_static() is True

    # Call _async_update_data directly - bypasses the debouncer that would
    # otherwise suppress rapid refreshes in the test.
    api.sensors.async_get_sensors.reset_mock()
    await async_update_data(coordinator)

    fields = api.sensors.async_get_sensors.await_args.args[0]
    for field in ("name", "hardware", "model", "firmware_version"):
        assert field in fields, f"{field} missing from refresh after new subentry"
    # And merging populated the new cache entry.
    assert TEST_SENSOR_INDEX2 in coordinator.static_cache


async def test_first_refresh_after_subentry_add_includes_default_fields(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """A subentry with no per-sensor entities yet must still get its default fields.

    Reproduces the user-visible bug where the first refresh after adding a new
    sensor subentry only requested AVAILABILITY_FIELDS - the registry still
    contained organization-level entities so the "no entities" fallback was
    skipped, but the new subentry's per-sensor entities hadn't been registered
    yet (platform setup runs after first_refresh during reload). The fix
    triggers the default-description fallback whenever any configured subentry
    is missing its per-sensor entities, not only when the registry is empty.
    """
    coordinator = runtime_data(config_entry).sensors

    # Add a second subentry. We deliberately do not run platform setup, so the
    # entity registry has no per-sensor entries for TEST_SENSOR_INDEX2 yet -
    # mirroring the moment between async_reload and async_forward_entry_setups.
    new_subentry = ConfigSubentry(
        data=MappingProxyType({CONF_SENSOR_INDEX: TEST_SENSOR_INDEX2}),
        subentry_type=CONF_SENSOR,
        title=f"Extra sensor ({TEST_SENSOR_INDEX2})",
        unique_id=str(TEST_SENSOR_INDEX2),
    )
    hass.config_entries.async_add_subentry(config_entry, new_subentry)
    await hass.async_block_till_done()

    fields = coordinator.compute_requested_fields(include_static=False)
    # Without the fix this set would be just AVAILABILITY_FIELDS plus the
    # fields backing TEST_SENSOR_INDEX1's existing entities. Sensor values
    # for the just-added sensor would all be None on the first refresh.
    for required in ("temperature", "humidity", "pm2.5"):
        assert required in fields, (
            f"{required} missing - new subentry would be valueless until next refresh"
        )


async def test_field_selection_skips_unknown_per_sensor_keys(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Stale per-sensor entities with unrecognized description keys are skipped.

    A renamed or removed description key would leave behind an entity_registry
    row whose unique_id parses cleanly as `{sensor_index}-{key}` but whose
    `key` no longer exists in DESCRIPTIONS_BY_KEY. The field-selection walk
    must skip the unknown key (so it doesn't crash) while still crediting
    the sensor_index toward indices_with_entities (so the new-subentry
    fallback isn't accidentally re-enabled for a fully-configured sensor).
    """
    # Insert a stale per-sensor entity for the configured sensor with a
    # made-up description key.
    entity_registry.async_get_or_create(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
        "sensor",
        DOMAIN,
        f"{TEST_SENSOR_INDEX1}-totally_made_up_key",
        config_entry=config_entry,
        config_subentry_id=config_subentry.subentry_id,
    )

    coordinator = runtime_data(config_entry).sensors
    fields = coordinator.compute_requested_fields(include_static=False)

    # Stale entity didn't poison the field set, but the sensor_index is
    # accounted for so the new-subentry fallback didn't add the full
    # default field expansion either. Either of those behaviors regressing
    # would change the field set away from what the live entities request.
    assert "totally_made_up_key" not in fields
    # Real per-sensor fields are still requested via the live entities.
    assert "temperature" in fields


async def test_registry_event_for_foreign_entity_does_not_refresh(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Entity-registry updates for entities owned by another integration are ignored.

    Otherwise every toggle in any unrelated integration would trigger a PurpleAir
    API request. Covers the entry.config_entry_id != self.config_entry.entry_id
    early-return in _handle_registry_update.
    """
    # Register an entity that looks like it belongs to a different config entry.
    other_entry = MockConfigEntry(domain="other_integration", data={})
    other_entry.add_to_hass(hass)
    foreign_entity_id = entity_registry.async_get_or_create(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
        "sensor",
        "other_integration",
        "foreign-unique-id",
        config_entry=other_entry,
    ).entity_id

    api.sensors.async_get_sensors.reset_mock()

    # Toggle the foreign entity's disabled_by - this fires the registry event.
    entity_registry.async_update_entity(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
        foreign_entity_id, disabled_by=er.RegistryEntryDisabler.USER
    )
    await hass.async_block_till_done()

    # The PurpleAir coordinator must NOT have issued a refresh.
    assert api.sensors.async_get_sensors.await_count == 0


async def test_coordinator_release_registry_listener_idempotent(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
) -> None:
    """Releasing an already-released registry listener is a no-op."""
    coordinator = runtime_data(config_entry).sensors

    coordinator.async_release_registry_listener()
    assert coordinator.registry_unsub is None

    # Second release call covers the "already None" branch.
    coordinator.async_release_registry_listener()
    assert coordinator.registry_unsub is None


async def test_coordinator_static_cache_skips_all_none_static_response(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    get_sensors_response: GetSensorsResponse,
) -> None:
    """A response with no static fields should not add cache entries."""
    coordinator = runtime_data(config_entry).sensors

    sensor = get_sensors_response.data[TEST_SENSOR_INDEX1].model_copy(
        update={
            "name": None,
            "hardware": None,
            "model": None,
            "firmware_version": None,
            "latitude": None,
            "longitude": None,
        }
    )
    response = get_sensors_response.model_copy(
        update={"data": {TEST_SENSOR_INDEX1: sensor}}
    )

    coordinator.static_cache.clear()
    coordinator.update_static_cache(response)

    assert TEST_SENSOR_INDEX1 not in coordinator.static_cache


async def test_coordinator_merge_static_cache_no_cache_returns_original(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    get_sensors_response: GetSensorsResponse,
) -> None:
    """Without cached static data, merge returns the same response object."""
    coordinator = runtime_data(config_entry).sensors
    coordinator.static_cache.clear()

    merged = coordinator.merge_static_cache(get_sensors_response)
    assert merged is get_sensors_response


def _organization_response(remaining: int, rate: int) -> GetOrganizationResponse:
    """Build a synthetic organization response."""
    return GetOrganizationResponse.model_validate(
        {
            "api_version": "V1.0.11-0.0.41",
            "time_stamp": 1668985817,
            "organization_id": "abc123def456",
            "organization_name": "Test Org",
            "remaining_points": remaining,
            "consumption_rate": rate,
        }
    )


async def test_organization_low_points_creates_repair_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Remaining < rate*7 must raise the low_api_points repair issue."""
    issue_id = f"{ISSUE_LOW_API_POINTS}_{config_entry.entry_id}"
    # Healthy default fixture means no issue at setup time.
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None

    # Drop the balance below the 7-day floor and refresh directly. The 24 h
    # `update_interval` rules out async_fire_time_changed without a full-day
    # tick, which the freezer can do but it's awkward to compose with the
    # sensors coordinator's 5-minute schedule. Driving `async_refresh()`
    # exercises the same `_async_update_data` path that the scheduler does.
    api.organizations.async_get_organization.return_value = _organization_response(
        remaining=1000, rate=200
    )
    await runtime_data(config_entry).organization.async_refresh()

    issue = issue_registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.translation_key == ISSUE_LOW_API_POINTS
    assert issue.translation_placeholders == {
        "remaining": "1000",
        "rate": "200",
        "days_left": "5",
        "purchase_url": "https://develop.purpleair.com/dashboards/projects",
    }


async def test_organization_polls_with_its_entities_disabled(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    entity_registry: er.EntityRegistry,
    issue_registry: ir.IssueRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The daily points check must run when both organization sensors are disabled."""
    for key in ("remaining_points", "consumption_rate"):
        entity_id = entity_registry.async_get_entity_id(
            "sensor", DOMAIN, f"{config_entry.entry_id}-organization-{key}"
        )
        assert entity_id is not None
        entity_registry.async_update_entity(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
            entity_id, disabled_by=er.RegistryEntryDisabler.USER
        )
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()

    api.organizations.async_get_organization.return_value = _organization_response(
        remaining=1000, rate=200
    )
    freezer.tick(ORGANIZATION_UPDATE_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    issue_id = f"{ISSUE_LOW_API_POINTS}_{config_entry.entry_id}"
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is not None


async def test_organization_low_points_negative_remaining_clamps_days_left(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    issue_registry: ir.IssueRegistry,
) -> None:
    """days_left must never be negative when the account balance goes below zero."""
    issue_id = f"{ISSUE_LOW_API_POINTS}_{config_entry.entry_id}"

    api.organizations.async_get_organization.return_value = _organization_response(
        remaining=-100, rate=200
    )
    await runtime_data(config_entry).organization.async_refresh()

    issue = issue_registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.translation_placeholders is not None
    assert issue.translation_placeholders["days_left"] == "0"


async def test_organization_recovery_clears_repair_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    issue_registry: ir.IssueRegistry,
) -> None:
    """A subsequent refresh that's back above the floor must clear the issue."""
    issue_id = f"{ISSUE_LOW_API_POINTS}_{config_entry.entry_id}"

    # First refresh: low.
    api.organizations.async_get_organization.return_value = _organization_response(
        remaining=500, rate=200
    )
    await runtime_data(config_entry).organization.async_refresh()
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is not None

    # Second refresh: balance topped up.
    api.organizations.async_get_organization.return_value = _organization_response(
        remaining=50000, rate=200
    )
    await runtime_data(config_entry).organization.async_refresh()
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


async def test_organization_payment_required_creates_out_of_points_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    issue_registry: ir.IssueRegistry,
) -> None:
    """A PaymentRequiredError on the org refresh raises the out-of-points ERROR.

    Distinct from the WARNING-level low-points issue (which has numeric
    placeholders). out-of-points has no numerics - we don't have a balance
    reading when the API rejects the request.
    """
    out_of_points_id = f"{ISSUE_OUT_OF_API_POINTS}_{config_entry.entry_id}"

    api.organizations.async_get_organization.side_effect = PaymentRequiredError(
        "out of points"
    )
    await runtime_data(config_entry).organization.async_refresh()

    issue = issue_registry.async_get_issue(DOMAIN, out_of_points_id)
    assert issue is not None
    assert issue.translation_key == ISSUE_OUT_OF_API_POINTS
    assert issue.severity is ir.IssueSeverity.ERROR
    assert issue.translation_placeholders == {
        "purchase_url": "https://develop.purpleair.com/dashboards/projects",
    }


async def test_organization_invalid_api_key_raises_auth_failed(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """Invalid API key on organization endpoint maps to auth failure."""
    coordinator = runtime_data(config_entry).organization
    api.organizations.async_get_organization.side_effect = InvalidApiKeyError("bad key")

    with pytest.raises(ConfigEntryAuthFailed):
        await async_update_data(coordinator)


async def test_organization_generic_error_raises_update_failed(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
) -> None:
    """Generic PurpleAir organization errors map to UpdateFailed."""
    coordinator = runtime_data(config_entry).organization
    api.organizations.async_get_organization.side_effect = PurpleAirError("boom")

    with pytest.raises(UpdateFailed):
        await async_update_data(coordinator)


async def test_sensors_payment_required_creates_out_of_points_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    # freezer must precede setup_config_entry: the org coordinator has a
    # default-enabled listener (remaining_points) and schedules a 24 h refresh
    # during setup. Without an already-active freezer, loop.time() (= patched
    # monotonic) jumps forward when freezegun activates, marking the org task
    # overdue so it fires on the first sensors tick and clears our issue.
    freezer: FrozenDateTimeFactory,
    setup_config_entry: None,
    api: Mock,
    issue_registry: ir.IssueRegistry,
) -> None:
    """A PaymentRequiredError on the sensors refresh also surfaces out-of-points.

    Sensors coordinator runs every 5 min (vs. org coordinator's 24 h), so
    when the balance hits zero the user sees the ERROR issue within minutes
    rather than waiting for the next daily org refresh.
    """
    out_of_points_id = f"{ISSUE_OUT_OF_API_POINTS}_{config_entry.entry_id}"
    assert issue_registry.async_get_issue(DOMAIN, out_of_points_id) is None

    with patch.object(
        api.sensors,
        "async_get_sensors",
        AsyncMock(side_effect=PaymentRequiredError("out of points")),
    ):
        freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    issue = issue_registry.async_get_issue(DOMAIN, out_of_points_id)
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.ERROR


async def test_sensors_recovery_clears_out_of_points_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    # See test_sensors_payment_required_creates_out_of_points_issue for why
    # freezer must precede setup_config_entry.
    freezer: FrozenDateTimeFactory,
    setup_config_entry: None,
    api: Mock,
    issue_registry: ir.IssueRegistry,
) -> None:
    """A successful sensors refresh clears the out-of-points issue.

    Without this, a PaymentRequiredError that flips back to success on the
    next 5-minute sensors cycle would leave a stale ERROR repair issue
    visible for up to 24 h until the org coordinator's next refresh ran.
    """
    out_of_points_id = f"{ISSUE_OUT_OF_API_POINTS}_{config_entry.entry_id}"

    # Drive a PaymentRequiredError so the ERROR issue exists.
    with patch.object(
        api.sensors,
        "async_get_sensors",
        AsyncMock(side_effect=PaymentRequiredError("out of points")),
    ):
        freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert issue_registry.async_get_issue(DOMAIN, out_of_points_id) is not None

    # Next sensors refresh succeeds (the default `api` fixture returns a
    # healthy GetSensorsResponse) - the issue should clear immediately.
    freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert issue_registry.async_get_issue(DOMAIN, out_of_points_id) is None


async def test_organization_recovery_clears_out_of_points_issue(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    api: Mock,
    issue_registry: ir.IssueRegistry,
) -> None:
    """A successful org refresh always clears the out-of-points issue.

    Even if the new balance is below the warning threshold (low_points),
    the API just accepted the request - by definition we're no longer
    "out of points", so the ERROR-level issue must clear.
    """
    out_of_points_id = f"{ISSUE_OUT_OF_API_POINTS}_{config_entry.entry_id}"

    # First refresh: out of points.
    api.organizations.async_get_organization.side_effect = PaymentRequiredError(
        "out of points"
    )
    await runtime_data(config_entry).organization.async_refresh()
    assert issue_registry.async_get_issue(DOMAIN, out_of_points_id) is not None

    # Second refresh: API recovered, balance is healthy.
    api.organizations.async_get_organization.side_effect = None
    api.organizations.async_get_organization.return_value = _organization_response(
        remaining=50000, rate=200
    )
    await runtime_data(config_entry).organization.async_refresh()
    assert issue_registry.async_get_issue(DOMAIN, out_of_points_id) is None
