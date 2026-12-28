"""Hardware backend for the headset app.

THE RULE: `core` (synchronous hidraw I/O) and `settings` are only ever touched on
ONE worker thread ("headset-io"). Importing them, probing their signatures,
polling, writing, persisting: all of it. The GUI thread only enqueues jobs and
receives Qt signals. `CoreAdapter.call` raises if it is ever reached from any
other thread, so a mistake fails loudly instead of freezing the window.

Because the exact signatures in core.py are not guaranteed, the adapter is
introspecting and fail-closed:
  * only the documented function names are callable (allow-list); nothing else
    in core is ever reached;
  * each setter's argument style (bool / int / str, index vs name) is read from
    `inspect.signature`; a setter it cannot map safely is marked "unsupported"
    and never called;
  * return values go through tolerant normalisers (dict / tuple / int / object).
The Device page prints the resulting contract, so a wrong guess is visible.

Hardware-side changes (earcup buttons) arrive as unsolicited `0x02` reports the
instant they happen. A dedicated reader thread picks those up and hands them
through the same worker queue — state changes still happen on ONE thread — so
the UI flips within milliseconds instead of waiting for the slow poll. The poll
stays as a fallback.

Drags (colour, sidetone level) are coalesced by key and rate-limited, so only
the latest value reaches the hardware.
"""

from __future__ import annotations

import glob
import importlib
import inspect
import json
import os
import random
import select
import sys
import tempfile
import threading
import time
from collections import OrderedDict

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from . import fx

EQ_ORDER = fx.EQ_MODES                       # tile order: music, custom, game, movie
# Old settings files stored the EQ as an index into the pre-reorder order; keep
# it frozen so legacy values keep decoding the way they were written.
EQ_LEGACY_ORDER = ("game", "music", "movie", "custom")

# The headset broadcasts unsolicited 0x02 reports; the EQ property is 0x13 and
# its preset values are NOT 0-based indices (mirrors core.EQ_MODES):
EQ_PROP = 0x13
EQ_BYTES = {0x07: "game", 0x08: "music", 0x09: "movie", 0xFF: "custom"}
_VIDPID = "0003:00001532:00000574"           # Razer Barracuda X Chroma dongle

READS = ("get_battery_detailed", "get_eq", "get_lights_state", "get_sidetone_volume",
         "get_link_state", "get_firmware_version")
WRITES = ("set_eq", "set_lights_on", "set_lights_off", "set_sidetone", "set_sidetone_volume",
          "set_color")
ALLOWED = frozenset(READS + WRITES)          # nothing else in core is ever called

SETTINGS_KEYS = ("sidetone_volume", "sidetone_mode", "lights_on", "color_hex", "eq_mode")

POLL_LINK_MS = 5000          # also the retry cadence while the headset is unreachable
POLL_SLOW_MS = 20000         # battery + state re-read (the headset's own buttons can change it)
WRITE_GRACE_S = 4.0          # a polled value never overwrites what the user just set


class BackendError(Exception):
    """A call the adapter refuses or cannot map (not a hardware fault)."""


# ═════════════════════════════ worker thread ═════════════════════════════


class _Job:
    __slots__ = ("fn", "args", "at")

    def __init__(self, fn, args, at):
        self.fn, self.args, self.at = fn, args, at


class Worker:
    """One daemon thread, one condition variable. A job submitted under a key that
    is already pending REPLACES it (latest value wins); `gap` spaces repeats of the
    same key so a fast drag cannot flood the device."""

    def __init__(self):
        self._cv = threading.Condition()
        self._jobs: "OrderedDict[object, _Job]" = OrderedDict()
        self._last: dict = {}
        self._stop = False
        self._seq = 0
        self.thread = threading.Thread(target=self._run, name="headset-io", daemon=True)

    def start(self):
        self.thread.start()

    def submit(self, key, fn, *args, gap: float = 0.0):
        with self._cv:
            if key is None:
                self._seq += 1
                key = ("job", self._seq)
            now = time.monotonic()
            at = max(now, self._last.get(key, 0.0) + gap) if gap else now
            self._jobs[key] = _Job(fn, args, at)
            self._cv.notify()

    def stop(self, join_s: float = 0.25):
        with self._cv:
            self._stop = True
            self._jobs.clear()
            self._cv.notify_all()
        if self.thread.is_alive() and threading.current_thread() is not self.thread:
            self.thread.join(join_s)         # may be inside a blocking read: it is a daemon

    def _run(self):
        while True:
            with self._cv:
                while True:
                    if self._stop:
                        return
                    now = time.monotonic()
                    key = next((k for k, j in self._jobs.items() if j.at <= now), None)
                    if key is not None:
                        job = self._jobs.pop(key)
                        break
                    nxt = min((j.at for j in self._jobs.values()), default=None)
                    self._cv.wait(None if nxt is None else max(0.0, nxt - now))
            try:
                job.fn(*job.args)
            except BaseException:            # a job must never kill the loop
                pass
            finally:
                self._last[key] = time.monotonic()


# ═════════════════════════════ tolerant normalisers ═════════════════════════════
# Pure functions: what core returns -> what the UI needs. None = "not understood".


def _fields(raw) -> dict | None:
    if isinstance(raw, dict):
        return {str(k).lower(): v for k, v in raw.items()}
    if hasattr(raw, "_asdict"):
        return {str(k).lower(): v for k, v in raw._asdict().items()}
    if not isinstance(raw, (int, float, str, bytes, bool, tuple, list, type(None))) and hasattr(raw, "__dict__"):
        return {str(k).lower(): v for k, v in vars(raw).items()}
    return None


def _pick(raw, keys):
    d = _fields(raw)
    if d is None:
        return None
    for k in keys:
        if k in d:
            return d[k]
    return None


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.strip().rstrip("%"))
        except ValueError:
            return None
    return None


