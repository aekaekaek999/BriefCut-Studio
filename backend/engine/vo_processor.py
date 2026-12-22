import os
import re
import subprocess
from typing import Dict, Any, List, Tuple
import numpy as np


def sec_to_srt_time(s: float) -> str:
    if s < 0:
        s = 0.0
    ms = int(round(s * 1000))
    hh = ms // 3600000
    ms %= 3600000
    mm = ms // 60000
    ms %= 60000
    ss = ms // 1000
    ms %= 1000
    return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"


def probe_duration(path: str) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
        text=True,
    ).strip()
    return float(out) if out else 0.0


def has_audio_stream(path: str) -> bool:
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "quiet", "-select_streams", "a", "-show_entries", "stream=codec_type", "-of", "default=noprint_wrappers=1:nokey=1", path],
            text=True,
        ).strip()
        return bool(out)
    except Exception:
        return False


def detect_speech_bounds(wav_path: str, noise_db: int = -35, pad_s: float = 0.08) -> Tuple[float, float, float]:
    """Use ffmpeg silencedetect to find clean non-destructive in/out trim points."""
    dur = probe_duration(wav_path)
    p = subprocess.run(
        ["ffmpeg", "-i", wav_path, "-af", f"silencedetect=noise={noise_db}dB:d=0.10", "-f", "null", "-"],
        stderr=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    starts = [float(m) for m in re.findall(r"silence_start:\s*([0-9.]+)", p.stderr)]
    ends = [float(m) for m in re.findall(r"silence_end:\s*([0-9.]+)", p.stderr)]

    src_in = 0.0
    if starts and starts[0] <= 0.05 and ends:
        src_in = max(0.0, ends[0] - pad_s)

    src_out = dur
    if starts and starts[-1] > src_in + 0.2:
        # Check if trailing silence goes to end
        if not ends or abs(ends[-1] - dur) < 0.2 or len(starts) > len(ends):
            src_out = min(dur, starts[-1] + pad_s)

    if src_out <= src_in + 0.1:
        return 0.0, dur, dur
    return round(src_in, 3), round(src_out, 3), round(dur, 3)


def apply_thai_srt_rules(text: str, rules: Dict[str, Any]) -> str:
    t = text.strip()
    t = re.sub(r"^[-*•#]+\s*", "", t)
    if rules.get("omit_khrap", True):
        t = re.sub(r"\s*ครับ\b", "", t)
    if rules.get("space_before_mai_yamok", True):
        t = re.sub(r"([^\s])ๆ", r"\1 ๆ", t)
    if rules.get("capitalize_english", True):
        t = re.sub(r"\b([a-z])([a-zA-Z0-9]*)\b", lambda m: m.group(1).upper() + m.group(2), t)
    return " ".join(t.split())


def transcribe_vo_files(
    vo_files: List[Dict[str, Any]],
    srt_rules: Dict[str, Any],
    model_size: str = "small",
) -> List[Dict[str, Any]]:
    """
    100% Offline Thai transcription via faster-whisper on CPU.
    vo_files items: {path, timeline_start_s, src_in_s, src_out_s}
    Returns list of SRT blocks: {index, start_s, end_s, text}
    """
    from faster_whisper import WhisperModel

    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    max_chars = int(srt_rules.get("max_chars", 22))
    blocks: List[Dict[str, Any]] = []

    for item in vo_files:
        pcm = subprocess.check_output(
            ["ffmpeg", "-v", "quiet", "-i", item["path"], "-f", "f32le", "-ac", "1", "-ar", "16000", "-"]
        )
        audio = np.frombuffer(pcm, dtype=np.float32)
        segments, _ = model.transcribe(audio, language="th", word_timestamps=True, beam_size=5)

        words = []
        for seg in segments:
            if seg.words:
                for w in seg.words:
                    words.append((w.start, w.end, w.word))

        # Group words into concise single-line blocks
        buf_text = ""
        buf_start = None
        buf_end = None
        for ws, we, wt in words:
            if buf_start is None:
                buf_start = ws
            if len((buf_text + wt).strip()) > max_chars and buf_text.strip():
                clean = apply_thai_srt_rules(buf_text, srt_rules)
                if clean:
                    t_s = item["timeline_start_s"] + max(0.0, buf_start - item["src_in_s"])
                    t_e = item["timeline_start_s"] + max(0.0, buf_end - item["src_in_s"])
                    if t_e > t_s:
                        blocks.append({"start_s": t_s, "end_s": t_e, "text": clean})
                buf_text = wt
                buf_start = ws
                buf_end = we
            else:
                buf_text += wt
                buf_end = we

        if buf_text.strip() and buf_start is not None and buf_end is not None:
            clean = apply_thai_srt_rules(buf_text, srt_rules)
            if clean:
                t_s = item["timeline_start_s"] + max(0.0, buf_start - item["src_in_s"])
                t_e = item["timeline_start_s"] + max(0.0, buf_end - item["src_in_s"])
                if t_e > t_s:
                    blocks.append({"start_s": t_s, "end_s": t_e, "text": clean})

    for i, b in enumerate(blocks, 1):
        b["index"] = i
    return blocks


def write_srt(blocks: List[Dict[str, Any]], out_path: str) -> str:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    lines = []
    for b in blocks:
        lines.append(f"{b['index']}\n{sec_to_srt_time(b['start_s'])} --> {sec_to_srt_time(b['end_s'])}\n{b['text']}\n")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return out_path
