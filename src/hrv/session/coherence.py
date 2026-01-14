"""
HeartMath Coherence Algorithm Implementation.

Based on the research from McCraty et al. (2009):
"The coherent heart: Heart-brain interactions, psychophysiological coherence,
and the emergence of system-wide order"

The coherence ratio is calculated by:
1. Computing the power spectral density of HRV (inter-beat intervals)
2. Finding the peak frequency in the 0.04-0.26 Hz coherence band
3. Calculating peak power in a 0.030 Hz window around the peak
4. Computing: coherence_ratio = peak_power / (total_power - peak_power)
"""

from dataclasses import dataclass
from enum import Enum
import numpy as np


class CoherenceLevel(Enum):
    """Coherence level classification based on HeartMath thresholds."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass
class CoherenceResult:
    """Result of coherence calculation."""
    ratio: float  # The coherence ratio (0 to ~10+)
    level: CoherenceLevel  # Classified level
    peak_frequency: float  # Hz, where the peak was found
    
    def to_dict(self) -> dict:
        """Convert to JSON-serializable dict."""
        return {
            "ratio": round(self.ratio, 2),
            "level": self.level.value,
            "peak_frequency": round(self.peak_frequency, 3),
        }


# HeartMath algorithm constants
COHERENCE_BAND_LOW = 0.04  # Hz
COHERENCE_BAND_HIGH = 0.26  # Hz
PEAK_WINDOW_WIDTH = 0.030  # Hz (0.015 Hz on each side of peak)
INTERPOLATION_RATE = 4.0  # Hz (250ms intervals)
WINDOW_DURATION = 64.0  # seconds


def classify_coherence(ratio: float) -> CoherenceLevel:
    """
    Classify coherence ratio into low/medium/high.
    
    Thresholds based on HeartMath research and emWave device defaults.
    """
    if ratio < 0.5:
        return CoherenceLevel.LOW
    elif ratio < 1.0:
        return CoherenceLevel.MEDIUM
    else:
        return CoherenceLevel.HIGH


def interpolate_rr_intervals(
    rr_intervals: list[float],
    timestamps: list[float],
    target_rate: float = INTERPOLATION_RATE,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Interpolate irregularly-spaced RR intervals to uniform sampling.
    
    Args:
        rr_intervals: RR intervals in milliseconds
        timestamps: Corresponding timestamps in seconds (relative to start)
        target_rate: Target sampling rate in Hz
        
    Returns:
        Tuple of (interpolated_rr, time_axis)
    """
    if len(rr_intervals) < 2:
        return np.array([]), np.array([])
    
    rr = np.array(rr_intervals)
    ts = np.array(timestamps)
    
    # Create uniform time axis
    t_start = ts[0]
    t_end = ts[-1]
    duration = t_end - t_start
    
    if duration <= 0:
        return np.array([]), np.array([])
    
    # Generate uniform time points
    n_samples = int(duration * target_rate)
    if n_samples < 2:
        return np.array([]), np.array([])
    
    t_uniform = np.linspace(t_start, t_end, n_samples)
    
    # Linear interpolation of RR intervals
    rr_interp = np.interp(t_uniform, ts, rr)
    
    return rr_interp, t_uniform


