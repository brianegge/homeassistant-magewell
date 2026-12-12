"""Diagnostics support for Magewell Pro Convert."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from . import MagewellConfigEntry

TO_REDACT = {CONF_PASSWORD, CONF_USERNAME}
OUTPUT_KEYS = (
    "caps",
    "hdmi_output",
    "video_mode",
    "video_modes",
    "video_format",
    "video_config",
    "output_edid",
)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,  # NOSONAR
    entry: MagewellConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data.coordinator

    data = coordinator.data or {}
    return {
        "config_entry": async_redact_data(dict(entry.data), TO_REDACT),
        "coordinator_data": {
            "summary": data.get("summary", {}),
            "channel": data.get("channel", {}),
            "ndi_sources": data.get("ndi_sources", []),
            # Output settings; a key is missing where the model has no output
            # or the firmware lacks the method (then it is None).
            **{key: data[key] for key in OUTPUT_KEYS if key in data},
        },
    }
