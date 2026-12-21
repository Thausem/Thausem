"""Comandos em português: o entendedor local, as operações no projeto e a IA opcional (simulada)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from thausem import ai, commands as C
from thausem.autoedit import make_clip
from thausem.command_parser import find_times, parse, split_parts, strip_accents
from thausem.profiles import NEUTRAL_COLOR
from thausem.retime import timeline_length


def first(text: str) -> dict:
    ops = parse(text).ops
    assert ops, f"não entendeu: {text}"
    return ops[0]


# ---------------------------------------------------------------------------
# Entendedor local
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text, expect", [
    ("mais contraste", {"op": "color", "param": "contrast", "action": "inc"}),
    ("diminui a saturação", {"op": "color", "param": "saturation", "action": "dec"}),
    ("deixa mais quente", {"op": "color", "param": "temperature", "action": "inc"}),
    ("preto e branco", {"op": "color_preset", "param": "bw"}),
    ("deixa com cara de cinema", {"op": "color_preset", "param": "punchy"}),
    ("deixa o vídeo com 8 minutos", {"op": "duration", "action": "set", "value": 480}),
    ("deixa com 1:30", {"op": "duration", "value": 90}),
    ("mais curto", {"op": "duration", "action": "dec"}),
    ("câmera lenta nos abates", {"op": "slowmo", "where": "kills"}),
    ("slow motion nas 3 melhores jogadas", {"op": "slowmo", "where": "best", "index": 3}),
    ("congela o quadro por 2 segundos", {"op": "freeze", "value": 2}),
    ("flash entre os cortes", {"op": "transition", "param": "flash"}),
    ("tira os primeiros 10 segundos", {"op": "cut_range", "where": "start", "value": 10}),
    ("corta de 1:20 até 1:35", {"op": "cut_range", "value": 80, "value2": 95}),
    ("apaga o segundo clipe", {"op": "delete_clip", "where": "index", "index": 2}),
    ("acelera esse trecho 1.5x", {"op": "speed", "value": 1.5}),
    ("música mais baixa", {"op": "audio", "param": "music_volume", "action": "dec"}),
    ("aumenta a voz", {"op": "audio", "param": "voice_volume", "action": "inc"}),
    ("deixa a música 30%", {"op": "audio", "param": "music_volume", "action": "set"}),
    ("legenda em português", {"op": "captions", "text": "pt"}),
    ("coloca legenda pt-br nos cortes", {"op": "captions", "text": "pt", "scope": "shorts"}),
    ("tira a legenda", {"op": "captions", "action": "off"}),
    ("fundo desfocado no reels", {"op": "layout", "param": "blur", "platform": "reels"}),
    ("exporta tudo", {"op": "export", "scope": "all"}),
    ("desfaz", {"op": "undo"}),
    ("logo no canto superior direito", {"op": "logo", "text": "tr"}),
])
def test_parser_understands(text, expect):
    op = first(text)
    for k, v in expect.items():
        assert op.get(k) == pytest.approx(v) if isinstance(v, float) else op.get(k) == v, (text, op)


def test_parser_splits_several_commands_and_inherits_scope():
    r = parse("deixa o reels com 25 segundos e fundo desfocado, depois mais brilho")
    assert [o["op"] for o in r.ops] == ["duration", "layout", "color"]
    assert r.ops[0]["platform"] == r.ops[1]["platform"] == "reels"
    assert r.ops[0]["value"] == 25 and r.complete


def test_parser_keeps_quotes_as_text():
    op = first('coloca o texto "MAIS CONTRASTE E LEGENDA" no 0:45')
    assert op["op"] == "text_add" and op["text"] == "MAIS CONTRASTE E LEGENDA" and op["value2"] == 45
    assert len(parse('coloca o texto "MAIS CONTRASTE E LEGENDA" no 0:45').ops) == 1


def test_parser_protects_preto_e_branco_and_ranges():
    assert [o["op"] for o in parse("deixa preto e branco").ops] == ["color_preset"]
    op = first("corta entre 10 e 20 segundos")
    assert op["op"] == "cut_range" and (op["value"], op["value2"]) == (10, 20)


def test_parser_reports_what_it_did_not_understand():
    r = parse("mais contraste e faz um café pra mim")
    assert [o["op"] for o in r.ops] == ["color"]
    assert r.unknown == ["faz um café pra mim"] and not r.complete
    r = parse("corta o começo")                 # falta dizer quanto
    assert not r.ops and r.hints


def test_time_and_accent_helpers():
    assert strip_accents("câmera lenta ação") == "camera lenta acao"
    assert len(strip_accents("ÇÃÕÉ")) == 4
    assert [t.secs for t in find_times("aos 1:20, por 2 minutos e meio e 3s")] == [80, 150, 3]
    assert len(split_parts("a, b e c", [])) == 3


# ---------------------------------------------------------------------------
# Operações no projeto
# ---------------------------------------------------------------------------

def _project() -> dict:
    tl = [{**make_clip(0, 10), "id": "a", "score": 1.0}, {**make_clip(20, 30), "id": "b", "score": 3.0},
          {**make_clip(40, 50), "id": "c", "score": 2.0}]
    short = {"id": "s1", "platform": "tiktok", "name": "Ace", "clips": [{**make_clip(20, 50), "id": "k"}],
             "layout": "crop", "hook_text": "", "captions": [], "captions_enabled": True, "texts": [], "sfx_marks": []}
    return {"id": "p", "mode": "cs2", "format": "fragmovie", "source": {"duration": 120.0}, "timeline": tl,
            "shorts": [short], "kills": [{"t": 25.0, "own": True}, {"t": 45.0, "own": True}],
            "color": dict(NEUTRAL_COLOR), "audio": {"music_volume": 0.22}, "export": {}, "texts": [],
            "sfx_marks": [], "options": {"shorts_count": 1}, "target_duration": 30}


def run(p: dict, text: str, **ctx) -> C.Outcome:
    return C.apply_ops(p, parse(text).ops, C.Ctx(**ctx))


def test_color_steps_and_limits():
    p = _project()
    run(p, "mais contraste")
    assert p["color"]["contrast"] == pytest.approx(NEUTRAL_COLOR["contrast"] + 0.08)
    run(p, "contraste 300%")
    assert p["color"]["contrast"] <= 2.5


def test_cut_range_shifts_texts():
    p = _project()
    p["texts"] = [{"id": "t", "text": "OI", "start": 15.0, "end": 17.0}]
    out = run(p, "tira os primeiros 4 segundos")
    assert not out.failed
    assert timeline_length(p["timeline"]) == pytest.approx(26.0)
    assert p["texts"][0]["start"] == pytest.approx(11.0)
    assert "main" in out.changed


def test_slowmo_on_kills_only_touches_clips_with_kills():
    p = _project()
    out = run(p, "câmera lenta nos abates")
    assert out.done and not out.failed
    slow = [c for c in p["timeline"] if float(c.get("speed", 1)) < 1]
    assert {c["start"] <= 25 <= c["end"] or c["start"] <= 45 <= c["end"] for c in slow} == {True}
    assert timeline_length(p["timeline"]) > 30           # a câmera lenta alonga o vídeo


def test_delete_text_and_sfx_by_command():
    p = _project()
    run(p, 'coloca o texto "QUE ISSO" no 0:05')
    assert p["texts"][0]["text"] == "QUE ISSO" and p["texts"][0]["start"] == 5
    run(p, "apaga o segundo clipe")
    assert [c["id"] for c in p["timeline"] if c.get("enabled", True)] == ["a", "c"]


def test_short_duration_and_layout():
    p = _project()
    out = run(p, "deixa o tiktok com 20 segundos e fundo desfocado")
    assert not out.failed, out.failed
    sh = p["shorts"][0]
    assert timeline_length(sh["clips"]) == pytest.approx(20, abs=0.6)
    assert sh["layout"] == "blur"


def test_captions_command_turns_on_auto_captions():
    p = _project()
    p["shorts"][0]["captions_edited"] = True
    out = run(p, "legenda em português em tudo")
    assert p["captions_auto"] == {"enabled": True, "language": "pt"}
    assert out.jobs == [{"kind": "captions", "targets": ["main", "s1"], "language": "pt"}]
    assert "captions_edited" not in p["shorts"][0]
    run(p, "tira a legenda")
    assert p["captions_auto"]["enabled"] is False


def test_undo_and_errors_are_reported():
    p = _project()
    assert run(p, "desfaz").client == ["undo"]
    out = run(p, "corta de 5:00 até 6:00")
    assert out.failed and not out.done


def test_invalid_ops_are_dropped():
    assert C.clean_op({"op": "rm -rf"}) is None
    op = C.clean_op({"op": "color", "param": "contrast", "action": "explode", "value": True, "scope": "x"})
    assert op == {"op": "color", "param": "contrast"}


# ---------------------------------------------------------------------------
# IA opcional (cliente simulado: nada sai da máquina)
# ---------------------------------------------------------------------------

class FakeMessages:
    def __init__(self, payload, stop="end_turn"):
        self.payload, self.stop, self.calls = payload, stop, []

    def create(self, **kw):
        self.calls.append(kw)
        blocks = [SimpleNamespace(type="thinking", thinking=""),
                  SimpleNamespace(type="text", text=json.dumps(self.payload))]
        return SimpleNamespace(stop_reason=self.stop, content=blocks)


@pytest.fixture
def fake_ai(monkeypatch):
    pytest.importorskip("anthropic")

    def install(payload, stop="end_turn"):
        msgs = FakeMessages(payload, stop)
        monkeypatch.setattr(ai, "_get_client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=msgs)))
        monkeypatch.setattr(ai, "status", lambda: {"available": True, "reason": ""})
        return msgs
    return install


def test_ai_returns_clean_ops(fake_ai):
    nulls = dict.fromkeys(("scope", "platform", "where", "param", "action", "value", "value2", "index", "text"))
    msgs = fake_ai({"reply": "Vou deixar mais vibrante.", "ops": [
        {**nulls, "op": "color", "param": "vibrance", "action": "inc"},
        {**nulls, "op": "inventada"},
    ]})
    reply, ops = ai.interpret("deixa mais vibrante tipo filme", _project(), C.Ctx())
    assert reply == "Vou deixar mais vibrante."
    assert ops == [{"op": "color", "param": "vibrance", "action": "inc"}]
    kw = msgs.calls[0]
    assert kw["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in kw["betas"]
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["output_config"]["effort"] in ("low", "medium", "high", "xhigh", "max")
    sent = json.loads(kw["messages"][0]["content"])
    assert sent["command"] == "deixa mais vibrante tipo filme"
    assert [c["n"] for c in sent["project"]["sequences"][0]["clips"]] == [1, 2, 3]


def test_ai_refusal_gives_no_ops(fake_ai):
    fake_ai({"reply": "", "ops": []}, stop="refusal")
    reply, ops = ai.interpret("qualquer coisa", _project(), C.Ctx())
    assert ops == [] and reply


def test_ai_schema_matches_ops():
    props = ai.OP_SCHEMA["properties"]
    assert set(props["op"]["enum"]) == set(C.OPS)
    assert set(ai.OP_SCHEMA["required"]) == set(props)
    assert all(k in ai.SYSTEM for k in ("cut_range", "captions", "slowmo"))


def test_ai_off_without_credentials(monkeypatch, tmp_path):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "vazio"))
    st = ai.status()
    assert st["available"] is False and st["reason"]
    monkeypatch.setenv("THAUSEM_AI", "off")
    assert "desligada" in ai.status()["reason"]


README_EXAMPLES = [
    "deixa com 8 minutos", "mais curto", "deixa o reels com 25 segundos", "mais contraste", "menos saturação",
    "mais quente", "preto e branco", "cara de cinema", "música mais baixa", "aumenta a voz", "deixa a música 30%",
    "melhora a voz", "tira os primeiros 10 segundos", "corta de 1:20 até 1:35", "apaga o segundo clipe", "divide aqui",
    "câmera lenta nos abates", "slow nas 3 melhores jogadas", "acelera esse trecho 1.5x", "congela por 2 segundos",
    "zoom no abate", "flash entre os cortes", "escurece o final", "dissolve no começo",
    'coloca o texto "QUE JOGADA" no 0:45', "whoosh nos cortes", "impacto nos abates", "gancho: ACE NO ÚLTIMO ROUND",
    "fundo desfocado", "facecam em cima no TikTok", "refaz os cortes com 4 por plataforma", "legenda em português",
    "legenda em inglês nos cortes", "grava a legenda no vídeo", "tira a legenda", "logo no canto superior direito",
    "exporta em 1080p 60 fps", "exporta tudo", "desfaz", "modo LoL", "som mais limpo", "tira o som do clipe",
]


@pytest.mark.parametrize("text", README_EXAMPLES)
def test_readme_examples_are_understood(text):
    r = parse(text)
    assert r.complete, (text, r)


def test_cut_points_are_not_vertical_cuts():
    assert "scope" not in first("whoosh nos cortes")
    assert first("whoosh nos cortes verticais")["scope"] == "shorts"
    assert first("refaz os cortes com 4 por plataforma")["value"] == 4
