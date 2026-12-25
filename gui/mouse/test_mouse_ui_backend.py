# Contract tests for the Logitech GUI backend (mouse_ui/backend.py).
#
# The old test_mouse_gui.py targets the retired mouse_gui.MouseWindow and no
# longer covers this code — these tests pin the normalizers and the D-Bus
# marshal/write paths against the payloads the live hidpp daemon actually
# returns (captured 2026-12-24/25), so a daemon-contract mismatch can't ship
# silently again.

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from mouse_ui import backend as B  # noqa: E402

# Live payloads from com.logitech.HIDppDaemon (read-only gdbus calls)
LIVE_DPI = {"sensor": 0, "dpi_x": 800, "dpi_y": 800,
            "default_x": 800, "default_y": 800, "lod": 2}
LIVE_PROFILES = {"active": 0, "mode": "onboard"}
LIVE_BUTTONS = {"count": 5, "map": [2]}


# ── normalizers ────────────────────────────────────────────────────────────

def test_norm_dpi_reads_live_dpi_x_key():
    # The daemon dict carries dpi_x/dpi_y (live) + default_x/default_y (stored).
    # Showing the live value is the whole point of the fix.
    assert B.norm_dpi((LIVE_DPI,)) == 800


def test_norm_dpi_falls_back_to_generic_keys():
    assert B.norm_dpi(({"dpi": 1600},)) == 1600
    assert B.norm_dpi((1200,)) == 1200
    with pytest.raises(B.BackendError):
        B.norm_dpi((None,))  # no number anywhere → refuse, don't fake 0


def test_norm_mode_handles_unknown_state():
    # The daemon emits "unknown" before it has read the device; the old
    # normalizer fell through to _num() and crashed on the string.
    assert B.norm_mode(("onboard",)) == "onboard"
    assert B.norm_mode(("host",)) == "host"
    assert B.norm_mode(("unknown",)) == "unknown"


def test_norm_profiles_single_card_when_daemon_reports_only_active():
    # This daemon only reports {active, mode} — no slot list. Fabricating
    # "Profile 1/2/3" cards was the old bug.
    profs = B.norm_profiles((LIVE_PROFILES,))
    assert len(profs) == 1
    assert profs[0].index == 0
    assert profs[0].active is True


def test_norm_profiles_still_parses_a_real_slot_list():
    profs = B.norm_profiles(({"profiles": [{"name": "X"}, {"name": "Y"}],
                              "active": 1},))
    assert [p.name for p in profs] == ["X", "Y"]
    assert profs[1].active is True


def test_norm_buttons_parses_daemon_map_shape_positionally():
    entries, container = B.norm_buttons((LIVE_BUTTONS,))
    assert container == LIVE_BUTTONS  # container preserved for the write echo
    assert len(entries) == 1
    assert entries[0].key == "left"  # ZONES[0]
    assert entries[0].raw == 2


def test_norm_buttons_map_longer_than_zones():
    entries, _ = B.norm_buttons(({"count": 7, "map": [1, 2, 3, 4, 5, 6, 7]},))
    assert len(entries) == 7
    assert entries[5].key == "dpi"       # ZONES has six real zones
    assert entries[6].key == "extra6"    # no invented zone name past the table


# ── D-Bus marshal ──────────────────────────────────────────────────────────

def _to_wire(*args):
    return B.DBusBackend._to_wire.__get__(object())(*args)


def test_to_wire_marshals_int_array():
    assert _to_wire("SetButtonMap", [2], "ai") == [2]
    assert _to_wire("SetButtonMap", [1, 2, 3], "ai") == [1, 2, 3]


def test_to_wire_refuses_bools_and_junk_in_arrays():
    with pytest.raises(B.BackendError):
        _to_wire("SetButtonMap", [True], "ai")
    with pytest.raises(B.BackendError):
        _to_wire("SetButtonMap", ["2"], "ai")


def test_to_wire_unknown_type_refuses():
    with pytest.raises(B.BackendError):
        _to_wire("Whatever", [1], "xx")


# ── write result handling ──────────────────────────────────────────────────

class _Sig:
    """Stand-in for the pyqtSignal the backend emits results on."""

    def __init__(self):
        self.emitted = []

    def emit(self, *a):
        self.emitted.append(a)


class _FakeBackend:
    """Minimal host for _write: records signals, fakes the D-Bus reply."""

    def __init__(self, reply):
        self.result = _Sig()
        self.reply = reply

    def _call(self, op, args, ok, err):
        ok(self.reply)


def _write_with(reply, *args):
    fb = _FakeBackend(reply)
    B.DBusBackend._write(fb, "SetDPI", args, "800 DPI (live)")
    return fb.result.emitted


def test_write_reports_device_refusal():
    # Every daemon write returns a bool; the old code ignored it and a
    # refused write was still reported as success.
    out = _write_with((False,), (800, 2))
    assert out == [("SetDPI", False, "Device refused the write")]


def test_write_reports_success_on_true():
    out = _write_with((True,), (800, 2))
    assert out == [("SetDPI", True, "800 DPI (live)")]


def test_lod_defaults_to_two():
    # _lod() reads the last GetDPI payload; without one it must fall back
    # to 2 rather than sending junk to the daemon.
    class Payload:
        _dpi_payload = {}
    p = Payload()
    assert B.DBusBackend._lod.__get__(p)() == 2
    p._dpi_payload = {"lod": 4}
    assert B.DBusBackend._lod.__get__(p)() == 4
    p._dpi_payload = {"lod": True}  # bools are not levels
    assert B.DBusBackend._lod.__get__(p)() == 2
