"""REST API routes."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from hrv.session import Session, SessionCreate


router = APIRouter(prefix="/api", tags=["api"])


class StatusResponse(BaseModel):
    """Current app status."""

    ble_connected: bool
    device_name: str | None
    device_address: str | None
    active_session_id: str | None
    streaming: bool


class ScanResult(BaseModel):
    """BLE scan result."""

    name: str
    address: str
    rssi: int
    has_heart_rate_service: bool


class ScanResponse(BaseModel):
    """Response from scan endpoint."""

    devices: list[ScanResult]


class ConnectRequest(BaseModel):
    """Request to connect to a device."""

    address: str
    name: str = "Unknown"


class MessageResponse(BaseModel):
    """Simple message response."""

    message: str
    success: bool


# Note: These route handlers will be connected to the app state
# (BLE client, session manager) via dependency injection in main.py


@router.get("/status", response_model=StatusResponse)
async def get_status():
    """Get current BLE and session status."""
    # Will be implemented with actual state in main.py
    raise HTTPException(status_code=501, detail="Not implemented")


@router.post("/scan", response_model=ScanResponse)
async def scan_devices():
    """Scan for BLE heart rate devices."""
    raise HTTPException(status_code=501, detail="Not implemented")


@router.post("/connect", response_model=MessageResponse)
async def connect_device(request: ConnectRequest):
    """Connect to a BLE device."""
    raise HTTPException(status_code=501, detail="Not implemented")


@router.post("/disconnect", response_model=MessageResponse)
async def disconnect_device():
    """Disconnect from the current device."""
    raise HTTPException(status_code=501, detail="Not implemented")


@router.get("/sessions", response_model=list[Session])
async def list_sessions():
    """List all sessions."""
    raise HTTPException(status_code=501, detail="Not implemented")


@router.get("/sessions/{session_id}", response_model=Session)
async def get_session(session_id: str):
    """Get a specific session."""
    raise HTTPException(status_code=501, detail="Not implemented")


@router.get("/sessions/{session_id}/data")
async def get_session_data(session_id: str):
    """Get data points for a session."""
    raise HTTPException(status_code=501, detail="Not implemented")


@router.post("/sessions/start", response_model=Session)
async def start_session():
    """Start a new recording session."""
    raise HTTPException(status_code=501, detail="Not implemented")


@router.post("/sessions/stop", response_model=Session)
async def stop_session():
    """Stop the current recording session."""
    raise HTTPException(status_code=501, detail="Not implemented")
