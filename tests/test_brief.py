"""Pedido inicial ("o que você espera do vídeo?") nos três modos, sem IA."""

import time

import pytest
from conftest import KILLS
from fastapi.testclient import TestClient

from thausem import autoedit, server
from thausem.brief import EXAMPLES, parse_brief
from thausem.retime import timeline_length


def test_lol_brief():
    b = parse_brief("vídeo de 8 minutos só com as teamfights, guarda o melhor pro final, legenda em português "
                    "e 2 cortes por plataforma", "lol", {"duration": 600})
    assert b["options"] == {"duration": 480.0, "captions_auto": True, "captions_language": "pt", "shorts_count": 2}
    assert b["prefs"] == {"min_kills": 2, "order": "crescendo"}
    assert not b["ops"] and not b["unknown"]
    assert any("teamfights" in x for x in b["understood"])
    b = parse_brief("inclui o barão e o dragão", "lol")
    assert b["notes"] and "Barão" in b["notes"][0] and not b["unknown"]       # não finge que detecta objetivos


def test_cs2_brief():
    b = parse_brief("frag movie de 2 minutos só com os aces e 4ks, câmera lenta nos abates e flash entre os cortes",
                    "cs2")
    assert b["options"] == {"format": "fragmovie", "duration": 120.0}
    assert b["prefs"] == {"min_kills": 4}                    # "aces e 4Ks" = a partir de 4
    assert [o["op"] for o in b["ops"]] == ["slowmo", "transition"]
    b = parse_brief("3 cortes de 30 segundos só para TikTok e Reels, o clutch no começo", "cs2")
    assert b["options"]["shorts_count"] == 3 and b["prefs"]["platforms"] == ["reels", "tiktok"]
    assert b["ops"][0] == {"op": "duration", "action": "set", "value": 30.0, "scope": "shorts"}
    assert b["notes"] and "Clutch" in b["notes"][0] and not b["unknown"]


def test_free_brief():
    b = parse_brief("vídeo de 5 minutos com os melhores momentos, tira as partes paradas, começa com o melhor "
                    "momento, sem cortes verticais", "free")
    assert b["options"] == {"duration": 300.0, "shorts_count": 0}
    assert b["prefs"]["teaser"] is True and b["prefs"]["pace"] < 1
    b = parse_brief("na ordem cronológica, com mais contexto, monetizar no tiktok, estilo trailer", "free")
    assert b["prefs"] == {"order": "chrono", "pace": 1.4} and b["options"] == {"tiktok60": True}
    assert b["ops"] == [{"op": "style", "param": "trailer"}]
    b = parse_brief("um vídeo curto e sem firula", "free", {"duration": 300})
    assert b["options"]["duration"] == pytest.approx(180) and b["prefs"]["effects"] is False


def test_brief_examples_and_unknown():
    for mode, ex in EXAMPLES.items():
        for e in ex:
            b = parse_brief(e, mode)
            assert b["understood"] or b["notes"], (mode, e)
            assert not b["unknown"], (mode, e, b["unknown"])
    b = parse_brief("quero um vídeo legal, blablabla xyz", "free")
    assert b["unknown"] and len(b["suggestions"]) == 3
    assert parse_brief("", "cs2")["understood"] == []


