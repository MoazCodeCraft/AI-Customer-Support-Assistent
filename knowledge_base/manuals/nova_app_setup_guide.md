# NovaApp Mobile & Desktop Guide

## Supported Platforms & Minimum Requirements
- **iOS / iPadOS**: Version 16.0 or newer
- **Android**: Version 12.0 or newer with Bluetooth LE enabled for initial hub onboarding
- **Web Dashboard**: Latest Chrome, Firefox, Safari, or Edge at `app.novatech.example`

## Pairing Smart Sensors (NovaSensor Motion, Door/Window, Temp)
1. Ensure your NovaHub Pro LED is **Solid White**.
2. In NovaApp, open **Devices > + Add Device > Sensor**.
3. Pull the battery insulating tab on the sensor (or hold its pairing button for 3 seconds until its tiny LED blinks green).
4. Place the sensor within **3 meters (10 feet)** of the NovaHub Pro during initial pairing; once paired, you may mount it anywhere within Zigbee/Thread range (up to 25 meters indoors).

## Setting Up Automations & Schedules
In NovaApp, tap the **Automations** tab and select **Create Rule**:
- **Triggers**: Time of day, sunrise/sunset, sensor state change (e.g., Motion Detected), or geofencing arrival/departure.
- **Conditions**: Optional rules such as "Only between 10:00 PM and 6:00 AM" or "Only when Away Mode is active".
- **Actions**: Toggle smart plugs/lights, send push notifications, or trigger a webhook.

Automations stored as **Local Execution** run directly on the NovaHub Pro and continue working even if your internet connection drops. Cloud-dependent actions (push alerts, email, external webhooks) require an active internet connection.