def _truthy(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("on", "true", "yes", "1", "enabled", "enable"):
            return True
        if s in ("off", "false", "no", "0", "disabled", "disable"):
            return False
    return None


def _charging_from_text(s: str):
    s = s.lower()
    if "discharg" in s or "not charg" in s or "unplug" in s:
        return False
    if "charg" in s or "plugged" in s:
        return True
    return None


def norm_battery(raw):
    """-> (percent 0..100 | None, charging bool | None)."""
    pct = chg = None
    frac = False
    d = _fields(raw)
    if d is not None:
        p = _pick(raw, ("percent", "percentage", "pct", "level", "capacity", "battery",
                        "battery_percent", "soc", "charge_percent"))
        pct = _num(p)
        frac = isinstance(p, float)
        for k in ("charging", "is_charging", "charge", "charger", "plugged", "ac", "usb", "status", "state"):
            if k in d:
                v = d[k]
                chg = _charging_from_text(v) if isinstance(v, str) else _truthy(v)
                if chg is not None:
                    break
    elif isinstance(raw, (tuple, list)):
        for v in raw:
            if isinstance(v, bool):
                chg = v if chg is None else chg
            elif isinstance(v, (int, float)) and pct is None:
                pct = float(v)
                frac = isinstance(v, float)
            elif isinstance(v, str) and chg is None:
                chg = _charging_from_text(v)
    else:
        pct = _num(raw)
        frac = isinstance(raw, float)
    if pct is not None:
        if frac and 0.0 < pct <= 1.0:            # 0.72 means 72 %
            pct *= 100.0
        if not 0.0 <= pct <= 100.0:
            pct = None
    return pct, chg


def norm_eq(raw):
    """-> 'game' | 'music' | 'movie' | 'custom' | None."""
    v = raw
    if _fields(raw) is not None:
        v = _pick(raw, ("mode", "eq", "preset", "name", "value", "profile"))
    elif isinstance(raw, (tuple, list)) and raw:
        v = raw[0]
    if isinstance(v, str):
        s = v.strip().lower()
        return next((m for m in EQ_ORDER if m in s), None)
    if isinstance(v, int) and not isinstance(v, bool):
        m = EQ_BYTES.get(v)                    # hardware preset value (0x07/08/09/FF)
        if m is not None:
            return m
        if 0 <= v < len(EQ_LEGACY_ORDER):     # legacy index format from old settings
            return EQ_LEGACY_ORDER[v]
    return None


def norm_lights(raw):
    """-> bool | None."""
    if _fields(raw) is not None:
        raw = _pick(raw, ("on", "enabled", "lights", "state", "lights_on", "active", "value"))
    return _truthy(raw)


def norm_link(raw):
    """-> 'wireless' (2.4 GHz) | 'bluetooth' | None. Per core: 1 = 2.4 GHz, 0 = Bluetooth."""
    v = raw
    if _fields(raw) is not None:
        v = _pick(raw, ("link", "state", "mode", "connection", "link_state", "value"))
    if isinstance(v, bool):
        return "wireless" if v else "bluetooth"
    if isinstance(v, (int, float)):
        return "wireless" if v == 1 else "bluetooth" if v == 0 else None
    if isinstance(v, str):
        s = v.lower()
        if "blue" in s or s.strip() in ("bt", "ble"):
            return "bluetooth"
        if any(t in s for t in ("2.4", "wireless", "dongle", "usb", "rf", "hyperspeed")):
            return "wireless"
        return norm_link(int(s)) if s.strip().isdigit() else None
    return None


def norm_volume(raw):
    """-> int | None."""
    v = raw
    if _fields(raw) is not None:
        v = _pick(raw, ("volume", "level", "value", "sidetone", "sidetone_volume"))
    elif isinstance(raw, (tuple, list)) and raw:
        v = raw[0]
    n = _num(v)
    return None if n is None else int(round(n))


def norm_fw(raw):
    """-> short string | None."""
    v = raw
    if _fields(raw) is not None:
        v = _pick(raw, ("version", "fw", "firmware", "firmware_version"))
    if isinstance(v, bytes):
        v = v.decode("ascii", "replace")
    if isinstance(v, (tuple, list)) and v and all(isinstance(x, int) for x in v):
        v = ".".join(str(x) for x in v)
    if v is None or isinstance(v, bool):
        return None
    s = str(v).strip()
    return s[:24] if s else None


# ═════════════════════════════ signature introspection ═════════════════════════════


class Plan:
    """How one core function will be called. status: ok | assumed | unsupported | missing."""

    __slots__ = ("name", "status", "sig", "call", "conv")

    def __init__(self, name, status, sig="", call="", conv=None):
        self.name, self.status, self.sig, self.call, self.conv = name, status, sig, call, conv

    @property
    def usable(self) -> bool:
        return self.status in ("ok", "assumed")


def _sig_info(fn):
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return None
    params = list(sig.parameters.values())
    pos = [p for p in params if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    req = [p for p in pos if p.default is p.empty]
    kwreq = [p for p in params if p.kind is p.KEYWORD_ONLY and p.default is p.empty]
    var = any(p.kind is p.VAR_POSITIONAL for p in params)
    return pos, req, kwreq, var, str(sig)


def _ann(p) -> str:
    a = p.annotation
    if a is inspect.Parameter.empty:
        return ""
    return (a if isinstance(a, str) else getattr(a, "__name__", str(a))).lower()


def _get(core, name):
    fn = getattr(core, name, None)
    return fn if callable(fn) else None


def _plan_noargs(core, name) -> Plan:
    fn = _get(core, name)
    if fn is None:
        return Plan(name, "missing", "", "not found in core")
    info = _sig_info(fn)
    if info is None:
        return Plan(name, "assumed", "(?)", f"{name}()", lambda: ())
    _pos, req, kwreq, _var, s = info
    if req or kwreq:
        return Plan(name, "unsupported", s, "needs arguments: not called")
    return Plan(name, "ok", s, f"{name}()", lambda: ())


def _plan_eq(core) -> Plan:
    name, fn = "set_eq", _get(core, "set_eq")
    if fn is None:
        return Plan(name, "missing", "", "not found in core")
    info = _sig_info(fn)
    if info is None:
        return Plan(name, "assumed", "(?)", "set_eq('<mode>')", lambda m: (m,))
    pos, req, kwreq, var, s = info
    if kwreq or len(req) > 1 or (not pos and not var):
        return Plan(name, "unsupported", s, "cannot map one mode argument: not called")
    a = _ann(pos[0]) if pos else ""
    if "int" in a:
        return Plan(name, "assumed", s, "set_eq(index in game, music, movie, custom)",
                    lambda m: (EQ_ORDER.index(m),))
    return Plan(name, "ok" if a == "str" else "assumed", s, "set_eq('<mode>')", lambda m: (m,))


def _plan_sidetone(core) -> Plan:
    name, fn = "set_sidetone", _get(core, "set_sidetone")
    if fn is None:
        return Plan(name, "missing", "", "not found in core")
    info = _sig_info(fn)
    if info is None:
        return Plan(name, "assumed", "(?)", "set_sidetone(True/False)", lambda on: (bool(on),))
    pos, req, kwreq, _var, s = info
    if not pos or kwreq or len(req) > 1:
        return Plan(name, "unsupported", s, "no on/off argument to map: not called")
    p = pos[0]
    a, d = _ann(p), p.default
    if a == "bool" or isinstance(d, bool):
        kind, st = "bool", "ok"
    elif "int" in a or (isinstance(d, int) and not isinstance(d, bool)):
        kind, st = "int", "ok"
    elif "str" in a or isinstance(d, str):
        kind, st = "str", "ok"
    else:
        kind, st = ("str" if p.name.lower() == "mode" else "bool"), "assumed"
    conv = {"bool": lambda on: (bool(on),), "int": lambda on: (1 if on else 0,),
            "str": lambda on: ("on" if on else "off",)}[kind]
    call = {"bool": "set_sidetone(True/False)", "int": "set_sidetone(1/0)",
            "str": "set_sidetone('on'/'off')"}[kind]
    return Plan(name, st, s, call, conv)


def _plan_volume(core) -> Plan:
    name, fn = "set_sidetone_volume", _get(core, "set_sidetone_volume")
    if fn is None:
        return Plan(name, "missing", "", "not found in core")
    info = _sig_info(fn)
    if info is None:
        return Plan(name, "assumed", "(?)", "set_sidetone_volume(int)", lambda v: (int(v),))
    pos, req, kwreq, _var, s = info
    if not pos or kwreq or len(req) > 1:
        return Plan(name, "unsupported", s, "cannot map one level argument: not called")
    return Plan(name, "ok", s, "set_sidetone_volume(int)", lambda v: (int(v),))


def _plan_color(core) -> Plan:
    name, fn = "set_color", _get(core, "set_color")
    if fn is None:
        return Plan(name, "missing", "", "not found in core")
    info = _sig_info(fn)
    if info is None:
        return Plan(name, "assumed", "(?)", "set_color(r, g, b)", lambda r, g, b: (r, g, b))
    pos, req, kwreq, _var, s = info
    if kwreq:
        return Plan(name, "unsupported", s, "keyword-only arguments: not called")
    if len(pos) >= 3 and len(req) <= 3:
        return Plan(name, "ok", s, "set_color(r, g, b)", lambda r, g, b: (r, g, b))
    if len(pos) == 1 and len(req) <= 1:
        a = _ann(pos[0])
        if a == "str":
            return Plan(name, "assumed", s, "set_color('#rrggbb')", lambda r, g, b: ("#%02x%02x%02x" % (r, g, b),))
        if any(t in a for t in ("tuple", "list", "sequence")):
            return Plan(name, "assumed", s, "set_color((r, g, b))", lambda r, g, b: ((r, g, b),))
    return Plan(name, "unsupported", s, "cannot map an RGB argument: not called")


class CoreAdapter:
    """Allow-listed, signature-aware access to `core`. Worker thread only."""

    def __init__(self, core, owner: threading.Thread):
        self.core = core
        self._owner = owner
        self.plans: dict = {}
        for n in READS + ("set_lights_on", "set_lights_off"):
            self.plans[n] = _plan_noargs(core, n)
        self.plans["set_eq"] = _plan_eq(core)
        self.plans["set_sidetone"] = _plan_sidetone(core)
        self.plans["set_sidetone_volume"] = _plan_volume(core)
        self.plans["set_color"] = _plan_color(core)
        self.vol_range = self._detect_volume_range()
        self.vol_range_note = ("detected from core" if self.vol_range != (0, 100) else "assumed 0 to 100")

    def _detect_volume_range(self):
        lo, hi = 0, 100
        for n in dir(self.core):
            v = getattr(self.core, n, None)
            if isinstance(v, bool) or not isinstance(v, int):
                continue
            u = n.upper()
            if "SIDETONE" in u and ("MAX" in u):
                hi = v
            elif "SIDETONE" in u and ("MIN" in u):
                lo = v
        return (lo, hi) if hi > lo else (0, 100)

    def usable(self, name) -> bool:
        p = self.plans.get(name)
        return p is not None and p.usable

    def call(self, name, *values):
        if name not in ALLOWED:
            raise BackendError(f"{name} is not on the allow-list")
        plan = self.plans.get(name)
        if plan is None or not plan.usable:
            raise BackendError(f"{name}: {plan.call if plan else 'unknown'}")
        if threading.current_thread() is not self._owner:
            raise RuntimeError(f"core.{name} reached from {threading.current_thread().name}, "
                               "not the headset-io thread")
        return getattr(self.core, name)(*plan.conv(*values))

    def report_rows(self):
        return [(n, self.plans[n].status, self.plans[n].sig, self.plans[n].call)
                for n in READS + WRITES]


# ═════════════════════════════ persistence ═════════════════════════════

_LOAD_NAMES = ("load", "load_settings", "load_config", "read_settings", "get_settings")
_SAVE_NAMES = ("save", "save_settings", "save_config", "write_settings")
_SKIP = object()


def _accepts(fn, n_required: int) -> bool:
    info = _sig_info(fn)
    if info is None:
        return False
    pos, req, kwreq, var, _s = info
    return not kwreq and len(req) <= n_required and (len(pos) >= n_required or var)


def _has_var_kw(fn) -> bool:
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.kind is p.VAR_KEYWORD for p in params)


class SettingsAdapter:
    """Reads and updates the five documented keys. settings.py is the canonical
    module — its load()/save() own the defaults, clamping and the sidetone_mode
    vocabulary — so the adapter detects whichever save() calling style settings.py
    actually uses (save(dict) or save(**changes)) and speaks it, instead of always
    dropping to raw-JSON editing. Only when no recognisable pair is found does it
    edit the JSON file in place (atomic replace, every other key preserved).
    Worker thread only."""

    def __init__(self, mod=None, path: str = None, memory: bool = False):
        self.path = path or os.path.expanduser(
            os.environ.get("BARRACUDA_GUI_SETTINGS", "~/.config/barracuda-gui.json"))
        self.mode, self.note = "json", ""
        self._mem = {} if memory else None
        self._load_fn = self._save_fn = None
        self._save_kw = False
        if memory:
            self.mode, self.note = "memory", "demo: nothing is written to disk"
        elif mod is not None:
            self._detect(mod)
        if self.mode == "json":
            why = "settings module not found" if mod is None else "settings API not recognised"
            self.note = f"JSON file {self.path} ({why})"

    def _detect(self, mod):
        load = next((getattr(mod, n) for n in _LOAD_NAMES
                     if callable(getattr(mod, n, None)) and _accepts(getattr(mod, n), 0)), None)
        save, style = None, None
        for n in _SAVE_NAMES:
            fn = getattr(mod, n, None)
            if not callable(fn):
                continue
            info = _sig_info(fn)
            if info is None:
                continue
            pos, req, kwreq, _var, _s = info
            if kwreq:
                continue
            if len(pos) >= 1 and len(req) <= 1:
                save, style = fn, "pos"            # save(dict)
                break
            if not pos and not req and _has_var_kw(fn):
                save, style = fn, "kw"             # save(**changes) — settings.py
                break
        if load and save:
            self._load_fn, self._save_fn = load, save
            self._save_kw = style == "kw"
            self.mode = "module"
            self.note = (f"settings.{load.__name__}() and settings.{save.__name__}("
                        f"{'**' if self._save_kw else ''}dict)")

    # ── read ──
    def read(self) -> dict:
        if self.mode == "memory":
            return dict(self._mem)
        if self.mode == "module":
            try:
                d = self._load_fn()
                if isinstance(d, dict):
                    return dict(d)
                raise TypeError(f"returned {type(d).__name__}")
            except Exception as e:
                self._fall_back(f"load failed ({type(e).__name__}: {e})")
        return self._read_json()

    def _read_json(self) -> dict:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _fall_back(self, why: str):
        self.mode = "json"
        self.note = f"JSON file {self.path} ({why})"

    # ── write ──
    def update(self, **kv) -> str | None:
        """Merge into the stored settings. Returns None on success, else an error text."""
        kv = {k: v for k, v in kv.items() if k in SETTINGS_KEYS and v is not None}
        if not kv:
            return None
        cur = self.read()
        changes = {}
        for k, v in kv.items():
            fitted = self._fit(k, cur.get(k), v)
            if fitted is not _SKIP:
                changes[k] = fitted
                cur[k] = fitted
        try:
            if self.mode == "memory":
                self._mem = cur
            elif self.mode == "module":
                try:
                    if self._save_kw:
                        # settings.py merges **changes into the stored file and
                        # applies its own validation/clamping on the way in; only
                        # the touched keys are sent, so untouched keys keep their
                        # "absent until chosen" semantics.
                        self._save_fn(**changes)
                    else:
                        self._save_fn(cur)
                except Exception as e:
                    self._fall_back(f"save failed ({type(e).__name__}: {e})")
                    self._write_json(cur)
            else:
                self._write_json(cur)
        except Exception as e:
            return f"{type(e).__name__}: {e}"
        return None

    def _write_json(self, d: dict):
        folder = os.path.dirname(self.path) or "."
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".barracuda-gui.", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=2)
                f.write("\n")
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    @staticmethod
    def _fit(key, old, new):
        """Store `new` in the style the file already uses."""
        if key == "color_hex":
            h = fx.normalize_hex(new)
            if h is None:
                return _SKIP
            if isinstance(old, str) and old and not old.startswith("#"):
                h = h[1:]
            return h.upper() if isinstance(old, str) and old.strip("#").isupper() else h
        if key == "lights_on":
            return int(bool(new)) if isinstance(old, int) and not isinstance(old, bool) else bool(new)
        if key == "eq_mode":
            if isinstance(old, int) and not isinstance(old, bool):
                return EQ_ORDER.index(new) if new in EQ_ORDER else _SKIP
            if isinstance(old, str) and old[:1].isupper():
                return str(new).capitalize()
            return new
        if key == "sidetone_volume":
            return int(new)
        if key == "sidetone_mode":
            # settings.py is canonical: the stored value is a string from its
            # SIDETONE_MODES ("auto" | "on" | "off"), never a bool. The toggle
            # hands us a bool, so fold it into the vocabulary — skipping when the
            # stored value was "auto" (the old behaviour) meant the choice never
            # survived a restart. "auto" itself passes through and persists.
            if isinstance(new, bool):
                word = "on" if new else "off"
            elif isinstance(new, str):
                word = new.strip().lower()
            else:
                return _SKIP
            if word not in ("auto", "on", "off"):      # settings.SIDETONE_MODES
                return _SKIP
            if isinstance(old, str) and old.isupper() and word in ("on", "off"):
                return word.upper()
            return word
        return _SKIP


