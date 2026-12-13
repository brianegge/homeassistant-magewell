"""Config flow for Magewell Pro Convert."""

import ipaddress
import logging
import re
import socket

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .api import MagewellAuthError, MagewellClient, summary_mac
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_USERNAME,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

# Model shown for a discovered device before it has been logged in to: the API
# reveals nothing (name, model, serial) without credentials.
DISCOVERY_MODEL = "Pro Convert"

_MAC_RE = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")


def is_mac_unique_id(unique_id: str | None) -> bool:
    """Return True if a unique ID is already in the MAC-based scheme."""
    return unique_id is not None and _MAC_RE.fullmatch(unique_id) is not None


def _is_ip_address(host: str) -> bool:
    """Return True if host is an IP literal rather than a hostname."""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


async def async_resolve_host(hass: HomeAssistant, host: str) -> set[str]:
    """Resolve a configured host to the set of addresses it points at."""
    if _is_ip_address(host):
        return {host}
    try:
        infos = await hass.loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return set()
    return {info[4][0] for info in infos}


async def _async_validate(host: str, username: str, password: str) -> tuple[dict, dict[str, str]]:
    """Log in and read the summary; return (summary, errors)."""
    errors: dict[str, str] = {}
    summary: dict = {}
    client = MagewellClient(host, username, password)
    try:
        await client.login()
        summary = await client.get_summary_info()
    except MagewellAuthError:
        errors["base"] = "invalid_auth"
    except Exception:
        errors["base"] = "cannot_connect"
    finally:
        await client.close()
    return summary, errors


class MagewellConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Magewell Pro Convert."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._discovered_host: str | None = None
        self._discovered_name: str | None = None

    async def async_step_user(self, user_input=None):
        """Handle the initial step."""
        errors = {}

        if user_input is not None:
            host = user_input[CONF_HOST]
            # Entries created before discovery support are keyed by host;
            # catch those even if setup has not yet migrated them to the MAC.
            self._async_abort_entries_match({CONF_HOST: host})

            summary, errors = await _async_validate(host, user_input[CONF_USERNAME], user_input[CONF_PASSWORD])

            if not errors:
                await self.async_set_unique_id(summary_mac(summary) or host)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Magewell ({host})",
                    data=user_input,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST): str,
                    vol.Required(CONF_USERNAME, default=DEFAULT_USERNAME): str,
                    vol.Required(CONF_PASSWORD): str,
                    vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): vol.All(
                        vol.Coerce(int),
                        vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo):
        """Handle a Magewell device found by DHCP (MAC prefix D0:C8:57)."""
        mac = format_mac(discovery_info.macaddress)
        host = discovery_info.ip

        await self.async_set_unique_id(mac)
        # Follow a DHCP address change, but only for entries configured by IP:
        # a hostname such as "magewell.jesselee" must not be swapped for an IP.
        existing = self.hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, mac)
        updates = None
        if existing is not None and _is_ip_address(existing.data.get(CONF_HOST, "")):
            updates = {CONF_HOST: host}
        self._abort_if_unique_id_configured(updates=updates)

        # Entries made before discovery are keyed by their host string and do
        # not know their MAC until setup migrates them. Match those by what
        # their host resolves to, and adopt the MAC as the unique ID so later
        # discoveries match directly.
        for entry in self._async_current_entries(include_ignore=False):
            if is_mac_unique_id(entry.unique_id):
                continue
            entry_host = entry.data.get(CONF_HOST)
            if entry_host and host in await async_resolve_host(self.hass, entry_host):
                self.hass.config_entries.async_update_entry(entry, unique_id=mac)
                return self.async_abort(reason="already_configured")

        self._discovered_host = host
        self._discovered_name = discovery_info.hostname or host
        self.context["title_placeholders"] = {
            "name": self._discovered_name,
            "model": DISCOVERY_MODEL,
        }
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(self, user_input=None):
        """Ask for credentials for a discovered device."""
        errors = {}
        host = self._discovered_host

        if user_input is not None:
            _, errors = await _async_validate(host, user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
            if not errors:
                return self.async_create_entry(
                    title=f"Magewell ({host})",
                    data={
                        CONF_HOST: host,
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
                    },
                )

        return self.async_show_form(
            step_id="discovery_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME, default=DEFAULT_USERNAME): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            description_placeholders={
                "name": self._discovered_name,
                "model": DISCOVERY_MODEL,
                "host": host,
            },
            errors=errors,
        )

    async def async_step_reauth(self, entry_data):
        """Handle reauthentication when credentials become invalid."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        """Handle reauth credential input."""
        errors = {}

        if user_input is not None:
            entry = self._get_reauth_entry()
            host = entry.data[CONF_HOST]
            username = user_input[CONF_USERNAME]
            password = user_input[CONF_PASSWORD]

            client = MagewellClient(host, username, password)
            try:
                await client.login()
                await client.get_summary_info()
            except MagewellAuthError:
                errors["base"] = "invalid_auth"
            except Exception:
                errors["base"] = "cannot_connect"
            finally:
                await client.close()

            if not errors:
                return self.async_update_reload_and_abort(
                    entry,
                    data={**entry.data, **user_input},
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME, default=DEFAULT_USERNAME): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input=None):
        """Handle reconfiguration of the integration."""
        errors = {}
        entry = self._get_reconfigure_entry()

        if user_input is not None:
            host = user_input[CONF_HOST]
            username = user_input[CONF_USERNAME]
            password = user_input[CONF_PASSWORD]

            client = MagewellClient(host, username, password)
            try:
                await client.login()
                await client.get_summary_info()
            except MagewellAuthError:
                errors["base"] = "invalid_auth"
            except Exception:
                errors["base"] = "cannot_connect"
            finally:
                await client.close()

            if not errors:
                return self.async_update_reload_and_abort(
                    entry,
                    title=f"Magewell ({host})",
                    data=user_input,
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=entry.data.get(CONF_HOST)): str,
                    vol.Required(
                        CONF_USERNAME,
                        default=entry.data.get(CONF_USERNAME, DEFAULT_USERNAME),
                    ): str,
                    vol.Required(CONF_PASSWORD): str,
                    vol.Optional(
                        CONF_SCAN_INTERVAL,
                        default=entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                    ): vol.All(
                        vol.Coerce(int),
                        vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                    ),
                }
            ),
            errors=errors,
        )
