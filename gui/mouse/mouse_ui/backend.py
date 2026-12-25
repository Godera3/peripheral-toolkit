"""Backend seam: the only module that knows about D-Bus.

Pages talk to a `Backend` through normalised models and Qt signals. Two
implementations:

  DBusBackend  com.logitech.HIDppDaemon (session or system bus), async via
               QDBusPendingCallWatcher. Calls ONLY the documented methods
               (ALLOWED); object path, interface and argument types come from
               the daemon's own Introspect data, so nothing here depends on a
               guessed signature. A write whose argument types the GUI cannot
               marshal safely is refused, never approximated.
  DemoBackend  in-process fake payloads for --demo / --screenshot.

Hardware safety (an exploratory write once cleared this mouse's button map):
  * only the methods in ALLOWED are ever sent;
  * SetButtonMap sends the daemon's own map back with a single value changed,
    and only after the Buttons page has shown a confirmation;
  * an empty or all-unassigned map is refused here as well as in the UI.
"""

from __future__ import annotations

import copy
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any

from PyQt6.QtCore import QMetaType, QObject, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtDBus import (
    QDBusArgument, QDBusConnection, QDBusMessage, QDBusPendingCallWatcher,
    QDBusPendingReply, QDBusServiceWatcher,
)

from . import fx

SERVICE = "com.logitech.HIDppDaemon"
READS = ("GetBattery", "GetDPI", "GetDPIPresets", "GetMode", "GetProfiles",
         "GetButtons", "GetDeviceInfo")
WRITES = ("SetDPI", "SetDPIPersistent", "SetMode", "SetActiveProfile", "SetButtonMap")
ALLOWED = frozenset(READS + WRITES)
SIGNALS = ("BatteryChanged", "DPIChanged", "ModeChanged")
PATH_GUESSES = ("/com/logitech/HIDppDaemon", "/com/logitech/HIDpp", "/")

ZONES = ("left", "right", "middle", "back", "forward", "dpi")
ZONE_NAMES = {"left": "Left click", "right": "Right click", "middle": "Wheel click",
              "back": "Back", "forward": "Forward", "dpi": "DPI button"}


# ═════════════════════════════ models ═════════════════════════════


@dataclass
class ButtonEntry:
    key: str                 # zone id on the mouse hero
    label: str               # what the daemon calls this button
    action: str              # display text of the current assignment
    raw: Any = None          # the daemon's own value, echoed back on write
    choices: list = field(default_factory=list)   # [(display, raw)]


@dataclass
class Profile:
    index: int
    name: str
    dpi: int | None = None
    rate: int | None = None
    active: bool = False
    raw: Any = None


class BackendError(Exception):
    pass


# ═════════════════════════════ payload normalisers ═════════════════════════════
# Pure functions: daemon payload (already decoded to Python) -> model.
# They accept the shapes a PyQt6 daemon plausibly returns (scalars, tuples,
# dicts, JSON text) so a different but reasonable contract still renders.


def maybe_json(v):
    if isinstance(v, str):
        t = v.strip()
        if t[:1] in "[{" and t[-1:] in "]}":
            try:
                return json.loads(t)
            except ValueError:
                return v
    return v


def _first(d: dict, names, default=None):
    low = {str(k).lower(): v for k, v in d.items()}
    for n in names:
        if n in low:
            return low[n]
    return default


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str) and re.fullmatch(r"-?\d+(\.\d+)?", v.strip()):
        return float(v)
    return None


def norm_battery(args) -> tuple[int, bool]:
    """-> (percent 0..100, charging)."""
    vals = [maybe_json(a) for a in args]
    if len(vals) == 1 and isinstance(vals[0], (list, tuple)):
        vals = list(vals[0])
    if len(vals) == 1 and isinstance(vals[0], dict):
        d = vals[0]
        pct = _num(_first(d, ("percent", "percentage", "level", "battery", "capacity"), 0)) or 0
        st = _first(d, ("charging", "status", "state", "is_charging"), False)
        return int(round(pct)), _is_charging(st)
    pct, charging = None, False
    for v in vals:
        n = _num(v)
        if pct is None and n is not None and 0 <= n <= 100:
            pct = n
        elif isinstance(v, bool) or isinstance(v, str):
            charging = charging or _is_charging(v)
    if pct is None:
        raise BackendError("battery payload has no percentage")
    return int(round(pct)), charging


