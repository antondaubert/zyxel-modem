# 📡 Zyxel Modem Integration for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg?style=flat-square)](https://hacs.xyz/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=flat-square)](https://opensource.org/licenses/MIT)

A Home Assistant integration for **Zyxel modems** (tested with VMG4005-B50A). Monitor real-time upload and download speeds in Mbps directly from Home Assistant.

*If this integration saves you time, consider to [buy me a ☕](https://buymeacoffee.com/antondaubert).*

### Disclaimer
This is a **community-developed integration** for interoperability with Home Assistant. It is not affiliated with or supported by Zyxel Communications.

Provided "as-is" under the MIT License for personal, non-commercial use with devices you own. Use at your own risk.

**Tested only with VMG4005-B50A** - may work with other Zyxel modems but has not been verified.

---

## Current Features

- **Real-time Speed Monitoring** - Upload and download speeds in Mbps
- **System Information** - Model name, firmware version, and uptime
- **Configurable Update Interval** - Set custom polling interval (5-300 seconds, default 10 seconds)
- **Interface Selection** - Optionally filter by specific interface name
- **Automatic Interface Detection** - Intelligently selects the best WAN interface

*Have suggestions? Check out [Discussions](https://github.com/antondaubert/zyxel-modem/discussions)*

---

## Installation

### Prerequisites

- Home Assistant 2023.1 or newer
- Zyxel modem accessible on your network (typically at `192.168.1.1`)
- Modem admin credentials (username and password)

### HACS Installation

1. Ensure [HACS](https://hacs.xyz/) is installed
2. Navigate to HACS → Integrations
3. Click ⋮ → Custom repositories
4. Add: `https://github.com/antondaubert/zyxel-modem`
5. Category: Integration
6. Search for "Zyxel Modem" and install
7. Restart Home Assistant
8. Settings → Devices & Services → Add Integration → "Zyxel Modem"

### Manual Installation

1. Download the latest release
2. Copy `custom_components/zyxel_modem` to your Home Assistant `custom_components` directory
3. Restart Home Assistant
4. Settings → Devices & Services → Add Integration → "Zyxel Modem"

---

## Configuration

1. Go to **Settings** → **Devices & Services**
2. Click **Add Integration**
3. Search for **Zyxel Modem**
4. Enter your modem's IP address (default: `192.168.1.1`)
5. Enter your username (default: `admin`)
6. Enter your password (required)
7. Optionally adjust update interval and interface filter

The integration will create sensors for upload and download speeds.

---

## Available Sensors

### Speed Monitoring
- **Download Speed** (Mbps) - Current download rate
- **Upload Speed** (Mbps) - Current upload rate
- **Uptime** - System uptime in human-readable format

### Device Information
The following information is shown in the device info panel:
- **Model** - Device model name
- **Firmware Version** - Current firmware version

All speed sensors include the detected interface name as an attribute.

---

## Troubleshooting

### Authentication Fails
- Verify credentials by logging into the modem's web interface
- Check that the IP address is correct
- Ensure Home Assistant can reach the modem on the network

### No Data / Sensors Unavailable
- Verify the modem model is VMG4005-B50A (other models may not be compatible)
- Check Home Assistant logs for detailed error messages
- Ensure the modem is responding (try accessing web interface)

---

## Community & Support

- **Discussions**: Questions and ideas → [GitHub Discussions](https://github.com/antondaubert/zyxel-modem/discussions)
- **Issues**: Bug reports and feature requests → [GitHub Issues](https://github.com/antondaubert/zyxel-modem/issues)

---

## License

This project is licensed under the **MIT License** - see the [LICENSE](LICENSE) file for details.

---

*Stay connected! 📶*
