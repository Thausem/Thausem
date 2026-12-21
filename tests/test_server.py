"""API do servidor: login, envio em partes com retomada, análise, edição e exportação."""

from __future__ import annotations

import os
import tempfile
import time

import pytest

# A configuração é lida na importação do servidor: define antes.
_WS = tempfile.mkdtemp(prefix="thausem-test-")
os.environ.update(THAUSEM_WORKSPACE=_WS, THAUSEM_PASSWORD="segredo", THAUSEM_WHISPER_MODEL="tiny",
                  THAUSEM_RENDER_WORKERS="1")

from fastapi.testclient import TestClient  # noqa: E402

from thausem import server  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(server.app) as c:
        yield c


def _login(c: TestClient) -> None:
    r = c.post("/api/login", json={"password": "segredo"})
    assert r.status_code == 200, r.text


def _wait(c: TestClient, pid: str, timeout: float = 240) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        p = c.get(f"/api/projects/{pid}").json()
        if p["status"] in ("ready", "error"):
            return p
        time.sleep(0.5)
    raise AssertionError("análise não terminou")


def _job(c: TestClient, jid: str, timeout: float = 600) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = c.get(f"/api/jobs/{jid}").json()
        if j["status"] in ("done", "error", "cancelled"):
            return j
        time.sleep(0.5)
    raise AssertionError("tarefa não terminou")


def test_auth(client):
    client.cookies.clear()
    assert client.get("/api/health").json()["ok"]
    assert client.get("/").status_code == 200                       # a página abre (tela de login)
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/session").json() == {"auth_required": True, "logged_in": False}
    assert client.post("/api/login", json={"password": "x"}).status_code == 401
    _login(client)
    assert client.get("/api/session").json()["logged_in"] is True
    assert client.get("/api/projects").status_code == 200
    r = client.get("/api/projects")
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"


def test_info_and_profiles(client):
    _login(client)
    info = client.get("/api/info").json()
    assert "ffmpeg" in info and info["max_upload_gb"] > 0
    prof = {p["key"]: p for p in client.get("/api/profiles").json()["modes"]}
    assert set(prof) == {"free", "lol", "cs2"}
    assert prof["cs2"]["short_rules"]["tiktok"]["max"] <= 60


def test_upload_rejects_bad_files(client):
    _login(client)
    assert client.post("/api/uploads", json={"name": "x.exe", "size": 10}).status_code == 400
    assert client.post("/api/uploads", json={"name": "x.mp4", "size": 0}).status_code == 400
    assert client.post("/api/uploads", json={"name": "x.mp4", "size": 10 ** 15}).status_code == 413


