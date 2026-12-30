"""Base entity for the PurpleAir integration."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from ptr727_aiopurpleair.const import ChannelState
from ptr727_aiopurpleair.models.sensors import GetSensorsResponse, SensorModel

from homeassistant.const import ATTR_LATITUDE, ATTR_LONGITUDE, CONF_SHOW_ON_MAP
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_SENSOR_INDEX, DOMAIN, LOGGER
from .coordinator import (
    PurpleAirConfigEntry,
    PurpleAirDataUpdateCoordinator,
    coordinator_data,
)

MANUFACTURER: Final[str] = "PurpleAir, Inc."

# Availability thresholds driven by the PurpleAir v1 API docs.
# - last_seen: sensors report every ~40 s; data can be up to 30 s behind
#   data_time_stamp. 10 min gives comfortable headroom for a missed upload.
# - confidence: 0-100; below 50 means the two PMS channels disagree too much to
#   trust the averaged value. Only meaningful when both channels (PM-A *and*
#   PM-B) are reporting - single-channel sensors (PA-I or one channel
#   downgraded) report low confidence by definition because there's no second
#   channel to cross-check against, and gating on it would mark working
#   indoor/PA-I sensors permanently unavailable.
# - channel_state NO_PM means no PM sensor was detected at all.
STALE_THRESHOLD: Final[timedelta] = timedelta(minutes=10)
MIN_CONFIDENCE: Final[int] = 50


def _data_timestamp(data: GetSensorsResponse) -> datetime | None:
    """Return the response time, which an unvalidated model_copy can set to None."""
    return data.data_timestamp_utc


class PurpleAirEntity(CoordinatorEntity[PurpleAirDataUpdateCoordinator]):
    """Define a base PurpleAir entity."""

    _attr_has_entity_name = True
    # An entity that reports the sensor's health has to outlive an unhealthy sensor.
    _available_when_unhealthy: bool = False

    def __init__(
        self,
        entry: PurpleAirConfigEntry,
        sensor_index: int,
    ) -> None:
        """Initialize."""
        super().__init__(entry.runtime_data.sensors)

        self._sensor_index = sensor_index
        self._entry = entry
        self._unavailable_logged = False

        self.refresh_device_info()

    @callback
    def refresh_device_info(self) -> None:
        """Pull hw/sw/name off the latest sensor data if available."""
        sensor = self.maybe_sensor_data()
        if sensor is None and self._attr_device_info is not None:
            return
        # Built as a plain DeviceInfo and assigned whole, since the base
        # attribute also admits ChildDeviceInfo, which lacks these keys.
        device_info = DeviceInfo(
            configuration_url=self.coordinator.async_get_map_url(self._sensor_index),
            identifiers={(DOMAIN, str(self._sensor_index))},
            manufacturer=MANUFACTURER,
        )
        if sensor is not None:
            device_info.hw_version = sensor.hardware
            device_info.model = sensor.model
            device_info.name = sensor.name
            device_info.sw_version = sensor.firmware_version
        elif (name := self._new_device_name()) is not None:
            device_info.name = name
        self._attr_device_info = device_info

    def _new_device_name(self) -> str | None:
        """Return the name in the subentry title, or None if the device already has a name.

        Without a name, Home Assistant names a new device after the config
        entry, and the entity IDs keep that name for good.
        """
        device = self._registry_device()
        if device is not None and device.name is not None:
            return None
        return next(
            (
                subentry.title.removesuffix(f" ({self._sensor_index})")
                for subentry in self._entry.subentries.values()
                if int(subentry.data[CONF_SENSOR_INDEX]) == self._sensor_index
            ),
            None,
        )

    def _registry_device(self) -> dr.DeviceEntry | None:
        """Return this sensor's device from the device registry."""
        return dr.async_get(self.coordinator.hass).async_get_device_by_identifier(
            (DOMAIN, str(self._sensor_index)), self._entry.entry_id
        )

    @callback
    def _update_registry_device(self) -> None:
        """Write changed device details to the registry, which reads device info only at setup."""
        details = {
            key: value
            for key in ("hw_version", "model", "name", "sw_version")
            if (value := getattr(self._attr_device_info, key)) is not None
        }
        device = self._registry_device()
        if TYPE_CHECKING:
            assert device is not None
        dr.async_get(self.coordinator.hass).async_update_device(device.id, **details)  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if not self.available:
            if not self._unavailable_logged:
                reason = self.unhealthy_reason()
                # Sensor health never makes this kind of entity unavailable, so it is not the reason.
                if self._available_when_unhealthy and self.maybe_sensor_data():
                    reason = "unknown"
                LOGGER.info(
                    "Sensor %s is unavailable: %s",
                    self._sensor_index,
                    reason,
                )
                self._unavailable_logged = True
        else:
            if self._unavailable_logged:
                if self.is_sensor_healthy():
                    LOGGER.info("Sensor %s is back online", self._sensor_index)
                else:
                    LOGGER.info(
                        "Sensor %s is in the response but unhealthy: %s",
                        self._sensor_index,
                        self.unhealthy_reason(),
                    )
                self._unavailable_logged = False
            previous = self._attr_device_info
            self.refresh_device_info()
            if self._attr_device_info != previous:
                self._update_registry_device()
        super()._handle_coordinator_update()

    @property
    def available(self) -> bool:
        """Return if the entity has data available."""
        if not super().available:
            return False
        if self._available_when_unhealthy:
            return self.maybe_sensor_data() is not None
        return self.is_sensor_healthy()

    # HA's `Entity.extra_state_attributes` is a `@cached_property`; overriding
    # with a regular `@property` is the standard pattern when the value depends
    # on coordinator state (caching would freeze it across refreshes), but
    # pyright can't see that the override is intentional.
    @property
    def extra_state_attributes(  # pyright: ignore[reportIncompatibleVariableOverride]  # homeassistant Entity.extra_state_attributes is a cached_property
        self,
    ) -> Mapping[str, Any]:
        """Return entity specific state attributes."""
        sensor = self.maybe_sensor_data()
        if sensor is None:
            return {}
        if sensor.latitude is None or sensor.longitude is None:
            # Location is required for the show_on_map attributes.
            return {}
        if not self._entry.options.get(CONF_SHOW_ON_MAP, False):
            return {}
        return {
            ATTR_LATITUDE: sensor.latitude,
            ATTR_LONGITUDE: sensor.longitude,
        }

    def maybe_sensor_data(self) -> SensorModel | None:
        """Return this entity's SensorModel, or None if it is not in the response."""
        data = coordinator_data(self.coordinator)
        if data is None:
            return None
        return data.data.get(self._sensor_index)

    def is_sensor_healthy(self) -> bool:
        """Check every sensor health rule: returns False if any fails."""
        data = coordinator_data(self.coordinator)
        if data is None:
            return False
        sensor = data.data.get(self._sensor_index)
        if sensor is None:
            return False
        if (
            sensor.channel_state is ChannelState.PM_A_PM_B
            and sensor.confidence is not None
            and sensor.confidence < MIN_CONFIDENCE
        ):
            return False
        if sensor.channel_state is ChannelState.NO_PM:
            return False
        reference = _data_timestamp(data)
        if (
            sensor.last_seen_utc is not None
            and reference is not None
            and (reference - sensor.last_seen_utc) > STALE_THRESHOLD
        ):
            return False
        return True

    def unhealthy_reason(self) -> str:
        """One-line description of why the sensor is unhealthy (for logs)."""
        data = coordinator_data(self.coordinator)
        # `coordinator.data is None` only on a never-refreshed coordinator;
        # collapse it into the same message as a missing sensor index so the
        # log line stays stable across that edge case.
        if data is None or (sensor := data.data.get(self._sensor_index)) is None:
            return "not present in API response"
        if (
            sensor.channel_state is ChannelState.PM_A_PM_B
            and sensor.confidence is not None
            and sensor.confidence < MIN_CONFIDENCE
        ):
            return f"confidence {sensor.confidence} below {MIN_CONFIDENCE}"
        if sensor.channel_state is ChannelState.NO_PM:
            return "no PM channel detected (channel_state=NO_PM)"
        reference = _data_timestamp(data)
        if (
            sensor.last_seen_utc is not None
            and reference is not None
            and (reference - sensor.last_seen_utc) > STALE_THRESHOLD
        ):
            return f"last_seen {sensor.last_seen_utc} older than {STALE_THRESHOLD}"
        return "unknown"
