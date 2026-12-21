"""Servidor local do Thausem Editor (API + interface web)."""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, analysis, autoedit, media, render
from .profiles import PLATFORMS, PROFILES, public_profiles

WEB_DIR = Path(__file__).parent / "web"
WORKSPACE = Path(os.environ.get("THAUSEM_WORKSPACE", Path.cwd() / "workspace")).resolve()
PROJECTS = WORKSPACE / "projects"
PROJECTS.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Thausem Editor", version=__version__)
_lock = threading.RLock()
_analysis_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="analyze")
_render_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="render")
JOBS: dict[str, dict] = {}

EDITABLE = ("timeline", "shorts", "color", "audio", "export", "target_duration", "name")


# ---------------------------------------------------------------------------
# Persistência
# ---------------------------------------------------------------------------

def pdir(pid: str) -> Path:
    if not pid.isalnum():
        raise HTTPException(400, "id inválido")
    d = PROJECTS / pid
    if not d.exists():
        raise HTTPException(404, "Projeto não encontrado")
    return d


def load(pid: str) -> dict:
    with _lock:
        return json.loads((pdir(pid) / "project.json").read_text(encoding="utf-8"))


def save(project: dict) -> None:
    with _lock:
        d = PROJECTS / project["id"]
        tmp = d / "project.json.tmp"
        tmp.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
        tmp.replace(d / "project.json")


def update(pid: str, **fields: Any) -> dict:
    with _lock:
        p = load(pid)
        p.update(fields)
        save(p)
        return p


def source_path(p: dict) -> Path:
    return Path(p["source"]["path"])


# ---------------------------------------------------------------------------
# Análise em segundo plano
# ---------------------------------------------------------------------------

def _analyze_job(pid: str, opts: dict) -> None:
    try:
        p = load(pid)
        src = source_path(p)
        info = p["source"]
        d = PROJECTS / pid

        def prog(f: float, msg: str) -> None:
            update(pid, progress=round(0.1 + 0.85 * f, 3), message=msg)

        if media.needs_proxy(info):
            update(pid, progress=0.02, message="Gerando proxy de pré-visualização")
            media.make_proxy(src, d / "proxy.mp4")
            update(pid, proxy=True)
        a = analysis.analyze(src, info, list(PROFILES.values()), prog)
        a.save(d / "analysis.npz")
        edit = autoedit.auto_edit(a, opts["mode"], opts["target_duration"], opts["shorts_count"])
        with _lock:
            p = load(pid)
            p.update(edit)
            p.update(status="ready", progress=1.0, message="Pré-edição pronta")
            save(p)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        update(pid, status="error", message=f"Erro na análise: {exc}")


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

@app.get("/api/info")
def api_info() -> dict:
    return {
        "version": __version__,
        "modes": public_profiles(),
        "platforms": PLATFORMS,
        "ffmpeg": shutil.which(media.ffmpeg_bin()) is not None,
        "font": media.find_font() is not None,
    }


