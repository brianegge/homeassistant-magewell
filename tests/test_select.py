"""Tests for the Magewell select platform."""

from unittest.mock import AsyncMock

import pytest
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er

from custom_components.magewell.api import MagewellApiError, MagewellUnsupportedMethodError
from custom_components.magewell.select import _mode_labels

from .conftest import ASPECT_4_3, ASPECT_16_9, _mode, setup_integration


async def test_select_entity_options(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Test select entity lists discovered NDI sources."""
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get("select.magewelltest_ndi_source_select")
    assert state is not None
    assert state.attributes["options"] == ["Camera 1", "Camera 2", "Camera 3"]
    assert state.state == "Camera 1"


async def test_select_option(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Test selecting an NDI source calls set_channel."""
    await setup_integration(hass, mock_config_entry)

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.magewelltest_ndi_source_select", "option": "Camera 2"},
        blocking=True,
    )

    mock_magewell_client_init.set_channel.assert_awaited_once_with("Camera 2")


async def test_select_option_api_error(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Test select raises HomeAssistantError on API failure."""
    await setup_integration(hass, mock_config_entry)

    mock_magewell_client_init.set_channel.side_effect = MagewellApiError("fail")

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": "select.magewelltest_ndi_source_select", "option": "Camera 2"},
            blocking=True,
        )

    mock_magewell_client_init.set_channel.assert_awaited_once_with("Camera 2")


RESOLUTION = "select.magewelltest_output_resolution"
COLOR_FORMAT = "select.magewelltest_color_format"
QUANT_RANGE = "select.magewelltest_quantization_range"


async def _select(hass: HomeAssistant, entity_id: str, option: str) -> None:
    """Call select.select_option."""
    await hass.services.async_call("select", "select_option", {"entity_id": entity_id, "option": option}, blocking=True)


def test_mode_labels() -> None:
    """Modes get readable labels; aspect ratio is added only where it disambiguates."""
    modes = [
        _mode(1920, 1080, 6000, ASPECT_16_9),
        _mode(1920, 1080, 5999, ASPECT_16_9),
        _mode(1920, 1080, 5994, ASPECT_16_9, interlaced=True),
        _mode(1920, 1080, 2398, ASPECT_16_9),
        _mode(1366, 768, 5995, 1.77864587),
        _mode(720, 480, 5994, ASPECT_4_3),
        _mode(720, 480, 5994, ASPECT_16_9),
        _mode(720, 480, 5994, 1.5),
        _mode(720, 480, 6000, 2.1),
        _mode(720, 480, 6000, 2.2),
    ]
    assert list(_mode_labels(modes)) == [
        "1920x1080p60",
        "1920x1080p59.99",
        "1920x1080i59.94",
        "1920x1080p23.98",
        "1366x768p59.95",
        "720x480p59.94 (4:3)",
        "720x480p59.94 (16:9)",
        "720x480p59.94 (3:2)",
        "720x480p60 (2.10:1)",
        "720x480p60 (2.20:1)",
    ]


async def test_output_resolution_select(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """The resolution select lists the supported modes and shows the active one."""
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get(RESOLUTION)
    assert state.state == "720x480p59.94 (16:9)"
    assert state.attributes["options"] == [
        "1920x1080p60",
        "1920x1080p59.94",
        "1920x1080i59.94",
        "1280x720p60",
        "720x480p59.94 (3:2)",
        "720x480p59.94 (4:3)",
        "720x480p59.94 (16:9)",
    ]
    assert state.attributes["preferred_mode"] == "1920x1080p60"
    assert er.async_get(hass).async_get(RESOLUTION).entity_category is EntityCategory.CONFIG


async def test_output_resolution_select_option(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Selecting a mode sends all of its fields, including the aspect ratio."""
    await setup_integration(hass, mock_config_entry)
    mock_config_entry.runtime_data.coordinator.async_request_refresh = AsyncMock()

    await _select(hass, RESOLUTION, "720x480p59.94 (4:3)")

    mock_magewell_client_init.set_video_mode.assert_awaited_once_with(
        width=720, height=480, field_rate=5994, interlaced=False, aspect_ratio=ASPECT_4_3
    )
    assert hass.states.get(RESOLUTION).state == "720x480p59.94 (4:3)"


async def test_output_resolution_current_not_listed(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """An active mode missing from the list is added so the state stays valid."""
    mock_magewell_client_init.get_video_mode.side_effect = None
    mock_magewell_client_init.get_video_mode.return_value = {
        "width": 640,
        "height": 480,
        "interlaced": False,
        "field-rate": 6000,
        "aspect-ratio": ASPECT_4_3,
    }
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get(RESOLUTION)
    assert state.state == "640x480p60"
    assert state.attributes["options"][-1] == "640x480p60"


async def test_output_resolution_falls_back_to_curr_mode(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Without get-video-mode the curr-mode flag marks the active mode."""
    mock_magewell_client_init.get_video_mode.side_effect = MagewellUnsupportedMethodError("Unknown method")
    await setup_integration(hass, mock_config_entry)

    assert hass.states.get(RESOLUTION).state == "720x480p59.94 (16:9)"


async def test_output_resolution_unknown_option(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """An option that vanished (display swapped) raises a validation error."""
    await setup_integration(hass, mock_config_entry)
    entity = hass.data["entity_components"]["select"].get_entity(RESOLUTION)

    with pytest.raises(ServiceValidationError):
        await entity.async_select_option("4096x2160p60")
    mock_magewell_client_init.set_video_mode.assert_not_awaited()


async def test_output_resolution_api_error(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """A failed mode change raises HomeAssistantError and keeps the old mode."""
    await setup_integration(hass, mock_config_entry)
    mock_magewell_client_init.set_video_mode.side_effect = MagewellApiError("status 7")

    with pytest.raises(HomeAssistantError):
        await _select(hass, RESOLUTION, "1280x720p60")
    assert hass.states.get(RESOLUTION).state == "720x480p59.94 (16:9)"


async def test_video_format_selects(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Color format and quantization range show the device's values."""
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get(COLOR_FORMAT)
    assert state.state == "yuv422"
    assert state.attributes["options"] == ["rgb", "yuv444", "yuv422"]
    state = hass.states.get(QUANT_RANGE)
    assert state.state == "limited"
    assert state.attributes["options"] == ["full", "limited"]


async def test_color_format_unknown_value_listed(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """A color format the integration does not know is still shown."""
    mock_magewell_client_init.get_video_format.side_effect = None
    mock_magewell_client_init.get_video_format.return_value = {"color-format": "yuv420", "quant-range": "limited"}
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get(COLOR_FORMAT)
    assert state.state == "yuv420"
    assert state.attributes["options"] == ["rgb", "yuv444", "yuv422", "yuv420"]


async def test_color_format_rgb(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Choosing RGB leaves the quantization range alone."""
    await setup_integration(hass, mock_config_entry)
    mock_config_entry.runtime_data.coordinator.async_request_refresh = AsyncMock()

    await _select(hass, COLOR_FORMAT, "rgb")

    mock_magewell_client_init.set_video_format.assert_awaited_once_with(color_format="rgb", quant_range=None)
    assert hass.states.get(COLOR_FORMAT).state == "rgb"
    assert hass.states.get(QUANT_RANGE).state == "limited"


async def test_color_format_yuv_forces_limited(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Choosing a YUV format also sends quant-range=limited, as the web UI does."""
    mock_magewell_client_init.get_video_format.side_effect = None
    mock_magewell_client_init.get_video_format.return_value = {"color-format": "rgb", "quant-range": "full"}
    await setup_integration(hass, mock_config_entry)
    mock_config_entry.runtime_data.coordinator.async_request_refresh = AsyncMock()

    await _select(hass, COLOR_FORMAT, "yuv444")

    mock_magewell_client_init.set_video_format.assert_awaited_once_with(color_format="yuv444", quant_range="limited")
    assert hass.states.get(COLOR_FORMAT).state == "yuv444"
    assert hass.states.get(QUANT_RANGE).state == "limited"


async def test_quant_range_full_needs_rgb(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Full range is refused while the output is YUV."""
    await setup_integration(hass, mock_config_entry)

    with pytest.raises(ServiceValidationError):
        await _select(hass, QUANT_RANGE, "full")
    mock_magewell_client_init.set_video_format.assert_not_awaited()


async def test_quant_range_rgb(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """With RGB either range can be chosen."""
    mock_magewell_client_init.get_video_format.side_effect = None
    mock_magewell_client_init.get_video_format.return_value = {"color-format": "rgb", "quant-range": "full"}
    await setup_integration(hass, mock_config_entry)
    mock_config_entry.runtime_data.coordinator.async_request_refresh = AsyncMock()

    await _select(hass, QUANT_RANGE, "limited")

    mock_magewell_client_init.set_video_format.assert_awaited_once_with(quant_range="limited")
    assert hass.states.get(QUANT_RANGE).state == "limited"


async def test_video_format_api_error(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """A failed format change raises HomeAssistantError."""
    await setup_integration(hass, mock_config_entry)
    mock_magewell_client_init.set_video_format.side_effect = MagewellApiError("fail")

    with pytest.raises(HomeAssistantError):
        await _select(hass, COLOR_FORMAT, "rgb")
    assert hass.states.get(COLOR_FORMAT).state == "yuv422"


@pytest.mark.parametrize(
    ("entity_id", "state", "option", "config_field", "api_value"),
    [
        ("select.magewelltest_display_after_source_lost", "keep_last", "blank", "switch-mode", "blank"),
        ("select.magewelltest_aspect_ratio_conversion", "windowbox", "zoom", "ar-convert-mode", "zoom"),
        ("select.magewelltest_safe_area", "none", "4_3", "safe-area-mode", "4:3"),
        ("select.magewelltest_safe_area", "none", "80_percent", "safe-area-mode", "80%"),
        ("select.magewelltest_deinterlace_mode", "bob", "weave", "deinterlace-mode", "weave"),
    ],
)
async def test_video_config_selects(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
    entity_id: str,
    state: str,
    option: str,
    config_field: str,
    api_value: str,
) -> None:
    """Video-config selects map HA option keys to the device's values."""
    ent_reg = er.async_get(hass)
    await setup_integration(hass, mock_config_entry)
    if ent_reg.async_get(entity_id).disabled_by is not None:
        ent_reg.async_update_entity(entity_id, disabled_by=None)
        await hass.config_entries.async_reload(mock_config_entry.entry_id)
        await hass.async_block_till_done()
    mock_config_entry.runtime_data.coordinator.async_request_refresh = AsyncMock()
    assert hass.states.get(entity_id).state == state

    await _select(hass, entity_id, option)

    mock_magewell_client_init.set_video_config.assert_awaited_once_with(config_field, api_value)
    assert hass.states.get(entity_id).state == option


async def test_video_config_select_defaults(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Safe area and deinterlace are disabled by default; all are config entities."""
    await setup_integration(hass, mock_config_entry)
    ent_reg = er.async_get(hass)

    for key in ("safe_area", "deinterlace_mode"):
        assert ent_reg.async_get(f"select.magewelltest_{key}").disabled_by is er.RegistryEntryDisabler.INTEGRATION
    for key in ("display_after_source_lost", "aspect_ratio_conversion"):
        entry = ent_reg.async_get(f"select.magewelltest_{key}")
        assert entry.disabled_by is None
        assert entry.entity_category is EntityCategory.CONFIG


async def test_video_config_select_unknown_value(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """A value the integration does not know shows as unknown."""
    mock_magewell_client_init.get_video_config.side_effect = None
    mock_magewell_client_init.get_video_config.return_value = {"switch-mode": "test-pattern"}
    await setup_integration(hass, mock_config_entry)

    assert hass.states.get("select.magewelltest_display_after_source_lost").state == "unknown"
    assert hass.states.get("select.magewelltest_aspect_ratio_conversion") is None


async def test_video_config_select_api_error(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """A failed write raises HomeAssistantError."""
    await setup_integration(hass, mock_config_entry)
    mock_magewell_client_init.set_video_config.side_effect = MagewellApiError("fail")

    with pytest.raises(HomeAssistantError):
        await _select(hass, "select.magewelltest_aspect_ratio_conversion", "full")
    assert hass.states.get("select.magewelltest_aspect_ratio_conversion").state == "windowbox"
