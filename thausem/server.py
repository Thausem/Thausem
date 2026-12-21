"""Servidor web do Thausem Editor (API + interface).

Pensado para rodar num servidor (Docker/VPS) ou no próprio PC:
- login por senha (THAUSEM_PASSWORD), cookie de sessão HttpOnly;
- envio em partes de 8 MB com retomada (arquivos de vários GB, proxy reverso
  sem limite gigante de corpo);
- fila de análise e de exportação, com progresso e cancelamento;
- prévia de quadro exato, legendas automáticas, thumbnails e metadados.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import re
import shutil
import subprocess
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, ai, analysis, autoedit, beats, captions, media, overlay, publish, render, sfx
from . import brief, command_parser, commands, library, transitions, versions
from .config import load_settings
from .profiles import NEUTRAL_COLOR, PLATFORMS, PROFILES, SHORT_PLATFORMS, get_profile, public_profiles
from .retime import FREEZE_SPAN

S = load_settings()
WEB_DIR = Path(__file__).parent / "web"
VIDEO_EXT = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".flv", ".ts", ".m2ts", ".m4v", ".wmv"}
MUSIC_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus"}
LOGO_EXT = {".png", ".jpg", ".jpeg", ".webp"}
CHUNK = 8 * 1024 * 1024
COOKIE = "thausem_session"
ID_RE = re.compile(r"^[a-f0-9]{8,32}$")



@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    _recover()
    threading.Thread(target=_cleanup_loop, daemon=True, name="limpeza").start()
    yield


app = FastAPI(title="Thausem Editor", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan)
_lock = threading.RLock()
_analysis_pool = ThreadPoolExecutor(S.analysis_workers, thread_name_prefix="analise")
_render_pool = ThreadPoolExecutor(S.render_workers, thread_name_prefix="render")
_misc_pool = ThreadPoolExecutor(1, thread_name_prefix="extras")
_still_sem = threading.Semaphore(2)
JOBS: dict[str, dict] = {}
CANCEL: dict[str, threading.Event] = {}
PROGRESS: dict[str, dict] = {}
_upload_locks: dict[str, asyncio.Lock] = {}
_login_attempts: dict[str, list[float]] = {}
ai.configure(S.workspace / "claude.json")


# ---------------------------------------------------------------------------
# Autenticação
# ---------------------------------------------------------------------------

OPEN_PATHS = {"/", "/index.html", "/manifest.webmanifest", "/icon.svg", "/api/login", "/api/session",
              "/api/health", "/favicon.ico"}


def _token(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get(COOKIE)


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    path = request.url.path
    if S.auth_required and not (path in OPEN_PATHS or path.startswith(("/static/", "/assets/"))):
        if not S.check_token(_token(request)):
            return JSONResponse({"detail": "Faça login para continuar."}, status_code=401)
    response = await call_next(request)
    if path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    elif path.startswith("/static/"):          # depois de atualizar o editor, a tela nova aparece sem limpar o cache
        response.headers["Cache-Control"] = "no-cache"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


def _client_ip(request: Request) -> str:
    """IP de quem fez o pedido. Atrás de proxy (THAUSEM_TRUST_PROXY=1) usa o
    último salto do X-Forwarded-For, que é o que o proxy viu (o resto o
    cliente pode inventar)."""
    fwd = request.headers.get("x-forwarded-for", "") if S.trust_proxy else ""
    if fwd:
        return fwd.split(",")[-1].strip() or "?"
    return request.client.host if request.client else "?"


def _is_https(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    return S.trust_proxy and request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"


@app.post("/api/login")
def login(request: Request, body: dict = Body(...)) -> Response:
    if not S.auth_required:
        return JSONResponse({"ok": True})
    ip = _client_ip(request)
    now = time.time()
    tries = [t for t in _login_attempts.get(ip, []) if now - t < 300]
    if len(tries) >= 10:
        raise HTTPException(429, "Muitas tentativas. Espere alguns minutos.")
    if not S.check_token(str(body.get("password", ""))):
        tries.append(now)
        _login_attempts[ip] = tries
        raise HTTPException(401, "Senha incorreta.")
    _login_attempts.pop(ip, None)
    resp = JSONResponse({"ok": True})
    resp.set_cookie(COOKIE, S.session_token(), max_age=30 * 86400, httponly=True, samesite="lax",
                    secure=_is_https(request), path="/")
    return resp


@app.post("/api/logout")
def logout() -> Response:
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE, path="/")
    return resp


@app.get("/api/session")
def session(request: Request) -> dict:
    return {"auth_required": S.auth_required, "logged_in": S.check_token(_token(request))}


# ---------------------------------------------------------------------------
# Persistência
# ---------------------------------------------------------------------------

def _check_id(x: str) -> str:
    if not ID_RE.match(x or ""):
        raise HTTPException(400, "id inválido")
    return x


def pdir(pid: str) -> Path:
    d = S.projects_dir / _check_id(pid)
    if not (d / "project.json").exists():
        raise HTTPException(404, "Projeto não encontrado")
    return d


def load(pid: str) -> dict:
    with _lock:
        return json.loads((pdir(pid) / "project.json").read_text(encoding="utf-8"))


def save(project: dict) -> None:
    with _lock:
        d = S.projects_dir / project["id"]
        project["updated"] = time.time()
        tmp = d / "project.json.tmp"
        tmp.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
        tmp.replace(d / "project.json")


def update(pid: str, **fields: Any) -> dict:
    with _lock:
        p = load(pid)
        p.update(fields)
        save(p)
        return p


def mutate(pid: str, fn: Callable[[dict], Any]) -> dict:
    with _lock:
        p = load(pid)
        fn(p)
        save(p)
        return p


def source_path(p: dict) -> Path:
    src = p["source"]
    if src.get("file"):
        return S.projects_dir / p["id"] / src["file"]
    return Path(src["path"])


def load_analysis(pid: str) -> analysis.Analysis:
    f = pdir(pid) / "analysis.npz"
    if not f.exists():
        raise HTTPException(409, "A análise ainda não terminou.")
    return analysis.Analysis.load(f)


def music_path(pid: str, p: dict) -> Path | None:
    m = p.get("music") or {}
    if not m.get("file"):
        return None
    f = S.projects_dir / pid / "music" / m["file"]
    return f if f.exists() else None


def lut_path(pid: str, p: dict) -> Path | None:
    f = S.projects_dir / pid / "lut" / "look.cube"
    return f if f.exists() and p.get("lut") else None


def logo_path(pid: str, p: dict) -> Path | None:
    f = S.projects_dir / pid / "logo" / "logo.png"
    return f if f.exists() and (p.get("logo") or {}).get("file") else None


def media_dir(pid: str) -> Path:
    return S.projects_dir / pid / "library"


def new_id() -> str:
    return uuid.uuid4().hex[:12]


# ---------------------------------------------------------------------------
# Jobs (fila de tarefas)
# ---------------------------------------------------------------------------

def new_job(pid: str, kind: str, label: str) -> dict:
    jid = new_id()
    job = {"id": jid, "project": pid, "kind": kind, "label": label, "status": "queued", "progress": 0.0,
           "message": "Na fila", "error": None, "result": None, "created": time.time()}
    JOBS[jid] = job
    CANCEL[jid] = threading.Event()
    return job


def run_job(pool: ThreadPoolExecutor, job: dict, fn: Callable[[dict, threading.Event], Any]) -> None:
    def wrapper() -> None:
        ev = CANCEL[job["id"]]
        if ev.is_set():
            job.update(status="cancelled", message="Cancelado")
            return
        job.update(status="running", message="Começando")
        try:
            job["result"] = fn(job, ev)
            job.update(status="done", progress=1.0, message="Pronto")
        except render.RenderCancelled:
            job.update(status="cancelled", message="Cancelado")
        except Exception as exc:  # noqa: BLE001
            log_exc("tarefa")
            job.update(status="error", error=str(exc)[-1200:], message="Erro")
    pool.submit(wrapper)


def _prune_jobs() -> None:
    now = time.time()
    for ip, tries in list(_login_attempts.items()):
        if not any(now - t < 300 for t in tries):
            _login_attempts.pop(ip, None)
    for jid, j in list(JOBS.items()):
        if j["status"] in ("done", "error", "cancelled") and now - j["created"] > 6 * 3600:
            JOBS.pop(jid, None)
            CANCEL.pop(jid, None)


# ---------------------------------------------------------------------------
# Análise
# ---------------------------------------------------------------------------

def log_exc(what: str) -> None:
    """Erro no terminal e em workspace/thausem.log (para mandar quando algo falhar)."""
    txt = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Erro em {what}:\n{traceback.format_exc()}\n"
    with contextlib.suppress(Exception):   # console sem UTF-8 não pode derrubar o tratamento do erro
        print(txt, flush=True)
    with contextlib.suppress(OSError):
        with open(S.workspace / "thausem.log", "a", encoding="utf-8") as f:
            f.write(txt)


def _set_progress(pid: str, frac: float, msg: str) -> None:
    PROGRESS[pid] = {"progress": round(max(0.0, min(1.0, frac)), 3), "message": msg}


_apply_edit = autoedit.apply_edit


def _analyze(pid: str) -> None:
    try:
        p = load(pid)
        src = source_path(p)
        d = S.projects_dir / pid
        _set_progress(pid, 0.01, "Lendo o arquivo")
        info = media.probe(src)
        info = {**p.get("source", {}), **info}
        p = update(pid, source=info, status="analyzing")
        mediainfo: dict = {"proxy": False, "waves": []}

        # Vídeo leve para a prévia, em paralelo com a análise. Se o navegador já
        # toca o original, o editor abre sem esperar e a prévia leve entra depois.
        must_wait = media.needs_proxy(info)
        want_proxy = S.always_proxy or must_wait
        proxy = {"frac": 0.0, "err": None, "done": False}

        def make_proxy() -> None:
            tmp = d / "proxy.mp4.tmp.mp4"
            try:
                media.make_proxy(src, tmp, info, S.proxy_height,
                                 progress=lambda f: proxy.__setitem__("frac", f))
                tmp.replace(d / "proxy.mp4")
                proxy["done"] = True
                with contextlib.suppress(Exception):
                    mutate(pid, lambda q: q.setdefault("media", {}).__setitem__("proxy", True))
            except Exception as exc:  # noqa: BLE001
                proxy["err"] = str(exc)
                log_exc(f"prévia leve do projeto {pid}")
                tmp.unlink(missing_ok=True)

        th = threading.Thread(target=make_proxy, daemon=True, name=f"proxy-{pid}")
        if want_proxy:
            th.start()

        def make_film() -> None:
            try:
                iv = media.filmstrip_interval(info["duration"])
                mediainfo["filmstrip"] = media.make_filmstrip(src, d / "filmstrip.jpg", info, iv)
            except Exception:  # noqa: BLE001
                log_exc(f"miniaturas do projeto {pid}")

        th_film = threading.Thread(target=make_film, daemon=True, name=f"film-{pid}")
        th_film.start()

        def prog(f: float, msg: str) -> None:
            extra = f" · prévia {int(proxy['frac'] * 100)}%" if want_proxy and not proxy["done"] else ""
            _set_progress(pid, 0.05 + 0.80 * f, msg + extra)

        a = analysis.analyze(src, info, list(PROFILES.values()), prog, wave_path=d / "wave_0.bin")
        if info.get("has_audio"):
            mediainfo["waves"].append(0)
            _set_progress(pid, 0.86, "Separando as faixas de áudio")
            a.meta["tracks"] = analysis.inspect_tracks(src, info)
            for t in info.get("audio_tracks", [])[1:4]:
                try:
                    x = media.read_audio(src, 8000, t["index"], 1)
                    (d / f"wave_{t['index']}.bin").write_bytes(media.waveform_peaks(x, 8000, 50))
                    mediainfo["waves"].append(t["index"])
                except Exception:  # noqa: BLE001
                    pass
        a.save(d / "analysis.npz")
        _set_progress(pid, 0.9, "Montando a pré-edição")
        p = load(pid)
        opts = p.get("options", {})
        b = _brief_of(opts)
        prefs = b["prefs"] if b else {}
        edit = autoedit.auto_edit(a, opts.get("mode", "free"), float(opts.get("duration", 60)),
                                  opts.get("format"), int(opts.get("shorts_count", 3)),
                                  markers=p.get("markers") or [], tiktok60=bool(opts.get("tiktok60")),
                                  info=info, teaser=prefs.get("teaser"), effects=prefs.get("effects", True),
                                  prefs=prefs)
        _set_progress(pid, 0.93, "Gerando as miniaturas")
        th_film.join()
        if want_proxy and must_wait:
            while th.is_alive():
                _set_progress(pid, 0.94 + 0.059 * proxy["frac"],
                              f"Gerando a prévia leve ({int(proxy['frac'] * 100)}%)")
                th.join(1.0)
            if proxy["err"]:
                raise media.MediaError("Este vídeo não toca no navegador e a conversão para a prévia "
                                       f"falhou: {proxy['err'][-300:]}")

        brief_jobs: list[dict] = []

        def fin(q: dict) -> None:
            _apply_edit(q, edit, keep_user=False)
            mediainfo["proxy"] = proxy["done"] or (d / "proxy.mp4").exists()
            q["media"] = mediainfo
            q.setdefault("export", {})
            try:
                brief_jobs[:] = _apply_brief_ops(pid, q, b, a)
            except Exception:  # noqa: BLE001 - o pedido nunca impede o projeto de abrir
                log_exc(f"pedido inicial do projeto {pid}")
            if not (b and (b["unknown"] or b["vague"]) and ai.available()):
                q.update(status="ready", message="Pré-edição pronta", error=None)
        q = mutate(pid, fin)
        if q.get("status") != "ready":
            _set_progress(pid, 0.99, "O Claude está lendo o seu pedido")
            try:
                _brief_with_claude(pid, b)
            except Exception:  # noqa: BLE001
                log_exc(f"pedido inicial do projeto {pid}")
            q = update(pid, status="ready", message="Pré-edição pronta", error=None)
        for j in brief_jobs:
            _queue_render(pid, j["targets"])
        auto = _cap_auto(q)
        if auto:
            start_captions_job(pid, ["main", "shorts"], _cap_lang(auto.get("language")))
    except HTTPException:
        pass
    except Exception as exc:  # noqa: BLE001
        log_exc(f"análise do projeto {pid}")
        try:
            update(pid, status="error", error=str(exc)[-600:], message="Erro na análise")
        except Exception:  # noqa: BLE001
            pass
    finally:
        PROGRESS.pop(pid, None)


def queue_analysis(pid: str) -> None:
    _set_progress(pid, 0.0, "Na fila")
    _analysis_pool.submit(_analyze, pid)


# ---------------------------------------------------------------------------
# Info / perfis
# ---------------------------------------------------------------------------

def _ffmpeg_version() -> str:
    try:
        out = subprocess.run([media.ffmpeg_bin(), "-version"], capture_output=True, stdin=subprocess.DEVNULL,
                             timeout=20).stdout.decode(errors="ignore")
        return out.splitlines()[0].split(" Copyright")[0]
    except Exception:  # noqa: BLE001
        return "não encontrado"


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "version": __version__}


@app.get("/api/info")
def api_info() -> dict:
    return {
        "version": __version__,
        "ffmpeg": _ffmpeg_version(),
        "encoder": media.pick_encoder(S.encoder),
        "captions": captions.available(),
        "whisper_model": S.whisper_model,
        "caption_languages": CAPTION_LANGS,
        "ai": ai.status(),
        "allow_local_paths": S.allow_local_paths,
        "max_upload_gb": S.max_upload_gb,
        "chunk_size": CHUNK,
        "auth_required": S.auth_required,
    }


@app.get("/api/profiles")
def api_profiles() -> dict:
    return {"modes": public_profiles(), "platforms": PLATFORMS, "short_platforms": list(SHORT_PLATFORMS),
            "export_defaults": render.DEFAULT_EXPORT, "neutral_color": NEUTRAL_COLOR,
            "sfx": {k: {"label": v[0], "lead": sfx.LEAD.get(k, 0.0)} for k, v in sfx.SOUNDS.items()},
            "transition_defaults": render.TRANSITION_DEFAULT,
            "transitions": [{"id": k, "label": t.label, "group": t.group, "dur": t.dur, "hint": t.hint}
                            for k, t in transitions.TRANSITIONS.items()],
            "transition_groups": transitions.GROUPS,
            "join_styles": [{"id": k, "label": j.label, "hint": j.hint, "audio": j.audio, "inside": j.inside,
                             "near": j.near, "far": j.far} for k, j in transitions.JOIN_STYLES.items()],
            "join_default": transitions.JOIN_DEFAULT, "join_far_gap": transitions.FAR_GAP,
            "hide_areas": {k: {"label": label, "boxes": boxes} for k, (label, boxes) in commands.HIDE_AREAS.items()}}


# ---------------------------------------------------------------------------
# Projetos
# ---------------------------------------------------------------------------

def _summary(p: dict) -> dict:
    src = p.get("source") or {}
    out = {"id": p["id"], "name": p.get("name"), "status": p.get("status"), "mode": p.get("mode"),
           "mode_label": p.get("mode_label"), "duration": src.get("duration"), "created": p.get("created"),
           "updated": p.get("updated"), "thumb": (p.get("media") or {}).get("filmstrip") is not None,
           "error": p.get("error")}
    if p["id"] in PROGRESS:
        out.update(PROGRESS[p["id"]])
    return out


@app.get("/api/projects")
def list_projects() -> list[dict]:
    out = []
    for d in S.projects_dir.iterdir():
        f = d / "project.json"
        if f.exists():
            try:
                out.append(_summary(json.loads(f.read_text(encoding="utf-8"))))
            except (OSError, json.JSONDecodeError):
                continue
    return sorted(out, key=lambda x: -(x.get("created") or 0))


def _options(body: dict, apply_brief: bool | None = None) -> dict:
    """Opções da pré-edição. O pedido escrito (`brief`) muda duração, formato, cortes e legendas, a não ser que
    o formulário já mostre isso (`brief_applied`)."""
    text = str(body.get("brief") or "").strip()[:brief.MAX_LEN]
    if apply_brief is None:
        apply_brief = not body.get("brief_applied")
    if text and apply_brief and body.get("mode", "free") in PROFILES:
        ov = brief.parse_brief(text, body.get("mode", "free"), body)["options"]
        body = {**body, **ov}
        if "mode" in ov and "format" not in ov:
            body.pop("format", None)
    mode = body.get("mode", "free")
    if mode not in PROFILES:
        raise HTTPException(400, "Modo inválido")
    prof = get_profile(mode)
    fmt = prof.get_format(body.get("format"))
    dur = body.get("duration")
    try:
        dur = float(dur) if dur not in (None, "") else float(fmt.ideal_s)
    except (TypeError, ValueError):
        dur = float(fmt.ideal_s)
    return {"mode": mode, "format": fmt.key, "duration": max(5.0, min(4 * 3600.0, dur)),
            "shorts_count": max(0, min(8, int(body.get("shorts_count", 3) or 0))),
            "tiktok60": bool(body.get("tiktok60", False)),
            "captions_auto": bool(body.get("captions_auto", False)),
            "captions_language": _cap_lang(body.get("captions_language")),
            "brief": text}


def _brief_of(opts: dict) -> dict | None:
    text = (opts or {}).get("brief") or ""
    return brief.parse_brief(text, opts.get("mode", "free"), opts) if text.strip() else None


def _apply_brief_ops(pid: str, q: dict, b: dict | None, a: Any) -> list[dict]:
    """Depois da pré-edição: os comandos do pedido ("câmera lenta nos abates") e o resumo para o editor mostrar."""
    if not b:
        q.pop("brief_result", None)
        return []
    out = commands.apply_ops(q, b["ops"], commands.Ctx(target="main", analysis=lambda: a)) if b["ops"] else \
        commands.Outcome()
    q["brief_result"] = {"text": b["text"], "understood": b["understood"], "notes": b["notes"],
                         "unknown": b["unknown"], "suggestions": b["suggestions"], "done": out.done,
                         "failed": out.failed, "at": time.time()}
    return [j for j in out.jobs if j.get("kind") == "render"]


def _brief_with_claude(pid: str, b: dict | None) -> None:
    """As partes do pedido inicial que o entendedor local não entendeu vão para o Claude, se ele estiver conectado."""
    if not b or not (b["unknown"] or b["vague"]) or ai.mode() == "local" or not ai.available():
        return
    p = load(pid)
    ctx = commands.Ctx(target="main", analysis=lambda: load_analysis(pid))
    try:
        reply, ops, _sug = ai.interpret(
            b["text"], p, ctx, {"understood": b["understood"], "not_understood": b["unknown"],
                               "partly_understood": b["vague"]},
            note="Este é o pedido inicial. A pré-edição já foi feita e o que está em local_parser.understood já foi "
                 "aplicado. Devolva operações só para o que falta: a parte não entendida e o que faltou da entendida "
                 "em parte.")
    except ai.AIUnavailable:
        return

    def fn(q: dict) -> None:
        out = commands.apply_ops(q, [o for o in ops if o["op"] not in ("undo", "redo", "mode", "export")], ctx)
        r = q.get("brief_result") or {"text": b["text"], "understood": b["understood"], "notes": b["notes"], "done": [],
                                      "failed": []}
        q["brief_result"] = {**r, "unknown": [] if out.done else b["unknown"], "claude": reply,
                             "suggestions": [] if out.done else r.get("suggestions", []),
                             "done": [*r.get("done", []), *out.done], "failed": [*r.get("failed", []), *out.failed]}
    mutate(pid, fn)


@app.post("/api/brief")
def preview_brief(body: dict = Body(...)) -> dict:
    """O que o editor entendeu do pedido (para mostrar enquanto a pessoa escreve)."""
    mode = body.get("mode", "free")
    if mode not in PROFILES:
        mode = "free"
    b = brief.parse_brief(str(body.get("text") or ""), mode, body)
    return {k: b[k] for k in ("options", "prefs", "understood", "notes", "unknown", "suggestions", "fixes", "hints")}


def _create_project(name: str, opts: dict, source: dict) -> dict:
    pid = new_id()
    d = S.projects_dir / pid
    d.mkdir(parents=True)
    p = {"id": pid, "name": (name or "Projeto")[:120], "created": time.time(), "status": "queued",
         "message": "Na fila", "options": opts, "mode": opts["mode"], "source": source, "markers": [],
         "export": {}, "outputs": [], "thumbnails": [], "music": None, "lut": None, "subtitles": [],
         "texts": [], "sfx_marks": [], "logo": None, "library": [], "overlays": [], "masks": [],
         "captions_auto": {"enabled": bool(opts.get("captions_auto")), "language": opts.get("captions_language", "pt")}}
    (d / "project.json").write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    return p


@app.post("/api/projects/local")
def create_local(body: dict = Body(...)) -> dict:
    if not S.allow_local_paths:
        raise HTTPException(403, "Abrir arquivo pelo caminho está desligado neste servidor (use o envio).")
    path = Path(str(body.get("path", ""))).expanduser()
    if not path.is_file() or path.suffix.lower() not in VIDEO_EXT:
        raise HTTPException(400, "Arquivo de vídeo não encontrado.")
    opts = _options(body)
    p = _create_project(body.get("name") or path.stem, opts, {"path": str(path.resolve()),
                                                                "original_name": path.name})
    queue_analysis(p["id"])
    return _summary(p)


@app.get("/api/projects/{pid}")
def get_project(pid: str) -> dict:
    p = load(pid)
    if pid in PROGRESS:
        p.update(PROGRESS[pid])
    p["jobs"] = [j for j in JOBS.values() if j["project"] == pid and j["status"] in ("queued", "running")]
    return p


@app.post("/api/projects/{pid}/reanalyze")
def reanalyze(pid: str) -> dict:
    p = load(pid)
    if p.get("status") in ("queued", "analyzing"):
        raise HTTPException(409, "A análise já está em andamento.")
    if p.get("status") == "ready":
        raise HTTPException(409, "O projeto já está pronto: use Pré-editar para refazer a edição.")
    update(pid, status="queued", message="Na fila", error=None)
    queue_analysis(pid)
    return _summary(load(pid))


@app.delete("/api/projects/{pid}")
def delete_project(pid: str) -> dict:
    d = pdir(pid)
    for jid, j in JOBS.items():
        if j["project"] == pid and j["status"] in ("queued", "running"):
            CANCEL[jid].set()
    shutil.rmtree(d, ignore_errors=True)
    return {"ok": True}


# --- validação das edições -------------------------------------------------

def _num(v: Any, lo: float, hi: float, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if x != x:  # NaN
        return default
    return max(lo, min(hi, x))


def _library_of(p: dict) -> dict[str, dict]:
    return {m["id"]: m for m in p.get("library") or []}


def _clean_clips(items: Any, duration: float, lib: dict[str, dict]) -> list[dict]:
    out = []
    for c in (items or [])[:2000]:
        if not isinstance(c, dict):
            continue
        mid = c.get("media")
        if mid:
            m = lib.get(mid)
            if m is None or m.get("kind") not in ("video", "image"):
                continue                       # a mídia foi apagada da biblioteca
            cl = _clean_clip(c, render.IMAGE_MAX if m["kind"] == "image" else float(m.get("duration") or 0))
            cl["media"] = mid
            if m["kind"] == "image":
                cl.update(speed=1.0, ramp=0.0)
        else:
            cl = _clean_clip(c, duration)
        out.append(cl)
    return out


def _clean_clip(c: dict, duration: float) -> dict:
    s = _num(c.get("start"), 0, duration, 0)
    e = _num(c.get("end"), 0, duration, s)
    if e < s:
        s, e = e, s
    out = {"id": str(c.get("id") or new_id())[:16], "start": round(s, 3), "end": round(e, 3),
           "speed": round(_num(c.get("speed", 1), 0.1, 8, 1), 3), "ramp": round(_num(c.get("ramp", 0), 0, 5, 0), 3),
           "zoom": round(_num(c.get("zoom", 1), 1, 3, 1), 3), "zoom_ease": round(_num(c.get("zoom_ease", 0.12), 0, 5, 0.12), 3),
           "enabled": bool(c.get("enabled", True)), "label": str(c.get("label", ""))[:80],
           "score": round(_num(c.get("score", 0), -100, 100, 0), 3), "kind": str(c.get("kind", "highlight"))[:20],
           "group": str(c.get("group") or new_id())[:16], "kills": int(_num(c.get("kills", 0), 0, 99, 0))}
    if c.get("fx_t") is not None:
        out["fx_t"] = round(_num(c.get("fx_t"), 0, duration, s), 3)
    # Ferramentas de edição (só gravadas quando fogem do padrão).
    vol = round(_num(c.get("volume", 1), 0, 2, 1), 3)
    if vol != 1:
        out["volume"] = vol
    if c.get("mute"):
        out["mute"] = True
    if c.get("transition") in render.TRANSITION_DEFAULT:
        out["transition"] = c["transition"]
        out["transition_dur"] = round(_num(c.get("transition_dur"), 0.05, 2,
                                           render.TRANSITION_DEFAULT[c["transition"]]), 3)
        if c.get("tr_auto"):
            out["tr_auto"] = True
    for k, lo, hi, dflt in (("bright", -0.5, 0.5, 0.0), ("contrast", 0.4, 2.0, 1.0), ("sat", 0.0, 3.0, 1.0),
                            ("fade_in", 0.0, 10.0, 0.0), ("fade_out", 0.0, 10.0, 0.0)):
        v = round(_num(c.get(k, dflt), lo, hi, dflt), 3)
        if v != dflt:
            out[k] = v
    if c.get("flip") in render.FLIPS:
        out["flip"] = c["flip"]
    for k in ("zoom_x", "zoom_y"):
        v = round(_num(c.get(k, 0.5), 0, 1, 0.5), 4)
        if v != 0.5:
            out[k] = v
    if c.get("freeze"):
        st = min(s, max(0.0, duration - FREEZE_SPAN))
        out.update(freeze=True, start=round(st, 3), end=round(st + FREEZE_SPAN, 3), speed=1.0, ramp=0.0,
                   hold=round(_num(c.get("hold", 1.0), 0.1, 10, 1.0), 3))
    return out


def _clean_texts(items: Any, max_t: float) -> list[dict]:
    out = []
    for t in (items or [])[:200]:
        if not isinstance(t, dict):
            continue
        st = _num(t.get("start"), 0, max_t, 0)
        en = _num(t.get("end"), 0, max_t, st + 2)
        if en < st:
            st, en = en, st
        out.append({"id": str(t.get("id") or new_id())[:16], "text": str(t.get("text", ""))[:200],
                    "start": round(st, 3), "end": round(max(en, st + 0.1), 3),
                    "x": round(_num(t.get("x", 0.5), 0, 1, 0.5), 4), "y": round(_num(t.get("y", 0.5), 0, 1, 0.5), 4),
                    "size": round(_num(t.get("size", 0.08), 0.02, 0.3, 0.08), 4),
                    "color": t.get("color") if re.fullmatch(r"#[0-9a-fA-F]{6}", str(t.get("color", ""))) else "#FFFFFF",
                    "box_color": t.get("box_color") if re.fullmatch(r"#[0-9a-fA-F]{6}", str(t.get("box_color", ""))) else "#000000",
                    "style": t.get("style") if t.get("style") in overlay.TEXT_STYLES else "outline",
                    "anim": t.get("anim") if t.get("anim") in overlay.TEXT_ANIMS else "pop"})
    return out


def _clean_sfx_marks(items: Any, max_t: float, lib: dict[str, dict]) -> list[dict]:
    """Efeitos prontos (`name`) e sons da biblioteca ou narração (`media`)."""
    out = []
    for m in (items or [])[:500]:
        if not isinstance(m, dict):
            continue
        own = (lib.get(m.get("media")) or {}).get("has_audio")
        if not own and m.get("name") not in sfx.SOUNDS:
            continue
        mark = {"id": str(m.get("id") or new_id())[:16], "t": round(_num(m.get("t"), 0, max_t, 0), 3),
                "volume": round(_num(m.get("volume", 1), 0, 2, 1), 3)}
        if own:
            mark["media"] = m["media"]
            if m.get("voice"):
                mark["voice"] = True
        else:
            mark["name"] = m["name"]
        out.append(mark)
    return sorted(out, key=lambda m: m["t"])


def _clean_overlays(items: Any, max_t: float, lib: dict[str, dict]) -> list[dict]:
    out = []
    for o in (items or [])[:60]:
        if not isinstance(o, dict) or (lib.get(o.get("media")) or {}).get("kind") != "image":
            continue
        st = _num(o.get("start"), 0, max_t, 0)
        en = max(st + 0.1, _num(o.get("end"), 0, max_t, st + 3))
        out.append({"id": str(o.get("id") or new_id())[:16], "media": o["media"], "start": round(st, 3), "end": round(en, 3),
                    "x": round(_num(o.get("x", 0.5), 0, 1, 0.5), 4), "y": round(_num(o.get("y", 0.5), 0, 1, 0.5), 4),
                    "w": round(_num(o.get("w", 0.3), 0.03, 1.5, 0.3), 4),
                    "opacity": round(_num(o.get("opacity", 1), 0.05, 1, 1), 3),
                    "anim": o.get("anim") if o.get("anim") in render.OVERLAY_ANIMS else "fade"})
    return out


def _clean_masks(items: Any, duration: float) -> list[dict]:
    """Áreas escondidas, em fração da imagem da gravação; `start`/`end` em segundos da gravação (ou o vídeo todo)."""
    out = []
    for m in (items or [])[:20]:
        if not isinstance(m, dict):
            continue
        x, y = _num(m.get("x"), 0, 0.99, 0), _num(m.get("y"), 0, 0.99, 0)
        mk = {"id": str(m.get("id") or new_id())[:16], "x": round(x, 4), "y": round(y, 4),
              "w": round(min(1 - x, _num(m.get("w"), 0.01, 1, 0.2)), 4),
              "h": round(min(1 - y, _num(m.get("h"), 0.01, 1, 0.1)), 4),
              "kind": m.get("kind") if m.get("kind") in ("blur", "pixel", "black") else "blur",
              "enabled": bool(m.get("enabled", True))}
        if m.get("label") in commands.HIDE_AREAS:
            mk["label"] = m["label"]
        if m.get("start") is not None and m.get("end") is not None:
            a, b = sorted((_num(m["start"], 0, duration, 0), _num(m["end"], 0, duration, duration)))
            mk["start"], mk["end"] = round(a, 3), round(max(b, a + 0.1), 3)
        out.append(mk)
    return out


def _clean_joins(j: dict, current: dict | None) -> dict:
    return transitions.joins_of({"joins": {**(current or {}), **{k: j[k] for k in ("style", "audio", "user") if k in j}}})


def _clean_logo(d: dict, current: dict | None) -> dict | None:
    if not current or not current.get("file"):
        return current
    out = dict(current)
    out.update(enabled=bool(d.get("enabled", current.get("enabled", True))),
               pos=d.get("pos") if d.get("pos") in render.LOGO_POSITIONS else current.get("pos", "tr"),
               size=round(_num(d.get("size", current.get("size", 0.14)), 0.04, 0.5, 0.14), 4),
               opacity=round(_num(d.get("opacity", current.get("opacity", 0.85)), 0.05, 1, 0.85), 3),
               main=bool(d.get("main", current.get("main", True))),
               shorts=bool(d.get("shorts", current.get("shorts", True))))
    return out


def _clean_captions(caps: Any) -> list[dict]:
    out = []
    for c in (caps or [])[:2000]:
        if not isinstance(c, dict):
            continue
        words = []
        for w in (c.get("words") or [])[:20]:
            if isinstance(w, dict):
                words.append({"start": _num(w.get("start"), 0, 1e5, 0), "end": _num(w.get("end"), 0, 1e5, 0),
                              "text": str(w.get("text", ""))[:40]})
        out.append({"start": _num(c.get("start"), 0, 1e5, 0), "end": _num(c.get("end"), 0, 1e5, 0),
                    "text": str(c.get("text", ""))[:200], "words": words})
    return out


def _clean_short(s: dict, duration: float, lib: dict[str, dict]) -> dict:
    plat = s.get("platform") if s.get("platform") in PLATFORMS else "tiktok"
    out = {"id": str(s.get("id") or new_id())[:16], "platform": plat, "name": str(s.get("name", ""))[:80],
           "label": str(s.get("label", ""))[:80],
           "clips": _clean_clips((s.get("clips") or [])[:200], duration, lib),
           "layout": s.get("layout") if s.get("layout") in ("crop", "blur", "split") else "crop",
           "crop_x": _num(s.get("crop_x", 0.5), 0, 1, 0.5), "crop_zoom": _num(s.get("crop_zoom", 1), 1, 3, 1),
           "split_ratio": _num(s.get("split_ratio", 0.38), 0.25, 0.5, 0.38),
           "hook_text": str(s.get("hook_text", ""))[:120], "hook_seconds": _num(s.get("hook_seconds", 2.5), 0, 10, 2.5),
           "captions": _clean_captions(s.get("captions")), "captions_enabled": bool(s.get("captions_enabled", True)),
           "captions_edited": bool(s.get("captions_edited", False)),
           "callouts": bool(s.get("callouts", False)), "hud": bool(s.get("hud", False)),
           "loudness": _num(s.get("loudness", -14), -24, -8, -14), "cover_t": _num(s.get("cover_t", 0), 0, duration, 0),
           "enabled": bool(s.get("enabled", True)),
           "texts": _clean_texts(s.get("texts"), 4 * 3600),
           "sfx_marks": _clean_sfx_marks(s.get("sfx_marks"), 4 * 3600, lib),
           "overlays": _clean_overlays(s.get("overlays"), 4 * 3600, lib)}
    fc = s.get("facecam")
    if isinstance(fc, dict):
        out["facecam"] = {k: _num(fc.get(k, 0), 0, 1, 0) for k in ("x", "y", "w", "h")}
    return out


def _clean_color(c: dict) -> dict:
    lim = {"black": (0, 0.3), "white": (0.6, 1), "brightness": (-0.5, 0.5), "contrast": (0.3, 2.5),
           "gamma": (0.3, 3), "saturation": (0, 3), "vibrance": (-2, 2), "temperature": (-1, 1),
           "tint": (-1, 1), "sharpen": (0, 1.5), "lut_mix": (0, 1)}
    out = {k: round(_num(c[k], lo, hi, NEUTRAL_COLOR.get(k, 1.0)), 4) for k, (lo, hi) in lim.items() if k in c}
    if "lut" in c:
        out["lut"] = bool(c["lut"])
    return out


def _clean_audio(a: dict, info: dict) -> dict:
    lim = {"game_volume": (0, 4), "voice_volume": (0, 4), "voice_enhance": (0, 2), "loudness": (-24, -8),
           "short_loudness": (-24, -8), "compressor": (0, 2), "highpass": (0, 200), "music_volume": (0, 2),
           "ducking": (0, 2), "sfx": (0, 2), "fade_in": (0, 5), "fade_out": (0, 10), "music_offset": (0, 3600)}
    out = {k: round(_num(a.get(k), lo, hi, 0.0), 4) for k, (lo, hi) in lim.items() if k in a}
    avail = {t["index"] for t in info.get("audio_tracks") or []}
    tracks = []
    for t in a.get("tracks") or []:
        if isinstance(t, dict) and t.get("index") in avail:
            tracks.append({"index": int(t["index"]), "role": t.get("role") if t.get("role") in ("game", "voice", "off") else "off",
                           "volume": _num(t.get("volume", 1), 0, 4, 1),
                           "mono_fix": t.get("mono_fix") if t.get("mono_fix") in ("left", "right") else None,
                           "title": str(t.get("title", ""))[:60]})
    out["tracks"] = tracks
    return out


def _clean_export(e: dict) -> dict:
    d = render.DEFAULT_EXPORT
    out = {
        "resolution": str(e.get("resolution", d["resolution"])) if str(e.get("resolution", "auto")) in ("auto", "720", "1080", "1440", "2160") else "auto",
        "fps": str(e.get("fps", "auto")) if str(e.get("fps", "auto")) in ("auto", "24", "25", "30", "50", "60") else "auto",
        "quality": e.get("quality") if e.get("quality") in render.QUALITY else d["quality"],
        "fit": e.get("fit") if e.get("fit") in ("auto", "fill", "fit", "stretch") else "auto",
        "smoothing": e.get("smoothing") if e.get("smoothing") in ("off", "blend", "optical") else d["smoothing"],
        "slowmo_audio": e.get("slowmo_audio") if e.get("slowmo_audio") in ("pitch", "tempo") else "pitch",
        "end_screen": _num(e.get("end_screen", 0), 0, 20, 0),
        "fade_out_video": _num(e.get("fade_out_video", d["fade_out_video"]), 0, 5, 0.5),
        "burn_captions": bool(e.get("burn_captions", False)),
        "encoder": e.get("encoder") if e.get("encoder") in ("auto", "libx264", *media.HW_ENCODERS) else "auto",
    }
    return out


def _clean_derived(d: dict, p: dict) -> dict:
    """Campos gerados pela pré-edição que o desfazer (Ctrl+Z) pode trazer de volta."""
    out: dict = {}
    if d.get("mode") in PROFILES:
        out["mode"] = d["mode"]
        out["mode_label"] = PROFILES[d["mode"]].label
        fmt = PROFILES[d["mode"]].get_format(str(d.get("format") or ""))
        out["format"], out["format_label"] = fmt.key, fmt.label
    if "target_duration" in d:
        out["target_duration"] = round(_num(d["target_duration"], 5, 4 * 3600, p.get("target_duration") or 60), 2)
    if isinstance(d.get("options"), dict) and d["options"].get("mode") in PROFILES:
        out["options"] = _options(d["options"])
    cv = d.get("curve")
    if isinstance(cv, dict) and isinstance(cv.get("values"), list):
        out["curve"] = {"hop": _num(cv.get("hop"), 0.01, 10, 0.25),
                        "values": [round(_num(v, -10, 10, 0), 3) for v in cv["values"][:400000]]}
    if isinstance(d.get("kills"), list):
        out["kills"] = [{"t": _num(k.get("t"), 0, 1e6, 0), "strength": _num(k.get("strength"), 0, 10, 1),
                         "own": bool(k.get("own")), "source": str(k.get("source", ""))[:20]}
                        for k in d["kills"][:5000] if isinstance(k, dict)]
    if isinstance(d.get("events"), list):
        out["events"] = [{"t": _num(e.get("t"), 0, 1e6, 0), "v": _num(e.get("v"), 0, 10, 0),
                          "kill": bool(e.get("kill")), "own": bool(e.get("own"))}
                         for e in d["events"][:20000] if isinstance(e, dict)]
    if isinstance(d.get("dead"), list):
        out["dead"] = [[_num(r[0], 0, 1e6, 0), _num(r[1], 0, 1e6, 0)] for r in d["dead"][:20000]
                       if isinstance(r, (list, tuple)) and len(r) == 2]
    if isinstance(d.get("warnings"), list):
        out["warnings"] = [str(w)[:300] for w in d["warnings"][:10]]
    for k in ("color_auto", "color_look"):
        if isinstance(d.get(k), dict):
            out[k] = _clean_color(d[k])
    return out


@app.put("/api/projects/{pid}")
def put_project(pid: str, body: dict = Body(...)) -> dict:
    def fn(p: dict) -> None:
        if p.get("status") != "ready":
            raise HTTPException(409, "O projeto ainda não está pronto.")
        dur = float(p["source"]["duration"])
        lib = _library_of(p)
        if "name" in body:
            p["name"] = str(body["name"])[:120] or p["name"]
        if isinstance(body.get("derived"), dict):
            p.update(_clean_derived(body["derived"], p))
        auto = _cap_auto(p)
        if isinstance(body.get("timeline"), list):
            p["timeline"] = _clean_clips(body["timeline"], dur, lib)
        if isinstance(body.get("shorts"), list):
            old = {sh.get("id"): sh for sh in p.get("shorts") or []}
            p["shorts"] = [_clean_short(s, dur, lib) for s in body["shorts"][:30] if isinstance(s, dict)]
            for sh in p["shorts"]:
                prev = old.get(sh["id"])
                if prev is not None and prev.get("captions_sig") and not prev.get("captions_edited"):
                    sh["captions_sig"] = prev["captions_sig"]     # voltou ao automático: refaz
                if auto and not sh["captions_edited"]:
                    # legendas automáticas são do servidor: a cópia do navegador pode estar atrasada
                    sh["captions"] = (prev or {}).get("captions") or []
                if not sh["captions_edited"]:
                    sh.pop("captions_edited")
        if isinstance(body.get("color"), dict):
            p["color"] = {**(p.get("color") or {}), **_clean_color(body["color"])}
        if isinstance(body.get("audio"), dict):
            cleaned = _clean_audio(body["audio"], p["source"])
            if "tracks" not in body["audio"]:
                cleaned.pop("tracks", None)
            p["audio"] = {**(p.get("audio") or {}), **cleaned}
        if isinstance(body.get("export"), dict):
            p["export"] = _clean_export({**(p.get("export") or {}), **body["export"]})
        if isinstance(body.get("markers"), list):
            p["markers"] = sorted({round(_num(t, 0, dur, 0), 2) for t in body["markers"][:500]})
        if "subtitles_edited" in body:
            if body["subtitles_edited"]:
                p["subtitles_edited"] = True
            elif p.pop("subtitles_edited", None):
                p.pop("subtitles_sig", None)                     # voltou ao automático: refaz
        if isinstance(body.get("subtitles"), list) and (not auto or p.get("subtitles_edited")):
            p["subtitles"] = _clean_captions(body["subtitles"])
        if isinstance(body.get("texts"), list):
            p["texts"] = _clean_texts(body["texts"], 4 * 3600)
        if isinstance(body.get("sfx_marks"), list):
            p["sfx_marks"] = _clean_sfx_marks(body["sfx_marks"], 4 * 3600, lib)
        if isinstance(body.get("overlays"), list):
            p["overlays"] = _clean_overlays(body["overlays"], 4 * 3600, lib)
        if isinstance(body.get("masks"), list):
            p["masks"] = _clean_masks(body["masks"], dur)
        if isinstance(body.get("joins"), dict):
            p["joins"] = _clean_joins(body["joins"], p.get("joins"))
        if isinstance(body.get("logo"), dict):
            p["logo"] = _clean_logo(body["logo"], p.get("logo"))
        state["rebuilt"], state["todo"] = captions_sync(pid, p)
    state: dict = {}
    p = mutate(pid, fn)
    return {"ok": True, "updated": p["updated"], **_caption_reply(pid, p, state)}


def _caption_reply(pid: str, p: dict, state: dict) -> dict:
    """Legendas refeitas para o editor e, se faltar transcrever algum trecho, a tarefa que faz isso."""
    out: dict = {}
    if state.get("rebuilt"):
        out["captions"] = state["rebuilt"]
    if state.get("todo"):
        job = start_captions_job(pid, state["todo"], _cap_lang((p.get("captions_auto") or {}).get("language")))
        if job:
            out["jobs"] = [job]
    return out


@app.post("/api/projects/{pid}/autoedit")
def rerun_autoedit(pid: str, body: dict = Body(...)) -> dict:
    p = load(pid)
    if p.get("status") != "ready":
        raise HTTPException(409, "O projeto ainda não está pronto.")
    a = load_analysis(pid)
    old_opts = p.get("options") or {}
    use_brief = bool(body.get("use_brief", True))
    if "brief" in body:                  # "Refazer com este pedido": o pedido novo vale, inclusive duração e cortes
        opts = _options(body, apply_brief=True)
    else:                                # botão Pré-editar: vale o que está na barra; o pedido só escolhe os lances
        opts = {**_options(body, apply_brief=False), "brief": old_opts.get("brief", "")}
    b = _brief_of(opts) if use_brief else None
    prefs = b["prefs"] if b else {}
    markers = (p.get("markers") or []) if body.get("use_markers", True) else []
    teaser = body.get("teaser") if body.get("teaser") is not None else prefs.get("teaser")
    effects = bool(body.get("effects", prefs.get("effects", True)))
    edit = autoedit.auto_edit(a, opts["mode"], opts["duration"], opts["format"], opts["shorts_count"],
                              markers=markers, teaser=teaser, effects=effects,
                              tiktok60=opts["tiktok60"], info=p["source"], prefs=prefs)

    parts = body.get("parts") or ["all"]

    state: dict = {}
    versions.save(pdir(pid), p, "Antes de refazer a pré-edição", auto=True)

    def fn(q: dict) -> None:
        if parts == ["shorts"]:
            q["shorts"] = edit["shorts"]
        else:
            _apply_edit(q, edit)
            keep = {k: (q.get("options") or {}).get(k, opts[k]) for k in ("captions_auto", "captions_language")}
            if "brief" in body and b and "captions_auto" in b["options"]:
                keep = {"captions_auto": opts["captions_auto"], "captions_language": opts["captions_language"]}
                q["captions_auto"] = {"enabled": opts["captions_auto"], "language": opts["captions_language"]}
            q["options"] = {**opts, **keep}
            state["jobs"] = _apply_brief_ops(pid, q, b, a)
        state["rebuilt"], state["todo"] = captions_sync(pid, q)
    q = mutate(pid, fn)
    if parts != ["shorts"]:
        _brief_with_claude(pid, b)
        state["todo"] = sorted(set(state.get("todo") or []) | set(_captions_todo(pid)))
        q = load(pid)
    for j in state.get("jobs") or []:
        _queue_render(pid, j["targets"])
    _caption_reply(pid, q, state)
    return get_project(pid)


def _captions_todo(pid: str) -> list[str]:
    """Refaz as legendas depois de mudanças feitas fora do fluxo comum; devolve o que falta transcrever."""
    state: dict = {}

    def fn(q: dict) -> None:
        _rebuilt, state["todo"] = captions_sync(pid, q)
    mutate(pid, fn)
    return state["todo"] or []


# ---------------------------------------------------------------------------
# Comandos ("mais contraste", "câmera lenta nos abates", "legenda em português"...)
# ---------------------------------------------------------------------------

def _join_pt(items: list[str]) -> str:
    items = [i for i in items if i]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " e " + items[-1] if items else ""


@app.post("/api/projects/{pid}/command")
def run_command(pid: str, body: dict = Body(...)) -> dict:
    text = str(body.get("text") or "").strip()[:600]
    if not text:
        raise HTTPException(400, "Escreva o que quer mudar no vídeo.")
    p = load(pid)
    if p.get("status") != "ready":
        raise HTTPException(409, "O projeto ainda não está pronto.")
    target = str(body.get("target") or "main")
    if target != "main" and not any(s.get("id") == target for s in p.get("shorts") or []):
        target = "main"
    ctx = commands.Ctx(target=target, t=_num(body.get("t"), 0, 4 * 3600, 0),
                       sel=str(body["sel"])[:16] if body.get("sel") else None,
                       analysis=lambda: load_analysis(pid))
    parsed = command_parser.parse(text, {"mode": p.get("mode", "free")})
    ops, engine, reply, note = parsed.ops, "local", "", ""
    ai_suggestions: list[str] = []
    if ai.wants(parsed, body.get("ai")):
        try:
            reply, ops, ai_suggestions = ai.interpret(
                text, p, ctx, {"understood": parsed.ops, "not_understood": parsed.unknown, "partly_understood": parsed.vague})
            engine = "claude"
        except ai.AIUnavailable as exc:
            note = f"O Claude não respondeu ({exc}); usei o entendedor local."
    if parsed.fixes and engine == "local":
        note = f"{note} Entendi {_join_pt([f'“{a}” como “{b}”' for a, b in parsed.fixes[:4]])}.".strip()
    if engine == "local" and parsed.ops and parsed.nuance:
        note = f"{note} Não segui a condição “{parsed.nuance[0]}”: confira o resultado.".strip()
    elif engine == "local" and parsed.ops and len(parsed.loose) >= 2:
        note = f"{note} Segui só o que reconheci; ficou de fora: {_join_pt([f'“{w}”' for w in parsed.loose[:4]])}.".strip()
    state: dict = {}

    def fn(q: dict) -> None:
        out = commands.apply_ops(q, ops, ctx)
        state["out"] = out
        if ops:
            state["rebuilt"], state["todo"] = captions_sync(pid, q)
        said = " ".join(x for x in (reply if engine == "claude" else "", *out.done, *out.failed) if x)
        q["command_log"] = [*(q.get("command_log") or []),
                            {"text": text, "reply": said[:500], "engine": engine, "at": time.time()}][-20:]
    q = mutate(pid, fn)
    out: commands.Outcome = state.get("out") or commands.Outcome()
    jobs = []
    for j in out.jobs:
        if j["kind"] == "captions":
            if not captions.available():
                out.failed.append("As legendas automáticas não estão instaladas neste servidor (faster-whisper).")
                continue
            job = start_captions_job(pid, j["targets"], _cap_lang(j.get("language")), force=True)
        elif j["kind"] == "render":
            job = _queue_render(pid, j["targets"])
        elif j["kind"] == "version":
            versions.save(pdir(pid), q, j["name"])
            job = None
        else:
            job = None
        if job:
            jobs.append(job)
    extra = _caption_reply(pid, q, state)
    jobs += [j for j in extra.get("jobs", []) if all(j["id"] != k["id"] for k in jobs)]
    unknown = [] if engine == "claude" else parsed.unknown
    suggestions = ai_suggestions if engine == "claude" else \
        command_parser.suggest(" ".join(unknown) or text) if unknown or not ops else []
    if not reply:
        reply = " ".join(out.done)
    if engine == "local" and not out.done and not out.failed and not out.client:
        if unknown or not ops:
            hint = " ".join(parsed.hints) if parsed.hints else "Experimente: " + _join_pt([f"“{x}”" for x in suggestions]) + "."
            reply = reply or f"Não entendi “{_join_pt(unknown) or text}”. {hint}"
    return {"reply": reply, "done": out.done, "failed": out.failed, "unknown": unknown, "hints": parsed.hints,
            "suggestions": suggestions, "note": note, "engine": engine, "ops": ops, "client": out.client,
            "jobs": jobs, "changed": bool(ops) and bool(out.done), "project": get_project(pid) if ops else None}


# ---------------------------------------------------------------------------
# Claude: conexão e modo de uso
# ---------------------------------------------------------------------------

@app.get("/api/ai")
def ai_status() -> dict:
    return ai.status()


@app.put("/api/ai")
def ai_settings(body: dict = Body(...)) -> dict:
    """{"mode": auto|always|local} e/ou {"key": "sk-ant-..."}. A chave é conferida e nunca volta para o navegador."""
    try:
        if body.get("key"):
            ai.set_key(str(body["key"]))
        if body.get("mode"):
            ai.set_mode(str(body["mode"]))
    except ai.KeyRejected as exc:
        raise HTTPException(400, str(exc))
    return ai.status()


@app.delete("/api/ai/key")
def ai_forget_key() -> dict:
    ai.forget_key()
    return ai.status()


# ---------------------------------------------------------------------------
# Envio em partes (com retomada)
# ---------------------------------------------------------------------------

def _upload_dir(uid: str) -> Path:
    return S.uploads_dir / _check_id(uid)


@app.post("/api/uploads")
def start_upload(body: dict = Body(...)) -> dict:
    name = Path(str(body.get("name", "video.mp4"))).name
    ext = Path(name).suffix.lower()
    if ext not in VIDEO_EXT:
        raise HTTPException(400, f"Formato não suportado ({ext}). Use MP4, MKV, MOV, WEBM...")
    size = int(_num(body.get("size"), 0, 1e15, 0))
    if size <= 0:
        raise HTTPException(400, "Arquivo vazio.")
    if size > S.max_upload_gb * 1024 ** 3:
        raise HTTPException(413, f"Arquivo maior que o limite de {S.max_upload_gb:g} GB.")
    free = shutil.disk_usage(S.workspace).free
    if free < size * 1.2 + 1024 ** 3:
        raise HTTPException(507, "Espaço em disco insuficiente no servidor.")
    opts = _options(body)
    uid = new_id()
    d = S.uploads_dir / uid
    d.mkdir(parents=True)
    meta = {"id": uid, "name": name, "size": size, "options": opts, "created": time.time(),
            "project_name": str(body.get("project_name") or Path(name).stem)[:120]}
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    (d / "data.part").touch()
    return {"id": uid, "chunk_size": CHUNK, "received": 0}


@app.get("/api/uploads/{uid}")
def upload_status(uid: str) -> dict:
    d = _upload_dir(uid)
    if not (d / "meta.json").exists():
        raise HTTPException(404, "Envio não encontrado.")
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    return {"id": uid, "received": (d / "data.part").stat().st_size, "size": meta["size"]}


@app.put("/api/uploads/{uid}")
async def upload_chunk(uid: str, request: Request, offset: int = 0) -> dict:
    d = _upload_dir(uid)
    if not (d / "meta.json").exists():
        raise HTTPException(404, "Envio não encontrado.")
    lock = _upload_locks.setdefault(uid, asyncio.Lock())
    async with lock:
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        part = d / "data.part"
        cur = part.stat().st_size
        if offset != cur:
            return JSONResponse({"detail": "offset", "received": cur}, status_code=409)
        written = 0
        with open(part, "ab") as f:
            async for chunk in request.stream():
                if not chunk:
                    continue
                written += len(chunk)
                if written > CHUNK * 2 or cur + written > meta["size"]:
                    f.truncate(cur)
                    raise HTTPException(413, "Parte maior que o esperado.")
                f.write(chunk)
        return {"received": cur + written}


@app.post("/api/uploads/{uid}/complete")
def complete_upload(uid: str, body: dict = Body(default={})) -> dict:
    d = _upload_dir(uid)
    if not (d / "meta.json").exists():
        raise HTTPException(404, "Envio não encontrado.")
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    part = d / "data.part"
    if part.stat().st_size != meta["size"]:
        raise HTTPException(409, "O envio ainda não terminou.")
    ext = Path(meta["name"]).suffix.lower()
    # Um envio retomado pode terminar com outras opções (modo/duração) escolhidas.
    opts = _options(body) if body.get("mode") else meta["options"]
    name = str(body.get("project_name") or meta["project_name"])[:120]
    p = _create_project(name, opts, {"file": f"source{ext}", "original_name": meta["name"]})
    shutil.move(str(part), str(S.projects_dir / p["id"] / f"source{ext}"))
    shutil.rmtree(d, ignore_errors=True)
    _upload_locks.pop(uid, None)
    queue_analysis(p["id"])
    return _summary(p)


@app.delete("/api/uploads/{uid}")
def cancel_upload(uid: str) -> dict:
    shutil.rmtree(_upload_dir(uid), ignore_errors=True)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Mídia para a interface
# ---------------------------------------------------------------------------

@app.get("/api/projects/{pid}/media/video")
def media_video(pid: str, v: str = "auto"):
    """Vídeo da prévia. O editor pede sempre a mesma versão (v=proxy ou v=source): trocar o arquivo
    no meio da reprodução (quando a prévia leve fica pronta) quebra o player do navegador."""
    d = pdir(pid)
    p = load(pid)
    f = d / "proxy.mp4"
    if v == "source" or not f.exists():
        if v == "proxy":
            raise HTTPException(404, "A prévia leve ainda não está pronta.")
        f = source_path(p)
    if not f.exists():
        raise HTTPException(404, "Vídeo não encontrado")
    return FileResponse(f, media_type="video/mp4" if f.suffix == ".mp4" else None)


@app.get("/api/projects/{pid}/media/filmstrip.jpg")
def media_filmstrip(pid: str):
    f = pdir(pid) / "filmstrip.jpg"
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/projects/{pid}/media/wave/{track}")
def media_wave(pid: str, track: int):
    f = pdir(pid) / f"wave_{int(track)}.bin"
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f, media_type="application/octet-stream", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/projects/{pid}/media/music")
def media_music(pid: str):
    p = load(pid)
    f = music_path(pid, p)
    if f is None:
        raise HTTPException(404)
    return FileResponse(f)


@app.get("/api/projects/{pid}/media/thumbs/{name}")
def media_thumb(pid: str, name: str):
    if not re.match(r"^[\w.-]+\.jpg$", name):
        raise HTTPException(400)
    f = pdir(pid) / "thumbs" / name
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f, media_type="image/jpeg")


@app.get("/api/projects/{pid}/still")
def still(pid: str, target: str = "main", t: float = 0.0, w: int = 960):
    p = load(pid)
    if p.get("status") != "ready":
        raise HTTPException(409, "O projeto ainda não está pronto.")
    if target != "main":
        _check_id(target)
    tmp = S.cache_dir / "stills" / new_id()
    out = tmp.with_suffix(".jpg")
    out.parent.mkdir(parents=True, exist_ok=True)
    with _still_sem:
        try:
            render.render_still(p, target, float(t), source_path(p), out, tmp, lut_path(pid, p),
                                width=max(160, min(1920, int(w))), logo_path=logo_path(pid, p),
                                media_dir=media_dir(pid))
            data = out.read_bytes()
        except render.RenderError as exc:
            raise HTTPException(400, f"Não consegui gerar o quadro: {str(exc)[-300:]}")
        finally:
            out.unlink(missing_ok=True)
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------------------
# Música e LUT
# ---------------------------------------------------------------------------

async def _save_upload(file: UploadFile, dst: Path, max_bytes: int) -> int:
    dst.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    with open(dst, "wb") as f:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                f.close()
                dst.unlink(missing_ok=True)
                raise HTTPException(413, "Arquivo grande demais.")
            f.write(chunk)
    return size


@app.post("/api/projects/{pid}/music")
async def upload_music(pid: str, file: UploadFile = File(...)) -> dict:
    d = pdir(pid)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in MUSIC_EXT:
        raise HTTPException(400, "Use MP3, WAV, M4A, AAC, OGG, FLAC ou OPUS.")
    mdir = d / "music"
    shutil.rmtree(mdir, ignore_errors=True)
    dst = mdir / f"music{ext}"
    await _save_upload(file, dst, 300 * 1024 * 1024)
    try:
        info = await asyncio.to_thread(beats.analyze_music, str(dst))
    except Exception as exc:  # noqa: BLE001
        shutil.rmtree(mdir, ignore_errors=True)
        raise HTTPException(400, f"Não consegui ler a música: {exc}")
    music = {"file": dst.name, "name": Path(file.filename or "musica").name[:120], **info}

    def fn(p: dict) -> None:
        p["music"] = music
        au = p.setdefault("audio", {})
        if not au.get("music_volume"):
            au["music_volume"] = 0.22
        au["music_offset"] = beats.suggest_offset(music, p.get("timeline", []))
    p = mutate(pid, fn)
    return {"music": p["music"], "audio": p["audio"]}


@app.delete("/api/projects/{pid}/music")
def delete_music(pid: str) -> dict:
    shutil.rmtree(pdir(pid) / "music", ignore_errors=True)
    update(pid, music=None)
    return {"ok": True}


def _validate_cube(path: Path) -> int:
    size = None
    rows = 0
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.upper().startswith("LUT_3D_SIZE"):
                size = int(s.split()[1])
                continue
            if s[0].isalpha():
                continue
            parts = s.split()
            if len(parts) != 3:
                raise ValueError("linha inválida")
            [float(x) for x in parts]
            rows += 1
    if not size or size < 2 or size > 129 or rows != size ** 3:
        raise ValueError("LUT 3D .cube inválida")
    return size


@app.post("/api/projects/{pid}/lut")
async def upload_lut(pid: str, file: UploadFile = File(...)) -> dict:
    d = pdir(pid)
    if Path(file.filename or "").suffix.lower() != ".cube":
        raise HTTPException(400, "Envie uma LUT 3D no formato .cube")
    dst = d / "lut" / "look.cube"
    await _save_upload(file, dst, 64 * 1024 * 1024)
    try:
        size = _validate_cube(dst)
    except (ValueError, IndexError) as exc:
        dst.unlink(missing_ok=True)
        raise HTTPException(400, f"LUT inválida: {exc}")

    def fn(p: dict) -> None:
        p["lut"] = {"name": Path(file.filename or "look.cube").name[:120], "size": size}
        p.setdefault("color", {})["lut"] = True
        p["color"].setdefault("lut_mix", 1.0)
    p = mutate(pid, fn)
    return {"lut": p["lut"], "color": p["color"]}


@app.delete("/api/projects/{pid}/lut")
def delete_lut(pid: str) -> dict:
    shutil.rmtree(pdir(pid) / "lut", ignore_errors=True)

    def fn(p: dict) -> None:
        p["lut"] = None
        p.setdefault("color", {})["lut"] = False
    mutate(pid, fn)
    return {"ok": True}


@app.post("/api/projects/{pid}/logo")
async def upload_logo(pid: str, file: UploadFile = File(...)) -> dict:
    d = pdir(pid)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in LOGO_EXT:
        raise HTTPException(400, "Envie o logo em PNG (de preferência com fundo transparente), JPG ou WEBP.")
    ldir = d / "logo"
    tmp = ldir / f"upload{ext}"
    await _save_upload(file, tmp, 20 * 1024 * 1024)
    dst = ldir / "logo.png"

    def convert() -> tuple[int, int]:
        proc = subprocess.run([media.ffmpeg_bin(), "-y", "-v", "error", "-i", str(tmp), "-vf",
                               "scale='min(1024,iw)':-2:flags=lanczos,format=rgba", "-frames:v", "1", str(dst)],
                              capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if proc.returncode != 0 or not dst.exists():
            raise ValueError(proc.stderr[-200:] or "imagem inválida")
        out = subprocess.run([media.ffprobe_bin(), "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=width,height", "-of", "csv=p=0:s=x", str(dst)],
                             capture_output=True, text=True, encoding="utf-8", errors="ignore").stdout.strip()
        w, h = (int(x) for x in out.split("x")[:2])
        return w, h
    try:
        w, h = await asyncio.to_thread(convert)
    except (ValueError, OSError) as exc:
        shutil.rmtree(ldir, ignore_errors=True)
        raise HTTPException(400, f"Não consegui ler a imagem: {exc}")
    finally:
        tmp.unlink(missing_ok=True)

    def fn(p: dict) -> None:
        old = p.get("logo") or {}
        p["logo"] = {"file": "logo.png", "name": Path(file.filename or "logo").name[:120], "width": w, "height": h,
                     "enabled": True, "pos": old.get("pos", "tr"), "size": old.get("size", 0.14),
                     "opacity": old.get("opacity", 0.85), "main": old.get("main", True),
                     "shorts": old.get("shorts", True), "v": int(time.time())}
    p = mutate(pid, fn)
    return {"logo": p["logo"]}


@app.delete("/api/projects/{pid}/logo")
def delete_logo(pid: str) -> dict:
    shutil.rmtree(pdir(pid) / "logo", ignore_errors=True)
    update(pid, logo=None)
    return {"ok": True}


@app.get("/api/sfx/{name}")
def sfx_file(name: str):
    if name not in sfx.SOUNDS:
        raise HTTPException(404)
    return FileResponse(sfx.ensure_assets(S.cache_dir)[name], media_type="audio/wav",
                        headers={"Cache-Control": "max-age=86400"})


@app.get("/api/projects/{pid}/media/logo")
def media_logo(pid: str):
    p = load(pid)
    f = logo_path(pid, p)
    if f is None:
        raise HTTPException(404)
    return FileResponse(f, media_type="image/png", headers={"Cache-Control": "no-cache"})


@app.post("/api/projects/{pid}/beatsync")
def beatsync(pid: str, body: dict = Body(...)) -> dict:
    target = str(body.get("target", "main"))
    tol = _num(body.get("tolerance", 0.35), 0.05, 1.0, 0.35)
    result = {"changed": 0}

    def fn(p: dict) -> None:
        m = p.get("music")
        if not m or not m.get("beats"):
            raise HTTPException(409, "Envie uma música primeiro.")
        off = float((p.get("audio") or {}).get("music_offset", 0) or 0)
        dur = float(p["source"]["duration"])
        if target == "main":
            clips = p.get("timeline", [])
        else:
            sh = next((s for s in p.get("shorts", []) if s["id"] == target), None)
            if sh is None:
                raise HTTPException(404, "Corte não encontrado.")
            clips = sh["clips"]
        result["changed"] = beats.snap_to_beats(clips, m["beats"], off, tol, dur)
    mutate(pid, fn)
    return result


# ---------------------------------------------------------------------------
# Biblioteca de mídia (intro, imagens, sons e narração)
# ---------------------------------------------------------------------------

@app.post("/api/projects/{pid}/library")
async def upload_library(pid: str, file: UploadFile = File(...), voice: int = 0) -> dict:
    """Imagem e som ficam prontos na hora ({"item"}); vídeo é preparado numa tarefa ({"job"})."""
    d = pdir(pid)
    p = load(pid)
    name = Path(file.filename or "arquivo").name[:120]
    kind = library.kind_of(name, bool(voice))
    if kind is None:
        raise HTTPException(400, "Use vídeo (MP4, MOV, MKV, WEBM), imagem (PNG, JPG, WEBP) ou som (MP3, WAV, M4A, OGG).")
    if len(p.get("library") or []) >= library.MAX_ITEMS:
        raise HTTPException(400, f"A biblioteca já tem {library.MAX_ITEMS} itens. Apague algum que não usa.")
    mid = new_id()
    ldir = media_dir(pid)
    tmp = ldir / f"envio_{mid}{Path(name).suffix.lower() or '.webm'}"
    limit = {"image": 40, "audio": 400, "video": 4096}[kind] * 1024 * 1024
    await _save_upload(file, tmp, min(limit, int(S.max_upload_gb * 1024 ** 3)))
    title = "Narração" if voice else Path(name).stem

    def work() -> dict:
        try:
            item = library.ingest(tmp, ldir, mid, title, kind)
        finally:
            tmp.unlink(missing_ok=True)
        if voice:
            item["voice"] = True
        if not (d / "project.json").exists():
            raise library.LibraryError("O projeto foi apagado.")
        mutate(pid, lambda q: q.setdefault("library", []).append(item))
        return item
    if kind == "video":
        job = new_job(pid, "library", f"Preparando “{title[:40]}”")
        run_job(_misc_pool, job, lambda _job, _cancel: {"item": work()})
        return {"job": job}
    try:
        return {"item": await asyncio.to_thread(work)}
    except (library.LibraryError, ValueError, subprocess.SubprocessError) as exc:
        raise HTTPException(400, str(exc)[-300:])


@app.delete("/api/projects/{pid}/library/{mid}")
def delete_library(pid: str, mid: str) -> dict:
    pdir(pid)
    _check_id(mid)
    state = {}

    def fn(p: dict) -> None:
        if mid not in _library_of(p):
            raise HTTPException(404, "Mídia não encontrada.")
        versions.save(pdir(pid), p, "Antes de apagar uma mídia", auto=True)
        p["library"] = [m for m in p["library"] if m["id"] != mid]
        state["removed"] = library.strip_refs(p, mid)
    p = mutate(pid, fn)
    library.remove_files(media_dir(pid), mid)
    return {"ok": True, "removed": state["removed"], "library": p["library"]}


@app.get("/api/projects/{pid}/media/library/{mid}")
def media_library(pid: str, mid: str, thumb: int = 0):
    m = _library_of(load(pid)).get(_check_id(mid))
    if m is None:
        raise HTTPException(404)
    f = media_dir(pid) / (m.get("thumb") if thumb and m.get("thumb") else m.get("preview") or m["file"])
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f, headers={"Cache-Control": "max-age=86400"})


# ---------------------------------------------------------------------------
# Versões do projeto (salvar um estado da edição e voltar a ele)
# ---------------------------------------------------------------------------

@app.get("/api/projects/{pid}/versions")
def list_versions(pid: str) -> list[dict]:
    return versions.listing(pdir(pid))


@app.post("/api/projects/{pid}/versions")
def save_version(pid: str, body: dict = Body(default={})) -> list[dict]:
    p = load(pid)
    if p.get("status") != "ready":
        raise HTTPException(409, "O projeto ainda não está pronto.")
    versions.save(pdir(pid), p, str(body.get("name") or "").strip()[:80] or "Versão salva")
    return versions.listing(pdir(pid))


@app.post("/api/projects/{pid}/versions/{vid}/restore")
def restore_version(pid: str, vid: str) -> dict:
    d = pdir(pid)
    data = versions.read(d, _check_id(vid))
    if data is None:
        raise HTTPException(404, "Versão não encontrada.")
    state: dict = {}

    def fn(p: dict) -> None:
        versions.save(d, p, "Antes de voltar uma versão", auto=True)
        versions.apply(p, data)
        lib = _library_of(p)
        dur = float(p["source"]["duration"])
        p["timeline"] = _clean_clips(p.get("timeline"), dur, lib)      # mídia apagada depois da versão
        for sh in p.get("shorts") or []:
            sh["clips"] = _clean_clips(sh.get("clips"), dur, lib)
        state["rebuilt"], state["todo"] = captions_sync(pid, p)
    q = mutate(pid, fn)
    _caption_reply(pid, q, state)
    return get_project(pid)


@app.delete("/api/projects/{pid}/versions/{vid}")
def delete_version(pid: str, vid: str) -> list[dict]:
    d = pdir(pid)
    versions.delete(d, _check_id(vid))
    return versions.listing(d)


# ---------------------------------------------------------------------------
# Legendas, thumbnails e publicação
# ---------------------------------------------------------------------------

CAPTION_LANGS = {"pt": "português (Brasil)", "en": "inglês", "es": "espanhol"}
_CAP_MORE: dict[str, set] = {}       # sequências que mudaram enquanto a tarefa de legendas rodava
WHISPER_MODELS = ("tiny", "base", "small", "medium", "large-v3")


def _cap_lang(v: Any) -> str:
    lang = str(v or "pt").lower().replace("_", "-")[:5]
    lang = {"pt-br": "pt", "ptbr": "pt", "br": "pt"}.get(lang, lang)
    return lang if lang in CAPTION_LANGS else "pt"


def _cap_seqs(p: dict, targets: list[str] | None) -> list[tuple[str, dict, list, bool]]:
    """(id, dono, clipes, vertical) das sequências pedidas: "main", "shorts" (todos) ou ids de cortes."""
    tg = set(targets or ["main", "shorts"])
    out = []
    if "main" in tg:
        out.append(("main", p, p.get("timeline") or [], False))
    for sh in p.get("shorts") or []:
        if "shorts" in tg or sh.get("id") in tg:
            out.append((sh["id"], sh, sh.get("clips") or [], True))
    return out


def _cap_keys(sid: str) -> tuple[str, str, str]:
    """Campos de legenda, de marca de edição manual e de assinatura de cada sequência."""
    return ("subtitles", "subtitles_edited", "subtitles_sig") if sid == "main" else \
        ("captions", "captions_edited", "captions_sig")


def _clips_sig(clips: list, lang: str, track: int) -> str:
    raw = json.dumps([lang, track, clips], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _words_cache(pid: str, track: int, lang: str) -> tuple[Path, dict]:
    f = S.projects_dir / pid / f"words_{track}_{lang}.json"
    if f.exists():
        try:
            return f, json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return f, {"covered": [], "words": []}


def _cap_auto(p: dict) -> dict | None:
    auto = p.get("captions_auto") or {}
    return auto if auto.get("enabled") else None


def captions_sync(pid: str, p: dict) -> tuple[dict[str, list], list[str]]:
    """Refaz as legendas automáticas a partir das palavras já transcritas.

    Vale para as sequências cujas legendas não foram editadas à mão. Devolve as
    legendas refeitas e as sequências com trechos ainda sem transcrição.
    """
    auto = _cap_auto(p)
    if not auto or p.get("status") != "ready":
        return {}, []
    lang = _cap_lang(auto.get("language"))
    track = captions.pick_track(p)
    dur = float(p["source"]["duration"])
    _, cache = _words_cache(pid, track, lang)
    covered = [tuple(x) for x in cache["covered"]]
    rebuilt: dict[str, list] = {}
    todo: list[str] = []
    for sid, owner, clips, vertical in _cap_seqs(p, None):
        key, edited, sigk = _cap_keys(sid)
        if owner.get(edited):
            continue
        sig = _clips_sig(clips, lang, track)
        if owner.get(sigk) == sig:
            continue
        caps = captions.build_captions(cache["words"], clips, vertical=vertical) if cache["words"] else []
        if caps != (owner.get(key) or []):
            owner[key] = caps
            rebuilt[sid] = caps
        need = captions.merge_ranges(captions.clip_ranges(clips), duration=dur)
        if captions.subtract(need, covered):
            owner.pop(sigk, None)     # ainda falta transcrever: a tarefa termina o serviço
            todo.append(sid)
        else:
            owner[sigk] = sig
    return rebuilt, todo


def _captions_running(pid: str) -> dict | None:
    return next((j for j in JOBS.values() if j["project"] == pid and j["kind"] == "captions"
                 and j["status"] in ("queued", "running")), None)


def start_captions_job(pid: str, targets: list[str], language: str, model: str | None = None,
                       force: bool = False) -> dict | None:
    """Coloca a tarefa de legendas na fila (uma por projeto; a que já roda pega o que mudou depois)."""
    if not captions.available():
        return None
    running = _captions_running(pid)
    if running is not None and not force:
        _CAP_MORE.setdefault(running["id"], set()).update(targets)
        return running
    model = model if model in WHISPER_MODELS else S.whisper_model
    job = new_job(pid, "captions", f"Legendas em {CAPTION_LANGS.get(language, language)}")
    run_job(_misc_pool, job, _captions_job(pid, targets, language, model, force))
    return job


def _captions_job(pid: str, targets: list[str], language: str, model: str, force: bool = False):
    def fn(job: dict, cancel: threading.Event) -> dict:
        counts: dict[str, int] = {}
        words_n = 0
        tg, frc = list(targets), force
        for _round in range(4):            # se a edição mudar durante a transcrição, completa o que faltar
            p = load(pid)
            src = source_path(p)
            dur = float(p["source"]["duration"])
            track = captions.pick_track(p)
            seqs = [x for x in _cap_seqs(p, tg) if frc or not x[1].get(_cap_keys(x[0])[1])]
            need = captions.merge_ranges([r for x in seqs for r in captions.clip_ranges(x[2])], duration=dur)
            cache_f, cache = _words_cache(pid, track, language)
            todo = captions.subtract(need, [tuple(x) for x in cache["covered"]])
            if todo:
                job["message"] = f"Carregando o modelo de fala ({model})"
                words = captions.transcribe(src, track, todo, model=model, device=S.whisper_device,
                                            language=language, cache_dir=S.whisper_dir,
                                            initial_prompt=captions.prompt_for(p.get("mode"), language),
                                            progress=lambda f: job.update(progress=0.05 + 0.9 * f,
                                                                          message="Transcrevendo a fala"),
                                            cancel=cancel)
                if cancel.is_set():
                    raise render.RenderCancelled()
                cache["words"] = captions.merge_words(cache["words"], words)
                cache["covered"] = captions.merge_ranges([*map(tuple, cache["covered"]), *todo], pad=0, gap=0)
                cache_f.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            words_n = len(cache["words"])

            def apply(q: dict, tg=tg, frc=frc, cache=cache, track=track) -> None:
                q["captions_auto"] = {"enabled": True, "language": language}
                for sid, owner, clips, vertical in _cap_seqs(q, tg):
                    key, edited, sigk = _cap_keys(sid)
                    if owner.get(edited) and not frc:
                        continue
                    owner.pop(edited, None)
                    owner[key] = captions.build_captions(cache["words"], clips, vertical=vertical)
                    owner[sigk] = _clips_sig(clips, language, track)
                    counts[sid] = len(owner[key])
                captions_sync(pid, q)
            q = mutate(pid, apply)
            _, left = captions_sync(pid, q)
            more = list(_CAP_MORE.pop(job["id"], set()))
            tg, frc = sorted(set(left) | set(more)), False
            if not tg or cancel.is_set():
                break
        return {"counts": counts, "words": words_n, "language": language}
    return fn


@app.post("/api/projects/{pid}/captions")
def start_captions(pid: str, body: dict = Body(default={})) -> dict:
    p = load(pid)
    if p.get("status") != "ready":
        raise HTTPException(409, "O projeto ainda não está pronto.")
    if not captions.available():
        raise HTTPException(501, "Legendas automáticas não instaladas no servidor (pacote faster-whisper).")
    valid = {"main", "shorts", *(s.get("id") for s in p.get("shorts") or [])}
    targets = [t for t in (body.get("targets") or ["shorts", "main"]) if t in valid] or ["shorts", "main"]
    lang = _cap_lang(body.get("language"))
    force = bool(body.get("force", True))
    job = start_captions_job(pid, targets, lang, body.get("model"), force=force)
    return job


@app.put("/api/projects/{pid}/captions_auto")
def set_captions_auto(pid: str, body: dict = Body(...)) -> dict:
    """Liga/desliga as legendas automáticas (acompanham cada edição) e escolhe o idioma."""
    state: dict = {}

    def fn(p: dict) -> None:
        if p.get("status") != "ready":
            raise HTTPException(409, "O projeto ainda não está pronto.")
        on = bool(body.get("enabled", True))
        lang = _cap_lang(body.get("language") or (p.get("captions_auto") or {}).get("language"))
        old = p.get("captions_auto") or {}
        p["captions_auto"] = {"enabled": on, "language": lang}
        if on and old.get("language") != lang:
            for sid, owner, _c, _v in _cap_seqs(p, None):
                owner.pop(_cap_keys(sid)[2], None)
        state["rebuilt"], state["todo"] = captions_sync(pid, p) if on else ({}, [])
    p = mutate(pid, fn)
    job = None
    if state["todo"]:
        job = start_captions_job(pid, state["todo"], p["captions_auto"]["language"])
    return {"captions_auto": p["captions_auto"], "captions": state["rebuilt"], "jobs": [job] if job else []}


def _thumbs_job(pid: str):
    def fn(job: dict, cancel: threading.Event) -> dict:
        p = load(pid)
        a = load_analysis(pid)
        src = source_path(p)
        tdir = S.projects_dir / pid / "thumbs"
        shutil.rmtree(tdir, ignore_errors=True)
        tdir.mkdir(parents=True)
        lut = lut_path(pid, p)
        items = []
        cands = publish.thumbnail_candidates(p, a, 4)
        shorts = [s for s in p.get("shorts", []) if s.get("enabled", True)]
        total = len(cands) + len(shorts) or 1
        k = 0
        for i, t in enumerate(cands):
            if cancel.is_set():
                raise render.RenderCancelled()
            name = f"yt_{i + 1}.jpg"
            text = publish.thumb_text(p, t)
            publish.render_thumbnail(p, src, t, text, tdir / name, S.cache_dir / "thumbwork" / new_id(),
                                     lut_path=lut)
            items.append({"name": name, "t": t, "text": text, "kind": "youtube"})
            k += 1
            job.update(progress=k / total, message="Gerando thumbnails")
        for s in shorts:
            if cancel.is_set():
                raise render.RenderCancelled()
            name = f"capa_{s['id']}.jpg"
            publish.render_thumbnail(p, src, float(s.get("cover_t", 0)), s.get("hook_text", ""), tdir / name,
                                     S.cache_dir / "thumbwork" / new_id(), vertical=True, lut_path=lut)
            items.append({"name": name, "t": s.get("cover_t", 0), "text": s.get("hook_text", ""), "kind": "cover",
                          "short": s["id"]})
            k += 1
            job.update(progress=k / total, message="Gerando capas dos cortes")
        update(pid, thumbnails=items)
        return {"thumbnails": items}
    return fn


@app.post("/api/projects/{pid}/thumbnails")
def start_thumbs(pid: str) -> dict:
    load(pid)
    job = new_job(pid, "thumbnails", "Thumbnails e capas")
    run_job(_misc_pool, job, _thumbs_job(pid))
    return job


@app.post("/api/projects/{pid}/thumbnails/custom")
def custom_thumb(pid: str, body: dict = Body(...)) -> dict:
    p = load(pid)
    t = _num(body.get("t"), 0, float(p["source"]["duration"]), 0)
    text = str(body.get("text", ""))[:60]
    vertical = bool(body.get("vertical", False))
    tdir = S.projects_dir / pid / "thumbs"
    tdir.mkdir(parents=True, exist_ok=True)
    name = f"custom_{new_id()}.jpg"
    publish.render_thumbnail(p, source_path(p), t, text, tdir / name, S.cache_dir / "thumbwork" / new_id(),
                             vertical=vertical, lut_path=lut_path(pid, p))
    item = {"name": name, "t": t, "text": text, "kind": "cover" if vertical else "youtube"}
    mutate(pid, lambda q: q.setdefault("thumbnails", []).append(item))
    return item


@app.get("/api/projects/{pid}/publish")
def publish_info(pid: str) -> dict:
    p = load(pid)
    if p.get("status") != "ready":
        raise HTTPException(409, "O projeto ainda não está pronto.")
    return {"youtube": publish.youtube_meta(p),
            "shorts": [{"id": s["id"], "name": s.get("name"), **publish.short_meta(p, s)}
                       for s in p.get("shorts", []) if s.get("enabled", True)]}


@app.get("/api/projects/{pid}/subtitles.srt")
def subtitles_srt(pid: str):
    p = load(pid)
    if not p.get("subtitles"):
        raise HTTPException(404, "Gere as legendas primeiro.")
    name = re.sub(r"[^\w-]+", "_", p.get("name") or "video")[:60]
    return Response(content=overlay.to_srt(p["subtitles"]), media_type="application/x-subrip",
                    headers={"Content-Disposition": f'attachment; filename="{name}.srt"'})


# ---------------------------------------------------------------------------
# Exportação
# ---------------------------------------------------------------------------

def safe_name(name: str) -> str:
    return re.sub(r"[^\w-]+", "_", name, flags=re.UNICODE).strip("_")[:60] or "video"


def _render_job(pid: str, targets: list[str]):
    def fn(job: dict, cancel: threading.Event) -> dict:
        results = []
        for i, target in enumerate(targets):
            p = load(pid)
            if target == "main":
                label = "YouTube"
                fname = f"{safe_name(p.get('name', 'video'))}_youtube.mp4"
            else:
                sh = next((s for s in p.get("shorts", []) if s["id"] == target), None)
                if sh is None:
                    continue
                label = f"{PLATFORMS.get(sh['platform'], {}).get('label', sh['platform'])}: {sh.get('name', '')}"
                fname = f"{safe_name(p.get('name', 'video'))}_{sh['platform']}_{safe_name(sh.get('name', ''))}_{sh['id'][:4]}.mp4"
            out_dir = S.projects_dir / pid / "outputs"
            out_dir.mkdir(exist_ok=True)

            def prog(f: float, msg: str, i=i, label=label) -> None:
                job.update(progress=(i + f) / len(targets), message=f"{label} — {msg}")

            r = render.render(p, target, source_path(p), out_dir / fname,
                              S.cache_dir / "render" / f"{pid}_{job['id']}_{i}", cache_dir=S.cache_dir,
                              music_path=music_path(pid, p), lut_path=lut_path(pid, p),
                              logo_path=logo_path(pid, p), progress=prog,
                              cancel=cancel, media_dir=media_dir(pid))
            item = {"name": fname, "target": target, "label": label, "created": time.time(),
                    "size": (out_dir / fname).stat().st_size,
                    **{k: r[k] for k in ("duration", "width", "height", "fps", "encoder", "loudness",
                                         "true_peak", "target_loudness")}}
            if target == "main" and p.get("subtitles"):
                srt = out_dir / (Path(fname).stem + ".srt")
                srt.write_text(overlay.to_srt(p["subtitles"]), encoding="utf-8")
                item["srt"] = srt.name

            def add(q: dict, item=item) -> None:
                q["outputs"] = [o for o in q.get("outputs", []) if o["name"] != item["name"]] + [item]
            mutate(pid, add)
            results.append(item)
        return {"outputs": results}
    return fn


@app.post("/api/projects/{pid}/render")
def start_render(pid: str, body: dict = Body(...)) -> dict:
    p = load(pid)
    if p.get("status") != "ready":
        raise HTTPException(409, "O projeto ainda não está pronto.")
    job = _queue_render(pid, body.get("targets") or ["main"], p)
    if job is None:
        raise HTTPException(400, "Nada para exportar.")
    return job


def _queue_render(pid: str, targets: list[str], p: dict | None = None) -> dict | None:
    p = p or load(pid)
    if targets == ["all"]:
        targets = ["main"] + [s["id"] for s in p.get("shorts", []) if s.get("enabled", True)]
    valid = {"main"} | {s["id"] for s in p.get("shorts", [])}
    targets = [t for t in targets if t in valid]
    if not targets:
        return None
    job = new_job(pid, "render", f"Exportando {len(targets)} vídeo(s)")
    run_job(_render_pool, job, _render_job(pid, targets))
    return job


@app.get("/api/jobs/{jid}")
def get_job(jid: str) -> dict:
    j = JOBS.get(jid)
    if not j:
        raise HTTPException(404, "Tarefa não encontrada.")
    return j


@app.post("/api/jobs/{jid}/cancel")
def cancel_job(jid: str) -> dict:
    if jid not in CANCEL:
        raise HTTPException(404, "Tarefa não encontrada.")
    CANCEL[jid].set()
    j = JOBS[jid]
    if j["status"] == "queued":
        j.update(status="cancelled", message="Cancelado")
    return j


@app.get("/api/projects/{pid}/outputs/{name}")
def get_output(pid: str, name: str, download: int = 0):
    if not re.match(r"^[\w.-]+\.(mp4|srt)$", name, flags=re.UNICODE):
        raise HTTPException(400)
    f = pdir(pid) / "outputs" / name
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f, filename=name if download else None,
                        content_disposition_type="attachment" if download else "inline")


@app.delete("/api/projects/{pid}/outputs/{name}")
def delete_output(pid: str, name: str) -> dict:
    if not re.match(r"^[\w.-]+\.mp4$", name, flags=re.UNICODE):
        raise HTTPException(400)
    f = pdir(pid) / "outputs" / name
    f.unlink(missing_ok=True)
    f.with_suffix(".srt").unlink(missing_ok=True)
    mutate(pid, lambda q: q.update(outputs=[o for o in q.get("outputs", []) if o["name"] != name]))
    return {"ok": True}


@app.exception_handler(media.MediaError)
def _media_error(_request: Request, exc: media.MediaError):
    return JSONResponse({"detail": str(exc)[-600:]}, status_code=400)


@app.exception_handler(render.RenderError)
def _render_error(_request: Request, exc: render.RenderError):
    return JSONResponse({"detail": str(exc)[-600:]}, status_code=400)


# ---------------------------------------------------------------------------
# Manutenção
# ---------------------------------------------------------------------------

def _recover() -> None:
    """Projetos que estavam sendo analisados quando o servidor caiu voltam para a fila."""
    for d in S.projects_dir.iterdir():
        f = d / "project.json"
        if not f.exists():
            continue
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if p.get("status") in ("queued", "analyzing"):
            queue_analysis(p["id"])


def _cleanup_loop() -> None:
    while True:
        try:
            _prune_jobs()
            now = time.time()
            for d in S.uploads_dir.iterdir():
                if now - d.stat().st_mtime > 48 * 3600:
                    shutil.rmtree(d, ignore_errors=True)
            for d in (S.cache_dir / "render", S.cache_dir / "stills", S.cache_dir / "thumbwork"):
                if d.exists():
                    for x in d.iterdir():
                        if now - x.stat().st_mtime > 12 * 3600:
                            shutil.rmtree(x, ignore_errors=True) if x.is_dir() else x.unlink(missing_ok=True)
            if S.project_ttl_days > 0:
                busy = {j["project"] for j in JOBS.values() if j["status"] in ("queued", "running")}
                for d in S.projects_dir.iterdir():
                    f = d / "project.json"
                    if f.exists() and d.name not in busy and now - f.stat().st_mtime > S.project_ttl_days * 86400:
                        shutil.rmtree(d, ignore_errors=True)
        except Exception:  # noqa: BLE001
            log_exc("tarefa")
        time.sleep(3600)


# ---------------------------------------------------------------------------
# Interface
# ---------------------------------------------------------------------------

@app.get("/")
def index():
    return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(WEB_DIR / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/icon.svg")
def icon():
    return FileResponse(WEB_DIR / "icon.svg", media_type="image/svg+xml")


app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
app.mount("/assets", StaticFiles(directory=media.ASSETS), name="assets")
