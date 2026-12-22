import re
from typing import Dict, Any, List
from pypdf import PdfReader


DRIVE_FILE_RE = re.compile(r"drive\.google\.com/file/d/([A-Za-z0-9_-]+)")
DRIVE_FOLDER_RE = re.compile(r"drive\.google\.com/drive/folders/([A-Za-z0-9_-]+)")
GDOC_RE = re.compile(r"docs\.google\.com/document/d/([A-Za-z0-9_-]+)")
SCENE_RE = re.compile(r"(Scene\s*\d+(?:\s*\([^)]+\))?|Outro)", re.IGNORECASE)

# Standard Thai PUA (Private Use Area U+F700-U+F71A) -> Standard Unicode Thai map
THAI_PUA_MAP = str.maketrans({
    "\uf700": "\u0e10",  # ฐ
    "\uf701": "\u0e34",  # ิ
    "\uf702": "\u0e35",  # ี
    "\uf703": "\u0e36",  # ึ
    "\uf704": "\u0e37",  # ื
    "\uf705": "\u0e48",  # ่
    "\uf706": "\u0e49",  # ้
    "\uf707": "\u0e4a",  # ๊
    "\uf708": "\u0e4b",  # ๋
    "\uf709": "\u0e4c",  # ์
    "\uf70a": "\u0e48",  # ่
    "\uf70b": "\u0e49",  # ้
    "\uf70c": "\u0e4a",  # ๊
    "\uf70d": "\u0e4b",  # ๋
    "\uf70e": "\u0e4c",  # ์
    "\uf70f": "\u0e0d",  # ญ
    "\uf710": "\u0e31",  # ั
    "\uf711": "\u0e47",  # ็
    "\uf712": "\u0e47",  # ็
    "\uf713": "\u0e48",  # ่
    "\uf714": "\u0e49",  # ้
    "\uf715": "\u0e4a",  # ๊
    "\uf716": "\u0e4b",  # ๋
    "\uf717": "\u0e4c",  # ์
    "\uf718": "\u0e38",  # ุ
    "\uf719": "\u0e39",  # ู
    "\uf71a": "\u0e3a",  # ฺ
})


def normalize_thai_pdf_text(text: str) -> str:
    """Convert legacy Thai PDF PUA glyphs (which show as ▯ tofu boxes) into clean Unicode Thai."""
    t = text.translate(THAI_PUA_MAP)
    t = t.replace("\u0e4d\u0e32", "\u0e33")  # นิคหิต + สระอา -> สระอำ
    t = re.sub(r"[\ue000-\uf8ff]", "", t)    # Strip any remaining PUA characters
    return t


def extract_drive_id(url: str) -> Dict[str, str] | None:
    if "tiktok.com" in url.lower():
        return None
    m_gdoc = GDOC_RE.search(url)
    if m_gdoc:
        return {"type": "gdoc", "id": m_gdoc.group(1), "url": url}
    m_folder = DRIVE_FOLDER_RE.search(url)
    if m_folder:
        return {"type": "folder", "id": m_folder.group(1), "url": url}
    m_file = DRIVE_FILE_RE.search(url)
    if m_file:
        return {"type": "file", "id": m_file.group(1), "url": url}
    return None


def parse_brief_pdf(pdf_path: str) -> Dict[str, Any]:
    """
    100% Offline deterministic PDF brief parser (no cloud AI required).
    Extracts per-page text, Scene headers, Scripts, Remarks, and embedded Drive hyperlinks.
    """
    reader = PdfReader(pdf_path)
    pages_data: List[Dict[str, Any]] = []
    all_folders: List[str] = []
    all_files: List[str] = []

    for idx, page in enumerate(reader.pages, 1):
        text = normalize_thai_pdf_text(page.extract_text() or "")
        uris: List[str] = []
        annots = page.get("/Annots") or []
        for annot_ref in annots:
            try:
                annot = annot_ref.get_object()
                a = annot.get("/A")
                if a and "/URI" in a:
                    u = str(a["/URI"])
                    uris.append(u)
                    parsed = extract_drive_id(u)
                    if parsed:
                        if parsed["type"] == "folder" and parsed["id"] not in all_folders:
                            all_folders.append(parsed["id"])
                        elif parsed["type"] == "file" and parsed["id"] not in all_files:
                            all_files.append(parsed["id"])
            except Exception:
                continue

        scene_match = SCENE_RE.search(text)
        scene_label = scene_match.group(1).strip() if scene_match else (f"Overview" if idx == 1 else f"Page {idx}")

        # Extract script line if present
        script = ""
        m_script = re.search(r"Script\s*:\s*(.+?)(?:\n(?:Insert|ฟุต|พื้นหลัง|เสียงพิธีกร)|$)", text, re.S)
        if m_script:
            script = " ".join(m_script.group(1).split())

        pages_data.append({
            "page": idx,
            "scene": scene_label,
            "script": script,
            "raw_text": text.strip(),
            "links": uris,
        })

    return {
        "pdf_path": pdf_path,
        "page_count": len(reader.pages),
        "drive_folders": all_folders,
        "drive_files": all_files,
        "pages": pages_data,
    }
