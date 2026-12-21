"""API do servidor: login, envio em partes com retomada, análise, edição e exportação."""

from __future__ import annotations

import os
import subprocess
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
    allp = client.get("/api/profiles").json()
    assert set(allp["sfx"]) >= {"whoosh", "impact", "riser", "pop", "ding"}
    assert set(allp["transition_defaults"]) == {"black", "flash", "dissolve"}
    r = client.get("/api/sfx/whoosh")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content[:4] == b"RIFF"
    assert client.get("/api/sfx/nada").status_code == 404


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
    # cada versão tem o seu endereço (o player não pode ver o arquivo trocar no meio)
    src = client.get(f"/api/projects/{pid}/media/video", params={"v": "source"}, headers={"Range": "bytes=0-"})
    prx = client.get(f"/api/projects/{pid}/media/video", params={"v": "proxy"}, headers={"Range": "bytes=0-"})
    assert src.status_code == prx.status_code == 206 and src.content == cs2_sample.read_bytes()
    assert prx.content != src.content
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

    # ferramentas de edição: os valores passam pela validação do servidor
    tl = q2["timeline"]
    a = tl[0]
    tl[0] = {**a, "transition": "dissolve", "transition_dur": 9, "volume": 5, "zoom_x": -1, "zoom_y": 0.25}
    tl.insert(1, {"id": "frz1", "start": a["end"], "end": a["end"] + 3, "freeze": True, "hold": 99, "zoom": 1.15})
    tl[2] = {**tl[2], "transition": "wipe", "mute": True}
    texts = [{"text": "ACE", "start": 4, "end": 1, "x": 3, "y": 0.2, "size": 1, "color": "red", "style": "neon",
              "anim": "slide"}, "lixo"]
    marks = [{"name": "impact", "t": 3, "volume": 9}, {"name": "rm -rf", "t": 1}, {"name": "whoosh", "t": -5}]
    assert client.put(f"/api/projects/{pid}", json={"timeline": tl, "texts": texts, "sfx_marks": marks,
                                                    "logo": {"pos": "bl"}}).status_code == 200
    q3 = client.get(f"/api/projects/{pid}").json()
    c0, fz, c2 = q3["timeline"][:3]
    assert c0["transition"] == "dissolve" and c0["transition_dur"] == 2 and c0["volume"] == 2 and c0["zoom_x"] == 0
    assert fz["freeze"] and fz["hold"] == 10 and fz["end"] - fz["start"] == pytest.approx(0.05) and fz["speed"] == 1
    assert "transition" not in c2 and c2["mute"] is True
    [t] = q3["texts"]
    assert (t["start"], t["end"], t["x"], t["size"], t["color"], t["style"], t["anim"]) == \
        (1, 4, 1, 0.3, "#FFFFFF", "outline", "slide")
    assert [(m["name"], m["t"], m["volume"]) for m in q3["sfx_marks"]] == [("whoosh", 0, 1), ("impact", 3, 2)]
    assert q3["logo"] is None                             # sem arquivo, as opções do logo não valem nada
    # logo: envio, ajustes, imagem para a prévia
    png = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=300x120", "-frames:v", "1",
                          "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    assert client.post(f"/api/projects/{pid}/logo", files={"file": ("logo.exe", b"MZ", "application/octet-stream")}
                       ).status_code == 400
    assert client.post(f"/api/projects/{pid}/logo", files={"file": ("logo.png", b"nao e png", "image/png")}
                       ).status_code == 400
    lg = client.post(f"/api/projects/{pid}/logo", files={"file": ("meu logo.png", png, "image/png")}).json()["logo"]
    assert (lg["width"], lg["height"]) == (300, 120) and lg["file"] == "logo.png"
    client.put(f"/api/projects/{pid}", json={"logo": {"pos": "bl", "size": 9, "opacity": 0.5, "file": "../x"}})
    lg = client.get(f"/api/projects/{pid}").json()["logo"]
    assert (lg["pos"], lg["size"], lg["opacity"], lg["file"]) == ("bl", 0.5, 0.5, "logo.png")
    assert client.get(f"/api/projects/{pid}/media/logo").content[:4] == b"\x89PNG"
    r = client.get(f"/api/projects/{pid}/still", params={"t": 1, "w": 320})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"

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
    assert client.delete(f"/api/projects/{pid}/logo").json()["ok"]
    assert client.get(f"/api/projects/{pid}").json()["logo"] is None
    assert client.get(f"/api/projects/{pid}/media/logo").status_code == 404

    assert client.delete(f"/api/projects/{pid}").json()["ok"]
    assert client.get(f"/api/projects/{pid}").status_code == 404


def test_bad_ids_are_rejected(client):
    _login(client)
    assert client.get("/api/projects/../../etc").status_code in (400, 404)
    assert client.get("/api/projects/ZZZ").status_code in (400, 404)


def _upload(c: TestClient, sample, **opts) -> str:
    data = sample.read_bytes()
    up = c.post("/api/uploads", json={"name": "partida.mp4", "size": len(data), **opts}).json()
    off = 0
    while off < len(data):
        off = c.put(f"/api/uploads/{up['id']}", params={"offset": off}, content=data[off:off + up["chunk_size"]]
                    ).json()["received"]
    return c.post(f"/api/uploads/{up['id']}/complete", json={}).json()["id"]


