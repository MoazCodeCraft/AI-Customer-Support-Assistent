# NovaHub Pro — Official Product Manual

## Overview & Box Contents
The **NovaHub Pro (Model NH-300)** is a smart home and edge automation controller supporting Wi-Fi 6 (2.4 GHz / 5 GHz), Ethernet (1 Gbps), Zigbee 3.0, Thread, and Matter.
Inside the box:
- NovaHub Pro unit (NH-300)
- USB-C PD 20W Power Adapter & 1.8 m braided cable
- Cat6 Ethernet cable (1.5 m)
- Quick Start Card & wall-mount bracket with 2 screws

## LED Status Indicator Reference
The front ring LED communicates the current state of the NovaHub Pro:
- **Solid White**: Normal operation, connected to NovaCloud and local network.
- **Pulsing Blue**: Pairing mode active (ready for setup in the NovaApp or adding Zigbee/Matter devices).
- **Slow Blinking Amber**: Connecting to Wi-Fi or awaiting IP address via DHCP.
- **Fast Blinking Red**: Network error or firmware update failed; check Ethernet/Wi-Fi or power-cycle.
- **Solid Purple**: Booting up or installing an Over-The-Air (OTA) firmware update. **Do not unplug while solid purple.**

## First-Time Setup Instructions
1. Connect the NovaHub Pro to power using the included **20W USB-C PD adapter**. (Using underpowered third-party adapters below 15W may cause random reboots.)
2. Optionally plug the **Cat6 Ethernet cable** from your router into the hub's LAN port for wired reliability.
3. Wait ~45 seconds until the front LED changes from **Solid Purple** to **Pulsing Blue**.
4. Open the **NovaApp** (iOS 16+ or Android 12+), tap **+ Add Device > NovaHub Pro**, and scan the QR code on the bottom of the hub.
5. Follow the on-screen prompts to assign the hub to a room and connect it to Wi-Fi if not using Ethernet.

## Soft Reset vs. Factory Reset
- **Soft Reboot (preserves all devices and automations)**: Press and release the recessed **RESET** pinhole button once (1 second), or unplug power for 10 seconds and reconnect.
- **Network Reset (clears Wi-Fi credentials only)**: Hold the **RESET** button for **5 seconds** until the LED blinks Amber rapidly, then release. Re-pair Wi-Fi in the NovaApp.
- **Factory Reset (erases all pairings, scenes, and local settings)**: While powered on, press and hold the **RESET** button for **15 seconds** until the LED flashes Red 3 times and turns Solid Purple. Wait 2 minutes for reboot. You must re-add the hub in NovaApp afterwards.

## Power & Environmental Specifications
- Input Power: USB-C 5V/3A or 9V/2.22A (20W max)
- Operating Temperature: 0°C to 40°C (32°F to 104°F)
- Indoor use only; keep at least 30 cm away from microwave ovens or large metal enclosures to avoid 2.4 GHz interference.
- Maximum connected devices: up to **128 Zigbee/Thread devices** and **50 Wi-Fi/LAN integrations** per hub.
