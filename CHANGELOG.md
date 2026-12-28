# Changelog

Notable changes to the toolkit. Older history lives in the git log.

## 2026-12-28 - Headset GUI: sound profile now updates live from the headset

### Fixed
- **GUI didn't live-update when the sound profile was changed on the headset.**
  The earcup button emits an unsolicited `0x13` report the instant it is pressed
  (verified on hardware), but the GUI ignored that stream and only re-read the
  EQ on a 20 s timer. The backend now runs a dedicated reader thread that
  forwards `0x13` events through the existing worker queue, so the UI flips in
  milliseconds. The 20 s poll stays as a fallback, and the write-grace rule
  still protects a just-made GUI choice from a racing notification.
- **`norm_eq()` mis-mapped raw property bytes.** It indexed `EQ_ORDER` by value
  (0–3), but the real preset values are `0x07/0x08/0x09/0xFF` — every hardware
  byte would have mapped to "unknown". Now mapped via an explicit value table,
  with the legacy index format kept as a fallback for old settings files.

### Changed
- **EQ tile order now matches the earcup button's physical cycle** (music →
  custom → game → movie → music) instead of the arbitrary game/music/movie/custom
  layout, so the selection highlight walks the 2×2 grid in visual order. Legacy
  settings files that stored the EQ as an index keep decoding against the frozen
  pre-reorder order.

### Added
- Contract tests for the hardware byte mapping, event dedup, write-grace and
  unknown-byte handling (`gui/headset/test_headset_backend.py`).

## 2026-10-27 - Razer Barracuda X Chroma: full reverse engineering + CLI

### Added
- **Full Linux driver for the Razer Barracuda X Chroma (`1532:0574`).**
  A new `headset/` package provides bidirectional communication over `hidraw`
  without needing to detach the kernel driver. Features:
  - `battery`: Query exact battery percentage.
  - `eq`: Set EQ mode (Game, Music, Movie, Custom) from Linux.
  - `lights-on` / `lights-off`: Toggle Chroma lighting.
  - `listen`: Real-time event listener for physical EQ button presses.
- **Protocol Documentation:** `headset/captures/PLAN.md` updated with the exact
  property map (`0x13` EQ, `0x21` Battery, `0x40` Lighting) and framing rules.

### Changed
- Switched from Windows `USBPcap` to host-side Linux `usbmon` for captures.
  `USBPcap` fails inside QEMU on complex composite devices due to the emulated
  xHCI controller. Host-side `usbmon` captures the raw bytes flawlessly.

### Known Issues
- Changing EQ via USB `SET_REPORT` does not trigger the firmware's voice prompt
  (the physical button does). Tracked in `headset/BUGS.md`.
