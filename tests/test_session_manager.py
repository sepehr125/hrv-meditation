"""Tests for session manager."""

import json
import math
import tempfile
from datetime import datetime
from pathlib import Path

import pytest

from hrv.ble.parser import HeartRateData
from hrv.session import SessionManager, SessionCreate


@pytest.fixture
def temp_data_dir():
    """Create a temporary data directory for tests."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def manager(temp_data_dir):
    """Create a session manager with temp directory."""
    return SessionManager(data_dir=temp_data_dir)


class TestSessionManager:
    """Tests for SessionManager class."""

    def test_start_session_creates_db_record(self, manager, temp_data_dir):
        """Starting a session creates a database record."""
        session = manager.start_session()

        assert session.id is not None
        assert session.started_at is not None
        assert session.ended_at is None
        assert session.is_active is True
        assert (temp_data_dir / "hrv.db").exists()

    def test_start_session_creates_log_file(self, manager, temp_data_dir):
        """Starting a session creates a log file."""
        session = manager.start_session()

        log_path = Path(session.log_file)
        assert log_path.exists()
        assert log_path.parent == temp_data_dir / "sessions"

    def test_start_session_with_device_info(self, manager):
        """Can provide device info when starting session."""
        create = SessionCreate(
            device_name="HeartMath-HRV-H7682",
            device_address="B4ECEBDF-4755-959E-16B2-E892B1F27E3D",
        )
        session = manager.start_session(create)

        assert session.device_name == "HeartMath-HRV-H7682"
        assert session.device_address == "B4ECEBDF-4755-959E-16B2-E892B1F27E3D"

    def test_start_session_fails_if_active(self, manager):
        """Cannot start a session if one is already active."""
        manager.start_session()

        with pytest.raises(RuntimeError, match="already active"):
            manager.start_session()

    def test_record_data_writes_to_log(self, manager):
        """Recording data writes JSONL to log file."""
        session = manager.start_session()

        hr_data = HeartRateData(
            heart_rate=72,
            rr_intervals=(789.0, 773.0),
            sensor_contact=True,
            timestamp=datetime(2026, 1, 14, 12, 0, 0),
        )
        manager.record_data(hr_data)

        # Read log file
        log_path = Path(session.log_file)
        with open(log_path) as f:
            lines = f.readlines()

        assert len(lines) == 1
        data = json.loads(lines[0])
        assert data["hr"] == 72
        assert data["rr"] == [789.0, 773.0]

    def test_record_data_fails_without_session(self, manager):
        """Recording data fails if no session active."""
        hr_data = HeartRateData(
            heart_rate=72,
            rr_intervals=(),
            sensor_contact=None,
            timestamp=datetime.now(),
        )

        with pytest.raises(RuntimeError, match="No active session"):
            manager.record_data(hr_data)

    def test_end_session_updates_db(self, manager):
        """Ending session updates database with end time and stats."""
        session = manager.start_session()
        session_id = str(session.id)

        # Record some data
        for hr in [70, 72, 74]:
            manager.record_data(HeartRateData(
                heart_rate=hr,
                rr_intervals=(800.0,),
                sensor_contact=True,
                timestamp=datetime.now(),
            ))

        ended = manager.end_session()

        assert ended.ended_at is not None
        assert ended.is_active is False
        assert ended.stats is not None
        assert ended.stats.data_points == 3
        assert ended.stats.avg_heart_rate == 72.0
        assert ended.stats.min_heart_rate == 70
        assert ended.stats.max_heart_rate == 74

    def test_end_session_fails_without_active(self, manager):
        """Ending session fails if none active."""
        with pytest.raises(RuntimeError, match="No active session"):
            manager.end_session()

    def test_end_session_clears_active(self, manager):
        """After ending, no session is active."""
        manager.start_session()
        manager.end_session()

        assert manager.active_session is None

    def test_active_session_property(self, manager):
        """active_session property reflects current state."""
        assert manager.active_session is None

        session = manager.start_session()
        assert manager.active_session is not None
        assert manager.active_session.id == session.id

        manager.end_session()
        assert manager.active_session is None

    def test_list_sessions_empty(self, manager):
        """List sessions returns empty list when no sessions."""
        sessions = manager.list_sessions()
        assert sessions == []

    def test_list_sessions_returns_all(self, manager):
        """List sessions returns all sessions."""
        # Create and end a few sessions
        for _ in range(3):
            manager.start_session()
            manager.end_session()

        sessions = manager.list_sessions()
        assert len(sessions) == 3

    def test_list_sessions_ordered_by_date(self, manager):
        """Sessions are ordered most recent first."""
        ids = []
        for _ in range(3):
            session = manager.start_session()
            ids.append(str(session.id))
            manager.end_session()

        sessions = manager.list_sessions()
        # Most recent is first
        assert str(sessions[0].id) == ids[-1]

    def test_get_session_by_id(self, manager):
        """Can retrieve a session by ID."""
        session = manager.start_session()
        session_id = str(session.id)
        manager.end_session()

        retrieved = manager.get_session(session_id)
        assert retrieved is not None
        assert str(retrieved.id) == session_id

    def test_get_session_not_found(self, manager):
        """Returns None for non-existent session."""
        result = manager.get_session("not-a-real-id")
        assert result is None

    def test_get_session_data(self, manager):
        """Can load data from session log file."""
        session = manager.start_session()
        session_id = str(session.id)

        # Record some data
        for i, hr in enumerate([70, 72, 74]):
            manager.record_data(HeartRateData(
                heart_rate=hr,
                rr_intervals=(800.0 + i,),
                sensor_contact=True,
                timestamp=datetime(2026, 1, 14, 12, 0, i),
            ))

        manager.end_session()

        data = manager.get_session_data(session_id)
        assert len(data) == 3
        assert data[0]["hr"] == 70
        assert data[1]["hr"] == 72
        assert data[2]["hr"] == 74


class TestHRVStatistics:
    """Tests for HRV metric computations."""

    def test_sdnn_computation(self, manager):
        """SDNN is correctly computed."""
        manager.start_session()

        # RR intervals: 800, 850, 750, 900 ms
        # Mean: 825
        # Deviations: -25, 25, -75, 75
        # Squared: 625, 625, 5625, 5625 = 12500
        # Variance (population): 12500/4 = 3125
        # SDNN: sqrt(3125) = 55.9
        rr_values = [800.0, 850.0, 750.0, 900.0]
        for rr in rr_values:
            manager.record_data(HeartRateData(
                heart_rate=72,
                rr_intervals=(rr,),
                sensor_contact=True,
                timestamp=datetime.now(),
            ))

        ended = manager.end_session()

        expected_sdnn = math.sqrt(3125)  # ~55.9
        assert ended.stats is not None
        assert ended.stats.sdnn is not None
        assert abs(ended.stats.sdnn - expected_sdnn) < 0.1

    def test_rmssd_computation(self, manager):
        """RMSSD is correctly computed."""
        manager.start_session()

        # RR intervals: 800, 850, 750, 900 ms
        # Successive diffs: 50, -100, 150
        # Squared: 2500, 10000, 22500
        # Mean: 11666.67, RMSSD: ~108
        rr_values = [800.0, 850.0, 750.0, 900.0]
        for rr in rr_values:
            manager.record_data(HeartRateData(
                heart_rate=72,
                rr_intervals=(rr,),
                sensor_contact=True,
                timestamp=datetime.now(),
            ))

        ended = manager.end_session()

        expected_rmssd = math.sqrt((2500 + 10000 + 22500) / 3)  # ~108
        assert ended.stats is not None
        assert ended.stats.rmssd is not None
        assert abs(ended.stats.rmssd - expected_rmssd) < 0.1

    def test_stats_with_no_data(self, manager):
        """Stats are computed even with no data (just duration)."""
        manager.start_session()
        ended = manager.end_session()

        assert ended.stats is not None
        assert ended.stats.data_points == 0
        assert ended.stats.avg_heart_rate is None
        assert ended.stats.rmssd is None
        assert ended.stats.sdnn is None
        assert ended.stats.duration_seconds >= 0

    def test_stats_with_single_rr(self, manager):
        """Stats handle single RR interval (no RMSSD/SDNN possible)."""
        manager.start_session()

        manager.record_data(HeartRateData(
            heart_rate=72,
            rr_intervals=(800.0,),
            sensor_contact=True,
            timestamp=datetime.now(),
        ))

        ended = manager.end_session()

        assert ended.stats is not None
        assert ended.stats.data_points == 1
        assert ended.stats.avg_heart_rate == 72.0
        # Can't compute HRV with single value
        assert ended.stats.rmssd is None
        assert ended.stats.sdnn is None
