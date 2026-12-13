"""Tests for the Magewell config flow."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import SOURCE_DHCP, SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.magewell.api import MagewellApiError, MagewellAuthError
from custom_components.magewell.const import CONF_SCAN_INTERVAL, DOMAIN

from .conftest import MOCK_MAC, MOCK_USER_INPUT

DISCOVERED_IP = "192.168.3.15"
DHCP_DISCOVERY = DhcpServiceInfo(
    ip=DISCOVERED_IP,
    hostname="a421201104055",
    macaddress="d0c857804b50",
)


async def test_full_user_flow(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test a successful config flow from start to finish."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_HOST: "192.168.1.100",
            CONF_USERNAME: "Admin",
            CONF_PASSWORD: "secret",
            CONF_SCAN_INTERVAL: 30,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Magewell (192.168.1.100)"
    assert result["data"] == {
        CONF_HOST: "192.168.1.100",
        CONF_USERNAME: "Admin",
        CONF_PASSWORD: "secret",
        CONF_SCAN_INTERVAL: 30,
    }
    assert result["result"].unique_id == MOCK_MAC

    mock_magewell_client.login.assert_awaited_once()
    mock_magewell_client.get_summary_info.assert_awaited_once()
    mock_magewell_client.close.assert_awaited_once()


@pytest.mark.parametrize(
    ("side_effect", "expected_error"),
    [
        (MagewellAuthError("bad creds"), "invalid_auth"),
        (MagewellApiError("timeout"), "cannot_connect"),
        (Exception("unexpected"), "cannot_connect"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
    side_effect: Exception,
    expected_error: str,
) -> None:
    """Test error handling during config flow."""
    mock_magewell_client.login.side_effect = side_effect

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_HOST: "192.168.1.100",
            CONF_USERNAME: "Admin",
            CONF_PASSWORD: "wrong",
            CONF_SCAN_INTERVAL: 30,
        },
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": expected_error}
    mock_magewell_client.close.assert_awaited_once()


async def test_user_flow_recovery_after_error(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test recovery after initial error."""
    mock_magewell_client.login.side_effect = MagewellAuthError("bad")

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_HOST: "192.168.1.100",
            CONF_USERNAME: "Admin",
            CONF_PASSWORD: "wrong",
            CONF_SCAN_INTERVAL: 30,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}

    mock_magewell_client.login.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_HOST: "192.168.1.100",
            CONF_USERNAME: "Admin",
            CONF_PASSWORD: "correct",
            CONF_SCAN_INTERVAL: 30,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_already_configured(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
    mock_config_entry,
) -> None:
    """Test abort when device is already configured."""
    mock_config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_HOST: "192.168.1.100",
            CONF_USERNAME: "Admin",
            CONF_PASSWORD: "secret",
            CONF_SCAN_INTERVAL: 30,
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_user_flow_summary_info_fails(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test error when login succeeds but get_summary_info fails."""
    mock_magewell_client.get_summary_info.side_effect = Exception("device error")

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_HOST: "192.168.1.100",
            CONF_USERNAME: "Admin",
            CONF_PASSWORD: "secret",
            CONF_SCAN_INTERVAL: 30,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    mock_magewell_client.close.assert_awaited_once()


async def test_reauth_flow_success(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
    mock_config_entry,
) -> None:
    """Test successful reauthentication flow."""
    mock_config_entry.add_to_hass(hass)

    result = await mock_config_entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_USERNAME: "Admin",
            CONF_PASSWORD: "new_password",
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data[CONF_PASSWORD] == "new_password"


async def test_reauth_flow_invalid_auth(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
    mock_config_entry,
) -> None:
    """Test reauth flow with invalid credentials."""
    mock_config_entry.add_to_hass(hass)
    mock_magewell_client.login.side_effect = MagewellAuthError("bad")

    result = await mock_config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_USERNAME: "Admin",
            CONF_PASSWORD: "wrong",
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "invalid_auth"}


async def test_reconfigure_flow_success(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
    mock_config_entry,
) -> None:
    """Test successful reconfiguration flow."""
    mock_config_entry.add_to_hass(hass)

    result = await mock_config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_HOST: "192.168.1.200",
            CONF_USERNAME: "Admin",
            CONF_PASSWORD: "new_secret",
            CONF_SCAN_INTERVAL: 60,
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_config_entry.data[CONF_HOST] == "192.168.1.200"
    assert mock_config_entry.data[CONF_PASSWORD] == "new_secret"
    assert mock_config_entry.data[CONF_SCAN_INTERVAL] == 60


async def test_reauth_flow_cannot_connect(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
    mock_config_entry,
) -> None:
    """Test reauth flow with connection error."""
    mock_config_entry.add_to_hass(hass)
    mock_magewell_client.login.side_effect = Exception("timeout")

    result = await mock_config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_USERNAME: "Admin",
            CONF_PASSWORD: "secret",
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "cannot_connect"}


async def test_reconfigure_flow_cannot_connect(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
    mock_config_entry,
) -> None:
    """Test reconfigure flow with connection error."""
    mock_config_entry.add_to_hass(hass)
    mock_magewell_client.login.side_effect = Exception("timeout")

    result = await mock_config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_HOST: "192.168.1.200",
            CONF_USERNAME: "Admin",
            CONF_PASSWORD: "secret",
            CONF_SCAN_INTERVAL: 30,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    assert result["errors"] == {"base": "cannot_connect"}


async def test_reconfigure_flow_auth_error(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
    mock_config_entry,
) -> None:
    """Test reconfigure flow with invalid credentials."""
    mock_config_entry.add_to_hass(hass)
    mock_magewell_client.login.side_effect = MagewellAuthError("bad")

    result = await mock_config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_HOST: "192.168.1.200",
            CONF_USERNAME: "Admin",
            CONF_PASSWORD: "wrong",
            CONF_SCAN_INTERVAL: 30,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_unique_id_falls_back_to_host(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test the host is the unique ID when the device reports no MAC."""
    mock_magewell_client.get_summary_info.return_value = {"status": 0, "device": {}}

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=MOCK_USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "192.168.1.100"


async def test_user_flow_already_configured_by_mac(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test abort when the same device is added again under another host."""
    MockConfigEntry(
        domain=DOMAIN,
        unique_id=MOCK_MAC,
        data={**MOCK_USER_INPUT, CONF_HOST: "magewell.jesselee"},
    ).add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=MOCK_USER_INPUT)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_dhcp_flow_success(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test a discovered device is set up after entering credentials."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=DHCP_DISCOVERY)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    assert result["description_placeholders"] == {
        "name": "a421201104055",
        "model": "Pro Convert",
        "host": DISCOVERED_IP,
    }
    flows = hass.config_entries.flow.async_progress()
    assert flows[0]["context"]["title_placeholders"] == {"name": "a421201104055", "model": "Pro Convert"}
    mock_magewell_client.login.assert_not_awaited()

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_USERNAME: "Admin", CONF_PASSWORD: "secret"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"Magewell ({DISCOVERED_IP})"
    assert result["data"] == {
        CONF_HOST: DISCOVERED_IP,
        CONF_USERNAME: "Admin",
        CONF_PASSWORD: "secret",
        CONF_SCAN_INTERVAL: 30,
    }
    assert result["result"].unique_id == MOCK_MAC
    mock_magewell_client.close.assert_awaited_once()


@pytest.mark.parametrize(
    ("side_effect", "expected_error"),
    [
        (MagewellAuthError("bad creds"), "invalid_auth"),
        (MagewellApiError("timeout"), "cannot_connect"),
    ],
)
async def test_dhcp_flow_errors_then_recovers(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
    side_effect: Exception,
    expected_error: str,
) -> None:
    """Test credential errors re-show the confirm form, then succeed."""
    mock_magewell_client.login.side_effect = side_effect

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=DHCP_DISCOVERY)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_USERNAME: "Admin", CONF_PASSWORD: "wrong"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    assert result["errors"] == {"base": expected_error}

    mock_magewell_client.login.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_USERNAME: "Admin", CONF_PASSWORD: "secret"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_dhcp_flow_already_configured_by_mac(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test a MAC-keyed entry configured by hostname aborts and keeps its host."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=MOCK_MAC,
        data={**MOCK_USER_INPUT, CONF_HOST: "magewell.jesselee"},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=DHCP_DISCOVERY)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == "magewell.jesselee"
    mock_magewell_client.login.assert_not_awaited()


async def test_dhcp_flow_updates_ip_host(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test a MAC-keyed entry configured by IP follows a DHCP address change."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=MOCK_MAC,
        data={**MOCK_USER_INPUT, CONF_HOST: "192.168.3.99"},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=DHCP_DISCOVERY)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == DISCOVERED_IP


async def test_dhcp_flow_legacy_entry_by_hostname(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test a host-keyed entry whose hostname resolves to the IP is matched and re-keyed."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="magewell.jesselee",
        data={**MOCK_USER_INPUT, CONF_HOST: "magewell.jesselee"},
    )
    entry.add_to_hass(hass)

    with patch(
        "custom_components.magewell.config_flow.async_resolve_host",
        return_value={DISCOVERED_IP},
    ) as mock_resolve:
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=DHCP_DISCOVERY)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    mock_resolve.assert_awaited_once_with(hass, "magewell.jesselee")
    assert entry.unique_id == MOCK_MAC
    assert entry.data[CONF_HOST] == "magewell.jesselee"
    mock_magewell_client.login.assert_not_awaited()


async def test_dhcp_flow_legacy_entry_by_ip(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test a host-keyed entry configured with the discovered IP is matched without DNS."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DISCOVERED_IP,
        data={**MOCK_USER_INPUT, CONF_HOST: DISCOVERED_IP},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=DHCP_DISCOVERY)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.unique_id == MOCK_MAC


async def test_dhcp_flow_legacy_entry_other_device(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test a host-keyed entry for a different device does not block discovery."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="magewell-stage.jesselee",
        data={**MOCK_USER_INPUT, CONF_HOST: "magewell-stage.jesselee"},
    )
    entry.add_to_hass(hass)
    # An already re-keyed entry for another device is not resolved at all.
    MockConfigEntry(
        domain=DOMAIN,
        unique_id="d0:c8:57:82:fc:ed",
        data={**MOCK_USER_INPUT, CONF_HOST: "192.168.3.20"},
    ).add_to_hass(hass)

    with patch(
        "custom_components.magewell.config_flow.async_resolve_host",
        return_value={"192.168.3.18"},
    ) as mock_resolve:
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=DHCP_DISCOVERY)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    assert entry.unique_id == "magewell-stage.jesselee"
    mock_resolve.assert_awaited_once_with(hass, "magewell-stage.jesselee")


async def test_dhcp_flow_legacy_entry_unresolvable(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test a host that no longer resolves does not block discovery."""
    MockConfigEntry(
        domain=DOMAIN,
        unique_id="gone.jesselee",
        data={**MOCK_USER_INPUT, CONF_HOST: "gone.jesselee"},
    ).add_to_hass(hass)

    with patch.object(hass.loop, "getaddrinfo", side_effect=OSError("NXDOMAIN")):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=DHCP_DISCOVERY)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"


async def test_resolve_host(hass: HomeAssistant) -> None:
    """Test host resolution returns IP literals as-is and collects resolved addresses."""
    from custom_components.magewell.config_flow import async_resolve_host

    assert await async_resolve_host(hass, "192.168.3.15") == {"192.168.3.15"}
    with patch.object(
        hass.loop,
        "getaddrinfo",
        return_value=[(2, 1, 6, "", ("192.168.3.15", 0)), (2, 1, 6, "", ("192.168.3.15", 0))],
    ):
        assert await async_resolve_host(hass, "magewell.jesselee") == {"192.168.3.15"}


async def test_dhcp_flow_already_in_progress(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_magewell_client: AsyncMock,
) -> None:
    """Test a second discovery of the same device aborts while the first is open."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=DHCP_DISCOVERY)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=DHCP_DISCOVERY)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_in_progress"
