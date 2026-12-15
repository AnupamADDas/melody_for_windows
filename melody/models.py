"""Per-model configuration from the (decrypted) HeyMelody whitelist.

Generate ``data/whitelist.json`` once with::

    .venv\\Scripts\\python tools\\extract_whitelist.py path\\to\\HeyMelody.apk
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from typing import Optional

# Gesture "support" bit -> protocol function value: Ya/a.java:22 (flag table), :124-236 (flag ->
# function string) and :39-119 (string -> function value). Prev/next are 4/5 on "OnePlus Buds" /
# "OnePlus Buds Z" and 5/6 otherwise (accountsdk/open/clients/d.java:445).
SUPPORT_FLAGS: list[tuple[int, object]] = [
    (512, 0), (4, 1), (1, 3), (32, "prev"), (64, "next"), (8, 11), (16, 12), (1024, 7), (128, 8),
    (256, 9), (2048, 10), (4096, 13), (8192, 17), (32768, 22), (65536, 18), (131072, 25),
    (262144, 28), (524288, 29), (1048576, 26), (16777216, 34), (33554432, 35),
]


def whitelist_action_to_protocol(a: int) -> int:
    """whitelist "action" -> protocol buttonAction (model/repository/earphone/O.java:226-265)."""
    table = {11: 4, 22: 6, 16: 1, 17: 2, 18: 3, 19: 4, 20: 4, 26: 2, 29: 2, 33: 2, 36: 2, 27: 4,
             28: 1, 32: 1, 30: 3, 34: 3, 31: 6, 35: 6}
    return table.get(a, a)


@dataclass
class NoiseMode:
    index: int            # protocolIndex (bit position on the wire)
    mode_type: int        # UI meaning (1 off, 2 transparency, 5 ANC with levels, 7 auto, ...)
    children: list["NoiseMode"] = field(default_factory=list)


@dataclass
class EqMode:
    index: int
    mode_type: int
    summary_id: int = 0


@dataclass
class ControlSlot:
    ear: int              # whitelist "ear": 2 = per-ear configurable (L & R)
    gesture: int          # protocol buttonAction
    functions: list[int]  # allowed protocol function values; empty = fixed
    show_ear: int


@dataclass
class ModelInfo:
    pid: str
    name: str
    brand: str
    uuid: Optional[str]
    raw: dict
    noise_modes: list[NoiseMode]
    eq_modes: list[EqMode]
    controls: list[ControlSlot]
    spatial_types: list[int]

    @property
    def function(self) -> dict:
        return self.raw.get("function", {})

    def has(self, key: str) -> bool:
        return bool(self.function.get(key))

    def noise_mode(self, index: Optional[int]) -> Optional[NoiseMode]:
        for m in self.noise_modes:
            if m.index == index:
                return m
            for c in m.children:
                if c.index == index:
                    return c
        return None

    def noise_label(self, index: Optional[int]) -> str:
        """Debug description (CLI tools): protocol index and mode type."""
        m = self.noise_mode(index)
        return f"#{index} type {m.mode_type}" if m else f"#{index}"

    def noise_parent_of(self, index: Optional[int]) -> Optional[NoiseMode]:
        for m in self.noise_modes:
            if m.index == index or any(c.index == index for c in m.children):
                return m
        return None


def _noise(entry: dict) -> NoiseMode:
    return NoiseMode(entry.get("protocolIndex", -1), entry.get("modeType", 0),
                     [_noise(c) for c in entry.get("childrenMode") or []])


def _functions(support: int, model_name: str) -> list[int]:
    old_family = model_name in ("OnePlus Buds", "OnePlus Buds Z")
    out = []
    for flag, fn in SUPPORT_FLAGS:
        if support & flag:
            if fn == "prev":
                fn = 4 if old_family else 5
            elif fn == "next":
                fn = 5 if old_family else 6
            out.append(int(fn))
    return out


def _build(entry: dict) -> ModelInfo:
    f = entry.get("function", {})
    noise = [_noise(e) for e in f.get("noiseReductionMode") or []]
    eq = [EqMode(e.get("protocolIndex", -1), e.get("modeType", 0), e.get("summaryId", 0))
          for e in sorted(f.get("equalizerMode") or [], key=lambda x: x.get("order", 0))]
    controls = [ControlSlot(c.get("ear", 0), whitelist_action_to_protocol(c.get("action", 0)),
                            _functions(c.get("support", 0), entry.get("name", "")), c.get("showEar", 0))
                for c in f.get("control") or []]
    return ModelInfo(entry.get("id", "").upper(), entry.get("name", ""), entry.get("brand", ""),
                     entry.get("uuid"), entry, noise, eq, controls, list(f.get("spatialTypes") or []))


class ModelCatalog:
    def __init__(self, path: Optional[str] = None) -> None:
        self.by_pid: dict[str, dict] = {}
        self.by_name: dict[str, dict] = {}
        self.loaded_from: Optional[str] = None
        for p in ([path] if path else []) + self._default_paths():
            if p and os.path.isfile(p):
                self._load(p)
                break

    @staticmethod
    def _default_paths() -> list[str]:
        here = os.path.dirname(os.path.abspath(__file__))
        base = getattr(sys, "_MEIPASS", os.path.join(here, ".."))
        return [os.path.join(base, "data", "whitelist.json"),
                os.path.join(os.path.dirname(sys.executable), "data", "whitelist.json")]

    def _load(self, path: str) -> None:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        for e in (d.get("compatWhiteList") or []) + (d.get("whiteList") or []):
            pid = str(e.get("id", "")).upper()
            if pid:
                self.by_pid.setdefault(pid, e)
            for n in [e.get("name")] + [c.get("name") for c in e.get("children") or []]:
                if n:
                    self.by_name.setdefault(n.lower(), e)
        self.loaded_from = path

    @property
    def available(self) -> bool:
        return bool(self.by_pid)

    def lookup(self, pid: Optional[int] = None, name: Optional[str] = None) -> Optional[ModelInfo]:
        e = None
        if pid is not None:
            e = self.by_pid.get(f"{pid:06X}")
        if e is None and name:
            e = self.by_name.get(name.lower())
            if e is None:  # prefix match like the app does (common/util/V.java)
                cands = [v for k, v in self.by_name.items() if name.lower().startswith(k)]
                e = max(cands, key=lambda v: len(v.get("name", "")), default=None)
        return _build(e) if e else None

    def uuids(self) -> set[str]:
        return {str(e.get("uuid")).lower() for e in self.by_pid.values() if e.get("uuid")}
