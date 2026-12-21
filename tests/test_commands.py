"""Comandos em português: o entendedor local, as operações no projeto e o Claude (simulado)."""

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
# Claude (cliente simulado: nada sai da máquina)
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


NULLS = dict.fromkeys(("scope", "platform", "where", "param", "action", "value", "value2", "index", "text"))


def test_ai_returns_clean_ops(fake_ai):
    msgs = fake_ai({"reply": "Vou deixar mais vibrante.", "suggestions": ["emendas mais suaves", "", 3], "ops": [
        {**NULLS, "op": "color", "param": "vibrance", "action": "inc"},
        {**NULLS, "op": "inventada"},
    ]})
    p = _project()
    p["command_log"] = [{"text": "mais contraste", "reply": "Cor: contraste ↑", "engine": "local"}]
    reply, ops, sug = ai.interpret("deixa mais vibrante tipo filme", p, C.Ctx())
    assert reply == "Vou deixar mais vibrante." and sug == ["emendas mais suaves"]
    assert ops == [{"op": "color", "param": "vibrance", "action": "inc"}]
    kw = msgs.calls[0]
    assert kw["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in kw["betas"]
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["output_config"]["effort"] in ("low", "medium", "high", "xhigh", "max")
    sent = json.loads(kw["messages"][0]["content"])
    assert sent["command"] == "deixa mais vibrante tipo filme"
    assert [c["n"] for c in sent["project"]["sequences"][0]["clips"]] == [1, 2, 3]
    assert sent["history"] == [{"command": "mais contraste", "reply": "Cor: contraste ↑"}]


def test_ai_refusal_gives_no_ops(fake_ai):
    fake_ai({"reply": "", "ops": [], "suggestions": []}, stop="refusal")
    reply, ops, _sug = ai.interpret("qualquer coisa", _project(), C.Ctx())
    assert ops == [] and reply


def test_ai_falls_back_to_next_model(monkeypatch):
    """Conta sem acesso ao modelo mais novo: usa o seguinte e lembra disso."""
    anthropic = pytest.importorskip("anthropic")
    import httpx
    used = []

    class Msgs(FakeMessages):
        def create(self, **kw):
            used.append(kw["model"])
            if kw["model"] == "novo":
                req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
                raise anthropic.NotFoundError("model: novo", response=httpx.Response(404, request=req), body=None)
            return super().create(**kw)
    msgs = Msgs({"reply": "ok", "ops": [], "suggestions": []})
    monkeypatch.setattr(ai, "MODELS", ["novo", "anterior"])
    monkeypatch.setattr(ai, "_model_i", 0)
    monkeypatch.setattr(ai, "_get_client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=msgs)))
    monkeypatch.setattr(ai, "status", lambda: {"available": True, "reason": ""})
    assert ai.interpret("oi", _project(), C.Ctx())[0] == "ok"
    ai.interpret("oi", _project(), C.Ctx())
    assert used == ["novo", "anterior", "anterior"]


def test_ai_schema_matches_ops():
    props = ai.OP_SCHEMA["properties"]
    assert set(props["op"]["enum"]) == set(C.OPS)
    assert set(ai.OP_SCHEMA["required"]) == set(props)
    assert all(k in ai.SYSTEM for k in ("cut_range", "captions", "slowmo", "joins", "whip", "dinamico"))


def test_ai_status_and_modes(monkeypatch, tmp_path):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "THAUSEM_AI"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "vazio"))
    monkeypatch.setattr(ai, "_sdk", lambda: SimpleNamespace())
    before = ai._store
    ai.configure(tmp_path / "claude.json")
    try:
        assert ai.status()["code"] == "credentials"           # sem conta: o entendedor local segue sozinho
        assert not ai.wants(parse("faz um negócio diferente"))
        monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
        st = ai.status()
        assert st["available"] and st["source"] == "env" and st["mode"] == "auto"
        assert not ai.wants(parse("mais contraste"))          # entendido por completo: na hora, sem Claude
        assert ai.wants(parse("deixa com um clima de final de campeonato"))
        # frase livre em que o editor só reconheceu uma palavra, e exceções: também vão para o Claude
        for t in ("faz parecer um documentário épico do meu comeback", "câmera lenta nos abates menos no último",
                  "zoom nos abates mas sem câmera lenta"):
            assert parse(t).ops and ai.wants(parse(t)), t
        for t in ("tá escuro", "deixa as emendas mais suaves", "a música tá abafando a voz"):
            assert not ai.wants(parse(t)), t
        assert ai.wants(parse("mais contraste e menos saturação e zoom nos abates e a música mais baixa"))
        ai.set_mode("always")
        assert ai.wants(parse("mais contraste")) and not ai.wants(parse("desfaz"))
        ai.set_mode("local")
        assert not ai.wants(parse("deixa com um clima de final de campeonato"))
        assert ai.wants(parse("mais contraste"), "always") and not ai.wants(parse("abacaxi"), "off")
        monkeypatch.setenv("THAUSEM_AI", "off")
        assert ai.status()["code"] == "off"
    finally:
        ai.configure(before)