def read_sidetone_on(stored):
    """settings sidetone_mode -> True | False | None (vocabulary not recognised)."""
    if isinstance(stored, bool):
        return stored
    if isinstance(stored, str) and stored.strip().lower() in ("on", "off"):
        return stored.strip().lower() == "on"
    return None


# ═════════════════════════════ locating the project's package ═════════════════════════════


def candidate_roots() -> list:
    here = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))     # <gui>/headset
    roots = []
    env = os.environ.get("HEADSET_BACKEND_ROOT")
    if env:
        roots.append(os.path.expanduser(env))
    roots.append(os.path.normpath(os.path.join(here, "..", "..", "headset")))
    roots.append(os.path.expanduser(
        "~/Desktop/Reverse-Engineering-Workspaces/Peripherals/Gaming-Peripheral-Controllers/headset"))
    roots.append(here)
    seen, out = set(), []
    for r in roots:
        r = os.path.realpath(r)
        if r not in seen and os.path.isdir(r):
            seen.add(r)
            out.append(r)
    return out


def _inside(mod, root) -> bool:
    f = getattr(mod, "__file__", None)
    return bool(f) and os.path.realpath(f).startswith(os.path.realpath(root) + os.sep)


def load_backend():
    """-> (core module, settings module or None, where). Raises BackendError."""
    notes = []
    for root in candidate_roots():
        pkg_core = os.path.join(root, "headset", "core.py")
        flat_core = os.path.join(root, "core.py")
        try:
            if os.path.isfile(pkg_core):
                if root not in sys.path:
                    sys.path.insert(0, root)
                core = importlib.import_module("headset.core")
                if not _inside(core, root):
                    notes.append(f"{root}: headset.core resolved to {getattr(core, '__file__', '?')}")
                    continue
                try:
                    settings = importlib.import_module("headset.settings")
                except Exception:
                    settings = None
                return core, settings, os.path.join(root, "headset")
            if os.path.isfile(flat_core):
                if root not in sys.path:
                    sys.path.insert(0, root)
                core = importlib.import_module("core")
                if not _inside(core, root):
                    notes.append(f"{root}: core resolved to {getattr(core, '__file__', '?')}")
                    continue
                try:
                    settings = importlib.import_module("settings")
                    if not _inside(settings, root):
                        settings = None
                except Exception:
                    settings = None
                return core, settings, root
        except BaseException as e:           # includes SystemExit from a script-style module
            notes.append(f"{root}: {type(e).__name__}: {e}")
    where = ", ".join(candidate_roots()) or "no candidate folders exist"
    raise BackendError("headset core.py not found (looked in " + where + ")"
                       + ("; " + "; ".join(notes) if notes else ""))