def test_auto_edit_prefs(cs2):
    info, a = cs2
    base = autoedit.auto_edit(a, "cs2", 30, "fragmovie", 1, info=info)
    big = autoedit.auto_edit(a, "cs2", 30, "fragmovie", 1, info=info, prefs={"min_kills": 3})
    # só o 3K (40 / 41,5 / 47) entra
    for c in big["timeline"]:
        assert c["start"] >= 30 and c["end"] <= 60, c
    assert any("3+ abates" in w for w in big["warnings"])
    assert timeline_length(big["timeline"]) <= timeline_length(base["timeline"]) + 0.5
    chrono = autoedit.auto_edit(a, "cs2", 30, "fragmovie", 1, info=info, prefs={"order": "chrono"}, teaser=False)
    starts = [c["start"] for c in chrono["timeline"]]
    assert starts == sorted(starts)
    tight = autoedit.auto_edit(a, "cs2", 30, "fragmovie", 2, info=info, prefs={"pace": 0.5})
    loose = autoedit.auto_edit(a, "cs2", 30, "fragmovie", 2, info=info, prefs={"pace": 1.8})
    assert tight["shorts"] != loose["shorts"]
    only = autoedit.auto_edit(a, "cs2", 30, "fragmovie", 1, info=info, prefs={"platforms": ["tiktok"]})
    assert only["shorts"] and {s["platform"] for s in only["shorts"]} == {"tiktok"}


@pytest.fixture(scope="module")
def client():
    with TestClient(server.app) as c:
        yield c


def _wait(c, pid, timeout=240):
    t0 = time.time()
    while time.time() - t0 < timeout:
        p = c.get(f"/api/projects/{pid}").json()
        if p["status"] in ("ready", "error") and not p["jobs"]:
            return p
        time.sleep(0.3)
    raise AssertionError("análise não terminou")


def test_brief_on_upload_and_redo(client, cs2_sample):
    client.post("/api/login", json={"password": "segredo"})
    pre = client.post("/api/brief", json={"text": "só os 3K, mais contraste e sem cortes verticais", "mode": "cs2",
                                          "duration": 20}).json()
    assert pre["options"] == {"shorts_count": 0} and pre["prefs"] == {"min_kills": 3}
    assert len(pre["understood"]) == 3

    data = cs2_sample.read_bytes()
    up = client.post("/api/uploads", json={"name": "partida.mp4", "size": len(data), "mode": "cs2",
                                           "format": "fragmovie", "duration": 20, "shorts_count": 2,
                                           "brief": "só os 3K, flash entre os cortes, mais contraste e sem cortes "
                                                    "verticais"}).json()
    off = 0
    while off < len(data):
        off = client.put(f"/api/uploads/{up['id']}", params={"offset": off},
                         content=data[off:off + up["chunk_size"]]).json()["received"]
    pid = client.post(f"/api/uploads/{up['id']}/complete", json={}).json()["id"]
    p = _wait(client, pid)
    assert p["status"] == "ready", p.get("error")
    assert p["options"]["brief"].startswith("só os 3K") and p["options"]["shorts_count"] == 0
    assert p["shorts"] == []                                            # "sem cortes verticais"
    r = p["brief_result"]
    assert r["understood"] and not r["failed"] and len(r["done"]) == 2
    assert any(c.get("transition") == "flash" for c in p["timeline"][1:])
    assert any("ontraste" in x for x in r["done"])
    assert [k for k in KILLS if 39 <= k <= 48] == [40.0, 41.5, 47.0]
    for c in p["timeline"]:
        assert c["start"] >= 30 and c["end"] <= 60, c                  # só o 3K

    # "Refazer com este pedido": o pedido novo vale, inclusive os cortes verticais
    q = client.post(f"/api/projects/{pid}/autoedit", json={"mode": "cs2", "format": "fragmovie", "duration": 20,
                                                           "shorts_count": 0, "brief": "2 cortes por plataforma"}).json()
    assert q["options"]["brief"] == "2 cortes por plataforma" and q["options"]["shorts_count"] == 2
    assert q["shorts"] and q["brief_result"]["text"] == "2 cortes por plataforma"
    # Pré-editar do topo: continua seguindo o pedido salvo (os lances), mas a duração da barra vale
    q = client.post(f"/api/projects/{pid}/autoedit", json={"mode": "cs2", "format": "fragmovie", "duration": 25,
                                                           "shorts_count": 2}).json()
    assert q["options"]["brief"] == "2 cortes por plataforma" and q["target_duration"] == pytest.approx(25, abs=1)
    assert client.delete(f"/api/projects/{pid}").json()["ok"]
