"""Tests for BLE heart rate data parser."""

from datetime import datetime

import pytest

from hrv.ble.parser import HeartRateData, parse_heart_rate_data


class TestParseHeartRateData:
    """Tests for parse_heart_rate_data function."""

    def test_basic_8bit_hr_no_rr(self):
        """Parse simple 8-bit heart rate without RR intervals."""
        # Flags: 0x00 = 8-bit HR, no contact, no energy, no RR
        # HR: 72
        data = bytes([0x00, 72])
        ts = datetime(2026, 1, 14, 12, 0, 0)

        result = parse_heart_rate_data(data, timestamp=ts)

        assert result.heart_rate == 72
        assert result.rr_intervals == ()
        assert result.sensor_contact is None
        assert result.timestamp == ts

    def test_16bit_hr(self):
        """Parse 16-bit heart rate value."""
        # Flags: 0x01 = 16-bit HR
        # HR: 300 (0x012C) - unrealistic but tests 16-bit parsing
        data = bytes([0x01, 0x2C, 0x01])
        
        result = parse_heart_rate_data(data)
        
        assert result.heart_rate == 300

    def test_sensor_contact_supported_and_detected(self):
        """Parse with sensor contact status."""
        # Flags: 0x06 = 8-bit HR, contact supported (bit 1), contact detected (bit 2)
        data = bytes([0x06, 75])
        
        result = parse_heart_rate_data(data)
        
        assert result.heart_rate == 75
        assert result.sensor_contact is True

    def test_sensor_contact_supported_not_detected(self):
        """Parse with sensor contact not detected."""
        # Flags: 0x02 = 8-bit HR, contact supported (bit 1), contact NOT detected
        data = bytes([0x02, 75])
        
        result = parse_heart_rate_data(data)
        
        assert result.sensor_contact is False

    def test_single_rr_interval(self):
        """Parse with one RR interval."""
        # Flags: 0x10 = 8-bit HR, RR present
        # HR: 74
        # RR: 808ms = 827 in 1/1024 sec units (827 * 1000 / 1024 ≈ 807.6)
        # Actually let's use 832 which is exactly 812.5ms
        rr_raw = 832  # 832 / 1024 * 1000 = 812.5ms
        data = bytes([0x10, 74, rr_raw & 0xFF, rr_raw >> 8])
        
        result = parse_heart_rate_data(data)
        
        assert result.heart_rate == 74
        assert len(result.rr_intervals) == 1
        assert abs(result.rr_intervals[0] - 812.5) < 0.01

    def test_multiple_rr_intervals(self):
        """Parse with multiple RR intervals (common for HeartMath)."""
        # Flags: 0x10 = 8-bit HR, RR present
        # HR: 74
        # RR1: 789ms, RR2: 773ms
        # Convert to 1/1024 sec units: 789 * 1024 / 1000 ≈ 808
        rr1_raw = int(789 * 1024 / 1000)  # 808
        rr2_raw = int(773 * 1024 / 1000)  # 791
        data = bytes([
            0x10, 74,
            rr1_raw & 0xFF, rr1_raw >> 8,
            rr2_raw & 0xFF, rr2_raw >> 8,
        ])
        
        result = parse_heart_rate_data(data)
        
        assert result.heart_rate == 74
        assert len(result.rr_intervals) == 2
        # Allow small rounding error
        assert abs(result.rr_intervals[0] - 789) < 1
        assert abs(result.rr_intervals[1] - 773) < 1

    def test_energy_expended_skipped(self):
        """Parse with energy expended field (should be skipped)."""
        # Flags: 0x18 = 8-bit HR, energy present (bit 3), RR present (bit 4)
        # HR: 80
        # Energy: 1234 (2 bytes, should be skipped)
        # RR: 800ms
        rr_raw = int(800 * 1024 / 1000)
        data = bytes([
            0x18, 80,
            0xD2, 0x04,  # Energy = 1234 (little-endian)
            rr_raw & 0xFF, rr_raw >> 8,
        ])
        
        result = parse_heart_rate_data(data)
        
        assert result.heart_rate == 80
        assert len(result.rr_intervals) == 1
        assert abs(result.rr_intervals[0] - 800) < 1

    def test_all_flags_set(self):
        """Parse with all flags set (16-bit HR, contact, energy, RR)."""
        # Flags: 0x1F = all flags
        # HR: 280 (16-bit)
        # Energy: 500
        # RR: 750ms
        rr_raw = int(750 * 1024 / 1000)
        data = bytes([
            0x1F,
            0x18, 0x01,  # HR = 280
            0xF4, 0x01,  # Energy = 500
            rr_raw & 0xFF, rr_raw >> 8,
        ])
        
        result = parse_heart_rate_data(data)
        
        assert result.heart_rate == 280
        assert result.sensor_contact is True
        assert len(result.rr_intervals) == 1

    def test_data_too_short_raises(self):
        """Raise ValueError if data is too short."""
        with pytest.raises(ValueError, match="too short"):
            parse_heart_rate_data(bytes([0x00]))

    def test_16bit_hr_data_too_short_raises(self):
        """Raise ValueError if data too short for 16-bit HR."""
        # Flags indicate 16-bit but only 2 bytes total
        with pytest.raises(ValueError, match="too short"):
            parse_heart_rate_data(bytes([0x01, 0x50]))

    def test_to_dict(self):
        """Test serialization to dict."""
        ts = datetime(2026, 1, 14, 12, 30, 45)
        hr_data = HeartRateData(
            heart_rate=72,
            rr_intervals=(789.0, 773.0),
            sensor_contact=True,
            timestamp=ts,
        )
        
        result = hr_data.to_dict()
        
        assert result == {
            "ts": "2026-01-14T12:30:45",
            "hr": 72,
            "rr": [789.0, 773.0],
            "contact": True,
        }

    def test_real_heartmath_data(self):
        """Test with actual data captured from HeartMath device."""
        # Real data: flags=0x10, hr=74, rr1=808 (789ms), rr2=792 (773ms)
        # This matches the output we saw: "HR: 74 BPM | RR(ms): 789 773"
        data = bytes([0x10, 74, 0x28, 0x03, 0x18, 0x03])
        
        result = parse_heart_rate_data(data)
        
        assert result.heart_rate == 74
        assert len(result.rr_intervals) == 2
        # 0x0328 = 808, 808/1024*1000 = 789.0625
        assert abs(result.rr_intervals[0] - 789) < 1
        # 0x0318 = 792, 792/1024*1000 = 773.4375
        assert abs(result.rr_intervals[1] - 773) < 1

    def test_default_timestamp_is_now(self):
        """Test that timestamp defaults to current time."""
        data = bytes([0x00, 72])
        before = datetime.now()
        
        result = parse_heart_rate_data(data)
        
        after = datetime.now()
        assert before <= result.timestamp <= after
