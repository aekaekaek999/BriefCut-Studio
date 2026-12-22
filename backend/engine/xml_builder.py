import os
import re
import urllib.parse
import xml.etree.ElementTree as ET
from xml.dom import minidom
from typing import Dict, Any, List


def path_to_url(full_path: str) -> str:
    p = full_path.replace("\\", "/")
    if len(p) >= 2 and p[1] == ":":
        return f"file://localhost/{p[0]}%3a{urllib.parse.quote(p[2:], safe='/')}"
    return "file://localhost/" + urllib.parse.quote(p, safe="/")


def detect_start_offset_sec(filename: str) -> float:
    """Auto-detect Thai offset hints in filename like 'เริ่มวินาทีที่0.05' or 'เริ่ม0.05'."""
    m = re.search(r"เริ่ม(?:วินาทีที่)?\s*(\d+)[.:](\d+)", filename)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    return 0.0


def build_premiere_xml(
    sequence_name: str,
    out_xml_path: str,
    width: int,
    height: int,
    fps: int,
    video_tracks: List[List[Dict[str, Any]]],
    audio_tracks: List[List[Dict[str, Any]]],
    markers: List[Dict[str, Any]],
    total_frames: int,
) -> str:
    """Generate Premiere Pro compatible FCP XML v4 with zero overlapping clips and full markers."""
    xmeml = ET.Element("xmeml", version="4")
    seq = ET.SubElement(xmeml, "sequence", id="seq-briefcut-main")
    ET.SubElement(seq, "name").text = sequence_name
    ET.SubElement(seq, "duration").text = str(max(1, total_frames))

    rate = ET.SubElement(seq, "rate")
    ET.SubElement(rate, "timebase").text = str(fps)
    ET.SubElement(rate, "ntsc").text = "FALSE"

    tc = ET.SubElement(seq, "timecode")
    tcr = ET.SubElement(tc, "rate")
    ET.SubElement(tcr, "timebase").text = str(fps)
    ET.SubElement(tcr, "ntsc").text = "FALSE"
    ET.SubElement(tc, "string").text = "00:00:00:00"
    ET.SubElement(tc, "frame").text = "0"
    ET.SubElement(tc, "displayformat").text = "NDF"

    media = ET.SubElement(seq, "media")
    video = ET.SubElement(media, "video")
    vfmt = ET.SubElement(video, "format")
    vsc = ET.SubElement(vfmt, "samplecharacteristics")
    vr = ET.SubElement(vsc, "rate")
    ET.SubElement(vr, "timebase").text = str(fps)
    ET.SubElement(vr, "ntsc").text = "FALSE"
    ET.SubElement(vsc, "width").text = str(width)
    ET.SubElement(vsc, "height").text = str(height)
    ET.SubElement(vsc, "anamorphic").text = "FALSE"
    ET.SubElement(vsc, "pixelaspectratio").text = "square"
    ET.SubElement(vsc, "fielddominance").text = "none"

    file_ids: Dict[str, str] = {}
    file_counter = [0]

    def attach_file(parent, full_path: str, is_audio: bool = False, dur_frames: int = 9000):
        if full_path in file_ids:
            ET.SubElement(parent, "file", id=file_ids[full_path])
            return
        file_counter[0] += 1
        fid = f"file-{file_counter[0]}"
        file_ids[full_path] = fid
        fe = ET.SubElement(parent, "file", id=fid)
        ET.SubElement(fe, "name").text = os.path.basename(full_path)
        ET.SubElement(fe, "pathurl").text = path_to_url(full_path)
        fr = ET.SubElement(fe, "rate")
        ET.SubElement(fr, "timebase").text = str(fps)
        ET.SubElement(fr, "ntsc").text = "FALSE"
        ET.SubElement(fe, "duration").text = str(max(1, dur_frames))
        fm = ET.SubElement(fe, "media")
        ext = os.path.splitext(full_path)[1].lower()
        is_video_file = ext in (".mp4", ".mov", ".mkv", ".avi")
        if not is_audio or is_video_file:
            fv = ET.SubElement(fm, "video")
            fsc = ET.SubElement(fv, "samplecharacteristics")
            ET.SubElement(fsc, "width").text = str(width)
            ET.SubElement(fsc, "height").text = str(height)
        if is_audio or is_video_file:
            fa = ET.SubElement(fm, "audio")
            fasc = ET.SubElement(fa, "samplecharacteristics")
            ET.SubElement(fasc, "depth").text = "16"
            ET.SubElement(fasc, "samplerate").text = "48000"
            ET.SubElement(fa, "channelcount").text = "2" if is_video_file else "1"

    clip_counter = [0]
    for clips in video_tracks:
        tr = ET.SubElement(video, "track")
        for c in clips:
            clip_counter[0] += 1
            ci = ET.SubElement(tr, "clipitem", id=f"vclip-{clip_counter[0]}")
            ET.SubElement(ci, "name").text = c["name"]
            ET.SubElement(ci, "enabled").text = "TRUE"
            dur_f = max(1, c["end_f"] - c["start_f"])
            src_in = c.get("src_in_f", 0)
            ET.SubElement(ci, "duration").text = str(dur_f)
            cr = ET.SubElement(ci, "rate")
            ET.SubElement(cr, "timebase").text = str(fps)
            ET.SubElement(cr, "ntsc").text = "FALSE"
            ET.SubElement(ci, "start").text = str(c["start_f"])
            ET.SubElement(ci, "end").text = str(c["end_f"])
            ET.SubElement(ci, "in").text = str(src_in)
            ET.SubElement(ci, "out").text = str(src_in + dur_f)
            attach_file(ci, c["path"], is_audio=False, dur_frames=c.get("file_dur_f", fps * 300))

    audio = ET.SubElement(media, "audio")
    afmt = ET.SubElement(audio, "format")
    asc = ET.SubElement(afmt, "samplecharacteristics")
    ET.SubElement(asc, "depth").text = "16"
    ET.SubElement(asc, "samplerate").text = "48000"

    aclip_counter = [0]
    for a_clips in audio_tracks:
        if not a_clips:
            continue
        atr = ET.SubElement(audio, "track")
        for ac in a_clips:
            aclip_counter[0] += 1
            ci = ET.SubElement(atr, "clipitem", id=f"aclip-{aclip_counter[0]}")
            ET.SubElement(ci, "name").text = ac["name"]
            ET.SubElement(ci, "enabled").text = "TRUE"
            dur_f = max(1, ac["end_f"] - ac["start_f"])
            ET.SubElement(ci, "duration").text = str(dur_f)
            cr = ET.SubElement(ci, "rate")
            ET.SubElement(cr, "timebase").text = str(fps)
            ET.SubElement(cr, "ntsc").text = "FALSE"
            ET.SubElement(ci, "start").text = str(ac["start_f"])
            ET.SubElement(ci, "end").text = str(ac["end_f"])
            ET.SubElement(ci, "in").text = str(ac["src_in_f"])
            ET.SubElement(ci, "out").text = str(ac["src_out_f"])
            attach_file(ci, ac["path"], is_audio=True, dur_frames=ac.get("file_dur_f", dur_f + 300))
            st = ET.SubElement(ci, "sourcetrack")
            ET.SubElement(st, "mediatype").text = "audio"
            ET.SubElement(st, "trackindex").text = "1"

    for mk in markers:
        m_el = ET.SubElement(seq, "marker")
        ET.SubElement(m_el, "name").text = mk["name"]
        ET.SubElement(m_el, "comment").text = mk.get("comment", "")
        ET.SubElement(m_el, "in").text = str(mk["frame"])
        ET.SubElement(m_el, "out").text = "-1"

    rough = ET.tostring(xmeml, encoding="utf-8")
    pretty = minidom.parseString(rough).toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")
    lines = pretty.splitlines()
    lines.insert(1, "<!DOCTYPE xmeml>")
    os.makedirs(os.path.dirname(out_xml_path), exist_ok=True)
    with open(out_xml_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return out_xml_path
