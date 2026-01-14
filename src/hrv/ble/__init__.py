"""BLE (Bluetooth Low Energy) module for HeartMath device communication."""

from hrv.ble.parser import parse_heart_rate_data, HeartRateData
from hrv.ble.client import BLEHeartRateClient
from hrv.ble.scanner import scan_for_heart_rate_devices
from hrv.ble.gatt import (
    GATT_SERVICE_NAMES,
    GATT_CHAR_NAMES,
    DEVICE_INFO_CHARS,
    HEART_RATE_SERVICE_UUID,
    HEART_RATE_MEASUREMENT_UUID,
    BATTERY_LEVEL_UUID,
)

__all__ = [
    "parse_heart_rate_data",
    "HeartRateData",
    "BLEHeartRateClient",
    "scan_for_heart_rate_devices",
    "GATT_SERVICE_NAMES",
    "GATT_CHAR_NAMES",
    "DEVICE_INFO_CHARS",
    "HEART_RATE_SERVICE_UUID",
    "HEART_RATE_MEASUREMENT_UUID",
    "BATTERY_LEVEL_UUID",
]
