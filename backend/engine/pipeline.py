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
                        # Use drive.usercontent.google.com with confirm=t so large videos (>25MB) download cleanly!
                        dl_url = f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t"
                        req = urllib.request.Request(dl_url, headers={"User-Agent": "Mozilla/5.0"})
                        with urllib.request.urlopen(req, timeout=120) as resp:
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

    # Locate VO / Speaker A-Roll files in STRICT natural Scene order (S1, S2, ..., S9, S10, S11, S12)
    vo_dir = os.path.join(project_dir, "01_Voice_Over")
    footage_dir = os.path.join(project_dir, "02_Footage")

    def _walk_sorted(base_dir: str):
        out = []
        for root_d, dirs, files in os.walk(base_dir):
            dirs[:] = sorted([d for d in dirs if "originals_backup" not in d.lower()], key=_natural_key)
            for fn in sorted(files, key=_natural_key):
                out.append(os.path.join(root_d, fn))
        return out

    vo_candidates = []
    for ext in ("*.wav", "*.mp3", "*.m4a", "*.aac"):
        vo_candidates.extend(glob.glob(os.path.join(vo_dir, ext)))
    if not vo_candidates:
        for ext in ("*.wav", "*.mp3", "*.m4a"):
            vo_candidates.extend(glob.glob(os.path.join(project_dir, ext)))
    vo_candidates = sorted(set(vo_candidates), key=_natural_key)

    # Fallback: if no separate .wav VO, collect Speaker A-Roll video clips (.MOV first, or .mp4 with audio) in S1->S12 order!
    speaker_mode = False
    if not vo_candidates:
        all_walked = _walk_sorted(footage_dir)
        mov_clips = [p for p in all_walked if os.path.splitext(p)[1].lower() == ".mov" and has_audio_stream(p)]
        if mov_clips:
            vo_candidates = mov_clips
            speaker_mode = True
            log(f"3/6 Found {len(vo_candidates)} Speaker A-Roll (.MOV) clips in S1->S12 order.")
        else:
            mp4_aud = [p for p in all_walked if os.path.splitext(p)[1].lower() == ".mp4" and has_audio_stream(p)]
            if mp4_aud:
                vo_candidates = mp4_aud
                speaker_mode = True
                log(f"3/6 Found {len(vo_candidates)} video clips with audio in S1->S12 order.")

    audio_tracks: List[List[Dict[str, Any]]] = [[], []]  # A1 = Main VO / Speaker A-Roll, A2+ = B-Roll audio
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
        log(f"3/6 Processing {len(vo_candidates)} main voice/speaker clip(s) in exact brief order...")
        for idx, vp in enumerate(vo_candidates, 1):
            is_audio_only = os.path.splitext(vp)[1].lower() in (".wav", ".mp3", ".m4a", ".aac")
            if preset.get("trim_silence", True) and has_audio_stream(vp):
                sin_s, sout_s, raw_dur = detect_speech_bounds(vp, noise_db=int(preset.get("silence_db", -35)))
            else:
                raw_dur = probe_duration(vp) or 4.0
                sin_s, sout_s = 0.0, raw_dur

            in_f = int(round(sin_s * fps))
            out_f = int(round(sout_s * fps))
            dur_f = max(1, out_f - in_f)
            start_f = cursor_f
            end_f = cursor_f + dur_f

            # Extract scene number from parent folder name (e.g. S1, S2, S10) if present
            rel_vp = os.path.relpath(vp, footage_dir) if speaker_mode else ""
            m_sc = re.search(r"(?:^|[\\/])S\.?(\d+)(?:_|\b|[\\/])", rel_vp, re.IGNORECASE)
            sc_num = int(m_sc.group(1)) if m_sc else idx

            c = {
                "name": f"S{sc_num}_{os.path.basename(vp)}",
                "path": vp,
                "scene_num": sc_num,
                "is_speaker_video": not is_audio_only,
                "start_f": start_f,
                "end_f": end_f,
                "src_in_f": in_f,
                "src_out_f": out_f,
                "file_dur_f": max(1, int(round(raw_dur * fps))),
            }
            a1_vo_clips.append(c)
            place_on_free_audio_track(c, min_track=0)  # Main VO / Speaker ALWAYS on A1!
            if has_audio_stream(vp):
                b_script = ""
                if brief_data and sc_num < len(brief_data["pages"]):
                    b_script = brief_data["pages"][sc_num].get("script", "")
                vo_for_whisper.append({
                    "path": vp,
                    "timeline_start_s": start_f / fps,
                    "src_in_s": in_f / fps,
                    "src_out_s": out_f / fps,
                    "brief_script": b_script,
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

    # Scan footage in natural S1->S12 order & optionally remove light/dark backgrounds
    all_visuals = [
        p for p in _walk_sorted(footage_dir)
        if os.path.splitext(p)[1].lower() in (".mp4", ".mov", ".png", ".jpg", ".jpeg", ".jfif")
    ]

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

    # Compute full span (start_f -> end_f) for each scene_num across multi-take speaker clips
    scene_spans: Dict[int, Dict[str, int]] = {}
    for idx, ac in enumerate(scene_slots, 1):
        sn = ac.get("scene_num", idx)
        if sn not in scene_spans:
            scene_spans[sn] = {"start_f": ac["start_f"], "end_f": ac["end_f"]}
        else:
            scene_spans[sn]["start_f"] = min(scene_spans[sn]["start_f"], ac["start_f"])
            scene_spans[sn]["end_f"] = max(scene_spans[sn]["end_f"], ac["end_f"])

    placed_scene_overlays = set()
    for idx, ac in enumerate(scene_slots, 1):
        sc_start = ac["start_f"]
        sc_end = ac["end_f"]
        sc_num = ac.get("scene_num", idx)
        full_sc_start = scene_spans[sc_num]["start_f"]
        full_sc_end = scene_spans[sc_num]["end_f"]

        # 1. If this slot is a Speaker A-Roll video, place it cleanly on V1 synced 1:1 with A1!
        start_overlay_track = 0
        if ac.get("is_speaker_video") and ac.get("path"):
            place_on_free_track({
                "name": ac["name"],
                "path": ac["path"],
                "start_f": sc_start,
                "end_f": sc_end,
                "src_in_f": ac["src_in_f"],
                "file_dur_f": ac["file_dur_f"],
            }, min_track=0)
            start_overlay_track = 1

        # 2. Find B-roll / overlay files belonging to Scene sc_num (stretch across full scene span!)
        sc_files = [
            p for p in all_visuals
            if p not in vo_candidates
            and re.search(rf"(?:^|[\\/])S\.?{sc_num}(?:_|\b|[\\/])", os.path.relpath(p, footage_dir), re.IGNORECASE)
        ]
        if sc_num in placed_scene_overlays:
            sc_files = []
        elif sc_files:
            placed_scene_overlays.add(sc_num)

        # Place each overlay on its own clean layer (V2, V3, V4...), syncing to matching SRT phrase when possible!
        for layer_idx, fp in enumerate(sc_files):
            stem = os.path.splitext(os.path.basename(fp))[0]
            offset_s = detect_start_offset_sec(os.path.basename(fp))
            is_vid = os.path.splitext(fp)[1].lower() in (".mp4", ".mov")
            p_dur_f = int(round((probe_duration(fp) or 10.0) * fps)) if is_vid else fps * 300
            src_in_f = min(int(round(offset_s * fps)), max(0, p_dur_f - 1))

            clip_start_f = full_sc_start
            if srt_blocks:
                kw = re.sub(r"^(?:S\.?\d+_|ฟุต|ภาพ|พื้นหลัง)", "", stem).strip()
                if len(kw) >= 3:
                    for b in srt_blocks:
                        b_sf = int(round(b["start_s"] * fps))
                        if full_sc_start <= b_sf < full_sc_end and (kw[:4] in b["text"] or b["text"] in kw):
                            clip_start_f = b_sf
                            break

            clip_end_f = min(full_sc_end, clip_start_f + max(1, p_dur_f - src_in_f)) if is_vid else full_sc_end
            if clip_end_f > clip_start_f:
                place_on_free_track({
                    "name": f"S{sc_num}_{stem}",
                    "path": fp,
                    "start_f": clip_start_f,
                    "end_f": clip_end_f,
                    "src_in_f": src_in_f,
                    "file_dur_f": p_dur_f,
                }, min_track=start_overlay_track + layer_idx)
                if is_vid and keep_footage_audio and has_audio_stream(fp):
                    place_on_free_audio_track({
                        "name": f"AUD_S{sc_num}_{stem}",
                        "path": fp,
                        "start_f": clip_start_f,
                        "end_f": clip_end_f,
                        "src_in_f": src_in_f,
                        "src_out_f": src_in_f + (clip_end_f - clip_start_f),
                        "file_dur_f": p_dur_f,
                    }, min_track=1)

        comment = ""
        if brief_data and sc_num < len(brief_data["pages"]):
            comment = brief_data["pages"][sc_num].get("script", "")
        markers.append({"frame": sc_start, "name": f"Scene {sc_num}", "comment": comment})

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
