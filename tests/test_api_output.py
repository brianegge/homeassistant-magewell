"""Tests for the Magewell API client's output-side methods."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.magewell.api import MagewellClient, MagewellUnsupportedMethodError


@pytest.fixture
def client() -> MagewellClient:
    """Return a logged-in MagewellClient with a mocked session."""
    client = MagewellClient("192.168.1.100", "Admin", "password")
    client._session = MagicMock()
    client._session.closed = False
    client._logged_in = True
    return client


def _respond(client: MagewellClient, data: dict | str) -> MagicMock:
    """Make every request return ``data`` (JSON, or an HTML body if a str)."""
    response = AsyncMock()
    if isinstance(data, str):
        response.json = AsyncMock(side_effect=ValueError("not json"))
        response.text = AsyncMock(return_value=data)
    else:
        response.json = AsyncMock(return_value=data)
    cm = AsyncMock()
    cm.__aenter__ = AsyncMock(return_value=response)
    cm.__aexit__ = AsyncMock(return_value=None)
    client._session.get = MagicMock(return_value=cm)
    return client._session.get


def _params(get: MagicMock) -> dict:
    """Return the query parameters of the last request."""
    return get.call_args.kwargs["params"]


async def test_get_caps(client: MagewellClient) -> None:
    """get_caps returns the capability flags."""
    get = _respond(client, {"status": 0, "has-output": True})
    assert (await client.get_caps())["has-output"] is True
    assert _params(get) == {"method": "get-caps"}


@pytest.mark.parametrize("enabled", [True, False])
async def test_get_hdmi_output(client: MagewellClient, enabled: bool) -> None:
    """get_hdmi_output returns the enabled flag."""
    _respond(client, {"status": 0, "enabled": enabled})
    assert await client.get_hdmi_output() is enabled


@pytest.mark.parametrize(("enabled", "value"), [(True, "true"), (False, "false")])
async def test_set_hdmi_output(client: MagewellClient, enabled: bool, value: str) -> None:
    """set_hdmi_output sends enabled=true|false."""
    get = _respond(client, {"status": 0})
    await client.set_hdmi_output(enabled)
    assert _params(get) == {"method": "set-hdmi-output", "enabled": value}


async def test_get_supported_video_modes(client: MagewellClient) -> None:
    """get_supported_video_modes returns the modes list."""
    mode = {"width": 1280, "height": 720, "field-rate": 6000}
    _respond(client, {"status": 0, "modes": [mode]})
    assert await client.get_supported_video_modes() == [mode]


async def test_get_supported_video_modes_empty(client: MagewellClient) -> None:
    """A response without modes is an empty list."""
    _respond(client, {"status": 0})
    assert await client.get_supported_video_modes() == []


async def test_get_video_mode(client: MagewellClient) -> None:
    """get_video_mode drops the status field."""
    _respond(client, {"status": 0, "width": 720, "height": 480})
    assert await client.get_video_mode() == {"width": 720, "height": 480}


async def test_set_video_mode(client: MagewellClient) -> None:
    """set_video_mode sends what the web UI sends."""
    get = _respond(client, {"status": 0})
    await client.set_video_mode(width=1280, height=720, field_rate=6000, interlaced=False, aspect_ratio=1.77777779)
    assert _params(get) == {
        "method": "set-video-mode",
        "width": "1280",
        "height": "720",
        "aspect-ratio": "1.77777779",
        "field-rate": "6000",
        "interlaced": "false",
    }


async def test_get_video_format(client: MagewellClient) -> None:
    """get_video_format drops the status field."""
    _respond(client, {"status": 0, "color-format": "rgb", "quant-range": "full"})
    assert await client.get_video_format() == {"color-format": "rgb", "quant-range": "full"}


async def test_set_video_format_both(client: MagewellClient) -> None:
    """set_video_format sends both values when given."""
    get = _respond(client, {"status": 0})
    await client.set_video_format(color_format="yuv422", quant_range="limited")
    assert _params(get) == {"method": "set-video-format", "color-format": "yuv422", "quant-range": "limited"}


async def test_set_video_format_one(client: MagewellClient) -> None:
    """set_video_format omits a value that is not given."""
    get = _respond(client, {"status": 0})
    await client.set_video_format(quant_range="full")
    assert _params(get) == {"method": "set-video-format", "quant-range": "full"}


async def test_get_video_config(client: MagewellClient) -> None:
    """get_video_config drops the status field."""
    _respond(client, {"status": 0, "show-title": True})
    assert await client.get_video_config() == {"show-title": True}


@pytest.mark.parametrize(
    ("value", "sent"),
    [(True, "true"), (False, "false"), ("keep-last", "keep-last")],
)
async def test_set_video_config(client: MagewellClient, value: bool | str, sent: str) -> None:
    """set_video_config sends one key, rendering booleans as true/false."""
    get = _respond(client, {"status": 0})
    await client.set_video_config("show-title", value)
    assert _params(get) == {"method": "set-video-config", "show-title": sent}


async def test_reset_video_config(client: MagewellClient) -> None:
    """reset_video_config calls reset-video-config."""
    get = _respond(client, {"status": 0})
    await client.reset_video_config()
    assert _params(get) == {"method": "reset-video-config"}


async def test_get_output_edid(client: MagewellClient) -> None:
    """get_output_edid returns the base64 data."""
    _respond(client, {"status": 0, "data": "AP///w=="})
    assert await client.get_output_edid() == "AP///w=="


async def test_get_output_edid_none(client: MagewellClient) -> None:
    """With no display the device answers without data (NDI to AIO, firmware 1.1)."""
    _respond(client, {"status": 0})
    assert await client.get_output_edid() is None


async def test_reboot(client: MagewellClient) -> None:
    """reboot calls the reboot method."""
    get = _respond(client, {"status": 0})
    await client.reboot()
    assert _params(get) == {"method": "reboot"}


async def test_output_method_unsupported(client: MagewellClient) -> None:
    """Firmware without an output method raises MagewellUnsupportedMethodError."""
    _respond(client, "<h1>Unauthorized</h1>Unknown method")
    with pytest.raises(MagewellUnsupportedMethodError):
        await client.get_hdmi_output()
