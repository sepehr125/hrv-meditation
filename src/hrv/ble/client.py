"""BLE client for connecting to heart rate monitors and streaming data."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto

from bleak import BleakClient
from bleak.exc import BleakError

from hrv.ble.parser import HeartRateData, parse_heart_rate_data


# Standard BLE UUIDs
HEART_RATE_SERVICE_UUID = "0000180d-0000-1000-8000-00805f9b34fb"
HEART_RATE_MEASUREMENT_UUID = "00002a37-0000-1000-8000-00805f9b34fb"
BATTERY_LEVEL_UUID = "00002a19-0000-1000-8000-00805f9b34fb"


class ConnectionState(Enum):
    """BLE connection state."""

    DISCONNECTED = auto()
    CONNECTING = auto()
    CONNECTED = auto()
    STREAMING = auto()


@dataclass
class DeviceInfo:
    """Connected device information."""

    name: str
    address: str
    mtu: int
    battery_level: int | None = None


# Type alias for callbacks
HeartRateCallback = Callable[[HeartRateData], None]
StateCallback = Callable[[ConnectionState, str | None], None]


class BLEHeartRateClient:
    """
    Async BLE client for heart rate monitors.

    Manages connection lifecycle and streams heart rate data via callbacks.
    """

    def __init__(
        self,
        on_heart_rate: HeartRateCallback | None = None,
        on_state_change: StateCallback | None = None,
    ):
        """
        Initialize the BLE client.

        Args:
            on_heart_rate: Callback invoked for each heart rate measurement
            on_state_change: Callback invoked on connection state changes
        """
        self._on_heart_rate = on_heart_rate
        self._on_state_change = on_state_change
        self._client: BleakClient | None = None
        self._state = ConnectionState.DISCONNECTED
        self._device_info: DeviceInfo | None = None
        self._stop_event = asyncio.Event()

    @property
    def state(self) -> ConnectionState:
        """Current connection state."""
        return self._state

    @property
    def device_info(self) -> DeviceInfo | None:
        """Information about connected device, or None if not connected."""
        return self._device_info

    @property
    def is_connected(self) -> bool:
        """Whether currently connected to a device."""
        return self._state in (ConnectionState.CONNECTED, ConnectionState.STREAMING)

    def _set_state(self, state: ConnectionState, message: str | None = None) -> None:
        """Update state and notify callback."""
        self._state = state
        if self._on_state_change:
            self._on_state_change(state, message)

    def _handle_hr_notification(self, _sender: int, data: bytearray) -> None:
        """Handle incoming heart rate notification."""
        try:
            hr_data = parse_heart_rate_data(data)
            if self._on_heart_rate:
                self._on_heart_rate(hr_data)
        except ValueError as e:
            # Log but don't crash on parse errors
            print(f"Warning: Failed to parse HR data: {e}")

    def _handle_disconnect(self, _client: BleakClient) -> None:
        """Handle unexpected disconnection."""
        self._set_state(ConnectionState.DISCONNECTED, "Device disconnected")
        self._device_info = None
        self._stop_event.set()

    async def connect(self, address: str, name: str = "Unknown") -> bool:
        """
        Connect to a BLE device.

        Args:
            address: Device address (UUID on macOS)
            name: Device name for display

        Returns:
            True if connection successful
        """
        if self.is_connected:
            return True

        self._set_state(ConnectionState.CONNECTING, f"Connecting to {name}...")
        self._stop_event.clear()

        try:
            self._client = BleakClient(
                address,
                disconnected_callback=self._handle_disconnect,
            )
            await self._client.connect(timeout=20.0)

            # Read battery level if available
            battery = None
            try:
                battery_data = await self._client.read_gatt_char(BATTERY_LEVEL_UUID)
                battery = battery_data[0]
            except Exception:
                pass  # Battery service not available

            self._device_info = DeviceInfo(
                name=name,
                address=address,
                mtu=self._client.mtu_size,
                battery_level=battery,
            )

            self._set_state(ConnectionState.CONNECTED, f"Connected to {name}")
            return True

        except (BleakError, asyncio.TimeoutError) as e:
            self._set_state(ConnectionState.DISCONNECTED, f"Connection failed: {e}")
            self._client = None
            return False

    async def start_streaming(self) -> None:
        """
        Start streaming heart rate data.

        Must be connected first. Runs until stop_streaming() is called
        or device disconnects.
        """
        if not self._client or not self._client.is_connected:
            raise RuntimeError("Not connected to device")

        self._set_state(ConnectionState.STREAMING, "Streaming heart rate data")

        try:
            await self._client.start_notify(
                HEART_RATE_MEASUREMENT_UUID,
                self._handle_hr_notification,
            )

            # Wait until stop is requested or disconnect occurs
            await self._stop_event.wait()

        finally:
            if self._client and self._client.is_connected:
                try:
                    await self._client.stop_notify(HEART_RATE_MEASUREMENT_UUID)
                except Exception:
                    pass

    async def stop_streaming(self) -> None:
        """Stop streaming heart rate data."""
        self._stop_event.set()
        if self._state == ConnectionState.STREAMING:
            self._set_state(ConnectionState.CONNECTED, "Streaming stopped")

    async def disconnect(self) -> None:
        """Disconnect from the device."""
        self._stop_event.set()
        if self._client:
            try:
                await self._client.disconnect()
            except Exception:
                pass
            self._client = None
        self._device_info = None
        self._set_state(ConnectionState.DISCONNECTED, "Disconnected")
