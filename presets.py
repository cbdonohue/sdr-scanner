"""
presets.py - Frequency presets for common SDR use cases.

Each preset defines:
    name        : Human-readable label
    start_hz    : Scan start frequency in Hz
    stop_hz     : Scan stop frequency in Hz
    center_hz   : Default tuner center frequency in Hz
    sample_rate : RTL-SDR sample rate in Hz
    description : Short description
"""

PRESETS = {
    "am": {
        "name": "AM Broadcast",
        "start_hz": 530_000,
        "stop_hz": 1_710_000,
        "center_hz": 1_000_000,
        "sample_rate": 2_400_000,
        "description": "AM broadcast band (530 kHz – 1710 kHz)",
    },
    "fm": {
        "name": "FM Broadcast",
        "start_hz": 87_500_000,
        "stop_hz": 108_000_000,
        "center_hz": 97_750_000,
        "sample_rate": 2_400_000,
        "description": "FM broadcast band (87.5 MHz – 108 MHz)",
    },
    "adsb": {
        "name": "ADS-B Aircraft",
        "start_hz": 1_089_000_000,
        "stop_hz": 1_091_000_000,
        "center_hz": 1_090_000_000,
        "sample_rate": 2_000_000,
        "description": "ADS-B aircraft transponders at 1090 MHz",
    },
    "noaa": {
        "name": "NOAA Weather Radio",
        "start_hz": 162_400_000,
        "stop_hz": 162_550_000,
        "center_hz": 162_475_000,
        "sample_rate": 250_000,
        "description": "NOAA weather broadcasts (162.4 – 162.55 MHz)",
    },
    "marine": {
        "name": "Marine VHF",
        "start_hz": 156_000_000,
        "stop_hz": 174_000_000,
        "center_hz": 165_000_000,
        "sample_rate": 2_400_000,
        "description": "Marine VHF channels (156 – 174 MHz)",
    },
    "airband": {
        "name": "Aviation VHF",
        "start_hz": 118_000_000,
        "stop_hz": 137_000_000,
        "center_hz": 127_500_000,
        "sample_rate": 2_400_000,
        "description": "Aviation voice / NAV band (118 – 137 MHz)",
    },
}


def get_preset(name: str) -> dict:
    """Return preset dict by key (case-insensitive). Raises KeyError if not found."""
    key = name.lower()
    if key not in PRESETS:
        available = ", ".join(sorted(PRESETS.keys()))
        raise KeyError(f"Unknown preset '{name}'. Available: {available}")
    return PRESETS[key]


def list_presets() -> list[dict]:
    """Return all presets as a list of dicts, each including its key."""
    return [{"key": k, **v} for k, v in PRESETS.items()]


def format_hz(hz: int) -> str:
    """Pretty-format a frequency in Hz → kHz / MHz / GHz."""
    if hz >= 1_000_000_000:
        return f"{hz / 1_000_000_000:.3f} GHz"
    if hz >= 1_000_000:
        return f"{hz / 1_000_000:.3f} MHz"
    if hz >= 1_000:
        return f"{hz / 1_000:.1f} kHz"
    return f"{hz} Hz"
