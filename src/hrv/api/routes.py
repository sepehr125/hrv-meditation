"""REST API routes for HRV app."""

import asyncio
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException
from bleak import BleakClient
from bleak.exc import BleakError

from hrv.ble import scan_for_heart_rate_devices, GATT_SERVICE_NAMES, GATT_CHAR_NAMES, DEVICE_INFO_CHARS
from hrv.session import Session, SessionCreate
from hrv.api.models import (
    StatusResponse,
    ScanResult,
    ConnectRequest,
    MessageResponse,
    SessionUpdateRequest,
    ExploreRequest,
    GattCharacteristic,
    GattService,
    DeviceInfoData,
    DeviceExploreResponse,
)

if TYPE_CHECKING:
    from hrv.main import AppState

router = APIRouter(prefix="/api", tags=["api"])


# Dependency injection placeholder - will be set by main.py
_get_state = None


def set_state_dependency(dependency):
    """Set the state dependency function (called from main.py)."""
    global _get_state
    _get_state = dependency


def get_state() -> "AppState":
    """Get the app state (dependency injection)."""
    if _get_state is None:
        raise RuntimeError("State dependency not configured")
    return _get_state()


# ============================================================================
# Status & Device Endpoints
# ============================================================================

@router.get("/status", response_model=StatusResponse)
async def get_status(state: "AppState" = Depends(get_state)):
    """Get current BLE and session status."""
    from hrv.ble.client import ConnectionState

    device_info = state.ble_client.device_info if state.ble_client else None
    active = state.session_manager.active_session

    return StatusResponse(
        ble_connected=state.ble_client.is_connected if state.ble_client else False,
        device_name=device_info.name if device_info else None,
        device_address=device_info.address if device_info else None,
        active_session_id=str(active.id) if active else None,
        streaming=state.ble_client.state == ConnectionState.STREAMING if state.ble_client else False,
    )


@router.post("/scan", response_model=list[ScanResult])
async def scan_devices(state: "AppState" = Depends(get_state)):
    """Scan for BLE heart rate devices."""
    devices = await scan_for_heart_rate_devices(timeout=5.0, name_filter=None)

    return [
        ScanResult(
            name=d.name,
            address=d.address,
            rssi=d.rssi,
            has_heart_rate_service=d.has_heart_rate_service,
        )
        for d in devices
    ]


@router.post("/connect", response_model=MessageResponse)
async def connect_device(request: ConnectRequest, state: "AppState" = Depends(get_state)):
    """Connect to a BLE device."""
    async with state._ble_lock:
        # Disconnect existing if any
        if state.ble_client and state.ble_client.is_connected:
            await state.ble_client.disconnect()

        # Create new client and connect
        state.ble_client = state.create_ble_client()
        success = await state.ble_client.connect(request.address, request.name)

        if success:
            # Start streaming automatically
            state.streaming_task = asyncio.create_task(state.ble_client.start_streaming())
            return MessageResponse(message=f"Connected to {request.name}", success=True)
        else:
            return MessageResponse(message="Connection failed", success=False)


@router.post("/disconnect", response_model=MessageResponse)
async def disconnect_device(state: "AppState" = Depends(get_state)):
    """Disconnect from the current device."""
    async with state._ble_lock:
        if state.ble_client:
            await state.ble_client.disconnect()
            state.ble_client = None
            if state.streaming_task:
                state.streaming_task.cancel()
                state.streaming_task = None

    return MessageResponse(message="Disconnected", success=True)


# ============================================================================
# Session Endpoints
# ============================================================================

@router.get("/sessions", response_model=list[Session])
async def list_sessions(state: "AppState" = Depends(get_state)):
    """List all sessions."""
    return state.session_manager.list_sessions()


@router.get("/sessions/{session_id}", response_model=Session)
async def get_session(session_id: str, state: "AppState" = Depends(get_state)):
    """Get a specific session."""
    session = state.session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@router.patch("/sessions/{session_id}", response_model=Session)
