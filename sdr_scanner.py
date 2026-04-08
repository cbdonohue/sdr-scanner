#!/usr/bin/env python3
"""
sdr_scanner.py - RTL-SDR frequency scanner with ASCII waterfall and spectrum analysis.

Features:
  • Scans a configurable frequency range using an RTL-SDR dongle
  • Detects active signals above a squelch threshold
  • Displays a live ASCII-art waterfall in the terminal
  • Saves scan logs to JSON for later analysis
  • --plot flag generates a matplotlib power spectrum PNG
  • Built-in frequency presets (AM, FM, ADS-B, NOAA, Marine VHF, Aviation)

Usage examples:
  python sdr_scanner.py --preset fm
  python sdr_scanner.py --preset adsb --squelch -30 --plot
  python sdr_scanner.py --start 144e6 --stop 148e6 --gain 30
  python sdr_scanner.py --list-presets

Requirements:
  pip install pyrtlsdr numpy matplotlib
  # Linux: sudo apt install rtl-sdr librtlsdr-dev
"""

from __future__ import annotations

import argparse
import json
import math
import os
import signal
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

from presets import get_preset, list_presets, format_hz
from waterfall import Waterfall
from spectrum_plot import plot_spectrum

# ---------------------------------------------------------------------------
# RTL-SDR abstraction (real hardware + mock fallback)
# ---------------------------------------------------------------------------

class RtlSdrDevice:
    """
    Thin wrapper around pyrtlsdr.RtlSdr that handles import errors gracefully
    and provides a consistent interface.
    """

    def __init__(self, device_index: int = 0, gain: float | str = "auto"):
        try:
            from rtlsdr import RtlSdr  # type: ignore
            self._sdr = RtlSdr(device_index=device_index)
            self._mock = False
        except (ImportError, OSError) as exc:
            print(
                f"[WARNING] RTL-SDR not available ({exc}). Running in MOCK mode.\n"
                "         Install pyrtlsdr + librtlsdr-dev for real hardware.\n",
                file=sys.stderr,
            )
            self._sdr = None
            self._mock = True

        if not self._mock:
            if gain == "auto":
                self._sdr.set_manual_gain_enabled(False)
            else:
                self._sdr.gain = float(gain)

    # ------------------------------------------------------------------

    @property
    def is_mock(self) -> bool:
        return self._mock

    def set_center_freq(self, freq_hz: float) -> None:
        if not self._mock:
            self._sdr.center_freq = freq_hz

    def set_sample_rate(self, rate: float) -> None:
        if not self._mock:
            self._sdr.sample_rate = rate

    def read_samples(self, num_samples: int) -> np.ndarray:
        if self._mock:
            return _generate_mock_samples(num_samples)
        return np.array(self._sdr.read_samples(num_samples))

    def close(self) -> None:
        if not self._mock and self._sdr is not None:
            self._sdr.close()


# ---------------------------------------------------------------------------
# Mock sample generator
# ---------------------------------------------------------------------------

def _generate_mock_samples(num_samples: int) -> np.ndarray:
    """
    Generate synthetic IQ samples that mimic a few narrowband signals
    embedded in noise, for testing without hardware.
    """
    rng = np.random.default_rng()
    # White noise floor
    noise = (rng.standard_normal(num_samples) + 1j * rng.standard_normal(num_samples)) * 0.01

    # Add a few simulated carriers at known normalised frequencies
    t = np.arange(num_samples)
    for norm_freq, amplitude in [(-0.3, 0.4), (0.1, 0.6), (0.42, 0.2)]:
        phase = 2 * math.pi * norm_freq * t
        noise += amplitude * (np.cos(phase) + 1j * np.sin(phase))

    return noise.astype(np.complex64)


# ---------------------------------------------------------------------------
# DSP helpers
# ---------------------------------------------------------------------------

