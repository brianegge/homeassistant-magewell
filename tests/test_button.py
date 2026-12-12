"""Tests for the Magewell button platform."""

from unittest.mock import AsyncMock

import pytest
from homeassistant.components.button import ButtonDeviceClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.magewell.api import MagewellApiError

from .conftest import setup_integration

RESET = "button.magewelltest_reset_video_settings"


async def _enable_reset(hass: HomeAssistant, mock_config_entry) -> None:
    """Enable the reset button (disabled by default) and reload."""
    er.async_get(hass).async_update_entity(RESET, disabled_by=None)
    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()


async def test_buttons_created(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Restart is a config button; reset is disabled by default."""
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get("button.magewelltest_restart")
    assert state is not None
    assert state.attributes["device_class"] == ButtonDeviceClass.RESTART

    ent_reg = er.async_get(hass)
    assert ent_reg.async_get("button.magewelltest_restart").entity_category is EntityCategory.CONFIG
    reset = ent_reg.async_get(RESET)
    assert reset.entity_category is EntityCategory.CONFIG
    assert reset.disabled_by is er.RegistryEntryDisabler.INTEGRATION


async def test_reboot(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Pressing restart reboots the device."""
    await setup_integration(hass, mock_config_entry)

    await hass.services.async_call("button", "press", {"entity_id": "button.magewelltest_restart"}, blocking=True)

    mock_magewell_client_init.reboot.assert_awaited_once()


async def test_reboot_error(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """A failed reboot raises HomeAssistantError."""
    await setup_integration(hass, mock_config_entry)
    mock_magewell_client_init.reboot.side_effect = MagewellApiError("fail")

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("button", "press", {"entity_id": "button.magewelltest_restart"}, blocking=True)


async def test_reset_video_settings(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """Pressing reset calls reset-video-config and re-reads the settings."""
    await setup_integration(hass, mock_config_entry)
    await _enable_reset(hass, mock_config_entry)
    polls = mock_magewell_client_init.get_video_config.await_count

    await hass.services.async_call("button", "press", {"entity_id": RESET}, blocking=True)

    mock_magewell_client_init.reset_video_config.assert_awaited_once()
    assert mock_magewell_client_init.get_video_config.await_count == polls + 1


async def test_reset_video_settings_error(
    hass: HomeAssistant,
    mock_config_entry,
    mock_magewell_client_init: AsyncMock,
) -> None:
    """A failed reset raises HomeAssistantError."""
    await setup_integration(hass, mock_config_entry)
    await _enable_reset(hass, mock_config_entry)
    mock_magewell_client_init.reset_video_config.side_effect = MagewellApiError("fail")

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("button", "press", {"entity_id": RESET}, blocking=True)
