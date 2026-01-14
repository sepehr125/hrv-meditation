"""BLE device scanner for discovering heart rate monitors."""

import asyncio
from dataclasses import dataclass

from bleak import BleakScanner
from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData


# Standard BLE Heart Rate Service UUID
HEART_RATE_SERVICE_UUID = "0000180d-0000-1000-8000-00805f9b34fb"


@dataclass
class DiscoveredDevice:
    """A discovered BLE device with heart rate service."""

    name: str
    address: str
    rssi: int
    has_heart_rate_service: bool


async def scan_for_heart_rate_devices(
    timeout: float = 5.0,
    name_filter: str | None = "HeartMath",
) -> list[DiscoveredDevice]:
    """
    Scan for BLE devices with Heart Rate service.

    Args:
        timeout: Scan duration in seconds
        name_filter: Optional name substring to filter devices (case-insensitive)

    Returns:
        List of discovered devices, sorted by signal strength (strongest first)
    """
    discovered: dict[str, DiscoveredDevice] = {}

    def detection_callback(device: BLEDevice, adv_data: AdvertisementData) -> None:
        # Check for heart rate service
        has_hr = HEART_RATE_SERVICE_UUID in (adv_data.service_uuids or [])

        # Apply name filter
        name = device.name or "Unknown"
        if name_filter and name_filter.lower() not in name.lower():
            if not has_hr:  # Still include if it has HR service
                return

        # Update or add device (keep strongest signal)
        if device.address not in discovered or adv_data.rssi > discovered[device.address].rssi:
            discovered[device.address] = DiscoveredDevice(
                name=name,
                address=device.address,
                rssi=adv_data.rssi,
                has_heart_rate_service=has_hr,
            )

    scanner = BleakScanner(detection_callback=detection_callback)
    await scanner.start()
    await asyncio.sleep(timeout)
    await scanner.stop()

    # Sort by RSSI (strongest first) and prioritize devices with HR service
    devices = sorted(
        discovered.values(),
        key=lambda d: (not d.has_heart_rate_service, -d.rssi),
    )

    return devices


async def find_heartmath_device(timeout: float = 5.0) -> DiscoveredDevice | None:
    """
    Find a HeartMath device specifically.

    Args:
        timeout: Scan duration in seconds

    Returns:
        The HeartMath device if found, None otherwise
    """
    devices = await scan_for_heart_rate_devices(timeout=timeout, name_filter="HeartMath")

    for device in devices:
        if device.has_heart_rate_service:
            return device

    return None
