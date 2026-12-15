"""Which cards/rows the detail page shows - a port of HeyMelody's DetailMainRecyclerViewManager
(Za/S.java:306-574, docs/ui-detail-page-structure.md §1.3), driven by the model's whitelist
`function` block, the device capability bitmap and live device state.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from melody.device import DeviceState
from melody.models import ModelInfo

from .strings import S

# Category order (Za/H.java:28) and title resources (H.java:139-170)
CATEGORIES = [
    ("noise", None), ("devices", "melody_ui_category_devices_title"), ("sound", "melody_ui_category_sound_title"),
    ("control", "melody_ui_category_control_title"), ("game", "melody_ui_category_game_title"),
    ("other", "melody_ui_category_other_title"), ("earphone", "melody_ui_category_earphone_title"),
    ("about", "melody_ui_category_about_title"), ("disconnect", None),
]


@dataclass
class Section:
    key: str
    title: Optional[str]
    items: list[str] = field(default_factory=list)


def _on(f: dict, key: str) -> bool:
    return f.get(key) == 1


def build_sections(model: Optional[ModelInfo], st: DeviceState) -> list[Section]:
    if model is None:
        return []
    f = model.function
    cap = st.supports
    feats = st.features
    out: dict[str, list[str]] = {k: [] for k, _ in CATEGORIES}

    # noise
    if model.noise_modes:
        out["noise"].append("NoiseReductionItem")
        if _on(f, "smartCall") and cap(285):
            out["noise"].append("FreeDialogItem")
    if _on(f, "vocalEnhance"):
        out["noise"].append("VocalEnhanceSwitchItem")

    # devices
    if f.get("multiDevicesConnect") in (1, 2):
        out["devices"].append("MultiDevicesConnectItem")

    # sound
    if f.get("highToneQuality") in (1, 2) and st.codec == 8 and f.get("highAudio") != 1:
        out["sound"].append("HiQualityAudioItem")
    if f.get("spatialTypes") and cap(61187):
        out["sound"].append("SpatialAudioItem")
    elif 27 in feats:
        # Windows adaptation: no phone-side spatial path here; drive the earbuds' own switch (27)
        out["sound"].append("SpatialSoundSwitch")
    if f.get("equalizer") in (1, 2, 3, 4) or (_on(f, "customEqualizer") and cap(1048)):
        out["sound"].append("EqualizerItem")
    if _on(f, "adaptiveVolume"):
        out["sound"].append("AdaptiveVolumeItem")
    if _on(f, "adaptiveEar"):
        out["sound"].append("AdaptiveEarItem")

    # control
    if model.controls or _on(f, "controlGuideSupport"):
        out["control"].append("EarphoneControlsItem")

    # game
    if _on(f, "gameMode") or f.get("gameModeList"):
        out["game"].append("GameModeItem")

    # other
    if _on(f, "deviceLostRemind"):
        out["other"].append("DropDetectionItem")
    if _on(f, "findDevice") or _on(f, "heyFindDevice"):
        out["other"].append("FindDeviceItem")

    # earphone (More settings, only if it has sub-items)
    if more_setting_items(model, st):
        out["earphone"].append("MoreSettingItem")

    # about
    out["about"].append("FirmwareVersionItem")

    # disconnect
    if st.connected:
        out["disconnect"].append("DisconnectItem")

    return [Section(k, S(t) if t else None, out[k]) for k, t in CATEGORIES if out[k]]


def more_setting_items(model: Optional[ModelInfo], st: DeviceState) -> list[str]:
    """MoreSettingItem.Companion.a (moresetting/MoreSettingItem.java:50-113)."""
    if model is None:
        return []
    f = model.function
    items = []
    if f.get("wearDetection") in (1, 2):
        items.append("SmartPlayItem")
    if _on(f, "swiftPair"):
        items.append("SwiftPairItem")
    if _on(f, "fitDetection"):
        items.append("FitDetectionItem")
    return items