def _is_charging(st) -> bool:
    if isinstance(st, bool):
        return st
    if isinstance(st, (int, float)):
        return bool(st)
    s = str(st).lower()
    return "charg" in s and "discharg" not in s and "not charg" not in s


def norm_dpi(args) -> int:
    # The daemon's GetDPI dict carries dpi_x/dpi_y (live) plus default_x/default_y
    # (stored). Show the live value; fall back to a generic "dpi" spelling.
    for a in args:
        a = maybe_json(a)
        if isinstance(a, (list, tuple)) and a:
            a = a[0]
        if isinstance(a, dict):
            a = _first(a, ("dpi_x", "dpi", "value", "current", "default_x"))
        n = _num(a)
        if n is not None:
            return int(round(n))
    raise BackendError("DPI payload has no number")


def norm_presets(args) -> list[int]:
    v = maybe_json(args[0]) if args else []
    if isinstance(v, dict):
        v = _first(v, ("presets", "dpis", "values"), [])
    out = []
    for x in v:
        n = _num(x if not isinstance(x, dict) else _first(x, ("dpi", "value")))
        if n is not None:
            out.append(int(round(n)))
    return out


def norm_mode(args) -> str:
    v = maybe_json(args[0]) if args else None
    if isinstance(v, dict):
        v = _first(v, ("mode", "value", "state"))
    if isinstance(v, str):
        s = v.lower()
        if "host" in s or "software" in s:
            return "host"
        if "onboard" in s or "on-board" in s or "device" in s or "hardware" in s:
            return "onboard"
        if "unknown" in s:
            return "unknown"          # the daemon says this before it has read the device
        n = _num(v)
        v = n if n is not None else None
    if isinstance(v, bool):
        return "host" if v else "onboard"
    if isinstance(v, (int, float)):
        return {1: "onboard", 2: "host"}.get(int(v), "onboard" if int(v) == 0 else "host")
    raise BackendError(f"unrecognised mode payload: {v!r}")


def norm_profiles(args) -> list[Profile]:
    v = maybe_json(args[0]) if args else []
    active_idx = None
    if len(args) > 1 and _num(args[1]) is not None:
        active_idx = int(_num(args[1]))
    if isinstance(v, dict):
        active_idx = _first(v, ("active", "active_profile", "current"), active_idx)
        listed = _first(v, ("profiles", "items"), None)
        if listed is None:
            # This daemon only reports the active index, not a slot list.
            # Surface exactly that one card instead of inventing profile slots.
            if active_idx is not None:
                idx = int(_num(active_idx) or 0)
                return [Profile(idx, f"Profile {idx + 1}", None, None, True, v)]
            return []
        v = listed
    out = []
    for i, p in enumerate(v or []):
        p = maybe_json(p)
        if isinstance(p, dict):
            idx = _num(_first(p, ("index", "id", "slot", "number"), i))
            act = _first(p, ("active", "is_active", "current", "selected"), None)
            name = _first(p, ("name", "label", "title"), None)
            dpi = _num(_first(p, ("dpi", "default_dpi", "sensitivity"), None))
            rate = _num(_first(p, ("rate", "report_rate", "polling", "polling_rate"), None))
            out.append(Profile(int(idx if idx is not None else i),
                               str(name) if name else f"Profile {i + 1}",
                               int(dpi) if dpi else None, int(rate) if rate else None,
                               bool(act) if act is not None else False, p))
        elif isinstance(p, (list, tuple)) and p:
            nm = next((x for x in p if isinstance(x, str)), None)
            nums = [x for x in p if _num(x) is not None]
            out.append(Profile(i, nm or f"Profile {i + 1}", None, None, False, p))
            if nums and not nm:
                out[-1].index = int(nums[0])
        else:
            out.append(Profile(i, f"Profile {i + 1}", None, None, False, p))
    if active_idx is not None and not any(p.active for p in out):
        for p in out:
            p.active = p.index == int(active_idx)
    return out


