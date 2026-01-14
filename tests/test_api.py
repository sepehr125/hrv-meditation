"""Tests for API endpoints."""

import asyncio
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from hrv.main import app, AppState
from hrv.api.websocket import ConnectionManager


# ============================================================================
# WebSocket Manager Tests
# ============================================================================

class TestConnectionManager:
    """Tests for WebSocket connection manager."""

    @pytest.fixture
    def manager(self):
        return ConnectionManager()

    @pytest.fixture
    def mock_websocket(self):
        ws = AsyncMock()
        ws.send_text = AsyncMock()
        return ws

    async def test_connect_accepts_websocket(self, manager, mock_websocket):
        """Connect accepts the websocket and adds to list."""
        await manager.connect(mock_websocket)

        mock_websocket.accept.assert_called_once()
        assert mock_websocket in manager.active_connections

    async def test_disconnect_removes_websocket(self, manager, mock_websocket):
        """Disconnect removes websocket from list."""
        await manager.connect(mock_websocket)
        await manager.disconnect(mock_websocket)

        assert mock_websocket not in manager.active_connections

    async def test_disconnect_handles_missing(self, manager, mock_websocket):
        """Disconnect handles websocket not in list."""
        # Should not raise
        await manager.disconnect(mock_websocket)

    async def test_broadcast_sends_to_all(self, manager):
        """Broadcast sends message to all connected clients."""
        ws1 = AsyncMock()
        ws2 = AsyncMock()
        await manager.connect(ws1)
        await manager.connect(ws2)

        await manager.broadcast({"type": "test", "data": 123})

        ws1.send_text.assert_called_once()
        ws2.send_text.assert_called_once()
        # Check JSON format
        call_arg = ws1.send_text.call_args[0][0]
        assert '"type": "test"' in call_arg

    async def test_broadcast_removes_failed_connections(self, manager):
        """Broadcast removes connections that fail to send."""
        ws_good = AsyncMock()
        ws_bad = AsyncMock()
        ws_bad.send_text.side_effect = Exception("Connection lost")

        await manager.connect(ws_good)
        await manager.connect(ws_bad)

        await manager.broadcast({"test": True})

        assert ws_good in manager.active_connections
        assert ws_bad not in manager.active_connections

    async def test_broadcast_handles_empty(self, manager):
        """Broadcast handles no connections gracefully."""
        # Should not raise
        await manager.broadcast({"test": True})

    async def test_connection_count(self, manager, mock_websocket):
        """Connection count reflects active connections."""
        assert manager.connection_count == 0

        await manager.connect(mock_websocket)
        assert manager.connection_count == 1

        await manager.disconnect(mock_websocket)
        assert manager.connection_count == 0


# ============================================================================
# REST API Tests
# ============================================================================

