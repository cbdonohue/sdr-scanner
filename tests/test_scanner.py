"""
tests/test_scanner.py - Unit tests for sdr_scanner.py using mocks.

All tests run without RTL-SDR hardware by mocking the rtlsdr module.
"""

import sys
import os
import json
import math
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

# Ensure parent dir is importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ---------------------------------------------------------------------------
# Mock the rtlsdr module before importing sdr_scanner
# ---------------------------------------------------------------------------

class MockRtlSdrHardware:
    """Simulates pyrtlsdr.RtlSdr hardware interface."""

    def __init__(self, device_index=0):
        self.center_freq = 100e6
        self.sample_rate = 2_400_000
        self.gain = "auto"
        self._manual_gain = False

    def set_manual_gain_enabled(self, enabled):
        self._manual_gain = enabled

    def read_samples(self, num_samples):
        rng = np.random.default_rng(42)
        noise = (
            rng.standard_normal(num_samples) + 1j * rng.standard_normal(num_samples)
        ) * 0.01
        # Add a carrier at +0.1 normalised freq
        t = np.arange(num_samples)
        noise += 0.5 * np.exp(1j * 2 * math.pi * 0.1 * t)
        return noise.astype(np.complex64)

    def close(self):
        pass


# Inject mock pyrtlsdr into sys.modules
mock_rtlsdr_module = MagicMock()
mock_rtlsdr_module.RtlSdr = MockRtlSdrHardware
sys.modules.setdefault("rtlsdr", mock_rtlsdr_module)

from sdr_scanner import (  # noqa: E402
    RtlSdrDevice,
    compute_power_spectrum,
    find_active_signals,
    ScanLog,
    Scanner,
    _generate_mock_samples,
)


# ---------------------------------------------------------------------------
# RtlSdrDevice
# ---------------------------------------------------------------------------

class TestRtlSdrDevice:
    def test_creates_mock_when_import_fails(self):
        """Force ImportError to verify mock fallback."""
        original = sys.modules.get("rtlsdr")
        sys.modules["rtlsdr"] = None  # type: ignore
        try:
            dev = RtlSdrDevice()
            assert dev.is_mock
        finally:
            if original is not None:
                sys.modules["rtlsdr"] = original
            else:
                del sys.modules["rtlsdr"]

    def test_read_samples_mock(self):
        """Mock device returns numpy array of complex samples."""
        dev = RtlSdrDevice()
        dev._mock = True  # Force mock path
        samples = dev.read_samples(1024)
        assert isinstance(samples, np.ndarray)
        assert samples.dtype in (np.complex64, np.complex128)
        assert len(samples) == 1024

    def test_set_center_freq_noop_in_mock(self):
        """Setting center freq on mock should not raise."""
        dev = RtlSdrDevice()
        dev._mock = True
        dev.set_center_freq(98e6)  # Should not raise

    def test_close_noop_in_mock(self):
        dev = RtlSdrDevice()
        dev._mock = True
        dev.close()  # Should not raise


# ---------------------------------------------------------------------------
# Mock sample generator
# ---------------------------------------------------------------------------

class TestGenerateMockSamples:
    def test_returns_complex_array(self):
        samples = _generate_mock_samples(2048)
        assert np.iscomplexobj(samples)
        assert len(samples) == 2048

    def test_not_all_zeros(self):
        samples = _generate_mock_samples(512)
        assert np.any(samples != 0)

    def test_reasonable_amplitude(self):
        samples = _generate_mock_samples(4096)
        amplitude = np.abs(samples)
        # Peak amplitude should be < 2.0 (not clipping)
        assert float(np.max(amplitude)) < 2.5


# ---------------------------------------------------------------------------
# Power spectrum
# ---------------------------------------------------------------------------

class TestComputePowerSpectrum:
    def setup_method(self):
        self.samples = _generate_mock_samples(8192)
        self.sample_rate = 2_400_000
        self.center_freq = 98e6

    def test_output_shapes(self):
        freqs, powers = compute_power_spectrum(
            self.samples, self.sample_rate, self.center_freq, n_fft=1024
        )
        assert len(freqs) == 1024
        assert len(powers) == 1024

    def test_freqs_centred(self):
        freqs, _ = compute_power_spectrum(
            self.samples, self.sample_rate, self.center_freq, n_fft=512
        )
        assert freqs[0] < self.center_freq < freqs[-1]

    def test_powers_are_negative_db(self):
        """Normalised spectrum should have non-positive dB values."""
        _, powers = compute_power_spectrum(
            self.samples, self.sample_rate, self.center_freq
        )
        assert float(np.max(powers)) <= 0.1  # Allow tiny float error

    def test_short_samples_padded(self):
        short = self.samples[:100]
        freqs, powers = compute_power_spectrum(
            short, self.sample_rate, self.center_freq, n_fft=1024
        )
        assert len(freqs) == 1024

    def test_carrier_visible_in_spectrum(self):
        """The injected carrier should create a peak in the FFT."""
        _, powers = compute_power_spectrum(
            self.samples, self.sample_rate, self.center_freq, n_fft=1024
        )
        peak_idx = int(np.argmax(powers))
        # Peak should be well above the floor
        assert powers[peak_idx] > powers.mean() + 5