def _zone_for(label: str, i: int) -> str:
    s = label.lower()
    for key, words in (("left", ("left", "lmb", "primary")), ("right", ("right", "rmb", "secondary")),
                       ("middle", ("middle", "wheel", "scroll", "mmb")),
                       ("back", ("back", "m4", "prev")), ("forward", ("forward", "fwd", "m5", "next")),
                       ("dpi", ("dpi", "sensitivity"))):
        if any(w in s for w in words):
            return key
    return ZONES[i] if i < len(ZONES) else f"extra{i}"


def _disp(v) -> str:
    if isinstance(v, dict):
        v = _first(v, ("name", "label", "action", "function", "type"), json.dumps(v, sort_keys=True))
    return str(v)


def norm_buttons(args):
    """-> (entries, container) where container is the decoded structure the
    daemon returned, kept verbatim so a write can echo it with one value
    changed."""
    v = maybe_json(args[0]) if args else []
    container = copy.deepcopy(v)
    entries: list[ButtonEntry] = []
    seen_labels: set[str] = set()
    if isinstance(v, dict) and isinstance(v.get("map"), (list, tuple)):
        # Daemon shape: {"count": n, "map": [code, ...]} — one raw code per
        # physical button, positional. The daemon exposes no name table, so the
        # code is shown as-is and the write echoes the same list back.
        for i, code in enumerate(v["map"]):
            key = ZONES[i] if i < len(ZONES) else f"extra{i}"
            label = ZONE_NAMES.get(key, f"Button {i + 1}")
            tok = _num(code)
            entries.append(ButtonEntry(key, label,
                                       str(int(tok)) if tok is not None else _disp(code),
                                       code))
    elif isinstance(v, dict) and not any(isinstance(x, (dict, list, tuple)) for x in v.values()):
        items = [(str(k), val) for k, val in v.items()]
        for i, (k, val) in enumerate(items):
            entries.append(ButtonEntry(_zone_for(k, i), k, _disp(val), val))
    elif isinstance(v, dict):
        items = list(v.items())
        for i, (k, val) in enumerate(items):
            act = _first(val, ("action", "function", "assignment", "binding", "target", "value"), val) \
                if isinstance(val, dict) else val
            entries.append(ButtonEntry(_zone_for(str(k), i), str(k), _disp(act), val))
    else:
        for i, el in enumerate(v or []):
            el = maybe_json(el)
            if isinstance(el, dict):
                label = str(_first(el, ("name", "button", "label", "id", "key"), f"Button {i + 1}"))
                act = _first(el, ("action", "function", "assignment", "binding", "mapped_to", "target", "value"), None)
                ch = _first(el, ("actions", "options", "choices", "available"), None)
                be = ButtonEntry(_zone_for(label, i), label, _disp(act) if act is not None else "—", el)
                if isinstance(ch, (list, tuple)):
                    be.choices = [(_disp(c), c) for c in ch]
                entries.append(be)
            elif isinstance(el, (list, tuple)) and el:
                entries.append(ButtonEntry(_zone_for(str(el[0]), i), str(el[0]), _disp(el[-1]), el))
            else:
                entries.append(ButtonEntry(_zone_for(f"button {i}", i), f"Button {i + 1}", _disp(el), el))
    # one zone per mouse part: a duplicate zone key falls through to extra<N>
    for i, e in enumerate(entries):
        if e.key in seen_labels:
            e.key = f"extra{i}"
        seen_labels.add(e.key)
    vocab: list = []
    for e in entries:
        tok = action_of(e.raw)
        if tok is not None and all(tok != c[1] for c in vocab):
            vocab.append((e.action, tok))
    for e in entries:
        if not e.choices:
            e.choices = list(vocab)
    return entries, container


def action_of(raw):
    """The assignable token inside a button's raw value."""
    if isinstance(raw, dict):
        return _first(raw, ("action", "function", "assignment", "binding", "mapped_to", "target", "value"), None)
    if isinstance(raw, (list, tuple)) and raw:
        return raw[-1]
    return raw


def with_action(raw, token):
    """`raw` with its assignment replaced by `token`, same shape."""
    if isinstance(raw, dict):
        out = dict(raw)
        for k in list(out):
            if str(k).lower() in ("action", "function", "assignment", "binding", "mapped_to", "target", "value"):
                out[k] = token
                return out
        return token
    if isinstance(raw, (list, tuple)) and raw:
        out = list(raw)
        out[-1] = token
        return out
    return token