def compute_power_spectrum(
    signal: np.ndarray,
    sample_rate: float,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Compute power spectral density using FFT.
    
    Args:
        signal: Uniformly sampled signal
        sample_rate: Sampling rate in Hz
        
    Returns:
        Tuple of (frequencies, power_spectrum)
    """
    n = len(signal)
    if n < 2:
        return np.array([]), np.array([])
    
    # Remove mean (detrend)
    signal = signal - np.mean(signal)
    
    # Apply Hanning window to reduce spectral leakage
    window = np.hanning(n)
    signal_windowed = signal * window
    
    # Compute FFT
    fft_result = np.fft.rfft(signal_windowed)
    
    # Compute power spectrum (magnitude squared)
    power = np.abs(fft_result) ** 2
    
    # Normalize by window power to preserve amplitude
    power = power / (np.sum(window ** 2))
    
    # Frequency axis
    frequencies = np.fft.rfftfreq(n, d=1.0 / sample_rate)
    
    return frequencies, power


def calculate_coherence(
    rr_intervals: list[float],
    timestamps: list[float],
) -> CoherenceResult | None:
    """
    Calculate HeartMath coherence ratio from RR intervals.
    
    This implements the algorithm described in McCraty et al. (2009):
    1. Interpolate RR intervals to uniform 4 Hz sampling
    2. Compute power spectral density via FFT
    3. Find the maximum peak in the 0.04-0.26 Hz coherence band
    4. Calculate peak power in a 0.030 Hz window around the peak
    5. Compute coherence ratio = peak_power / (total_power - peak_power)
    
    Args:
        rr_intervals: RR intervals in milliseconds
        timestamps: Corresponding timestamps in seconds (can be relative)
        
    Returns:
        CoherenceResult or None if insufficient data
    """
    # Need sufficient data for meaningful analysis
    if len(rr_intervals) < 10:
        return None
    
    # Interpolate to uniform sampling
    rr_interp, t_axis = interpolate_rr_intervals(
        rr_intervals, timestamps, INTERPOLATION_RATE
    )
    
    if len(rr_interp) < 16:  # Need enough samples for FFT
        return None
    
    # Compute power spectrum
    frequencies, power = compute_power_spectrum(rr_interp, INTERPOLATION_RATE)
    
    if len(frequencies) < 2:
        return None
    
    # Find coherence band indices
    band_mask = (frequencies >= COHERENCE_BAND_LOW) & (frequencies <= COHERENCE_BAND_HIGH)
    
    if not np.any(band_mask):
        return None
    
    band_freqs = frequencies[band_mask]
    band_power = power[band_mask]
    
    # Find peak in coherence band
    peak_idx = np.argmax(band_power)
    peak_freq = band_freqs[peak_idx]
    
    # Calculate peak power in 0.030 Hz window around peak
    half_window = PEAK_WINDOW_WIDTH / 2
    peak_window_mask = (
        (frequencies >= peak_freq - half_window) & 
        (frequencies <= peak_freq + half_window)
    )
    
    # Calculate power using summation (simpler and more robust for discrete FFT)
    # This is equivalent to integrating when bin widths are uniform
    freq_resolution = frequencies[1] - frequencies[0] if len(frequencies) > 1 else 1.0
    
    # Peak power: sum of power in the 0.030 Hz window around peak
    if np.any(peak_window_mask):
        peak_power = np.sum(power[peak_window_mask]) * freq_resolution
    else:
        peak_power = band_power[peak_idx] * freq_resolution
    
    # Total power: sum of all power in the spectrum
    total_power = np.sum(power) * freq_resolution
    
    # Compute coherence ratio
    # Avoid division by zero
    denominator = total_power - peak_power
    if denominator <= 0:
        ratio = 0.0
    else:
        ratio = peak_power / denominator
    
    # Ensure non-negative
    ratio = max(0.0, ratio)
    
    return CoherenceResult(
        ratio=ratio,
        level=classify_coherence(ratio),
        peak_frequency=peak_freq,
    )


class CoherenceTracker:
    """
    Tracks RR intervals over time and calculates coherence periodically.
    
    Maintains a sliding window of RR data and computes coherence
    every `update_interval` seconds.
    """
    
    def __init__(
        self,
        window_duration: float = WINDOW_DURATION,
        update_interval: float = 5.0,
    ):
        """
        Initialize the coherence tracker.
        
        Args:
            window_duration: Duration of RR data to keep (seconds)
            update_interval: How often to recalculate coherence (seconds)
        """
        self.window_duration = window_duration
        self.update_interval = update_interval
        
        # Buffer of (timestamp, rr_interval) tuples
        self._buffer: list[tuple[float, float]] = []
        self._last_update_time: float | None = None
        self._last_result: CoherenceResult | None = None
        self._start_time: float | None = None
    
    def add_rr_intervals(
        self,
        rr_intervals: list[float],
        timestamp: float,
    ) -> CoherenceResult | None:
        """
        Add new RR intervals and potentially recalculate coherence.
        
        Args:
            rr_intervals: New RR intervals in milliseconds
            timestamp: Timestamp in seconds (e.g., time.time())
            
        Returns:
            New CoherenceResult if recalculated, None otherwise
        """
        if not rr_intervals:
            return None
        
        # Initialize start time on first data
        if self._start_time is None:
            self._start_time = timestamp
        
        # Convert to relative timestamp
        rel_time = timestamp - self._start_time
        
        # Add each RR interval with its approximate timestamp
        # RR intervals occur sequentially, so offset each one
        current_time = rel_time
        for rr in rr_intervals:
            self._buffer.append((current_time, rr))
            # Next RR starts after this one (convert ms to seconds)
            current_time += rr / 1000.0
        
        # Remove old data outside the window
        cutoff_time = rel_time - self.window_duration
        self._buffer = [(t, rr) for t, rr in self._buffer if t >= cutoff_time]
        
        # Check if we should update coherence
        if self._last_update_time is None:
            # First calculation - wait for some data
            if rel_time >= self.update_interval:
                self._last_update_time = rel_time
                return self._calculate()
        elif rel_time - self._last_update_time >= self.update_interval:
            self._last_update_time = rel_time
            return self._calculate()
        
        return None
    
    def _calculate(self) -> CoherenceResult | None:
        """Calculate coherence from current buffer."""
        if len(self._buffer) < 10:
            return None
        
        timestamps = [t for t, _ in self._buffer]
        rr_intervals = [rr for _, rr in self._buffer]
        
        result = calculate_coherence(rr_intervals, timestamps)
        if result:
            self._last_result = result
        
        return result
    
    def get_current_coherence(self) -> CoherenceResult | None:
        """Get the most recent coherence result."""
        return self._last_result
    
    def reset(self) -> None:
        """Clear all data and reset the tracker."""
        self._buffer.clear()
        self._last_update_time = None
        self._last_result = None
        self._start_time = None
