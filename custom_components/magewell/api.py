"""Async HTTP client for Magewell Pro Convert devices."""

import hashlib
import logging
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)


class MagewellApiError(Exception):
    """Base exception for Magewell API errors."""


class MagewellAuthError(MagewellApiError):
    """Authentication failed."""


class MagewellUnsupportedMethodError(MagewellApiError):
    """The device firmware does not implement the requested API method."""


def summary_mac(summary: dict) -> str | None:
    """Return the device's Ethernet MAC from get-summary-info, or None.

    The device reports it as ``ethernet.mac-addr`` ("D0:C8:57:80:4B:50"). It
    is normalized to lowercase colon-separated form, matching Home
    Assistant's ``format_mac`` and DHCP discovery, so it can serve as the
    config entry unique ID.
    """
    raw = (summary.get("ethernet") or {}).get("mac-addr")
    if not isinstance(raw, str):
        return None
    hex_digits = "".join(c for c in raw.lower() if c in "0123456789abcdef")
    if len(hex_digits) != 12:
        return None
    return ":".join(hex_digits[i : i + 2] for i in range(0, 12, 2))


class MagewellClient:
    """Async client for Magewell Pro Convert HTTP API."""

    def __init__(self, host: str, username: str, password: str) -> None:
        """Initialize the client."""
        self._host = host
        self._username = username
        self._password_md5 = hashlib.md5(password.encode()).hexdigest()
        self._base_url = f"http://{host}/mwapi"
        self._session: aiohttp.ClientSession | None = None
        self._connector: aiohttp.TCPConnector | None = None
        self._logged_in = False

    def _ensure_session(self) -> aiohttp.ClientSession:
        """Create session if needed."""
        if self._session is None or self._session.closed:
            self._connector = aiohttp.TCPConnector(
                keepalive_timeout=300,
                enable_cleanup_closed=True,
            )
            jar = aiohttp.CookieJar(unsafe=True)
            self._session = aiohttp.ClientSession(connector=self._connector, cookie_jar=jar)
            self._logged_in = False
        return self._session

    @staticmethod
    async def _parse_json(resp: aiohttp.ClientResponse, method: str) -> dict:
        """Parse a JSON API response.

        Some firmware generations answer an unimplemented method with an HTML
        body (e.g. "<h1>Unauthorized</h1>Unknown method") instead of JSON, so a
        parse failure is mapped to a typed error rather than a decode crash.
        """
        try:
            return await resp.json(content_type=None)
        except ValueError:
            body = (await resp.text())[:200]
            if "unknown method" in body.lower():
                raise MagewellUnsupportedMethodError(
                    f"Method {method} is not supported by this device firmware"
                ) from None
            raise MagewellApiError(f"Non-JSON response to {method}: {body!r}") from None

    async def login(self) -> None:
        """Authenticate with the device."""
        session = self._ensure_session()
        try:
            async with session.get(
                self._base_url,
                params={
                    "method": "login",
                    "id": self._username,
                    "pass": self._password_md5,
                },
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                data = await self._parse_json(resp, "login")
        except (aiohttp.ClientError, TimeoutError) as err:
            self._logged_in = False
            raise MagewellApiError(f"Cannot connect to {self._host}: {err}") from err

        if data.get("status") != 0:
            self._logged_in = False
            raise MagewellAuthError(f"Login failed (status={data.get('status')})")

        self._logged_in = True
        _LOGGER.debug("Logged in to Magewell at %s", self._host)

    async def _call(self, method: str, **params: Any) -> dict:
        """Call an API method, re-logging in on session expiry."""
        session = self._ensure_session()

        if not self._logged_in:
            await self.login()

        query = {"method": method, **params}
        try:
            async with session.get(
                self._base_url,
                params=query,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                data = await self._parse_json(resp, method)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise MagewellApiError(f"API call {method} failed: {err}") from err

        # Re-login once on session expiry (status -1 or missing)
        status = data.get("status", -1)
        if status != 0 and self._logged_in:
            _LOGGER.debug("Session expired, re-logging in")
            self._logged_in = False
            await self.login()
            try:
                async with session.get(
                    self._base_url,
                    params=query,
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as resp:
                    data = await self._parse_json(resp, method)
            except (aiohttp.ClientError, TimeoutError) as err:
                raise MagewellApiError(f"API call {method} failed after re-login: {err}") from err

            if data.get("status") != 0:
                raise MagewellApiError(f"API call {method} returned status {data.get('status')}")

        return data

    async def get_summary_info(self) -> dict:
        """Get device summary (NDI status, video stats, CPU, temp)."""
        return await self._call("get-summary-info")

    async def get_ndi_sources(self) -> list[str]:
        """Get list of discovered NDI sources on the network."""
        data = await self._call("get-ndi-sources")
        sources = data.get("sources", [])
        return [s["name"] for s in sources if "name" in s]

    async def get_channel(self) -> dict:
        """Get the current active channel/source."""
        return await self._call("get-channel")

    async def set_channel(self, ndi_name: str) -> dict:
        """Switch the decoder to a different NDI source.

        The device expects the source in ``name`` with ``ndi-name=true``
        (mirroring the shape ``get-channel`` returns); sending the source as
        ``ndi-name`` is rejected with status 7.
        """
        return await self._call("set-channel", **{"name": ndi_name, "ndi-name": "true"})

    async def list_channels(self) -> list[dict]:
        """List saved preset channels."""
        data = await self._call("list-channels")
        return data.get("channels", [])

    async def get_caps(self) -> dict:
        """Get the model's capabilities (has-output, has-output-edid, ...)."""
        return await self._call("get-caps")

    async def get_hdmi_output(self) -> bool:
        """Return whether the HDMI output is enabled."""
        data = await self._call("get-hdmi-output")
        return bool(data.get("enabled"))

    async def set_hdmi_output(self, enabled: bool) -> dict:
        """Enable or disable the HDMI output."""
        return await self._call("set-hdmi-output", enabled=_api_bool(enabled))

    async def get_supported_video_modes(self) -> list[dict]:
        """List the output modes the device (and attached display) supports.

        Each mode has width, height, interlaced, field-rate (Hz x 100, e.g.
        5994), aspect-ratio (float), pref-mode and curr-mode.
        """
        data = await self._call("get-supported-video-modes")
        return data.get("modes", [])

    async def get_video_mode(self) -> dict:
        """Get the current output mode (same fields as a supported mode)."""
        data = await self._call("get-video-mode")
        return {k: v for k, v in data.items() if k != "status"}

    async def set_video_mode(
        self,
        width: int,
        height: int,
        field_rate: int,
        interlaced: bool,
        aspect_ratio: float,
    ) -> dict:
        """Set the output mode, sending the parameters the web UI sends."""
        return await self._call(
            "set-video-mode",
            **{
                "width": str(width),
                "height": str(height),
                "aspect-ratio": str(aspect_ratio),
                "field-rate": str(field_rate),
                "interlaced": _api_bool(interlaced),
            },
        )

    async def get_video_format(self) -> dict:
        """Get the output color format and quantization range."""
        data = await self._call("get-video-format")
        return {k: v for k, v in data.items() if k != "status"}

    async def set_video_format(self, color_format: str | None = None, quant_range: str | None = None) -> dict:
        """Set the output color format and/or quantization range."""
        params: dict[str, str] = {}
        if color_format is not None:
            params["color-format"] = color_format
        if quant_range is not None:
            params["quant-range"] = quant_range
        return await self._call("set-video-format", **params)

    async def get_video_config(self) -> dict:
        """Get the output video settings (overlays, flips, AR conversion, ...)."""
        data = await self._call("get-video-config")
        return {k: v for k, v in data.items() if k != "status"}

    async def set_video_config(self, key: str, value: bool | str) -> dict:
        """Set one output video setting, e.g. ``show-title`` to True."""
        api_value = _api_bool(value) if isinstance(value, bool) else value
        return await self._call("set-video-config", **{key: api_value})

    async def reset_video_config(self) -> dict:
        """Restore the output video settings to their defaults."""
        return await self._call("reset-video-config")

    async def get_output_edid(self) -> str | None:
        """Return the attached display's EDID as base64, or None if there is none."""
        data = await self._call("get-output-edid")
        return data.get("data") or None

    async def reboot(self) -> dict:
        """Reboot the device."""
        return await self._call("reboot")

    async def close(self) -> None:
        """Close the HTTP session and connector."""
        if self._session and not self._session.closed:
            await self._session.close()
        if self._connector and not self._connector.closed:
            await self._connector.close()
        self._session = None
        self._connector = None
        self._logged_in = False


def _api_bool(value: bool) -> str:
    """Render a boolean the way the device API expects it."""
    return "true" if value else "false"
