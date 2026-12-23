#!/usr/bin/env python3
"""Logitech G Pro X Superlight 2 SE control — GUI entry point.

The interface lives in the `mouse_ui` package next to this file. The daemon
contract (com.logitech.HIDppDaemon) is handled in mouse_ui/backend.py.

    mouse_gui.py                              talk to the daemon
    mouse_gui.py --demo                       fake data, no daemon or mouse
    mouse_gui.py --demo --screenshot out.png  render offscreen and exit
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from mouse_ui.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
