/**
 * HRV Monitor - Frontend Application
 */

// ============================================================================
// State
// ============================================================================

const state = {
    ws: null,
    connected: false,
    streaming: false,
    selectedDevice: null,
    activeSession: null,
    chart: null,
    hrData: [],
    rrData: [],
    maxDataPoints: 60, // 1 minute of data at ~1Hz
    viewMode: 'live',        // 'live' | 'history'
    viewingSessionId: null,  // session ID when viewing history
    editMode: false,         // edit mode for session list
    sessionStartTime: null,  // timestamp when session started
    timerInterval: null,     // interval ID for timer updates
};

// ============================================================================
// DOM Elements
// ============================================================================

const elements = {
    connectionStatus: document.getElementById('connectionStatus'),
    // Device dropdown elements
    deviceDropdown: document.getElementById('deviceDropdown'),
    deviceDropdownTrigger: document.getElementById('deviceDropdownTrigger'),
    deviceDropdownMenu: document.getElementById('deviceDropdownMenu'),
    deviceDropdownName: document.getElementById('deviceDropdownName'),
    deviceDropdownStatus: document.getElementById('deviceDropdownStatus'),
    dropdownConnectedInfo: document.getElementById('dropdownConnectedInfo'),
    connectedDeviceName: document.getElementById('connectedDeviceName'),
    connectedDeviceAddress: document.getElementById('connectedDeviceAddress'),
    disconnectBtn: document.getElementById('disconnectBtn'),
    deviceList: document.getElementById('deviceList'),
    scanBtn: document.getElementById('scanBtn'),
    scanBtnText: document.getElementById('scanBtnText'),
    // Session elements
    startBtn: document.getElementById('startBtn'),
    stopBtn: document.getElementById('stopBtn'),
    sessionInfo: document.getElementById('sessionInfo'),
    sessionList: document.getElementById('sessionList'),
    currentHR: document.getElementById('currentHR'),
    coherenceScore: document.getElementById('coherenceScore'),
    hrChart: document.getElementById('hrChart'),
    rrStream: document.getElementById('rrStream'),
    rmssdValue: document.getElementById('rmssdValue'),
    sdnnValue: document.getElementById('sdnnValue'),
    avgHRValue: document.getElementById('avgHRValue'),
    liveBtn: document.getElementById('liveBtn'),
    editBtn: document.getElementById('editBtn'),
    sessionTimer: document.getElementById('sessionTimer'),
    timerValue: document.getElementById('timerValue'),
};

// ============================================================================
// WebSocket
// ============================================================================