def rebuild_container(container, entries: list[ButtonEntry]):
    """The daemon's own map with each entry's (possibly edited) raw value put
    back in place."""
    if isinstance(container, dict):
        out = copy.deepcopy(container)
        for k, e in zip(list(container.keys()), entries):
            out[k] = e.raw
        return out
    return [copy.deepcopy(e.raw) for e in entries]


def norm_info(args) -> dict:
    v = maybe_json(args[0]) if args else {}
    if isinstance(v, (list, tuple)) and len(args) == 1:
        v = {f"field {i}": x for i, x in enumerate(v)}
    if not isinstance(v, dict):
        v = {"info": v}
    return {str(k): x for k, x in v.items()}


# ═════════════════════════════ backend interface ═════════════════════════════


class Backend(QObject):
    connection = pyqtSignal(bool, str)       # connected, detail
    battery = pyqtSignal(int, bool)          # percent, charging
    dpi = pyqtSignal(int)
    presets = pyqtSignal(list)
    mode = pyqtSignal(str)                   # 'onboard' | 'host' | 'unknown'
    profiles = pyqtSignal(list)              # [Profile]
    buttons = pyqtSignal(list)               # [ButtonEntry]
    info = pyqtSignal(dict)
    result = pyqtSignal(str, bool, str)      # op, ok, message

    is_demo = False

    def start(self): ...
    def refresh(self): ...
    def set_dpi(self, value: int): ...
    def set_dpi_persistent(self, value: int): ...
    def set_mode(self, mode: str): ...
    def set_active_profile(self, index: int): ...
    def set_button_map(self, entries: list[ButtonEntry]): ...
    def payload_preview(self, entries: list[ButtonEntry]) -> str: return ""
    def shutdown(self): ...


# ═════════════════════════════ demo backend ═════════════════════════════

DEMO_CHOICES = ["Left click", "Right click", "Middle click", "Back", "Forward",
                "DPI cycle", "Profile cycle", "Scroll lock"]


class DemoBackend(Backend):
    """Fake daemon served in-process. `frozen` pins values for screenshots."""

    is_demo = True

    def __init__(self, frozen: bool = False, charging: bool = False, parent=None):
        super().__init__(parent)
        self.frozen = frozen
        self._batt = 78
        self._charging = charging
        self._dpi = 1600
        self._persisted = 1600
        self._presets = [800, 1200, 1600, 2400, 3200]
        self._mode = "onboard"
        self._active = 1
        self._profiles = [("Desktop", 800, 1000), ("FPS", 1600, 1000), ("Tactical", 1200, 1000),
                          ("Precision", 400, 500), ("Travel", 3200, 1000)]
        self._map = {"left": "Left click", "right": "Right click", "middle": "Middle click",
                     "back": "Back", "forward": "Forward"}        # the mouse has five buttons
        self._tick = QTimer(self)
        self._tick.setInterval(6000)
        self._tick.timeout.connect(self._drift)

    def _later(self, fn, ms=160):
        QTimer.singleShot(0 if self.frozen else ms, fn)

    def start(self):
        self.connection.emit(True, "demo daemon (in-process)")
        self.refresh()
        if not self.frozen:
            self._tick.start()

    def refresh(self):
        self.info.emit({"name": "G PRO X SUPERLIGHT 2 SE", "firmware": "RQR12.00 B0042",
                        "protocol": "HID++ 4.2", "connection": "Lightspeed (wireless)",
                        "serial": "DEMO-0000", "onboard profiles": 5, "report rate": "1000 Hz"})
        self.battery.emit(self._batt, self._charging)
        self.dpi.emit(self._dpi)
        self.presets.emit(list(self._presets))
        self.mode.emit(self._mode)
        self._emit_profiles()
        self._emit_buttons()

    def _emit_profiles(self):
        self.profiles.emit([Profile(i, n, d, r, i == self._active, None)
                            for i, (n, d, r) in enumerate(self._profiles)])

    def _emit_buttons(self):
        ch = [(c, c) for c in DEMO_CHOICES]
        self.buttons.emit([ButtonEntry(k, ZONE_NAMES[k], v, v, list(ch)) for k, v in self._map.items()])

    def _drift(self):
        self._batt = min(100, self._batt + 1) if self._charging else max(1, self._batt - 1)
        self.battery.emit(self._batt, self._charging)

    def set_dpi(self, value):
        self._dpi = int(value)
        self._later(lambda: (self.dpi.emit(self._dpi), self.result.emit("SetDPI", True, f"{self._dpi} DPI (live)")))

    def set_dpi_persistent(self, value):
        self._dpi = self._persisted = int(value)
        self._later(lambda: (self.dpi.emit(self._dpi),
                             self.result.emit("SetDPIPersistent", True, f"{self._dpi} DPI saved to the mouse")), 320)

    def set_mode(self, mode):
        self._mode = mode
        self._later(lambda: (self.mode.emit(self._mode),
                             self.result.emit("SetMode", True, f"Mode: {mode.upper()}")), 260)

    def set_active_profile(self, index):
        self._active = int(index)
        self._dpi = self._profiles[self._active][1]
        def done():
            self._emit_profiles()
            self.dpi.emit(self._dpi)
            self.result.emit("SetActiveProfile", True, f"Profile {self._active + 1} active")
        self._later(done, 260)

    def set_button_map(self, entries):
        ok, why = fx.map_is_writable([action_of(e.raw) for e in entries])
        if not ok:
            self.result.emit("SetButtonMap", False, why)
            return
        self._map = {e.key: e.raw for e in entries}
        def done():
            self._emit_buttons()
            self.result.emit("SetButtonMap", True, "Button map written")
        self._later(done, 380)

    def payload_preview(self, entries):
        return json.dumps({e.key: e.raw for e in entries}, indent=1)

    def shutdown(self):
        self._tick.stop()


