"""Switch platform for Magewell Pro Convert: HDMI output and video overlays."""

from dataclasses import dataclass

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import MagewellCoordinator
from .sensor import MagewellEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class MagewellVideoConfigSwitchDescription(SwitchEntityDescription):
    """A boolean get-video-config setting."""

    config_field: str


VIDEO_CONFIG_SWITCHES: tuple[MagewellVideoConfigSwitchDescription, ...] = (
    MagewellVideoConfigSwitchDescription(
        key="source_name_overlay",
        translation_key="source_name_overlay",
        config_field="show-title",
    ),
    MagewellVideoConfigSwitchDescription(
        key="tally_indicators",
        translation_key="tally_indicators",
        config_field="show-tally",
    ),
    MagewellVideoConfigSwitchDescription(
        key="center_cross",
        translation_key="center_cross",
        config_field="show-center-cross",
    ),
    MagewellVideoConfigSwitchDescription(
        key="follow_input_resolution",
        translation_key="follow_input_resolution",
        config_field="follow-input-mode",
    ),
    MagewellVideoConfigSwitchDescription(
        key="horizontal_flip",
        translation_key="horizontal_flip",
        config_field="h-flip",
        entity_registry_enabled_default=False,
    ),
    MagewellVideoConfigSwitchDescription(
        key="vertical_flip",
        translation_key="vertical_flip",
        config_field="v-flip",
        entity_registry_enabled_default=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,  # NOSONAR
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Magewell switches for the output settings this model has."""
    coordinator = entry.runtime_data.coordinator
    client = entry.runtime_data.client
    data = coordinator.data or {}
    entities: list[SwitchEntity] = []
    if data.get("hdmi_output") is not None:
        entities.append(MagewellHdmiOutputSwitch(coordinator, entry, client))
    video_config = data.get("video_config") or {}
    entities.extend(
        MagewellVideoConfigSwitch(coordinator, entry, client, description)
        for description in VIDEO_CONFIG_SWITCHES
        if description.config_field in video_config
    )
    async_add_entities(entities)


class MagewellHdmiOutputSwitch(MagewellEntity, SwitchEntity):
    """Switch that enables or disables the HDMI output."""

    _attr_translation_key = "hdmi_output"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry, client) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._client = client
        self._attr_unique_id = f"{entry.entry_id}_hdmi_output"

    @property
    def is_on(self) -> bool | None:
        """Return whether the HDMI output is enabled."""
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.get("hdmi_output")

    async def _async_set(self, enabled: bool) -> None:
        """Enable or disable the output."""

        def _update(data: dict) -> None:
            data["hdmi_output"] = enabled

        await self._async_device_call(self._client.set_hdmi_output(enabled), _update)

    async def async_turn_on(self, **kwargs) -> None:
        """Enable the HDMI output."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs) -> None:
        """Disable the HDMI output."""
        await self._async_set(False)


class MagewellVideoConfigSwitch(MagewellEntity, SwitchEntity):
    """Switch for one boolean get-video-config setting."""

    _attr_entity_category = EntityCategory.CONFIG
    entity_description: MagewellVideoConfigSwitchDescription

    def __init__(
        self,
        coordinator: MagewellCoordinator,
        entry: ConfigEntry,
        client,
        description: MagewellVideoConfigSwitchDescription,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._client = client
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"

    @property
    def is_on(self) -> bool | None:
        """Return the setting's state."""
        if self.coordinator.data is None:
            return None
        value = (self.coordinator.data.get("video_config") or {}).get(self.entity_description.config_field)
        return value if isinstance(value, bool) else None

    async def _async_set(self, value: bool) -> None:
        """Write the setting."""
        config_field = self.entity_description.config_field

        def _update(data: dict) -> None:
            data.setdefault("video_config", {})[config_field] = value

        await self._async_device_call(self._client.set_video_config(config_field, value), _update)

    async def async_turn_on(self, **kwargs) -> None:
        """Turn the setting on."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs) -> None:
        """Turn the setting off."""
        await self._async_set(False)
