"""
HeartMath HRV Visualization App

Main FastAPI application entry point.
"""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from hrv.ble import BLEHeartRateClient, scan_for_heart_rate_devices, HeartRateData
from hrv.ble.client import ConnectionState
from hrv.session import SessionManager, SessionCreate, Session
from hrv.api.websocket import ConnectionManager


# ============================================================================
# Application State
# ============================================================================

class AppState:
    """Global application state."""

    def __init__(self, data_dir: Path):
        self.ws_manager = ConnectionManager()
        self.session_manager = SessionManager(data_dir=data_dir)
        self.ble_client: BLEHeartRateClient | None = None
        self.streaming_task: asyncio.Task | None = None
        self._ble_lock = asyncio.Lock()

    def create_ble_client(self) -> BLEHeartRateClient:
        """Create a new BLE client with callbacks wired to app state."""
        return BLEHeartRateClient(
            on_heart_rate=self._on_heart_rate,
            on_state_change=self._on_state_change,
        )

    def _on_heart_rate(self, data: HeartRateData) -> None:
        """Handle incoming heart rate data."""
        # Record to session if active
        if self.session_manager.active_session:
            self.session_manager.record_data(data)

        # Broadcast heart rate to WebSocket clients
        asyncio.create_task(self.ws_manager.broadcast({
            "type": "hr",
            "hr": data.heart_rate,
            "rr": list(data.rr_intervals),
            "contact": data.sensor_contact,
            "ts": data.timestamp.isoformat(),
        }))
        
        # Update coherence tracker with RR data (works even without active session)
        if data.rr_intervals:
            coherence_result = self.session_manager.add_rr_data(
                list(data.rr_intervals),
                data.timestamp.timestamp(),
            )
            
            # If coherence was recalculated, broadcast and record it
            if coherence_result:
                asyncio.create_task(self.ws_manager.broadcast({
                    "type": "coherence",
                    **coherence_result.to_dict(),
                }))
                # Record to session log if recording
                self.session_manager.record_coherence(coherence_result, data.timestamp)

    def _on_state_change(self, state: ConnectionState, message: str | None) -> None:
        """Handle BLE state changes."""
        asyncio.create_task(self.ws_manager.broadcast({
            "type": "status",
            "state": state.name,
            "message": message,
            "connected": state in (ConnectionState.CONNECTED, ConnectionState.STREAMING),
            "streaming": state == ConnectionState.STREAMING,
        }))


# Global state (initialized in lifespan)
state: AppState | None = None


# ============================================================================
# Lifespan Management
# ============================================================================

import os

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage app startup and shutdown."""
    global state

    # Skip lifespan if state already set (for testing)
    if state is not None:
        yield
        return

    # Startup
    data_dir = Path(os.environ.get("HRV_DATA_DIR", "data"))
    if not data_dir.is_absolute():
        data_dir = Path(__file__).parent.parent.parent.parent / data_dir
    state = AppState(data_dir=data_dir)
    print(f"HRV app started. Data directory: {data_dir}")

    yield

    # Shutdown
    if state and state.ble_client:
        await state.ble_client.disconnect()
    print("HRV app stopped.")


# ============================================================================
# FastAPI App
# ============================================================================

app = FastAPI(
    title="HeartMath HRV Monitor",
    description="Real-time heart rate variability visualization",
    version="0.1.0",
    lifespan=lifespan,
)


# ============================================================================
# Static Files & Index
# ============================================================================

static_dir = Path(__file__).parent / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/")
async def index():
    """Serve the main HTML page."""
    index_path = static_dir / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return {"message": "HRV Monitor API", "docs": "/docs"}


# ============================================================================
# WebSocket Endpoint
# ============================================================================

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time data streaming."""
    if not state:
        await websocket.close(code=1011)
        return

    await state.ws_manager.connect(websocket)

    # Send current status on connect
    await state.ws_manager.send_personal(websocket, {
        "type": "connected",
        "message": "WebSocket connected",
    })

    try:
        while True:
            # Keep connection alive, handle any client messages
            data = await websocket.receive_text()
            # Client messages could be used for ping/pong or commands
    except WebSocketDisconnect:
        await state.ws_manager.disconnect(websocket)