# ═════════════════════════════ D-Bus backend ═════════════════════════════

# D-Bus basic type -> Qt metatype for QDBusArgument.add
_MT = QMetaType.Type
_META = {k: v.value for k, v in (("y", _MT.UChar), ("n", _MT.Short), ("q", _MT.UShort),
                               ("u", _MT.UInt), ("x", _MT.LongLong), ("t", _MT.ULongLong))}


def _decode(v):
    """QDBusArgument (or plain value) -> nested Python lists/dicts/scalars."""
    if not isinstance(v, QDBusArgument):
        return v
    E = QDBusArgument.ElementType
    t = v.currentType()
    if t in (E.BasicType, E.VariantType):
        return _decode(v.asVariant())
    if t == E.ArrayType:
        v.beginArray()
        out = []
        while not v.atEnd():
            out.append(_decode_elem(v))
        v.endArray()
        return out
    if t == E.StructureType:
        v.beginStructure()
        out = []
        while not v.atEnd():
            out.append(_decode_elem(v))
        v.endStructure()
        return out
    if t == E.MapType:
        v.beginMap()
        out = {}
        while not v.atEnd():
            v.beginMapEntry()
            k = _decode_elem(v)
            val = _decode_elem(v)
            v.endMapEntry()
            out[k if isinstance(k, (str, int, float, bool)) else str(k)] = val
        v.endMap()
        return out
    return None


def _decode_elem(v):
    E = QDBusArgument.ElementType
    t = v.currentType()
    if t in (E.BasicType, E.VariantType):
        return _decode(v.asVariant())
    return _decode(v)


def _unpack(pc):
    """(error text | None, [raw args]) of a finished pending call."""
    r = QDBusPendingReply(pc)
    if r.isError():
        e = r.error()
        return (e.message() or e.name() or "D-Bus error"), []
    return None, r.reply().arguments()


