import os
import re
import glob
import shutil
import subprocess
from typing import Dict, Any, List, Callable

from .presets import get_preset
from .brief_parser import parse_brief_pdf, extract_drive_id
from .vo_processor import detect_speech_bounds, probe_duration, has_audio_stream, transcribe_vo_files, write_srt
from .bg_remover import batch_remove_backgrounds
from .xml_builder import build_premiere_xml, detect_start_offset_sec


def _natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", os.path.basename(s))]


def run_full_pipeline(
    project_dir: str,
    preset_id: str,
    brief_pdf_path: str = "",
    drive_brief_url: str = "",
    orientation: str = "auto",
    run_whisper_srt: bool = True,
    run_bg_remove: bool = True,
    keep_footage_audio: bool = True,
    log: Callable[[str], None] = print,
) -> Dict[str, Any]:
    preset = get_preset(preset_id)
    fps = int(preset.get("fps", 30))
    if orientation == "vertical":
        width, height = 1080, 1920
    elif orientation == "horizontal":
        width, height = 1920, 1080
    else:
        width = int(preset.get("width", 1080))
        height = int(preset.get("height", 1920))

    log(f"Starting BriefCut pipeline | Preset: {preset['name']} ({width}x{height} @ {fps}fps)")
    os.makedirs(project_dir, exist_ok=True)
    for folder in preset.get("folders", []):
        os.makedirs(os.path.join(project_dir, folder), exist_ok=True)
    log("1/6 Folder structure verified.")

    # Optional: download brief PDF from Google Drive OR Google Docs link (pure Python, no CLI needed)
    if drive_brief_url and not brief_pdf_path:
        info = extract_drive_id(drive_brief_url)
        if info and info["type"] in ("file", "gdoc"):
            dest_pdf = os.path.join(project_dir, "00_Brief", "brief_downloaded.pdf")
            src_label = "Google Docs (export PDF)" if info["type"] == "gdoc" else "Google Drive"
            log(f"Downloading brief PDF from {src_label} ({info['id']})...")
            try:
                import urllib.request
                if info["type"] == "gdoc":
                    dl_url = f"https://docs.google.com/document/d/{info['id']}/export?format=pdf"
                else:
                    dl_url = f"https://drive.google.com/uc?export=download&id={info['id']}"
                req = urllib.request.Request(dl_url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = resp.read()
                if data[:4] == b"%PDF":
                    with open(dest_pdf, "wb") as f:
                        f.write(data)
                    brief_pdf_path = dest_pdf
                    log(f"Downloaded brief PDF successfully ({len(data)//1024} KB).")
                else:
                    log("Warning: File is private or requires sign-in. Please share as 'Anyone with the link' or download the PDF manually.")
            except Exception as e:
                log(f"Warning: Could not download brief ({e}). Continuing with local folder...")

    # Parse Brief PDF if available
    brief_data = None
    if brief_pdf_path and os.path.exists(brief_pdf_path):
        dest_brief = os.path.join(project_dir, "00_Brief", os.path.basename(brief_pdf_path))
        if os.path.abspath(brief_pdf_path) != os.path.abspath(dest_brief):
            shutil.copy2(brief_pdf_path, dest_brief)
        brief_data = parse_brief_pdf(dest_brief)
        log(f"2/6 Parsed brief PDF: {brief_data['page_count']} pages, {len(brief_data['drive_files'])} Drive file links.")

        # Auto-download linked VO & footage from Google Drive if 01_Voice_Over is empty
        vo_dir_check = os.path.join(project_dir, "01_Voice_Over")
        has_local_vo = any(glob.glob(os.path.join(vo_dir_check, ext)) for ext in ("*.wav", "*.mp3", "*.m4a"))
        if not has_local_vo and brief_data["drive_files"]:
            import urllib.request
            import urllib.parse
            log(f"Auto-downloading {len(brief_data['drive_files'])} linked files from Google Drive...")
            downloaded_ids = set()
            dl_ok = 0
            for page in brief_data["pages"]:
                sc_num = page["page"] - 1
                sc_tag = f"S{sc_num}" if sc_num >= 1 else "Extra"
                for u in page.get("links", []):
                    dinfo = extract_drive_id(u)
                    if not dinfo or dinfo["type"] != "file" or dinfo["id"] in downloaded_ids:
                        continue
                    fid = dinfo["id"]
                    downloaded_ids.add(fid)
                    try:
                        dl_url = f"https://drive.google.com/uc?export=download&id={fid}"
                        req = urllib.request.Request(dl_url, headers={"User-Agent": "Mozilla/5.0"})
                        with urllib.request.urlopen(req, timeout=45) as resp:
                            cd = resp.headers.get("Content-Disposition", "")
                            ct = (resp.headers.get("Content-Type") or "").lower()
                            data = resp.read()
                        if "text/html" in ct and len(data) < 200000:
                            continue
                        # Extract filename from Content-Disposition (fix Thai UTF-8 mojibake)
                        fname = ""
                        m_utf = re.search(r"filename\*=UTF-8''([^;\r\n]+)", cd, re.IGNORECASE)
                        m_std = re.search(r'filename="([^"]+)"', cd)
                        if m_utf:
                            fname = urllib.parse.unquote(m_utf.group(1), encoding="utf-8").strip()
                        elif m_std:
                            raw_fn = m_std.group(1).strip()
                            try:
                                fname = raw_fn.encode("latin-1").decode("utf-8")
                            except Exception:
                                fname = raw_fn
                        else:
                            fname = fid
                        fname = re.sub(r'[\\/:*?"<>|]+', "_", fname).strip()
                        ext = os.path.splitext(fname)[1].lower()
                        if not ext:
                            if "wav" in ct or data[:4] == b"RIFF":
                                ext = ".wav"
                            elif "mp4" in ct or b"ftyp" in data[4:12]:
                                ext = ".mp4"
                            elif "png" in ct or data[:4] == b"\x89PNG":
                                ext = ".png"
                            elif "jpeg" in ct or "jpg" in ct or data[:2] == b"\xff\xd8":
                                ext = ".jpg"
                            fname += ext
                        if ext in (".wav", ".mp3", ".m4a", ".aac"):
                            out_f = os.path.join(project_dir, "01_Voice_Over", fname)
                        else:
                            sc_dir = os.path.join(project_dir, "02_Footage", sc_tag)
                            os.makedirs(sc_dir, exist_ok=True)
                            out_f = os.path.join(sc_dir, fname)
                        with open(out_f, "wb") as wf:
                            wf.write(data)
                        dl_ok += 1
                    except Exception:
                        continue
            log(f"Auto-downloaded {dl_ok}/{len(downloaded_ids)} Drive files into 01_Voice_Over & 02_Footage.")
    else:
        log("2/6 No brief PDF provided — running in local folder auto-assembly mode.")

    # Locate VO files (audio-only first; fallback to video clips with audio or visual-only scenes)
    vo_dir = os.path.join(project_dir, "01_Voice_Over")
    footage_dir = os.path.join(project_dir, "02_Footage")
    vo_candidates = []
    for ext in ("*.wav", "*.mp3", "*.m4a", "*.aac"):
        vo_candidates.extend(glob.glob(os.path.join(vo_dir, ext)))
    if not vo_candidates:
        for ext in ("*.wav", "*.mp3", "*.m4a"):
            vo_candidates.extend(glob.glob(os.path.join(project_dir, ext)))
    vo_candidates = sorted(set(vo_candidates), key=_natural_key)

    # Fallback: check for talking-head / speaker .mp4/.mov clips in 02_Footage
    if not vo_candidates:
        for root_d, _, files in os.walk(footage_dir):
            if "_originals_backup" in root_d or "originals_backup" in root_d:
                continue
            for fn in sorted(files, key=_natural_key):
                if os.path.splitext(fn)[1].lower() in (".mp4", ".mov"):
                    vo_candidates.append(os.path.join(root_d, fn))
        if vo_candidates:
            log(f"3/6 No separate .wav VO found — using {len(vo_candidates)} video clip(s) as timeline timing.")

    audio_tracks: List[List[Dict[str, Any]]] = [[], []]  # A1 = VO, A2+ = Footage audio (expands dynamically)
    def place_on_free_audio_track(clip: Dict[str, Any], min_track: int = 0):
        while len(audio_tracks) <= min_track:
            audio_tracks.append([])
        for ti in range(min_track, len(audio_tracks)):
            tr = audio_tracks[ti]
            if not tr or tr[-1]["end_f"] <= clip["start_f"]:
                tr.append(clip)
                return
        audio_tracks.append([clip])

    a1_vo_clips = []
    vo_for_whisper = []
    cursor_f = 0

    if vo_candidates:
        log(f"3/6 Found {len(vo_candidates)} voice/video clip(s). Detecting speech bounds...")
        for idx, vp in enumerate(vo_candidates, 1):
            is_audio_only = os.path.splitext(vp)[1].lower() in (".wav", ".mp3", ".m4a", ".aac")
            if is_audio_only and preset.get("trim_silence", True):
                sin_s, sout_s, raw_dur = detect_speech_bounds(vp, noise_db=int(preset.get("silence_db", -35)))
            else:
                raw_dur = probe_duration(vp) or 4.0
                sin_s, sout_s = 0.0, raw_dur

            in_f = int(round(sin_s * fps))
            out_f = int(round(sout_s * fps))
            dur_f = max(1, out_f - in_f)
            start_f = cursor_f
            end_f = cursor_f + dur_f
            if is_audio_only:
                c = {
                    "name": f"VO_{os.path.basename(vp)}",
                    "path": vp,
                    "start_f": start_f,
                    "end_f": end_f,
                    "src_in_f": in_f,
                    "src_out_f": out_f,
                    "file_dur_f": max(1, int(round(raw_dur * fps))),
                }
                a1_vo_clips.append(c)
                place_on_free_audio_track(c, min_track=0)
            elif keep_footage_audio and has_audio_stream(vp):
                place_on_free_audio_track({
                    "name": f"AUD_{os.path.basename(vp)}",
                    "path": vp,
                    "start_f": start_f,
                    "end_f": end_f,
                    "src_in_f": in_f,
                    "src_out_f": out_f,
                    "file_dur_f": max(1, int(round(raw_dur * fps))),
                }, min_track=1)
            vo_for_whisper.append({
                "path": vp,
                "timeline_start_s": start_f / fps,
                "src_in_s": in_f / fps,
                "src_out_s": out_f / fps,
            })
            cursor_f = end_f
    else:
        # Pure visual/image brief without audio — create 4.0s per scene from brief pages
        num_scenes = max(1, (brief_data["page_count"] - 1) if brief_data else 5)
        log(f"3/6 No audio/video VO found — creating {num_scenes} visual scenes (4.0s each).")
        for idx in range(1, num_scenes + 1):
            dur_f = int(round(4.0 * fps))
            vo_for_whisper.append({
                "path": "",
                "timeline_start_s": cursor_f / fps,
                "src_in_s": 0.0,
                "src_out_s": 4.0,
                "start_f": cursor_f,
                "end_f": cursor_f + dur_f,
            })
            cursor_f += dur_f

    # Generate Offline Thai SRT (and keep blocks for phrase-to-timestamp matching!)
    proj_name = re.sub(r'[\\/:*?"<>|]+', "_", os.path.basename(os.path.normpath(project_dir))) or "BriefCut_Project"
    srt_path = ""
    srt_blocks: List[Dict[str, Any]] = []
    whisper_inputs = [v for v in vo_for_whisper if v.get("path")]
    if run_whisper_srt and whisper_inputs:
        log("4/6 Transcribing VO offline with faster-whisper (Thai)...")
        try:
            srt_blocks = transcribe_vo_files(whisper_inputs, preset.get("srt_rules", {}))
            if srt_blocks:
                srt_path = os.path.join(project_dir, "03_Subtitles", f"{proj_name}.srt")
                write_srt(srt_blocks, srt_path)
                log(f"Generated strict Thai SRT: {len(srt_blocks)} blocks -> {os.path.basename(srt_path)}")
            else:
                log("4/6 No speech detected in clips — skipped SRT.")
        except Exception as e:
            log(f"4/6 SRT skipped ({e})")
    else:
        log("4/6 Skipped SRT generation (no audio or disabled).")

    # Scan footage & optionally remove light backgrounds
    footage_dir = os.path.join(project_dir, "02_Footage")
    all_visuals = []
    for root_d, _, files in os.walk(footage_dir):
        if "_originals_backup" in root_d or "originals_backup" in root_d:
            continue
        for fn in sorted(files, key=_natural_key):
            if os.path.splitext(fn)[1].lower() in (".mp4", ".mov", ".png", ".jpg", ".jpeg", ".jfif"):
                all_visuals.append(os.path.join(root_d, fn))

    if run_bg_remove and all_visuals:
        img_targets = [p for p in all_visuals if os.path.splitext(p)[1].lower() in (".png", ".jpg", ".jpeg")]
        if img_targets:
            log(f"5/6 Batch removing light backgrounds on {len(img_targets)} images...")
            batch_remove_backgrounds(img_targets)
    else:
        log("5/6 Footage scan complete.")

    # Dynamic non-overlapping video track allocator (V1, V2, V3, V4...)
    video_tracks: List[List[Dict[str, Any]]] = [[]]
    markers = []

    def place_on_free_track(clip: Dict[str, Any], min_track: int = 0):
        while len(video_tracks) <= min_track:
            video_tracks.append([])
        for ti in range(min_track, len(video_tracks)):
            tr = video_tracks[ti]
            if not tr or tr[-1]["end_f"] <= clip["start_f"]:
                tr.append(clip)
                return
        video_tracks.append([clip])

    scene_slots = a1_vo_clips if a1_vo_clips else [
        {
            "start_f": int(round(v["timeline_start_s"] * fps)),
            "end_f": int(round((v["timeline_start_s"] + max(0.5, v["src_out_s"] - v["src_in_s"])) * fps)),
        }
        for v in vo_for_whisper
    ]

    for idx, ac in enumerate(scene_slots, 1):
        sc_start = ac["start_f"]
        sc_end = ac["end_f"]
        sc_files = [
            p for p in all_visuals
            if re.search(rf"(?:^|[\\/])S\.?{idx}(?:_|\b)", os.path.relpath(p, footage_dir), re.IGNORECASE)
        ]
        if not sc_files and idx - 1 < len(all_visuals):
            sc_files = [all_visuals[idx - 1]]

        # Place each visual on its own clean layer, syncing overlay start to matching SRT phrase when possible!
        for layer_idx, fp in enumerate(sc_files):
            stem = os.path.splitext(os.path.basename(fp))[0]
            offset_s = detect_start_offset_sec(os.path.basename(fp))
            is_vid = os.path.splitext(fp)[1].lower() in (".mp4", ".mov")
            p_dur_f = int(round((probe_duration(fp) or 10.0) * fps)) if is_vid else fps * 300
            src_in_f = min(int(round(offset_s * fps)), max(0, p_dur_f - 1))

            # Phrase-level sync: if overlay filename keyword appears in this scene's SRT blocks, start there!
            clip_start_f = sc_start
            if layer_idx > 0 and srt_blocks:
                kw = re.sub(r"^(?:S\.?\d+_|ฟุต|ภาพ|พื้นหลัง)", "", stem).strip()
                if len(kw) >= 3:
                    for b in srt_blocks:
                        b_sf = int(round(b["start_s"] * fps))
                        if sc_start <= b_sf < sc_end and (kw[:4] in b["text"] or b["text"] in kw):
                            clip_start_f = b_sf
                            break

            clip_end_f = min(sc_end, clip_start_f + max(1, p_dur_f - src_in_f)) if is_vid else sc_end
            if clip_end_f > clip_start_f:
                place_on_free_track({
                    "name": f"S{idx}_{stem}",
                    "path": fp,
                    "start_f": clip_start_f,
                    "end_f": clip_end_f,
                    "src_in_f": src_in_f,
                    "file_dur_f": p_dur_f,
                }, min_track=layer_idx)
                if is_vid and keep_footage_audio and fp not in vo_candidates and has_audio_stream(fp):
                    place_on_free_audio_track({
                        "name": f"AUD_S{idx}_{stem}",
                        "path": fp,
                        "start_f": clip_start_f,
                        "end_f": clip_end_f,
                        "src_in_f": src_in_f,
                        "src_out_f": src_in_f + (clip_end_f - clip_start_f),
                        "file_dur_f": p_dur_f,
                    }, min_track=1)

        comment = ""
        if brief_data and idx < len(brief_data["pages"]):
            comment = brief_data["pages"][idx].get("script", "")
        markers.append({"frame": sc_start, "name": f"Scene {idx}", "comment": comment})

    outro_f = int(round(float(preset.get("outro_seconds", 3.0)) * fps))
    total_f = cursor_f + outro_f
    if outro_f > 0:
        markers.append({"frame": cursor_f, "name": "Outro", "comment": f"Outro ({preset.get('outro_seconds', 3.0)}s)"})

    xml_path = os.path.join(project_dir, "05_Premiere_Project", f"{proj_name}.xml")
    build_premiere_xml(
        sequence_name=proj_name,
        out_xml_path=xml_path,
        width=width,
        height=height,
        fps=fps,
        video_tracks=video_tracks,
        audio_tracks=audio_tracks,
        markers=markers,
        total_frames=total_f,
    )
    log(f"6/6 Premiere Pro XML ready -> {os.path.basename(xml_path)} ({total_f/fps:.2f}s, {len(video_tracks)}V / {len([t for t in audio_tracks if t])}A tracks)")

    return {
        "project_dir": project_dir,
        "xml_path": xml_path,
        "srt_path": srt_path,
        "duration_seconds": round(total_f / fps, 2),
        "scenes_count": len(scene_slots),
        "visuals_count": len(all_visuals),
    }