def _idle(c: TestClient, pid: str, timeout: float = 120) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        p = c.get(f"/api/projects/{pid}").json()
        if not p["jobs"]:
            return p
        time.sleep(0.3)
    raise AssertionError("tarefas não terminaram")


def test_commands_and_auto_captions(client, cs2_sample, monkeypatch):
    """Comandos e legendas automáticas que acompanham a edição (transcrição simulada)."""
    from thausem import captions
    calls = []

    def fake_transcribe(path, track, ranges, *, language=None, initial_prompt=None, progress=None, **kw):
        calls.append({"ranges": list(ranges), "language": language, "prompt": initial_prompt})
        words, k = [], 0
        for s, e in ranges:
            t = s
            while t + 0.3 < e:
                words.append({"start": round(t, 3), "end": round(t + 0.3, 3), "text": f"fala{k}", "p": 0.9})
                t += 0.5
                k += 1
        return words

    monkeypatch.setattr(captions, "available", lambda: True)
    monkeypatch.setattr(captions, "transcribe", fake_transcribe)
    _login(client)
    info = client.get("/api/info").json()
    assert "ai" in info and info["caption_languages"]["pt"].startswith("português")

    pid = _upload(client, cs2_sample, mode="cs2", format="fragmovie", duration=20, shorts_count=1,
                  captions_auto=True, captions_language="pt")
    assert _wait(client, pid)["status"] == "ready"
    p = _idle(client, pid)
    # começou sozinho depois da análise, em português e com o vocabulário do CS2
    assert calls and calls[0]["language"] == "pt" and "Counter-Strike" in calls[0]["prompt"]
    assert p["captions_auto"] == {"enabled": True, "language": "pt"}
    assert p["subtitles"] and all(s["captions"] for s in p["shorts"])
    first_main = p["subtitles"][0]["start"]

    # comando: corta o começo; a legenda acompanha sem transcrever de novo
    n = len(calls)
    r = client.post(f"/api/projects/{pid}/command", json={"text": "tira os primeiros 2 segundos", "target": "main"})
    d = r.json()
    assert r.status_code == 200 and d["changed"] and d["engine"] == "local" and "apaguei" in d["reply"]
    q = _idle(client, pid)
    assert len(calls) == n
    assert q["subtitles"][0]["start"] == pytest.approx(max(0.0, first_main - 2), abs=0.6)

    # o navegador manda legendas velhas: as automáticas são do servidor
    sh = q["shorts"][0]
    stale = [{**s, "captions": []} for s in q["shorts"]]
    client.put(f"/api/projects/{pid}", json={"shorts": stale, "subtitles": []})
    q2 = client.get(f"/api/projects/{pid}").json()
    assert q2["shorts"][0]["captions"] == sh["captions"] and q2["subtitles"] == q["subtitles"]

    # legenda corrigida à mão: fica, mesmo mudando os cortes
    mine = [{**sh, "captions": [{"start": 0, "end": 1, "text": "MINHA", "words": []}], "captions_edited": True}]
    mine[0]["clips"] = [{**c, "end": c["end"] - 0.5} for c in sh["clips"]]
    r = client.put(f"/api/projects/{pid}", json={"shorts": mine})
    assert r.status_code == 200
    q3 = client.get(f"/api/projects/{pid}").json()
    assert q3["shorts"][0]["captions"][0]["text"] == "MINHA" and q3["shorts"][0]["captions_edited"]
    back = [{**q3["shorts"][0], "captions_edited": False}]
    r = client.put(f"/api/projects/{pid}", json={"shorts": back}).json()     # "Voltar ao automático"
    assert r["captions"][sh["id"]][0]["text"] != "MINHA"
    assert client.get(f"/api/projects/{pid}").json()["shorts"][0]["captions"][0]["text"] != "MINHA"
    client.put(f"/api/projects/{pid}", json={"shorts": mine})

    # outro idioma: transcreve de novo (cache separado por idioma) e devolve a legenda ao automático
    r = client.post(f"/api/projects/{pid}/command", json={"text": "legenda em inglês em tudo", "target": "main"}).json()
    assert r["jobs"] and not r["failed"]
    q4 = _idle(client, pid)
    assert calls[-1]["language"] == "en" and q4["captions_auto"]["language"] == "en"
    assert not q4["shorts"][0].get("captions_edited") and q4["shorts"][0]["captions"][0]["text"] != "MINHA"
    ws = server.S.projects_dir / pid
    assert (ws / "words_0_pt.json").exists() and (ws / "words_0_en.json").exists()

    # várias ordens de uma vez, e o que não deu para entender
    r = client.post(f"/api/projects/{pid}/command",
                    json={"text": "mais contraste e flash entre os cortes", "target": "main"}).json()
    assert len(r["done"]) == 2 and r["project"]["color"]["contrast"] > q4["color"]["contrast"]
    r = client.post(f"/api/projects/{pid}/command", json={"text": "faz um café pra mim", "ai": "off"}).json()
    assert not r["changed"] and r["unknown"] and "Não entendi" in r["reply"]
    assert client.post(f"/api/projects/{pid}/command", json={"text": "  "}).status_code == 400

    # desligar as legendas automáticas
    r = client.put(f"/api/projects/{pid}/captions_auto", json={"enabled": False}).json()
    assert r["captions_auto"]["enabled"] is False
    assert client.delete(f"/api/projects/{pid}").json()["ok"]
