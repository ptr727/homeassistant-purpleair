"""Config flow for PurpleAir integration."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import TYPE_CHECKING, Any, Final

import probatio as vol
from ptr727_aiopurpleair.api import API
from ptr727_aiopurpleair.endpoints.sensors import NearbySensorResult
from ptr727_aiopurpleair.errors import (
    ApiDisabledError,
    ApiKeyTypeMismatchError,
    InvalidApiKeyError,
    InvalidDataReadKeyError,
    InvalidRequestError,
    NotFoundError,
    PurpleAirError,
    RequestError,
)
from ptr727_aiopurpleair.models.keys import GetKeysResponse
from ptr727_aiopurpleair.models.sensors import GetSensorsResponse, SensorModel

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import (
    CONF_API_KEY,
    CONF_BASE,
    CONF_LATITUDE,
    CONF_LOCATION,
    CONF_LONGITUDE,
    CONF_RADIUS,
    CONF_SHOW_ON_MAP,
    UnitOfLength,
)
from homeassistant.core import callback
from homeassistant.helpers import aiohttp_client, config_validation as cv
from homeassistant.helpers.selector import (
    LocationSelector,  # pyright: ignore[reportUnknownVariableType]  # homeassistant.helpers.selector.LocationSelector is registered as a bare Selector
    LocationSelectorConfig,
    SelectOptionDict,
    SelectSelector,  # pyright: ignore[reportUnknownVariableType]  # homeassistant.helpers.selector.SelectSelector is registered as a bare Selector
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,  # pyright: ignore[reportUnknownVariableType]  # homeassistant.helpers.selector.TextSelector is registered as a bare Selector
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util.unit_conversion import DistanceConverter

from .const import (
    BASE_FIELDS,
    CONF_ADD_MAP_LOCATION,
    CONF_ADD_OPTIONS,
    CONF_ADD_SENSOR_INDEX,
    CONF_ALREADY_CONFIGURED,
    CONF_INVALID_API_KEY,
    CONF_INVALID_READ_KEY,
    CONF_KEY_DISABLED,
    CONF_NO_SENSOR_FOUND,
    CONF_NO_SENSORS_FOUND,
    CONF_REAUTH_CONFIRM,
    CONF_REAUTH_SUCCESSFUL,
    CONF_RECONFIGURE,
    CONF_RECONFIGURE_SUCCESSFUL,
    CONF_SELECT_SENSOR,
    CONF_SENSOR,
    CONF_SENSOR_INDEX,
    CONF_SENSOR_READ_KEY,
    CONF_SETTINGS,
    CONF_UNKNOWN,
    CONF_WRONG_KEY_TYPE,
    DOMAIN,
    KEY_TYPE_READ,
    KEY_TYPE_READ_DISABLED,
    KEY_TYPE_WRITE,
    KEY_TYPE_WRITE_DISABLED,
    LOGGER,
    SCHEMA_VERSION,
    TITLE,
)

DEFAULT_RADIUS: Final[int] = 2000
LIMIT_RESULTS: Final[int] = 25
SENSOR_FIELDS_NEARBY: Final[list[str]] = ["name", "longitude", "latitude"]

CONF_NEARBY_SENSOR_LIST: Final[str] = "nearby_sensor_list"
# Internal flow-data key for the organization name fetched during initial
# setup so `_async_get_title` can pick it up without re-hitting the API.
_FLOW_KEY_ORG_NAME: Final[str] = "organization_name"

_PASSWORD_CONFIG: Final[TextSelectorConfig] = TextSelectorConfig(
    type=TextSelectorType.PASSWORD
)


class PurpleAirConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for PurpleAir."""

    VERSION = SCHEMA_VERSION

    def __init__(self) -> None:
        """Initialize."""
        self._flow_data: dict[str, Any] = {}
        self._errors: dict[str, Any] = {}

    async def _async_get_title(self) -> str:
        """Get instance title.

        Prefers the PurpleAir organization name (fetched in
        ``_async_fetch_organization_name`` and cached in flow data) so that
        users with multiple API keys see meaningful service names instead
        of ``PurpleAir`` / ``PurpleAir (1)``. Falls back to the numbered
        default whenever the lookup didn't return a usable name.
        """
        org_name: str | None = self._flow_data.get(_FLOW_KEY_ORG_NAME)
        if org_name:
            return org_name
        title: str = TITLE
        # Count every existing entry, not just loaded ones - a disabled or
        # ignored prior entry still occupies the default ``PurpleAir`` title,
        # so the new entry needs a numbered suffix to avoid colliding with it.
        config_list = self.hass.config_entries.async_entries(
            domain=DOMAIN, include_disabled=True, include_ignore=True
        )
        if len(config_list) > 0:
            title = f"{TITLE} ({len(config_list)})"
        return title

    async def _async_fetch_organization_name(self) -> str | None:
        """Best-effort fetch of the account's organization name for the entry title.

        Costs one API call (~1 point) and is only invoked from the initial
        ``async_step_api_key`` path - reauth/reconfigure don't pay this
        cost because they don't change the existing entry title. Any
        failure here returns ``None`` so the caller falls back to the
        default ``PurpleAir (n)`` naming.

        An email address counts as no name, because the entry title becomes
        part of the entity IDs of the organization device.
        """
        api = API(
            self._flow_data[CONF_API_KEY],
            session=aiohttp_client.async_get_clientsession(self.hass),
        )
        try:
            response = await api.organizations.async_get_organization()
        except PurpleAirError as err:
            LOGGER.debug("Skipping organization name lookup: %s", err)
            return None
        except Exception:  # noqa: BLE001 - best-effort lookup; never block the flow.
            LOGGER.exception("Unexpected error fetching organization name")
            return None
        if not response or not response.organization_name:
            return None
        if "@" in response.organization_name:
            return None
        return response.organization_name

    async def _async_validate_api_key(
        self, *, current_entry: ConfigEntry | None = None
    ) -> bool:
        """Validate API key."""
        self._errors = {}

        api = API(
            self._flow_data[CONF_API_KEY],
            session=aiohttp_client.async_get_clientsession(self.hass),
        )
        try:
            keys_response: GetKeysResponse = await api.keys.async_check_api_key()
        except ApiKeyTypeMismatchError:
            self._errors[CONF_API_KEY] = CONF_WRONG_KEY_TYPE
            return False
        except ApiDisabledError:
            self._errors[CONF_API_KEY] = CONF_KEY_DISABLED
            return False
        except InvalidApiKeyError:
            self._errors[CONF_API_KEY] = CONF_INVALID_API_KEY
            return False
        except (
            RequestError,
            InvalidRequestError,
            NotFoundError,
            PurpleAirError,
        ) as err:
            LOGGER.error("PurpleAirError: %s", err)
            self._errors[CONF_BASE] = CONF_UNKNOWN
            return False
        except Exception:  # noqa: BLE001 - surface any unexpected error to the user as a generic form error rather than crashing the flow.
            LOGGER.exception("Unexpected error checking API key")
            self._errors[CONF_BASE] = CONF_UNKNOWN
            return False

        if not keys_response:
            self._errors[CONF_BASE] = CONF_UNKNOWN
            return False

        key_type = keys_response.api_key_type
        if key_type in (KEY_TYPE_READ_DISABLED, KEY_TYPE_WRITE_DISABLED):
            self._errors[CONF_API_KEY] = CONF_KEY_DISABLED
            return False
        if key_type == KEY_TYPE_WRITE:
            self._errors[CONF_API_KEY] = CONF_WRONG_KEY_TYPE
            return False
        if key_type != KEY_TYPE_READ:
            self._errors[CONF_BASE] = CONF_UNKNOWN
            return False

        # Reject a key any other entry holds, as data or as unique ID.
        # Reauth and reconfigure pass their own entry, which may keep its key.
        # Some entries still hold a stale key as their unique ID.
        api_key = str(self._flow_data[CONF_API_KEY])
        for config_entry in self.hass.config_entries.async_entries(DOMAIN):
            if (
                current_entry is not None
                and config_entry.entry_id == current_entry.entry_id
            ):
                continue
            if api_key in (
                str(config_entry.data.get(CONF_API_KEY)),
                config_entry.unique_id,
            ):
                self._errors[CONF_API_KEY] = CONF_ALREADY_CONFIGURED
                return False

        return True

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Get config subentries."""
        return {
            CONF_SENSOR: PurpleAirSubentryFlow,
        }

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> PurpleAirOptionsFlow:
        """Define the config flow to handle options."""
        return PurpleAirOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle user initialization flow."""
        return await self.async_step_api_key(user_input)

    @property
    def api_key_schema(self) -> vol.Schema:
        """API key entry schema."""
        return vol.Schema(
            {
                vol.Required(
                    CONF_API_KEY, default=self._flow_data.get(CONF_API_KEY)
                ): TextSelector(_PASSWORD_CONFIG),
            }
        )

    async def async_step_api_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle API key flow."""
        if user_input is None:
            return self.async_show_form(
                step_id=CONF_API_KEY, data_schema=self.api_key_schema
            )

        self._flow_data[CONF_API_KEY] = str(user_input.get(CONF_API_KEY))
        if not await self._async_validate_api_key():
            return self.async_show_form(
                step_id=CONF_API_KEY,
                data_schema=self.api_key_schema,
                errors=self._errors,
            )

        # Set the API key as the unique ID and abort if already configured
        await self.async_set_unique_id(self._flow_data[CONF_API_KEY])
        self._abort_if_unique_id_configured()

        self._flow_data[
            _FLOW_KEY_ORG_NAME
        ] = await self._async_fetch_organization_name()

        return self.async_create_entry(
            title=await self._async_get_title(),
            data={CONF_API_KEY: self._flow_data[CONF_API_KEY]},
            options={CONF_SHOW_ON_MAP: False},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle configuration by re-auth."""
        return await self.async_step_reauth_confirm()

    # Keep logic in sync with async_step_api_key()
    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the re-auth step."""
        reauth_entry = self._get_reauth_entry()
        if user_input is None:
            self._flow_data[CONF_API_KEY] = reauth_entry.data.get(CONF_API_KEY)
            return self.async_show_form(
                step_id=CONF_REAUTH_CONFIRM,
                data_schema=self.api_key_schema,
            )

        self._flow_data[CONF_API_KEY] = str(user_input[CONF_API_KEY])
        if not await self._async_validate_api_key(current_entry=reauth_entry):
            return self.async_show_form(
                step_id=CONF_REAUTH_CONFIRM,
                data_schema=self.api_key_schema,
                errors=self._errors,
            )

        return await self._async_update_api_key_and_abort(
            reauth_entry, reason=CONF_REAUTH_SUCCESSFUL
        )

    # Keep logic in sync with async_step_api_key()
    async def async_step_reconfigure(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration."""
        reconfigure_entry = self._get_reconfigure_entry()
        if user_input is None:
            self._flow_data[CONF_API_KEY] = reconfigure_entry.data.get(CONF_API_KEY)
            return self.async_show_form(
                step_id=CONF_RECONFIGURE,
                data_schema=self.api_key_schema,
            )

        self._flow_data[CONF_API_KEY] = str(user_input[CONF_API_KEY])
        if not await self._async_validate_api_key(current_entry=reconfigure_entry):
            return self.async_show_form(
                step_id=CONF_RECONFIGURE,
                data_schema=self.api_key_schema,
                errors=self._errors,
            )

        return await self._async_update_api_key_and_abort(
            reconfigure_entry, reason=CONF_RECONFIGURE_SUCCESSFUL
        )

    async def _async_update_api_key_and_abort(
        self, entry: ConfigEntry, reason: str
    ) -> ConfigFlowResult:
        """Store the validated API key as data and unique ID, reload, and abort."""
        # Validation already rejected a key held by any other entry.
        # Setting the unique ID still aborts while a user flow adds the same key.
        # Otherwise that flow would replace this entry when it finishes.
        await self.async_set_unique_id(self._flow_data[CONF_API_KEY])

        # HA 2026.12 drops async_update_reload_and_abort() for entries with a listener.
        # The update listener reloads the entry on any change.
        # Reload here if nothing changed or a failed setup left no listener.
        changed = self.hass.config_entries.async_update_entry(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
            entry,
            data={**entry.data, CONF_API_KEY: self._flow_data[CONF_API_KEY]},
            unique_id=self._flow_data[CONF_API_KEY],
        )
        if not changed or not entry.update_listeners:
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return self.async_abort(reason=reason)


