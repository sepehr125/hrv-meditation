"""CLI utilities for testing BLE connection."""

import asyncio

from hrv.ble import BLEHeartRateClient, scan_for_heart_rate_devices
from hrv.ble.client import ConnectionState


async def test_scan():
    """Scan for heart rate devices."""
    print("Scanning for heart rate devices...")
    devices = await scan_for_heart_rate_devices(timeout=5.0)

    if not devices:
        print("No devices found.")
        return

    print(f"\nFound {len(devices)} device(s):\n")
    for d in devices:
        hr_icon = " [HR]" if d.has_heart_rate_service else ""
        print(f"  {d.name:30} | {d.address} | RSSI: {d.rssi}{hr_icon}")


async def test_connect():
    """Connect to HeartMath and stream data."""
    print("Scanning for HeartMath device...")
    devices = await scan_for_heart_rate_devices(timeout=5.0, name_filter="HeartMath")

    hr_devices = [d for d in devices if d.has_heart_rate_service]
    if not hr_devices:
        print("No HeartMath device found!")
        return

    device = hr_devices[0]
    print(f"Found: {device.name} ({device.address})")

    def on_hr(data):
        rr_str = " ".join(f"{r:.0f}" for r in data.rr_intervals) or "—"
        print(f"HR: {data.heart_rate:3d} BPM | RR: {rr_str}")

    def on_state(state: ConnectionState, msg: str | None):
        print(f"[{state.name}] {msg or ''}")

    client = BLEHeartRateClient(on_heart_rate=on_hr, on_state_change=on_state)

    if await client.connect(device.address, device.name):
        info = client.device_info
        if info:
            print(f"MTU: {info.mtu}, Battery: {info.battery_level}%")

        print("\nStreaming for 30 seconds (Ctrl+C to stop)...\n")
        try:
            # Start streaming in background
            stream_task = asyncio.create_task(client.start_streaming())
            await asyncio.sleep(30)
            await client.stop_streaming()
            await stream_task
        except asyncio.CancelledError:
            pass
        finally:
            await client.disconnect()


def main():
    """Run the CLI test."""
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "scan":
        asyncio.run(test_scan())
    else:
        asyncio.run(test_connect())


if __name__ == "__main__":
    main()
