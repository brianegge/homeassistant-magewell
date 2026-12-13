"""Select platform for Magewell Pro Convert: NDI source and output settings."""

from dataclasses import dataclass
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import MagewellApiError
from .const import DOMAIN
from .coordinator import MagewellCoordinator
from .sensor import MagewellEntity, _get_ndi_source_name

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,  # NOSONAR
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Magewell select entity from a config entry."""
    coordinator = entry.runtime_data.coordinator
    client = entry.runtime_data.client
    data = coordinator.data or {}
    entities: list[SelectEntity] = [MagewellNdiSourceSelect(coordinator, entry, client)]
    if data.get("video_modes") is not None:
        entities.append(MagewellOutputModeSelect(coordinator, entry, client))
    if data.get("video_format") is not None:
        entities.append(MagewellColorFormatSelect(coordinator, entry, client))
        entities.append(MagewellQuantRangeSelect(coordinator, entry, client))
    video_config = data.get("video_config") or {}
    entities.extend(
        MagewellVideoConfigSelect(coordinator, entry, client, description)
        for description in VIDEO_CONFIG_SELECTS
        if description.config_field in video_config
    )
    async_add_entities(entities)


# Aspect ratios the output modes use, for telling apart modes that differ
# only in aspect ratio (720x480p59.94 comes as 4:3, 3:2 and 16:9).
_ASPECT_RATIOS = {4 / 3: "4:3", 16 / 9: "16:9", 3 / 2: "3:2", 5 / 4: "5:4", 16 / 10: "16:10", 3.0: "3:1"}


def _mode_key(mode: dict) -> tuple:
    """Identify a video mode by every field set-video-mode takes."""
    return (
        mode.get("width"),
        mode.get("height"),
        bool(mode.get("interlaced")),
        mode.get("field-rate"),
        round(float(mode.get("aspect-ratio") or 0), 3),
    )


def _format_rate(field_rate: int) -> str:
    """Render a field rate in Hz x 100 the way it is usually written (59.94, 60)."""
    return f"{field_rate / 100:.2f}".rstrip("0").rstrip(".")


def _format_aspect(aspect_ratio: float) -> str:
    """Render an aspect ratio as w:h when it is a common one."""
    for value, label in _ASPECT_RATIOS.items():
        if abs(aspect_ratio - value) < 0.01:
            return label
    return f"{aspect_ratio:.2f}:1"


def _mode_labels(modes: list[dict]) -> dict[str, dict]:
    """Label each mode like "1920x1080p60", adding the aspect ratio only when needed.

    Interlaced modes show the field rate, as the device web UI does
    ("1920x1080i59.94"). Modes that share size, scan and rate get the aspect
    ratio appended ("720x480p59.94 (16:9)").
    """
    base: dict[int, str] = {}
    counts: dict[str, int] = {}
    for mode in modes:
        label = (
            f"{mode.get('width')}x{mode.get('height')}"
            f"{'i' if mode.get('interlaced') else 'p'}{_format_rate(int(mode.get('field-rate') or 0))}"
        )
        counts[label] = counts.get(label, 0) + 1
        base[id(mode)] = label
    labels: dict[str, dict] = {}
    for mode in modes:
        label = base[id(mode)]
        if counts[label] > 1:
            label = f"{label} ({_format_aspect(float(mode.get('aspect-ratio') or 0))})"
        labels.setdefault(label, mode)
    return labels


class MagewellOutputSelect(MagewellEntity, SelectEntity):
    """Base for selects that change an output setting."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry, client, key: str) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._client = client
        self._attr_unique_id = f"{entry.entry_id}_{key}"

    def _data(self, key: str) -> Any:
        """Return one key of the coordinator data, or None."""
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.get(key)


