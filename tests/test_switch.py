"""Tests for the Magewell switch platform."""

from unittest.mock import AsyncMock

import pytest
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.magewell.api import MagewellApiError

from .conftest import setup_integration


async def test_switches_created(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """The HDMI output and video-config switches reflect the device."""
    await setup_integration(hass, mock_config_entry)

    assert hass.states.get("switch.magewelltest_hdmi_output").state == "on"
    assert hass.states.get("switch.magewelltest_source_name_overlay").state == "on"
    assert hass.states.get("switch.magewelltest_tally_indicators").state == "off"
    assert hass.states.get("switch.magewelltest_center_cross").state == "off"
    assert hass.states.get("switch.magewelltest_follow_input_resolution").state == "off"

    ent_reg = er.async_get(hass)
    for entity_id in ("switch.magewelltest_hdmi_output", "switch.magewelltest_source_name_overlay"):
        assert ent_reg.async_get(entity_id).entity_category is EntityCategory.CONFIG
    for entity_id in ("switch.magewelltest_horizontal_flip", "switch.magewelltest_vertical_flip"):
        assert ent_reg.async_get(entity_id).disabled_by is er.RegistryEntryDisabler.INTEGRATION


async def test_follow_input_absent_on_older_firmware(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Only settings get-video-config reports get a switch (1.1.x has no follow-input-mode)."""
    config = {"show-title": False, "h-flip": False}
    mock_magewell_client_init.get_video_config.side_effect = None
    mock_magewell_client_init.get_video_config.return_value = config
    await setup_integration(hass, mock_config_entry)

    assert hass.states.get("switch.magewelltest_follow_input_resolution") is None
    assert hass.states.get("switch.magewelltest_tally_indicators") is None
    assert hass.states.get("switch.magewelltest_source_name_overlay").state == "off"


@pytest.mark.parametrize(("service", "enabled"), [("turn_off", False), ("turn_on", True)])
async def test_hdmi_output_switch(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
    service: str,
    enabled: bool,
) -> None:
    """Turning the HDMI output on/off calls set_hdmi_output."""
    await setup_integration(hass, mock_config_entry)
    mock_magewell_client_init.get_hdmi_output.return_value = enabled

    await hass.services.async_call("switch", service, {"entity_id": "switch.magewelltest_hdmi_output"}, blocking=True)

    mock_magewell_client_init.set_hdmi_output.assert_awaited_once_with(enabled)
    assert hass.states.get("switch.magewelltest_hdmi_output").state == ("on" if enabled else "off")


async def test_hdmi_output_optimistic(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """The new state shows at once, before the device confirms it."""
    await setup_integration(hass, mock_config_entry)
    coordinator = mock_config_entry.runtime_data.coordinator
    coordinator.async_request_refresh = AsyncMock()

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.magewelltest_hdmi_output"}, blocking=True
    )

    assert hass.states.get("switch.magewelltest_hdmi_output").state == "off"
    coordinator.async_request_refresh.assert_awaited_once()


@pytest.mark.parametrize(
    ("entity_id", "config_field"),
    [
        ("switch.magewelltest_source_name_overlay", "show-title"),
        ("switch.magewelltest_tally_indicators", "show-tally"),
        ("switch.magewelltest_center_cross", "show-center-cross"),
        ("switch.magewelltest_follow_input_resolution", "follow-input-mode"),
    ],
)
async def test_video_config_switch_on_off(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
    entity_id: str,
    config_field: str,
) -> None:
    """Each video-config switch writes its own key."""
    await setup_integration(hass, mock_config_entry)
    mock_config_entry.runtime_data.coordinator.async_request_refresh = AsyncMock()

    await hass.services.async_call("switch", "turn_on", {"entity_id": entity_id}, blocking=True)
    mock_magewell_client_init.set_video_config.assert_awaited_with(config_field, True)
    assert hass.states.get(entity_id).state == "on"

    await hass.services.async_call("switch", "turn_off", {"entity_id": entity_id}, blocking=True)
    mock_magewell_client_init.set_video_config.assert_awaited_with(config_field, False)
    assert hass.states.get(entity_id).state == "off"


async def test_flip_switches(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """The (disabled by default) flip switches write h-flip / v-flip once enabled."""
    ent_reg = er.async_get(hass)
    await setup_integration(hass, mock_config_entry)
    for entity_id in ("switch.magewelltest_horizontal_flip", "switch.magewelltest_vertical_flip"):
        ent_reg.async_update_entity(entity_id, disabled_by=None)
    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.magewelltest_vertical_flip"}, blocking=True
    )
    mock_magewell_client_init.set_video_config.assert_awaited_with("v-flip", True)
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.magewelltest_horizontal_flip"}, blocking=True
    )
    mock_magewell_client_init.set_video_config.assert_awaited_with("h-flip", True)


async def test_switch_api_error(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """A failed write raises HomeAssistantError and keeps the old state."""
    await setup_integration(hass, mock_config_entry)
    mock_magewell_client_init.set_video_config.side_effect = MagewellApiError("status 7")

    with pytest.raises(HomeAssistantError, match="status 7"):
        await hass.services.async_call(
            "switch", "turn_off", {"entity_id": "switch.magewelltest_source_name_overlay"}, blocking=True
        )

    assert hass.states.get("switch.magewelltest_source_name_overlay").state == "on"


async def test_hdmi_switch_api_error(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """A failed HDMI output write raises HomeAssistantError."""
    await setup_integration(hass, mock_config_entry)
    mock_magewell_client_init.set_hdmi_output.side_effect = MagewellApiError("fail")

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "switch", "turn_off", {"entity_id": "switch.magewelltest_hdmi_output"}, blocking=True
        )
    assert hass.states.get("switch.magewelltest_hdmi_output").state == "on"
