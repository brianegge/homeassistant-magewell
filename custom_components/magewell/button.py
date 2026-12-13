"""Button platform for Magewell Pro Convert: reboot and video settings reset."""

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import MagewellApiError
from .const import DOMAIN
from .coordinator import MagewellCoordinator
from .sensor import MagewellEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,  # NOSONAR
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Magewell buttons from a config entry."""
    coordinator = entry.runtime_data.coordinator
    client = entry.runtime_data.client
    entities: list[ButtonEntity] = [MagewellRebootButton(coordinator, entry, client)]
    if coordinator.data and coordinator.data.get("video_config") is not None:
        entities.append(MagewellResetVideoConfigButton(coordinator, entry, client))
    async_add_entities(entities)


class MagewellRebootButton(MagewellEntity, ButtonEntity):
    """Button that reboots the device."""

    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry, client) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._client = client
        self._attr_unique_id = f"{entry.entry_id}_reboot"

    async def async_press(self) -> None:
        """Reboot the device; polling marks it unavailable until it is back."""
        try:
            await self._client.reboot()
        except MagewellApiError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="device_call_failed",
                translation_placeholders={"entity": self.name or self.entity_id, "error": str(err)},
            ) from err


class MagewellResetVideoConfigButton(MagewellEntity, ButtonEntity):
    """Button that restores the output video settings to their defaults."""

    _attr_translation_key = "reset_video_settings"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry, client) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._client = client
        self._attr_unique_id = f"{entry.entry_id}_reset_video_settings"

    async def async_press(self) -> None:
        """Reset the video settings, then re-read them."""
        await self._async_device_call(self._client.reset_video_config())