async def update_session(
    session_id: str,
    request: SessionUpdateRequest,
    state: "AppState" = Depends(get_state),
):
    """Update a session's name."""
    session = state.session_manager.update_session(session_id, request.name)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@router.delete("/sessions/{session_id}", response_model=MessageResponse)
async def delete_session(session_id: str, state: "AppState" = Depends(get_state)):
    """Delete a session and its data."""
    try:
        deleted = state.session_manager.delete_session(session_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Session not found")
        return MessageResponse(message="Session deleted", success=True)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/sessions/{session_id}/data")
async def get_session_data(session_id: str, state: "AppState" = Depends(get_state)):
    """Get data points for a session."""
    session = state.session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    return state.session_manager.get_session_data(session_id)


@router.post("/sessions/start", response_model=Session)
async def start_session(state: "AppState" = Depends(get_state)):
    """Start a new recording session."""
    if state.session_manager.active_session:
        raise HTTPException(status_code=400, detail="Session already active")

    device_info = state.ble_client.device_info if state.ble_client else None
    create = SessionCreate(
        device_name=device_info.name if device_info else None,
        device_address=device_info.address if device_info else None,
    )

    session = state.session_manager.start_session(create)

    # Broadcast session started
    await state.ws_manager.broadcast({
        "type": "session",
        "action": "started",
        "session_id": str(session.id),
    })

    return session


@router.post("/sessions/stop", response_model=Session)
async def stop_session(state: "AppState" = Depends(get_state)):
    """Stop the current recording session."""
    if not state.session_manager.active_session:
        raise HTTPException(status_code=400, detail="No active session")

    session = state.session_manager.end_session()

    # Broadcast session ended
    await state.ws_manager.broadcast({
        "type": "session",
        "action": "ended",
        "session_id": str(session.id),
    })

    return session


# ============================================================================
# Device Exploration
# ============================================================================

@router.post("/device/{address}/explore", response_model=DeviceExploreResponse)
async def explore_device(address: str, request: ExploreRequest):
    """
    Temporarily connect to a device to discover its GATT services and characteristics.

    WARNING: This will disconnect the device from any other controller it's connected to.
    """
    services_list: list[GattService] = []
    device_info = DeviceInfoData()
    battery_level: int | None = None

    try:
        async with BleakClient(address, timeout=15.0) as client:
            # Enumerate all services and characteristics
            for service in client.services:
                uuid_str = str(service.uuid).lower()
                service_name = GATT_SERVICE_NAMES.get(uuid_str, service.description or "Unknown Service")

                chars: list[GattCharacteristic] = []
                for char in service.characteristics:
                    char_uuid = str(char.uuid).lower()
                    char_name = GATT_CHAR_NAMES.get(char_uuid, char.description or "Unknown")
                    props = [p for p in char.properties]
                    chars.append(GattCharacteristic(uuid=char_uuid, name=char_name, properties=props))

                services_list.append(GattService(
                    uuid=uuid_str,
                    name=service_name,
                    characteristics=chars,
                ))

            # Read Device Information Service characteristics
            for field, char_uuid in DEVICE_INFO_CHARS.items():
                try:
                    data = await client.read_gatt_char(char_uuid)
                    value = data.decode("utf-8").strip("\x00")
                    setattr(device_info, field, value)
                except Exception:
                    pass  # Characteristic not available

            # Read battery level
            try:
                battery_data = await client.read_gatt_char("00002a19-0000-1000-8000-00805f9b34fb")
                battery_level = battery_data[0]
            except Exception:
                pass  # Battery service not available

    except BleakError as e:
        raise HTTPException(status_code=400, detail=f"Failed to connect: {e}")
    except asyncio.TimeoutError:
        raise HTTPException(status_code=408, detail="Connection timed out")

    # Check if we got any device info
    has_device_info = any(getattr(device_info, f) for f in DEVICE_INFO_CHARS.keys())

    return DeviceExploreResponse(
        name=request.name,
        address=address,
        rssi=request.rssi,
        services=services_list,
        device_info=device_info if has_device_info else None,
        battery_level=battery_level,
    )
