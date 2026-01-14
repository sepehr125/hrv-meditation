"""
HeartMath HRV Visualization App

Main FastAPI application entry point.
"""

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from hrv.ble import BLEHeartRateClient, HeartRateData
from hrv.ble.client import ConnectionState
from hrv.session import SessionManager
from hrv.api import router, set_state_dependency, ConnectionManager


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

        # Update coherence tracker with RR data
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


def get_state() -> AppState:
    """Dependency function for routes to access state."""
    if state is None:
        raise RuntimeError("App not initialized")
    return state


# ============================================================================
# Lifespan Management
# ============================================================================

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
        data_dir = Path(__file__).parent.parent.parent / data_dir
    state = AppState(data_dir=data_dir)

    # Wire up dependency injection for routes
    set_state_dependency(get_state)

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

# Include API routes
app.include_router(router)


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