@pytest.fixture
def temp_data_dir():
    """Create a temporary data directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def app_state(temp_data_dir):
    """Create an app state for testing."""
    return AppState(data_dir=temp_data_dir)


def _setup_state_for_testing(app_state):
    """Configure both global state and dependency injection for testing."""
    import hrv.main as main_module
    from hrv.api import set_state_dependency

    original_state = main_module.state
    main_module.state = app_state

    # Configure dependency injection to return the test state
    set_state_dependency(lambda: app_state)

    return original_state


def _restore_state(original_state):
    """Restore original state after testing."""
    import hrv.main as main_module
    main_module.state = original_state


@pytest.fixture
def client_with_state(app_state):
    """Create a test client with mocked state."""
    original_state = _setup_state_for_testing(app_state)

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client

    _restore_state(original_state)


@pytest.fixture
def isolated_client(temp_data_dir):
    """Create a fully isolated test client with fresh state each time."""
    fresh_state = AppState(data_dir=temp_data_dir)
    original_state = _setup_state_for_testing(fresh_state)

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, fresh_state

    _restore_state(original_state)


class TestStatusEndpoint:
    """Tests for /api/status endpoint."""

    def test_status_no_connection(self, client_with_state):
        """Status shows no connection when not connected."""
        response = client_with_state.get("/api/status")

        assert response.status_code == 200
        data = response.json()
        assert data["ble_connected"] is False
        assert data["device_name"] is None
        assert data["active_session_id"] is None
        assert data["streaming"] is False


class TestSessionEndpoints:
    """Tests for session-related endpoints."""

    def test_list_sessions_empty(self, client_with_state):
        """List sessions returns empty when none exist."""
        response = client_with_state.get("/api/sessions")

        assert response.status_code == 200
        assert response.json() == []

    def test_start_session(self, client_with_state):
        """Can start a new session."""
        response = client_with_state.post("/api/sessions/start")

        assert response.status_code == 200
        data = response.json()
        assert "id" in data
        assert data["is_active"] is True

    def test_start_session_twice_fails(self, client_with_state):
        """Cannot start session when one is active."""
        client_with_state.post("/api/sessions/start")
        response = client_with_state.post("/api/sessions/start")

        assert response.status_code == 400
        assert "already active" in response.json()["detail"]

    def test_stop_session(self, client_with_state):
        """Can stop an active session."""
        client_with_state.post("/api/sessions/start")
        response = client_with_state.post("/api/sessions/stop")

        assert response.status_code == 200
        data = response.json()
        assert data["is_active"] is False
        assert data["ended_at"] is not None

    def test_stop_session_without_active_fails(self, client_with_state):
        """Cannot stop session when none active."""
        response = client_with_state.post("/api/sessions/stop")

        assert response.status_code == 400
        assert "No active session" in response.json()["detail"]

    def test_get_session(self, client_with_state):
        """Can get a specific session by ID."""
        # Create and end a session
        start_resp = client_with_state.post("/api/sessions/start")
        session_id = start_resp.json()["id"]
        client_with_state.post("/api/sessions/stop")

        response = client_with_state.get(f"/api/sessions/{session_id}")

        assert response.status_code == 200
        assert response.json()["id"] == session_id

    def test_get_session_not_found(self, client_with_state):
        """Returns 404 for non-existent session."""
        response = client_with_state.get("/api/sessions/not-a-real-id")

        assert response.status_code == 404

    def test_list_sessions_after_create(self, isolated_client):
        """Sessions appear in list after creation."""
        client, _ = isolated_client
        client.post("/api/sessions/start")
        client.post("/api/sessions/stop")

        response = client.get("/api/sessions")

        assert response.status_code == 200
        sessions = response.json()
        assert len(sessions) == 1


@dataclass
class MockDevice:
    """Mock BLE device for testing."""
    name: str
    address: str
    rssi: int
    has_heart_rate_service: bool


class TestScanEndpoint:
    """Tests for /api/scan endpoint."""

    def test_scan_returns_devices(self, isolated_client):
        """Scan returns discovered devices."""
        client, _ = isolated_client
        mock_devices = [
            MockDevice(
                name="HeartMath-HRV-H7682",
                address="B4ECEBDF-4755",
                rssi=-55,
                has_heart_rate_service=True,
            ),
        ]

        with patch("hrv.api.routes.scan_for_heart_rate_devices", new_callable=AsyncMock) as mock_scan:
            mock_scan.return_value = mock_devices
            response = client.post("/api/scan")

        assert response.status_code == 200
        devices = response.json()
        assert len(devices) == 1
        assert devices[0]["name"] == "HeartMath-HRV-H7682"


class TestConnectEndpoint:
    """Tests for /api/connect endpoint."""

    def test_connect_creates_client(self, isolated_client):
        """Connect creates BLE client and attempts connection."""
        client, app_state = isolated_client

        mock_client = AsyncMock()
        mock_client.connect = AsyncMock(return_value=True)
        mock_client.start_streaming = AsyncMock()
        mock_client.is_connected = True

        with patch.object(app_state, "create_ble_client", return_value=mock_client):
            response = client.post(
                "/api/connect",
                json={"address": "test-addr", "name": "Test Device"},
            )

        assert response.status_code == 200
        assert response.json()["success"] is True


class TestIndexEndpoint:
    """Tests for index endpoint."""

    def test_index_returns_message_when_no_static(self, client_with_state):
        """Index returns JSON when no static files."""
        response = client_with_state.get("/")

        # Either returns HTML or JSON depending on static files
        assert response.status_code == 200