function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws`;
    
    state.ws = new WebSocket(wsUrl);
    
    state.ws.onopen = () => {
        console.log('WebSocket connected');
        updateConnectionStatus('connected');
    };
    
    state.ws.onclose = () => {
        console.log('WebSocket disconnected');
        updateConnectionStatus('disconnected');
        // Reconnect after delay
        setTimeout(connectWebSocket, 3000);
    };
    
    state.ws.onerror = (error) => {
        console.error('WebSocket error:', error);
    };
    
    state.ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        handleMessage(data);
    };
}

function handleMessage(data) {
    switch (data.type) {
        case 'hr':
            handleHeartRateData(data);
            break;
        case 'coherence':
            handleCoherenceData(data);
            break;
        case 'status':
            handleStatusUpdate(data);
            break;
        case 'session':
            handleSessionUpdate(data);
            break;
        case 'connected':
            console.log('WebSocket:', data.message);
            break;
    }
}

function handleCoherenceData(data) {
    // Ignore coherence updates while viewing history
    if (state.viewMode === 'history') return;
    
    // Update coherence display
    const scoreEl = elements.coherenceScore;
    const valueEl = scoreEl.querySelector('.coherence-value');
    
    // Update value
    valueEl.textContent = data.ratio.toFixed(1);
    
    // Update level class for color coding
    scoreEl.classList.remove('low', 'medium', 'high');
    scoreEl.classList.add(data.level);
}

function handleHeartRateData(data) {
    // Ignore live data while viewing history
    if (state.viewMode === 'history') return;
    
    // Update current HR display
    const hrValue = elements.currentHR.querySelector('.hr-value');
    hrValue.textContent = data.hr;
    
    // Add to chart data
    const timestamp = new Date(data.ts);
    const timeLabel = timestamp.toLocaleTimeString('en-US', { 
        hour12: false, 
        hour: '2-digit', 
        minute: '2-digit', 
        second: '2-digit' 
    });
    
    state.hrData.push({ time: timeLabel, hr: data.hr, rr: data.rr || [] });
    
    // Keep only recent data
    if (state.hrData.length > state.maxDataPoints) {
        state.hrData.shift();
    }
    
    // Update chart
    updateChart();
    
    // Update RR stream
    if (data.rr && data.rr.length > 0) {
        addRRData(timeLabel, data.rr);
        state.rrData.push(...data.rr);
        
        // Keep only recent RR data for stats
        while (state.rrData.length > 100) {
            state.rrData.shift();
        }
        
        // Update HRV stats
        updateHRVStats();
    }
}

function handleStatusUpdate(data) {
    state.connected = data.connected;
    state.streaming = data.streaming;
    
    if (data.streaming) {
        updateConnectionStatus('streaming');
    } else if (data.connected) {
        updateConnectionStatus('connected');
    } else {
        updateConnectionStatus('disconnected');
    }
    
    // Update dropdown state
    updateDeviceDropdownState();
    
    // Update UI state
    elements.startBtn.disabled = !data.connected;
}

function handleSessionUpdate(data) {
    if (data.action === 'started') {
        state.activeSession = data.session_id;
        elements.sessionInfo.textContent = 'Recording...';
    } else if (data.action === 'ended') {
        state.activeSession = null;
        elements.sessionInfo.textContent = '';
        loadSessions();
    }
}

// ============================================================================
// Chart
// ============================================================================

function initChart() {
    const ctx = elements.hrChart.getContext('2d');
    
    state.chart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: [],
            datasets: [{
                label: 'Heart Rate',
                data: [],
                borderColor: '#ff6b6b',
                backgroundColor: 'rgba(255, 107, 107, 0.1)',
                borderWidth: 2,
                fill: true,
                tension: 0.3,
                pointRadius: 0,
                pointHoverRadius: 4,
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: {
                duration: 300,
            },
            interaction: {
                intersect: false,
                mode: 'index',
            },
            plugins: {
                legend: {
                    display: false,
                },
                tooltip: {
                    backgroundColor: '#1a1a1f',
                    titleColor: '#f0f0f2',
                    bodyColor: '#ff6b6b',
                    borderColor: '#2a2a35',
                    borderWidth: 1,
                    padding: 12,
                    displayColors: false,
                    callbacks: {
                        label: (context) => {
                            const point = state.hrData[context.dataIndex];
                            const lines = [`${context.parsed.y} BPM`];
                            if (point && point.rr && point.rr.length > 0) {
                                lines.push(`RR: ${point.rr.map(r => Math.round(r)).join(', ')} ms`);
                            }
                            if (point && point.coherence) {
                                lines.push(`Coherence: ${point.coherence.ratio.toFixed(1)} (${point.coherence.level})`);
                            }
                            return lines;
                        }
                    }
                }
            },
            scales: {
                x: {
                    display: true,
                    grid: {
                        color: '#2a2a35',
                        drawBorder: false,
                    },
                    ticks: {
                        color: '#555566',
                        font: {
                            family: "'JetBrains Mono', monospace",
                            size: 10,
                        },
                        maxRotation: 0,
                        maxTicksLimit: 6,
                    }
                },
                y: {
                    display: true,
                    min: 40,
                    max: 120,
                    grid: {
                        color: '#2a2a35',
                        drawBorder: false,
                    },
                    ticks: {
                        color: '#555566',
                        font: {
                            family: "'JetBrains Mono', monospace",
                            size: 10,
                        },
                        stepSize: 20,
                    }
                }
            }
        }
    });
}

function updateChart() {
    if (!state.chart) return;
    
    state.chart.data.labels = state.hrData.map(d => d.time);
    state.chart.data.datasets[0].data = state.hrData.map(d => d.hr);
    state.chart.update('none');
}

// ============================================================================
// HRV Statistics
// ============================================================================

function updateHRVStats() {
    if (state.rrData.length < 2) return;
    
    // Calculate SDNN
    const mean = state.rrData.reduce((a, b) => a + b, 0) / state.rrData.length;
    const variance = state.rrData.reduce((sum, rr) => sum + Math.pow(rr - mean, 2), 0) / state.rrData.length;
    const sdnn = Math.sqrt(variance);
    
    // Calculate RMSSD
    let sumSquaredDiffs = 0;
    for (let i = 1; i < state.rrData.length; i++) {
        const diff = state.rrData[i] - state.rrData[i - 1];
        sumSquaredDiffs += diff * diff;
    }
    const rmssd = Math.sqrt(sumSquaredDiffs / (state.rrData.length - 1));
    
    // Calculate average HR from RR
    const avgRR = mean;
    const avgHR = Math.round(60000 / avgRR);
    
    // Update display
    elements.rmssdValue.textContent = rmssd.toFixed(1);
    elements.sdnnValue.textContent = sdnn.toFixed(1);
    elements.avgHRValue.textContent = avgHR;
}

// ============================================================================
// Session Timer
// ============================================================================

function formatDuration(seconds) {
    const hrs = Math.floor(seconds / 3600);
    const mins = Math.floor((seconds % 3600) / 60);
    const secs = Math.floor(seconds % 60);
    
    if (hrs > 0) {
        return `${hrs}:${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
    }
    return `${mins}:${secs.toString().padStart(2, '0')}`;
}

