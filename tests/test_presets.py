"""
tests/test_presets.py - Unit tests for presets.py
"""

import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from presets import get_preset, list_presets, format_hz, PRESETS


class TestGetPreset:
    def test_known_preset_fm(self):
        p = get_preset("fm")
        assert p["name"] == "FM Broadcast"
        assert p["start_hz"] < p["stop_hz"]
        assert p["sample_rate"] > 0

    def test_known_preset_adsb(self):
        p = get_preset("adsb")
        assert p["center_hz"] == 1_090_000_000

    def test_case_insensitive(self):
        assert get_preset("FM") == get_preset("fm")
        assert get_preset("NOAA") == get_preset("noaa")

    def test_unknown_preset_raises(self):
        with pytest.raises(KeyError, match="Unknown preset"):
            get_preset("xyzzy")

    def test_all_builtin_presets_valid(self):
        for key in PRESETS:
            p = get_preset(key)
            assert p["start_hz"] < p["stop_hz"], f"{key}: start >= stop"
            assert p["sample_rate"] > 0, f"{key}: sample_rate <= 0"
            assert p["center_hz"] > 0, f"{key}: center_hz <= 0"


class TestListPresets:
    def test_returns_list(self):
        presets = list_presets()
        assert isinstance(presets, list)
        assert len(presets) >= 5

    def test_each_has_key(self):
        for p in list_presets():
            assert "key" in p
            assert "name" in p
            assert "start_hz" in p
            assert "stop_hz" in p

    def test_keys_match_presets_dict(self):
        keys = {p["key"] for p in list_presets()}
        assert keys == set(PRESETS.keys())


class TestFormatHz:
    @pytest.mark.parametrize("hz,expected_suffix", [
        (500, "Hz"),
        (1_500, "kHz"),
        (88_000_000, "MHz"),
        (1_090_000_000, "GHz"),
    ])
    def test_suffix(self, hz, expected_suffix):
        result = format_hz(hz)
        assert result.endswith(expected_suffix), f"format_hz({hz}) = {result!r}"

    def test_am_band(self):
        result = format_hz(1_000_000)
        assert "1.000 MHz" in result or "1000.0 kHz" in result

    def test_fm_band(self):
        result = format_hz(98_100_000)
        assert "MHz" in result
