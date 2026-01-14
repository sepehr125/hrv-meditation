"""API module for REST and WebSocket endpoints."""

from hrv.api.routes import router, set_state_dependency
from hrv.api.websocket import ConnectionManager
from hrv.api.models import (
    StatusResponse,
    ScanResult,
    ConnectRequest,
    MessageResponse,
    SessionUpdateRequest,
    ExploreRequest,
    DeviceExploreResponse,
)

__all__ = [
    "router",
    "set_state_dependency",
    "ConnectionManager",
    "StatusResponse",
    "ScanResult",
    "ConnectRequest",
    "MessageResponse",
    "SessionUpdateRequest",
    "ExploreRequest",
    "DeviceExploreResponse",
]
