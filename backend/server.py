import os
import uuid
import threading
from typing import Dict, Any, List, Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from engine.presets import load_presets, save_preset, delete_preset
from engine.bg_remover import batch_remove_backgrounds
from engine.brief_parser import parse_brief_pdf
from engine.pipeline import run_full_pipeline
from engine.updater import load_config, save_config, update_from_github, check_for_update

app = FastAPI(title="BriefCut Studio API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend")
JOBS: Dict[str, Dict[str, Any]] = {}


class PipelineRequest(BaseModel):
    project_dir: str
    preset_id: str = "peace-por"
    brief_pdf_path: str = ""
    drive_brief_url: str = ""
    orientation: str = "vertical"
    run_whisper_srt: bool = True
    run_bg_remove: bool = True
    keep_footage_audio: bool = True


class RemoveBgRequest(BaseModel):
    file_paths: List[str]
    lum_thresh: int = 230
    sat_thresh: int = 30
    feather: float = 1.0


class ParseBriefRequest(BaseModel):
    pdf_path: str


class UpdateRequest(BaseModel):
    github_repo: str = ""
    branch: str = "main"


@app.get("/api/config")
def api_get_config():
    return load_config()


@app.get("/api/check-update")
def api_check_update():
    return check_for_update()


@app.post("/api/update")
def api_update(req: UpdateRequest):
    try:
        return update_from_github(repo=req.github_repo, branch=req.branch)
    except Exception as e:
        raise HTTPException(400, str(e))


@app.get("/api/health")
def health():
    return {"status": "ok", "app": "BriefCut Studio", "mode": "offline-ready"}


@app.get("/api/presets")
def api_get_presets():
    return {"presets": load_presets()}


@app.post("/api/presets")
def api_save_preset(preset: Dict[str, Any]):
    if not preset.get("id") or not preset.get("name"):
        raise HTTPException(400, "Preset must include 'id' and 'name'")
    return {"preset": save_preset(preset)}


@app.delete("/api/presets/{preset_id}")
def api_delete_preset(preset_id: str):
    ok = delete_preset(preset_id)
    if not ok:
        raise HTTPException(404, "Preset not found")
    return {"deleted": True}


@app.post("/api/parse-brief")
def api_parse_brief(req: ParseBriefRequest):
    if not os.path.exists(req.pdf_path):
        raise HTTPException(404, "Brief PDF not found")
    return parse_brief_pdf(req.pdf_path)


@app.post("/api/remove-bg")
def api_remove_bg(req: RemoveBgRequest):
    results = batch_remove_backgrounds(
        req.file_paths,
        lum_thresh=req.lum_thresh,
        sat_thresh=req.sat_thresh,
        feather=req.feather,
    )
    return {"results": results}


@app.post("/api/run-pipeline")
def api_run_pipeline(req: PipelineRequest):
    job_id = str(uuid.uuid4())[:8]
    JOBS[job_id] = {"id": job_id, "status": "running", "logs": [], "result": None, "error": None}

    def worker():
        def log_fn(msg: str):
            JOBS[job_id]["logs"].append(msg)

        try:
            res = run_full_pipeline(
                project_dir=req.project_dir,
                preset_id=req.preset_id,
                brief_pdf_path=req.brief_pdf_path,
                drive_brief_url=req.drive_brief_url,
                orientation=req.orientation,
                run_whisper_srt=req.run_whisper_srt,
                run_bg_remove=req.run_bg_remove,
                keep_footage_audio=req.keep_footage_audio,
                log=log_fn,
            )
            JOBS[job_id]["result"] = res
            JOBS[job_id]["status"] = "done"
        except Exception as e:
            JOBS[job_id]["error"] = str(e)
            JOBS[job_id]["logs"].append(f"ERROR: {e}")
            JOBS[job_id]["status"] = "error"

    threading.Thread(target=worker, daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def api_get_job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "Job not found")
    return JOBS[job_id]


if os.path.exists(FRONTEND_DIR):
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIR), name="assets")

    @app.get("/")
    def index():
        return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8765)