def test_full_flow(client, cs2_sample):
    _login(client)
    data = cs2_sample.read_bytes()
    up = client.post("/api/uploads", json={"name": "partida.mp4", "size": len(data), "mode": "cs2",
                                           "format": "fragmovie", "duration": 20, "shorts_count": 1}).json()
    uid, chunk = up["id"], 1024 * 1024        # partes menores que o padrão, para testar a retomada
    r = client.put(f"/api/uploads/{uid}", params={"offset": 0}, content=data[:chunk])
    assert r.json()["received"] == chunk
    # parte repetida (conexão caiu e o navegador reenviou): 409 com o que já chegou
    r = client.put(f"/api/uploads/{uid}", params={"offset": 0}, content=data[:chunk])
    assert r.status_code == 409 and r.json()["received"] == chunk
    assert client.post(f"/api/uploads/{uid}/complete", json={}).status_code == 409   # ainda falta
    off = chunk
    while off < len(data):
        r = client.put(f"/api/uploads/{uid}", params={"offset": off}, content=data[off:off + chunk])
        assert r.status_code == 200, r.text
        off = r.json()["received"]
    assert client.get(f"/api/uploads/{uid}").json()["received"] == len(data)
    p = client.post(f"/api/uploads/{uid}/complete", json={}).json()
    pid = p["id"]
    p = _wait(client, pid)
    assert p["status"] == "ready", p.get("error")
    assert p["mode"] == "cs2" and p["format"] == "fragmovie" and len(p["kills"]) >= 5
    assert abs(sum((c["end"] - c["start"]) for c in p["timeline"]) - 20) < 8
    assert p["shorts"]
    # o original toca no navegador: o editor abre já, e a prévia leve chega depois
    for _ in range(120):
        if client.get(f"/api/projects/{pid}").json()["media"].get("proxy"):
            break
        time.sleep(0.5)
    assert client.get(f"/api/projects/{pid}").json()["media"]["proxy"]
    assert client.post(f"/api/projects/{pid}/reanalyze").status_code == 409

    # mídia para a interface
    assert client.get(f"/api/projects/{pid}/media/video", headers={"Range": "bytes=0-99"}).status_code == 206
    assert client.get(f"/api/projects/{pid}/media/filmstrip.jpg").status_code == 200
    assert client.get(f"/api/projects/{pid}/media/wave/0").status_code == 200
    r = client.get(f"/api/projects/{pid}/still", params={"t": 2, "w": 320})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"

    # edição manual: valores fora da faixa são corrigidos pelo servidor
    tl = p["timeline"]
    tl[0].update(speed=99, zoom=0.1, label="editado à mão")
    r = client.put(f"/api/projects/{pid}", json={"timeline": tl, "color": {"contrast": 9},
                                                 "export": {"resolution": "720", "quality": "rapida"},
                                                 "markers": [5.0, 5.0, -3]})
    assert r.status_code == 200
    q = client.get(f"/api/projects/{pid}").json()
    assert q["timeline"][0]["label"] == "editado à mão"
    assert q["timeline"][0]["speed"] == 8 and q["timeline"][0]["zoom"] == 1   # limites: 0,1-8x e 1-3x
    assert q["color"]["contrast"] == 2.5 and q["markers"] == [0.0, 5.0]

    # refazer a pré-edição em outro modo e desfazer pelo cliente (derived)
    before = {k: q[k] for k in ("mode", "format", "target_duration", "kills", "events", "curve", "dead")}
    r = client.post(f"/api/projects/{pid}/autoedit", json={"mode": "lol", "duration": 15, "use_markers": False})
    assert r.json()["mode"] == "lol"
    client.put(f"/api/projects/{pid}", json={"timeline": q["timeline"], "derived": before})
    q2 = client.get(f"/api/projects/{pid}").json()
    assert q2["mode"] == "cs2" and q2["format"] == "fragmovie"

    pub = client.get(f"/api/projects/{pid}/publish").json()
    assert pub["youtube"]["titles"] and pub["shorts"]

    # exportação: principal + 1 corte
    targets = ["main", q2["shorts"][0]["id"]]
    job = client.post(f"/api/projects/{pid}/render", json={"targets": targets}).json()
    job = _job(client, job["id"])
    assert job["status"] == "done", job
    outs = job["result"]["outputs"]
    assert [o["target"] for o in outs] == targets
    for o in outs:
        assert abs(o["loudness"] - (-14.0)) <= 1.0 and o["true_peak"] <= -0.9, o
        r = client.get(f"/api/projects/{pid}/outputs/{o['name']}", params={"download": 1})
        assert r.status_code == 200 and len(r.content) == o["size"]
        assert "attachment" in r.headers.get("content-disposition", "")
    assert (outs[0]["width"], outs[0]["height"]) == (1280, 720)
    assert (outs[1]["width"], outs[1]["height"]) == (1080, 1920)
    assert client.get(f"/api/projects/{pid}/outputs/..%2Fproject.json").status_code in (400, 404)

    assert client.delete(f"/api/projects/{pid}").json()["ok"]
    assert client.get(f"/api/projects/{pid}").status_code == 404


def test_bad_ids_are_rejected(client):
    _login(client)
    assert client.get("/api/projects/../../etc").status_code in (400, 404)
    assert client.get("/api/projects/ZZZ").status_code in (400, 404)
