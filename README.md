# sdr-scanner 📡

A Python-based RTL-SDR frequency scanner with a live **ASCII-art waterfall**, signal detection, JSON logging, and matplotlib spectrum plots.

Works with any RTL2832U-based dongle (RTL-SDR Blog V3/V4, Nooelec NESDR, generic RTL2832U+R820T2).  Falls back to **mock mode** automatically if no hardware is present — great for development and testing.

---

## Features

- 🌊 **Live ASCII waterfall** — scrolling spectrum display right in your terminal
- 🔍 **Signal detection** — squelch threshold flags active transmissions with frequency and bandwidth
- 📋 **JSON logging** — every sweep saved for offline analysis
- 📈 **Spectrum plots** — `--plot` generates a publication-quality PNG via matplotlib
- 📻 **Built-in presets** — AM, FM, ADS-B, NOAA Weather, Marine VHF, Aviation VHF
- 🧪 **Mock mode** — fully functional without hardware (tests pass on CI)

---

## Quick Start

### Requirements

- Python 3.11+
- RTL-SDR dongle + drivers (see [docs/setup.md](docs/setup.md))

```bash
git clone https://github.com/cbdonohue/sdr-scanner.git
cd sdr-scanner
pip install -r requirements.txt
```

> **No hardware?** The scanner auto-detects missing hardware and runs in mock mode with synthetic signals.

---

## Usage

```bash
# List presets
python sdr_scanner.py --list-presets

# Scan FM broadcast band
python sdr_scanner.py --preset fm

# Scan ADS-B with squelch + log + plot
python sdr_scanner.py --preset adsb --squelch -30 --log flight_scan.json --plot

# Custom frequency range
python sdr_scanner.py --start 144e6 --stop 148e6 --gain 30

# Stop after 10 sweeps
python sdr_scanner.py --preset noaa --sweeps 10
```

### All Options

```
Frequency:
  --preset NAME         Use a built-in preset (--list-presets to see all)
  --list-presets        Print presets and exit
  --start HZ            Scan start frequency (e.g. 88e6)
  --stop HZ             Scan stop frequency
  --rate HZ             Sample rate (default from preset or 2.4 MHz)

Hardware:
  --gain DB             Tuner gain in dB, or 'auto' (default)
  --device N            RTL-SDR device index (default: 0)

Scanning:
  --squelch DB          Signal detection threshold in dBFS (default: -30)
  --fft-size N          FFT bin count (default: 1024)
  --dwell S             Dwell time per tuning step in seconds (default: 0.1)
  --sweeps N            Stop after N sweeps (default: run until Ctrl+C)
  --waterfall-height N  Waterfall rows (default: 20)

Output:
  --log FILE            Save scan log to JSON
  --plot                Generate spectrum PNG after scanning
  --plot-out FILE       PNG output path (default: spectrum.png)
```

---

## Presets

| Key       | Name               | Range                       |
|-----------|--------------------|-----------------------------|
| `am`      | AM Broadcast       | 530 kHz – 1710 kHz          |
| `fm`      | FM Broadcast       | 87.5 MHz – 108 MHz          |
| `adsb`    | ADS-B Aircraft     | 1089 MHz – 1091 MHz         |
| `noaa`    | NOAA Weather Radio | 162.4 MHz – 162.55 MHz      |
| `marine`  | Marine VHF         | 156 MHz – 174 MHz           |
| `airband` | Aviation VHF       | 118 MHz – 137 MHz           |

---

## Project Structure

```
sdr-scanner/
├── sdr_scanner.py      # Main scanner & CLI
├── presets.py          # Frequency presets
├── waterfall.py        # ASCII waterfall renderer
├── spectrum_plot.py    # Matplotlib spectrum plotter
├── requirements.txt
├── tests/
│   ├── test_presets.py     # Preset unit tests
│   └── test_scanner.py     # Scanner tests (mock RTL-SDR)
└── docs/
    └── setup.md            # Hardware setup guide
```

---

## Running Tests

No hardware required — tests use a built-in mock RTL-SDR.

```bash
pip install pytest pytest-cov
pytest tests/ -v
pytest tests/ --cov=. --cov-report=term-missing
```

---

## Plotting Saved Logs

```bash
# Plot a previously saved scan log
python spectrum_plot.py flight_scan.json
python spectrum_plot.py flight_scan.json --out my_plot.png --squelch -30
```

---

## Architecture

```
sdr_scanner.py
│
├── RtlSdrDevice          ← Wraps pyrtlsdr; falls back to mock
├── compute_power_spectrum ← FFT + Welch-style averaging (numpy)
├── find_active_signals   ← Squelch + contiguous-region detection
├── ScanLog               ← Atomic JSON writer
├── Scanner               ← Main sweep loop + signal handler
│
├── waterfall.py          ← ASCII renderer, ANSI colour gradient
└── spectrum_plot.py      ← Matplotlib PNG generator
```

### Signal Detection

The scanner tunes in steps of ~80% of the sample rate (to ensure overlap), computes a windowed FFT at each position, and stitches the results into a wideband spectrum.  Regions above `--squelch` are reported as signals with centre frequency, bandwidth, and peak power.

### Mock Mode

When `pyrtlsdr` is not installed or no device is found, `RtlSdrDevice` falls back to a synthetic IQ generator that injects a few narrowband carriers into a noise floor — indistinguishable from real hardware for testing purposes.

---

## Hardware Setup

See **[docs/setup.md](docs/setup.md)** for:
- Linux udev rules & DVB driver blacklisting
- macOS Homebrew install
- Windows Zadig driver installation
- Troubleshooting common issues

---

## License

MIT — do whatever you want, just don't blame me if you violate RF regulations. Know your local rules before transmitting.