# ═════════════════════════════ hardware event listener ═════════════════════════════


def _find_hidraw_node():
    """Same discovery as headset.device.find_hidraw, kept local so the reader
    thread never depends on the GUI's import path being wired up."""
    for path in glob.glob("/sys/class/hidraw/hidraw*/device/uevent"):
        try:
            with open(path) as f:
                if _VIDPID in f.read():
                    return "/dev/" + path.split("/")[-3]
        except OSError:
            continue
    return None


# ═════════════════════════════ demo core ═════════════════════════════


class DemoCore:
    """In-process stand-in with the same function names as headset.core."""

    def __init__(self, frozen=False, charging=False, bluetooth=False, offline=False,
                 lights=True, eq="music"):
        self._frozen = frozen
        self._offline = offline
        self._lock = threading.Lock()
        self._st = {"battery": 72, "charging": charging, "link": 0 if bluetooth else 1,
                    "eq": eq, "lights": lights, "vol": 40, "side": False}
        self.log = []

    def _io(self, what):
        if not self._frozen:
            time.sleep(random.uniform(0.02, 0.07))     # real hidraw is not instant
        if self._offline:
            raise OSError(19, "No such device (demo, offline)")
        self.log.append(what)

    def get_battery_detailed(self):
        self._io("get_battery_detailed")
        return {"percent": self._st["battery"], "charging": self._st["charging"]}

    def get_eq(self) -> str:
        self._io("get_eq")
        return self._st["eq"]

    def set_eq(self, mode: str):
        self._io("set_eq")
        self._st["eq"] = mode

    def get_lights_state(self) -> bool:
        self._io("get_lights_state")
        return self._st["lights"]

    def set_lights_on(self):
        self._io("set_lights_on")
        self._st["lights"] = True

    def set_lights_off(self):
        self._io("set_lights_off")
        self._st["lights"] = False

    def set_sidetone(self, enabled: bool):
        self._io("set_sidetone")
        self._st["side"] = bool(enabled)

    def get_sidetone_volume(self) -> int:
        self._io("get_sidetone_volume")
        return self._st["vol"]

    def set_sidetone_volume(self, level: int):
        self._io("set_sidetone_volume")
        self._st["vol"] = int(level)

    def set_color(self, r: int, g: int, b: int):
        self._io("set_color")
        self._st["color"] = (r, g, b)

    def get_link_state(self) -> int:
        self._io("get_link_state")
        return self._st["link"]

    def get_firmware_version(self) -> str:
        self._io("get_firmware_version")
        return "0.0.0-demo"