class MagewellOutputModeSelect(MagewellOutputSelect):
    """Select the output resolution and frame rate."""

    _attr_translation_key = "output_resolution"

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry, client) -> None:
        """Initialize."""
        super().__init__(coordinator, entry, client, "output_resolution")

    def _current_mode(self) -> dict | None:
        """Return the active mode: get-video-mode, else the curr-mode flag."""
        current = self._data("video_mode")
        if current and current.get("width"):
            return current
        return next((m for m in self._data("video_modes") or [] if m.get("curr-mode")), None)

    def _labels(self) -> dict[str, dict]:
        """Label the supported modes, plus the active one if the list lacks it."""
        modes = list(self._data("video_modes") or [])
        current = self._current_mode()
        if current is not None and all(_mode_key(m) != _mode_key(current) for m in modes):
            modes.append(current)
        return _mode_labels(modes)

    @property
    def options(self) -> list[str]:
        """Return the supported output modes."""
        return list(self._labels())

    @property
    def current_option(self) -> str | None:
        """Return the active output mode."""
        current = self._current_mode()
        if current is None:
            return None
        key = _mode_key(current)
        return next((label for label, mode in self._labels().items() if _mode_key(mode) == key), None)

    @property
    def extra_state_attributes(self) -> dict:
        """Return the display's preferred mode."""
        labels = self._labels()
        preferred = next((label for label, mode in labels.items() if mode.get("pref-mode")), None)
        return {"preferred_mode": preferred}

    async def async_select_option(self, option: str) -> None:
        """Switch the output to the selected mode."""
        mode = self._labels().get(option)
        if mode is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_video_mode",
                translation_placeholders={"mode": option},
            )

        def _update(data: dict) -> None:
            data["video_mode"] = {k: mode[k] for k in ("width", "height", "interlaced", "field-rate", "aspect-ratio")}

        await self._async_device_call(
            self._client.set_video_mode(
                width=mode["width"],
                height=mode["height"],
                field_rate=mode["field-rate"],
                interlaced=bool(mode.get("interlaced")),
                aspect_ratio=mode["aspect-ratio"],
            ),
            _update,
        )


# The device web UI offers these; set-video-format accepts the same values.
COLOR_FORMATS = ["rgb", "yuv444", "yuv422"]
QUANT_RANGES = ["full", "limited"]


class MagewellColorFormatSelect(MagewellOutputSelect):
    """Select the output color format (RGB or YUV)."""

    _attr_translation_key = "color_format"

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry, client) -> None:
        """Initialize."""
        super().__init__(coordinator, entry, client, "color_format")

    @property
    def options(self) -> list[str]:
        """Return the color formats, plus an unlisted one the device reports."""
        current = self.current_option
        return COLOR_FORMATS if current is None or current in COLOR_FORMATS else [*COLOR_FORMATS, current]

    @property
    def current_option(self) -> str | None:
        """Return the active color format."""
        return (self._data("video_format") or {}).get("color-format")

    async def async_select_option(self, option: str) -> None:
        """Set the color format; YUV forces the limited range, as the web UI does."""
        quant_range = None if option == "rgb" else "limited"

        def _update(data: dict) -> None:
            video_format = data.setdefault("video_format", {})
            video_format["color-format"] = option
            if quant_range is not None:
                video_format["quant-range"] = quant_range

        await self._async_device_call(
            self._client.set_video_format(color_format=option, quant_range=quant_range),
            _update,
        )


class MagewellQuantRangeSelect(MagewellOutputSelect):
    """Select the output quantization range (full or limited; YUV is limited only)."""

    _attr_translation_key = "quant_range"
    _attr_options = QUANT_RANGES

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry, client) -> None:
        """Initialize."""
        super().__init__(coordinator, entry, client, "quant_range")

    @property
    def current_option(self) -> str | None:
        """Return the active quantization range."""
        return (self._data("video_format") or {}).get("quant-range")

    async def async_select_option(self, option: str) -> None:
        """Set the quantization range."""
        color_format = (self._data("video_format") or {}).get("color-format")
        if option != "limited" and color_format not in (None, "rgb"):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="quant_range_requires_rgb",
                translation_placeholders={"color_format": str(color_format)},
            )

        def _update(data: dict) -> None:
            data.setdefault("video_format", {})["quant-range"] = option

        await self._async_device_call(self._client.set_video_format(quant_range=option), _update)