def test_ai_key_is_checked_and_never_returned(monkeypatch, tmp_path):
    anthropic = pytest.importorskip("anthropic")
    import httpx
    good = "sk-ant-api03-" + "a" * 40

    class Models:
        def __init__(self, key):
            self.key = key

        def retrieve(self, _model):
            if self.key != good:
                req = httpx.Request("GET", "https://api.anthropic.com/v1/models/x")
                raise anthropic.AuthenticationError("invalid x-api-key", response=httpx.Response(401, request=req), body=None)
    monkeypatch.setattr(ai, "_new_client", lambda key=None: SimpleNamespace(models=Models(key)))
    before = ai._store
    ai.configure(tmp_path / "ws" / "claude.json")
    try:
        for bad in ("", "abc", "sk-ant-curta", "sk-ant-api03-" + "b" * 40):
            with pytest.raises(ai.KeyRejected):
                ai.set_key(bad)
        assert not (tmp_path / "ws" / "claude.json").exists()
        ai.set_key("  " + good + "\n")
        f = tmp_path / "ws" / "claude.json"
        assert json.loads(f.read_text())["api_key"] == good and (f.stat().st_mode & 0o077) == 0
        st = ai.status()
        assert st["available"] and st["source"] == "key" and good not in json.dumps(st)
        ai.forget_key()
        assert "api_key" not in json.loads(f.read_text())
    finally:
        ai.configure(before)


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
    "tá escuro", "tá estourado", "a cor tá apagada", "a voz tá baixa", "a música tá abafando a voz",
    "o som tá estourando", "o final ficou seco", "não dá pra ver o abate", "o meio tá arrastado",
    "demora pra começar", "tira as partes paradas", "tá muito corrido", "estilo trailer", "deixa mais dinâmico",
    "sem firula", "deixa profissional", "pra viralizar", "estilo retrô", "clima sombrio", "estilo meme",
    "emendas mais suaves", "os cortes estão muito bruscos", "emendas dinâmicas", "transição de chicote entre os clipes",
    "glitch entre os cortes", "transições mais lentas", "replay do melhor lance", "esconde o chat", "pixeliza meu nick",
    "esse clipe preto e branco", "clareia esse clipe", "espelha esse clipe", "o som desse clipe entra aos poucos",
    "começa o clipe aqui", "termina o clipe aqui", "salva uma versão",
]


@pytest.mark.parametrize("text", README_EXAMPLES)
def test_readme_examples_are_understood(text):
    r = parse(text)
    assert r.complete, (text, r)


def test_cut_points_are_not_vertical_cuts():
    assert "scope" not in first("whoosh nos cortes")
    assert first("whoosh nos cortes verticais")["scope"] == "shorts"
    assert first("refaz os cortes com 4 por plataforma")["value"] == 4


# --------------------------------------------------------------- sem IA: reclamações, ritmo, estilos, digitação

