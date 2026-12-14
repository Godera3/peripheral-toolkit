# PROMPT FOR CLAUDE — AULA F75 Linux GUI, full visual design + implementation

Paste everything below the line into Claude (claude.ai/code). It is self-contained.

---

You are designing AND implementing the complete GUI for **aula-f75-linux**, a Linux-native
controller for the AULA F75 mechanical keyboard (75%, RGB, 2.4G wireless dongle + wired USB).
The existing backend works — do not touch USB protocol logic. Your job is the ENTIRE visual
design and the full PyQt6 frontend on top of it.

## Goal

Build the best-looking, most delightful keyboard-control GUI we have ever seen — visibly
better than the original OEM "AULA F75" Windows app. Go overkill on visuals: this is the
showpiece of the peripheral toolkit. Dark, premium, gamer-grade, but clean. Think Razer
Synapse / Logitech G HUB done right, with our own identity.

## Hard constraints

- **Python 3 + PyQt6 only.** No web stack, no Electron. Single window, no tabs, no menus.
- Backend: use the shared `aula_f75` package in this repo (same pattern the old
  `frontend/gui/backend.py` used — thin adapter, all USB in the library). Never shell out
  to the CLI from the GUI; call the library. Read-only queries are fine anytime; writes go
  through the library's existing functions.
- Hardware I/O must run on `QThread` workers so the UI never freezes.
- Must work unprivileged (udev rule `99-aula-f75.rules` is already installed system-wide).
- Detect connection live: wired (`258a:010c`) vs 2.4G dongle (`3554:fa09`) and show a badge.
- Battery display: wired = feature report 0x06 (cmd `06 87 02 00 01 00 02 00`, level at
  resp[8], status resp[9]); dongle = cached level in feature 0x06 byte[3], live updates via
  unsolicited input report `0x13` event `0x05` on ep 0x82 (listen on a background thread).
  See `analysis/BATTERY-RE-FINDINGS.md` in github.com/Godera3/aula-f75-linux for bytes.

## Features to expose (all of them, beautifully)

1. **RGB effects grid** — all 17 decoded effects (fixed-on, breathe/respire, rainbow,
   wave, waterfall, windmill, ripple, etc. — read the effect table from `cli/aula-f75.py`),
   as a grid of selectable cards with animated mini-previews (QPropertyAnimation-driven
   gradient/icon animation per effect, not static icons).
2. **Fixed-on color** — big color picker: 7+ preset swatches + hex input + a live
   color-wheel/hue slider. Current setting pre-selected.
3. **Brightness** — slider 0–9 with a sun icon that visibly brightens as you drag.
4. **Speed** for animated effects — slider where applicable.
5. **Colorful mode** — on/off toggle with animated preview.
6. **Wireless sleep** — dropdown Off/Default/Custom + minutes spinbox (custom only).
7. **Battery** — header battery icon + % with dynamic color (green >50, yellow 20–50,
   red <20, bolt when charging). Updates live.
8. **Connection badge** — ● WIRED / ● WIRELESS 2.4G, gray when absent.
9. **Live keyboard preview** — a rendered 75% keyboard layout (drawn with QPainter,
   per-key rounded rects) that mirrors the selected effect/color in real time as you
   change settings. This is the signature element — make it gorgeous: glow shadows
   (QGraphicsDropShadowEffect or layered blurred rects), smooth color transitions
   (QVariantAnimation on key colors), subtle key-press ripple when the physical keyboard
   is used (input report 0x13 key events on ep 0x82 → flash the corresponding key).

## Design direction (overkill, but tasteful)

- Dark theme, near-black background `#0d0f14`-ish, cards `#161a23` with 1px subtle borders,
  12px radius, generous spacing. Accent: cyan `#22E4FF` (per the toolkit spec) with a
  secondary accent for warnings.
- Typography: bold headers, clean sans (Barlow/Inter if available, else system default).
- The keyboard preview dominates the center; controls in cards on the right or below.
- Micro-interactions everywhere: hover lift on cards, pressed states, animated toggles,
  smooth slider handles, toast notifications on "applied".
- Window: fixed sensible size (~1000×640), frameless-look optional, system title bar fine.

## Deliverables

1. Full source under `keyboard/frontend/gui/` (new `aula_f75_gui/` package: app.py,
   theme.py, widgets.py, keyboard_preview.py, workers.py, backend adapter) + `run.sh`.
2. A `README.md` in the frontend with run instructions (`python3 -m aula_f75_gui` or
   `./run.sh`).
3. Screenshots of the main window in 3 states (fixed-on green, rainbow, colorful) rendered
   offscreen (`QT_QPA_PLATFORM=offscreen`) so we can review the visuals without the device.
4. The GUI must start and render even with NO keyboard plugged in (shows "not connected").
5. Do not modify `cli/`, the `aula_f75` library, or the udev rule. Add a `.desktop` launcher
   template but do not install anything system-wide.

## Quality bar

Pixel-obsessed. Every widget hand-tuned. Animations 150–250 ms ease-out. No default Qt
look anywhere. If a screen looks like "a form", it is not done. Ship the code AND the
offscreen screenshots.

---
