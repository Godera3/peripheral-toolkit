#!/usr/bin/env python3
"""Barracuda X Chroma: Audio Console.

Thin entry point. The launcher (`~/.local/bin/razer-headset-control`) still just
runs `python3 <this file>`; the application lives in the `headset_ui/` package
next to it. The hardware package (`headset/core.py`, `headset/settings.py`) is
located and imported by headset_ui.backend, on its own worker thread, never on
the GUI thread.

    python3 headset_gui.py                         run against the headset
    python3 headset_gui.py --demo                  fake data, no headset needed
    python3 headset_gui.py --demo --screenshot out.png [--page audio|chroma|device]
    python3 headset_gui.py --demo --screenshot-all DIR
"""

import os
import sys

_HERE = os.path.dirname(os.path.realpath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from headset_ui.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
