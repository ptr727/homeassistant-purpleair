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

# Setup is by config entry only, never YAML.
# A CONFIG_SCHEMA is still required by hassfest, since async_setup exists.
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
    # Registered before the first request, so a change made while setup still runs also reloads the entry.
    # That reload waits for this setup to finish.
    entry.async_on_unload(entry.add_update_listener(async_update_listener))

    await sensors_coordinator.async_setup()
    await sensors_coordinator.async_config_entry_first_refresh()
    # The organization data backs only diagnostics and a repair issue, so its failure must not abort setup.
    # Unlike `async_config_entry_first_refresh`, `async_refresh` records a failure and leaves the retry to the next cycle.
    await organization_coordinator.async_refresh()
    # A coordinator polls only while something listens, and the low-points check must run with both sensors disabled.
    entry.async_on_unload(organization_coordinator.async_add_listener(lambda: None))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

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

    HA applies `entity_registry_enabled_default` only at first registration.
    When a later version turns an entity on by default, existing installs
    would keep it disabled, with no hint to enable it.

    This pass runs once per HA startup and only ever *enables*. It skips
    entries with `disabled_by=USER`, because the user chose that. It also
    never disables an entity, because the user may rely on it.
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
            # Unique IDs are `{sensor_index}-{key}` or `{entry_id}-organization-{key}`, so the key follows the last `-`.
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
