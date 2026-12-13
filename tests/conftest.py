"""Fixtures for Magewell tests."""

from collections.abc import Generator
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.magewell.const import CONF_SCAN_INTERVAL, DOMAIN


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations for all tests."""
    yield


MOCK_HOST = "192.168.1.100"
MOCK_MAC = "d0:c8:57:80:4b:50"
MOCK_USER_INPUT = {
    CONF_HOST: MOCK_HOST,
    CONF_USERNAME: "Admin",
    CONF_PASSWORD: "secret",
    CONF_SCAN_INTERVAL: 30,
}

MOCK_SUMMARY_INFO = {
    "status": 0,
    "device": {
        "name": "MagewellTest",
        "product": "Pro Convert",
        "firmware-version": "1.3.456",
        "serial-number": "ABC123",
        "cpu-usage": 25.0,
        "core-temp": 45.0,
        "up-time": 86400,
    },
    "ethernet": {
        "state": "1000m",
        "mac-addr": "D0:C8:57:80:4B:50",
        "ip-addr": MOCK_HOST,
    },
    "ndi": {
        "name": "MAGEWELL (Test)",
        "url": "ndi://192.168.1.50:5961?name=Camera%201",
        "connected": True,
        "video-width": 1920,
        "video-height": 1080,
        "video-field-rate": 60,
        "ip-addr": "192.168.1.50",
    },
}

MOCK_CHANNEL = {
    "status": 0,
    "ndi-name": "Camera 1",
}

MOCK_NDI_SOURCES = ["Camera 1", "Camera 2", "Camera 3"]


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Prevent actual async_setup_entry from running."""
    with patch(
        "custom_components.magewell.async_setup_entry",
        return_value=True,
    ) as mock_setup:
        yield mock_setup


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a MockConfigEntry for Magewell."""
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=MOCK_HOST,
        data=MOCK_USER_INPUT,
        title=f"Magewell ({MOCK_HOST})",
    )


@pytest.fixture
def mock_magewell_client() -> Generator[AsyncMock]:
    """Mock the MagewellClient for config flow tests."""
    with patch(
        "custom_components.magewell.config_flow.MagewellClient",
        autospec=True,
    ) as mock_client_class:
        client = mock_client_class.return_value
        client.login = AsyncMock(return_value=None)
        client.get_summary_info = AsyncMock(return_value=MOCK_SUMMARY_INFO)
        client.get_channel = AsyncMock(return_value=MOCK_CHANNEL)
        client.get_ndi_sources = AsyncMock(return_value=MOCK_NDI_SOURCES)
        client.close = AsyncMock(return_value=None)
        client.set_channel = AsyncMock(return_value={"status": 0})
        yield client


@pytest.fixture
def mock_magewell_client_init() -> Generator[AsyncMock]:
    """Mock MagewellClient in __init__.py for integration setup tests."""
    with patch(
        "custom_components.magewell.MagewellClient",
        autospec=True,
    ) as mock_client_class:
        client = mock_client_class.return_value
        client.login = AsyncMock(return_value=None)
        client.get_summary_info = AsyncMock(return_value=MOCK_SUMMARY_INFO)
        client.get_channel = AsyncMock(return_value=MOCK_CHANNEL)
        client.get_ndi_sources = AsyncMock(return_value=MOCK_NDI_SOURCES)
        client.close = AsyncMock(return_value=None)
        client.set_channel = AsyncMock(return_value={"status": 0})
        _mock_output_methods(client)
        yield client


async def setup_integration(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Set up the Magewell integration for testing."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()


# Output-side responses, shaped like a Pro Convert NDI to HDMI on firmware
# 1.2.213 (get-caps, get-video-mode, get-supported-video-modes, ...).
MOCK_CAPS = {
    "status": 0,
    "has-input": False,
    "has-output": True,
    "has-output-edid": True,
    "has-output-state": True,
    "max-output-width": 4096,
    "max-output-height": 2160,
}

ASPECT_4_3 = 1.33333337
ASPECT_16_9 = 1.77777779


def _mode(width, height, rate, aspect, interlaced=False, pref=False, curr=False) -> dict:
    """Build one get-supported-video-modes entry."""
    return {
        "width": width,
        "height": height,
        "interlaced": interlaced,
        "field-rate": rate,
        "aspect-ratio": aspect,
        "pref-mode": pref,
        "curr-mode": curr,
    }


MOCK_VIDEO_MODES = [
    _mode(1920, 1080, 6000, ASPECT_16_9, pref=True),
    _mode(1920, 1080, 5994, ASPECT_16_9),
    _mode(1920, 1080, 5994, ASPECT_16_9, interlaced=True),
    _mode(1280, 720, 6000, ASPECT_16_9),
    _mode(720, 480, 5994, 1.5),
    _mode(720, 480, 5994, ASPECT_4_3),
    _mode(720, 480, 5994, ASPECT_16_9, curr=True),
]

MOCK_VIDEO_MODE = {
    "width": 720,
    "height": 480,
    "interlaced": False,
    "field-rate": 5994,
    "aspect-ratio": ASPECT_16_9,
}

MOCK_VIDEO_FORMAT = {"color-format": "yuv422", "quant-range": "limited"}

MOCK_VIDEO_CONFIG = {
    "show-title": True,
    "show-tally": False,
    "show-vu-meter": False,
    "vu-meter-mode": "none",
    "show-center-cross": False,
    "follow-input-mode": False,
    "safe-area-mode": "none",
    "ident-mode": "none",
    "ident-text": "",
    "h-flip": False,
    "v-flip": False,
    "switch-mode": "keep-last",
    "deinterlace-mode": "bob",
    "ar-convert-mode": "windowbox",
}

# EDID of a Toshiba TV ("TOSHIBA-TV" in the 0xFC monitor name descriptor).
MOCK_EDID = (
    "AP///////wBSYgYCAQEBAf8TAQOAWTJ4CvCdo1VJmyYPR0ohCACBgIvAAQEBAQEBAQEBAQEBAjqAGHE4LUBYLEUAdvIxAAAeZiFQsFEAGzBA"
    "cDYAdvIxAAAeAAAA/ABUT1NISUJBLVRWCiAgAAAA/QAXPQ9EDwAKICAgICAgASQCAyNxSZABAgMEBQYHICMJBweDAQAAbAMMACAAAADAFRUf"
    "HwEdgBhxHBYgWCwlAHbyMQAAngEdAHJR0B4gbihVAHbyMQAAHowK0Iog4C0QED6WAHbyMQAAGIwKoBRR8BYAJnxDAHbyMQAAmAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAbg=="
)


def _mock_output_methods(client: AsyncMock) -> None:
    """Give a mocked client the output-side methods of an NDI to HDMI unit."""
    client.get_caps = AsyncMock(return_value=dict(MOCK_CAPS))
    client.get_hdmi_output = AsyncMock(return_value=True)
    client.set_hdmi_output = AsyncMock(return_value={"status": 0})
    client.get_video_mode = AsyncMock(side_effect=lambda: dict(MOCK_VIDEO_MODE))
    client.get_supported_video_modes = AsyncMock(side_effect=lambda: [dict(m) for m in MOCK_VIDEO_MODES])
    client.set_video_mode = AsyncMock(return_value={"status": 0})
    client.get_video_format = AsyncMock(side_effect=lambda: dict(MOCK_VIDEO_FORMAT))
    client.set_video_format = AsyncMock(return_value={"status": 0})
    client.get_video_config = AsyncMock(side_effect=lambda: dict(MOCK_VIDEO_CONFIG))
    client.set_video_config = AsyncMock(return_value={"status": 0})
    client.reset_video_config = AsyncMock(return_value={"status": 0})
    client.get_output_edid = AsyncMock(return_value=MOCK_EDID)
    client.reboot = AsyncMock(return_value={"status": 0})


# get-summary-info as firmware 1.2.213 on an NDI to HDMI unit reports it:
# serial-no / fw-version / model rather than the keys in MOCK_SUMMARY_INFO.
MOCK_SUMMARY_INFO_FW12 = {
    "status": 0,
    "device": {
        "name": "Pro Convert",
        "model": "NDI to HDMI",
        "product-id": 1040,
        "serial-no": "B410250812869",
        "hw-revision": "B",
        "fw-version": "1.2.213",
        "output-state": "connected",
        "cpu-usage": 26.32,
        "core-temp": 47.73,
        "up-time": 1022,
    },
    "ndi": {
        "name": "IMAC (Stream Content)",
        "url": "",
        "connected": True,
        "video-width": 1920,
        "video-height": 1080,
        "video-field-rate": 30.0,
    },
}