class PurpleAirOptionsFlow(OptionsFlow):
    """Options flow."""

    def __init__(self) -> None:
        """Initialize."""
        self._flow_data: dict[str, Any] = {}

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle user initialization flow."""
        return await self.async_step_settings()

    @property
    def settings_schema(self) -> vol.Schema:
        """Settings schema."""
        return vol.Schema(
            {
                vol.Optional(
                    CONF_SHOW_ON_MAP,
                    default=self.config_entry.options.get(CONF_SHOW_ON_MAP, False),
                ): bool
            }
        )

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle settings flow."""
        if user_input is None:
            return self.async_show_form(
                step_id=CONF_SETTINGS, data_schema=self.settings_schema
            )

        options = deepcopy(dict(self.config_entry.options))
        options[CONF_SHOW_ON_MAP] = user_input.get(CONF_SHOW_ON_MAP, False)

        return self.async_create_entry(data=options)


class PurpleAirSubentryFlow(ConfigSubentryFlow):
    """Handle subentry flow."""

    def __init__(self) -> None:
        """Initialize."""
        self._flow_data: dict[str, Any] = {}
        self._errors: dict[str, Any] = {}

    def _get_title(self, sensor: SensorModel) -> str:
        """Get sensor title."""
        return f"{sensor.name} ({sensor.sensor_index})"

    async def _async_validate_coordinates(self) -> bool:
        """Validate coordinates."""
        self._errors = {}

        api = API(
            self._flow_data[CONF_API_KEY],
            session=aiohttp_client.async_get_clientsession(self.hass),
        )
        try:
            nearby_sensor_list: list[
                NearbySensorResult
            ] = await api.sensors.async_get_nearby_sensors(
                SENSOR_FIELDS_NEARBY,
                self._flow_data[CONF_LATITUDE],
                self._flow_data[CONF_LONGITUDE],
                DistanceConverter.convert(
                    self._flow_data[CONF_RADIUS],
                    UnitOfLength.METERS,
                    UnitOfLength.KILOMETERS,
                ),
                limit_results=LIMIT_RESULTS,
            )
        except InvalidApiKeyError:
            self._errors[CONF_BASE] = CONF_INVALID_API_KEY
            return False
        except (
            RequestError,
            InvalidRequestError,
            NotFoundError,
            PurpleAirError,
        ) as err:
            LOGGER.error("PurpleAirError: %s", err)
            self._errors[CONF_BASE] = CONF_UNKNOWN
            return False
        except Exception:  # noqa: BLE001 - surface any unexpected error to the user as a generic form error rather than crashing the flow.
            LOGGER.exception("Unexpected error validating location")
            self._errors[CONF_BASE] = CONF_UNKNOWN
            return False

        if not nearby_sensor_list:
            self._errors[CONF_LOCATION] = CONF_NO_SENSORS_FOUND
            return False

        self._flow_data[CONF_NEARBY_SENSOR_LIST] = nearby_sensor_list
        return True

    async def _async_validate_sensor(
        self, *, exclude_subentry_id: str | None = None
    ) -> bool:
        """Validate sensor.

        ``exclude_subentry_id`` skips a subentry from the duplicate-index
        check - used by the reconfigure path so a subentry's existing
        sensor index doesn't flag itself as already configured.
        """
        self._errors = {}

        sensor_index: int = self._flow_data[CONF_SENSOR_INDEX]
        index_list: list[int] = [sensor_index]

        read_key: str | None = self._flow_data[CONF_SENSOR_READ_KEY]
        read_key_list: list[str] | None = None
        if read_key is not None and len(read_key) > 0:
            read_key_list = [read_key]

        api = API(
            self._flow_data[CONF_API_KEY],
            session=aiohttp_client.async_get_clientsession(self.hass),
        )
        try:
            sensors_response: GetSensorsResponse = await api.sensors.async_get_sensors(
                BASE_FIELDS,
                sensor_indices=index_list,
                read_keys=read_key_list,
            )
        except InvalidDataReadKeyError:
            self._errors[CONF_SENSOR_READ_KEY] = CONF_INVALID_READ_KEY
            return False
        except InvalidApiKeyError:
            self._errors[CONF_BASE] = CONF_INVALID_API_KEY
            return False
        except (
            RequestError,
            InvalidRequestError,
            NotFoundError,
            PurpleAirError,
        ) as err:
            LOGGER.error("PurpleAirError: %s", err)
            self._errors[CONF_BASE] = CONF_UNKNOWN
            return False
        except Exception:  # noqa: BLE001 - surface any unexpected error to the user as a generic form error rather than crashing the flow.
            LOGGER.exception("Unexpected error validating sensor")
            self._errors[CONF_BASE] = CONF_UNKNOWN
            return False

        if (
            not sensors_response
            or not sensors_response.data
            or sensors_response.data.get(sensor_index) is None
            or sensors_response.data[sensor_index].sensor_index != sensor_index
        ):
            self._errors[CONF_SENSOR_INDEX] = CONF_NO_SENSOR_FOUND
            return False

        # No duplicate sensor indices allowed across all config entries and subentries
        # (including disabled/ignored entries -- otherwise re-enabling a disabled entry
        # could surface a duplicate that this flow let through). exclude_subentry_id
        # skips the subentry being reconfigured so its own existing index doesn't
        # collide with itself.
        if sensor_index in (
            int(subentry.data[CONF_SENSOR_INDEX])
            for config_entry in self.hass.config_entries.async_entries(DOMAIN)
            for subentry in config_entry.subentries.values()
            if subentry.subentry_id != exclude_subentry_id
        ):
            self._errors[CONF_SENSOR_INDEX] = CONF_ALREADY_CONFIGURED
            return False

        self._flow_data[CONF_SENSOR] = sensors_response.data[sensor_index]
        return True

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Handle user initialization flow."""
        self._flow_data[CONF_API_KEY] = self._get_entry().data[CONF_API_KEY]
        return await self.async_step_add_options()

    async def async_step_add_options(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Select how to add sensor."""
        return self.async_show_menu(
            step_id=CONF_ADD_OPTIONS,
            menu_options=[
                CONF_ADD_MAP_LOCATION,
                CONF_ADD_SENSOR_INDEX,
            ],
        )

    @property
    def map_location_schema(self) -> vol.Schema:
        """Map location schema."""
        return self.add_suggested_values_to_schema(
            vol.Schema(
                {
                    vol.Required(
                        CONF_LOCATION,
                    ): LocationSelector(LocationSelectorConfig(radius=True)),
                }
            ),
            {
                CONF_LOCATION: {
                    CONF_LATITUDE: self._flow_data[CONF_LATITUDE],
                    CONF_LONGITUDE: self._flow_data[CONF_LONGITUDE],
                    CONF_RADIUS: self._flow_data[CONF_RADIUS],
                }
            },
        )

    async def async_step_add_map_location(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Search sensors from map."""
        if not self._flow_data.get(CONF_LOCATION):
            self._flow_data[CONF_LATITUDE] = self.hass.config.latitude
            self._flow_data[CONF_LONGITUDE] = self.hass.config.longitude
            self._flow_data[CONF_RADIUS] = float(DEFAULT_RADIUS)

        if user_input is None:
            return self.async_show_form(
                step_id=CONF_ADD_MAP_LOCATION,
                data_schema=self.map_location_schema,
            )

        self._flow_data[CONF_LATITUDE] = float(user_input[CONF_LOCATION][CONF_LATITUDE])
        self._flow_data[CONF_LONGITUDE] = float(
            user_input[CONF_LOCATION][CONF_LONGITUDE]
        )
        self._flow_data[CONF_RADIUS] = float(user_input[CONF_LOCATION][CONF_RADIUS])
        if not await self._async_validate_coordinates():
            return self.async_show_form(
                step_id=CONF_ADD_MAP_LOCATION,
                data_schema=self.map_location_schema,
                errors=self._errors,
            )

        return await self.async_step_select_sensor()

    @property
    def select_sensor_schema(self) -> vol.Schema:
        """Selection list schema."""
        nearby_sensor_list: list[NearbySensorResult] = self._flow_data[
            CONF_NEARBY_SENSOR_LIST
        ]
        return vol.Schema(
            {
                vol.Required(CONF_SENSOR_INDEX): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(
                                value=str(result.sensor.sensor_index),
                                label=self._get_title(result.sensor),
                            )
                            for result in nearby_sensor_list
                        ],
                        mode=SelectSelectorMode.LIST,
                        multiple=False,
                    )
                )
            }
        )

    # Keep in sync with async_step_add_sensor_index()
    async def async_step_select_sensor(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Select sensor from list."""
        if user_input is None:
            return self.async_show_form(
                step_id=CONF_SELECT_SENSOR,
                data_schema=self.select_sensor_schema,
            )

        self._flow_data[CONF_SENSOR_INDEX] = int(user_input[CONF_SENSOR_INDEX])
        self._flow_data[CONF_SENSOR_READ_KEY] = None
        if not await self._async_validate_sensor():
            return self.async_show_form(
                step_id=CONF_SELECT_SENSOR,
                data_schema=self.select_sensor_schema,
                errors=self._errors,
            )

        sensor: SensorModel = self._flow_data[CONF_SENSOR]
        if TYPE_CHECKING:
            assert sensor is not None

        return self.async_create_entry(
            title=self._get_title(sensor),
            data={CONF_SENSOR_INDEX: sensor.sensor_index},
            unique_id=str(sensor.sensor_index),
        )

    @property
    def sensor_index_schema(self) -> vol.Schema:
        """Add sensor index schema."""
        return self.add_suggested_values_to_schema(
            vol.Schema(
                {
                    vol.Required(
                        CONF_SENSOR_INDEX,
                        default=self._flow_data.get(CONF_SENSOR_INDEX),
                    ): cv.positive_int,
                    vol.Optional(CONF_SENSOR_READ_KEY): TextSelector(_PASSWORD_CONFIG),
                }
            ),
            {CONF_SENSOR_READ_KEY: self._flow_data.get(CONF_SENSOR_READ_KEY)},
        )

    # Keep in sync with async_step_select_sensor()
    async def async_step_add_sensor_index(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add sensor by index and read key."""
        if user_input is None:
            return self.async_show_form(
                step_id=CONF_ADD_SENSOR_INDEX,
                data_schema=self.sensor_index_schema,
            )

        self._flow_data[CONF_SENSOR_INDEX] = int(user_input[CONF_SENSOR_INDEX])
        self._flow_data[CONF_SENSOR_READ_KEY] = user_input.get(CONF_SENSOR_READ_KEY)
        if not await self._async_validate_sensor():
            return self.async_show_form(
                step_id=CONF_ADD_SENSOR_INDEX,
                data_schema=self.sensor_index_schema,
                errors=self._errors,
            )

        sensor: SensorModel = self._flow_data[CONF_SENSOR]
        if TYPE_CHECKING:
            assert sensor is not None

        data: dict[str, Any] = {CONF_SENSOR_INDEX: sensor.sensor_index}
        read_key: str | None = self._flow_data[CONF_SENSOR_READ_KEY]
        if read_key is not None and len(read_key) > 0:
            data[CONF_SENSOR_READ_KEY] = read_key

        return self.async_create_entry(
            title=self._get_title(sensor),
            data=data,
            unique_id=str(sensor.sensor_index),
        )

    @property
    def reconfigure_schema(self) -> vol.Schema:
        """Reconfigure schema - Read Key only.

        Index stays fixed because changing it would break the subentry's
        unique_id (str(sensor_index)) and detach existing entity history.
        Users wanting a different sensor must delete and re-add.

        The current key is a suggested value rather than a default, because
        the frontend leaves out a blank field and a default would restore it.
        """
        return self.add_suggested_values_to_schema(
            vol.Schema(
                {vol.Optional(CONF_SENSOR_READ_KEY): TextSelector(_PASSWORD_CONFIG)}
            ),
            {CONF_SENSOR_READ_KEY: self._flow_data.get(CONF_SENSOR_READ_KEY)},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Reconfigure an existing subentry's Read Key.

        Common case: a sensor added without a Read Key needs one for free
        queries on the user's own sensor.
        """
        subentry = self._get_reconfigure_subentry()
        entry = self._get_entry()

        self._flow_data[CONF_API_KEY] = entry.data[CONF_API_KEY]
        self._flow_data[CONF_SENSOR_INDEX] = int(subentry.data[CONF_SENSOR_INDEX])

        if user_input is None:
            self._flow_data[CONF_SENSOR_READ_KEY] = subentry.data.get(
                CONF_SENSOR_READ_KEY
            )
            return self.async_show_form(
                step_id=CONF_RECONFIGURE,
                data_schema=self.reconfigure_schema,
                description_placeholders={
                    CONF_SENSOR_INDEX: str(self._flow_data[CONF_SENSOR_INDEX]),
                },
            )

        self._flow_data[CONF_SENSOR_READ_KEY] = user_input.get(CONF_SENSOR_READ_KEY)
        if not await self._async_validate_sensor(
            exclude_subentry_id=subentry.subentry_id
        ):
            # The frontend hides an error on a field the form lacks, and this form has no index field.
            return self.async_show_form(
                step_id=CONF_RECONFIGURE,
                data_schema=self.reconfigure_schema,
                errors={
                    CONF_BASE if field == CONF_SENSOR_INDEX else field: error
                    for field, error in self._errors.items()
                },
                description_placeholders={
                    CONF_SENSOR_INDEX: str(self._flow_data[CONF_SENSOR_INDEX]),
                },
            )

        # Preserve the existing index; only the Read Key changes.
        data: dict[str, Any] = {CONF_SENSOR_INDEX: self._flow_data[CONF_SENSOR_INDEX]}
        read_key: str | None = self._flow_data[CONF_SENSOR_READ_KEY]
        if read_key is not None and len(read_key) > 0:
            data[CONF_SENSOR_READ_KEY] = read_key

        # The parent entry's update listener reloads it when the subentry
        # changes, and async_update_reload_and_abort() refuses to reload an
        # entry with a listener. Reload explicitly when the listener will
        # not, so the entry reloads exactly once either way: nothing changed,
        # or a failed setup left no listener.
        changed = self.hass.config_entries.async_update_subentry(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
            entry, subentry, data=data
        )
        if not changed or not entry.update_listeners:
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return self.async_abort(reason=CONF_RECONFIGURE_SUCCESSFUL)