# ---------------------------------------------------------------------------
# Signal detection
# ---------------------------------------------------------------------------

class TestFindActiveSignals:
    def _make_spectrum(self, n=1024, center=98e6, sr=2_400_000):
        freqs = np.fft.fftshift(np.fft.fftfreq(n, d=1.0 / sr)) + center
        powers = np.full(n, -60.0)  # Noise floor
        return freqs, powers

    def test_no_signals_below_squelch(self):
        freqs, powers = self._make_spectrum()
        signals = find_active_signals(freqs, powers, squelch_db=-30.0)
        assert signals == []

    def test_detects_single_signal(self):
        freqs, powers = self._make_spectrum()
        # Raise a band of 50 bins above squelch
        mid = len(powers) // 2
        powers[mid - 25 : mid + 25] = -10.0
        signals = find_active_signals(freqs, powers, squelch_db=-30.0)
        assert len(signals) == 1
        sig = signals[0]
        assert "center_hz" in sig
        assert "bandwidth_hz" in sig
        assert "peak_db" in sig
        assert sig["peak_db"] == pytest.approx(-10.0)

    def test_detects_multiple_signals(self):
        freqs, powers = self._make_spectrum()
        # Two separate peaks
        powers[100:120] = -5.0
        powers[600:630] = -8.0
        signals = find_active_signals(freqs, powers, squelch_db=-30.0)
        assert len(signals) == 2

    def test_narrow_signal_filtered_by_min_bw(self):
        freqs, powers = self._make_spectrum()
        # Single bin above squelch
        powers[512] = -5.0
        signals = find_active_signals(freqs, powers, squelch_db=-30.0, min_bw_hz=5_000)
        assert signals == []

    def test_signal_at_end_of_array(self):
        freqs, powers = self._make_spectrum()
        powers[-30:] = -5.0
        signals = find_active_signals(freqs, powers, squelch_db=-30.0)
        assert len(signals) >= 1


# ---------------------------------------------------------------------------
# ScanLog
# ---------------------------------------------------------------------------

class TestScanLog:
    def test_append_and_read(self, tmp_path):
        log = ScanLog(tmp_path / "scan.json")
        record = {"timestamp": 1234567890.0, "sweep": 0, "freqs_hz": [98e6], "powers_db": [-20.0]}
        log.append(record)
        assert len(log.records) == 1
        assert log.records[0]["sweep"] == 0

    def test_file_written(self, tmp_path):
        path = tmp_path / "scan.json"
        log = ScanLog(path)
        log.append({"data": "test"})
        assert path.exists()
        with path.open() as f:
            data = json.load(f)
        assert data[0]["data"] == "test"

    def test_multiple_appends(self, tmp_path):
        log = ScanLog(tmp_path / "scan.json")
        for i in range(5):
            log.append({"sweep": i})
        assert len(log.records) == 5

    def test_loads_existing(self, tmp_path):
        path = tmp_path / "scan.json"
        with path.open("w") as f:
            json.dump([{"existing": True}], f)
        log = ScanLog(path)
        assert log.records[0]["existing"] is True

    def test_handles_corrupted_file(self, tmp_path):
        path = tmp_path / "scan.json"
        path.write_text("not valid json")
        log = ScanLog(path)  # Should not raise
        assert log.records == []


# ---------------------------------------------------------------------------
# Scanner integration (mock hardware, 1 sweep)
# ---------------------------------------------------------------------------

class TestScannerIntegration:
    def test_one_sweep_no_hardware(self, tmp_path):
        """Run one sweep using mock hardware; verify log is written."""
        log_path = tmp_path / "test_scan.json"
        scanner = Scanner(
            start_hz=88e6,
            stop_hz=108e6,
            sample_rate=2_400_000,
            squelch_db=-30.0,
            n_fft=256,
            dwell_s=0.01,
            log_path=log_path,
            waterfall_height=5,
        )
        # Force mock mode
        scanner._device._mock = True
        scanner._device._sdr = None

        # Suppress waterfall output during tests
        import io
        from unittest.mock import patch as mock_patch

        with mock_patch("sys.stdout", new_callable=io.StringIO):
            scanner.run(max_sweeps=1)

        assert log_path.exists()
        with log_path.open() as f:
            records = json.load(f)
        assert len(records) >= 1
        assert "freqs_hz" in records[0]
        assert "powers_db" in records[0]

    def test_get_averaged_spectrum_empty(self):
        scanner = Scanner(
            start_hz=88e6,
            stop_hz=108e6,
            n_fft=256,
            waterfall_height=3,
        )
        freqs, powers = scanner.get_averaged_spectrum()
        assert freqs == []
        assert powers == []