@pytest.mark.parametrize("text, expect", [
    # reclamação = o contrário do problema
    ("tá escuro", {"op": "color", "param": "brightness", "action": "inc"}),
    ("o vídeo ficou muito escuro", {"op": "color", "param": "brightness", "action": "inc", "value": 2.0}),
    ("menos escuro", {"op": "color", "param": "brightness", "action": "inc"}),
    ("deixa mais escuro", {"op": "color", "param": "brightness", "action": "dec"}),
    ("tá estourado", {"op": "color", "param": "brightness", "action": "dec"}),
    ("a cor tá apagada", {"op": "color", "param": "contrast", "action": "inc"}),
    ("tá saturado demais", {"op": "color", "param": "saturation", "action": "dec"}),
    ("a imagem tá amarelada", {"op": "color", "param": "temperature", "action": "dec"}),
    ("tá embaçado", {"op": "color", "param": "sharpen", "action": "inc"}),
    ("a voz tá baixa", {"op": "audio", "param": "voice_volume", "action": "inc"}),
    ("não dá pra ouvir o que eu falo", {"op": "audio", "param": "voice_volume", "action": "inc"}),
    ("a música tá alta", {"op": "audio", "param": "music_volume", "action": "dec"}),
    ("a música tá abafando a voz", {"op": "audio", "param": "music_volume", "action": "dec"}),
    ("o som tá baixo", {"op": "audio", "param": "loudness", "action": "inc"}),
    ("o som tá estourando", {"op": "audio", "param": "loudness", "action": "dec"}),
    ("os tiros tão muito altos", {"op": "audio", "param": "game_volume", "action": "dec"}),
    ("tem chiado", {"op": "audio", "param": "voice_enhance", "action": "inc"}),
    ("tá muito longo", {"op": "duration", "action": "dec"}),
    ("ficou curto demais", {"op": "duration", "action": "inc"}),
    ("o final ficou seco", {"op": "end_fade"}),
    ("não dá pra ver o abate", {"op": "slowmo", "where": "kills"}),
    ("a legenda tá atrasada", {"op": "captions", "action": "on"}),
    # ritmo
    ("o meio tá arrastado", {"op": "tighten", "param": "middle", "action": "inc"}),
    ("o começo tá lento", {"op": "tighten", "param": "start"}),
    ("demora pra começar", {"op": "tighten", "param": "start"}),
    ("o final tá parado", {"op": "tighten", "param": "end"}),
    ("tira as partes paradas", {"op": "tighten", "param": "all", "action": "inc"}),
    ("tá muito corrido", {"op": "tighten", "action": "dec"}),
    ("o tiktok tá arrastado", {"op": "tighten", "scope": "shorts", "platform": "tiktok"}),
    # estilos
    ("deixa com cara de trailer", {"op": "style", "param": "trailer"}),
    ("estilo épico", {"op": "style", "param": "trailer"}),
    ("deixa mais dinâmico", {"op": "style", "param": "dynamic"}),
    ("sem firula", {"op": "style", "param": "calm"}),
    ("deixa profissional", {"op": "style", "param": "pro"}),
    ("pra viralizar", {"op": "style", "param": "viral"}),
    ("estilo retrô", {"op": "style", "param": "retro"}),
    ("clima sombrio", {"op": "style", "param": "dark"}),
    ("estilo meme", {"op": "style", "param": "funny"}),
    # escrita informal e erros de digitação
    ("aumenta o contrate", {"op": "color", "param": "contrast", "action": "inc"}),
    ("legeda em portugues", {"op": "captions", "text": "pt"}),
    ("tira a musca", {"op": "audio", "param": "music_volume", "action": "off"}),
    ("transicao de flahs", {"op": "transition", "param": "flash"}),
    ("deixa mais claaaaro", {"op": "color", "param": "brightness", "action": "inc"}),
    ("vc pode por mt brilho pfv", {"op": "color", "param": "brightness", "action": "inc"}),
    ("trnasição de dissolver nos cortes verticias", {"op": "transition", "param": "dissolve", "scope": "shorts"}),
])
def test_parser_understands_without_ai(text, expect):
    r = parse(text, {"mode": "cs2"})
    assert r.complete, (text, r)
    got = r.ops[0]
    assert {k: got.get(k) for k in expect} == expect, (text, r.ops)


