"""Tests for the Magewell API client."""

from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest

from custom_components.magewell.api import (
    MagewellApiError,
    MagewellAuthError,
    MagewellClient,
    MagewellUnsupportedMethodError,
    summary_mac,
)


@pytest.fixture
def client() -> MagewellClient:
    """Return a MagewellClient instance."""
    return MagewellClient("192.168.1.100", "Admin", "password")


def _mock_response(data: dict):
    """Create a mock aiohttp response context manager."""
    response = AsyncMock()
    response.json = AsyncMock(return_value=data)
    cm = AsyncMock()
    cm.__aenter__ = AsyncMock(return_value=response)
    cm.__aexit__ = AsyncMock(return_value=None)
    return cm


async def test_login_success(client: MagewellClient) -> None:
    """Test successful login."""
    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(return_value=_mock_response({"status": 0}))
    client._session = mock_session
    client._logged_in = False

    await client.login()
    assert client._logged_in is True


async def test_login_auth_failure(client: MagewellClient) -> None:
    """Test login with wrong credentials raises MagewellAuthError."""
    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(return_value=_mock_response({"status": -1}))
    client._session = mock_session
    client._logged_in = False

    with pytest.raises(MagewellAuthError, match="Login failed"):
        await client.login()
    assert client._logged_in is False


async def test_login_connection_error(client: MagewellClient) -> None:
    """Test login when device is unreachable."""
    mock_session = MagicMock()
    mock_session.closed = False
    cm = AsyncMock()
    cm.__aenter__ = AsyncMock(side_effect=aiohttp.ClientError("Connection refused"))
    cm.__aexit__ = AsyncMock(return_value=None)
    mock_session.get = MagicMock(return_value=cm)
    client._session = mock_session
    client._logged_in = False

    with pytest.raises(MagewellApiError, match="Cannot connect"):
        await client.login()
    assert client._logged_in is False


async def test_call_success(client: MagewellClient) -> None:
    """Test a successful API call."""
    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(return_value=_mock_response({"status": 0, "data": "test"}))
    client._session = mock_session
    client._logged_in = True

    result = await client.get_summary_info()
    assert result == {"status": 0, "data": "test"}


