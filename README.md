# TP-Link Deco Manager

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/release/SEU_USUARIO/ha-deco-manager.svg)](https://github.com/SEU_USUARIO/ha-deco-manager/releases)

Home Assistant integration for TP-Link Deco mesh routers with **internet access blocking** per device.

## Features

- 📡 **Device Trackers** — all connected clients with IP, speed, mesh node, connection type
- 🔀 **Switch per device** — toggle internet access (block/unblock) directly from the dashboard
- 📊 **Sensors per Deco node** — online/offline status, model, firmware version
- 🔄 **Local polling** — no cloud dependency, direct communication with the router
- 🌐 **Multi-node mesh** — supports 2, 3 or more Deco nodes

## Tested devices

| Model | Hardware | Firmware |
|-------|----------|----------|
| Deco M4R | 4.0 | 1.1.2 Build 20231227 |
| Deco M4R | 2.0 | 1.8.2 Build 20251027 |

## Installation

### Via HACS (recommended)

1. Open HACS → Integrations → Custom repositories
2. Add `https://github.com/SEU_USUARIO/ha-deco-manager` as **Integration**
3. Search for "TP-Link Deco Manager" and install
4. Restart Home Assistant

### Manual

Copy the `custom_components/deco_manager` folder to your `config/custom_components/` directory and restart.

## Configuration

1. Go to **Settings → Devices & Services → Add Integration**
2. Search for **TP-Link Deco Manager**
3. Enter:
   - **Host**: your Deco IP (e.g. `http://192.168.68.1`)
   - **Username**: `admin`
   - **Password**: your TP-Link owner account password
   - **Poll interval**: how often to refresh (default: 30s)

> ⚠️ Use the **owner** account credentials, not a manager account.

## Entities created

For each connected client:
- `device_tracker.<name>` — home/not_home with IP, speed, mesh node attributes
- `switch.<name>_access` — ON = internet allowed, OFF = blocked

For each Deco node:
- `sensor.deco_<name>` — online/offline with model and firmware attributes

## Dashboard example

```yaml
type: custom:mushroom-template-card
primary: "{{ state_attr(entity, 'friendly_name') }}"
secondary: "{{ state_attr(entity, 'ip') }} | {{ state_attr(entity, 'deco_node') }}"
icon: mdi:wifi
icon_color: "{{ 'green' if is_state(entity, 'on') else 'red' }}"
entity: switch.my_device_access
tap_action:
  action: toggle
  confirmation:
    text: "Toggle internet access for this device?"
```

## License

MIT