function startTimer() {
    state.sessionStartTime = Date.now();
    elements.sessionTimer.style.display = 'flex';
    elements.sessionTimer.classList.add('recording');
    elements.timerValue.textContent = '0:00';
    
    state.timerInterval = setInterval(() => {
        const elapsed = Math.floor((Date.now() - state.sessionStartTime) / 1000);
        elements.timerValue.textContent = formatDuration(elapsed);
    }, 1000);
}

function stopTimer() {
    if (state.timerInterval) {
        clearInterval(state.timerInterval);
        state.timerInterval = null;
    }
    elements.sessionTimer.classList.remove('recording');
    elements.sessionTimer.style.display = 'none';
    state.sessionStartTime = null;
}

function showHistoricalDuration(durationSeconds) {
    elements.sessionTimer.style.display = 'flex';
    elements.sessionTimer.classList.remove('recording');
    elements.timerValue.textContent = formatDuration(durationSeconds);
}

// ============================================================================
// RR Stream
// ============================================================================

function addRRData(time, rrValues) {
    const container = elements.rrStream;
    
    // Clear empty state
    if (container.querySelector('.empty-state')) {
        container.innerHTML = '';
    }
    
    // Create new item
    const item = document.createElement('div');
    item.className = 'rr-item';
    item.innerHTML = `
        <span class="rr-time">${time}</span>
        <span class="rr-values">${rrValues.map(r => Math.round(r)).join(' ')}</span>
    `;
    
    // Insert at top
    container.insertBefore(item, container.firstChild);
    
    // Limit items
    while (container.children.length > 50) {
        container.removeChild(container.lastChild);
    }
}

// ============================================================================
// Device Dropdown
// ============================================================================

function toggleDeviceDropdown() {
    elements.deviceDropdown.classList.toggle('open');
}

function closeDeviceDropdown() {
    elements.deviceDropdown.classList.remove('open');
}

function updateDeviceDropdownState() {
    const dropdown = elements.deviceDropdown;
    
    // Update dropdown classes
    dropdown.classList.remove('connected', 'streaming');
    if (state.connected) {
        dropdown.classList.add('connected');
    }
    if (state.streaming) {
        dropdown.classList.add('streaming');
    }
    
    // Update trigger text
    if (state.connected && state.selectedDevice) {
        elements.deviceDropdownName.textContent = state.selectedDevice.name;
        elements.deviceDropdownStatus.textContent = state.streaming ? 'Streaming' : 'Connected';
        
        // Show connected info in dropdown
        elements.dropdownConnectedInfo.style.display = 'flex';
        elements.connectedDeviceName.textContent = state.selectedDevice.name;
        elements.connectedDeviceAddress.textContent = state.selectedDevice.address;
    } else {
        elements.deviceDropdownName.textContent = 'No device';
        elements.deviceDropdownStatus.textContent = 'Tap to connect';
        elements.dropdownConnectedInfo.style.display = 'none';
    }
}

// ============================================================================
// API Functions
// ============================================================================

async function fetchStatus() {
    try {
        const response = await fetch('/api/status');
        const data = await response.json();
        
        state.connected = data.ble_connected;
        state.streaming = data.streaming;
        state.activeSession = data.active_session_id;
        
        // Restore selected device from status if connected
        if (data.ble_connected && data.device_name) {
            state.selectedDevice = {
                name: data.device_name,
                address: data.device_address || '',
            };
        }
        
        updateUIFromStatus(data);
    } catch (error) {
        console.error('Failed to fetch status:', error);
    }
}

async function scanDevices() {
    elements.scanBtn.disabled = true;
    elements.scanBtn.classList.add('scanning');
    elements.scanBtnText.textContent = 'Scanning...';
    elements.deviceList.innerHTML = '';
    
    try {
        const response = await fetch('/api/scan', { method: 'POST' });
        const devices = await response.json();
        
        displayDevices(devices);
    } catch (error) {
        console.error('Scan failed:', error);
        elements.deviceList.innerHTML = '<p class="empty-state">Scan failed</p>';
    } finally {
        elements.scanBtn.disabled = false;
        elements.scanBtn.classList.remove('scanning');
        elements.scanBtnText.textContent = 'Scan for devices';
    }
}

async function connectDevice(device) {
    // Use passed device or fall back to selected
    const targetDevice = device || state.selectedDevice;
    if (!targetDevice) return;
    
    state.selectedDevice = targetDevice;
    
    // Mark device as connecting
    const deviceItem = elements.deviceList.querySelector(`[data-address="${targetDevice.address}"]`);
    if (deviceItem) {
        deviceItem.classList.add('connecting');
        const btn = deviceItem.querySelector('.btn-connect');
        if (btn) btn.textContent = 'Connecting...';
    }
    
    try {
        const response = await fetch('/api/connect', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                address: targetDevice.address,
                name: targetDevice.name,
            }),
        });
        
        const result = await response.json();
        
        if (result.success) {
            elements.startBtn.disabled = false;
            closeDeviceDropdown();
            updateDeviceDropdownState();
        } else {
            alert('Connection failed: ' + result.message);
        }
    } catch (error) {
        console.error('Connect failed:', error);
        alert('Connection failed');
    } finally {
        if (deviceItem) {
            deviceItem.classList.remove('connecting');
            const btn = deviceItem.querySelector('.btn-connect');
            if (btn) btn.textContent = 'Connect';
        }
    }
}

