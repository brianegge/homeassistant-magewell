"""Tests for the Magewell sensor platform."""

import base64
import copy
from unittest.mock import AsyncMock

from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.magewell.api import MagewellApiError
from custom_components.magewell.const import DOMAIN
from custom_components.magewell.sensor import _get_ndi_source_name, _get_resolution, _parse_edid

from .conftest import MOCK_EDID, MOCK_HOST, MOCK_SUMMARY_INFO, MOCK_SUMMARY_INFO_FW12, setup_integration


async def test_sensors_created(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Test that all four sensors are created."""
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get("sensor.magewelltest_status")
    assert state is not None
    assert state.state == "ok"
    assert state.attributes["device_name"] == "MagewellTest"
    assert state.attributes["firmware"] == "1.3.456"
    assert state.attributes["uptime"] == 86400

    state = hass.states.get("sensor.magewelltest_ndi_source")
    assert state is not None
    assert state.state == "Camera 1"
    assert state.attributes["connected"] is True
    assert state.attributes["video_resolution"] == "1920x1080@60fps"
    assert state.attributes["ip_addr"] == "192.168.1.50"


async def test_device_info(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Test all entities share one device keyed on the config entry ID."""
    await setup_integration(hass, mock_config_entry)

    dev_reg = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(dev_reg, mock_config_entry.entry_id)
    assert len(devices) == 1
    device = devices[0]
    assert device.identifiers == {(DOMAIN, mock_config_entry.entry_id)}
    assert device.name == "MagewellTest"
    assert device.manufacturer == "Magewell"
    assert device.model == "Pro Convert"
    assert device.sw_version == "1.3.456"
    assert device.serial_number == "ABC123"
    assert device.configuration_url == f"http://{MOCK_HOST}"

    ent_reg = er.async_get(hass)
    entities = er.async_entries_for_config_entry(ent_reg, mock_config_entry.entry_id)
    # 5 sensors, 2 binary sensors, 8 selects, 7 switches and 2 buttons on an NDI to HDMI unit
    assert len(entities) == 24
    assert {entity.device_id for entity in entities} == {device.id}


async def test_disabled_by_default_sensors(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Test that CPU usage and core temperature sensors are disabled by default."""
    await setup_integration(hass, mock_config_entry)

    ent_reg = er.async_get(hass)

    cpu_entry = ent_reg.async_get("sensor.magewelltest_cpu_usage")
    assert cpu_entry is not None
    assert cpu_entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION

    temp_entry = ent_reg.async_get("sensor.magewelltest_core_temperature")
    assert temp_entry is not None
    assert temp_entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION

    # Disabled entities should not have state
    assert hass.states.get("sensor.magewelltest_cpu_usage") is None
    assert hass.states.get("sensor.magewelltest_core_temperature") is None


async def test_sensor_unavailable_when_coordinator_data_none(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Test sensors return None/empty when coordinator data is None."""
    await setup_integration(hass, mock_config_entry)

    coordinator = mock_config_entry.runtime_data.coordinator

    # Force coordinator data to None by making the update fail
    mock_magewell_client_init.get_summary_info.side_effect = MagewellApiError("offline")
    await coordinator.async_refresh()

    state = hass.states.get("sensor.magewelltest_status")
    assert state is not None
    assert state.state == "unavailable"

    state = hass.states.get("sensor.magewelltest_ndi_source")
    assert state is not None
    assert state.state == "unavailable"


async def test_status_sensor_error_state(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Test status sensor shows error when status is non-zero."""
    error_summary = {**MOCK_SUMMARY_INFO, "status": 1}
    mock_magewell_client_init.get_summary_info.return_value = error_summary

    await setup_integration(hass, mock_config_entry)

    state = hass.states.get("sensor.magewelltest_status")
    assert state is not None
    assert state.state == "error"


def test_get_ndi_source_name_from_url() -> None:
    """Test NDI source name extraction from URL."""
    summary = {
        "ndi": {
            "name": "MAGEWELL (Fallback)",
            "url": "ndi://10.0.0.1:5961?name=My%20Camera",
        }
    }
    assert _get_ndi_source_name(summary) == "My Camera"


def test_get_ndi_source_name_fallback_to_name() -> None:
    """Test NDI source name falls back to ndi.name when no URL param."""
    summary = {
        "ndi": {
            "name": "MAGEWELL (Test)",
            "url": "ndi://10.0.0.1:5961",
        }
    }
    assert _get_ndi_source_name(summary) == "MAGEWELL (Test)"


def test_get_ndi_source_name_empty_summary() -> None:
    """Test NDI source name with empty summary."""
    assert _get_ndi_source_name({}) == "unknown"


def test_get_resolution() -> None:
    """Test resolution string building."""
    summary = {
        "ndi": {
            "video-width": 1920,
            "video-height": 1080,
            "video-field-rate": 60,
        }
    }
    assert _get_resolution(summary) == "1920x1080@60fps"


def test_get_resolution_no_video() -> None:
    """Test resolution returns empty string when no video info."""
    assert _get_resolution({}) == ""
    assert _get_resolution({"ndi": {}}) == ""


async def test_device_info_firmware_keys(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Serial, firmware and model come from the keys real firmware reports."""
    mock_magewell_client_init.get_summary_info.return_value = MOCK_SUMMARY_INFO_FW12
    await setup_integration(hass, mock_config_entry)

    device = dr.async_entries_for_config_entry(dr.async_get(hass), mock_config_entry.entry_id)[0]
    assert device.name == "Pro Convert"
    assert device.model == "NDI to HDMI"
    assert device.sw_version == "1.2.213"
    assert device.hw_version == "B"
    assert device.serial_number == "B410250812869"
    assert hass.states.get("sensor.pro_convert_status").attributes["firmware"] == "1.2.213"


async def test_device_info_missing_fields(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """With neither key present the defaults apply."""
    mock_magewell_client_init.get_summary_info.return_value = {"status": 0, "device": {"name": "Bare"}, "ndi": {}}
    await setup_integration(hass, mock_config_entry)

    device = dr.async_entries_for_config_entry(dr.async_get(hass), mock_config_entry.entry_id)[0]
    assert device.model == "Pro Convert"
    assert device.sw_version is None
    assert device.hw_version is None
    assert device.serial_number is None


def test_parse_edid() -> None:
    """The monitor name, PNP manufacturer and product code are read from the EDID."""
    assert _parse_edid(MOCK_EDID) == {"name": "TOSHIBA-TV", "manufacturer": "TSB", "product_code": 518}


def test_parse_edid_invalid() -> None:
    """Missing, non-base64, short or headerless data is not an EDID."""
    assert _parse_edid(None) is None
    assert _parse_edid("") is None
    assert _parse_edid("not base64!") is None
    assert _parse_edid(base64.b64encode(b"\x00" * 10).decode()) is None
    assert _parse_edid(base64.b64encode(b"\x01" * 128).decode()) is None


def test_parse_edid_without_name() -> None:
    """An EDID without a 0xFC descriptor has no name but keeps the vendor."""
    edid = bytearray(base64.b64decode(MOCK_EDID))
    for offset in (54, 72, 90, 108):
        if edid[offset + 3] == 0xFC:
            edid[offset + 3] = 0xFE
    parsed = _parse_edid(base64.b64encode(bytes(edid)).decode())
    assert parsed["name"] is None
    assert parsed["manufacturer"] == "TSB"


def test_parse_edid_bad_manufacturer() -> None:
    """A manufacturer ID outside A-Z is left blank."""
    edid = bytearray(base64.b64decode(MOCK_EDID))
    edid[8:10] = b"\x00\x00"
    assert _parse_edid(base64.b64encode(bytes(edid)).decode())["manufacturer"] == ""


async def test_display_name_sensor(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """The display name sensor shows the EDID monitor name (diagnostic)."""
    mock_magewell_client_init.get_summary_info.return_value = MOCK_SUMMARY_INFO_FW12
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get("sensor.pro_convert_display_name")
    assert state.state == "TOSHIBA-TV"
    assert state.attributes["manufacturer"] == "TSB"
    assert state.attributes["product_code"] == 518
    entry = er.async_get(hass).async_get("sensor.pro_convert_display_name")
    assert entry.entity_category is EntityCategory.DIAGNOSTIC


async def test_display_name_no_display(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """With no display attached a stale EDID is ignored."""
    summary = copy.deepcopy(MOCK_SUMMARY_INFO_FW12)
    summary["device"]["output-state"] = "disconnected"
    mock_magewell_client_init.get_summary_info.return_value = summary
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get("sensor.pro_convert_display_name")
    assert state.state == "unknown"
    assert "manufacturer" not in state.attributes


async def test_display_name_no_edid(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """A unit that returns no EDID data (NDI to AIO, no HDMI display) is unknown."""
    mock_magewell_client_init.get_output_edid.return_value = None
    await setup_integration(hass, mock_config_entry)

    assert hass.states.get("sensor.magewelltest_display_name").state == "unknown"
