"""
spectrum_plot.py - Matplotlib power spectrum plotter.

Generates a PNG image of the power spectrum from a scan log or a live
power/frequency pair.  Can be invoked from sdr_scanner.py via --plot or
run standalone to plot a previously saved JSON log.

Usage:
    python spectrum_plot.py scan_log.json --out spectrum.png
    python spectrum_plot.py scan_log.json  # saves to <log_stem>_spectrum.png
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Sequence


def plot_spectrum(
    freqs_hz: Sequence[float],
    powers_db: Sequence[float],
    title: str = "Power Spectrum",
    squelch_db: float | None = None,
    out_path: str | Path | None = None,
    show: bool = False,
) -> Path:
    """
    Render a power-vs-frequency plot and save to PNG.

    Parameters
    ----------
    freqs_hz    : Frequency values in Hz.
    powers_db   : Corresponding dBFS power values.
    title       : Plot title.
    squelch_db  : If given, draw a horizontal squelch threshold line.
    out_path    : Output PNG path.  Defaults to 'spectrum.png' in CWD.
    show        : If True, call plt.show() (blocks until window closed).

    Returns
    -------
    Path to the saved PNG file.
    """
    try:
        import matplotlib
        matplotlib.use("Agg")  # Non-interactive backend (safe for headless)
        import matplotlib.pyplot as plt
        import matplotlib.ticker as ticker
    except ImportError as exc:
        raise ImportError(
            "matplotlib is required for spectrum plots. "
            "Install with: pip install matplotlib"
        ) from exc

    if out_path is None:
        out_path = Path("spectrum.png")
    out_path = Path(out_path)

    freqs_mhz = [f / 1e6 for f in freqs_hz]

    fig, ax = plt.subplots(figsize=(12, 5))
    ax.plot(freqs_mhz, powers_db, linewidth=0.8, color="#00bfff", alpha=0.9)
    ax.fill_between(freqs_mhz, powers_db, min(powers_db) - 5, alpha=0.25, color="#00bfff")

    if squelch_db is not None:
        ax.axhline(
            squelch_db,
            color="#ff4444",
            linestyle="--",
            linewidth=1.0,
            label=f"Squelch ({squelch_db:.1f} dB)",
        )
        ax.legend(fontsize=9)

    ax.set_xlabel("Frequency (MHz)", fontsize=11)
    ax.set_ylabel("Power (dBFS)", fontsize=11)
    ax.set_title(title, fontsize=13, fontweight="bold")
    ax.set_facecolor("#0a0a1a")
    fig.patch.set_facecolor("#0d0d1d")
    ax.tick_params(colors="#cccccc")
    ax.spines[:].set_color("#333355")
    ax.xaxis.label.set_color("#cccccc")
    ax.yaxis.label.set_color("#cccccc")
    ax.title.set_color("#ffffff")
    ax.yaxis.set_minor_locator(ticker.AutoMinorLocator())
    ax.grid(True, which="major", color="#222244", linewidth=0.5)
    ax.grid(True, which="minor", color="#1a1a33", linewidth=0.3)

    plt.tight_layout()

    if show:
        matplotlib.use("TkAgg")  # Switch to interactive for show()
        plt.show()
    else:
        fig.savefig(out_path, dpi=150, bbox_inches="tight")
        plt.close(fig)

    return out_path


def plot_from_log(log_path: str | Path, out_path: str | Path | None = None, squelch_db: float | None = None) -> Path:
    """
    Load a scan JSON log (as written by sdr_scanner.py) and plot the
    averaged power spectrum.

    The log format is a list of scan records:
        [{"timestamp": ..., "freqs_hz": [...], "powers_db": [...], ...}, ...]
    """
    log_path = Path(log_path)
    with log_path.open() as f:
        records = json.load(f)

    if not records:
        raise ValueError("Log file contains no scan records.")

    # Average power across all records
    import statistics

    n_bins = len(records[0]["powers_db"])
    freqs_hz = records[0]["freqs_hz"]

    avg_powers: list[float] = []
    for i in range(n_bins):
        vals = [r["powers_db"][i] for r in records if i < len(r["powers_db"])]
        avg_powers.append(statistics.mean(vals))

    if out_path is None:
        out_path = log_path.with_name(log_path.stem + "_spectrum.png")

    title = f"Averaged Spectrum — {log_path.name} ({len(records)} sweeps)"
    return plot_spectrum(freqs_hz, avg_powers, title=title, squelch_db=squelch_db, out_path=out_path)


# ------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------

def _cli() -> None:
    parser = argparse.ArgumentParser(description="Plot spectrum from a scan JSON log.")
    parser.add_argument("log", help="Path to scan log JSON produced by sdr_scanner.py")
    parser.add_argument("--out", help="Output PNG path (default: <log>_spectrum.png)")
    parser.add_argument(
        "--squelch", type=float, default=None, help="Draw squelch line at this dBFS level"
    )
    args = parser.parse_args()

    out = plot_from_log(args.log, out_path=args.out, squelch_db=args.squelch)
    print(f"Saved spectrum plot → {out}")


if __name__ == "__main__":
    _cli()