# ============================================================================
# API Response Models
# ============================================================================

class StatusResponse(BaseModel):
    ble_connected: bool
    device_name: str | None
    device_address: str | None
    active_session_id: str | None
    streaming: bool


class ScanResult(BaseModel):
    name: str
    address: str
    rssi: int
    has_heart_rate_service: bool


class ConnectRequest(BaseModel):
    address: str
    name: str = "Unknown"


class MessageResponse(BaseModel):
    message: str
    success: bool


class GattCharacteristic(BaseModel):
    uuid: str
    name: str
    properties: list[str]


class GattService(BaseModel):
    uuid: str
    name: str
    characteristics: list[GattCharacteristic]


class DeviceInfoData(BaseModel):
    manufacturer: str | None = None
    model: str | None = None
    serial: str | None = None
    hardware_rev: str | None = None
    firmware_rev: str | None = None
    software_rev: str | None = None


class DeviceExploreResponse(BaseModel):
    name: str
    address: str
    rssi: int
    services: list[GattService]
    device_info: DeviceInfoData | None = None
    battery_level: int | None = None


# ============================================================================
# REST API Endpoints
# ============================================================================

@app.get("/api/status", response_model=StatusResponse)
async def get_status():
    """Get current BLE and session status."""
    if not state:
        raise HTTPException(status_code=503, detail="App not initialized")

    device_info = state.ble_client.device_info if state.ble_client else None
    active = state.session_manager.active_session

    return StatusResponse(
        ble_connected=state.ble_client.is_connected if state.ble_client else False,
        device_name=device_info.name if device_info else None,
        device_address=device_info.address if device_info else None,
        active_session_id=str(active.id) if active else None,
        streaming=state.ble_client.state == ConnectionState.STREAMING if state.ble_client else False,
    )


@app.post("/api/scan", response_model=list[ScanResult])
async def scan_devices():
    """Scan for BLE heart rate devices."""
    if not state:
        raise HTTPException(status_code=503, detail="App not initialized")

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


@app.post("/api/connect", response_model=MessageResponse)
async def connect_device(request: ConnectRequest):
    """Connect to a BLE device."""
    if not state:
        raise HTTPException(status_code=503, detail="App not initialized")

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


@app.post("/api/disconnect", response_model=MessageResponse)
async def disconnect_device():
    """Disconnect from the current device."""
    if not state:
        raise HTTPException(status_code=503, detail="App not initialized")

    async with state._ble_lock:
        if state.ble_client:
            await state.ble_client.disconnect()
            state.ble_client = None
            if state.streaming_task:
                state.streaming_task.cancel()
                state.streaming_task = None

    return MessageResponse(message="Disconnected", success=True)


@app.get("/api/sessions", response_model=list[Session])
async def list_sessions():
    """List all sessions."""
    if not state:
        raise HTTPException(status_code=503, detail="App not initialized")

    return state.session_manager.list_sessions()


@app.get("/api/sessions/{session_id}", response_model=Session)
async def get_session(session_id: str):
    """Get a specific session."""
    if not state:
        raise HTTPException(status_code=503, detail="App not initialized")

    session = state.session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


class SessionUpdateRequest(BaseModel):
    name: str | None = None


@app.patch("/api/sessions/{session_id}", response_model=Session)
async def update_session(session_id: str, request: SessionUpdateRequest):
    """Update a session's name."""
    if not state:
        raise HTTPException(status_code=503, detail="App not initialized")

    session = state.session_manager.update_session(session_id, request.name)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@app.delete("/api/sessions/{session_id}", response_model=MessageResponse)