@dataclass(frozen=True, kw_only=True)
class MagewellVideoConfigSelectDescription(SelectEntityDescription):
    """A get-video-config enum setting, with HA option keys mapped to API values."""

    config_field: str
    api_values: dict[str, str]


VIDEO_CONFIG_SELECTS: tuple[MagewellVideoConfigSelectDescription, ...] = (
    MagewellVideoConfigSelectDescription(
        key="signal_loss_display",
        translation_key="signal_loss_display",
        config_field="switch-mode",
        api_values={"blank": "blank", "keep_last": "keep-last"},
    ),
    MagewellVideoConfigSelectDescription(
        key="aspect_ratio_conversion",
        translation_key="aspect_ratio_conversion",
        config_field="ar-convert-mode",
        api_values={"windowbox": "windowbox", "full": "full", "zoom": "zoom"},
    ),
    MagewellVideoConfigSelectDescription(
        key="safe_area",
        translation_key="safe_area",
        config_field="safe-area-mode",
        api_values={"none": "none", "4_3": "4:3", "80_percent": "80%", "square": "square"},
        entity_registry_enabled_default=False,
    ),
    MagewellVideoConfigSelectDescription(
        key="deinterlace_mode",
        translation_key="deinterlace_mode",
        config_field="deinterlace-mode",
        api_values={"bob": "bob", "weave": "weave"},
        entity_registry_enabled_default=False,
    ),
)


class MagewellVideoConfigSelect(MagewellOutputSelect):
    """Select for one enumerated get-video-config setting."""

    entity_description: MagewellVideoConfigSelectDescription

    def __init__(
        self,
        coordinator: MagewellCoordinator,
        entry: ConfigEntry,
        client,
        description: MagewellVideoConfigSelectDescription,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, entry, client, description.key)
        self.entity_description = description
        self._attr_options = list(description.api_values)

    @property
    def current_option(self) -> str | None:
        """Return the active setting, or None for a value this integration does not know."""
        value = (self._data("video_config") or {}).get(self.entity_description.config_field)
        return next((opt for opt, api in self.entity_description.api_values.items() if api == value), None)

    async def async_select_option(self, option: str) -> None:
        """Change the setting."""
        config_field = self.entity_description.config_field
        value = self.entity_description.api_values[option]

        def _update(data: dict) -> None:
            data.setdefault("video_config", {})[config_field] = value

        await self._async_device_call(self._client.set_video_config(config_field, value), _update)


class MagewellNdiSourceSelect(MagewellEntity, SelectEntity):
    """Select entity to choose the active NDI source."""

    _attr_translation_key = "ndi_source_select"

    def __init__(self, coordinator: MagewellCoordinator, entry: ConfigEntry, client) -> None:
        """Initialize."""
        super().__init__(coordinator, entry)
        self._client = client
        self._attr_unique_id = f"{entry.entry_id}_ndi_source_select"

    @property
    def options(self) -> list[str]:
        """Return discovered NDI sources as dropdown options."""
        if self.coordinator.data is None:
            return []
        return self.coordinator.data.get("ndi_sources", [])

    @property
    def current_option(self) -> str | None:
        """Return the currently active NDI source."""
        if self.coordinator.data is None:
            return None
        summary = self.coordinator.data.get("summary", {})
        current = _get_ndi_source_name(summary)
        # Return current only if it's in the options list
        if current in self.options:
            return current
        return current if self.options == [] else None

    async def async_select_option(self, option: str) -> None:
        """Switch the decoder to the selected NDI source."""
        try:
            await self._client.set_channel(option)
        except MagewellApiError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="set_ndi_source_failed",
                translation_placeholders={"source": option, "error": str(err)},
            ) from err
        await self.coordinator.async_request_refresh()
