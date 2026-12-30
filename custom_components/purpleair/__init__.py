"""The PurpleAir integration."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.typing import ConfigType

from .const import CONF_SENSOR_INDEX, DOMAIN, LOGGER
from .coordinator import (
    PurpleAirConfigEntry,
    PurpleAirDataUpdateCoordinator,
    PurpleAirOrganizationCoordinator,
    PurpleAirRuntimeData,
)

PLATFORMS: list[Platform] = [Platform.SENSOR]

# This integration only supports config-entry setup; it does not accept any
# YAML configuration. The helper below tells hassfest + HA's config_validation
# machinery that presence of `purpleair:` in configuration.yaml is not allowed
# (required for the CONFIG_SCHEMA hassfest check since we implement async_setup).
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]  # homeassistant config_validation.config_entry_only_config_schema returns a bare dict


async def async_setup(hass: HomeAssistant, _config: ConfigType) -> bool:
    """Set up PurpleAir."""
    _async_reconcile_entity_defaults(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PurpleAirConfigEntry) -> bool:
    """Set up PurpleAir config entry."""
    sensors_coordinator = PurpleAirDataUpdateCoordinator(hass, entry)
    organization_coordinator = PurpleAirOrganizationCoordinator(hass, entry)
    entry.runtime_data = PurpleAirRuntimeData(
        sensors=sensors_coordinator,
        organization=organization_coordinator,
    )

    await sensors_coordinator.async_setup()
    await sensors_coordinator.async_config_entry_first_refresh()
    # Best-effort: the organization endpoint backs only diagnostic-only
    # sensors and the low-points repair issue. A failure here must not abort
    # config-entry setup - `async_config_entry_first_refresh` raises
    # ConfigEntryNotReady on transient failures, so use `async_refresh`
    # instead, which records the failure on the coordinator and lets the
    # next 24 h cycle retry. Auth errors still propagate via the coordinator's
    # `_async_update_data` and trigger reauth on the next attempt.
    await organization_coordinator.async_refresh()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(async_update_listener))

    return True


async def async_update_listener(
    hass: HomeAssistant, entry: PurpleAirConfigEntry
) -> None:
    """Reload the entry when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    config_entry: PurpleAirConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """Allow device removal if the user has deleted the upstream PurpleAir sensor."""
    configured_indices = {
        str(subentry.data[CONF_SENSOR_INDEX])
        for subentry in config_entry.subentries.values()
    }
    device_indices = {
        identifier[1]
        for identifier in device_entry.identifiers
        if identifier[0] == DOMAIN
    }
    # Allow removal when the device no longer backs any configured subentry.
    return device_indices.isdisjoint(configured_indices)


@callback
def _async_reconcile_entity_defaults(hass: HomeAssistant) -> None:
    """Re-enable entities whose description default flipped from False to True.

    HA's `entity_registry_enabled_default` only takes effect at first
    registration; existing registry entries keep their original `disabled_by`
    state. When the integration later raises an entity from disabled-by-default
    to enabled-by-default, users on pre-existing installs would still see it
    disabled - and with no in-product hint that they should re-enable it.

    This pass runs once per HA startup (cheap registry scan), and only ever
    *enables* - entries with `disabled_by=USER` (user explicitly disabled) and
    `disabled_by=None` (already enabled) are left untouched. The asymmetry is
    deliberate: silently disabling a user's enabled entity would be invasive,
    while re-enabling something the integration originally disabled and now
    wants on by default just delivers the new default.
    """
    # Local import: ``.sensor`` indirectly imports from this module.
    from .sensor import DESCRIPTIONS_BY_KEY, ORGANIZATION_DESCRIPTIONS_BY_KEY  # noqa: PLC0415

    registry = er.async_get(hass)
    scanned_entities = 0
    reenabled_count = 0
    reenabled_by_entry: dict[str, int] = {}
    for entry in hass.config_entries.async_entries(DOMAIN):
        for entity_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
            scanned_entities += 1
            if entity_entry.disabled_by is not er.RegistryEntryDisabler.INTEGRATION:
                LOGGER.debug(
                    "Skipping %s during default reconciliation (disabled_by=%s)",
                    entity_entry.entity_id,
                    entity_entry.disabled_by,
                )
                continue
            # Per-sensor unique IDs are `{sensor_index}-{key}`; org-level are
            # `{entry_id}-organization-{key}`. Splitting on the rightmost `-`
            # yields the description key in both cases.
            key = entity_entry.unique_id.rsplit("-", 1)[-1]
            description = DESCRIPTIONS_BY_KEY.get(
                key
            ) or ORGANIZATION_DESCRIPTIONS_BY_KEY.get(key)
            if description is None:
                LOGGER.debug(
                    "Skipping %s during default reconciliation (unknown key=%s)",
                    entity_entry.entity_id,
                    key,
                )
                continue
            if description.entity_registry_enabled_default:
                registry.async_update_entity(entity_entry.entity_id, disabled_by=None)  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
                reenabled_count += 1
                reenabled_by_entry[entry.entry_id] = (
                    reenabled_by_entry.get(entry.entry_id, 0) + 1
                )
                LOGGER.debug(
                    "Re-enabled %s during default reconciliation (entry_id=%s, key=%s)",
                    entity_entry.entity_id,
                    entry.entry_id,
                    key,
                )
            else:
                LOGGER.debug(
                    "Skipping %s during default reconciliation (default=False, key=%s)",
                    entity_entry.entity_id,
                    key,
                )

    if reenabled_count:
        per_entry_summary = ", ".join(
            f"{entry_id}={count}"
            for entry_id, count in sorted(reenabled_by_entry.items())
        )
        LOGGER.info(
            (
                "Re-enabled %d entity registry entries after default changes "
                "(%d config entries: %s)"
            ),
            reenabled_count,
            len(reenabled_by_entry),
            per_entry_summary,
        )
    LOGGER.debug(
        "Default reconciliation scanned %d entities and re-enabled %d",
        scanned_entities,
        reenabled_count,
    )


async def async_unload_entry(hass: HomeAssistant, entry: PurpleAirConfigEntry) -> bool:
    """Unload config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