async def test_call_relogin_on_session_expiry(client: MagewellClient) -> None:
    """Test automatic re-login when session expires."""
    expired_resp = _mock_response({"status": -1})
    success_resp = _mock_response({"status": 0, "data": "ok"})
    login_resp = _mock_response({"status": 0})

    call_count = 0

    def side_effect(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        # 1st call: expired summary, 2nd call: login, 3rd call: retry summary
        if call_count == 1:
            return expired_resp
        elif call_count == 2:
            return login_resp
        else:
            return success_resp

    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(side_effect=side_effect)
    client._session = mock_session
    client._logged_in = True

    result = await client.get_summary_info()
    assert result == {"status": 0, "data": "ok"}
    assert call_count == 3


async def test_call_connection_error(client: MagewellClient) -> None:
    """Test API call with connection error."""
    cm = AsyncMock()
    cm.__aenter__ = AsyncMock(side_effect=aiohttp.ClientError("timeout"))
    cm.__aexit__ = AsyncMock(return_value=None)

    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(return_value=cm)
    client._session = mock_session
    client._logged_in = True

    with pytest.raises(MagewellApiError, match="failed"):
        await client.get_summary_info()


async def test_get_ndi_sources(client: MagewellClient) -> None:
    """Test get_ndi_sources extracts source names."""
    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(
        return_value=_mock_response(
            {
                "status": 0,
                "sources": [
                    {"name": "Camera 1"},
                    {"name": "Camera 2"},
                    {"other": "no name key"},
                ],
            }
        )
    )
    client._session = mock_session
    client._logged_in = True

    result = await client.get_ndi_sources()
    assert result == ["Camera 1", "Camera 2"]


async def test_set_channel(client: MagewellClient) -> None:
    """Test set_channel sends the exact query the device accepts.

    The source goes in ``name`` with ``ndi-name=true`` (the shape get-channel
    returns). Sending the source as ``ndi-name`` is rejected with status 7.
    """
    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(return_value=_mock_response({"status": 0}))
    client._session = mock_session
    client._logged_in = True

    await client.set_channel("Camera 2")

    call_kwargs = mock_session.get.call_args
    assert call_kwargs[1]["params"] == {
        "method": "set-channel",
        "name": "Camera 2",
        "ndi-name": "true",
    }


def _mock_html_response(body: str):
    """Create a mock response whose body is not JSON (HTML error page)."""
    response = AsyncMock()
    response.json = AsyncMock(side_effect=ValueError("not json"))
    response.text = AsyncMock(return_value=body)
    cm = AsyncMock()
    cm.__aenter__ = AsyncMock(return_value=response)
    cm.__aexit__ = AsyncMock(return_value=None)
    return cm


async def test_call_unknown_method_html(client: MagewellClient) -> None:
    """Test an HTML 'Unknown method' body raises MagewellUnsupportedMethodError.

    Firmware 1.2.x answers unimplemented methods with an HTML body
    (e.g. "<h1>Unauthorized</h1>Unknown method") instead of JSON.
    """
    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(return_value=_mock_html_response("<h1>Unauthorized</h1>Unknown method"))
    client._session = mock_session
    client._logged_in = True

    with pytest.raises(MagewellUnsupportedMethodError, match="not supported"):
        await client._call("set-name", name="foo")


async def test_call_other_non_json_response(client: MagewellClient) -> None:
    """Test a non-JSON body without 'Unknown method' raises MagewellApiError."""
    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(return_value=_mock_html_response("<html>502 Bad Gateway</html>"))
    client._session = mock_session
    client._logged_in = True

    with pytest.raises(MagewellApiError, match="Non-JSON response"):
        await client.get_summary_info()


async def test_login_non_json_response(client: MagewellClient) -> None:
    """Test login with a non-JSON body raises MagewellApiError, not a decode error."""
    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(return_value=_mock_html_response("<html>oops</html>"))
    client._session = mock_session
    client._logged_in = False

    with pytest.raises(MagewellApiError, match="Non-JSON response"):
        await client.login()
    assert client._logged_in is False


async def test_list_channels(client: MagewellClient) -> None:
    """Test list_channels returns channel list."""
    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(
        return_value=_mock_response(
            {
                "status": 0,
                "channels": [{"name": "preset1"}, {"name": "preset2"}],
            }
        )
    )
    client._session = mock_session
    client._logged_in = True

    result = await client.list_channels()
    assert result == [{"name": "preset1"}, {"name": "preset2"}]


async def test_close(client: MagewellClient) -> None:
    """Test close cleans up session and connector."""
    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.close = AsyncMock()
    mock_connector = MagicMock()
    mock_connector.closed = False
    mock_connector.close = AsyncMock()

    client._session = mock_session
    client._connector = mock_connector
    client._logged_in = True

    await client.close()

    mock_session.close.assert_awaited_once()
    mock_connector.close.assert_awaited_once()
    assert client._session is None
    assert client._connector is None
    assert client._logged_in is False


async def test_close_already_closed(client: MagewellClient) -> None:
    """Test close when session is already closed."""
    client._session = None
    client._connector = None

    # Should not raise
    await client.close()


async def test_ensure_session_creates_new(client: MagewellClient) -> None:  # NOSONAR
    """Test _ensure_session creates a new session when none exists."""
    assert client._session is None

    with patch("aiohttp.TCPConnector") as mock_connector_cls, patch("aiohttp.ClientSession") as mock_session_cls:
        mock_session = MagicMock()
        mock_session.closed = False
        mock_session_cls.return_value = mock_session

        session = client._ensure_session()

        assert session is mock_session
        assert client._logged_in is False
        mock_connector_cls.assert_called_once()


async def test_call_retry_connection_error_after_relogin(client: MagewellClient) -> None:
    """Test API call fails when retry after re-login hits a connection error."""
    call_count = 0

    def side_effect(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # First call: expired session
            return _mock_response({"status": -1})
        elif call_count == 2:
            # Re-login succeeds
            return _mock_response({"status": 0})
        else:
            # Retry fails with connection error
            cm = AsyncMock()
            cm.__aenter__ = AsyncMock(side_effect=aiohttp.ClientError("timeout"))
            cm.__aexit__ = AsyncMock(return_value=None)
            return cm

    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(side_effect=side_effect)
    client._session = mock_session
    client._logged_in = True

    with pytest.raises(MagewellApiError, match="failed after re-login"):
        await client.get_summary_info()


async def test_call_retry_bad_status_after_relogin(client: MagewellClient) -> None:
    """Test API call fails when retry after re-login returns bad status."""
    call_count = 0

    def side_effect(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_response({"status": -1})
        elif call_count == 2:
            return _mock_response({"status": 0})
        else:
            return _mock_response({"status": -2})

    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(side_effect=side_effect)
    client._session = mock_session
    client._logged_in = True

    with pytest.raises(MagewellApiError, match="returned status"):
        await client.get_summary_info()


async def test_call_auto_login_when_not_logged_in(client: MagewellClient) -> None:
    """Test _call automatically logs in if not logged in."""
    call_count = 0

    def side_effect(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # login response
            return _mock_response({"status": 0})
        else:
            # actual API call response
            return _mock_response({"status": 0, "result": "data"})

    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.get = MagicMock(side_effect=side_effect)
    client._session = mock_session
    client._logged_in = False

    result = await client.get_channel()
    assert result == {"status": 0, "result": "data"}
    assert call_count == 2  # login + get-channel


@pytest.mark.parametrize(
    ("summary", "expected"),
    [
        ({"ethernet": {"mac-addr": "D0:C8:57:80:4B:50"}}, "d0:c8:57:80:4b:50"),
        ({"ethernet": {"mac-addr": "d0-c8-57-82-fc-ed"}}, "d0:c8:57:82:fc:ed"),
        ({"ethernet": {"mac-addr": "D0:C8:57"}}, None),
        ({"ethernet": {}}, None),
        ({"ethernet": None}, None),
        ({}, None),
    ],
)
def test_summary_mac(summary: dict, expected: str | None) -> None:
    """Test MAC extraction and normalization from get-summary-info."""
    assert summary_mac(summary) == expected
