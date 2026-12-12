"""Binary sensor platform for Magewell Pro Convert."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import MagewellCoordinator
from .sensor import MagewellEntity, _get_ndi_source_name, _get_resolution

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,  # NOSONAR
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Magewell binary sensors from a config entry."""
    coordinator = entry.runtime_data.coordinator
    data = coordinator.data or {}
    device = data.get("summary", {}).get("device", {})
    entities: list[BinarySensorEntity] = [MagewellNdiConnectedSensor(coordinator, entry)]
    if data.get("caps", {}).get("has-output-state") or "output-state" in device:
        entities.append(MagewellDisplayConnectedSensor(coordinator, entry))
    async_add_entities(entities)


class MagewellNdiConnectedSensor(MagewellEntity, BinarySensorEntity):
    """Binary sensor indicating NDI connection status."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "ndi_connected"

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_ndi_connected"

    @property
    def is_on(self) -> bool | None:
        """Return true if NDI source is connected."""
        if self.coordinator.data is None:
            return None
        summary = self.coordinator.data.get("summary", {})
        ndi = summary.get("ndi", {})
        return ndi.get("connected", False)

    @property
    def extra_state_attributes(self) -> dict:
        """Return NDI source details."""
        if self.coordinator.data is None:
            return {}
        summary = self.coordinator.data.get("summary", {})
        return {
            "ndi_source": _get_ndi_source_name(summary),
            "video_resolution": _get_resolution(summary),
        }


class MagewellDisplayConnectedSensor(MagewellEntity, BinarySensorEntity):
    """Binary sensor indicating whether a display is attached to the output."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "display_connected"

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_display_connected"

    @property
    def is_on(self) -> bool | None:
        """Return true if the device reports a display on its output.

        The device reports "connected", or "disconnected"/"unconnected"
        depending on the firmware.
        """
        if self.coordinator.data is None:
            return None
        state = self.coordinator.data.get("summary", {}).get("device", {}).get("output-state")
        if state is None:
            return None
        return state == "connected"
