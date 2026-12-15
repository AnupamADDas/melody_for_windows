"""Original HeyMelody English strings (assets/strings.json, exported by tools/extract_assets.py).

Every user-visible text comes from the app's own string resources; the tables below only map
protocol values to resource names, mirroring the original lookup code.
"""
from __future__ import annotations

import json
import os
import sys

_BASE = getattr(sys, "_MEIPASS", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
_STRINGS: dict[str, str] = {}
try:
    with open(os.path.join(_BASE, "assets", "strings.json"), encoding="utf-8") as _fh:
        _STRINGS = json.load(_fh)
except OSError:
    pass


def S(name: str, *args) -> str:
    """Original string resource ``name`` with Android-style %s / %1$s / %d arguments."""
    text = _STRINGS.get(name, "")
    if args:
        for i, a in enumerate(args, 1):
            text = text.replace(f"%{i}$s", str(a)).replace(f"%{i}$d", str(a))
        if "%s" in text or "%d" in text:
            try:
                text = text % args
            except (TypeError, ValueError):
                pass
    return text


# EQ preset modeType -> resource (vb/v.java:86-181)
EQ_NAME_RES = {
    1: "melody_ui_equalizer_classic", 2: "melody_ui_equalizer_sub_woofer", 3: "melody_ui_equalizer_clear_voice",
    4: "melody_ui_equalizer_bright_transparent", 5: "melody_ui_equalizer_default", 35: "melody_ui_equalizer_default",
    6: "melody_ui_equalizer_dynaudio_simple_and_leisurely", 36: "melody_ui_equalizer_dynaudio_simple_and_leisurely",
    7: "melody_ui_equalizer_dynaudio_warm_and_gentle", 37: "melody_ui_equalizer_dynaudio_warm_and_gentle",
    8: "melody_ui_equalizer_dynaudio_surging_and_hearty", 38: "melody_ui_equalizer_dynaudio_surging_and_hearty",
    9: "melody_ui_equalizer_dynaudio_original", 39: "melody_ui_equalizer_dynaudio_original",
    10: "melody_ui_equalizer_jiu_shi_rang_new", 11: "melody_ui_equalizer_balanced", 12: "melody_ui_equalizer_bass_plus",
    13: "melody_ui_equalizer_treble_plus", 14: "melody_ui_equalizer_pure_voice", 15: "melody_ui_equalizer_soft_voice",
    16: "melody_ui_enco_x_classic", 17: "melody_ui_equalizer_balance", 18: "melody_ui_equalizer_reno_dawn",
    19: "melody_ui_equalizer_hans", 20: "melody_ui_equalizer_natural_inspiration", 21: "melody_ui_equalizer_reno_sun",
    22: "melody_ui_equalizer_original", 23: "melody_ui_equalizer_surging_and_hearty",
    24: "melody_ui_equalizer_melodious_open", 25: "melody_ui_equalizer_reno_galaxy",
    26: "melody_ui_equalizer_ultimate_sound", 27: "melody_ui_equalizer_hd_analyze", 28: "melody_ui_equalizer_pure_vocals",
    29: "melody_ui_equalizer_powerful_bass", 30: "melody_ui_equalizer_dynaudio_special",
    31: "melody_ui_equalizer_pulse_bass", 32: "melody_ui_equalizer_melodious_voice",
    33: "melody_ui_equalizer_galaxy_monologue", 34: "melody_ui_equalizer_vitality",
    40: "melody_ui_equalizer_dynaudio_vocals", 41: "melody_ui_equalizer_crisp_transparent",
    42: "melody_ui_equalizer_dynaudio_original_sound", 43: "melody_ui_equalizer_dynaudio_hd_analyze",
    44: "melody_ui_equalizer_dynaudio_bass", 45: "melody_ui_equalizer_dynaudio_classic",
    46: "melody_ui_equalizer_clear_treble",
}


def eq_name(mode_type: int) -> str:
    return S(EQ_NAME_RES.get(mode_type, ""))


def eq_summary(summary_id: int) -> str:
    return S(f"melody_ui_equalizer_summary_{summary_id}") if summary_id else ""


def eq_title(model_name: str, equalizer: int) -> str:
    # vb/v.java:18-40
    if model_name in ("OPPO Enco X2", "OPPO Enco R", "OPPO Enco Air2") or equalizer in (2, 3):
        return S("melody_common_master_eq_mode_title")
    if equalizer == 4 or model_name in ("OnePlus Buds Z2", "OnePlus Buds Pro"):
        return S("melody_ui_equalizer_title_master")
    return S("melody_ui_equalizer_title")


# Noise mode modeType -> (label resource, icon) (NoiseReductionItem.java:343-440)
NOISE_MODE_UI = {
    4: ("melody_ui_noise_reduction_action_strong_reduction", "melody_ui_reduction_noise_strong"),
    3: ("melody_ui_noise_reduction_action_weak_reduction", "melody_ui_reduction_noise_weak"),
    5: ("melody_ui_noise_reduction_action_reduction", "melody_ui_reduction_noise_strong"),
    10: ("melody_common_noise_reduction_action_auto", "melody_ui_reduction_noise_adaptive"),
    1: ("melody_ui_noise_reduction_action_close_reduction", "melody_ui_reduction_noise_close"),
    2: ("melody_ui_noise_reduction_action_pass_through_reduction", "melody_ui_reduction_noise_transparent"),
    6: ("melody_ui_noise_reduction_action_pass_through_reduction_voice", "melody_ui_reduction_noise_transparent"),
}
# Child level modeType -> resource (Ub/l.java:20-37); adaptive scope children (Ub/b.java)
NOISE_LEVEL_RES = {
    7: "melody_common_intelligent_noise_reduction_title_v2", 4: "melody_common_depth_noise_reduction_title",
    8: "melody_common_middle_noise_reduction_title", 3: "melody_common_lite_noise_reduction_title",
    11: "melody_common_adapter_noise_less_noise", 12: "melody_common_adapter_noise_standard_noise",
    13: "melody_common_adapter_noise_more_noise",
}


def noise_mode_label(mode_type: int) -> str:
    return S(NOISE_MODE_UI.get(mode_type, ("", ""))[0])


def noise_mode_icon(mode_type: int) -> str:
    return NOISE_MODE_UI.get(mode_type, ("", "melody_ui_reduction_noise_strong"))[1]


def noise_level_label(mode_type: int) -> str:
    return S(NOISE_LEVEL_RES.get(mode_type, ""))


# Key function value -> resource (Ya/a.java:124-236)
FUNCTION_RES = {
    0: "melody_ui_earphone_function_control_none", 1: "melody_ui_earphone_function_control_play_pause",
    2: "melody_ui_earphone_function_listening_music", 3: "melody_ui_guide_voice_assistant_title",
    7: "melody_ui_earphone_function_control_adjust_volume", 8: "melody_ui_earphone_sound_noise_switch",
    9: "melody_ui_earphone_function_control_play_collection_music",
    10: "melody_ui_earphone_function_control_switch_song", 11: "melody_ui_earphone_function_control_increace_volume",
    12: "melody_ui_earphone_function_control_decreace_volume", 13: "melody_ui_earphone_function_control_switch_device",
    17: "melody_ui_earphone_function_control_game_mode", 18: "melody_ui_zen_mode_title",
    22: "melody_common_earphone_function_control_collect_music", 25: "melody_ui_ai_summary_title",
    26: "melody_ui_ai_translation_application", 28: "melody_ui_guide_reject_the_call",
    29: "melody_ui_guide_answer_hang_up_the_phone", 34: "melody_ui_gmn_control_play_pause_stop_gmn",
    35: "melody_ui_gmn_control_trigger_gmn",
}


def function_label(fn: int, model_name: str = "") -> str:
    prev_fn, next_fn = (4, 5) if model_name in ("OnePlus Buds", "OnePlus Buds Z") else (5, 6)
    if fn == prev_fn:
        return S("melody_ui_earphone_function_control_last_song")
    if fn == next_fn:
        return S("melody_ui_earphone_function_control_next_song")
    return S(FUNCTION_RES.get(fn, ""))


# protocol buttonAction -> gesture title resource
GESTURE_RES = {
    1: "melody_ui_earphone_function_control_single_click", 2: "melody_ui_earphone_function_control_click",
    3: "melody_ui_earphone_function_control_three_click", 4: "melody_ui_earphone_function_control_long_press",
    5: "melody_ui_earphone_function_control_slide", 6: "melody_ui_earphone_function_super_long_press",
    7: "melody_ui_earphone_function_control_slide_up_left", 8: "melody_ui_earphone_function_control_slide_down_left",
}


def gesture_label(action: int) -> str:
    return S(GESTURE_RES.get(action, ""))


# spatialDescriptionType -> title resource (SpatialAudioItem.java:55-68)
SPATIAL_TITLE_RES = {2: "melody_ui_spatial_sound_title_new", 3: "melody_ui_pref_spatial_audio_title_new",
                     4: "melody_ui_spatial_sound_title_ops"}


def spatial_title(description_type) -> str:
    return S(SPATIAL_TITLE_RES.get(description_type, "melody_ui_pref_spatial_audio_title"))


def noise_cycle_tip(count: int) -> str:
    """Ya/a.java:238-265 - summary under the touch-and-hold noise-mode selection."""
    if count <= 1:
        return S("melody_ui_function_noise_reduction_one_item_tips")
    if count == 2:
        return S("melody_ui_function_noise_reduction_two_items_tips")
    return S("melody_ui_function_noise_reduction_two_more_items_tips", count)
