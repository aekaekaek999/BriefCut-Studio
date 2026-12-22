import json
import os
from typing import Dict, List, Any

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
PRESETS_FILE = os.path.join(DATA_DIR, "presets.json")

DEFAULT_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "peace-por",
        "name": "PEACE / คุณปอ (อาหารแมว)",
        "client": "คุณปอ (PEACE)",
        "badge": "9:16 Vertical",
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "outro_seconds": 3.5,
        "trim_silence": True,
        "silence_db": -35,
        "auto_remove_bg": True,
        "srt_rules": {
            "single_line": True,
            "max_chars": 22,
            "omit_khrap": True,
            "space_before_mai_yamok": True,
            "capitalize_english": True,
        },
        "style_notes": {
            "font": "Anuphan-Bold",
            "normal_color": "#012D72",
            "highlight_color": "#AF4127",
            "stroke_color": "#FFFFFF",
        },
        "folders": [
            "00_Brief",
            "01_Voice_Over",
            "02_Footage",
            "03_Subtitles",
            "04_Music_SFX",
            "05_Premiere_Project",
            "06_Export",
        ],
    },
    {
        "id": "pongkwan-standard",
        "name": "คุณปองขวัญ (PR → AE 2026)",
        "client": "คุณปองขวัญ",
        "badge": "9:16 + AE",
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "outro_seconds": 2.0,
        "trim_silence": True,
        "silence_db": -35,
        "auto_remove_bg": False,
        "srt_rules": {
            "single_line": True,
            "max_chars": 16,
            "omit_khrap": True,
            "space_before_mai_yamok": True,
            "capitalize_english": True,
        },
        "style_notes": {
            "font": "Anuphan-Bold",
            "normal_color": "#FFFFFF",
            "highlight_color": "#9AF3FB",
            "highlight_color_2": "#FB9AB1",
            "stroke_color": "#000000",
        },
        "folders": [
            "00_Brief",
            "01_Voice_Over",
            "02_Footage",
            "03_Subtitles",
            "04_Music_SFX",
            "05_Premiere_Project",
            "06_Export",
        ],
    },
    {
        "id": "youtube-16x9",
        "name": "YouTube Horizontal (16:9)",
        "client": "General YouTube",
        "badge": "16:9 HD",
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "outro_seconds": 3.0,
        "trim_silence": True,
        "silence_db": -35,
        "auto_remove_bg": False,
        "srt_rules": {
            "single_line": True,
            "max_chars": 32,
            "omit_khrap": False,
            "space_before_mai_yamok": True,
            "capitalize_english": True,
        },
        "style_notes": {
            "font": "Anuphan-Bold",
            "normal_color": "#FFFFFF",
            "highlight_color": "#FFD166",
            "stroke_color": "#000000",
        },
        "folders": [
            "00_Brief",
            "01_Voice_Over",
            "02_Footage",
            "03_Subtitles",
            "04_Music_SFX",
            "05_Premiere_Project",
            "06_Export",
        ],
    },
]


def _ensure_file():
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(PRESETS_FILE):
        with open(PRESETS_FILE, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_PRESETS, f, ensure_ascii=False, indent=2)


def load_presets() -> List[Dict[str, Any]]:
    _ensure_file()
    with open(PRESETS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def get_preset(preset_id: str) -> Dict[str, Any]:
    for p in load_presets():
        if p["id"] == preset_id:
            return p
    return load_presets()[0]


def save_preset(preset: Dict[str, Any]) -> Dict[str, Any]:
    presets = load_presets()
    updated = False
    for i, p in enumerate(presets):
        if p["id"] == preset["id"]:
            presets[i] = preset
            updated = True
            break
    if not updated:
        presets.append(preset)
    with open(PRESETS_FILE, "w", encoding="utf-8") as f:
        json.dump(presets, f, ensure_ascii=False, indent=2)
    return preset


def delete_preset(preset_id: str) -> bool:
    presets = load_presets()
    new_presets = [p for p in presets if p["id"] != preset_id]
    if len(new_presets) == len(presets):
        return False
    with open(PRESETS_FILE, "w", encoding="utf-8") as f:
        json.dump(new_presets, f, ensure_ascii=False, indent=2)
    return True
