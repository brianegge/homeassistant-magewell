"""Tests for the coordinator's output-side polling."""

from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.magewell.api import MagewellApiError, MagewellUnsupportedMethodError

from .conftest import MOCK_EDID, MOCK_VIDEO_CONFIG, MOCK_VIDEO_FORMAT, MOCK_VIDEO_MODE, setup_integration


async def test_output_data_polled(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """The coordinator stores the output settings next to the summary."""
    await setup_integration(hass, mock_config_entry)

    data = mock_config_entry.runtime_data.coordinator.data
    assert data["caps"]["has-output"] is True
    assert data["hdmi_output"] is True
    assert data["video_mode"] == MOCK_VIDEO_MODE
    assert len(data["video_modes"]) == 7
    assert data["video_format"] == MOCK_VIDEO_FORMAT
    assert data["video_config"] == MOCK_VIDEO_CONFIG
    assert data["output_edid"] == MOCK_EDID


async def test_caps_read_once(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """get-caps is static, so later polls do not ask again."""
    await setup_integration(hass, mock_config_entry)
    coordinator = mock_config_entry.runtime_data.coordinator

    await coordinator.async_refresh()

    mock_magewell_client_init.get_caps.assert_awaited_once()
    assert mock_magewell_client_init.get_video_config.await_count == 2


async def test_unsupported_methods_skipped(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Methods the firmware lacks become None and are not asked for again (NDI to AIO, 1.1.634)."""
    unsupported = MagewellUnsupportedMethodError("Unknown method")
    mock_magewell_client_init.get_hdmi_output.side_effect = unsupported
    mock_magewell_client_init.get_video_format.side_effect = unsupported
    await setup_integration(hass, mock_config_entry)
    coordinator = mock_config_entry.runtime_data.coordinator

    await coordinator.async_refresh()

    assert coordinator.data["hdmi_output"] is None
    assert coordinator.data["video_format"] is None
    assert coordinator.data["video_config"] == MOCK_VIDEO_CONFIG
    mock_magewell_client_init.get_hdmi_output.assert_awaited_once()
    mock_magewell_client_init.get_video_format.assert_awaited_once()
    assert hass.states.get("switch.magewelltest_hdmi_output") is None
    assert hass.states.get("select.magewelltest_color_format") is None
    assert hass.states.get("select.magewelltest_quantization_range") is None
    assert hass.states.get("switch.magewelltest_source_name_overlay") is not None


async def test_no_output(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """A model whose caps report no output gets no output entities."""
    mock_magewell_client_init.get_caps.return_value = {"status": 0, "has-output": False}
    await setup_integration(hass, mock_config_entry)

    data = mock_config_entry.runtime_data.coordinator.data
    assert "video_config" not in data
    mock_magewell_client_init.get_video_config.assert_not_awaited()
    assert hass.states.get("select.magewelltest_output_resolution") is None
    assert hass.states.get("switch.magewelltest_source_name_overlay") is None
    assert hass.states.get("button.magewelltest_reset_video_settings") is None
    assert hass.states.get("sensor.magewelltest_display_name") is None
    # Reboot does not depend on the output.
    assert hass.states.get("button.magewelltest_restart") is not None


async def test_caps_unsupported_assumes_output(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Firmware without get-caps is treated as having an output."""
    mock_magewell_client_init.get_caps.side_effect = MagewellUnsupportedMethodError("Unknown method")
    await setup_integration(hass, mock_config_entry)

    data = mock_config_entry.runtime_data.coordinator.data
    assert data["caps"] == {}
    assert data["video_config"] == MOCK_VIDEO_CONFIG
    assert data["output_edid"] == MOCK_EDID


async def test_no_output_edid(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """has-output-edid false skips the EDID and its sensor."""
    mock_magewell_client_init.get_caps.return_value = {"status": 0, "has-output": True, "has-output-edid": False}
    await setup_integration(hass, mock_config_entry)

    assert "output_edid" not in mock_config_entry.runtime_data.coordinator.data
    mock_magewell_client_init.get_output_edid.assert_not_awaited()
    assert hass.states.get("sensor.magewelltest_display_name") is None


async def test_output_error_fails_update(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Any other error on an output method fails the poll like a summary error."""
    mock_magewell_client_init.get_video_config.side_effect = MagewellApiError("timeout")
    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
