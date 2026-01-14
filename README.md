# HRV Monitor

A real-time Heart Rate Variability (HRV) visualization app that connects to HeartMath Bluetooth devices and streams heart rate data with live charts and session recording.

## Overview

This app intercepts BLE (Bluetooth Low Energy) signals from HeartMath HRV sensors (e.g., Inner Balance) and provides:

- **Real-time heart rate streaming** via WebSocket
- **HRV metrics computation** (RMSSD, SDNN)
- **HeartMath coherence tracking** with real-time scoring
- **Session recording** with SQLite metadata + JSONL data logs
- **Live visualization** with Chart.js and session timer
- **Session management** - rename, delete, view history with data replay
- **Device exploration** - inspect GATT services and characteristics

![HRV Monitor Screenshot](docs/screenshot.png)

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         Browser (Frontend)                       │
│  ┌──────────┐  ┌──────────────┐  ┌────────────┐  ┌───────────┐ │
│  │ Device   │  │ Live Chart   │  │ RR Stream  │  │ History   │ │
│  │ Controls │  │ (Chart.js)   │  │ Sidebar    │  │ List      │ │
│  └──────────┘  └──────────────┘  └────────────┘  └───────────┘ │
└─────────────────────────┬───────────────────────────────────────┘
                          │ WebSocket (/ws) + REST API (/api/*)
┌─────────────────────────┴───────────────────────────────────────┐
│                      FastAPI Backend                             │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────────┐│
│  │ WebSocket    │  │ REST API     │  │ Session Manager        ││
│  │ Manager      │  │ Routes       │  │ (SQLite + JSONL)       ││
│  └──────────────┘  └──────────────┘  └────────────────────────┘│
│                          │                                       │
│  ┌───────────────────────┴──────────────────────────────────┐  │
│  │                    BLE Service                            │  │
│  │  ┌─────────────┐  ┌─────────────┐  ┌──────────────────┐  │  │
│  │  │ Scanner     │  │ Client      │  │ Parser           │  │  │
│  │  │ (discovery) │  │ (connect)   │  │ (HR data decode) │  │  │
│  │  └─────────────┘  └─────────────┘  └──────────────────┘  │  │
│  └──────────────────────────────────────────────────────────┘  │
└─────────────────────────┬───────────────────────────────────────┘
                          │ BLE GATT (CoreBluetooth via bleak)
┌─────────────────────────┴───────────────────────────────────────┐
│                    HeartMath Device                              │
│         Heart Rate Service (0x180D) + Measurement (0x2A37)       │
└─────────────────────────────────────────────────────────────────┘
```

## Project Structure

```
hrv/
├── src/hrv/
│   ├── __init__.py
│   ├── main.py              # FastAPI app entry point
│   ├── cli.py               # CLI utilities for testing BLE
│   ├── ble/
│   │   ├── __init__.py
│   │   ├── scanner.py       # BLE device discovery
│   │   ├── client.py        # BLE connection & streaming
│   │   └── parser.py        # Heart rate data parsing (pure functions)
│   ├── session/
│   │   ├── __init__.py
│   │   ├── models.py        # SQLAlchemy + Pydantic models
│   │   ├── manager.py       # Session lifecycle management
│   │   └── coherence.py     # HeartMath coherence algorithm
│   ├── api/
│   │   ├── __init__.py
│   │   ├── websocket.py     # WebSocket connection manager
│   │   └── routes.py        # REST API route definitions
│   └── static/
│       ├── index.html       # Main UI
│       ├── style.css        # Dark theme styles
│       └── app.js           # Frontend JavaScript
├── tests/
│   ├── __init__.py
│   ├── test_ble_parser.py   # 13 tests for HR data parsing
│   ├── test_session_manager.py  # 20 tests for session management
│   └── test_api.py          # 19 tests for API endpoints
├── data/                    # Created at runtime
│   ├── hrv.db              # SQLite database (sessions table)
│   └── sessions/           # JSONL log files (one per session)
├── pyproject.toml
├── .gitignore
└── README.md
```

## Quick Start

### Prerequisites

- Python 3.12+
- macOS (uses CoreBluetooth via bleak)
- HeartMath BLE sensor (Inner Balance or similar)

### Installation

```bash
# Clone and enter directory
cd hrv

# Create virtual environment and install
uv venv
source .venv/bin/activate
uv pip install -e ".[dev]"
```

### Running the App

```bash
# Start the server
python -m hrv.main

# Opens at http://127.0.0.1:8000
```

### Running Tests

```bash
pytest -v
# 52 tests should pass
```

## Usage

1. **Put HeartMath device in pairing mode** - Clip to earlobe, wait for LED to blink
2. **Open http://127.0.0.1:8000** in your browser
3. **Click "Scan"** to discover BLE devices
4. **Select your HeartMath device** from the list
5. **Click "Connect"** - Status will change to "Streaming"
6. **Click "Start Session"** to begin recording
7. **Watch live data** - HR chart updates, RR intervals stream, HRV metrics compute
8. **Click "Stop"** to end session - Data saved to database and log file

## API Reference

### REST Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/status` | Current BLE connection and session status |
| `POST` | `/api/scan` | Scan for BLE heart rate devices (5s timeout) |
| `POST` | `/api/connect` | Connect to device `{address, name}` |
| `POST` | `/api/disconnect` | Disconnect from current device |
| `GET` | `/api/sessions` | List all sessions (most recent first) |
| `GET` | `/api/sessions/{id}` | Get specific session details |
| `GET` | `/api/sessions/{id}/data` | Get all data points for a session |
| `PATCH` | `/api/sessions/{id}` | Update session name `{name}` |
| `DELETE` | `/api/sessions/{id}` | Delete session and its data |
| `POST` | `/api/sessions/start` | Start new recording session |
| `POST` | `/api/sessions/stop` | Stop current session, compute stats |
| `POST` | `/api/device/{address}/explore` | Explore device GATT services `{name, rssi}` |

### WebSocket

Connect to `/ws` for real-time updates. Messages are JSON with a `type` field:

```javascript
// Heart rate data
{ "type": "hr", "hr": 72, "rr": [789, 773], "contact": true, "ts": "2026-01-14T12:00:00" }

// Coherence update (every ~5 seconds)
{ "type": "coherence", "ratio": 1.25, "level": "high", "peak_frequency": 0.102 }

// Status update
{ "type": "status", "state": "STREAMING", "connected": true, "streaming": true }

// Session events
{ "type": "session", "action": "started", "session_id": "uuid" }
{ "type": "session", "action": "ended", "session_id": "uuid" }
```

## BLE Details

### HeartMath Device Characteristics

The HeartMath sensor uses standard BLE Heart Rate Profile:

| Service | UUID | Description |
|---------|------|-------------|
| Heart Rate | `0x180D` | Heart rate service |
| Device Info | `0x180A` | Manufacturer info |
| Battery | `0x180F` | Battery level |

| Characteristic | UUID | Description |
|----------------|------|-------------|
| HR Measurement | `0x2A37` | Heart rate + RR intervals (notify) |
| Body Sensor Location | `0x2A38` | Sensor position (read) |
| HR Control Point | `0x2A39` | Reset energy expended (write) |
| Battery Level | `0x2A19` | Battery percentage (read/notify) |

### HR Measurement Data Format

The `0x2A37` characteristic returns bytes:

```
Byte 0: Flags
  - Bit 0: HR format (0=UINT8, 1=UINT16)
  - Bit 1: Sensor contact supported
  - Bit 2: Sensor contact detected
  - Bit 3: Energy expended present
  - Bit 4: RR-interval present

Byte 1-2: Heart rate value (8 or 16 bit)
Byte N+: RR intervals (16-bit, 1/1024 sec units)
```

The parser in `src/hrv/ble/parser.py` handles all flag combinations.

### macOS BLE Notes

- **Bluetooth permission required** - Terminal/Cursor must have Bluetooth access in System Settings
- **BLE devices don't appear in System Preferences** - This is normal; use the app's scan feature
- **Device may stop advertising** if connected to another device (e.g., iPhone app)

## Data Storage

### SQLite Database (`data/hrv.db`)

```sql
CREATE TABLE sessions (
    id TEXT PRIMARY KEY,        -- UUID
    started_at DATETIME,
    ended_at DATETIME,
    name TEXT,                  -- User-editable session name
    device_name TEXT,
    device_address TEXT,
    log_file TEXT,              -- Path to JSONL file
    stats JSON                  -- Computed metrics
);
```

### Session Log Files (`data/sessions/session_*.jsonl`)

One JSON object per line (JSONL format):

```json
{"ts": "2026-01-14T12:00:00", "hr": 72, "rr": [789, 773], "contact": true}
{"ts": "2026-01-14T12:00:02", "hr": 74, "rr": [766, 781], "contact": true}
{"ts": "2026-01-14T12:00:05", "coherence": {"ratio": 0.85, "level": "medium", "peak_frequency": 0.098}}
```

### Computed Statistics

When a session ends, these metrics are computed and stored in `stats`:

| Metric | Description |
|--------|-------------|
| `duration_seconds` | Session length |
| `data_points` | Number of HR measurements |
| `avg_heart_rate` | Mean HR over session |
| `min_heart_rate` | Minimum HR |
| `max_heart_rate` | Maximum HR |
| `rmssd` | Root mean square of successive RR differences (ms) |
| `sdnn` | Standard deviation of RR intervals (ms) |

### Coherence Algorithm

The app implements the HeartMath coherence algorithm (McCraty et al. 2009):

1. **Interpolation** - RR intervals resampled to uniform 4 Hz
2. **FFT** - Power spectral density computed with Hanning window
3. **Peak detection** - Find max power in 0.04-0.26 Hz coherence band
4. **Ratio calculation** - `peak_power / (total_power - peak_power)`

Coherence levels:
- **Low** (red): ratio < 0.5
- **Medium** (blue): ratio 0.5 - 1.0
- **High** (green): ratio > 1.0

## CLI Utilities

For debugging BLE without the web UI:

```bash
# Scan for devices
python -m hrv.cli scan

# Connect and stream (30 seconds)
python -m hrv.cli
```

## Development

### Key Dependencies

| Package | Purpose |
|---------|---------|
| `bleak` | Cross-platform BLE (CoreBluetooth on macOS) |
| `fastapi` | Web framework |
| `uvicorn` | ASGI server |
| `sqlalchemy` | Database ORM |
| `aiosqlite` | Async SQLite driver |
| `pydantic` | Data validation |
| `numpy` | Coherence algorithm (FFT, signal processing) |
| `pytest` | Testing |
| `pytest-asyncio` | Async test support |
| `httpx` | API testing |

### Adding New Features

1. **New BLE functionality** - Add to `src/hrv/ble/`, ensure pure functions are testable
2. **New API endpoints** - Add to `src/hrv/main.py`, update tests in `tests/test_api.py`
3. **New session data** - Update models in `src/hrv/session/models.py`
4. **Frontend changes** - Edit files in `src/hrv/static/`

### Test Strategy

- **Unit tests** for pure functions (parser, HRV calculations)
- **Integration tests** for API endpoints with mocked BLE
- **Manual testing** required for actual BLE device connection

## Known Issues / Future Work

1. **Auto-reconnect** - Device disconnection doesn't auto-reconnect yet
2. **Export** - No CSV/JSON export feature for sessions
3. **Multiple devices** - Only one device connection supported
4. **Alerts** - No HR zone alerts or anomaly detection
5. **Mobile** - UI is responsive but not optimized for mobile use

## References

- [BLE Heart Rate Profile Spec](https://www.bluetooth.com/specifications/specs/heart-rate-profile-1-0/)
- [Bleak Documentation](https://bleak.readthedocs.io/)
- [HeartMath Inner Balance](https://www.heartmath.com/innerbalance/)
- [HRV Metrics (RMSSD, SDNN)](https://www.hrv4training.com/blog/heart-rate-variability-hrv-features-and-how-to-use-them)
- [HeartMath Coherence Research](docs/heartmath_coherence.pdf) - McCraty et al. (2009)