def test_complaints_do_not_hijack_commands():
    assert first("mais contraste") == {"op": "color", "param": "contrast", "action": "inc"}
    assert first("câmera lenta nos abates")["op"] == "slowmo"
    assert first("fundo desfocado")["op"] == "layout"           # "desfocado" aqui não é imagem borrada
    assert first("som mais limpo")["op"] == "audio"            # "limpo" aqui não é o estilo limpo
    assert first("deixa o reels com 25 segundos")["op"] == "duration"
    assert first("logo maior")["op"] == "logo"


def test_typo_fixes_are_reported():
    r = parse("aumenta o contrate")
    assert ("contrate", "contraste") in r.fixes
    assert parse("mais contraste").fixes == []
    from thausem.command_parser import normalize
    assert normalize("parte do meio")[0] == "parte do meio"     # palavra certa não é "corrigida"


def test_suggestions_for_unknown_text():
    from thausem.command_parser import EXAMPLES, suggest
    assert all(parse(e).complete for e in EXAMPLES), [e for e in EXAMPLES if not parse(e).complete]
    s = suggest("faz alguma coisa com os abates")
    assert len(s) == 3 and any("abates" in x for x in s)
    assert len(suggest("xyzzy")) == 3


def test_tighten_trims_around_kills_and_moves_texts():
    p = _project()
    p["texts"] = [{"id": "t", "text": "FIM", "start": 26.0, "end": 28.0}]
    out = run(p, "tira as partes paradas")
    assert not out.failed and "main" in out.changed
    tl = p["timeline"]
    b, c = tl[1], tl[2]
    assert b["start"] <= 25.0 - 1.0 + 1e-6 and b["end"] >= 25.0 + 0.7 - 1e-6   # o abate continua com respiro
    assert c["start"] <= 45.0 - 1.0 + 1e-6 and c["end"] >= 45.0 + 0.7 - 1e-6
    new_len = timeline_length(tl)
    assert new_len < 30 - 5
    assert p["texts"][0]["end"] <= new_len + 1e-6                 # o texto do fim andou junto
    assert "partes paradas" in " ".join(out.done)


def test_tighten_region_and_loosen():
    p = _project()
    run(p, "o meio tá arrastado")
    tl = p["timeline"]
    assert (tl[0]["start"], tl[0]["end"]) == (0, 10) and (tl[2]["start"], tl[2]["end"]) == (40, 50)
    assert tl[1]["end"] - tl[1]["start"] < 10
    before = timeline_length(p["timeline"])
    out = run(p, "tá muito corrido")
    assert not out.failed
    assert timeline_length(p["timeline"]) > before
    for a, b in zip(p["timeline"], p["timeline"][1:]):           # nunca repete imagem do clipe vizinho
        assert a["end"] <= b["start"] + 1e-6


def test_styles_apply_several_ops_in_one_step():
    p = _project()
    out = C.apply_ops(p, [{"op": "style", "param": "trailer"}], C.Ctx())
    assert out.done[0].startswith("Estilo trailer:")
    assert p["joins"]["style"] == "cinema" and any(c.get("transition") == "dissolve" for c in p["timeline"])
    assert p["export"]["fade_out_video"] > 0
    assert any(m["name"] == "riser" for m in p["sfx_marks"])
    p = _project()
    p["timeline"][1]["transition"] = "flash"
    out = C.apply_ops(p, [{"op": "style", "param": "calm"}], C.Ctx())
    assert not any(c.get("transition") for c in p["timeline"]) and not out.failed
    out = C.apply_ops(_project(), [{"op": "style", "param": "nada"}], C.Ctx())
    assert out.failed


# --------------------------------------------------------------- emendas, replay, esconder, clipe

def _two_plays() -> dict:
    p = _project()
    p["timeline"] = [make_clip(0, 5, group="a"), make_clip(5, 8, group="a", kills=1, fx_t=6.0, score=2.0),
                     make_clip(20, 26, group="b"), {**make_clip(0, 2), "media": "intro"}]
    p["library"] = [{"id": "intro", "name": "Intro", "kind": "video", "file": "i.mp4", "duration": 4, "width": 640,
                     "height": 360, "has_audio": True}]
    p["kills"] = [{"t": 6.0, "own": True, "strength": 1}]
    return p


