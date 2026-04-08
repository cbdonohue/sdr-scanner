# RTL-SDR Hardware Setup Guide

This guide covers everything you need to get an RTL-SDR dongle working with **sdr-scanner** on Linux, macOS, and Windows.

---

## Supported Hardware

| Dongle | Notes |
|--------|-------|
| RTL-SDR Blog V3/V4 | Recommended — best sensitivity, thermal stability |
| RTL-SDR Blog V3 (SMA) | Same chip, SMA connector |
| Nooelec NESDR Smart | Good budget option |
| Generic RTL2832U/R820T2 | Works, variable quality |
| Airspy R2 / Mini | Not RTL-SDR, not compatible |

**Chipsets:** RTL2832U (USB), R820T2 / R860 (tuner front-end)  
**Frequency range:** ~500 kHz – 1.7 GHz (varies by tuner)  
**Sample rate:** 225 kSps – 3.2 MSps (stable up to ~2.56 MSps)

---

## Linux

### 1. Install system dependencies

```bash
sudo apt update
sudo apt install -y rtl-sdr librtlsdr-dev build-essential python3-dev
```

### 2. Blacklist the DVB-T kernel driver

By default, Linux loads `dvb_usb_rtl28xxu` which conflicts with rtl-sdr.

```bash
echo 'blacklist dvb_usb_rtl28xxu' | sudo tee /etc/modprobe.d/rtlsdr-blacklist.conf
sudo modprobe -r dvb_usb_rtl28xxu 2>/dev/null || true
```

### 3. Set up udev rules (avoid running as root)

```bash
sudo curl -o /etc/udev/rules.d/20-rtlsdr.rules \
  https://raw.githubusercontent.com/rtlsdrblog/rtl-sdr-blog/master/rtl-sdr.rules
sudo udevadm control --reload-rules
sudo udevadm trigger
# Unplug and re-plug the dongle
```

### 4. Verify detection

```bash
rtl_test -t
# Expected output: Found X device(s)...
```

### 5. Install Python dependencies

```bash
pip install pyrtlsdr numpy matplotlib
```

---

## macOS

### Using Homebrew

```bash
brew install librtlsdr
pip install pyrtlsdr numpy matplotlib
```

Verify:
```bash
rtl_test -t
```

If the dongle is claimed by Apple's DVB driver:
```bash
# List USB devices
system_profiler SPUSBDataType | grep -A5 "RTL"

# Kext (kernel extension) to unload if present:
sudo kextunload -b com.apple.driver.AppleUSBDVB
```

---

## Windows

### Option A: Zadig (recommended)

1. Download Zadig from [zadig.akeo.ie](https://zadig.akeo.ie)
2. Plug in the dongle
3. In Zadig: **Options → List All Devices**
4. Select "Bulk-In, Interface (Interface 0)" or "RTL2838UHIDIR"
5. Choose **WinUSB** driver → Install Driver
6. Download [rtl-sdr pre-built Windows binaries](https://github.com/rtlsdrblog/rtl-sdr-blog/releases)
7. Add the `x64` folder to your `PATH`

### Install Python dependencies (PowerShell)

```powershell
pip install pyrtlsdr numpy matplotlib
```

### Verify

```powershell
rtl_test.exe -t
```

---

## First Run

After hardware is set up:

```bash
# List available presets
python sdr_scanner.py --list-presets

# Scan the FM broadcast band
python sdr_scanner.py --preset fm

# Scan ADS-B aircraft transponders with plot output
python sdr_scanner.py --preset adsb --squelch -30 --plot --log adsb_scan.json
```

---

## Troubleshooting

### "No RTL-SDR device found"
- Check `lsusb` (Linux) / Device Manager (Windows) — dongle should appear as **RTL2838UHIDIR** or similar
- Linux: confirm `dvb_usb_rtl28xxu` is blacklisted (`lsmod | grep dvb`)
- Try a different USB port / powered hub

### Poor signal / noise
- Move away from USB 3.0 ports (they emit RF noise around 400 MHz)
- Use a short USB extension cable to physically distance the dongle
- Add a ferrite bead on the USB cable
- Upgrade antenna: a simple dipole outperforms the bundled telescoping whip

### Overload / clipping
- Lower the gain: `--gain 20`
- Use a band-stop filter if near a strong FM transmitter

### macOS: permission denied
```bash
ls -la /dev/cu.usbmodem*
# Add your user to the appropriate group, or run with sudo (temporary)
```

### Windows: "LibUSB error"
- Re-run Zadig and re-install the WinUSB driver
- Ensure no other SDR software (SDR#, HDSDR) is running

---

## Useful References

- [RTL-SDR Blog Quick Start Guide](https://www.rtl-sdr.com/rtl-sdr-quick-start-guide/)
- [pyrtlsdr documentation](https://pyrtlsdr.readthedocs.io/)
- [GNU Radio](https://www.gnuradio.org/) — advanced SDR processing
- [GQRX](https://gqrx.dk/) — GUI spectrum analyser
- [Airspy SDR](https://airspy.com/) — upgrade path from RTL-SDR
