import io
import json
import os
import shutil
import urllib.request
import zipfile
from typing import Dict, Any

APP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
CONFIG_FILE = os.path.join(APP_ROOT, "backend", "data", "config.json")


def load_config() -> Dict[str, Any]:
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    if not os.path.exists(CONFIG_FILE):
        cfg = {"github_repo": "", "branch": "main", "version": "1.0.0"}
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return cfg
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return cfg


def check_for_update(repo: str = "", branch: str = "main") -> Dict[str, Any]:
    """Check GitHub latest commit SHA vs local last_sha to tell UI green (update available) vs red (up to date)."""
    cfg = load_config()
    target_repo = (repo or cfg.get("github_repo", "")).strip()
    if not target_repo or "/" not in target_repo:
        return {"has_update": False, "latest_sha": "", "local_sha": cfg.get("last_sha", "")}
    try:
        api_url = f"https://api.github.com/repos/{target_repo}/commits/{branch}"
        req = urllib.request.Request(api_url, headers={"User-Agent": "BriefCut-Studio-Updater/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            info = json.loads(resp.read().decode("utf-8"))
        latest_sha = info.get("sha", "")
        local_sha = cfg.get("last_sha", "")
        return {
            "has_update": bool(latest_sha and latest_sha != local_sha),
            "latest_sha": latest_sha,
            "local_sha": local_sha,
        }
    except Exception:
        return {"has_update": False, "latest_sha": "", "local_sha": cfg.get("last_sha", "")}


def update_from_github(repo: str = "", branch: str = "main") -> Dict[str, Any]:
    """
    100% Pure-Python Auto-Updater (no git required on user's machine).
    Downloads https://github.com/<owner>/<repo>/archive/refs/heads/<branch>.zip
    and updates app files while preserving user's custom presets.json & config.json.
    """
    cfg = load_config()
    target_repo = (repo or cfg.get("github_repo", "")).strip()
    target_repo = target_repo.replace("https://github.com/", "").replace("http://github.com/", "").strip("/")
    if target_repo.endswith(".git"):
        target_repo = target_repo[:-4]

    if not target_repo or "/" not in target_repo:
        raise ValueError("ยังไม่ได้ตั้งค่า GitHub Repo (รูปแบบที่ถูกต้อง: username/BriefCut-Studio)")

    zip_url = f"https://github.com/{target_repo}/archive/refs/heads/{branch}.zip"
    req = urllib.request.Request(zip_url, headers={"User-Agent": "BriefCut-Studio-Updater/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        zip_bytes = resp.read()

    updated_files = 0
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for member in zf.namelist():
            if member.endswith("/"):
                continue
            # Strip top-level folder "<repo>-main/"
            parts = member.split("/", 1)
            if len(parts) < 2 or not parts[1]:
                continue
            rel = parts[1].replace("/", os.sep)
            # Preserve user's custom presets & config
            if rel.lower().endswith(os.path.join("data", "presets.json")) or rel.lower().endswith(os.path.join("data", "config.json")):
                continue
            dest = os.path.join(APP_ROOT, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with zf.open(member) as src_f, open(dest, "wb") as dst_f:
                shutil.copyfileobj(src_f, dst_f)
            updated_files += 1

    # Auto-sync Premiere Pro CEP panel if installed
    cep_dst = os.path.join(os.environ.get("APPDATA", ""), "Adobe", "CEP", "extensions", "com.briefcut.studio")
    panel_src = os.path.join(APP_ROOT, "premiere-panel")
    if os.path.exists(panel_src) and os.environ.get("APPDATA"):
        os.makedirs(cep_dst, exist_ok=True)
        for root_d, _, files in os.walk(panel_src):
            for fn in files:
                s = os.path.join(root_d, fn)
                r = os.path.relpath(s, panel_src)
                d = os.path.join(cep_dst, r)
                os.makedirs(os.path.dirname(d), exist_ok=True)
                shutil.copy2(s, d)

    chk = check_for_update(target_repo, branch)
    cfg["github_repo"] = target_repo
    cfg["branch"] = branch
    if chk.get("latest_sha"):
        cfg["last_sha"] = chk["latest_sha"]
    save_config(cfg)

    return {
        "updated": True,
        "repo": target_repo,
        "branch": branch,
        "files_updated": updated_files,
        "message": f"อัปเดตสำเร็จ ({updated_files} ไฟล์) กรุณารีสตาร์ท Launch_BriefCut.bat เพื่อใช้เวอร์ชันใหม่",
    }
