"""Session manager for creating, recording, and ending sessions."""

import json
import math
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from hrv.ble.parser import HeartRateData
from hrv.session.models import Base, Session, SessionCreate, SessionStats, SessionTable
from hrv.session.coherence import CoherenceTracker, CoherenceResult


class SessionManager:
    """
    Manages HRV recording sessions.

    Handles:
    - Creating new sessions (DB record + log file)
    - Recording heart rate data to log file
    - Ending sessions with computed stats
    - Listing session history
    """

    def __init__(self, data_dir: Path | str = "data"):
        """
        Initialize session manager.

        Args:
            data_dir: Directory for database and log files
        """
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

        # Set up SQLite database
        db_path = self.data_dir / "hrv.db"
        self.engine = create_engine(f"sqlite:///{db_path}", echo=False)
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)

        # Run migrations for existing databases
        self._run_migrations()

    def _run_migrations(self):
        """Run any necessary database migrations."""
        from sqlalchemy import text, inspect

        inspector = inspect(self.engine)
        columns = [col["name"] for col in inspector.get_columns("sessions")]

        with self.engine.connect() as conn:
            # Add 'name' column if it doesn't exist (added in edit/delete feature)
            if "name" not in columns:
                conn.execute(text("ALTER TABLE sessions ADD COLUMN name VARCHAR(200)"))
                conn.commit()

        # Current active session state
        self._active_session: SessionTable | None = None
        self._log_file: Path | None = None
        self._log_handle = None
        self._hr_values: list[int] = []
        self._rr_values: list[float] = []
        self._data_points: int = 0
        
        # Coherence tracking (works even without active session)
        self._coherence_tracker = CoherenceTracker(
            window_duration=64.0,  # 64 seconds per HeartMath spec
            update_interval=5.0,   # Update every 5 seconds
        )

    @property
    def active_session(self) -> Session | None:
        """Get currently active session, if any."""
        if self._active_session:
            return Session.from_db(self._active_session, is_active=True)
        return None

    def start_session(self, create: SessionCreate | None = None) -> Session:
        """
        Start a new recording session.

        Args:
            create: Optional session creation params

        Returns:
            The newly created session

        Raises:
            RuntimeError: If a session is already active
        """
        if self._active_session:
            raise RuntimeError("A session is already active. End it first.")

        create = create or SessionCreate()
        session_id = str(uuid4())
        started_at = datetime.now()

        # Create log file
        log_filename = f"session_{session_id}.jsonl"
        self._log_file = self.data_dir / "sessions" / log_filename
        self._log_file.parent.mkdir(parents=True, exist_ok=True)

        # Create database record
        db_session = SessionTable(
            id=session_id,
            started_at=started_at,
            device_name=create.device_name,
            device_address=create.device_address,
            log_file=str(self._log_file),
        )

        with self.SessionLocal() as db:
            db.add(db_session)
            db.commit()
            db.refresh(db_session)
            self._active_session = db_session

        # Open log file for writing
        self._log_handle = open(self._log_file, "w")
        self._hr_values = []
        self._rr_values = []
        self._data_points = 0
        
        # Reset coherence tracker for fresh session
        self._coherence_tracker.reset()

        return Session.from_db(self._active_session, is_active=True)

    def record_data(self, data: HeartRateData) -> None:
        """
        Record a heart rate measurement to the current session.

        Args:
            data: Heart rate data to record

        Raises:
            RuntimeError: If no session is active
        """
        if not self._active_session or not self._log_handle:
            raise RuntimeError("No active session")

        # Write to log file
        log_entry = json.dumps(data.to_dict())
        self._log_handle.write(log_entry + "\n")
        self._log_handle.flush()

        # Track values for stats
        self._hr_values.append(data.heart_rate)
        self._rr_values.extend(data.rr_intervals)
        self._data_points += 1

    def record_coherence(self, result: CoherenceResult, timestamp: datetime) -> None:
        """
        Record a coherence measurement to the current session.

        Args:
            result: Coherence calculation result
            timestamp: When the coherence was calculated
        """
        if not self._active_session or not self._log_handle:
            return  # Silently skip if no active session

        # Write coherence entry to log file
        log_entry = json.dumps({
            "type": "coherence",
            "ts": timestamp.isoformat(),
            "ratio": round(result.ratio, 2),
            "level": result.level.value,
            "peak_frequency": round(result.peak_frequency, 3),
        })
        self._log_handle.write(log_entry + "\n")
        self._log_handle.flush()

    def add_rr_data(self, rr_intervals: list[float], timestamp: float | None = None) -> CoherenceResult | None:
        """
        Add RR interval data for coherence tracking.
        
        This can be called independently of session recording to track
        coherence in real-time during live monitoring.
        
        Args:
            rr_intervals: RR intervals in milliseconds
            timestamp: Unix timestamp (defaults to current time)
            
        Returns:
            CoherenceResult if coherence was recalculated, None otherwise
        """
        if timestamp is None:
            timestamp = time.time()
        
        return self._coherence_tracker.add_rr_intervals(rr_intervals, timestamp)

    def get_coherence(self) -> CoherenceResult | None:
        """
        Get the current coherence measurement.
        
        Returns:
            Most recent CoherenceResult, or None if not enough data
        """
        return self._coherence_tracker.get_current_coherence()

    def reset_coherence(self) -> None:
        """Reset the coherence tracker (e.g., when starting a new session)."""
        self._coherence_tracker.reset()

    def end_session(self) -> Session:
        """
        End the current session and compute statistics.

        Returns:
            The ended session with computed stats

        Raises:
            RuntimeError: If no session is active
        """
        if not self._active_session:
            raise RuntimeError("No active session")

        ended_at = datetime.now()

        # Close log file
        if self._log_handle:
            self._log_handle.close()
            self._log_handle = None

        # Compute statistics
        stats = self._compute_stats(
            started_at=self._active_session.started_at,
            ended_at=ended_at,
        )

        # Update database
        with self.SessionLocal() as db:
            db_session = db.get(SessionTable, self._active_session.id)
            if db_session:
                db_session.ended_at = ended_at
                db_session.stats = stats.model_dump()
                db.commit()
                db.refresh(db_session)
                result = Session.from_db(db_session, is_active=False)
            else:
                result = Session.from_db(self._active_session, is_active=False)

        # Clear active session
        self._active_session = None
        self._log_file = None
        self._hr_values = []
        self._rr_values = []
        self._data_points = 0

        return result

    def _compute_stats(self, started_at: datetime, ended_at: datetime) -> SessionStats:
        """Compute statistics from recorded data."""
        duration = (ended_at - started_at).total_seconds()

        if not self._hr_values:
            return SessionStats(
                duration_seconds=duration,
                data_points=self._data_points,
            )

        avg_hr = sum(self._hr_values) / len(self._hr_values)
        min_hr = min(self._hr_values)
        max_hr = max(self._hr_values)

        # Compute HRV metrics from RR intervals
        rmssd = None
        sdnn = None

        if len(self._rr_values) >= 2:
            # SDNN: Standard deviation of RR intervals
            mean_rr = sum(self._rr_values) / len(self._rr_values)
            variance = sum((rr - mean_rr) ** 2 for rr in self._rr_values) / len(self._rr_values)
            sdnn = math.sqrt(variance)

            # RMSSD: Root mean square of successive differences
            successive_diffs = [
                self._rr_values[i + 1] - self._rr_values[i]
                for i in range(len(self._rr_values) - 1)
            ]
            if successive_diffs:
                mean_sq_diff = sum(d**2 for d in successive_diffs) / len(successive_diffs)
                rmssd = math.sqrt(mean_sq_diff)

        return SessionStats(
            duration_seconds=duration,
            data_points=self._data_points,
            avg_heart_rate=round(avg_hr, 1),
            min_heart_rate=min_hr,
            max_heart_rate=max_hr,
            rmssd=round(rmssd, 2) if rmssd else None,
            sdnn=round(sdnn, 2) if sdnn else None,
        )

    def list_sessions(self, limit: int = 50) -> list[Session]:
        """
        List all sessions, most recent first.

        Args:
            limit: Maximum number of sessions to return

        Returns:
            List of sessions
        """
        with self.SessionLocal() as db:
            stmt = (
                select(SessionTable)
                .order_by(SessionTable.started_at.desc())
                .limit(limit)
            )
            rows = db.execute(stmt).scalars().all()

            active_id = self._active_session.id if self._active_session else None
            return [
                Session.from_db(row, is_active=(row.id == active_id))
                for row in rows
            ]

    def get_session(self, session_id: str) -> Session | None:
        """
        Get a specific session by ID.

        Args:
            session_id: UUID of the session

        Returns:
            Session if found, None otherwise
        """
        with self.SessionLocal() as db:
            row = db.get(SessionTable, session_id)
            if row:
                active_id = self._active_session.id if self._active_session else None
                return Session.from_db(row, is_active=(row.id == active_id))
        return None

    def get_session_data(self, session_id: str) -> list[dict]:
        """
        Load all data points from a session's log file.

        Args:
            session_id: UUID of the session

        Returns:
            List of data point dicts
        """
        session = self.get_session(session_id)
        if not session:
            return []

        log_path = Path(session.log_file)
        if not log_path.exists():
            return []

        data = []
        with open(log_path) as f:
            for line in f:
                line = line.strip()
                if line:
                    data.append(json.loads(line))
        return data

    def delete_session(self, session_id: str) -> bool:
        """
        Delete a session and its associated log file.

        Args:
            session_id: UUID of the session to delete

        Returns:
            True if deleted, False if not found
        """
        # Don't allow deleting the active session
        if self._active_session and self._active_session.id == session_id:
            raise RuntimeError("Cannot delete the active session")

        with self.SessionLocal() as db:
            db_session = db.get(SessionTable, session_id)
            if not db_session:
                return False

            # Get log file path before deleting
            log_path = Path(db_session.log_file)

            # Delete from database
            db.delete(db_session)
            db.commit()

        # Delete log file if it exists
        if log_path.exists():
            log_path.unlink()

        return True

    def update_session(self, session_id: str, name: str | None) -> Session | None:
        """
        Update a session's name.

        Args:
            session_id: UUID of the session
            name: New name for the session (None to clear)

        Returns:
            Updated session if found, None otherwise
        """
        with self.SessionLocal() as db:
            db_session = db.get(SessionTable, session_id)
            if not db_session:
                return None

            db_session.name = name
            db.commit()
            db.refresh(db_session)

            active_id = self._active_session.id if self._active_session else None
            return Session.from_db(db_session, is_active=(db_session.id == active_id))