@app.get("/api/projects")
def list_projects() -> list[dict]:
    out = []
    for d in sorted(PROJECTS.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        f = d / "project.json"
        if f.exists():
            p = json.loads(f.read_text(encoding="utf-8"))
            out.append({k: p.get(k) for k in ("id", "name", "mode", "status", "created", "target_duration")}
                       | {"duration": p["source"]["duration"]})
    return out


@app.post("/api/projects")
async def create_project(
    file: UploadFile | None = File(None),
    path: str = Form(""),
    mode: str = Form("free"),
    target_duration: float = Form(60.0),
    shorts_count: int = Form(3),
) -> dict:
    if mode not in PROFILES:
        raise HTTPException(400, f"Modo inválido: {mode}")
    pid = uuid.uuid4().hex[:12]
    d = PROJECTS / pid
    d.mkdir(parents=True)
    try:
        if file is not None and file.filename:
            ext = Path(file.filename).suffix.lower() or ".mp4"
            dst = d / f"source{ext}"
            with dst.open("wb") as fh:
                while chunk := await file.read(8 * 1024 * 1024):
                    fh.write(chunk)
            name = Path(file.filename).stem
        elif path:
            dst = Path(path).expanduser().resolve()
            if not dst.is_file():
                raise HTTPException(400, "Arquivo não encontrado no caminho informado.")
            name = dst.stem
        else:
            raise HTTPException(400, "Envie um arquivo de vídeo ou informe o caminho.")
        info = media.probe(dst)
    except HTTPException:
        shutil.rmtree(d, ignore_errors=True)
        raise
    except media.MediaError as exc:
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(400, str(exc)) from exc
    project = {
        "id": pid,
        "name": name,
        "created": time.time(),
        "status": "analyzing",
        "progress": 0.0,
        "message": "Na fila",
        "mode": mode,
        "target_duration": target_duration,
        "source": {**info, "path": str(dst)},
        "proxy": False,
        "music": None,
        "timeline": [],
        "shorts": [],
        "outputs": [],
    }
    save(project)
    _analysis_pool.submit(_analyze_job, pid, {
        "mode": mode, "target_duration": target_duration, "shorts_count": shorts_count})
    return project


@app.get("/api/projects/{pid}")
def get_project(pid: str) -> dict:
    return load(pid)


@app.put("/api/projects/{pid}")
def put_project(pid: str, body: dict = Body(...)) -> dict:
    with _lock:
        p = load(pid)
        for k in EDITABLE:
            if k in body:
                p[k] = body[k]
        save(p)
        return p


@app.delete("/api/projects/{pid}")
def delete_project(pid: str) -> dict:
    shutil.rmtree(pdir(pid), ignore_errors=True)
    return {"ok": True}


@app.post("/api/projects/{pid}/autoedit")
def rerun_autoedit(pid: str, body: dict = Body(...)) -> dict:
    p = load(pid)
    f = pdir(pid) / "analysis.npz"
    if not f.exists():
        raise HTTPException(409, "A análise ainda não terminou.")
    mode = body.get("mode", p.get("mode", "free"))
    if mode not in PROFILES:
        raise HTTPException(400, "Modo inválido")
    a = analysis.Analysis.load(f)
    edit = autoedit.auto_edit(
        a, mode, float(body.get("target_duration", p.get("target_duration", 60))),
        int(body.get("shorts_count", 3)), bool(body.get("teaser", True)), bool(body.get("effects", True)))
    with _lock:
        p = load(pid)
        parts = body.get("parts") or ["timeline", "shorts", "color", "audio"]
        for k, v in edit.items():
            if k in ("timeline", "shorts", "color", "audio") and k not in parts:
                continue
            p[k] = v
        save(p)
        return p


@app.get("/api/projects/{pid}/media")
def get_media(pid: str):
    p = load(pid)
    proxy = pdir(pid) / "proxy.mp4"
    f = proxy if p.get("proxy") and proxy.exists() else source_path(p)
    return FileResponse(f)


@app.post("/api/projects/{pid}/music")
async def upload_music(pid: str, file: UploadFile = File(...)) -> dict:
    d = pdir(pid)
    for old in d.glob("music.*"):
        old.unlink()
    dst = d / f"music{Path(file.filename or 'm.mp3').suffix.lower() or '.mp3'}"
    with dst.open("wb") as fh:
        while chunk := await file.read(4 * 1024 * 1024):
            fh.write(chunk)
    return update(pid, music={"file": dst.name, "name": file.filename})


@app.get("/api/projects/{pid}/music_file")
def get_music(pid: str):
    p = load(pid)
    if not p.get("music"):
        raise HTTPException(404, "Sem música")
    return FileResponse(pdir(pid) / p["music"]["file"])


@app.delete("/api/projects/{pid}/music")
def delete_music(pid: str) -> dict:
    for old in pdir(pid).glob("music.*"):
        old.unlink()
    return update(pid, music=None)


def _render_job(jid: str, pid: str, targets: list[dict]) -> None:
    job = JOBS[jid]
    try:
        p = load(pid)
        d = PROJECTS / pid
        music = d / p["music"]["file"] if p.get("music") else None
        outs = []
        for i, t in enumerate(targets):
            stamp = time.strftime("%Y%m%d-%H%M%S")
            if t["target"] == "main":
                name = f"{p['name']}_{p.get('mode')}_youtube_{stamp}.mp4"
                tgt, sid = "main", None
            else:
                sh = next(s for s in p["shorts"] if s["id"] == t["short_id"])
                name = f"{p['name']}_{sh['platform']}_{sh['id']}_{stamp}.mp4"
                tgt, sid = sh["platform"], sh["id"]
            label = t.get("label", name)

            def prog(f: float, msg: str, i=i, label=label) -> None:
                job.update(progress=(i + f) / len(targets), message=f"{label}: {msg}")

            out = render.render(p, tgt, source_path(p), d / "outputs" / safe_name(name),
                                d / f"work_{jid}", short_id=sid, music_path=music, progress=prog)
            outs.append({"file": out.name, "label": label, "target": t["target"],
                         "url": f"/api/projects/{pid}/outputs/{out.name}"})
            job["outputs"] = outs
        with _lock:
            p = load(pid)
            p["outputs"] = outs + p.get("outputs", [])
            save(p)
        job.update(status="done", progress=1.0, message="Renderização concluída")
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        job.update(status="error", message=str(exc)[-800:])


def safe_name(name: str) -> str:
    keep = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
    return keep[:150]


@app.post("/api/projects/{pid}/render")
def start_render(pid: str, body: dict = Body(...)) -> dict:
    p = load(pid)
    if p.get("status") != "ready":
        raise HTTPException(409, "Projeto ainda não está pronto.")
    targets = body.get("targets") or [{"target": "main"}]
    for t in targets:
        if t.get("target") == "short":
            sh = next((s for s in p["shorts"] if s["id"] == t.get("short_id")), None)
            if sh is None:
                raise HTTPException(400, "Corte não encontrado")
            t["label"] = f"{PLATFORMS[sh['platform']]['label']} — {sh['name']}"
        else:
            t["target"] = "main"
            t["label"] = "YouTube (vídeo principal)"
    jid = uuid.uuid4().hex[:10]
    JOBS[jid] = {"id": jid, "project": pid, "status": "running", "progress": 0.0,
                 "message": "Na fila", "outputs": []}
    _render_pool.submit(_render_job, jid, pid, targets)
    return JOBS[jid]


@app.get("/api/jobs/{jid}")
def get_job(jid: str) -> dict:
    if jid not in JOBS:
        raise HTTPException(404, "Tarefa não encontrada")
    return JOBS[jid]


@app.get("/api/projects/{pid}/outputs/{name}")
def get_output(pid: str, name: str, download: int = 0):
    f = (pdir(pid) / "outputs" / name).resolve()
    if f.parent != (pdir(pid) / "outputs").resolve() or not f.exists():
        raise HTTPException(404, "Arquivo não encontrado")
    return FileResponse(f, filename=name if download else None)


@app.exception_handler(render.RenderError)
def _render_error(_, exc: render.RenderError):
    return JSONResponse({"detail": str(exc)}, status_code=500)


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