async function disconnectDevice() {
    try {
        await fetch('/api/disconnect', { method: 'POST' });
        state.selectedDevice = null;
        updateDeviceDropdownState();
        elements.startBtn.disabled = true;
    } catch (error) {
        console.error('Disconnect failed:', error);
    }
}

async function startSession() {
    try {
        const response = await fetch('/api/sessions/start', { method: 'POST' });
        const session = await response.json();
        
        state.activeSession = session.id;
        elements.startBtn.style.display = 'none';
        elements.stopBtn.style.display = 'flex';
        elements.sessionInfo.textContent = 'Recording...';
        
        // Clear old data
        state.hrData = [];
        state.rrData = [];
        updateChart();
        elements.rrStream.innerHTML = '<p class="empty-state">Waiting for data...</p>';
        
        // Start session timer
        startTimer();
        
    } catch (error) {
        console.error('Failed to start session:', error);
        alert('Failed to start session');
    }
}

async function stopSession() {
    try {
        const response = await fetch('/api/sessions/stop', { method: 'POST' });
        const session = await response.json();
        
        state.activeSession = null;
        elements.startBtn.style.display = 'flex';
        elements.stopBtn.style.display = 'none';
        elements.sessionInfo.textContent = '';
        
        // Stop session timer
        stopTimer();
        
        loadSessions();
        
    } catch (error) {
        console.error('Failed to stop session:', error);
        alert('Failed to stop session');
    }
}

async function loadSessions() {
    try {
        const response = await fetch('/api/sessions');
        const sessions = await response.json();
        
        displaySessions(sessions);
    } catch (error) {
        console.error('Failed to load sessions:', error);
    }
}

function toggleEditMode() {
    state.editMode = !state.editMode;
    elements.editBtn.textContent = state.editMode ? 'Done' : 'Edit';
    elements.editBtn.classList.toggle('active', state.editMode);
    loadSessions(); // Re-render with edit controls
}

async function deleteSession(sessionId) {
    if (!confirm('Delete this session? This cannot be undone.')) {
        return;
    }
    
    try {
        const response = await fetch(`/api/sessions/${sessionId}`, {
            method: 'DELETE',
        });
        
        if (response.ok) {
            // If we're viewing this session, return to live
            if (state.viewingSessionId === sessionId) {
                returnToLive();
            }
            loadSessions();
        } else {
            const error = await response.json();
            alert('Failed to delete: ' + error.detail);
        }
    } catch (error) {
        console.error('Failed to delete session:', error);
        alert('Failed to delete session');
    }
}

