"""Sensor platform for Magewell Pro Convert."""

import base64
import binascii
import urllib.parse
from collections.abc import Awaitable, Callable
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import MagewellApiError
from .const import DOMAIN
from .coordinator import MagewellCoordinator

PARALLEL_UPDATES = 0


def _get_ndi_source_name(summary: dict) -> str:
    """Extract friendly NDI source name from summary info."""
    ndi = summary.get("ndi", {})
    ndi_name = ndi.get("name", "unknown")
    ndi_url = ndi.get("url", "")

    if "name=" in ndi_url:
        try:
            raw = ndi_url.split("name=", 1)[1].split("&", 1)[0]
            friendly = urllib.parse.unquote(raw)
            if friendly:
                return friendly
        except (IndexError, ValueError):
            pass

    return ndi_name


def _get_resolution(summary: dict) -> str:
    """Build resolution string from summary."""
    ndi = summary.get("ndi", {})
    w = ndi.get("video-width", 0)
    h = ndi.get("video-height", 0)
    rate = ndi.get("video-field-rate", 0)
    if w and h:
        return f"{w}x{h}@{rate}fps"
    return ""


def _device_field(device: dict, key: str, legacy_key: str, default: str | None = None) -> str | None:
    """Read a get-summary-info device field, falling back to its older name.

    Firmware 1.1/1.2 report ``serial-no``, ``fw-version`` and ``model``; the
    integration originally read ``serial-number``, ``firmware-version`` and
    ``product``, which are kept as fallbacks.
    """
    value = device.get(key) or device.get(legacy_key)
    return str(value) if value else default


def _edid_manufacturer(edid: bytes) -> str:
    """Decode the three-letter PNP manufacturer ID from EDID bytes 8-9."""
    raw = int.from_bytes(edid[8:10], "big")
    letters = [(raw >> shift) & 0x1F for shift in (10, 5, 0)]
    if not all(1 <= n <= 26 for n in letters):
        return ""
    return "".join(chr(ord("A") + n - 1) for n in letters)


def _parse_edid(data: str | None) -> dict[str, Any] | None:
    """Parse a base64 EDID into the display name, manufacturer and product code.

    The name comes from the monitor name descriptor (tag 0xFC) in one of the
    four 18-byte descriptor slots of the base block.
    """
    if not data:
        return None
    try:
        edid = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(edid) < 128 or edid[:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00":
        return None
    name = None
    for offset in (54, 72, 90, 108):
        block = edid[offset : offset + 18]
        if block[:3] == b"\x00\x00\x00" and block[3] == 0xFC:
            name = block[5:18].split(b"\x0a", 1)[0].decode("ascii", "replace").strip() or None
            break
    return {
        "name": name,
        "manufacturer": _edid_manufacturer(edid),
        "product_code": int.from_bytes(edid[10:12], "little"),
    }


class MagewellEntity(CoordinatorEntity):
    """Base class for Magewell entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self._entry = entry

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info to group entities."""
        summary = self.coordinator.data.get("summary", {}) if self.coordinator.data else {}
        device = summary.get("device", {})
        # Keyword construction works whether DeviceInfo is the pre-2026.11
        # TypedDict or the 2026.11+ dataclass, which rejects plain dicts.
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=device.get("name", "Magewell Pro Convert"),
            manufacturer="Magewell",
            model=_device_field(device, "model", "product", "Pro Convert"),
            sw_version=_device_field(device, "fw-version", "firmware-version"),
            hw_version=device.get("hw-revision") or None,
            serial_number=_device_field(device, "serial-no", "serial-number"),
            # The device's web UI is plain HTTP, like its API (see api.py).
            configuration_url=f"http://{self._entry.data['host']}",  # NOSONAR
        )

    async def _async_device_call(
        self,
        call: Awaitable[Any],
        update: Callable[[dict], None] | None = None,
    ) -> None:
        """Run a device write, then update optimistically and refresh.

        ``update`` patches ``coordinator.data`` with the value just written so
        every entity shows it at once (some settings depend on each other);
        the refresh then confirms it from the device.
        """
        try:
            await call
        except MagewellApiError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="device_call_failed",
                translation_placeholders={"entity": self.name or self.entity_id, "error": str(err)},
            ) from err
        if update is not None and self.coordinator.data is not None:
            update(self.coordinator.data)
            self.coordinator.async_update_listeners()
        await self.coordinator.async_request_refresh()