def compute_power_spectrum(
    samples: np.ndarray,
    sample_rate: float,
    center_freq: float,
    n_fft: int = 1024,
    n_avg: int = 8,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Compute averaged power spectral density using Welch-style averaging.

    Returns
    -------
    freqs_hz    : Frequency axis (Hz), shape (n_fft,)
    powers_db   : Power in dBFS, shape (n_fft,)
    """
    n = len(samples)
    if n < n_fft:
        samples = np.pad(samples, (0, n_fft - n))
        n = n_fft

    # Window
    window = np.hanning(n_fft)
    n_avg = min(n_avg, n // n_fft)
    n_avg = max(1, n_avg)

    psd = np.zeros(n_fft)
    for i in range(n_avg):
        seg = samples[i * n_fft : (i + 1) * n_fft]
        if len(seg) < n_fft:
            break
        spectrum = np.fft.fft(seg * window, n=n_fft)
        psd += np.abs(np.fft.fftshift(spectrum)) ** 2

    psd /= n_avg
    psd = np.maximum(psd, 1e-12)  # Avoid log(0)

    powers_db = 10 * np.log10(psd) - 10 * np.log10(n_fft)
    # Normalise to 0 dBFS peak ≈ 0
    powers_db -= np.max(powers_db)

    freqs_hz = np.fft.fftshift(np.fft.fftfreq(n_fft, d=1.0 / sample_rate)) + center_freq

    return freqs_hz, powers_db


def find_active_signals(
    freqs_hz: np.ndarray,
    powers_db: np.ndarray,
    squelch_db: float,
    min_bw_hz: float = 5_000,
) -> list[dict]:
    """
    Identify contiguous frequency regions above the squelch threshold.

    Returns a list of dicts: {center_hz, bandwidth_hz, peak_db}.
    """
    above = powers_db >= squelch_db
    signals: list[dict] = []
    in_signal = False
    start_idx = 0

    for i, active in enumerate(above):
        if active and not in_signal:
            in_signal = True
            start_idx = i
        elif not active and in_signal:
            in_signal = False
            seg_freqs = freqs_hz[start_idx:i]
            seg_powers = powers_db[start_idx:i]
            bw = float(seg_freqs[-1] - seg_freqs[0])
            if bw >= min_bw_hz:
                signals.append(
                    {
                        "center_hz": float(np.mean(seg_freqs)),
                        "bandwidth_hz": bw,
                        "peak_db": float(np.max(seg_powers)),
                    }
                )

    # Handle signal reaching end of array
    if in_signal:
        seg_freqs = freqs_hz[start_idx:]
        seg_powers = powers_db[start_idx:]
        bw = float(seg_freqs[-1] - seg_freqs[0])
        if bw >= min_bw_hz:
            signals.append(
                {
                    "center_hz": float(np.mean(seg_freqs)),
                    "bandwidth_hz": bw,
                    "peak_db": float(np.max(seg_powers)),
                }
            )

    return signals


# ---------------------------------------------------------------------------
# Log writer
# ---------------------------------------------------------------------------

class ScanLog:
    """Incrementally writes scan records to a JSON file."""

    def __init__(self, path: Path):
        self.path = path
        self._records: list[dict] = []
        # Load existing data if resuming
        if path.exists():
            try:
                with path.open() as f:
                    self._records = json.load(f)
            except (json.JSONDecodeError, IOError):
                self._records = []

    def append(self, record: dict) -> None:
        self._records.append(record)
        self._flush()

    def _flush(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w") as f:
            json.dump(self._records, f, indent=2)
        tmp.replace(self.path)

    @property
    def records(self) -> list[dict]:
        return self._records


# ---------------------------------------------------------------------------
# Main scanner
# ---------------------------------------------------------------------------

class Scanner:
    """
    Core scanning loop.

    Parameters
    ----------
    start_hz        : Scan start frequency (Hz)
    stop_hz         : Scan stop frequency (Hz)
    sample_rate     : RTL-SDR sample rate (Hz)
    gain            : Tuner gain (dB) or 'auto'
    squelch_db      : Signal detection threshold (dBFS, e.g. -30)
    n_fft           : FFT size
    dwell_s         : Seconds to dwell on each tuning step before stepping
    log_path        : Path to JSON log file (None = no logging)
    waterfall_height: Number of waterfall rows
    device_index    : RTL-SDR device index
    """

    def __init__(
        self,
        start_hz: float,
        stop_hz: float,
        sample_rate: float = 2_400_000,
        gain: float | str = "auto",
        squelch_db: float = -30.0,
        n_fft: int = 1024,
        dwell_s: float = 0.1,
        log_path: Path | None = None,
        waterfall_height: int = 20,
        device_index: int = 0,
    ):
        self.start_hz = start_hz
        self.stop_hz = stop_hz
        self.sample_rate = sample_rate
        self.gain = gain
        self.squelch_db = squelch_db
        self.n_fft = n_fft
        self.dwell_s = dwell_s
        self.log_path = log_path
        self._running = False

        self._device = RtlSdrDevice(device_index=device_index, gain=gain)
        self._device.set_sample_rate(sample_rate)

        self._waterfall = Waterfall(
            height=waterfall_height,
            db_min=-70,
            db_max=0,
            color=sys.stdout.isatty(),
        )
        self._log: ScanLog | None = ScanLog(log_path) if log_path else None

        # Accumulated spectrum for --plot
        self._all_freqs: list[float] = []
        self._all_powers: list[list[float]] = []

        # Graceful shutdown
        signal.signal(signal.SIGINT, self._handle_interrupt)
        signal.signal(signal.SIGTERM, self._handle_interrupt)

    # ------------------------------------------------------------------

    def run(self, max_sweeps: int | None = None) -> None:
        """Run the scanner loop (blocking)."""
        self._running = True
        sweep = 0

        print(f"\n{'='*60}")
        print(f"  SDR Scanner")
        print(f"  Range : {format_hz(int(self.start_hz))} → {format_hz(int(self.stop_hz))}")
        print(f"  Rate  : {format_hz(int(self.sample_rate))}")
        print(f"  Squelch: {self.squelch_db:.1f} dBFS")
        if self._device.is_mock:
            print("  ⚠  MOCK MODE — no hardware detected")
        if self._log:
            print(f"  Log   : {self._log.path}")
        print(f"{'='*60}\n")

        # Print empty waterfall placeholder
        for _ in range(self._waterfall.height + 3):
            print()

        try:
            while self._running:
                if max_sweeps is not None and sweep >= max_sweeps:
                    break
                self._do_sweep(sweep)
                sweep += 1
        finally:
            self._device.close()
            print(f"\n\nScanned {sweep} sweep(s). Total signals logged: "
                  f"{len(self._log.records) if self._log else 'N/A'}")

    def _do_sweep(self, sweep_idx: int) -> None:
        """Perform one complete frequency sweep."""
        # Tune step = ~80% of bandwidth to ensure overlap
        step_hz = self.sample_rate * 0.8
        center = self.start_hz + self.sample_rate / 2.0

        sweep_freqs: list[float] = []
        sweep_powers: list[float] = []

        while center - self.sample_rate / 2.0 < self.stop_hz and self._running:
            center_actual = min(center, self.stop_hz - self.sample_rate / 2.0)
            self._device.set_center_freq(center_actual)

            n_samples = max(self.n_fft * 8, int(self.sample_rate * self.dwell_s))
            samples = self._device.read_samples(n_samples)

            freqs, powers = compute_power_spectrum(
                samples,
                self.sample_rate,
                center_actual,
                n_fft=self.n_fft,
            )

            # Clip to our requested range
            mask = (freqs >= self.start_hz) & (freqs <= self.stop_hz)
            sweep_freqs.extend(freqs[mask].tolist())
            sweep_powers.extend(powers[mask].tolist())

            center += step_hz

        if not sweep_freqs:
            return

        # Sort by frequency
        pairs = sorted(zip(sweep_freqs, sweep_powers))
        sweep_freqs, sweep_powers_sorted = zip(*pairs)
        sweep_freqs = list(sweep_freqs)
        sweep_powers_sorted = list(sweep_powers_sorted)

        # Waterfall update
        self._waterfall.update(
            sweep_powers_sorted,
            sweep_freqs,
            squelch_db=self.squelch_db,
        )

        # Signal detection
        freqs_arr = np.array(sweep_freqs)
        powers_arr = np.array(sweep_powers_sorted)
        signals = find_active_signals(freqs_arr, powers_arr, self.squelch_db)

        # Log
        if self._log is not None:
            record: dict[str, Any] = {
                "timestamp": time.time(),
                "sweep": sweep_idx,
                "freqs_hz": sweep_freqs,
                "powers_db": sweep_powers_sorted,
                "signals": signals,
            }
            self._log.append(record)

        # Accumulate for final plot
        self._all_freqs = sweep_freqs
        self._all_powers.append(sweep_powers_sorted)

        # Print active signals below waterfall
        if signals:
            sig_strs = [
                f"  ► {format_hz(int(s['center_hz']))} "
                f"(BW {format_hz(int(s['bandwidth_hz']))}, "
                f"{s['peak_db']:.1f} dB)"
                for s in signals
            ]
            sys.stdout.write(
                "\033[K" + f"Active signals [{len(signals)}]:\n"
                + "\n".join(sig_strs)
                + "\033[0m\n"
            )
            sys.stdout.flush()

    def get_averaged_spectrum(self) -> tuple[list[float], list[float]]:
        """Return averaged spectrum from all collected sweeps."""
        if not self._all_powers:
            return [], []
        n_bins = len(self._all_freqs)
        avg = [
            float(np.mean([row[i] for row in self._all_powers if i < len(row)]))
            for i in range(n_bins)
        ]
        return self._all_freqs, avg

    def _handle_interrupt(self, signum, frame) -> None:  # noqa: ANN001
        print("\n[!] Interrupt received — finishing current sweep …")
        self._running = False


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="RTL-SDR frequency scanner with ASCII waterfall",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    freq_group = parser.add_argument_group("Frequency")
    freq_group.add_argument("--preset", "-p", metavar="NAME",
                            help="Use a built-in frequency preset (see --list-presets)")
    freq_group.add_argument("--list-presets", action="store_true",
                            help="List available presets and exit")
    freq_group.add_argument("--start", type=float, metavar="HZ",
                            help="Scan start frequency in Hz (e.g. 88e6)")
    freq_group.add_argument("--stop", type=float, metavar="HZ",
                            help="Scan stop frequency in Hz (e.g. 108e6)")
    freq_group.add_argument("--rate", type=float, default=None, metavar="HZ",
                            help="RTL-SDR sample rate in Hz (default from preset or 2.4 MHz)")

    hw_group = parser.add_argument_group("Hardware")
    hw_group.add_argument("--gain", default="auto",
                          help="Tuner gain in dB, or 'auto' (default: auto)")
    hw_group.add_argument("--device", type=int, default=0, metavar="N",
                          help="RTL-SDR device index (default: 0)")

    scan_group = parser.add_argument_group("Scanning")
    scan_group.add_argument("--squelch", type=float, default=-30.0, metavar="DB",
                            help="Signal detection threshold in dBFS (default: -30)")
    scan_group.add_argument("--fft-size", type=int, default=1024, metavar="N",
                            help="FFT bin count (default: 1024)")
    scan_group.add_argument("--dwell", type=float, default=0.1, metavar="S",
                            help="Dwell time per tuning step in seconds (default: 0.1)")
    scan_group.add_argument("--sweeps", type=int, default=None, metavar="N",
                            help="Stop after N sweeps (default: run until Ctrl+C)")
    scan_group.add_argument("--waterfall-height", type=int, default=20, metavar="N",
                            help="Number of waterfall rows (default: 20)")

    out_group = parser.add_argument_group("Output")
    out_group.add_argument("--log", metavar="FILE",
                           help="Save scan log to JSON file")
    out_group.add_argument("--plot", action="store_true",
                           help="Save a power spectrum PNG after scanning")
    out_group.add_argument("--plot-out", metavar="FILE", default="spectrum.png",
                           help="Spectrum PNG output path (default: spectrum.png)")

    return parser.parse_args()


def main() -> None:
    args = _parse_args()

    if args.list_presets:
        print(f"\n{'Key':<12} {'Name':<22} {'Range'}")
        print("-" * 70)
        for p in list_presets():
            rng = f"{format_hz(p['start_hz'])} – {format_hz(p['stop_hz'])}"
            print(f"  {p['key']:<10} {p['name']:<22} {rng}")
            print(f"  {'':10} {p['description']}")
            print()
        sys.exit(0)

    # Resolve frequency range
    if args.preset:
        try:
            preset = get_preset(args.preset)
        except KeyError as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            sys.exit(1)
        start_hz = preset["start_hz"]
        stop_hz = preset["stop_hz"]
        sample_rate = args.rate or preset["sample_rate"]
    elif args.start and args.stop:
        start_hz = args.start
        stop_hz = args.stop
        sample_rate = args.rate or 2_400_000
    else:
        print("[ERROR] Provide --preset or both --start and --stop.", file=sys.stderr)
        sys.exit(1)

    if start_hz >= stop_hz:
        print("[ERROR] --start must be less than --stop.", file=sys.stderr)
        sys.exit(1)

    gain: float | str = args.gain if args.gain == "auto" else float(args.gain)

    log_path = Path(args.log) if args.log else None

    scanner = Scanner(
        start_hz=start_hz,
        stop_hz=stop_hz,
        sample_rate=sample_rate,
        gain=gain,
        squelch_db=args.squelch,
        n_fft=args.fft_size,
        dwell_s=args.dwell,
        log_path=log_path,
        waterfall_height=args.waterfall_height,
        device_index=args.device,
    )

    scanner.run(max_sweeps=args.sweeps)

    if args.plot:
        freqs, powers = scanner.get_averaged_spectrum()
        if freqs:
            out = plot_spectrum(
                freqs,
                powers,
                title=f"Averaged Spectrum — {format_hz(int(start_hz))} to {format_hz(int(stop_hz))}",
                squelch_db=args.squelch,
                out_path=Path(args.plot_out),
            )
            print(f"Spectrum plot saved → {out}")
        else:
            print("[WARNING] No spectrum data collected — skipping plot.")


if __name__ == "__main__":
    main()