# ═════════════════════════════ Qt-facing backend ═════════════════════════════


class HeadsetBackend(QObject):
    """GUI-thread facade. Methods only enqueue work; results come back as signals
    (always delivered on the GUI thread)."""

    connection = pyqtSignal(bool, str)        # online, detail
    battery = pyqtSignal(object, bool)        # percent | None, charging
    eq_mode = pyqtSignal(str)
    lights = pyqtSignal(bool)
    color = pyqtSignal(str)                   # stored colour (the headset cannot report it)
    sidetone = pyqtSignal(bool, int)          # enabled, level 0..100 (UI scale)
    link = pyqtSignal(object)                 # 'wireless' | 'bluetooth' | None
    firmware = pyqtSignal(str)
    result = pyqtSignal(str, bool, str)       # op, ok, message
    report = pyqtSignal(object)               # backend contract for the Device page

    def __init__(self, demo: DemoCore = None, frozen: bool = False, default_color: str = "#44d62c",
                 demo_color: str = "#7b5cff", parent=None):
        super().__init__(parent)
        self.is_demo = demo is not None
        self._demo = demo
        self._frozen = frozen
        self._default_color = default_color
        self._demo_color = demo_color
        self.worker = Worker()
        self.adapter: CoreAdapter | None = None
        self.store: SettingsAdapter | None = None
        self._where = "demo" if self.is_demo else ""
        # worker-thread state
        self._online = None
        self._detail = ""
        self._fw = None
        self._eq = None
        self._lights = None
        self._side_on = False
        self._side_level = 40
        self._touched: dict = {}
        self._fail_at: dict = {}
        self._last_error = ""
        self._dead = False
        self._listener_stop = threading.Event()
        self._listener_thread = None
        # GUI-thread snapshot for pages that are built after the first signals
        self.snap = {"online": None, "detail": "connecting", "pct": None, "charging": False,
                     "eq": None, "lights": None, "color": demo_color if self.is_demo else default_color,
                     "side_on": False, "side": 40, "link": None, "fw": None}
        self._wire_snapshot()
        self._t_link = QTimer(self)
        self._t_link.setInterval(POLL_LINK_MS)
        self._t_link.timeout.connect(self._tick_link)
        self._t_slow = QTimer(self)
        self._t_slow.setInterval(POLL_SLOW_MS)
        self._t_slow.timeout.connect(self._tick_slow)

    # ── snapshot (GUI thread) ──
    def _wire_snapshot(self):
        self.connection.connect(self._snap_connection)
        self.battery.connect(self._snap_battery)
        self.eq_mode.connect(self._snap_eq)
        self.lights.connect(self._snap_lights)
        self.color.connect(self._snap_color)
        self.sidetone.connect(self._snap_sidetone)
        self.link.connect(self._snap_link)
        self.firmware.connect(self._snap_fw)

    def _snap_connection(self, ok, detail):
        self.snap.update(online=ok, detail=detail)

    def _snap_battery(self, pct, charging):
        self.snap.update(pct=pct, charging=charging)

    def _snap_eq(self, mode):
        self.snap["eq"] = mode

    def _snap_lights(self, on):
        self.snap["lights"] = on

    def _snap_color(self, h):
        self.snap["color"] = h

    def _snap_sidetone(self, on, level):
        self.snap.update(side_on=on, side=level)

    def _snap_link(self, kind):
        self.snap["link"] = kind

    def _snap_fw(self, fw):
        self.snap["fw"] = fw

    # ── lifecycle (GUI thread) ──
    def start(self):
        self.worker.start()
        self.worker.submit("boot", self._w_boot)
        if not self._frozen:
            self._t_link.start()
            self._t_slow.start()

    def shutdown(self):
        self._dead = True
        self._listener_stop.set()
        self._t_link.stop()
        self._t_slow.stop()
        self.worker.stop()

    def refresh(self):
        self.worker.submit("sync", self._w_refresh)

    def _tick_link(self):
        self.worker.submit("poll-link", self._w_poll_link)

    def _tick_slow(self):
        self.worker.submit("poll-slow", self._w_poll_slow)

    # ── commands (GUI thread; each only enqueues) ──
    def set_eq(self, mode: str):
        if mode in EQ_ORDER:
            self.worker.submit("eq", self._w_set_eq, mode)

    def set_lights(self, on: bool):
        self.worker.submit("lights", self._w_set_lights, bool(on))

    def set_color(self, hex_color: str, final: bool = True):
        h = fx.normalize_hex(hex_color)
        if h:
            self.worker.submit("color", self._w_set_color, h, bool(final), gap=0.09)

    def set_sidetone(self, on: bool):
        self.worker.submit("side-on", self._w_set_sidetone, bool(on))

    def set_sidetone_level(self, level: int, final: bool = True):
        self.worker.submit("side-vol", self._w_set_level, int(fx.clamp(level, 0, 100)), bool(final), gap=0.09)

    # ═════════════════ worker side (everything below runs on headset-io) ═════════════════

    def _emit(self, sig, *args):
        if self._dead:
            return
        try:
            sig.emit(*args)
        except RuntimeError:                      # the window is gone
            self._dead = True

    def _fail(self, op: str, message: str):
        """Failure toast, at most one per op every 2 s (a drag must not spam)."""
        now = time.monotonic()
        if now - self._fail_at.get(op, 0.0) > 2.0:
            self._fail_at[op] = now
            self._emit(self.result, op, False, message)

    def _set_online(self, ok: bool, detail: str) -> bool:
        changed = ok != self._online
        if changed or detail != self._detail:
            self._online, self._detail = ok, detail
            self._emit(self.connection, ok, detail)
        return changed

    def _w_boot(self):
        try:
            if self._demo is not None:
                core, smod, where = self._demo, None, "demo"
            else:
                core, smod, where = load_backend()
        except BackendError as e:
            self._last_error = str(e)
            self.store = SettingsAdapter(None)             # still show the last colour / profile
            self._publish_stored()
            self._emit(self.report, self._make_report(error=str(e)))
            self._set_online(False, "backend not found")
            self._fail("backend", str(e))
            return
        self._where = where
        self.adapter = CoreAdapter(core, threading.current_thread())
        self.store = SettingsAdapter(smod, memory=self.is_demo)
        self._publish_stored()
        self._emit(self.report, self._make_report())
        self._w_sync_all()
        if not self.is_demo:
            # Real-time path: the headset broadcasts its state as unsolicited
            # reports, so earcup-button changes reach the UI in milliseconds.
            self._listener_thread = threading.Thread(target=self._listener_loop,
                                                    name="headset-listen", daemon=True)
            self._listener_thread.start()

    def _w_refresh(self):
        if self.adapter is None:
            self._w_boot()
        else:
            self._w_sync_all()
            self._emit(self.report, self._make_report())

    # ── reading ──
    def _read(self, name):
        """-> (state, value): 'ok' | 'unsupported' | 'error'. Never raises.
        core returns None for failed reads; the normalisers pass None through and
        the pages render it as "—" (no data), never as a fake state."""
        a = self.adapter
        if a is None or not a.usable(name):
            return "unsupported", None
        try:
            return "ok", a.call(name)
        except BackendError:
            return "unsupported", None
        except Exception as e:
            self._last_error = f"{name}: {type(e).__name__}: {e}"
            return "error", self._hint(e)

    @staticmethod
    def _hint(e: Exception) -> str:
        if isinstance(e, PermissionError):
            return "permission denied on hidraw (udev rule?)"
        if isinstance(e, FileNotFoundError):
            return "device node not found"
        return f"{type(e).__name__}: {e}"

    def _publish_stored(self):
        """Show what the app last wrote straight away; hardware reads refine it."""
        d = self.store.read()
        if self.is_demo and not d.get("color_hex"):
            d["color_hex"] = self._demo_color
        mode = norm_eq(d.get("eq_mode"))
        if mode:
            self._eq = mode
            self._emit(self.eq_mode, mode)
        lt = norm_lights(d.get("lights_on"))
        if lt is not None:
            self._lights = lt
            self._emit(self.lights, lt)
        h = fx.normalize_hex(d.get("color_hex")) if isinstance(d.get("color_hex"), str) else None
        self._emit(self.color, h or (self._demo_color if self.is_demo else self._default_color))
        lo, hi = self.adapter.vol_range if self.adapter else (0, 100)
        raw = norm_volume(d.get("sidetone_volume"))
        if raw is not None:
            self._side_level = int(round(fx.clamp((raw - lo) * 100.0 / max(1, hi - lo), 0, 100)))
        on = read_sidetone_on(d.get("sidetone_mode"))
        self._side_on = bool(on)
        self._emit(self.sidetone, self._side_on, self._side_level)

    def _probe_name(self) -> str:
        return "get_link_state" if self.adapter.usable("get_link_state") else "get_battery_detailed"

    def _apply_link(self, raw):
        self._emit(self.link, norm_link(raw))

    def _apply_battery(self, raw):
        pct, chg = norm_battery(raw)
        self._emit(self.battery, pct, bool(chg))

    def _apply_eq(self, raw):
        m = norm_eq(raw)
        if m is not None and m != self._eq and not self._recent("eq"):
            self._eq = m
            self._emit(self.eq_mode, m)

    def _apply_lights(self, raw):
        v = norm_lights(raw)
        if v is not None and v != self._lights and not self._recent("lights"):
            self._lights = v
            self._emit(self.lights, v)

    def _apply_volume(self, raw):
        v = norm_volume(raw)
        if v is None or self._recent("side-vol"):
            return
        lo, hi = self.adapter.vol_range
        lvl = int(round(fx.clamp((v - lo) * 100.0 / max(1, hi - lo), 0, 100)))
        if lvl != self._side_level:
            self._side_level = lvl
            self._emit(self.sidetone, self._side_on, lvl)

    def _recent(self, key) -> bool:
        return time.monotonic() - self._touched.get(key, 0.0) < WRITE_GRACE_S

    def _go_offline(self, why: str):
        self._emit(self.battery, None, False)
        self._emit(self.link, None)
        self._set_online(False, why)

    def _w_sync_all(self):
        a = self.adapter
        if a is None:
            return
        got_any, err = False, ""
        for name, apply in (("get_link_state", self._apply_link),
                            ("get_battery_detailed", self._apply_battery),
                            ("get_eq", self._apply_eq),
                            ("get_lights_state", self._apply_lights),
                            ("get_sidetone_volume", self._apply_volume)):
            state, val = self._read(name)
            if state == "ok":
                got_any = True
                apply(val)
            elif state == "error":
                err = val
        if self._fw is None:
            state, val = self._read("get_firmware_version")
            if state == "ok":
                self._fw = norm_fw(val)
                if self._fw:
                    self._emit(self.firmware, self._fw)
        if got_any:
            self._set_online(True, "headset online")
        elif err:
            self._go_offline(err)
        else:
            self._set_online(False, "no readable functions in core")

    def _w_poll_link(self):
        a = self.adapter
        if a is None:
            return
        name = self._probe_name()
        state, val = self._read(name)
        if state == "error":
            self._go_offline(val)
            return
        if state == "ok":
            if self._online is not True:
                self._w_sync_all()
            elif name == "get_link_state":
                self._apply_link(val)

    def _w_poll_slow(self):
        if self.adapter is None or self._online is not True:
            return
        for name, apply in (("get_battery_detailed", self._apply_battery), ("get_eq", self._apply_eq),
                            ("get_lights_state", self._apply_lights),
                            ("get_sidetone_volume", self._apply_volume)):
            state, val = self._read(name)
            if state == "ok":
                apply(val)
            elif state == "error":
                self._go_offline(val)
                return

    # ── live hardware events ──
    def _listener_loop(self):
        """Dedicated reader thread. The headset broadcasts its state as
        unsolicited 0x02 reports — an earcup button press lands within
        milliseconds, and the device also re-broadcasts ~every 2 s, so all
        dedup happens downstream. This thread only decodes frames and pushes
        jobs into the worker queue; it never touches backend state itself."""
        while not self._dead and not self._listener_stop.is_set():
            node = _find_hidraw_node()
            if node is None:
                self._listener_stop.wait(2.0)
                continue
            try:
                fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                self._listener_stop.wait(2.0)
                continue
            try:
                while not self._dead and not self._listener_stop.is_set():
                    ready, _, _ = select.select([fd], [], [], 0.5)
                    if not ready:
                        continue
                    try:
                        data = os.read(fd, 64)
                    except BlockingIOError:
                        continue
                    except OSError:
                        break                       # node vanished: re-discover
                    if len(data) >= 14 and data[0] == 0x02 and data[10] == EQ_PROP:
                        self.worker.submit("eq-event", self._w_eq_event, data[13])
            finally:
                os.close(fd)

    def _w_eq_event(self, byte: int):
        """An unsolicited EQ report arrived — the earcup button just changed the
        mode. Same dedup and write-grace rules as the poll path, so a stale
        notification can never overwrite a setting the user just made."""
        mode = EQ_BYTES.get(byte)
        if mode is None or mode == self._eq or self._recent("eq"):
            return
        self._eq = mode
        self._emit(self.eq_mode, mode)
        self._emit(self.result, "eq", True, f"Headset: sound profile {fx.EQ_LABELS.get(mode, mode)}")

    # ── writing ──
    def _write(self, op: str, name: str, *values) -> bool:
        """One hardware write. Reports its own failure; returns success."""
        a = self.adapter
        if a is None:
            self._fail(op, self._last_error or "headset backend not loaded")
            return False
        try:
            a.call(name, *values)
            if self._online is not True:
                self._set_online(True, "headset online")
            return True
        except BackendError as e:
            self._fail(op, f"{e}")
        except Exception as e:
            self._last_error = f"{name}: {type(e).__name__}: {e}"
            self._fail(op, f"{self._hint(e)}")
            if isinstance(e, OSError):
                self._go_offline(self._hint(e))
        return False

    def _persist(self, **kv):
        err = self.store.update(**kv) if self.store else "settings unavailable"
        if err:
            self._fail("settings", f"Could not save {', '.join(kv)}: {err}")

    def _w_set_eq(self, mode: str):
        self._touched["eq"] = time.monotonic()
        if self._write("eq", "set_eq", mode):
            self._eq = mode
            self._persist(eq_mode=mode)
            self._emit(self.eq_mode, mode)
            self._emit(self.result, "eq", True, f"Sound profile: {fx.EQ_LABELS[mode]}")
        elif self._eq:
            self._emit(self.eq_mode, self._eq)

    def _w_set_lights(self, on: bool):
        self._touched["lights"] = time.monotonic()
        if self._write("lights", "set_lights_on" if on else "set_lights_off"):
            self._lights = on
            self._persist(lights_on=on)
            self._emit(self.lights, on)
            self._emit(self.result, "lights", True, "Earcup lighting on" if on else "Earcup lighting off")
        elif self._lights is not None:
            self._emit(self.lights, self._lights)

    def _w_set_color(self, hex_color: str, final: bool):
        r, g, b = fx.hex_rgb(hex_color)
        ok = self._write("color", "set_color", r, g, b)
        if final:
            if ok:
                self._persist(color_hex=hex_color)
                self._emit(self.result, "color", True, f"Colour {hex_color.upper()}")
            else:
                # Never persist a colour the headset did not receive: saved
                # settings, UI and hardware would all disagree, and the next
                # launch would "restore" a state the device never had. Keep the
                # stored colour and snap the UI back to it.
                stored = self.store.read().get("color_hex") if self.store else None
                h = fx.normalize_hex(stored) if isinstance(stored, str) else None
                self._emit(self.color, h or self._default_color)

    def _w_set_sidetone(self, on: bool):
        self._touched["side-on"] = time.monotonic()
        if self._write("sidetone", "set_sidetone", on):
            self._side_on = on
            self._persist(sidetone_mode=on)
            self._emit(self.sidetone, on, self._side_level)
            self._emit(self.result, "sidetone", True, "Sidetone on" if on else "Sidetone off")
        else:
            self._emit(self.sidetone, self._side_on, self._side_level)

    def _w_set_level(self, level: int, final: bool):
        self._touched["side-vol"] = time.monotonic()
        lo, hi = self.adapter.vol_range if self.adapter else (0, 100)
        dev = int(round(lo + level * (hi - lo) / 100.0))
        ok = self._write("sidetone", "set_sidetone_volume", dev)
        if final:
            self._side_level = level
            if ok:
                self._persist(sidetone_volume=dev)
                self._emit(self.result, "sidetone", True, f"Sidetone level {level}")
            self._emit(self.sidetone, self._side_on, level)

    # ── report for the Device page ──
    def _make_report(self, error: str = ""):
        a, st = self.adapter, self.store
        rows = a.report_rows() if a else []
        return {
            "source": "demo (in-process, no hardware)" if self.is_demo else (self._where or "not found"),
            "persistence": st.note if st else "—",
            "volume_range": (f"{a.vol_range[0]} to {a.vol_range[1]} ({a.vol_range_note})" if a else "—"),
            "rows": rows,
            "error": error,
            "python": sys.version.split()[0],
        }


def report_text(rep: dict) -> str:
    """Plain text for the clipboard (the Device page's Copy button)."""
    lines = ["Barracuda X Chroma control: backend report",
             f"python {rep.get('python', '?')}",
             f"source: {rep.get('source', '?')}",
             f"persistence: {rep.get('persistence', '?')}",
             f"sidetone level range: {rep.get('volume_range', '?')}"]
    if rep.get("error"):
        lines.append(f"error: {rep['error']}")
    for name, status, sig, call in rep.get("rows", []):
        lines.append(f"{name:<22} {status:<11} {sig or '-':<28} -> {call}")
    return "\n".join(lines)

