"""Data models for sessions."""

from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy import Column, String, DateTime, JSON
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class SessionTable(Base):
    """SQLAlchemy model for sessions table."""

    __tablename__ = "sessions"

    id = Column(String(36), primary_key=True)
    started_at = Column(DateTime, nullable=False)
    ended_at = Column(DateTime, nullable=True)
    name = Column(String(200), nullable=True)
    device_name = Column(String(100), nullable=True)
    device_address = Column(String(100), nullable=True)
    log_file = Column(String(500), nullable=False)
    stats = Column(JSON, nullable=True)


class SessionStats(BaseModel):
    """Computed statistics for a session."""

    duration_seconds: float = 0
    data_points: int = 0
    avg_heart_rate: float | None = None
    min_heart_rate: int | None = None
    max_heart_rate: int | None = None
    rmssd: float | None = None  # Root mean square of successive RR differences
    sdnn: float | None = None  # Standard deviation of RR intervals


class SessionCreate(BaseModel):
    """Input for creating a new session."""

    device_name: str | None = None
    device_address: str | None = None


class Session(BaseModel):
    """Session data returned from API."""

    id: UUID
    started_at: datetime
    ended_at: datetime | None = None
    name: str | None = None
    device_name: str | None = None
    device_address: str | None = None
    log_file: str
    stats: SessionStats | None = None
    is_active: bool = False

    model_config = {"from_attributes": True}

    @classmethod
    def from_db(cls, row: SessionTable, is_active: bool = False) -> "Session":
        """Create Session from database row."""
        stats = None
        if row.stats:
            stats = SessionStats(**row.stats)

        return cls(
            id=UUID(row.id),
            started_at=row.started_at,
            ended_at=row.ended_at,
            name=row.name,
            device_name=row.device_name,
            device_address=row.device_address,
            log_file=row.log_file,
            stats=stats,
            is_active=is_active,
        )
