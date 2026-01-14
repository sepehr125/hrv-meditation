"""Pydantic models for API requests and responses."""

from pydantic import BaseModel


class StatusResponse(BaseModel):
    """Current app status."""

    ble_connected: bool
    device_name: str | None
    device_address: str | None
    active_session_id: str | None
    streaming: bool


class ScanResult(BaseModel):
    """BLE scan result for a single device."""

    name: str
    address: str
    rssi: int
    has_heart_rate_service: bool


class ConnectRequest(BaseModel):
    """Request to connect to a BLE device."""

    address: str
    name: str = "Unknown"


class MessageResponse(BaseModel):
    """Simple success/failure message response."""

    message: str
    success: bool


class SessionUpdateRequest(BaseModel):
    """Request to update a session."""

    name: str | None = None


class ExploreRequest(BaseModel):
    """Request to explore a BLE device."""

    name: str = "Unknown"
    rssi: int = 0


class GattCharacteristic(BaseModel):
    """GATT characteristic info."""

    uuid: str
    name: str
    properties: list[str]


class GattService(BaseModel):
    """GATT service with characteristics."""

    uuid: str
    name: str
    characteristics: list[GattCharacteristic]


class DeviceInfoData(BaseModel):
    """Device information from Device Information Service."""

    manufacturer: str | None = None
    model: str | None = None
    serial: str | None = None
    hardware_rev: str | None = None
    firmware_rev: str | None = None
    software_rev: str | None = None


class DeviceExploreResponse(BaseModel):
    """Response from device exploration."""

    name: str
    address: str
    rssi: int
    services: list[GattService]
    device_info: DeviceInfoData | None = None
    battery_level: int | None = None