async function renameSession(sessionId, currentName) {
    const newName = prompt('Enter a name for this session:', currentName || '');
    if (newName === null) return; // Cancelled
    
    try {
        const response = await fetch(`/api/sessions/${sessionId}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: newName || null }),
        });
        
        if (response.ok) {
            loadSessions();
        } else {
            const error = await response.json();
            alert('Failed to rename: ' + error.detail);
        }
    } catch (error) {
        console.error('Failed to rename session:', error);
        alert('Failed to rename session');
    }
}

// ============================================================================
// UI Updates
// ============================================================================

function updateConnectionStatus(status) {
    elements.connectionStatus.className = 'connection-status ' + status;
    
    const statusText = elements.connectionStatus.querySelector('.status-text');
    switch (status) {
        case 'connected':
            statusText.textContent = 'Connected';
            break;
        case 'streaming':
            statusText.textContent = 'Streaming';
            break;
        default:
            statusText.textContent = 'Disconnected';
    }
}

function updateUIFromStatus(data) {
    if (data.ble_connected) {
        updateConnectionStatus(data.streaming ? 'streaming' : 'connected');
        elements.startBtn.disabled = !data.streaming && !!data.active_session_id;
    } else {
        updateConnectionStatus('disconnected');
        elements.startBtn.disabled = true;
    }
    
    // Update device dropdown
    updateDeviceDropdownState();
    
    if (data.active_session_id) {
        elements.startBtn.style.display = 'none';
        elements.stopBtn.style.display = 'flex';
        elements.sessionInfo.textContent = 'Recording...';
    } else {
        elements.startBtn.style.display = 'flex';
        elements.stopBtn.style.display = 'none';
    }
}

function displayDevices(devices) {
    if (devices.length === 0) {
        elements.deviceList.innerHTML = '<p class="empty-state">No devices found</p>';
        return;
    }
    
    // Store devices in state for modal access
    state.scannedDevices = devices;
    
    elements.deviceList.innerHTML = devices.map(d => `
        <div class="device-item" data-address="${d.address}" data-name="${d.name}" data-rssi="${d.rssi}" data-has-hr="${d.has_heart_rate_service}">
            <button class="btn-icon device-info-btn" data-address="${d.address}" title="Device Info">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <circle cx="12" cy="12" r="10"/>
                    <line x1="12" y1="16" x2="12" y2="12"/>
                    <line x1="12" y1="8" x2="12.01" y2="8"/>
                </svg>
            </button>
            <div class="device-item-content">
                <span class="device-name">${d.name}</span>
                <span class="device-rssi">${d.rssi} dBm</span>
            </div>
            <button class="btn-connect" data-address="${d.address}">Connect</button>
        </div>
    `).join('');
    
    // Add click handlers for connect buttons
    elements.deviceList.querySelectorAll('.btn-connect').forEach(btn => {
        btn.addEventListener('click', (e) => {
            e.stopPropagation();
            const address = btn.dataset.address;
            const device = devices.find(d => d.address === address);
            if (device) {
                connectDevice(device);
            }
        });
    });
    
    // Add click handlers for info buttons
    elements.deviceList.querySelectorAll('.device-info-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            e.stopPropagation();
            const address = btn.dataset.address;
            const device = devices.find(d => d.address === address);
            if (device) {
                openDeviceModal(device);
            }
        });
    });
}

function displaySessions(sessions) {
    if (sessions.length === 0) {
        elements.sessionList.innerHTML = '<p class="empty-state">No sessions yet</p>';
        return;
    }
    
    const isRecording = !!state.activeSession;
    
    elements.sessionList.innerHTML = sessions.slice(0, 10).map(s => {
        const date = new Date(s.started_at);
        const dateStr = date.toLocaleDateString('en-US', { 
            month: 'short', 
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
        });
        
        const stats = s.stats || {};
        const duration = stats.duration_seconds ? formatDuration(stats.duration_seconds) : '0:00';
        const isActive = state.viewingSessionId === s.id;
        const disabledClass = isRecording && !state.editMode ? 'disabled' : '';
        const activeClass = isActive ? 'active' : '';
        const displayName = s.name || dateStr;
        
        // Edit mode actions
        const actionsHtml = state.editMode ? `
            <div class="session-actions">
                <button class="btn-icon btn-rename" data-id="${s.id}" data-name="${s.name || ''}" title="Rename">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>
                        <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>
                    </svg>
                </button>
                <button class="btn-icon btn-delete" data-id="${s.id}" title="Delete">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <polyline points="3 6 5 6 21 6"/>
                        <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>
                        <line x1="10" y1="11" x2="10" y2="17"/>
                        <line x1="14" y1="11" x2="14" y2="17"/>
                    </svg>
                </button>
            </div>
        ` : '';
        
        return `
            <div class="session-item ${disabledClass} ${activeClass}" data-id="${s.id}">
                <div class="session-header">
                    <div class="session-date">${displayName}</div>
                    ${actionsHtml}
                </div>
                <div class="session-stats">
                    <span>HR: <strong>${stats.avg_heart_rate || '--'}</strong></span>
                    <span>RMSSD: <strong>${stats.rmssd || '--'}</strong></span>
                    <span><strong>${duration}</strong></span>
                </div>
            </div>
        `;
    }).join('');
    
    // Add click handlers for session items (view history)
    elements.sessionList.querySelectorAll('.session-item').forEach(item => {
        item.addEventListener('click', (e) => {
            // Don't trigger if clicking on action buttons
            if (e.target.closest('.session-actions')) return;
            // Block if recording or in edit mode
            if (state.activeSession || state.editMode) return;
            
            const sessionId = item.dataset.id;
            viewSessionHistory(sessionId);
        });
    });
    
    // Add click handlers for edit mode buttons
    if (state.editMode) {
        elements.sessionList.querySelectorAll('.btn-delete').forEach(btn => {
            btn.addEventListener('click', (e) => {
                e.stopPropagation();
                deleteSession(btn.dataset.id);
            });
        });
        
        elements.sessionList.querySelectorAll('.btn-rename').forEach(btn => {
            btn.addEventListener('click', (e) => {
                e.stopPropagation();
                renameSession(btn.dataset.id, btn.dataset.name);
            });
        });
    }
}

async function viewSessionHistory(sessionId) {
    try {
        // Fetch session data
        const response = await fetch(`/api/sessions/${sessionId}/data`);
        const dataPoints = await response.json();
        
        if (!dataPoints || dataPoints.length === 0) {
            console.warn('No data for session:', sessionId);
            return;
        }
        
        // Update state
        state.viewMode = 'history';
        state.viewingSessionId = sessionId;
        
        // Separate HR data from coherence data
        const hrDataPoints = dataPoints.filter(d => d.type !== 'coherence');
        const coherenceDataPoints = dataPoints.filter(d => d.type === 'coherence');
        
        // Sort coherence by timestamp for lookup
        coherenceDataPoints.sort((a, b) => new Date(a.ts) - new Date(b.ts));
        
        // Parse HR data points into chart format, attaching nearest coherence
        state.hrData = hrDataPoints.map(d => {
            const timestamp = new Date(d.ts);
            const timeLabel = timestamp.toLocaleTimeString('en-US', { 
                hour12: false, 
                hour: '2-digit', 
                minute: '2-digit', 
                second: '2-digit' 
            });
            
            // Find most recent coherence at or before this timestamp
            let coherence = null;
            for (let i = coherenceDataPoints.length - 1; i >= 0; i--) {
                if (new Date(coherenceDataPoints[i].ts) <= timestamp) {
                    coherence = coherenceDataPoints[i];
                    break;
                }
            }
            
            return { time: timeLabel, hr: d.hr, rr: d.rr || [], coherence };
        });
        
        // Collect all RR intervals for stats
        state.rrData = hrDataPoints.flatMap(d => d.rr || []);
        
        // Update chart
        updateChart();
        
        // Update HRV stats from historical data
        updateHRVStats();
        
        // Update HR display to show average or last value
        const hrValue = elements.currentHR.querySelector('.hr-value');
        const lastHR = hrDataPoints[hrDataPoints.length - 1]?.hr;
        hrValue.textContent = lastHR || '--';
        
        // Compute and display average coherence from historical data
        const scoreEl = elements.coherenceScore;
        const coherenceValueEl = scoreEl.querySelector('.coherence-value');
        scoreEl.classList.remove('low', 'medium', 'high');
        
        if (coherenceDataPoints.length > 0) {
            const avgRatio = coherenceDataPoints.reduce((sum, d) => sum + d.ratio, 0) / coherenceDataPoints.length;
            coherenceValueEl.textContent = avgRatio.toFixed(1);
            
            // Classify average coherence level for color coding
            let level = 'low';
            if (avgRatio >= 1.0) level = 'high';
            else if (avgRatio >= 0.5) level = 'medium';
            scoreEl.classList.add(level);
        } else {
            coherenceValueEl.textContent = '--';
        }
        
        // Populate RR stream with historical data (most recent first)
        elements.rrStream.innerHTML = '';
        const rrDataPoints = dataPoints.filter(d => d.rr && d.rr.length > 0);
        rrDataPoints.slice().reverse().slice(0, 50).forEach(d => {
            const timestamp = new Date(d.ts);
            const timeLabel = timestamp.toLocaleTimeString('en-US', { 
                hour12: false, 
                hour: '2-digit', 
                minute: '2-digit', 
                second: '2-digit' 
            });
            const item = document.createElement('div');
            item.className = 'rr-item';
            item.innerHTML = `
                <span class="rr-time">${timeLabel}</span>
                <span class="rr-values">${d.rr.map(r => Math.round(r)).join(' ')}</span>
            `;
            elements.rrStream.appendChild(item);
        });
        
        if (rrDataPoints.length === 0) {
            elements.rrStream.innerHTML = '<p class="empty-state">No RR data</p>';
        }
        
        // Calculate and show session duration
        if (hrDataPoints.length >= 2) {
            const firstTs = new Date(hrDataPoints[0].ts);
            const lastTs = new Date(hrDataPoints[hrDataPoints.length - 1].ts);
            const durationSeconds = (lastTs - firstTs) / 1000;
            showHistoricalDuration(durationSeconds);
        } else if (hrDataPoints.length === 1) {
            showHistoricalDuration(0);
        }
        
        // Show Live button
        elements.liveBtn.style.display = 'flex';
        
        // Update session list to show active state
        loadSessions();
        
    } catch (error) {
        console.error('Failed to load session data:', error);
    }
}

function returnToLive() {
    // Reset view mode
    state.viewMode = 'live';
    state.viewingSessionId = null;
    
    // Clear chart data
    state.hrData = [];
    state.rrData = [];
    updateChart();
    
    // Reset stats display
    elements.rmssdValue.textContent = '--';
    elements.sdnnValue.textContent = '--';
    elements.avgHRValue.textContent = '--';
    
    // Reset HR display
    const hrValue = elements.currentHR.querySelector('.hr-value');
    hrValue.textContent = '--';
    
    // Reset coherence display
    const coherenceValue = elements.coherenceScore.querySelector('.coherence-value');
    coherenceValue.textContent = '--';
    elements.coherenceScore.classList.remove('low', 'medium', 'high');
    
    // Clear RR stream
    elements.rrStream.innerHTML = '<p class="empty-state">Waiting for data...</p>';
    
    // Hide Live button
    elements.liveBtn.style.display = 'none';
    
    // Hide session timer (for historical view)
    elements.sessionTimer.style.display = 'none';
    
    // Refresh session list to remove active highlight
    loadSessions();
}

// ============================================================================
// Device Info Modal
// ============================================================================

// Modal elements (cached on first use)
let modalElements = null;

function getModalElements() {
    if (!modalElements) {
        modalElements = {
            overlay: document.getElementById('deviceModal'),
            deviceName: document.getElementById('modalDeviceName'),
            deviceAddress: document.getElementById('modalDeviceAddress'),
            deviceRssi: document.getElementById('modalDeviceRssi'),
            hasHR: document.getElementById('modalHasHR'),
            signalMeter: document.getElementById('signalMeter'),
            exploreBtn: document.getElementById('exploreBtn'),
            exploreContent: document.getElementById('exploreContent'),
            closeBtn: document.getElementById('modalCloseBtn'),
            cancelBtn: document.getElementById('modalCancelBtn'),
            connectBtn: document.getElementById('modalConnectBtn'),
            copyAddressBtn: document.getElementById('copyAddressBtn'),
        };
    }
    return modalElements;
}

// Current device being viewed in modal
let modalDevice = null;

function openDeviceModal(device) {
    const modal = getModalElements();
    modalDevice = device;
    
    // Populate basic info
    modal.deviceName.textContent = device.name;
    modal.deviceAddress.textContent = device.address;
    modal.deviceRssi.textContent = `${device.rssi} dBm`;
    modal.hasHR.textContent = device.has_heart_rate_service ? 'Yes' : 'No';
    modal.hasHR.style.color = device.has_heart_rate_service ? 'var(--success)' : 'var(--text-muted)';
    
    // Update signal strength meter
    updateSignalMeter(device.rssi);
    
    // Clear previous explore results
    modal.exploreContent.innerHTML = '';
    modal.exploreBtn.disabled = false;
    modal.exploreBtn.innerHTML = `
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="11" cy="11" r="8"/>
            <line x1="21" y1="21" x2="16.65" y2="16.65"/>
        </svg>
        Explore
    `;
    
    // Show modal
    modal.overlay.classList.add('active');
}

function closeDeviceModal() {
    const modal = getModalElements();
    modal.overlay.classList.remove('active');
    modalDevice = null;
}

function updateSignalMeter(rssi) {
    const modal = getModalElements();
    const meter = modal.signalMeter;
    
    // Remove all strength classes
    meter.className = 'signal-meter active';
    
    // RSSI ranges: -30 (excellent) to -100 (very weak)
    // Map to 1-5 strength levels
    let strength;
    if (rssi >= -50) strength = 5;
    else if (rssi >= -60) strength = 4;
    else if (rssi >= -70) strength = 3;
    else if (rssi >= -80) strength = 2;
    else strength = 1;
    
    meter.classList.add(`strength-${strength}`);
}

async function exploreDevice() {
    if (!modalDevice) return;
    
    const modal = getModalElements();
    
    // Show loading state
    modal.exploreBtn.disabled = true;
    modal.exploreBtn.innerHTML = `
        <div class="spinner" style="width:14px;height:14px;border:2px solid var(--border);border-top-color:var(--accent);border-radius:50%;animation:spin 0.8s linear infinite;"></div>
        Exploring...
    `;
    modal.exploreContent.innerHTML = `
        <div class="explore-loading">
            <div class="spinner"></div>
            <span>Connecting to device...</span>
        </div>
    `;
    
    try {
        const response = await fetch(`/api/device/${encodeURIComponent(modalDevice.address)}/explore`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name: modalDevice.name,
                rssi: modalDevice.rssi,
            }),
        });
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Exploration failed');
        }
        
        const data = await response.json();
        displayExploreResults(data);
        
    } catch (error) {
        console.error('Explore failed:', error);
        modal.exploreContent.innerHTML = `
            <div class="explore-error">
                <p>Failed to explore device: ${error.message}</p>
            </div>
        `;
    } finally {
        modal.exploreBtn.disabled = false;
        modal.exploreBtn.innerHTML = `
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <circle cx="11" cy="11" r="8"/>
                <line x1="21" y1="21" x2="16.65" y2="16.65"/>
            </svg>
            Explore
        `;
    }
}

function displayExploreResults(data) {
    const modal = getModalElements();
    let html = '';
    
    // Device Information section
    if (data.device_info) {
        const info = data.device_info;
        const fields = [];
        if (info.manufacturer) fields.push({ label: 'Manufacturer', value: info.manufacturer });
        if (info.model) fields.push({ label: 'Model', value: info.model });
        if (info.serial) fields.push({ label: 'Serial', value: info.serial });
        if (info.firmware_rev) fields.push({ label: 'Firmware', value: info.firmware_rev });
        if (info.hardware_rev) fields.push({ label: 'Hardware', value: info.hardware_rev });
        if (info.software_rev) fields.push({ label: 'Software', value: info.software_rev });
        
        if (fields.length > 0) {
            html += `
                <div class="device-info-section">
                    <h5>Device Information</h5>
                    <div class="info-grid">
                        ${fields.map(f => `
                            <div class="info-item">
                                <span class="label">${f.label}</span>
                                <span class="value">${f.value}</span>
                            </div>
                        `).join('')}
                    </div>
                </div>
            `;
        }
    }
    
    // Battery section
    if (data.battery_level !== null && data.battery_level !== undefined) {
        const batteryClass = data.battery_level <= 20 ? 'low' : '';
        html += `
            <div class="device-info-section">
                <h5>
                    <span class="battery-icon ${batteryClass}">
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                            <rect x="1" y="6" width="18" height="12" rx="2" ry="2"/>
                            <line x1="23" y1="10" x2="23" y2="14"/>
                        </svg>
                    </span>
                    Battery: ${data.battery_level}%
                </h5>
            </div>
        `;
    }
    
    // Services section
    if (data.services && data.services.length > 0) {
        html += `
            <div class="device-info-section">
                <h5>GATT Services (${data.services.length})</h5>
                <div class="service-tree">
                    ${data.services.map((service, idx) => `
                        <div class="service-item" data-idx="${idx}">
                            <div class="service-header" onclick="toggleService(${idx})">
                                <svg class="chevron" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                                    <polyline points="9 18 15 12 9 6"/>
                                </svg>
                                <span class="service-name">${service.name}</span>
                                <span class="service-uuid">${formatUUID(service.uuid)}</span>
                            </div>
                            <div class="service-chars">
                                ${service.characteristics.map(char => `
                                    <div class="char-item">
                                        <span>${char.name}</span>
                                        <div class="char-props">
                                            ${char.properties.map(p => `<span class="char-prop ${p.toLowerCase()}">${p[0]}</span>`).join('')}
                                        </div>
                                    </div>
                                `).join('')}
                            </div>
                        </div>
                    `).join('')}
                </div>
            </div>
        `;
    }
    
    if (!html) {
        html = `<div class="explore-error"><p>No additional information available.</p></div>`;
    }
    
    modal.exploreContent.innerHTML = html;
}

function toggleService(idx) {
    const serviceItem = document.querySelector(`.service-item[data-idx="${idx}"]`);
    if (serviceItem) {
        serviceItem.classList.toggle('expanded');
    }
}

function formatUUID(uuid) {
    // Show short form for standard UUIDs
    if (uuid.endsWith('-0000-1000-8000-00805f9b34fb')) {
        return uuid.substring(4, 8).toUpperCase();
    }
    return uuid.substring(0, 8) + '...';
}

async function copyDeviceAddress() {
    if (!modalDevice) return;
    
    const modal = getModalElements();
    try {
        await navigator.clipboard.writeText(modalDevice.address);
        modal.copyAddressBtn.classList.add('copied');
        setTimeout(() => {
            modal.copyAddressBtn.classList.remove('copied');
        }, 1500);
    } catch (err) {
        console.error('Failed to copy:', err);
    }
}

function connectFromModal() {
    if (!modalDevice) return;
    
    // Set as selected device
    state.selectedDevice = {
        address: modalDevice.address,
        name: modalDevice.name,
    };
    
    // Close modal
    closeDeviceModal();
    
    // Trigger connect
    connectDevice();
}

function initModalEventListeners() {
    const modal = getModalElements();
    
    // Close buttons
    modal.closeBtn.addEventListener('click', closeDeviceModal);
    modal.cancelBtn.addEventListener('click', closeDeviceModal);
    
    // Click outside to close
    modal.overlay.addEventListener('click', (e) => {
        if (e.target === modal.overlay) {
            closeDeviceModal();
        }
    });
    
    // Escape key to close
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && modal.overlay.classList.contains('active')) {
            closeDeviceModal();
        }
    });
    
    // Explore button
    modal.exploreBtn.addEventListener('click', exploreDevice);
    
    // Copy address button
    modal.copyAddressBtn.addEventListener('click', copyDeviceAddress);
    
    // Connect button
    modal.connectBtn.addEventListener('click', connectFromModal);
}

// ============================================================================
// Initialize
// ============================================================================

function init() {
    // Set up device dropdown listeners
    elements.deviceDropdownTrigger.addEventListener('click', toggleDeviceDropdown);
    elements.scanBtn.addEventListener('click', scanDevices);
    elements.disconnectBtn.addEventListener('click', disconnectDevice);
    
    // Close dropdown when clicking outside
    document.addEventListener('click', (e) => {
        if (!elements.deviceDropdown.contains(e.target)) {
            closeDeviceDropdown();
        }
    });
    
    // Set up session listeners
    elements.startBtn.addEventListener('click', startSession);
    elements.stopBtn.addEventListener('click', stopSession);
    elements.liveBtn.addEventListener('click', returnToLive);
    elements.editBtn.addEventListener('click', toggleEditMode);
    
    // Initialize modal
    initModalEventListeners();
    
    // Initialize chart
    initChart();
    
    // Connect WebSocket
    connectWebSocket();
    
    // Fetch initial status
    fetchStatus();
    
    // Load session history
    loadSessions();
}

// Start app
document.addEventListener('DOMContentLoaded', init);