async def delete_session(session_id: str):
    """Delete a session and its data."""
    if not state:
        raise HTTPException(status_code=503, detail="App not initialized")

    try:
        deleted = state.session_manager.delete_session(session_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Session not found")
        return MessageResponse(message="Session deleted", success=True)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/sessions/{session_id}/data")
async def get_session_data(session_id: str):
    """Get data points for a session."""
    if not state:
        raise HTTPException(status_code=503, detail="App not initialized")

    session = state.session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    return state.session_manager.get_session_data(session_id)


@app.post("/api/sessions/start", response_model=Session)
async def start_session():
    """Start a new recording session."""
    if not state:
        raise HTTPException(status_code=503, detail="App not initialized")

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


@app.post("/api/sessions/stop", response_model=Session)
async def stop_session():
    """Stop the current recording session."""
    if not state:
        raise HTTPException(status_code=503, detail="App not initialized")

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

# Standard BLE service/characteristic UUIDs and their names
GATT_SERVICE_NAMES = {
    "00001800-0000-1000-8000-00805f9b34fb": "Generic Access",
    "00001801-0000-1000-8000-00805f9b34fb": "Generic Attribute",
    "0000180a-0000-1000-8000-00805f9b34fb": "Device Information",
    "0000180d-0000-1000-8000-00805f9b34fb": "Heart Rate",
    "0000180f-0000-1000-8000-00805f9b34fb": "Battery Service",
    "00001810-0000-1000-8000-00805f9b34fb": "Blood Pressure",
    "00001816-0000-1000-8000-00805f9b34fb": "Cycling Speed and Cadence",
    "00001818-0000-1000-8000-00805f9b34fb": "Cycling Power",
    "00001819-0000-1000-8000-00805f9b34fb": "Location and Navigation",
}

GATT_CHAR_NAMES = {
    "00002a00-0000-1000-8000-00805f9b34fb": "Device Name",
    "00002a01-0000-1000-8000-00805f9b34fb": "Appearance",
    "00002a19-0000-1000-8000-00805f9b34fb": "Battery Level",
    "00002a23-0000-1000-8000-00805f9b34fb": "System ID",
    "00002a24-0000-1000-8000-00805f9b34fb": "Model Number",
    "00002a25-0000-1000-8000-00805f9b34fb": "Serial Number",
    "00002a26-0000-1000-8000-00805f9b34fb": "Firmware Revision",
    "00002a27-0000-1000-8000-00805f9b34fb": "Hardware Revision",
    "00002a28-0000-1000-8000-00805f9b34fb": "Software Revision",
    "00002a29-0000-1000-8000-00805f9b34fb": "Manufacturer Name",
    "00002a37-0000-1000-8000-00805f9b34fb": "Heart Rate Measurement",
    "00002a38-0000-1000-8000-00805f9b34fb": "Body Sensor Location",
    "00002a39-0000-1000-8000-00805f9b34fb": "Heart Rate Control Point",
}

# Device Information Service characteristic UUIDs
DEVICE_INFO_CHARS = {
    "manufacturer": "00002a29-0000-1000-8000-00805f9b34fb",
    "model": "00002a24-0000-1000-8000-00805f9b34fb",
    "serial": "00002a25-0000-1000-8000-00805f9b34fb",
    "hardware_rev": "00002a27-0000-1000-8000-00805f9b34fb",
    "firmware_rev": "00002a26-0000-1000-8000-00805f9b34fb",
    "software_rev": "00002a28-0000-1000-8000-00805f9b34fb",
}


class ExploreRequest(BaseModel):
    name: str = "Unknown"
    rssi: int = 0


@app.post("/api/device/{address}/explore", response_model=DeviceExploreResponse)
async def explore_device(address: str, request: ExploreRequest):
    """
    Temporarily connect to a device to discover its GATT services and characteristics.
    
    WARNING: This will disconnect the device from any other controller it's connected to.
    """
    if not state:
        raise HTTPException(status_code=503, detail="App not initialized")

    from bleak import BleakClient
    from bleak.exc import BleakError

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


# ============================================================================
# Entry Point
# ============================================================================

def main():
    """Run the app with uvicorn."""
    import uvicorn
    uvicorn.run(
        "hrv.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
    )


if __name__ == "__main__":
    main()
