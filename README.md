# Magewell Pro Convert for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

A Home Assistant custom integration for [Magewell Pro Convert](https://www.magewell.com/products/pro-convert) NDI decoders. Monitor device health, NDI connection state, and switch NDI inputs directly from the Home Assistant UI, and change the video output settings that otherwise need the device's web UI.

## Features

- **NDI Source Select** -- dropdown of discovered NDI sources on the network; selecting one switches the decoder's input
- **NDI Source sensor** -- currently active NDI source name with resolution and IP attributes
- **NDI Connected binary sensor** -- on/off connectivity status
- **Status sensor** -- device health (`ok`/`error`) with firmware and uptime attributes
- **CPU Usage / Core Temperature** -- diagnostic sensors for device health monitoring
- **Output controls** -- HDMI output on/off, output resolution, color format and quantization range, overlays (source name, tally, center cross), flips, follow-input, aspect-ratio conversion and what to show when the source is lost
- **Display sensors** -- whether a display is attached to the output and its name (read from the display's EDID)
- **Restart and Reset video settings buttons**

All entities are grouped under a single HA device with model, firmware, hardware revision, serial number, and a link to the device's web UI.

## Installation

### HACS (recommended)

1. Open HACS in Home Assistant
2. Go to **Integrations** > three-dot menu > **Custom repositories**
3. Add this repository URL and select **Integration** as the category
4. Search for and install **Magewell Pro Convert**
5. Restart Home Assistant

### Manual

Copy `custom_components/magewell/` into your Home Assistant `config/custom_components/` directory and restart.

## Configuration

Magewell devices on the network are discovered automatically by their MAC
address (Magewell's `D0:C8:57` prefix) when they request a DHCP lease or
appear in Home Assistant's network scan. A discovered device shows up under
**Settings > Devices & Services**; select **Add** and enter its username and
password. Devices that are already configured are not offered again.

To add a device by hand:

1. Go to **Settings > Devices & Services > Add Integration**
2. Search for **Magewell Pro Convert**
3. Enter the following:

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| Host | Yes | -- | IP address of your Magewell device |
| Username | No | `Admin` | Device username |
| Password | Yes | -- | Device password |
| Scan interval | No | `30` | Polling interval in seconds (10--300) |

## Entities

| Entity | Type | State | Attributes |
|--------|------|-------|------------|
| Status | `sensor` | `ok` / `error` | `device_name`, `firmware`, `uptime` |
| NDI Source | `sensor` | source name | `connected`, `video_resolution`, `ip_addr` |
| NDI Connected | `binary_sensor` | on / off | `ndi_source`, `video_resolution` |
| NDI Source Select | `select` | current source | options = discovered NDI sources |
| CPU Usage | `sensor` | percentage | *(diagnostic)* |
| Core Temperature | `sensor` | °C | *(diagnostic)* |
| Display Connected | `binary_sensor` | on / off | *(diagnostic)* display attached to the output |
| Display Name | `sensor` | monitor name from the EDID, e.g. `TOSHIBA-TV` | `manufacturer`, `product_code` *(diagnostic)* |
| HDMI Output | `switch` | on / off | *(config)* |
| Output Resolution | `select` | e.g. `1920x1080p60`, `1920x1080i59.94`, `720x480p59.94 (16:9)` | `preferred_mode`; options = modes the device and display support *(config)* |
| Color Format | `select` | `rgb` / `yuv444` / `yuv422` | *(config)* |
| Quantization Range | `select` | `full` / `limited` | *(config)* |
| Source Name Overlay | `switch` | on / off | shows the NDI source name and resolution on the output *(config)* |
| Tally Indicators | `switch` | on / off | *(config)* |
| Center Cross | `switch` | on / off | *(config)* |
| Follow Input Resolution | `switch` | on / off | *(config)* |
| Horizontal Flip / Vertical Flip | `switch` | on / off | *(config, disabled by default)* |
| Display After Source Lost | `select` | `blank` / `keep_last` | *(config)* |
| Aspect Ratio Conversion | `select` | `windowbox` (letterbox/pillarbox) / `full` / `zoom` | *(config)* |
| Safe Area | `select` | `none` / `4_3` / `80_percent` / `square` | *(config, disabled by default)* |
| Deinterlace Mode | `select` | `bob` / `weave` | *(config, disabled by default)* |
| Restart | `button` | -- | reboots the device *(config)* |
| Reset Video Settings | `button` | -- | restores the overlay/flip/AR settings to defaults *(config, disabled by default)* |

### Which models get the output entities

The output entities are created from what the device reports at setup:

- They need `has-output` in `get-caps` (firmware without `get-caps` is assumed to have an output).
- Each entity also needs its API method: a firmware that answers "Unknown method" (for example `get-hdmi-output` and `get-video-format` on an NDI to AIO with firmware 1.1.634) simply does not get that entity.
- Video-config switches and selects appear only for settings that `get-video-config` returns (firmware 1.1.x has no `follow-input-mode`).
- Display Connected needs `has-output-state`; Display Name needs `has-output-edid`. It is unknown while no display is attached.

Choosing a YUV color format also sets the quantization range to limited, as the device web UI does; full range is only accepted with RGB. Settings changed in Home Assistant show immediately and are confirmed with a poll right after the change.

## Data updates

The integration polls the Magewell device over its local HTTP API (`http://<host>/mwapi`) at the configured scan interval (default: 30 seconds, range: 10--300 seconds). Each poll fetches the device summary (status, CPU, temperature, NDI and output state), current channel and discovered NDI sources, and, on models with an output, the output mode and supported modes, HDMI output state, color format, video settings and the attached display's EDID. Capabilities (`get-caps`) are read once at setup. Authentication uses MD5-hashed credentials over a persistent TCP connection. All communication is local; no cloud services or external dependencies are required.

## Supported devices

- **Magewell Pro Convert** NDI decoder family, including:
  - Pro Convert for NDI to HDMI
  - Pro Convert for NDI to SDI
  - Pro Convert for NDI to HDMI 4K
  - Pro Convert for NDI to AIO
- Any Magewell device exposing the `/mwapi` HTTP management API with firmware supporting `get-summary-info`, `get-channel`, `get-ndi-sources`, and `set-channel` methods.

## Known limitations

- **Discovery is DHCP-only**: the devices do not advertise an mDNS/Zeroconf or SSDP service, so discovery relies on Home Assistant seeing their DHCP traffic or MAC address. Any device with Magewell's MAC prefix is offered, including Magewell products this integration does not support; ignore those.
- **HTTP only**: The device API does not support HTTPS. Credentials are sent as MD5 hashes, not plaintext, but traffic is unencrypted.
- **Single session**: The device supports a limited number of concurrent HTTP sessions. If you have the web UI open, polling may occasionally fail.
- **NDI source list latency**: Discovered NDI sources are refreshed each polling cycle. New sources may take up to one scan interval to appear.
- **CPU Usage and Core Temperature** are disabled by default since they are primarily diagnostic; enable them in the entity settings if needed.

## Use cases

- **Broadcast monitoring**: Display the active NDI source, connection status, and device health on a Home Assistant dashboard for at-a-glance production monitoring.
- **Automated source switching**: Use automations to switch NDI inputs based on schedules, triggers from other integrations, or manual dashboard controls.
- **Health alerting**: Send notifications when the device status changes to `error`, the NDI connection drops, or CPU/temperature exceed thresholds.
- **Multi-device management**: Add multiple Magewell Pro Convert devices to monitor and control an entire NDI decoder fleet from a single dashboard.

## Automation examples

**Notify when NDI connection drops:**
```yaml
automation:
  - alias: "Magewell NDI disconnected alert"
    trigger:
      - platform: state
        entity_id: binary_sensor.magewell_ndi_connected
        to: "off"
    action:
      - service: notify.notify
        data:
          title: "Magewell Alert"
          message: "NDI source disconnected on {{ trigger.to_state.attributes.friendly_name }}"
```

**Switch NDI source on schedule:**
```yaml
automation:
  - alias: "Switch to Camera 2 at noon"
    trigger:
      - platform: time
        at: "12:00:00"
    action:
      - service: select.select_option
        target:
          entity_id: select.magewell_ndi_source_select
        data:
          option: "Camera 2"
```

## Troubleshooting

- **Cannot connect during setup**: Verify the device IP is correct and reachable. Try accessing `http://<host>/mwapi?method=login&id=Admin&pass=<md5hash>` in a browser.
- **Invalid auth**: Confirm the username and password match the device's web UI credentials. The default username is `Admin`.
- **Entities show unavailable**: The device may have rebooted or lost network connectivity. Check the device's web UI. If the issue persists, the integration will create a repair issue after 5 consecutive failures.
- **NDI source list is empty**: The decoder may not see any NDI sources on the network. Verify NDI traffic can reach the device (multicast/unicast routing).
- **Stale data after changing settings on the device web UI**: Changes made outside Home Assistant are picked up on the next poll cycle. Reduce the scan interval or manually trigger a refresh.

## Removal

1. Go to **Settings > Devices & Services**
2. Find the **Magewell Pro Convert** integration and click on it
3. Click the three-dot menu on the device entry and select **Delete**
4. If installed via HACS, open HACS > **Integrations**, find **Magewell Pro Convert**, and click **Remove**
5. If installed manually, delete the `custom_components/magewell/` directory
6. Restart Home Assistant

## Migration from shell script

If you previously used the `magewell_status.sh` + `command_line` sensor approach:

1. Install this integration via HACS or manually
2. Restart Home Assistant and add the integration via the UI
3. Remove from `configuration.yaml`:
   - The `command_line` sensor for Magewell Status
   - The `template` binary sensor for Magewell NDI Connected
   - The `template` sensor for Magewell NDI Source
4. Delete `scripts/magewell_status.sh`
5. Restart Home Assistant
6. Update any dashboard cards or automations to use the new entity IDs

## License

MIT -- see [LICENSE](LICENSE) for details.
