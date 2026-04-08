"""
waterfall.py - ASCII-art waterfall / spectrum display for the terminal.

Renders a scrolling waterfall where each row is one time step and
columns represent frequencies.  Signal strength is mapped to a palette
of ASCII density characters.

Usage (standalone demo):
    python waterfall.py
"""

import math
import sys
import os
import time
from collections import deque
from typing import Sequence

# Palette from low-power (space) to high-power (█)
_PALETTE = " .-:=+*#%@█"
_PALETTE_LEN = len(_PALETTE)


def _db_to_char(db: float, db_min: float = -60.0, db_max: float = 0.0) -> str:
    """Map a dBFS value to a single palette character."""
    clamped = max(db_min, min(db_max, db))
    ratio = (clamped - db_min) / (db_max - db_min)
    idx = int(ratio * (_PALETTE_LEN - 1))
    return _PALETTE[idx]


def _colorize(char: str, db: float, db_min: float, db_max: float) -> str:
    """Wrap a character in ANSI colour escape codes (256-colour gradient)."""
    if not sys.stdout.isatty():
        return char
    ratio = max(0.0, min(1.0, (db - db_min) / (db_max - db_min)))
    # Map ratio → terminal colour: blue → cyan → green → yellow → red
    colors = [21, 33, 45, 51, 46, 82, 226, 214, 202, 196]
    idx = int(ratio * (len(colors) - 1))
    code = colors[idx]
    return f"\033[38;5;{code}m{char}\033[0m"


class Waterfall:
    """
    Scrolling ASCII waterfall display.

    Parameters
    ----------
    width       : Number of frequency columns (defaults to terminal width − 20).
    height      : Number of history rows to display.
    db_min      : dBFS floor (maps to ' ').
    db_max      : dBFS ceiling (maps to '█').
    color       : Enable ANSI colour output.
    """

    def __init__(
        self,
        width: int | None = None,
        height: int = 20,
        db_min: float = -60.0,
        db_max: float = 0.0,
        color: bool = True,
    ):
        term_width = _get_terminal_width()
        self.width = width or max(40, term_width - 22)
        self.height = height
        self.db_min = db_min
        self.db_max = db_max
        self.color = color
        self._rows: deque[str] = deque(maxlen=height)
        self._row_count = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update(
        self,
        powers_db: Sequence[float],
        freqs_hz: Sequence[float],
        squelch_db: float | None = None,
        timestamp: float | None = None,
    ) -> None:
        """
        Add one spectrum row to the waterfall and redraw the display.

        Parameters
        ----------
        powers_db   : dBFS values, one per frequency bin.
        freqs_hz    : Corresponding frequency values in Hz (same length).
        squelch_db  : Optional threshold line to annotate in header.
        timestamp   : Unix timestamp for the row label (defaults to now).
        """
        if timestamp is None:
            timestamp = time.time()

        row_str = self._build_row(powers_db, freqs_hz)
        self._rows.append(row_str)
        self._row_count += 1
        self._render(freqs_hz, squelch_db, timestamp)

    def clear(self) -> None:
        """Clear internal history."""
        self._rows.clear()
        self._row_count = 0

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_row(
        self, powers_db: Sequence[float], freqs_hz: Sequence[float]
    ) -> str:
        """Downsample / upsample power array to self.width columns."""
        n = len(powers_db)
        if n == 0:
            return " " * self.width

        chars = []
        for col in range(self.width):
            src_idx = int(col * n / self.width)
            src_idx = min(src_idx, n - 1)
            db = powers_db[src_idx]
            ch = _db_to_char(db, self.db_min, self.db_max)
            if self.color:
                ch = _colorize(ch, db, self.db_min, self.db_max)
            chars.append(ch)
        return "".join(chars)

    def _render(
        self,
        freqs_hz: Sequence[float],
        squelch_db: float | None,
        timestamp: float,
    ) -> None:
        """Clear terminal and redraw the full waterfall."""
        lines = []

        # Header
        if freqs_hz:
            f_low = _fmt_hz(freqs_hz[0])
            f_high = _fmt_hz(freqs_hz[-1])
            sq_str = f"  squelch={squelch_db:.1f} dB" if squelch_db is not None else ""
            lines.append(
                f"┌─ SDR Scanner ── {f_low} → {f_high}{sq_str} ──┐"
            )
        else:
            lines.append("┌─ SDR Scanner ──┐")

        # Waterfall rows (oldest first)
        for row in self._rows:
            lines.append(f"│{row}│")

        # Pad missing rows
        for _ in range(self.height - len(self._rows)):
            lines.append(f"│{' ' * self.width}│")

        # Footer / colour legend
        legend = _build_legend(self.db_min, self.db_max, self.width, self.color)
        lines.append(f"└{legend}┘")

        # Move cursor to top-left and print (avoids scroll)
        _move_cursor_home(len(lines) + 2)
        sys.stdout.write("\n".join(lines) + "\n")
        sys.stdout.flush()


# ------------------------------------------------------------------
# Standalone helpers
# ------------------------------------------------------------------

def _build_legend(db_min: float, db_max: float, width: int, color: bool) -> str:
    """Build a gradient legend string."""
    seg = max(1, width // _PALETTE_LEN)
    parts = []
    for i, ch in enumerate(_PALETTE):
        db = db_min + (db_max - db_min) * i / (_PALETTE_LEN - 1)
        block = ch * seg
        if color:
            block = _colorize(block, db, db_min, db_max)
        parts.append(block)
    raw = "".join(parts)
    # Trim / pad to width
    visible_len = width
    # Strip ANSI for length calc
    plain = "".join(
        c for c in raw if not (c == "\033" or (len(parts) > 0))
    )
    return raw[:visible_len] if not color else raw


def _get_terminal_width() -> int:
    try:
        return os.get_terminal_size().columns
    except OSError:
        return 80


def _move_cursor_home(lines: int) -> None:
    """Move cursor up `lines` rows (no-op if not a TTY)."""
    if sys.stdout.isatty():
        sys.stdout.write(f"\033[{lines}A\033[0J")


def _fmt_hz(hz: float) -> str:
    if hz >= 1e9:
        return f"{hz / 1e9:.3f} GHz"
    if hz >= 1e6:
        return f"{hz / 1e6:.3f} MHz"
    if hz >= 1e3:
        return f"{hz / 1e3:.1f} kHz"
    return f"{hz:.0f} Hz"


# ------------------------------------------------------------------
# Demo
# ------------------------------------------------------------------

if __name__ == "__main__":
    import random

    wf = Waterfall(width=60, height=15, db_min=-60, db_max=0, color=True)
    freqs = [88e6 + i * 200_000 for i in range(100)]
    print("Demo waterfall — press Ctrl+C to stop\n" * 5)
    try:
        while True:
            powers = [-60 + 60 * math.exp(-((i - 50) ** 2) / 100) + random.uniform(-5, 5) for i in range(100)]
            wf.update(powers, freqs, squelch_db=-30)
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("\nDone.")
