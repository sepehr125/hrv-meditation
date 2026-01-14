"""
Heart rate data parser for BLE Heart Rate Measurement characteristic.

This module contains pure functions for parsing raw BLE data,
making it fully testable without BLE hardware.
"""

import struct
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class HeartRateData:
    """Parsed heart rate measurement data."""

    heart_rate: int  # BPM
    rr_intervals: tuple[float, ...]  # RR intervals in milliseconds
    sensor_contact: bool | None  # None if not supported by device
    timestamp: datetime

    def to_dict(self) -> dict:
        """Convert to JSON-serializable dict."""
        return {
            "ts": self.timestamp.isoformat(),
            "hr": self.heart_rate,
            "rr": list(self.rr_intervals),
            "contact": self.sensor_contact,
        }


def parse_heart_rate_data(
    data: bytes | bytearray,
    timestamp: datetime | None = None,
) -> HeartRateData:
    """
    Parse heart rate measurement data according to BLE Heart Rate Profile spec.

    The first byte contains flags:
    - Bit 0: Heart rate format (0 = UINT8, 1 = UINT16)
    - Bit 1: Sensor contact status supported
    - Bit 2: Sensor contact detected
    - Bit 3: Energy expended present
    - Bit 4: RR-interval present

    Args:
        data: Raw bytes from Heart Rate Measurement characteristic (UUID 0x2A37)
        timestamp: Optional timestamp, defaults to now

    Returns:
        HeartRateData with parsed values

    Raises:
        ValueError: If data is too short or malformed
    """
    if len(data) < 2:
        raise ValueError(f"Data too short: expected at least 2 bytes, got {len(data)}")

    if timestamp is None:
        timestamp = datetime.now()

    flags = data[0]
    hr_format_16bit = bool(flags & 0x01)
    sensor_contact_supported = bool(flags & 0x02)
    sensor_contact_detected = bool(flags & 0x04)
    energy_expended_present = bool(flags & 0x08)
    rr_interval_present = bool(flags & 0x10)

    offset = 1

    # Parse heart rate value
    if hr_format_16bit:
        if len(data) < offset + 2:
            raise ValueError("Data too short for 16-bit heart rate")
        heart_rate = struct.unpack_from("<H", data, offset)[0]
        offset += 2
    else:
        heart_rate = data[offset]
        offset += 1

    # Skip energy expended field if present (2 bytes)
    if energy_expended_present:
        offset += 2

    # Parse RR intervals (there can be multiple per notification)
    rr_intervals: list[float] = []
    if rr_interval_present:
        while offset + 1 < len(data):
            # RR interval is in 1/1024 second units, convert to milliseconds
            rr_raw = struct.unpack_from("<H", data, offset)[0]
            rr_ms = (rr_raw / 1024.0) * 1000.0
            rr_intervals.append(rr_ms)
            offset += 2

    # Determine sensor contact status
    sensor_contact: bool | None = None
    if sensor_contact_supported:
        sensor_contact = sensor_contact_detected

    return HeartRateData(
        heart_rate=heart_rate,
        rr_intervals=tuple(rr_intervals),
        sensor_contact=sensor_contact,
        timestamp=timestamp,
    )