async def async_setup_entry(
    hass: HomeAssistant,  # NOSONAR
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Magewell sensors from a config entry."""
    coordinator = entry.runtime_data.coordinator
    entities: list[SensorEntity] = [
        MagewellStatusSensor(coordinator, entry),
        MagewellNdiSourceSensor(coordinator, entry),
        MagewellCpuSensor(coordinator, entry),
        MagewellTemperatureSensor(coordinator, entry),
    ]
    if coordinator.data and "output_edid" in coordinator.data:
        entities.append(MagewellDisplayNameSensor(coordinator, entry))
    async_add_entities(entities)


class MagewellStatusSensor(MagewellEntity, SensorEntity):
    """Sensor showing overall device status."""

    _attr_translation_key = "status"

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_status"

    @property
    def native_value(self) -> str | None:
        """Return ok or error."""
        if self.coordinator.data is None:
            return None
        summary = self.coordinator.data.get("summary", {})
        return "ok" if summary.get("status") == 0 else "error"

    @property
    def extra_state_attributes(self) -> dict:
        """Return device details."""
        if self.coordinator.data is None:
            return {}
        summary = self.coordinator.data.get("summary", {})
        device = summary.get("device", {})
        return {
            "device_name": device.get("name", ""),
            "firmware": _device_field(device, "fw-version", "firmware-version", ""),
            "uptime": device.get("up-time", 0),
        }


class MagewellNdiSourceSensor(MagewellEntity, SensorEntity):
    """Sensor showing the current NDI source name."""

    _attr_translation_key = "ndi_source"

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_ndi_source"

    @property
    def native_value(self) -> str | None:
        """Return the friendly NDI source name."""
        if self.coordinator.data is None:
            return None
        summary = self.coordinator.data.get("summary", {})
        return _get_ndi_source_name(summary)

    @property
    def extra_state_attributes(self) -> dict:
        """Return NDI connection details."""
        if self.coordinator.data is None:
            return {}
        summary = self.coordinator.data.get("summary", {})
        ndi = summary.get("ndi", {})
        return {
            "connected": ndi.get("connected", False),
            "video_resolution": _get_resolution(summary),
            "ip_addr": ndi.get("ip-addr", ""),
        }


class MagewellCpuSensor(MagewellEntity, SensorEntity):
    """Sensor showing CPU usage."""

    _attr_translation_key = "cpu_usage"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_cpu_usage"

    @property
    def native_value(self) -> float | None:
        """Return CPU usage percentage."""
        if self.coordinator.data is None:
            return None
        summary = self.coordinator.data.get("summary", {})
        device = summary.get("device", {})
        return device.get("cpu-usage")


class MagewellTemperatureSensor(MagewellEntity, SensorEntity):
    """Sensor showing core temperature."""

    _attr_translation_key = "core_temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_core_temp"

    @property
    def native_value(self) -> float | None:
        """Return core temperature in Celsius."""
        if self.coordinator.data is None:
            return None
        summary = self.coordinator.data.get("summary", {})
        device = summary.get("device", {})
        return device.get("core-temp")


class MagewellDisplayNameSensor(MagewellEntity, SensorEntity):
    """Sensor showing the attached display's name, read from its EDID."""

    _attr_translation_key = "display_name"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_display_name"

    def _edid(self) -> dict[str, Any] | None:
        """Return the parsed EDID of a connected display, if any."""
        if self.coordinator.data is None:
            return None
        device = self.coordinator.data.get("summary", {}).get("device", {})
        # The last display's EDID can outlive the cable; trust it only while
        # the device reports a display attached.
        if device.get("output-state", "connected") != "connected":
            return None
        return _parse_edid(self.coordinator.data.get("output_edid"))

    @property
    def native_value(self) -> str | None:
        """Return the display's monitor name."""
        edid = self._edid()
        return edid["name"] if edid else None

    @property
    def extra_state_attributes(self) -> dict:
        """Return the display's EDID manufacturer and product code."""
        edid = self._edid()
        if not edid:
            return {}
        return {"manufacturer": edid["manufacturer"], "product_code": edid["product_code"]}
