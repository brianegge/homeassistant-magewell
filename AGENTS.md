# AGENTS.md -- Development Guide for AI Agents

This is a Home Assistant custom integration for Magewell Pro Convert NDI decoders.

## Project structure

```
custom_components/magewell/
├── __init__.py        # Entry setup/teardown, creates client + coordinator
├── api.py             # MagewellClient -- async HTTP client for the device API
├── config_flow.py     # UI config flow: user, DHCP discovery, reauth, reconfigure
├── coordinator.py     # DataUpdateCoordinator -- polls device on interval
├── const.py           # Constants (domain, defaults, platform list)
├── sensor.py          # 4 sensors + MagewellEntity base class
├── binary_sensor.py   # NDI Connected binary sensor
├── select.py          # NDI source, output resolution, color format and video-config selects
├── switch.py          # HDMI output and boolean video-config switches
├── button.py          # Restart and Reset video settings buttons
├── manifest.json      # HA integration metadata
└── strings.json       # Translatable UI strings
```

## Architecture

### Data flow

1. `__init__.py` creates a `MagewellClient` and `MagewellCoordinator` per config entry
2. The coordinator polls the device at the configured interval (default 30s) calling `get-summary-info`, `get-channel`, `get-ndi-sources` and, on models with an output, the output methods (see "Output settings" below)
3. All entity platforms (`sensor`, `binary_sensor`, `select`, `switch`, `button`) read from `coordinator.data`
4. Selects, switches and buttons write back to the device through `MagewellClient` (`set_channel()`, `set_video_mode()`, `set_video_config()`, ...)

### Key classes

- **`MagewellClient`** (`api.py`) -- async HTTP client using `aiohttp`. Handles login with MD5 password hashing, session management with automatic re-login on expiry, and persistent TCP connections with keepalive.
- **`MagewellCoordinator`** (`coordinator.py`) -- standard HA `DataUpdateCoordinator`. Returns a dict with keys: `summary`, `channel`, `ndi_sources`.
- **`MagewellEntity`** (`sensor.py`) -- base `CoordinatorEntity` subclass providing shared `device_info` for all entities. All entity classes inherit from this.

### Device API

The device exposes an HTTP API at `http://<host>/mwapi` using GET requests with query parameters. Key methods:

| API method | Purpose |
|------------|---------|
| `login` | Authenticate (params: `id`, `pass` as MD5 hash) |
| `get-summary-info` | Device status, NDI state, CPU, temperature |
| `get-channel` | Current active NDI source |
| `get-ndi-sources` | All discovered NDI sources on the network |
| `set-channel` | Switch NDI input (params: `name=<source>`, `ndi-name=true` — the source goes in `name`, not `ndi-name`) |
| `list-channels` | Saved preset channels |
| `get-caps` | Model capabilities (`has-output`, `has-output-edid`, `has-output-state`, ...) |
| `get-hdmi-output` / `set-hdmi-output` | HDMI output on/off (`enabled=true\|false`) |
| `get-supported-video-modes` | Output modes: `width`, `height`, `interlaced`, `field-rate` (Hz x 100), `aspect-ratio`, `pref-mode`, `curr-mode` |
| `get-video-mode` / `set-video-mode` | Active output mode; set takes `width`, `height`, `aspect-ratio`, `field-rate`, `interlaced` exactly as listed |
| `get-video-format` / `set-video-format` | `color-format` (`rgb`, `yuv444`, `yuv422`) and `quant-range` (`full`, `limited`; YUV is limited only) |
| `get-video-config` / `set-video-config` / `reset-video-config` | Overlays, flips, `switch-mode`, `ar-convert-mode`, `safe-area-mode`, `deinterlace-mode`, `follow-input-mode`, ... (set one `key=value` at a time) |
| `get-output-edid` | Base64 EDID of the attached display (no `data` when there is none) |
| `reboot` | Reboot the device |

### Output settings

The coordinator reads `get-caps` once, then on every poll fetches the output methods through `MagewellCoordinator._optional`, which turns `MagewellUnsupportedMethodError` into `None` and stops asking for that method. Platforms create output entities only for keys that came back non-`None` (and video-config entities only for keys present in `get-video-config`). Writes go through `MagewellEntity._async_device_call`, which maps `MagewellApiError` to `HomeAssistantError`, patches `coordinator.data` optimistically and requests a refresh; the device reflects a write on the very next read.

Authentication uses cookie-based sessions. The client automatically re-logs in when a request returns a non-zero status.

Different firmware generations implement different method sets (e.g. firmware 1.2.x has no `set-name` or network-config methods but adds `get-caps`, `get-hdmi-output`, `export-channels`/`import-channels`). A method the firmware does not implement is answered with an HTML body (e.g. `<h1>Unauthorized</h1>Unknown method`) instead of JSON; `MagewellClient` maps that to `MagewellUnsupportedMethodError` (a `MagewellApiError` subclass), so never assume a method exists — catch that error when calling anything optional.

### Error handling

- `MagewellApiError` -- base exception for connection/API errors
- `MagewellAuthError` -- authentication failures (subclass of above)
- `MagewellUnsupportedMethodError` -- method not implemented by this firmware (subclass of above)
- The coordinator wraps API errors in `UpdateFailed` for HA's retry logic

## Conventions

- Follows standard Home Assistant custom component patterns
- Uses `has_entity_name = True` -- entity names are relative to the device name
- Diagnostic entities (CPU, temperature) use `EntityCategory.DIAGNOSTIC`
- Unique IDs follow the pattern `{entry_id}_{entity_key}`
- No external Python dependencies beyond what HA provides (`aiohttp`)
- Config entries are keyed by the device's Ethernet MAC (`ethernet.mac-addr` in `get-summary-info`, normalized by `api.summary_mac`). Entries created before DHCP discovery were keyed by their host string; `async_setup_entry` re-keys them to the MAC on the first successful refresh, and the DHCP step also matches them by resolving their host. The user step falls back to the host if the device reports no MAC

## Common tasks

### Adding a new sensor

1. Create a new class in `sensor.py` (or `binary_sensor.py`) inheriting from `MagewellEntity` and the appropriate HA entity class
2. Set `_attr_unique_id`, `_attr_name`, and any device class / unit attributes
3. Implement `native_value` (or `is_on` for binary sensors) reading from `self.coordinator.data`
4. Register it in the `async_setup_entry` function of the same file

### Adding a new API method

1. Add the method to `MagewellClient` in `api.py` using `self._call("method-name")`
2. If it's needed on every poll, add the call to `MagewellCoordinator._async_update_data()` and store the result in the returned dict
3. Access it from entities via `self.coordinator.data["your_key"]`

### Adding a new entity platform

1. Create a new file (e.g., `button.py`, `switch.py`)
2. Add the platform name to the `PLATFORMS` list in `const.py`
3. Implement `async_setup_entry` following the pattern in existing platform files

## Testing

Automated tests live in `tests/` (pytest with `pytest-homeassistant-custom-component`; see `requirements.test.txt`). Run them with `pytest`. To test manually:

1. Copy `custom_components/magewell/` into a Home Assistant dev environment
2. Add the integration via the UI with a real Magewell device on the network
3. Verify entities appear and update correctly in Developer Tools > States
