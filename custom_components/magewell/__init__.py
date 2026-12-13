"""Magewell Pro Convert integration."""

import logging
from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError

from .api import MagewellAuthError, MagewellClient, summary_mac
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN, PLATFORMS
from .coordinator import MagewellCoordinator

_LOGGER = logging.getLogger(__name__)


@dataclass
class MagewellRuntimeData:
    """Runtime data for the Magewell integration."""

    client: MagewellClient
    coordinator: MagewellCoordinator


type MagewellConfigEntry = ConfigEntry[MagewellRuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: MagewellConfigEntry) -> bool:
    """Set up Magewell Pro Convert from a config entry."""
    client = MagewellClient(
        host=entry.data[CONF_HOST],
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
    )

    try:
        await client.login()
    except MagewellAuthError as err:
        await client.close()
        raise ConfigEntryAuthFailed from err

    coordinator = MagewellCoordinator(
        hass,
        client,
        scan_interval=entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        entry=entry,
    )
    await coordinator.async_config_entry_first_refresh()

    _async_migrate_unique_id(hass, entry, coordinator.data.get("summary", {}))

    entry.runtime_data = MagewellRuntimeData(client=client, coordinator=coordinator)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def _async_migrate_unique_id(hass: HomeAssistant, entry: MagewellConfigEntry, summary: dict) -> None:
    """Re-key the entry by the device MAC so DHCP discovery can match it.

    Entries created before discovery support used the host string as their
    unique ID. The MAC is only readable after logging in, so the switch is
    made here, on the first successful refresh, rather than in
    async_migrate_entry. No data changes, so the entry version is unchanged.
    """
    mac = summary_mac(summary)
    if mac is None or entry.unique_id == mac:
        return
    other = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, mac)
    if other is not None and other.entry_id != entry.entry_id:
        _LOGGER.warning(
            "Not re-keying %s to MAC %s: entry %s already uses it",
            entry.title,
            mac,
            other.title,
        )
        return
    _LOGGER.debug("Re-keying %s from %s to MAC %s", entry.title, entry.unique_id, mac)
    hass.config_entries.async_update_entry(entry, unique_id=mac)


async def async_unload_entry(hass: HomeAssistant, entry: MagewellConfigEntry) -> bool:
    """Unload a config entry."""
    # Raise rather than return False so the user sees why (HA 2026.11). Success
    # still returns True: HA releases before 2026.11 require a bool here.
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        raise ConfigEntryError(translation_domain=DOMAIN, translation_key="unload_failed")
    await entry.runtime_data.client.close()
    return True
