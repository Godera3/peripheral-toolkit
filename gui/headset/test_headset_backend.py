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