def parse_introspection(xml_text: str):
    """-> (interfaces, children). interfaces: {name: {'methods': {m: (ins, outs)},
    'signals': {s: [sigs]}}}; children: [node names]."""
    root = ET.fromstring(xml_text)
    ifaces = {}
    for ie in root.findall("interface"):
        methods, sigs = {}, {}
        for me in ie.findall("method"):
            ins = [a.get("type", "") for a in me.findall("arg") if a.get("direction", "in") == "in"]
            outs = [a.get("type", "") for a in me.findall("arg") if a.get("direction") == "out"]
            methods[me.get("name")] = (ins, outs)
        for se in ie.findall("signal"):
            sigs[se.get("name")] = [a.get("type", "") for a in se.findall("arg")]
        ifaces[ie.get("name")] = {"methods": methods, "signals": sigs}
    return ifaces, [n.get("name") for n in root.findall("node") if n.get("name")]


class DBusBackend(Backend):
    TIMEOUT_MS = 4000

    def __init__(self, parent=None):
        super().__init__(parent)
        # session bus first; system bus if that is where the daemon registered
        self._buses = [QDBusConnection.sessionBus(), QDBusConnection.systemBus()]
        self._bus = self._buses[0]
        self._path = None
        self._iface = None
        self._methods: dict[str, tuple[list, list]] = {}
        self._signals: dict[str, list] = {}
        self._buttons_container = None
        self._buttons_entries: list[ButtonEntry] = []
        self._buttons_wire = "json"
        self._dpi_payload: dict = {}
        self._mode_style = "lower"       # how GetMode spelled its value
        self._mode_numeric = False
        self._watchers: set = set()
        self._queue: list = []
        self._probed: set = set()
        self._connected = False
        flags = (QDBusServiceWatcher.WatchModeFlag.WatchForRegistration
                 | QDBusServiceWatcher.WatchModeFlag.WatchForUnregistration)
        self._svc = []
        for bus in self._buses:
            if bus.isConnected():
                watcher = QDBusServiceWatcher(SERVICE, bus, flags, self)
                watcher.serviceRegistered.connect(lambda _n, b=bus: self._adopt(b))
                watcher.serviceUnregistered.connect(lambda _n, b=bus: self._dropped(b))
                self._svc.append(watcher)
        self._poll = QTimer(self)
        self._poll.setInterval(20000)
        self._poll.timeout.connect(lambda: self._read("GetBattery", self._on_battery))

    # ── lifecycle ──
    def start(self):
        live = [bus for bus in self._buses if bus.isConnected()]
        if not live:
            self.connection.emit(False, "No D-Bus bus available")
            return
        for bus in live:
            reply = bus.interface().isServiceRegistered(SERVICE)
            if reply.isValid() and reply.value():
                return self._adopt(bus)
        self.connection.emit(False, "Daemon not running — start com.logitech.HIDppDaemon")

    def _adopt(self, bus):
        if self._connected and bus.name() != self._bus.name():
            return                      # already talking to the one on the other bus
        self._bus = bus
        self._discover()

    def _dropped(self, bus):
        if bus.name() == self._bus.name():
            self._lost("Daemon stopped")

    def shutdown(self):
        self._poll.stop()
        for w in list(self._watchers):
            w.blockSignals(True)
        self._watchers.clear()

    def _lost(self, why: str):
        self._connected = False
        self._poll.stop()
        self._path = self._iface = None
        self.connection.emit(False, why)

    # ── discovery (standard Introspect only) ──
    def _discover(self):
        self._queue = list(PATH_GUESSES)
        self._probed = set()
        self._probe_next()

    def _probe_next(self):
        while self._queue and self._queue[0] in self._probed:
            self._queue.pop(0)
        if not self._queue:
            self._lost("Daemon is up but exposes none of the documented methods")
            return
        path = self._queue.pop(0)
        self._probed.add(path)
        msg = QDBusMessage.createMethodCall(SERVICE, path, "org.freedesktop.DBus.Introspectable", "Introspect")
        pc = self._bus.asyncCall(msg, self.TIMEOUT_MS)
        w = QDBusPendingCallWatcher(pc, self)
        self._watchers.add(w)
        w.finished.connect(lambda _w=w, _pc=pc, p=path: self._on_introspect(_w, _pc, p))

    def _on_introspect(self, w, pc, path):
        self._watchers.discard(w)
        w.deleteLater()
        err, args = _unpack(pc)
        if err or not args:
            return self._probe_next()
        try:
            ifaces, children = parse_introspection(str(args[0]))
        except ET.ParseError:
            return self._probe_next()
        for name, spec in ifaces.items():
            if "GetBattery" in spec["methods"] or "GetDPI" in spec["methods"]:
                self._path, self._iface = path, name
                self._methods = {m: s for m, s in spec["methods"].items() if m in ALLOWED}
                self._signals = {s: a for s, a in spec["signals"].items() if s in SIGNALS}
                return self._on_discovered()
        base = "" if path == "/" else path
        self._queue = [f"{base}/{c}" for c in children if len(path.split("/")) < 6] + self._queue
        self._probe_next()

    def _on_discovered(self):
        self._connected = True
        for name in self._signals:
            self._bus.connect(SERVICE, self._path, self._iface, name, self._on_signal)
        self.connection.emit(True, f"{SERVICE}  {self._path}")
        self.refresh()
        self._poll.start()

    @pyqtSlot(QDBusMessage)
    def _on_signal(self, msg):
        args = [_decode(a) for a in msg.arguments()]
        try:
            name = msg.member()
            if name == "BatteryChanged":
                self.battery.emit(*norm_battery(args))
            elif name == "DPIChanged":
                self.dpi.emit(norm_dpi(args))
            elif name == "ModeChanged":
                self.mode.emit(norm_mode(args))
        except BackendError:
            pass

    # ── calls ──
    def _read(self, method, handler):
        self._call(method, (), handler, lambda e: self.result.emit(method, False, e))

    def _call(self, method, args, on_ok, on_err):
        if method not in ALLOWED:
            raise BackendError(f"{method} is not a documented daemon method")
        if not self._connected or method not in self._methods:
            return on_err(f"{method} unavailable on this daemon")
        try:
            wire = self._marshal(method, args)
        except BackendError as e:
            return on_err(str(e))
        msg = QDBusMessage.createMethodCall(SERVICE, self._path, self._iface, method)
        msg.setArguments(wire)
        pc = self._bus.asyncCall(msg, self.TIMEOUT_MS)
        w = QDBusPendingCallWatcher(pc, self)
        self._watchers.add(w)

        def fin(_w=w, _pc=pc):
            self._watchers.discard(_w)
            _w.deleteLater()
            err, args = _unpack(_pc)
            if err:
                return on_err(err)
            try:
                on_ok([_decode(a) for a in args])
            except BackendError as e:
                on_err(str(e))
        w.finished.connect(fin)

    def _marshal(self, method, args):
        ins = self._methods[method][0]
        if len(ins) != len(args):
            raise BackendError(f"{method}: daemon takes {len(ins)} argument(s), GUI sends {len(args)}")
        return [self._to_wire(method, v, s) for v, s in zip(args, ins)]

    def _to_wire(self, method, v, sig):
        if sig in ("i", "s", "d", "b"):
            return {"i": int, "s": str, "d": float, "b": bool}[sig](v)
        if sig in _META:
            arg = QDBusArgument()
            arg.add(int(v), _META[sig])
            return arg
        if sig == "ai" and isinstance(v, (list, tuple)):
            out = []
            for x in v:
                if isinstance(x, bool) or not isinstance(x, (int, float)):
                    raise BackendError(f"{method}: non-integer element in array — write refused")
                out.append(int(x))
            return out
        if sig == "as" and isinstance(v, (list, tuple)):
            return [str(x) for x in v]
        raise BackendError(f"{method}: cannot marshal D-Bus type '{sig}' safely — write refused")

    # ── reads ──
    def refresh(self):
        self._read("GetDeviceInfo", lambda a: self.info.emit(norm_info(a)))
        self._read("GetBattery", self._on_battery)
        self._read("GetDPI", self._on_dpi)
        self._read("GetDPIPresets", lambda a: self.presets.emit(norm_presets(a)))
        self._read("GetMode", self._on_mode)
        self._read("GetProfiles", lambda a: self.profiles.emit(norm_profiles(a)))
        self._read("GetButtons", self._on_buttons)

    def _on_dpi(self, a):
        self._dpi_payload = a[0] if a and isinstance(a[0], dict) else {}
        self.dpi.emit(norm_dpi(a))

    def _on_battery(self, a):
        self.battery.emit(*norm_battery(a))

    def _on_mode(self, a):
        raw = a[0] if a else None
        self._mode_numeric = isinstance(raw, (int, float)) and not isinstance(raw, bool)
        if isinstance(raw, str):
            self._mode_style = "upper" if raw.isupper() else ("title" if raw.istitle() else "lower")
        self.mode.emit(norm_mode(a))

    def _on_buttons(self, a):
        entries, container = norm_buttons(a)
        self._buttons_entries = entries
        self._buttons_container = container
        self._buttons_wire = "json" if (a and isinstance(a[0], str)) else "native"
        self.buttons.emit(entries)

    # ── writes ──
    def _write(self, op, args, ok_msg, then=None):
        def ok(a):
            # Every daemon write returns a bool; False means the device refused.
            if a and a[0] is False:
                self.result.emit(op, False, "Device refused the write")
                return
            self.result.emit(op, True, ok_msg)
            if then:
                then()
        self._call(op, args, ok, lambda e: self.result.emit(op, False, e))

    def _lod(self):
        """LOD for DPI writes: the value the daemon last reported, default 2."""
        lod = self._dpi_payload.get("lod")
        return int(lod) if isinstance(lod, (int, float)) and not isinstance(lod, bool) else 2

    def set_dpi(self, value):
        self._write("SetDPI", (int(value), self._lod()), f"{int(value)} DPI (live)",
                    lambda: self._read("GetDPI", self._on_dpi))

    def set_dpi_persistent(self, value):
        # The daemon leaves the mouse in host mode here; host-mode DPI is live,
        # not written to an onboard profile sector (that path is not decoded).
        self._write("SetDPIPersistent", (int(value), self._lod()),
                    f"{int(value)} DPI set (host mode)",
                    lambda: self._read("GetDPI", self._on_dpi))

    def set_mode(self, mode):
        ins = self._methods.get("SetMode", ([], []))[0]
        if ins == ["s"]:
            word = {"onboard": "onboard", "host": "host"}[mode]
            word = word.upper() if self._mode_style == "upper" else word.title() if self._mode_style == "title" else word
            arg = word
        elif len(ins) == 1 and ins[0] in _META or ins == ["i"]:
            arg = {"onboard": 1, "host": 2}[mode]      # HID++ onboard-profiles convention
        else:
            return self.result.emit("SetMode", False, "SetMode: unsupported signature")
        self._write("SetMode", (arg,), f"Mode: {mode.upper()}",
                    lambda: self._read("GetMode", self._on_mode))

    def set_active_profile(self, index):
        self._write("SetActiveProfile", (int(index),), f"Profile {int(index) + 1} active",
                    lambda: self._read("GetProfiles", lambda a: self.profiles.emit(norm_profiles(a))))

    def _button_payload(self, entries):
        ins = self._methods.get("SetButtonMap", ([], []))[0]
        if ins == ["ai"]:
            codes = []
            for e in entries:
                tok = action_of(e.raw)
                if isinstance(tok, bool) or not isinstance(tok, (int, float)):
                    raise BackendError(f"button {e.key}: code {tok!r} is not numeric — write refused")
                codes.append(int(tok))
            if not codes:
                raise BackendError("button map is empty — write refused")
            return codes
        if ins == ["s"]:
            container = rebuild_container(self._buttons_container, entries)
            return container if isinstance(container, str) else json.dumps(container)
        raise BackendError(f"SetButtonMap takes D-Bus type {ins}; only int arrays (ai) or text (JSON) "
                           "payloads are supported, so the map was not written")

    def payload_preview(self, entries):
        try:
            return json.dumps(rebuild_container(self._buttons_container, entries), indent=1)
        except (TypeError, ValueError):
            return ""

    def set_button_map(self, entries):
        ok, why = fx.map_is_writable([action_of(e.raw) for e in entries])
        if not ok:
            return self.result.emit("SetButtonMap", False, why)
        if len(entries) != len(self._buttons_entries):
            return self.result.emit("SetButtonMap", False, "Button list changed since it was read — reload first")
        try:
            payload = self._button_payload(entries)
        except BackendError as e:
            return self.result.emit("SetButtonMap", False, str(e))
        self._write("SetButtonMap", (payload,), "Button map written",
                    lambda: self._read("GetButtons", self._on_buttons))
