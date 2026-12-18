# Support Documentation — Troubleshooting Connectivity & Offline Devices

## NovaHub Pro Shows "Offline" in NovaApp
If your NovaHub Pro shows as **Offline** in the NovaApp, follow these steps in order:
1. **Check the Front LED**:
   - **No light**: Verify the USB-C cable and 20W power adapter are firmly seated and the wall outlet has power.
   - **Slow Blinking Amber**: The hub cannot reach your Wi-Fi router. Check if your Wi-Fi password changed or if the router is down.
   - **Fast Blinking Red**: Local network error or DNS failure.
2. **Verify Router Settings**:
   - NovaHub Pro supports both **2.4 GHz and 5 GHz Wi-Fi**, using WPA2 or WPA3-Personal. Enterprise RADIUS networks (WPA2-Enterprise) and captive portals are not supported.
   - Ensure outbound ports **443 (HTTPS)** and **8883 (MQTT over TLS)** are not blocked by a router firewall or Pi-hole/AdGuard DNS filter.
3. **Power Cycle**: Unplug the hub for 15 seconds and plug it back in. Wait 90 seconds for it to return to **Solid White**.
4. **Test with Ethernet**: Connect the included Cat6 cable directly to your router. If it comes online via Ethernet, perform a **5-second Network Reset** to reconfigure Wi-Fi.

## Sensors Keep Disconnecting or Showing "Low Battery"
- **Battery check**: Most NovaSensor units use a **CR2450** or **CR2032** coin cell battery lasting 12–18 months. Cold rooms (below 5°C) temporarily reduce coin-cell voltage and can trigger false Low Battery alerts.
- **Mesh signal strength**: Zigbee and Thread devices form a mesh network, but **battery-powered sensors do not act as repeaters**. Mains-powered devices (such as NovaPlug Smart Outlets) act as mesh repeaters. Place at least one powered repeater halfway between distant sensors and the NovaHub Pro.
- **Wi-Fi Channel Interference**: Zigbee Channel 15 or 20 overlaps least with 2.4 GHz Wi-Fi Channels 1 and 11. You can switch the Zigbee channel in **NovaApp > Hub Settings > Radio & Mesh**.

## Firmware Update Stuck on Solid Purple
An OTA firmware update normally completes in **3 to 6 minutes**. If the LED stays **Solid Purple** for more than **15 minutes**:
1. Do not perform a factory reset immediately.
2. Check if the hub responds in the NovaApp under **Hub Settings > Diagnostics**.
3. If unresponsive after 20 minutes, perform a **Soft Reboot** (unplug for 10 seconds and reconnect). The hub uses dual-partition A/B firmware and will automatically roll back to the previous healthy firmware version if an update was interrupted.