def test_joins_command_smooths_real_cuts_only():
    p = _two_plays()
    out = run(p, "os cortes estão muito bruscos")
    assert not out.failed and p["joins"] == {"style": "suave", "audio": 0.35, "user": True}
    assert [c.get("transition") for c in p["timeline"]] == [None, None, "dissolve", "dissolve"]
    run(p, "transição de chicote entre os clipes")
    assert [c.get("transition") for c in p["timeline"]] == [None, None, "whip", "whip"]
    run(p, "transições mais lentas")
    assert p["timeline"][2]["transition_dur"] == pytest.approx(0.45)
    run(p, "corte seco em tudo")
    assert not any(c.get("transition") for c in p["timeline"])


def test_replay_goes_after_the_whole_play():
    p = _two_plays()
    p["texts"] = [{"id": "t", "text": "FIM", "start": 10, "end": 12}]
    before = timeline_length(p["timeline"])
    out = run(p, "replay do melhor lance")
    assert not out.failed
    r = p["timeline"][2]
    assert r["kind"] == "replay" and r["speed"] == 0.5 and r["start"] < 6.0 < r["end"]
    grew = timeline_length(p["timeline"]) - before
    assert grew == pytest.approx((r["end"] - r["start"]) / 0.5)
    t = {x["text"]: x for x in p["texts"]}
    assert t["FIM"]["start"] == pytest.approx(10 + grew, abs=0.01)          # os textos seguintes andam junto
    assert t["REPLAY"]["start"] >= 8


def test_hide_clip_look_trim_and_fade():
    p = _two_plays()
    out = run(p, "esconde o chat e pixeliza o minimapa")
    assert [(m["label"], m["kind"]) for m in p["masks"]] == [("chat", "blur"), ("minimap", "pixel")]
    assert "mask" in out.client
    run(p, "mostra o chat")
    assert [m["label"] for m in p["masks"]] == ["minimap"]
    ctx = C.Ctx(t=9.0)
    C.apply_ops(p, parse("esse clipe preto e branco e espelha esse clipe").ops, ctx)
    assert p["timeline"][2]["sat"] == 0.0 and p["timeline"][2]["flip"] == "h" and "sat" not in p["timeline"][0]
    C.apply_ops(p, parse("o som desse clipe entra aos poucos").ops, ctx)
    assert p["timeline"][2]["fade_in"] > 0 and "fade_out" not in p["timeline"][2]
    C.apply_ops(p, parse("começa o clipe aqui").ops, ctx)
    assert p["timeline"][2]["start"] == pytest.approx(21.0)
    C.apply_ops(p, parse("termina o clipe aqui").ops, C.Ctx(t=10.0))
    assert p["timeline"][2]["end"] == pytest.approx(23.0)


def test_media_clips_keep_their_own_time():
    p = _two_plays()
    run(p, "câmera lenta nos abates")
    run(p, "tá muito corrido")
    m = p["timeline"][-1]
    assert m["media"] == "intro" and (m["start"], m["end"], m["speed"]) == (0, 2, 1.0)


def test_narration_survives_removing_effects():
    p = _two_plays()
    p["sfx_marks"] = [{"id": "a", "name": "pop", "t": 1, "volume": 1}, {"id": "b", "media": "voz", "voice": True, "t": 2, "volume": 1}]
    run(p, "tira os efeitos sonoros")
    assert [m["id"] for m in p["sfx_marks"]] == ["b"]


def test_partly_understood_phrases_are_reported():
    p = parse("faz parecer um documentário épico do meu comeback")
    assert p.complete and "documentario" in p.loose and p.vague == ["faz parecer um documentário épico do meu comeback"]
    assert parse("câmera lenta nos abates menos no último").nuance == ["menos no ultimo"]
    vague = [e for e in README_EXAMPLES if parse(e if isinstance(e, str) else e[0]).vague]
    assert vague == []            # os exemplos do README são seguidos por inteiro
