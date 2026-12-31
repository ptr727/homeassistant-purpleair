"""Define tests for the PurpleAir config flow."""

import asyncio
from unittest.mock import AsyncMock, Mock, patch

from ptr727_aiopurpleair.errors import (
    ApiDisabledError,
    ApiKeyTypeMismatchError,
    InvalidApiKeyError,
    InvalidDataReadKeyError,
    InvalidRequestError,
    PurpleAirError,
)
from ptr727_aiopurpleair.models.keys import GetKeysResponse
from ptr727_aiopurpleair.models.organizations import GetOrganizationResponse
import pytest

from custom_components.ptr727_purpleair.const import (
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
    TITLE,
)
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState, ConfigSubentry
from homeassistant.const import (
    CONF_API_KEY,
    CONF_BASE,
    CONF_LATITUDE,
    CONF_LOCATION,
    CONF_LONGITUDE,
    CONF_RADIUS,
    CONF_SHOW_ON_MAP,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .const import (
    CONF_DATA,
    CONF_ERRORS,
    CONF_FLOW_ID,
    CONF_NEXT_STEP_ID,
    CONF_OPTIONS,
    CONF_REASON,
    CONF_SOURCE,
    CONF_SOURCE_USER,
    CONF_STEP_ID,
    CONF_TITLE,
    CONF_TYPE,
    TEST_API_KEY,
    TEST_LATITUDE,
    TEST_LONGITUDE,
    TEST_NEW_API_KEY,
    TEST_RADIUS,
    TEST_SENSOR_INDEX1,
    TEST_SENSOR_READ_KEY,
)
from .helpers import MockConfigEntry, async_configure, start_subentry_reconfigure


async def test_user_init(
    hass: HomeAssistant, mock_aiopurpleair: Mock, api: Mock
) -> None:
    """Test user initialization flow."""
    # User init
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_API_KEY

    # API key
    result = await async_configure(
        hass.config_entries.flow,
        result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    assert result.get(CONF_DATA) == {
        CONF_API_KEY: TEST_API_KEY,
    }
    assert result.get(CONF_OPTIONS) == {
        CONF_SHOW_ON_MAP: False,
    }
    # Title comes from the PurpleAir organization name (mocked as "Test Org").
    assert result.get(CONF_TITLE) == "Test Org"

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1

    # Add second entry
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_API_KEY

    # Different API key for second entry
    result = await async_configure(
        hass.config_entries.flow,
        result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_NEW_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    assert result.get(CONF_DATA) == {
        CONF_API_KEY: TEST_NEW_API_KEY,
    }
    # Org-name fixture returns "Test Org" for both keys; HA allows duplicate
    # entry titles, so a second key tied to the same account stays "Test Org".
    assert result.get(CONF_TITLE) == "Test Org"

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 2


async def test_reconfigure(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test reconfigure."""
    # Reconfigure
    result = await config_entry.start_reconfigure_flow(hass)
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_RECONFIGURE

    # Bad API key
    with patch.object(
        api.keys, "async_check_api_key", AsyncMock(side_effect=InvalidApiKeyError)
    ):
        result = await async_configure(
            hass.config_entries.flow,
            result[CONF_FLOW_ID],
            user_input={CONF_API_KEY: TEST_NEW_API_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == {CONF_API_KEY: CONF_INVALID_API_KEY}

    # API key
    with patch.object(
        hass.config_entries, "async_reload", AsyncMock(return_value=True)
    ) as mock_reload:
        result = await async_configure(
            hass.config_entries.flow,
            result[CONF_FLOW_ID],
            user_input={CONF_API_KEY: TEST_NEW_API_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.ABORT
    assert result.get(CONF_REASON) == CONF_RECONFIGURE_SUCCESSFUL

    assert config_entry.data[CONF_API_KEY] == TEST_NEW_API_KEY
    assert config_entry.unique_id == TEST_NEW_API_KEY
    # The update listener reloads the changed entry, exactly once.
    mock_reload.assert_awaited_once_with(config_entry.entry_id)
    assert "should use it for scheduling a reload" not in caplog.text

    result = await config_entry.start_reauth_flow(hass)
    await hass.async_block_till_done()
    with patch.object(
        hass.config_entries, "async_reload", AsyncMock(return_value=True)
    ):
        result = await async_configure(
            hass.config_entries.flow,
            result[CONF_FLOW_ID],
            user_input={CONF_API_KEY: TEST_NEW_API_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.ABORT
    assert result.get(CONF_REASON) == CONF_REAUTH_SUCCESSFUL

    # The old key is free again, so it can be added as a new entry.
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    result = await async_configure(
        hass.config_entries.flow,
        result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY


async def test_keys_are_masked(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
) -> None:
    """Every form that asks for a key uses a password field."""
    flow = hass.config_entries.flow
    subentries = hass.config_entries.subentries
    add_sensor = await subentries.async_init(
        (config_entry.entry_id, CONF_SENSOR), context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    forms = {
        "user": await flow.async_init(DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}),
        "reauth": await config_entry.start_reauth_flow(hass),
        "reconfigure": await config_entry.start_reconfigure_flow(hass),
        "add sensor": await async_configure(
            subentries,
            add_sensor[CONF_FLOW_ID],
            user_input={CONF_NEXT_STEP_ID: CONF_ADD_SENSOR_INDEX},
        ),
        "reconfigure sensor": await config_entry.start_subentry_reconfigure_flow(
            hass, config_subentry.subentry_id
        ),
    }

    key_fields: dict[str, list[tuple[str, str]]] = {}
    for name, form in forms.items():
        data_schema = form.get("data_schema")
        assert data_schema is not None
        key_fields[name] = [
            (str(field), selector.config["type"])
            for field, selector in data_schema.schema.items()
            if field in (CONF_API_KEY, CONF_SENSOR_READ_KEY)
        ]
    assert key_fields == {
        "user": [(CONF_API_KEY, "password")],
        "reauth": [(CONF_API_KEY, "password")],
        "reconfigure": [(CONF_API_KEY, "password")],
        "add sensor": [(CONF_SENSOR_READ_KEY, "password")],
        "reconfigure sensor": [(CONF_SENSOR_READ_KEY, "password")],
    }


async def test_reconfigure_same_key(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Reconfigure accepts the entry's own current key and reloads once."""
    result = await config_entry.start_reconfigure_flow(hass)
    await hass.async_block_till_done()
    with patch.object(
        hass.config_entries, "async_reload", AsyncMock(return_value=True)
    ) as mock_reload:
        result = await async_configure(
            hass.config_entries.flow,
            result[CONF_FLOW_ID],
            user_input={CONF_API_KEY: TEST_API_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.ABORT
    assert result.get(CONF_REASON) == CONF_RECONFIGURE_SUCCESSFUL
    assert config_entry.data[CONF_API_KEY] == TEST_API_KEY
    assert config_entry.unique_id == TEST_API_KEY
    mock_reload.assert_awaited_once_with(config_entry.entry_id)


async def test_reconfigure_repairs_stale_unique_id(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Reconfigure with the current key moves a stale unique ID onto it.

    An entry reconfigured by an earlier version kept its old key as its
    unique ID while its data holds the new one.
    """
    hass.config_entries.async_update_entry(  # pyright: ignore[reportUnknownMemberType]  # homeassistant's Undefined sentinel reads as Unknown from an installed package
        config_entry, data={**config_entry.data, CONF_API_KEY: TEST_NEW_API_KEY}
    )
    assert config_entry.unique_id == TEST_API_KEY

    result = await config_entry.start_reconfigure_flow(hass)
    await hass.async_block_till_done()
    with patch.object(
        hass.config_entries, "async_reload", AsyncMock(return_value=True)
    ) as mock_reload:
        result = await async_configure(
            hass.config_entries.flow,
            result[CONF_FLOW_ID],
            user_input={CONF_API_KEY: TEST_NEW_API_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.ABORT
    assert result.get(CONF_REASON) == CONF_RECONFIGURE_SUCCESSFUL
    assert config_entry.unique_id == TEST_NEW_API_KEY
    mock_reload.assert_awaited_once_with(config_entry.entry_id)


async def test_reconfigure_aborts_while_user_flow_in_progress(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
    get_organization_response: GetOrganizationResponse,
) -> None:
    """Reconfigure to a key a user flow is still adding aborts.

    Otherwise the user flow finishes with the unique ID the reconfigured
    entry now holds, and HA replaces that entry, subentries included.
    """
    lookup_started = asyncio.Event()
    release_lookup = asyncio.Event()

    async def held_org_lookup() -> GetOrganizationResponse:
        lookup_started.set()
        await release_lookup.wait()
        return get_organization_response

    with patch.object(
        api.organizations,
        "async_get_organization",
        AsyncMock(side_effect=held_org_lookup),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
        )
        user_flow = hass.async_create_task(
            async_configure(
                hass.config_entries.flow,
                result[CONF_FLOW_ID],
                user_input={CONF_API_KEY: TEST_NEW_API_KEY},
            )
        )
        # Bounded so a user flow that misses the lookup fails rather than hangs.
        async with asyncio.timeout(5):
            await lookup_started.wait()

        result = await config_entry.start_reconfigure_flow(hass)
        result = await async_configure(
            hass.config_entries.flow,
            result[CONF_FLOW_ID],
            user_input={CONF_API_KEY: TEST_NEW_API_KEY},
        )
        assert result.get(CONF_TYPE) is FlowResultType.ABORT
        assert result.get(CONF_REASON) == "already_in_progress"
        assert config_entry.unique_id == TEST_API_KEY

        release_lookup.set()
        result = await user_flow
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    assert config_entry.entry_id in {
        entry.entry_id for entry in hass.config_entries.async_entries(DOMAIN)
    }
    assert len(config_entry.subentries) == 1


@pytest.mark.parametrize(
    ("other_data_key", "other_unique_id"),
    [
        (TEST_NEW_API_KEY, TEST_NEW_API_KEY),
        # A stale unique ID left by an earlier reconfigure still claims the key.
        ("other_api_key", TEST_NEW_API_KEY),
    ],
)
async def test_reconfigure_rejects_key_of_other_entry(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
    other_data_key: str,
    other_unique_id: str,
) -> None:
    """Reconfigure rejects a key another entry holds as data or unique ID."""
    MockConfigEntry(
        domain=DOMAIN,
        unique_id=other_unique_id,
        data={CONF_API_KEY: other_data_key},
        version=config_entry.version,
    ).add_to_hass(hass)

    result = await config_entry.start_reconfigure_flow(hass)
    await hass.async_block_till_done()
    result = await async_configure(
        hass.config_entries.flow,
        result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_NEW_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == {CONF_API_KEY: CONF_ALREADY_CONFIGURED}
    assert config_entry.data[CONF_API_KEY] == TEST_API_KEY
    assert config_entry.unique_id == TEST_API_KEY


async def test_reconfigure_after_failed_setup_reloads(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Reconfigure reloads an entry whose failed setup left no listener."""
    with patch.object(
        api.sensors, "async_get_sensors", AsyncMock(side_effect=InvalidApiKeyError)
    ):
        assert not await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert not config_entry.update_listeners

    result = await config_entry.start_reconfigure_flow(hass)
    await hass.async_block_till_done()
    with patch.object(
        hass.config_entries, "async_reload", AsyncMock(return_value=True)
    ) as mock_reload:
        result = await async_configure(
            hass.config_entries.flow,
            result[CONF_FLOW_ID],
            user_input={CONF_API_KEY: TEST_NEW_API_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.ABORT
    assert result.get(CONF_REASON) == CONF_RECONFIGURE_SUCCESSFUL
    assert config_entry.data[CONF_API_KEY] == TEST_NEW_API_KEY
    mock_reload.assert_awaited_once_with(config_entry.entry_id)


async def test_reauth(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Reauth shows an error for a rejected key and accepts the current key again."""
    result = await config_entry.start_reauth_flow(hass)
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_REAUTH_CONFIRM

    # Bad API key - surfaces as a form error, not an abort.
    with patch.object(
        api.keys, "async_check_api_key", AsyncMock(side_effect=InvalidApiKeyError)
    ):
        result = await async_configure(
            hass.config_entries.flow,
            result[CONF_FLOW_ID],
            user_input={CONF_API_KEY: TEST_API_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == {CONF_API_KEY: CONF_INVALID_API_KEY}

    # Same key re-validated - reauth succeeds. The entry data is unchanged,
    # so the update listener does not fire and the flow reloads explicitly.
    with patch.object(
        hass.config_entries, "async_reload", AsyncMock(return_value=True)
    ) as mock_reload:
        result = await async_configure(
            hass.config_entries.flow,
            result[CONF_FLOW_ID],
            user_input={CONF_API_KEY: TEST_API_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.ABORT
    assert result.get(CONF_REASON) == CONF_REAUTH_SUCCESSFUL
    assert config_entry.data[CONF_API_KEY] == TEST_API_KEY
    mock_reload.assert_awaited_once_with(config_entry.entry_id)
    assert "should use it for scheduling a reload" not in caplog.text


async def test_user_init_falls_back_when_org_lookup_fails(
    hass: HomeAssistant, mock_aiopurpleair: Mock, api: Mock
) -> None:
    """When the org lookup fails the entry title falls back to PurpleAir (n)."""
    api.organizations.async_get_organization = AsyncMock(
        side_effect=PurpleAirError("temporary failure")
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    result = await async_configure(
        hass.config_entries.flow,
        result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    assert result.get(CONF_TITLE) == TITLE


async def test_user_init_falls_back_when_org_lookup_raises_unexpected(
    hass: HomeAssistant, mock_aiopurpleair: Mock, api: Mock
) -> None:
    """A generic Exception in the org lookup falls back to the default title.

    Covers the broad-Exception branch in `_async_fetch_organization_name` -
    we never want a malformed response or a non-PurpleAirError network
    failure to abort the whole config flow.
    """
    api.organizations.async_get_organization = AsyncMock(
        side_effect=RuntimeError("unexpected")
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    result = await async_configure(
        hass.config_entries.flow,
        result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    assert result.get(CONF_TITLE) == TITLE


@pytest.mark.parametrize("organization_name", ["", "user@example.com"])
async def test_user_init_falls_back_when_org_name_unusable(
    hass: HomeAssistant,
    mock_aiopurpleair: Mock,
    api: Mock,
    get_organization_response: GetOrganizationResponse,
    organization_name: str,
) -> None:
    """A blank name or an email address falls back to the default title.

    A blank value would otherwise become an empty entry title, and an email
    address would become part of the entity IDs of the organization device.
    """
    api.organizations.async_get_organization = AsyncMock(
        return_value=get_organization_response.model_copy(
            update={"organization_name": organization_name}
        )
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    result = await async_configure(
        hass.config_entries.flow,
        result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    assert result.get(CONF_TITLE) == TITLE


async def test_user_init_numbered_fallback_when_org_lookup_fails_with_existing_entry(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Second-key add with an existing entry and failed org lookup -> "PurpleAir (1)".

    Ensures the `len(config_list) > 0` numbered-suffix branch in
    `_async_get_title` is reachable: an existing entry is already loaded
    (via setup_config_entry), the new add's org fetch fails, and the title
    must include the count suffix.
    """
    api.organizations.async_get_organization = AsyncMock(
        side_effect=PurpleAirError("temporary failure")
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    result = await async_configure(
        hass.config_entries.flow,
        result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_NEW_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    assert result.get(CONF_TITLE) == f"{TITLE} (1)"


@pytest.mark.parametrize(
    ("exc", "expected_error_key"),
    [
        (ApiKeyTypeMismatchError, CONF_WRONG_KEY_TYPE),
        (ApiDisabledError, CONF_KEY_DISABLED),
    ],
)
async def test_user_init_typed_check_key_errors(
    hass: HomeAssistant,
    mock_aiopurpleair: Mock,
    api: Mock,
    exc: type[Exception],
    expected_error_key: str,
) -> None:
    """`async_check_api_key` raising a typed error must surface a targeted form error.

    Distinct from `test_user_init_rejects_bad_key_type` (which exercises the
    post-check `api_key_type` switch on a 200 OK response) - this test pins
    the except-clause branches in `_async_validate_api_key` for the cases
    where the call itself fails with a typed exception.
    """
    api.keys.async_check_api_key = AsyncMock(side_effect=exc)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    result = await async_configure(
        hass.config_entries.flow,
        result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == {CONF_API_KEY: expected_error_key}


@pytest.mark.parametrize(
    ("key_type", "expected_error_key"),
    [
        ("WRITE", CONF_WRONG_KEY_TYPE),
        ("READ_DISABLED", CONF_KEY_DISABLED),
        ("WRITE_DISABLED", CONF_KEY_DISABLED),
        ("UNKNOWN", CONF_UNKNOWN),
    ],
)
async def test_user_init_rejects_bad_key_type(
    hass: HomeAssistant,
    mock_aiopurpleair: Mock,
    api: Mock,
    key_type: str,
    expected_error_key: str,
) -> None:
    """A non-READ api_key_type must be rejected with a targeted error."""
    api.keys.async_check_api_key = AsyncMock(
        return_value=GetKeysResponse.model_validate(
            {
                "api_version": "V1.0.11-0.0.41",
                "time_stamp": 1668985817,
                "api_key_type": key_type,
            }
        )
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    result = await async_configure(
        hass.config_entries.flow,
        result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    if expected_error_key == CONF_UNKNOWN:
        assert result.get(CONF_ERRORS) == {CONF_BASE: CONF_UNKNOWN}
    else:
        assert result.get(CONF_ERRORS) == {CONF_API_KEY: expected_error_key}


async def test_subentry_invalid_read_key(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Wrong read_key must surface a targeted error on the read-key field."""
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, CONF_SENSOR), context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={CONF_NEXT_STEP_ID: CONF_ADD_SENSOR_INDEX},
    )
    with patch.object(
        api.sensors,
        "async_get_sensors",
        AsyncMock(side_effect=InvalidDataReadKeyError("wrong read key")),
    ):
        result = await async_configure(
            hass.config_entries.subentries,
            result[CONF_FLOW_ID],
            user_input={
                CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1,
                CONF_SENSOR_READ_KEY: "wrong",
            },
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == {CONF_SENSOR_READ_KEY: CONF_INVALID_READ_KEY}


async def test_reauth_accepts_new_key(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """A new key replaces a revoked one in the reauth flow Home Assistant starts."""
    with patch.object(
        api.sensors, "async_get_sensors", AsyncMock(side_effect=InvalidApiKeyError)
    ):
        assert not await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
    (flow,) = config_entry.async_get_active_flows(hass, {SOURCE_REAUTH})

    result = await async_configure(
        hass.config_entries.flow,
        flow[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_NEW_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.ABORT
    assert result.get(CONF_REASON) == CONF_REAUTH_SUCCESSFUL

    assert config_entry.data[CONF_API_KEY] == TEST_NEW_API_KEY
    assert config_entry.unique_id == TEST_NEW_API_KEY
    assert config_entry.state is ConfigEntryState.LOADED
    assert hass.config_entries.async_entries(DOMAIN) == [config_entry]
    assert list(config_entry.subentries) == [config_subentry.subentry_id]


async def test_reauth_rejects_key_of_other_entry(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Reauth rejects a key another entry holds and keeps the current one."""
    MockConfigEntry(
        domain=DOMAIN,
        unique_id=TEST_NEW_API_KEY,
        data={CONF_API_KEY: TEST_NEW_API_KEY},
        version=config_entry.version,
    ).add_to_hass(hass)

    result = await config_entry.start_reauth_flow(hass)
    await hass.async_block_till_done()
    result = await async_configure(
        hass.config_entries.flow,
        result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_NEW_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == {CONF_API_KEY: CONF_ALREADY_CONFIGURED}
    assert config_entry.data[CONF_API_KEY] == TEST_API_KEY
    assert config_entry.unique_id == TEST_API_KEY


async def test_duplicate_api_key(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Test duplicate API key flow."""
    # User init
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_API_KEY

    # API key
    result = await async_configure(
        hass.config_entries.flow,
        result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_API_KEY},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == {CONF_API_KEY: CONF_ALREADY_CONFIGURED}

    hass.config_entries.flow.async_abort(result[CONF_FLOW_ID])
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("check_api_key_mock", "check_api_key_errors"),
    [
        (AsyncMock(side_effect=Exception), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=PurpleAirError), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=InvalidRequestError), {CONF_BASE: CONF_UNKNOWN}),
        (
            AsyncMock(side_effect=InvalidApiKeyError),
            {CONF_API_KEY: CONF_INVALID_API_KEY},
        ),
        (AsyncMock(return_value=None), {CONF_BASE: CONF_UNKNOWN}),
    ],
)
async def test_user_init_errors(
    hass: HomeAssistant,
    mock_aiopurpleair: Mock,
    api: Mock,
    check_api_key_mock: AsyncMock,
    check_api_key_errors: dict[str, str],
) -> None:
    """Test user initialization flow."""
    # User init
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_API_KEY

    # API key
    with patch.object(api.keys, "async_check_api_key", check_api_key_mock):
        result = await async_configure(
            hass.config_entries.flow,
            result[CONF_FLOW_ID],
            user_input={CONF_API_KEY: TEST_API_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == check_api_key_errors

    hass.config_entries.flow.async_abort(result[CONF_FLOW_ID])
    await hass.async_block_till_done()


async def test_options_settings(
    hass: HomeAssistant, config_entry: MockConfigEntry, setup_config_entry: None
) -> None:
    """Test options setting flow."""
    # Options init
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_SETTINGS

    # Settings
    result = await async_configure(
        hass.config_entries.options,
        result[CONF_FLOW_ID],
        user_input={CONF_SHOW_ON_MAP: True},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    assert result.get(CONF_DATA) == {
        CONF_SHOW_ON_MAP: True,
    }


async def test_create_from_map(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Test creating subentry from map."""
    # User init
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, CONF_SENSOR), context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.MENU
    assert result.get(CONF_STEP_ID) == CONF_ADD_OPTIONS

    # Add by map
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={CONF_NEXT_STEP_ID: CONF_ADD_MAP_LOCATION},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_ADD_MAP_LOCATION

    # Map location
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={
            CONF_LOCATION: {
                CONF_LATITUDE: TEST_LATITUDE,
                CONF_LONGITUDE: TEST_LONGITUDE,
                CONF_RADIUS: TEST_RADIUS,
            }
        },
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_SELECT_SENSOR

    # Select and create
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={
            CONF_SENSOR_INDEX: str(TEST_SENSOR_INDEX1),
        },
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    assert result.get(CONF_DATA) == {CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1}


async def test_create_from_index(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Test creating subentry from index and read key."""
    # User init
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, CONF_SENSOR), context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.MENU
    assert result.get(CONF_STEP_ID) == CONF_ADD_OPTIONS

    # Add by index
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={CONF_NEXT_STEP_ID: CONF_ADD_SENSOR_INDEX},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_ADD_SENSOR_INDEX

    # Enter index and create
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={
            CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1,
            CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY,
        },
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    assert result.get(CONF_DATA) == {
        CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1,
        CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY,
    }


async def test_add_sensor_index_drops_rejected_read_key(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Blanking a rejected Read Key adds the sensor without one."""
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, CONF_SENSOR), context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={CONF_NEXT_STEP_ID: CONF_ADD_SENSOR_INDEX},
    )
    with patch.object(
        api.sensors,
        "async_get_sensors",
        AsyncMock(side_effect=InvalidDataReadKeyError),
    ):
        result = await async_configure(
            hass.config_entries.subentries,
            result[CONF_FLOW_ID],
            user_input={
                CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1,
                CONF_SENSOR_READ_KEY: "wrong-key",
            },
        )
    assert result.get(CONF_ERRORS) == {CONF_SENSOR_READ_KEY: CONF_INVALID_READ_KEY}

    # The frontend leaves a blank field out.
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    assert result.get(CONF_DATA) == {CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1}


async def test_duplicate_sensor(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Test creating subentry from index and read key."""
    # User init
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, CONF_SENSOR), context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.MENU
    assert result.get(CONF_STEP_ID) == CONF_ADD_OPTIONS

    # Add by index
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={CONF_NEXT_STEP_ID: CONF_ADD_SENSOR_INDEX},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_ADD_SENSOR_INDEX

    # Enter index and create
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={
            CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1,
            CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY,
        },
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == {CONF_SENSOR_INDEX: CONF_ALREADY_CONFIGURED}

    hass.config_entries.subentries.async_abort(result[CONF_FLOW_ID])
    await hass.async_block_till_done()


async def test_duplicate_sensor_across_entries(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """A sensor configured in one entry can't be re-added under a different API key.

    The sensor_index is the natural key across the integration, not per-entry.
    Re-adding the same physical sensor under a second API key would produce
    two device-registry entries pointing at the same upstream resource and
    duplicated entity history.
    """
    # Spin up a second config entry with a different API key.
    second_result = await hass.config_entries.flow.async_init(
        DOMAIN, context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    second_result = await async_configure(
        hass.config_entries.flow,
        second_result[CONF_FLOW_ID],
        user_input={CONF_API_KEY: TEST_NEW_API_KEY},
    )
    await hass.async_block_till_done()
    assert second_result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    second_entry = next(
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.unique_id == TEST_NEW_API_KEY
    )

    # Try to add the FIRST entry's sensor index to the SECOND entry.
    result = await hass.config_entries.subentries.async_init(
        (second_entry.entry_id, CONF_SENSOR), context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={CONF_NEXT_STEP_ID: CONF_ADD_SENSOR_INDEX},
    )
    await hass.async_block_till_done()
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={
            CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1,
            CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY,
        },
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == {CONF_SENSOR_INDEX: CONF_ALREADY_CONFIGURED}

    hass.config_entries.subentries.async_abort(result[CONF_FLOW_ID])
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("get_nearby_sensors_mock", "get_nearby_sensors_errors"),
    [
        (AsyncMock(side_effect=Exception), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=PurpleAirError), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=InvalidRequestError), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=InvalidApiKeyError), {CONF_BASE: CONF_INVALID_API_KEY}),
        (AsyncMock(return_value=[]), {CONF_LOCATION: CONF_NO_SENSORS_FOUND}),
        (AsyncMock(return_value=None), {CONF_LOCATION: CONF_NO_SENSORS_FOUND}),
    ],
)
async def test_create_from_map_errors(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
    get_nearby_sensors_mock: AsyncMock,
    get_nearby_sensors_errors: dict[str, str],
) -> None:
    """Test creating subentry from map with errors."""
    # User init
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, CONF_SENSOR), context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.MENU
    assert result.get(CONF_STEP_ID) == CONF_ADD_OPTIONS

    # Add by map
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={CONF_NEXT_STEP_ID: CONF_ADD_MAP_LOCATION},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_ADD_MAP_LOCATION

    # Map location
    with patch.object(api.sensors, "async_get_nearby_sensors", get_nearby_sensors_mock):
        result = await async_configure(
            hass.config_entries.subentries,
            result[CONF_FLOW_ID],
            user_input={
                CONF_LOCATION: {
                    CONF_LATITUDE: TEST_LATITUDE,
                    CONF_LONGITUDE: TEST_LONGITUDE,
                    CONF_RADIUS: TEST_RADIUS,
                }
            },
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == get_nearby_sensors_errors

    hass.config_entries.subentries.async_abort(result[CONF_FLOW_ID])
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("get_sensors_mock", "get_sensors_errors"),
    [
        (AsyncMock(side_effect=Exception), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=PurpleAirError), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=InvalidRequestError), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=InvalidApiKeyError), {CONF_BASE: CONF_INVALID_API_KEY}),
        (AsyncMock(return_value=[]), {CONF_SENSOR_INDEX: CONF_NO_SENSOR_FOUND}),
        (AsyncMock(return_value=None), {CONF_SENSOR_INDEX: CONF_NO_SENSOR_FOUND}),
    ],
)
async def test_create_from_map_select_errors(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
    get_sensors_mock: AsyncMock,
    get_sensors_errors: dict[str, str],
) -> None:
    """Test creating subentry from map with select errors."""
    # User init
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, CONF_SENSOR), context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.MENU
    assert result.get(CONF_STEP_ID) == CONF_ADD_OPTIONS

    # Add by map
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={CONF_NEXT_STEP_ID: CONF_ADD_MAP_LOCATION},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_ADD_MAP_LOCATION

    # Map location
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={
            CONF_LOCATION: {
                CONF_LATITUDE: TEST_LATITUDE,
                CONF_LONGITUDE: TEST_LONGITUDE,
                CONF_RADIUS: TEST_RADIUS,
            }
        },
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_SELECT_SENSOR

    # Select and create
    with patch.object(api.sensors, "async_get_sensors", get_sensors_mock):
        result = await async_configure(
            hass.config_entries.subentries,
            result[CONF_FLOW_ID],
            user_input={
                CONF_SENSOR_INDEX: str(TEST_SENSOR_INDEX1),
            },
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == get_sensors_errors

    hass.config_entries.subentries.async_abort(result[CONF_FLOW_ID])
    await hass.async_block_till_done()


async def test_add_second_subentry(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Adding a second sensor to an existing entry works."""
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, CONF_SENSOR), context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={CONF_NEXT_STEP_ID: CONF_ADD_SENSOR_INDEX},
    )
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={
            CONF_SENSOR_INDEX: 567890,
            CONF_SENSOR_READ_KEY: "",
        },
    )
    await hass.async_block_till_done()

    assert result.get(CONF_TYPE) is FlowResultType.CREATE_ENTRY
    assert len(config_entry.subentries) == 2


async def test_read_key_is_forwarded_to_coordinator(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """A sensor added with a read_key must cause the coordinator to send it."""
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, CONF_SENSOR), context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={CONF_NEXT_STEP_ID: CONF_ADD_SENSOR_INDEX},
    )
    await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={
            CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1,
            CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY,
        },
    )
    await hass.async_block_till_done()

    # After the subentry is added, the next scheduled refresh carries the read_key.
    api.sensors.async_get_sensors.reset_mock()
    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    call = api.sensors.async_get_sensors.await_args
    assert call.kwargs["sensor_indices"] == [TEST_SENSOR_INDEX1]
    assert call.kwargs["read_keys"] == [TEST_SENSOR_READ_KEY]


@pytest.mark.parametrize(
    ("get_sensors_mock", "get_sensors_errors"),
    [
        (AsyncMock(side_effect=Exception), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=PurpleAirError), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=InvalidRequestError), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=InvalidApiKeyError), {CONF_BASE: CONF_INVALID_API_KEY}),
        (AsyncMock(return_value=[]), {CONF_SENSOR_INDEX: CONF_NO_SENSOR_FOUND}),
        (AsyncMock(return_value=None), {CONF_SENSOR_INDEX: CONF_NO_SENSOR_FOUND}),
    ],
)
async def test_create_from_index_errors(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
    get_sensors_mock: AsyncMock,
    get_sensors_errors: dict[str, str],
) -> None:
    """Test creating subentry from index and read key with errors."""
    # User init
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, CONF_SENSOR), context={CONF_SOURCE: CONF_SOURCE_USER}
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.MENU
    assert result.get(CONF_STEP_ID) == CONF_ADD_OPTIONS

    # Add by index
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input={CONF_NEXT_STEP_ID: CONF_ADD_SENSOR_INDEX},
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_ADD_SENSOR_INDEX

    # Enter index and create
    with patch.object(api.sensors, "async_get_sensors", get_sensors_mock):
        result = await async_configure(
            hass.config_entries.subentries,
            result[CONF_FLOW_ID],
            user_input={
                CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1,
                CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY,
            },
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == get_sensors_errors

    hass.config_entries.subentries.async_abort(result[CONF_FLOW_ID])
    await hass.async_block_till_done()


async def test_reconfigure_subentry_add_read_key(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Test reconfiguring a subentry to add a Read Key.

    The default config_subentry fixture has no Read Key set. The reconfigure
    flow should accept a new Read Key and persist it without affecting
    the sensor index, unique_id, or other entity registry data.
    """
    assert config_subentry.data[CONF_SENSOR_READ_KEY] is None

    result = await start_subentry_reconfigure(
        hass, config_entry, config_subentry.subentry_id
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_RECONFIGURE

    with patch.object(
        hass.config_entries, "async_reload", AsyncMock(return_value=True)
    ) as mock_reload:
        result = await async_configure(
            hass.config_entries.subentries,
            result[CONF_FLOW_ID],
            user_input={CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.ABORT
    assert result.get(CONF_REASON) == CONF_RECONFIGURE_SUCCESSFUL

    # Sensor index unchanged; new Read Key persisted; unique_id stable.
    updated = config_entry.subentries[config_subentry.subentry_id]
    assert updated.data[CONF_SENSOR_INDEX] == TEST_SENSOR_INDEX1
    assert updated.data[CONF_SENSOR_READ_KEY] == TEST_SENSOR_READ_KEY
    assert updated.unique_id == str(TEST_SENSOR_INDEX1)
    # The update listener reloads the parent once, with no second reload.
    mock_reload.assert_awaited_once_with(config_entry.entry_id)


async def test_reconfigure_subentry_after_failed_setup_reloads(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Subentry reconfigure reloads a parent whose setup failed."""
    with patch.object(
        api.sensors, "async_get_sensors", AsyncMock(side_effect=InvalidApiKeyError)
    ):
        assert not await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
    assert not config_entry.update_listeners

    result = await start_subentry_reconfigure(
        hass, config_entry, config_subentry.subentry_id
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    with patch.object(
        hass.config_entries, "async_reload", AsyncMock(return_value=True)
    ) as mock_reload:
        result = await async_configure(
            hass.config_entries.subentries,
            result[CONF_FLOW_ID],
            user_input={CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.ABORT
    assert result.get(CONF_REASON) == CONF_RECONFIGURE_SUCCESSFUL
    mock_reload.assert_awaited_once_with(config_entry.entry_id)


@pytest.mark.parametrize(
    "config_subentry_data",
    [
        {
            CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1,
            CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY,
        }
    ],
)
async def test_reconfigure_subentry_unchanged_reloads(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Resubmitting an unchanged subentry still reloads the parent once."""
    result = await start_subentry_reconfigure(
        hass, config_entry, config_subentry.subentry_id
    )
    await hass.async_block_till_done()

    with patch.object(
        hass.config_entries, "async_reload", AsyncMock(return_value=True)
    ) as mock_reload:
        result = await async_configure(
            hass.config_entries.subentries,
            result[CONF_FLOW_ID],
            user_input={CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.ABORT
    assert result.get(CONF_REASON) == CONF_RECONFIGURE_SUCCESSFUL

    assert config_entry.subentries[config_subentry.subentry_id].data == {
        CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1,
        CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY,
    }
    mock_reload.assert_awaited_once_with(config_entry.entry_id)


@pytest.mark.parametrize(
    "config_subentry_data",
    [
        {
            CONF_SENSOR_INDEX: TEST_SENSOR_INDEX1,
            CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY,
        }
    ],
)
@pytest.mark.parametrize("blank_input", [{}, {CONF_SENSOR_READ_KEY: ""}])
async def test_reconfigure_subentry_clear_read_key(
    blank_input: dict[str, str],
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Test that a blank Read Key clears it from subentry data.

    The frontend leaves a blank field out, and an API client can send "".
    """
    assert config_subentry.data[CONF_SENSOR_READ_KEY] == TEST_SENSOR_READ_KEY

    result = await start_subentry_reconfigure(
        hass, config_entry, config_subentry.subentry_id
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_RECONFIGURE

    # The form offers the current key, and the user wipes it.
    data_schema = result.get("data_schema")
    assert data_schema is not None
    (read_key_field,) = data_schema.schema
    assert read_key_field.description == {"suggested_value": TEST_SENSOR_READ_KEY}
    result = await async_configure(
        hass.config_entries.subentries,
        result[CONF_FLOW_ID],
        user_input=blank_input,
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.ABORT
    assert result.get(CONF_REASON) == CONF_RECONFIGURE_SUCCESSFUL

    updated = config_entry.subentries[config_subentry.subentry_id]
    assert CONF_SENSOR_READ_KEY not in updated.data


async def test_reconfigure_subentry_invalid_read_key(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
) -> None:
    """Test that an invalid Read Key surfaces as a per-field error."""
    result = await start_subentry_reconfigure(
        hass, config_entry, config_subentry.subentry_id
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_RECONFIGURE

    with patch.object(
        api.sensors,
        "async_get_sensors",
        AsyncMock(side_effect=InvalidDataReadKeyError),
    ):
        result = await async_configure(
            hass.config_entries.subentries,
            result[CONF_FLOW_ID],
            user_input={CONF_SENSOR_READ_KEY: "wrong-key"},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == {CONF_SENSOR_READ_KEY: CONF_INVALID_READ_KEY}

    hass.config_entries.subentries.async_abort(result[CONF_FLOW_ID])
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("get_sensors_mock", "get_sensors_errors"),
    [
        (AsyncMock(side_effect=Exception), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=PurpleAirError), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=InvalidRequestError), {CONF_BASE: CONF_UNKNOWN}),
        (AsyncMock(side_effect=InvalidApiKeyError), {CONF_BASE: CONF_INVALID_API_KEY}),
        (AsyncMock(return_value=None), {CONF_BASE: CONF_NO_SENSOR_FOUND}),
    ],
)
async def test_reconfigure_subentry_api_errors(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    config_subentry: ConfigSubentry,
    setup_config_entry: None,
    mock_aiopurpleair: Mock,
    api: Mock,
    get_sensors_mock: AsyncMock,
    get_sensors_errors: dict[str, str],
) -> None:
    """Test that API-side validation errors surface on the reconfigure form."""
    result = await start_subentry_reconfigure(
        hass, config_entry, config_subentry.subentry_id
    )
    await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_STEP_ID) == CONF_RECONFIGURE

    with patch.object(api.sensors, "async_get_sensors", get_sensors_mock):
        result = await async_configure(
            hass.config_entries.subentries,
            result[CONF_FLOW_ID],
            user_input={CONF_SENSOR_READ_KEY: TEST_SENSOR_READ_KEY},
        )
        await hass.async_block_till_done()
    assert result.get(CONF_TYPE) is FlowResultType.FORM
    assert result.get(CONF_ERRORS) == get_sensors_errors

    hass.config_entries.subentries.async_abort(result[CONF_FLOW_ID])
    await hass.async_block_till_done()
