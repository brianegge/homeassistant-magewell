"""Tests for the Magewell binary sensor platform."""

import copy
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.magewell.api import MagewellApiError

from .conftest import MOCK_SUMMARY_INFO_FW12, setup_integration


async def test_ndi_connected_sensor(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Test NDI connected binary sensor shows on when connected."""
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get("binary_sensor.magewelltest_ndi_connected")
    assert state is not None
    assert state.state == "on"
    assert state.attributes["ndi_source"] == "Camera 1"
    assert state.attributes["video_resolution"] == "1920x1080@60fps"


async def test_ndi_disconnected_sensor(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Test NDI connected binary sensor shows off when disconnected."""
    mock_magewell_client_init.get_summary_info.return_value = {
        "status": 0,
        "device": {
            "name": "MagewellTest",
            "product": "Pro Convert",
            "firmware-version": "1.3.456",
            "serial-number": "ABC123",
            "cpu-usage": 10.0,
            "core-temp": 40.0,
            "up-time": 100,
        },
        "ndi": {
            "name": "",
            "url": "",
            "connected": False,
            "ip-addr": "",
        },
    }

    await setup_integration(hass, mock_config_entry)

    state = hass.states.get("binary_sensor.magewelltest_ndi_connected")
    assert state is not None
    assert state.state == "off"


async def test_ndi_connected_sensor_unavailable(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Test binary sensor returns None when coordinator data is None."""
    await setup_integration(hass, mock_config_entry)

    coordinator = mock_config_entry.runtime_data.coordinator

    # Force coordinator data to None by making the update fail
    mock_magewell_client_init.get_summary_info.side_effect = MagewellApiError("offline")
    await coordinator.async_refresh()

    state = hass.states.get("binary_sensor.magewelltest_ndi_connected")
    assert state is not None
    assert state.state == "unavailable"


DISPLAY = "binary_sensor.pro_convert_display_connected"


def _summary_with_output_state(state: str | None) -> dict:
    """Return the firmware 1.2 summary with the given output-state."""
    summary = copy.deepcopy(MOCK_SUMMARY_INFO_FW12)
    if state is None:
        del summary["device"]["output-state"]
    else:
        summary["device"]["output-state"] = state
    return summary


@pytest.mark.parametrize(
    ("output_state", "expected"),
    [("connected", "on"), ("disconnected", "off"), ("unconnected", "off")],
)
async def test_display_connected_sensor(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
    output_state: str,
    expected: str,
) -> None:
    """Display connected follows device.output-state."""
    mock_magewell_client_init.get_summary_info.return_value = _summary_with_output_state(output_state)
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get(DISPLAY)
    assert state.state == expected
    assert state.attributes["device_class"] == BinarySensorDeviceClass.CONNECTIVITY
    assert er.async_get(hass).async_get(DISPLAY).entity_category is EntityCategory.DIAGNOSTIC


async def test_display_connected_state_missing(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """A model with has-output-state but no output-state in a poll is unknown."""
    mock_magewell_client_init.get_summary_info.return_value = _summary_with_output_state(None)
    await setup_integration(hass, mock_config_entry)

    assert hass.states.get(DISPLAY).state == "unknown"


async def test_display_connected_not_created(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Without has-output-state or output-state there is no display sensor."""
    mock_magewell_client_init.get_caps.return_value = {"status": 0, "has-output": True}
    await setup_integration(hass, mock_config_entry)

    assert hass.states.get("binary_sensor.magewelltest_display_connected") is None
