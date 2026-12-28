"""Contract tests for the headset GUI backend (headset_ui/backend.py) and the
shared headset core.

Pins the 2026-12-25 audit fixes: failed reads return None instead of fake
state, the adapter detects settings.py's save(**changes) style instead of
always dropping to raw-JSON editing, sidetone bools fold into the
"auto"|"on"|"off" vocabulary instead of skipping when "auto" is stored, and
the normalizers stay None-safe so the pages can render "—".
"""

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
# the shared core lives at <repo>/headset/headset/
sys.path.insert(0, str(HERE.parent.parent / "headset"))

from headset_ui import backend as B  # noqa: E402
from headset import core  # noqa: E402


# ── failed reads must be None, not fake state ──────────────────────────────

@pytest.fixture
def dead_reads(monkeypatch):
    # Every hidraw read on this machine can fail (unplugged dongle, sleep);
    # the old code answered those with plausible values.
    monkeypatch.setattr(core, "_read_property", lambda prop_id, **kw: None)


def test_core_getters_return_none_on_failed_read(dead_reads):
    assert core.get_eq() is None
    assert core.get_lights_state() is None
    assert core.get_link_state() is None
    assert core.get_firmware_version() is None


def test_link_state_failure_is_not_online_2_4GHz(dead_reads):
    # Regression: the old code returned 1 on read failure, so an unresponsive
    # headset looked connected on 2.4 GHz forever.
    assert core.get_link_state() is None


def test_lights_failure_is_not_a_real_off(dead_reads):
    # False is a real state and must not stand in for a failed read.
    assert core.get_lights_state() is None


# ── normalizers are None-safe (the pages render "—", never a fake state) ───

@pytest.mark.parametrize("fn", [B.norm_eq, B.norm_lights, B.norm_link,
                                B.norm_volume, B.norm_fw])
def test_normalizers_pass_none_through(fn):
    assert fn(None) is None


# ── SettingsAdapter speaks settings.py's save style ────────────────────────

class _KwSaveModule:
    """Mimics settings.py: load() -> dict, save(**changes)."""

    def __init__(self):
        self.data = {"sidetone_volume": 50}
        self.last = None

    def load(self):
        return dict(self.data)

    def save(self, **changes):
        self.data.update(changes)
        self.last = dict(changes)


class _PosSaveModule:
    """Mimics an older module: load() -> dict, save(changes) positional."""

    def __init__(self):
        self.data = {}
        self.last = None

    def load(self):
        return dict(self.data)

    def save(self, changes):
        self.data.update(changes)
        self.last = dict(changes)


def test_adapter_detects_kwargs_save_style():
    mod = _KwSaveModule()
    ad = B.SettingsAdapter(mod=mod)
    assert ad.mode == "module"
    assert ad._save_kw is True
    ad.update(sidetone_volume=77)
    # only the touched key is sent — untouched keys keep their
    # "absent until chosen" semantics
    assert mod.last == {"sidetone_volume": 77}
    assert mod.data["sidetone_volume"] == 77


def test_adapter_detects_positional_save_style():
    mod = _PosSaveModule()
    ad = B.SettingsAdapter(mod=mod)
    assert ad.mode == "module"
    assert ad._save_kw is False
    ad.update(sidetone_volume=42)
    assert mod.last["sidetone_volume"] == 42


def test_adapter_json_fallback_roundtrip(tmp_path):
    p = tmp_path / "cfg.json"
    ad = B.SettingsAdapter(path=str(p))
    assert ad.mode == "json"
    ad.update(sidetone_volume=61)
    assert ad.read() == {"sidetone_volume": 61}


# ── sidetone_mode folds bools into the vocabulary ───────────────────────────

@pytest.mark.parametrize("old,new,want", [
    # the bug: a stored "auto" made every toggle choice _SKIP, so the pick
    # never survived a restart
    ("auto", True, "on"),
    ("auto", False, "off"),
    ("on", True, "on"),
    ("off", False, "off"),
    ("AUTO", True, "ON"),            # case convention follows the stored value
    ("auto", "auto", "auto"),        # explicit auto passes through
    ("on", "bluetooth", B._SKIP),    # unknown words are dropped
    ("on", 42, B._SKIP),             # non-bool non-str dropped
])
def test_sidetone_mode_fit(old, new, want):
    ad = B.SettingsAdapter(memory=True)
    assert ad._fit("sidetone_mode", old, new) == want


# ── live hardware EQ events (earcup button) ─────────────────────────────────

@pytest.mark.parametrize("byte,mode", [(0x07, "game"), (0x08, "music"),
                                       (0x09, "movie"), (0xFF, "custom")])
def test_norm_eq_maps_hardware_bytes(byte, mode):
    # The property values are NOT 0-based indices: 0x09 is movie, and the old
    # branch would have answered "unknown" for every real value.
    assert B.norm_eq(byte) == mode


def test_norm_eq_legacy_index_still_works():
    # Old settings files could store the EQ as an index 0..3 in the PRE-reorder
    # order (game, music, movie, custom) — must not shift with the tile order.
    assert B.norm_eq(0) == "game"
    assert B.norm_eq(1) == "music"
    assert B.norm_eq(42) is None


class _Recorder:
    """Stands in for _emit so tests never need a running event loop."""

    def __init__(self):
        self.calls = []

    def __call__(self, sig, *args):
        self.calls.append((sig, args))


def _backend_with_recorder():
    b = B.HeadsetBackend(demo=B.DemoCore())
    rec = _Recorder()
    b._emit = rec
    return b, rec


def test_eq_event_applies_hardware_change():
    b, rec = _backend_with_recorder()
    b._eq = "movie"
    b._w_eq_event(0x08)                       # earcup button -> music
    assert b._eq == "music"
    # PyQt6 hands out a fresh bound object per access, so compare with ==
    assert any(sig == b.eq_mode and args == ("music",) for sig, args in rec.calls)
    # and the status strip confirms it, the way a GUI write does
    assert any(sig == b.result and args[0] == "eq" for sig, args in rec.calls)


def test_eq_event_dedups_repeated_broadcasts():
    # The device re-broadcasts the same state ~every 2 s; only real changes
    # may emit.
    b, rec = _backend_with_recorder()
    b._eq = "music"
    b._w_eq_event(0x08)
    b._w_eq_event(0x08)
    b._w_eq_event(0x08)
    assert rec.calls == []


def test_eq_event_respects_write_grace():
    # A notification that raced a just-made GUI choice must not win.
    import time
    b, rec = _backend_with_recorder()
    b._eq = "music"
    b._touched["eq"] = time.monotonic()
    b._w_eq_event(0x07)                       # stale "game" report
    assert b._eq == "music"
    assert rec.calls == []


def test_eq_event_ignores_unknown_byte():
    b, rec = _backend_with_recorder()
    b._eq = "music"
    b._w_eq_event(0x42)
    assert b._eq == "music"
    assert rec.calls == []