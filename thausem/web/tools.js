"use strict";
/* ------------------------------------------------------------- seleção
 * Um tipo por vez (clipe, texto, som, imagem ou área escondida). Clipes podem
 * ser vários: Ctrl/Shift + clique. O painel da direita mostra o selecionado. */
const TEXT_STYLE_LABEL = { outline: "Contorno", box: "Caixa", shadow: "Sombra" };
const TEXT_ANIM_LABEL = { pop: "Pop (cresce)", fade: "Aparecer", slide: "Subir", none: "Sem animação" };
const TEXT_PRESETS = {
  title: { label: "Título", text: "TÍTULO", size: 0.11, y: [0.2, 0.4], style: "outline", anim: "pop", color: "#FFFFFF" },
  hype: { label: "Destaque", text: "QUE JOGADA!", size: 0.095, y: [0.5, 0.4], style: "outline", anim: "pop", color: "#FFE500" },
  lower: { label: "Rodapé", text: "Nome do jogador", size: 0.055, y: [0.86, 0.72], style: "box", anim: "slide", color: "#FFFFFF" },
  cta: { label: "Inscreva-se", text: "INSCREVA-SE", size: 0.075, y: [0.82, 0.68], style: "box", anim: "pop", color: "#FFFFFF", box_color: "#E5484D" },
};
const LOGO_POS_LABEL = { tl: "Canto superior esquerdo", tr: "Canto superior direito", bl: "Canto inferior esquerdo", br: "Canto inferior direito" };
const MASK_KIND_LABEL = { blur: "Desfoque", pixel: "Pixelado", black: "Tarja preta" };
const OV_ANIM_LABEL = { fade: "Aparecer", slide: "Subir", none: "Sem animação" };

function seqOwner() { return curShort() || P(); }
function seqTexts(create) { const o = seqOwner(); if (!o.texts && create) o.texts = []; return o.texts || []; }
function seqSfx(create) { const o = seqOwner(); if (!o.sfx_marks && create) o.sfx_marks = []; return o.sfx_marks || []; }
function seqOverlays(create) { const o = seqOwner(); if (!o.overlays && create) o.overlays = []; return o.overlays || []; }
function sfxLabel(k) { return ((S.sfx || {})[k] || {}).label || k; }
function sfxLead(k) { return num(((S.sfx || {})[k] || {}).lead, 0); }
function markLabel(m) { const l = m.media ? libItem(m.media) : null; return m.media ? (m.voice ? "Narração" : (l && l.name) || "Som") : sfxLabel(m.name); }
function ready() { return !!P() && P().status === "ready"; }
function inEditCursor() {
  if (S.playMode !== "edit" || S.free || !S.pi) { toast("Ponha o cursor dentro de um clipe, em “Vídeo editado”."); return false; }
  return true;
}

function clearSelection(render = true) {
  S.selKind = S.sel = S.selText = S.selSfx = S.selOv = S.selMask = null;
  S.multi = new Set();
  if (render) { renderInspector(); markRows(); drawTimeline(); requestDraw(); }
}
/* kind: clip | text | sfx | overlay | mask. `add`: acrescenta clipe à seleção. */
function select(kind, id, { add = false, range = false, render = true } = {}) {
  if (kind === "clip") {
    if (range && S.sel && S.selKind === "clip") {
      const list = curClips(), a = list.findIndex(c => c.id === S.sel), b = list.findIndex(c => c.id === id);
      for (let i = Math.min(a, b); i <= Math.max(a, b); i++) if (i >= 0) S.multi.add(list[i].id);
    } else if (add && S.selKind === "clip") {
      if (S.multi.has(id) && S.multi.size > 1) { S.multi.delete(id); if (S.sel === id) S.sel = [...S.multi][0]; id = S.sel; } else S.multi.add(id);
    } else S.multi = new Set([id]);
    S.sel = id;
    S.selText = S.selSfx = S.selOv = S.selMask = null;
  } else {
    S.sel = null; S.multi = new Set();
    S.selText = kind === "text" ? id : null;
    S.selSfx = kind === "sfx" ? id : null;
    S.selOv = kind === "overlay" ? id : null;
    S.selMask = kind === "mask" ? id : null;
  }
  S.selKind = id ? kind : null;
  if (render) { renderInspector(); markRows(); drawTimeline(); requestDraw(); }
}
/* Depois de desfazer, refazer ou de um comando, tira da seleção o que não existe mais. */
function fixSelection() {
  const has = (list, id) => (list || []).some(x => x.id === id);
  S.multi = new Set([...S.multi].filter(id => has(curClips(), id)));
  if (S.sel && !has(curClips(), S.sel)) S.sel = [...S.multi][0] || null;
  if (S.selText && !has(seqTexts(), S.selText)) S.selText = null;
  if (S.selSfx && !has(seqSfx(), S.selSfx)) S.selSfx = null;
  if (S.selOv && !has(seqOverlays(), S.selOv)) S.selOv = null;
  if (S.selMask && !has(P().masks, S.selMask)) S.selMask = null;
  if (!(S.sel || S.selText || S.selSfx || S.selOv || S.selMask)) S.selKind = null;
}
/* Clipes que uma ferramenta deve mudar: os marcados. */
const selClips = () => curClips().filter(c => S.multi.has(c.id));
/* O clipe do cursor (o selecionado, se o cursor estiver nele). */
function cursorClip() {
  if (S.playMode === "edit" && !S.free) { const it = curItem(); return it ? it.clip : null; }
  const t = curTime();
  return curClips().find(c => isGame(c) && c.enabled !== false && t >= c.start && t <= c.end) || null;
}

/* Textos, sons e imagens acompanham o clipe em que estão quando a edição muda. */
function anchorMarks() {
  const o = seqOwner(), before = buildSeq(curClips()), ids = new Set(curClips().map(c => c.id)), list = [], cuts = jointKeys(before);
  const srcAt = (it, t) => { const p = it.pieces.find(x => t < x.o1) || it.pieces[it.pieces.length - 1]; return p.start + (t - p.o0) * p.speed; };
  for (const m of [...(o.texts || []), ...(o.sfx_marks || []), ...(o.overlays || [])]) {
    const t = m.t !== undefined ? m.t : m.start, i = before.findIndex(it => t < it.o1 - 1e-6);
    if (i < 0) continue;
    const it = before[i];
    list.push({ m, i, id: it.clip.id, key: clipKey(it.clip), still: it.still, u: t - it.o0, src: srcAt(it, t),
      len: m.t !== undefined ? 0 : m.end - m.start });
  }
  return () => {
    const after = buildSeq(curClips()), total = seqTotal(after);
    smoothNew(after, cuts);
    const inside = (it, a) => !it.still && it.clip.start - 1e-3 <= a.src && a.src < it.clip.end + 1e-3;
    for (const a of list) {
      const own = after.find(it => it.clip.id === a.id);
      const hit = own && (a.still || inside(own, a)) ? own
        : after.find(it => !ids.has(it.clip.id) && clipKey(it.clip) === a.key && !a.still && inside(it, a)) || own;
      let t;
      if (hit) {
        const L = hit.o1 - hit.o0;
        t = hit.o0 + clamp(a.still || hit.still ? a.u : inside(hit, a) ? srcToOutInClip(hit.clip, clamp(a.src, hit.clip.start, hit.clip.end)) : a.src < hit.clip.start ? 0 : L, 0, L);
      } else {
        const next = before.slice(a.i + 1).map(b => after.find(it => it.clip.id === b.clip.id)).find(Boolean);
        t = next ? next.o0 : total;
      }
      t = +clamp(t, 0, Math.max(0, total - 0.05)).toFixed(3);
      if (a.m.t !== undefined) a.m.t = t;
      else { a.m.start = t; a.m.end = +(t + a.len).toFixed(3); }
    }
  };
}
/* Os cortes de verdade da sequência, pelos clipes e pelos pontos da gravação que se encontram. */
const jointOf = (a, b) => [`${a.id}>${b.id}`, `${clipKey(a)}@${(+a.end).toFixed(2)}>${clipKey(b)}@${(+b.start).toFixed(2)}`];
const jointKeys = items => new Set(items.flatMap((it, i) => i && !flows(items[i - 1], it) ? jointOf(items[i - 1].clip, it.clip) : []));
/* Um corte que nasceu agora (clipe apagado, aparado, colado) não fica seco: segue o estilo das emendas.
   Mesma regra de transitions.smooth_new. */
function smoothNew(items, before) {
  const st = S.joinStyles[curShort() ? "dinamico" : (P().joins || {}).style || S.joinDefault];
  if (!st) return;
  items.forEach((it, i) => {
    const a = items[i - 1], c = it.clip;
    if (!i || c.transition || flows(a, it) || jointOf(a.clip, c).some(k => before.has(k))) return;
    joinWith(a, it, st, 0, 0);
  });
}
/* Uma mudança nos clipes, com histórico e textos/sons acompanhando. */
function edit(fn) {
  const snap = snapshot(), follow = anchorMarks();
  if (fn() === false) return false;
  follow();
  pushHist(snap);
  changed();
  return true;
}

/* ------------------------------------------------------- edição de clipes */
const cleanT = c => { delete c.transition; delete c.transition_dur; delete c.tr_auto; return c; };
function newClip(start, end, extra = {}) {
  return { id: rid(), start: +start.toFixed(3), end: +end.toFixed(3), speed: 1, ramp: 0, zoom: 1, zoom_ease: 0.12,
    enabled: true, label: "", score: 0, kind: "highlight", group: rid(), kills: 0, ...extra };
}

/* Novo clipe da gravação original: entra depois do clipe do cursor da edição. */
function addClipAt(t) {
  const dur = srcDur();
  const s = clamp(t, 0, Math.max(0, dur - 0.5)), e = Math.min(dur, s + 3);
  const c = newClip(s, e, { label: "Novo clipe" });
  edit(() => {
    const list = curClips(), cur = curItem();
    let idx = S.playMode === "edit" && !S.free && cur ? list.indexOf(cur.clip) + 1 : list.findIndex(k => isGame(k) && k.start > s);
    if (idx < 0) idx = list.length;
    list.splice(idx, 0, c);
    select("clip", c.id, { render: false });
  });
  seekSrc(c.start);
}

/* Divide `c` no tempo `t` da origem; devolve [antes, depois] (ou null se cairia numa ponta). */
function halves(c, t, min = 0.1) {
  if (c.freeze || !(t > c.start + min && t < c.end - min)) return null;
  const a = { ...c, end: +t.toFixed(3) }, b = cleanT({ ...c, id: rid(), start: +t.toFixed(3) });
  if (c.fx_t != null) { if (c.fx_t < t) delete b.fx_t; else delete a.fx_t; }
  delete a.fade_out; delete b.fade_in;
  return [a, b];
}
function splitAtCursor() {
  const c = cursorClip(), t = curTime();
  if (!c) return toast("Ponha o cursor dentro de um clipe para dividir.");
  if (c.freeze) return toast("Quadro congelado não se divide: mude a duração dele no painel da direita.");
  const h = halves(c, t);
  if (!h) return toast("O cursor está na ponta do clipe: não há o que dividir.");
  edit(() => { curClips().splice(curClips().indexOf(c), 1, ...h); select("clip", h[1].id, { render: false }); });
}
/* Q / W: apaga do começo do clipe até o cursor, ou do cursor até o fim. */
function trimToCursor(side) {
  if (!inEditCursor()) return;
  const it = curItem(), c = it.clip, u = S.T - it.o0;
  if (c.freeze) {
    const hold = side === "start" ? freezeHold(c) - u : u;
    if (hold < 0.1) return toast("Ficaria curto demais.");
    edit(() => { c.hold = +hold.toFixed(2); });
  } else {
    const t = curTime();
    if (side === "start" ? c.end - t < 0.15 : t - c.start < 0.15) return toast("Ficaria curto demais: use Apagar para tirar o clipe.");
    if (Math.abs(t - (side === "start" ? c.start : c.end)) < 0.01) return toast(side === "start" ? "O clipe já começa no cursor." : "O clipe já termina no cursor.");
    edit(() => { if (side === "start") c.start = +t.toFixed(3); else c.end = +t.toFixed(3); if (c.fx_t != null) c.fx_t = clamp(c.fx_t, c.start, c.end); });
  }
  const now = seqItems().find(k => k.clip === c || k.clip.id === c.id);
  if (now) seekOut(side === "start" ? now.o0 : Math.max(now.o0, now.o1 - 0.05));
  select("clip", c.id);
}
function deleteClips(ids) {
  const list = curClips(), first = list.findIndex(c => ids.has(c.id));
  if (first < 0) return;
  edit(() => {
    const rest = list.filter(c => !ids.has(c.id));
    list.splice(0, list.length, ...rest);
    const next = rest[Math.min(first, rest.length - 1)];
    if (next) select("clip", next.id, { render: false }); else clearSelection(false);
  });
}
const deleteClip = id => deleteClips(new Set([id]));

function moveClip(id, dir) {
  const list = curClips(), i = list.findIndex(c => c.id === id), j = i + dir;
  if (i < 0 || j < 0 || j >= list.length) return;
  edit(() => { [list[i], list[j]] = [list[j], list[i]]; });
}
/* Leva os clipes `ids` (juntos) para a posição `to` da lista. */
function moveClipsTo(ids, to) {
  const list = curClips(), moved = list.filter(c => ids.has(c.id));
  const before = list.slice(0, to).filter(c => !ids.has(c.id)).length, rest = list.filter(c => !ids.has(c.id));
  const next = [...rest.slice(0, before), ...moved, ...rest.slice(before)];
  if (next.every((c, i) => c === list[i])) return false;
  return edit(() => { list.splice(0, list.length, ...next); });
}

function impactClip(id) {
  const list = curClips(), c = list.find(k => k.id === id);
  if (!c || c.freeze || isImageClip(c)) return toast("O impacto precisa de um clipe com movimento.");
  const lol = P().mode === "lol";
  const [speed, secs, zoom] = { cs2: [0.5, 0.9, 1.15], lol: [0.6, 1.2, 1.06] }[P().mode] || [0.5, 1.0, 1.1];
  const cur = cursorClip() === c ? curTime() : null;
  const t = c.fx_t != null ? c.fx_t : cur ?? (c.start + c.end) / 2;
  const s0 = Math.max(c.start, t - 0.25), s1 = Math.min(c.end, s0 + Math.max(0.4, secs));
  const fx = { speed, ramp: lol ? 0.25 : 0.2, zoom, zoom_ease: lol ? 0.18 : 0.12 };
  edit(() => {
    if (c.end - c.start > secs + 0.8) {
      const parts = [];
      if (s0 - c.start >= 0.1) parts.push({ ...c, end: +s0.toFixed(3), speed: 1, ramp: 0, zoom: 1 });
      const mid = { ...c, id: rid(), start: +s0.toFixed(3), end: +s1.toFixed(3), ...fx, fx_t: +t.toFixed(3) };
      if (parts.length) cleanT(mid);
      parts.push(mid);
      if (c.end - s1 >= 0.1) parts.push(cleanT({ ...c, id: rid(), start: +s1.toFixed(3), speed: 1, ramp: 0, zoom: 1 }));
      parts.forEach(pt => { if (pt.fx_t !== undefined && !(pt.start <= pt.fx_t && pt.fx_t <= pt.end)) delete pt.fx_t; });
      list.splice(list.indexOf(c), 1, ...parts);
      select("clip", mid.id, { render: false });
    } else Object.assign(c, fx, { fx_t: +clamp(t, c.start, c.end).toFixed(3) });
  });
  toast("Impacto aplicado: câmera lenta com rampa e zoom no lance.");
}
/* Repete o lance em câmera lenta logo depois dele (mesma regra do comando "replay"). */
function replayAtCursor() {
  if (!inEditCursor()) return;
  const it = curItem(), c = it.clip;
  if (c.freeze || it.image) return toast("Ponha o cursor em cima do lance que quer repetir.");
  const t = curTime(), list = curClips(), a = Math.max(0, t - 1.1), b = Math.min(clipLimit(c), t + 0.7);
  if (b - a < 0.4) return toast("Trecho curto demais para um replay.");
  let last = list.indexOf(c);
  while (last + 1 < list.length && isGame(list[last]) && isGame(list[last + 1]) && Math.abs(list[last].end - list[last + 1].start) < 0.02) last++;
  const r = newClip(a, b, { speed: 0.5, zoom: 1.12, zoom_ease: 0.3, label: "Replay", kind: "replay", fx_t: +t.toFixed(3),
    transition: "whip", transition_dur: TR_DEF.whip, ...(c.media ? { media: c.media } : {}) });
  edit(() => {
    list.splice(last + 1, 0, r);
    const nx = list[last + 2];
    if (nx && !nx.transition) { nx.transition = "whip"; nx.transition_dur = TR_DEF.whip; }
    select("clip", r.id, { render: false });
  });
  const at = seqItems().find(k => k.clip === r), v = !!curShort();
  if (at) {
    seqTexts(true).push({ id: rid(), text: "REPLAY", start: +(at.o0 + 0.15).toFixed(2), end: +(at.o1 - 0.1).toFixed(2), x: v ? 0.5 : 0.14,
      y: v ? 0.3 : 0.1, size: 0.06, color: "#FFE500", box_color: "#000000", style: "box", anim: "fade" });
    changed();
    seekOut(at.o0);
  }
  toast("Replay criado depois do lance, em câmera lenta.");
}

function clearFx(ids) {
  edit(() => {
    for (const c of curClips()) if (ids.has(c.id)) {
      Object.assign(c, { speed: 1, ramp: 0, zoom: 1 });
      for (const k of ["bright", "contrast", "sat", "flip", "fade_in", "fade_out", "volume", "mute"]) delete c[k];
    }
  });
}

function dupClips(ids) {
  edit(() => {
    const list = curClips(), src = list.filter(c => ids.has(c.id)), copies = src.map(c => ({ ...c, id: rid() }));
    list.splice(list.indexOf(src[src.length - 1]) + 1, 0, ...copies);
    S.selKind = "clip"; S.multi = new Set(copies.map(c => c.id)); S.sel = copies[0].id;
  });
}
function toggleClips() {
  const cs = selClips();
  if (!cs.length) return;
  const on = cs.every(c => c.enabled === false);
  edit(() => { for (const c of cs) c.enabled = on; });
}

function sortClips() {
  edit(() => { const l = curClips(); l.sort((a, b) => (a.media || b.media ? 0 : a.start - b.start)); });
  toast("Clipes na ordem em que aconteceram no jogo.");
}

/* Copiar, recortar e colar clipes (também entre o vídeo principal e os verticais) e só os efeitos. */
const FX_KEYS = ["speed", "ramp", "zoom", "zoom_ease", "zoom_x", "zoom_y", "bright", "contrast", "sat", "flip", "volume", "mute", "fade_in", "fade_out"];
function copyClips(cut = false) {
  const cs = selClips();
  if (!cs.length) return toast("Selecione um clipe para copiar.");
  S.clip = JSON.parse(JSON.stringify(cs));
  if (cut) deleteClips(new Set(S.multi));
  toast(`${cs.length} clipe${cs.length > 1 ? "s" : ""} ${cut ? "recortado" : "copiado"}${cs.length > 1 ? "s" : ""}. Ctrl+V cola depois do clipe do cursor.`);
}
function pasteClips() {
  if (!S.clip) return toast("Nada copiado ainda (Ctrl+C num clipe).");
  const list = curClips(), cur = cursorClip(), copies = S.clip.map(c => ({ ...c, id: rid() })).filter(c => !c.media || libItem(c.media));
  if (!copies.length) return toast("A mídia copiada não existe neste projeto.");
  edit(() => {
    list.splice(cur ? list.indexOf(cur) + 1 : list.length, 0, ...copies);
    S.selKind = "clip"; S.sel = copies[0].id; S.multi = new Set(copies.map(c => c.id));
  });
  const it = seqItems().find(k => k.clip.id === copies[0].id);
  if (it) seekOut(it.o0);
}
function copyFx() {
  const c = selClip();
  if (!c) return toast("Selecione um clipe para copiar os efeitos.");
  S.fxClip = Object.fromEntries(FX_KEYS.filter(k => c[k] !== undefined).map(k => [k, c[k]]));
  toast("Efeitos copiados (velocidade, zoom, cor e som). Selecione outros clipes e use Colar efeitos.");
  renderInspector();
}
function pasteFx() {
  const cs = selClips().filter(c => !c.freeze);
  if (!S.fxClip) return toast("Copie os efeitos de um clipe primeiro.");
  if (!cs.length) return toast("Selecione os clipes que vão receber os efeitos.");
  edit(() => {
    for (const c of cs) {
      for (const k of FX_KEYS) if (!["speed", "ramp", "zoom", "zoom_ease"].includes(k)) delete c[k];
      Object.assign(c, S.fxClip);
      if (isImageClip(c)) Object.assign(c, { speed: 1, ramp: 0 });
    }
  });
  toast(`Efeitos aplicados em ${cs.length} clipe(s).`);
}

function addMarker() {
  if (!ready()) return;
  const t0 = mainTime();
  if (t0 === null) return toast("Marcadores ficam na gravação: ponha o cursor num clipe do jogo.");
  const t = +t0.toFixed(2), ms = P().markers || (P().markers = []);
  if (ms.some(m => Math.abs(m - t) < 0.3)) return toast("Já existe um marcador aqui.");
  checkpoint();
  ms.push(t);
  ms.sort((a, b) => a - b);
  changed();
  toast(`Marcador em ${fmt(t)}. A próxima pré-edição sempre inclui os momentos marcados.`);
}

function newShortFromClip() {
  const p = P();
  const c = (S.seq === "main" ? selClip() : null) || (S.seq === "main" ? cursorClip() : null);
  if (!c || c.media) return toast("Selecione um clipe do jogo no vídeo principal.");
  checkpoint();
  const m = modeInfo();
  const sh = {
    id: rid(), platform: "tiktok", name: c.label || "Novo corte", label: c.label || "",
    clips: [cleanT({ ...c, id: rid(), enabled: true })], layout: m.vertical_layout || "crop", crop_x: 0.5, crop_zoom: 1,
    split_ratio: 0.38, hook_text: (c.label || "").toUpperCase().slice(0, 40), hook_seconds: 2.5, captions: [],
    captions_enabled: true, callouts: !!m.callouts, hud: !!m.short_hud, loudness: num(p.audio.short_loudness, -14),
    cover_t: +(c.fx_t ?? (c.start + c.end) / 2).toFixed(2), enabled: true,
  };
  p.shorts.push(sh);
  selectSeq(sh.id, false);
  switchTab("shorts");
  changed();
  toast("Corte vertical criado. O tempo embaixo da prévia fica verde quando está na faixa da plataforma.");
}

/* ------------------------------------------------------- transições */
function setTransition(c, kind, dur) {
  cleanT(c);
  if (kind && kind !== "cut" && TR_DEF[kind]) { c.transition = kind; c.transition_dur = +num(dur, TR_DEF[kind]).toFixed(2); }
}
/* Clipes que começam num corte de verdade (não numa divisão sem corte). */
function joints() {
  const items = seqItems();
  return items.filter((it, i) => i > 0 && !flows(items[i - 1], it));
}
/* Aplica no clipe selecionado (a transição fica na entrada dele) ou em todos os cortes. */
function pickTransition(kind, all = false) {
  const items = seqItems();
  let list;
  if (all) list = joints().map(it => it.clip);
  else {
    list = selClips();
    if (!list.length && curItem()) {                 // sem seleção: o corte mais perto do cursor
      const it = curItem(), i = S.pi.i, nx = items[i + 1];
      list = [nx && (it.o1 - S.T < S.T - it.o0 || i === 0) ? nx.clip : it.clip];
    }
  }
  if (!list.length) return toast("Selecione o clipe que vai receber a transição.");
  edit(() => { for (const c of list) setTransition(c, kind, c.transition === kind ? c.transition_dur : undefined); });
  if (all) return toast(`${TR_LABEL[kind]} em ${list.length} corte(s).`);
  select("clip", list[0].id);
  const it = seqItems().find(k => k.clip.id === list[0].id);
  if (it) playJoin(it);
}
/* Toca só a emenda, para conferir. */
function playJoin(it) {
  seekOut(Math.max(0, it.o0 - 0.8));
  play();
  const stop = it.o0 + (it.tin ? it.tin.d : 0) + 0.9, id = it.clip.id;
  clearInterval(S.joinTimer);
  S.joinTimer = setInterval(() => { if (!S.playing) clearInterval(S.joinTimer); else if (S.T >= stop || !curClips().some(c => c.id === id)) { clearInterval(S.joinTimer); pause(); } }, 60);
}
/* A transição do estilo para o corte entre dois itens. Mesma regra de transitions.apply_joins. */
function joinWith(a, it, st, near, far) {
  const c = it.clip, p = a.clip, src = k => !k.freeze && !k.media;
  let kind, d, used = "";
  if (p.kind === "teaser" && c.kind !== "teaser" && (st === S.joinStyles.suave || st === S.joinStyles.dinamico)) [kind, d] = ["flash", 0.3];
  else if (c.group && c.group === p.group) [kind, d] = st.inside;
  else if (src(p) && src(c) && Math.abs(c.start - p.end) < S.joinFar) { [kind, d] = st.near[near % st.near.length]; used = "near"; }
  else { [kind, d] = st.far[far % st.far.length]; used = "far"; }
  setTransition(c, kind, Math.min(d, Math.max(0.05, 0.4 * (it.o1 - it.o0))));
  if (c.transition) c.tr_auto = true;
  return used;
}
function applyJoinStyle(style, onlyAuto = false) {
  const st = S.joinStyles[style], items = seqItems();
  if (!st) return;
  edit(() => {
    let near = 0, far = 0;
    P().joins = { ...(P().joins || {}), style, audio: st.audio, user: true };
    items.forEach((it, i) => {
      if (!i) return;
      const a = items[i - 1], c = it.clip;
      if (onlyAuto && c.transition && !c.tr_auto) return;
      if (flows(a, it)) return void cleanT(c);
      const used = joinWith(a, it, st, near, far);
      if (used === "near") near++; else if (used === "far") far++;
    });
  });
  toast(`Emendas no estilo ${st.label}. O som se mistura em cada corte.`);
}

/* ------------------------------------------------- textos, sons e congelar */
function addText(key = "title") {
  if (!ready() || !inEditCursor()) return;
  const pr = TEXT_PRESETS[key] || TEXT_PRESETS.title, vert = !!curShort(), total = seqTotal();
  const start = clamp(S.T, 0, Math.max(0, total - 0.5));
  const t = { id: rid(), text: pr.text, start: +start.toFixed(2), end: +Math.min(total, start + 2.5).toFixed(2), x: 0.5,
    y: pr.y[vert ? 1 : 0], size: pr.size, color: pr.color, box_color: pr.box_color || "#000000", style: pr.style, anim: pr.anim };
  checkpoint();
  seqTexts(true).push(t);
  select("text", t.id, { render: false });
  changed();
  setTimeout(() => { const el = $(`#inspector textarea[data-id="${t.id}"]`); if (el) { el.focus(); el.select(); } }, 30);
}
function addSfx(name) {
  if (!ready() || !inEditCursor()) return;
  const m = { id: rid(), name, t: +S.T.toFixed(2), volume: 1 };
  checkpoint();
  seqSfx(true).push(m);
  seqSfx().sort((a, b) => a.t - b.t);
  select("sfx", m.id, { render: false });
  changed();
  playSfx(m);
  toast(`${sfxLabel(name)} em ${fmt(m.t)}. Arraste na faixa de sons para ajustar.`);
}
function freezeAtCursor() {
  if (!ready() || !inEditCursor()) return;
  const it = curItem();
  const c = it.clip;
  if (c.freeze || it.image) return toast(c.freeze ? "O cursor já está num quadro congelado." : "Imagem já fica parada: mude a duração dela.");
  const t = clamp(curTime(), c.start, Math.max(c.start, c.end - 0.05)), list = curClips(), idx = list.indexOf(c);
  const f = newClip(t, t + 0.05, { freeze: true, hold: 1.5, zoom: 1.15, zoom_ease: 0, label: "Congelado", kind: "freeze",
    zoom_x: num(c.zoom_x, 0.5), zoom_y: num(c.zoom_y, 0.5), group: c.group, ...(c.media ? { media: c.media } : {}) });
  edit(() => {
    const h = halves(c, t);
    if (h) list.splice(idx, 1, h[0], f, h[1]);
    else if (t - c.start < 0.1) list.splice(idx, 0, f);
    else list.splice(idx + 1, 0, f);
    select("clip", f.id, { render: false });
  });
  toast("Quadro congelado por 1,5 s com zoom leve. Ajuste no painel da direita.");
}

/* Apaga o que estiver selecionado, seja o que for. */
function delSelected() {
  const o = seqOwner(), rm = (key, id) => { checkpoint(); o[key] = (o[key] || []).filter(x => x.id !== id); clearSelection(false); changed(); };
  if (S.selKind === "sfx") rm("sfx_marks", S.selSfx);
  else if (S.selKind === "text") rm("texts", S.selText);
  else if (S.selKind === "overlay") rm("overlays", S.selOv);
  else if (S.selKind === "mask") { checkpoint(); P().masks = P().masks.filter(m => m.id !== S.selMask); clearSelection(false); changed(); }
  else if (S.multi.size) deleteClips(new Set(S.multi));
  else toast("Selecione um clipe, texto, som ou imagem para apagar.");
}

/* --------------------------------------------------- biblioteca de mídia */
async function uploadLibrary(file, voice = false) {
  const p = P(), fd = new FormData();
  fd.append("file", file, file.name);
  S.libBusy = (S.libBusy || 0) + 1;
  renderMedia();
  try {
    const r = await api("POST", `/api/projects/${p.id}/library?voice=${voice ? 1 : 0}`, fd);
    if (r.item) return addLibItem(p, r.item);
    return await new Promise(resolve => watchJob(r.job, j => resolve(j.status === "done" && j.result ? addLibItem(p, j.result.item) : null)));
  } catch (e) { toast(e.message, true, 8000); return null; }
  finally { S.libBusy--; if (P() === p) renderMedia(); }
}
function addLibItem(p, item) {
  if (!(p.library || (p.library = [])).some(m => m.id === item.id)) p.library.push(item);
  if (P() === p) { if (item.kind === "image") libImage(item.id); else if (item.thumb) libThumb(item.id); renderMedia(); }
  return item;
}
/* where: start | end | cursor. Vídeo entra inteiro; imagem fica 3 s. */
function insertMedia(id, where) {
  const m = libItem(id);
  if (!m || !ready()) return;
  const c = newClip(0, m.kind === "image" ? 3 : m.duration, { media: id, label: m.name, kind: "media" }), list = curClips();
  edit(() => {
    if (where === "start") list.unshift(c);
    else if (where === "end") list.push(c);
    else {
      const it = S.playMode === "edit" && !S.free ? curItem() : null;
      if (!it) list.push(c);
      else {
        const i = list.indexOf(it.clip), h = it.still ? null : halves(it.clip, curTime(), 0.3);
        if (h) list.splice(i, 1, h[0], c, h[1]);
        else list.splice(S.T - it.o0 < (it.o1 - it.o0) / 2 ? i : i + 1, 0, c);
      }
    }
    const st = joinsCfg().style;                        // entra com a emenda do estilo do vídeo
    if (st !== "seco") {
      const i = list.indexOf(c), nx = list[i + 1];
      if (i > 0) { setTransition(c, st === "cinema" ? "black" : "dissolve", 0.5); c.tr_auto = true; }
      if (nx && !nx.transition) { setTransition(nx, st === "cinema" ? "black" : "dissolve", 0.5); nx.tr_auto = true; }
    }
    select("clip", c.id, { render: false });
  });
  const at = seqItems().find(k => k.clip === c);
  if (at) seekOut(at.o0 + Math.min(0.6, (at.o1 - at.o0) / 2));
}
function overlayMedia(id) {
  const m = libItem(id);
  if (!m || !ready() || !inEditCursor()) return;
  const total = seqTotal(), st = clamp(S.T, 0, Math.max(0, total - 0.5)), vert = !!curShort();
  const o = { id: rid(), media: id, start: +st.toFixed(2), end: +Math.min(total, st + 3).toFixed(2), x: 0.5, y: vert ? 0.35 : 0.4,
    w: vert ? 0.5 : 0.3, opacity: 1, anim: "fade" };
  checkpoint();
  seqOverlays(true).push(o);
  select("overlay", o.id, { render: false });
  changed();
  seekOut(st + Math.min(0.4, (o.end - o.start) / 2));
  toast("Imagem por cima do vídeo. Arraste na prévia para posicionar; o canto azul muda o tamanho.");
}
function soundMedia(id, t = null, voice = false) {
  const m = libItem(id);
  if (!m || !ready() || (t === null && !inEditCursor())) return;
  const mk = { id: rid(), media: id, t: +(t ?? S.T).toFixed(2), volume: 1, ...(voice || m.voice ? { voice: true } : {}) };
  checkpoint();
  seqSfx(true).push(mk);
  seqSfx().sort((a, b) => a.t - b.t);
  select("sfx", mk.id, { render: false });
  changed();
}
async function deleteMedia(id) {
  const p = P(), m = libItem(id);
  const uses = [p, ...(p.shorts || [])].reduce((n, o) => n + [...(o.timeline || o.clips || []), ...(o.overlays || []), ...(o.sfx_marks || [])].filter(x => x.media === id).length, 0);
  if (!confirm(`Apagar “${m.name}”?` + (uses ? ` Ela aparece ${uses} vez(es) na edição e sai de lá também.` : ""))) return;
  try {
    await flushSave();
    const r = await api("DELETE", `/api/projects/${p.id}/library/${id}`);
    const q = await api("GET", `/api/projects/${p.id}`);
    takeProject(q);
    p.library = r.library;
    S.hist = []; S.fut = [];                             // o histórico ainda citaria a mídia apagada
    changed({ save: false });
  } catch (e) { toast(e.message, true); }
}
/* Copia para a tela o projeto que o servidor devolveu. */
function takeProject(q) {
  const p = P();
  for (const k of [...EDIT_KEYS, ...DERIVED_KEYS, "library", "edit_version", "command_log"]) if (k in q) p[k] = q[k];
  if (!q.brief_result) delete p.brief_result;
  p.subtitles_edited = !!q.subtitles_edited;
  for (const s of p.shorts || []) s.captions_edited = !!s.captions_edited;
  S.derived = null;
  S.publish = null;
  if (S.seq !== "main" && !curShort()) S.seq = "main";
  S.seqCache = null;
  fixSelection();
  resetAutoForm();
  updateColorFilter();
  loadLogo();
  updateSeqPicker();
  resizeScreen();
}

/* Narração: grava o microfone enquanto a prévia toca e põe na faixa de sons. */
async function toggleNarration() {
  if (S.rec) { S.rec.stop(); return; }
  if (!ready() || !inEditCursor()) return;
  if (!navigator.mediaDevices || !window.MediaRecorder) {
    return toast("Este navegador só libera o microfone em endereço seguro (https ou 127.0.0.1).", true, 7000);
  }
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
  catch (e) { return toast(e.name === "NotAllowedError" ? "O navegador bloqueou o microfone. Libere no cadeado ao lado do endereço." : `Não consegui usar o microfone: ${e.message}`, true, 8000); }
  const type = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg"].find(t => MediaRecorder.isTypeSupported(t)) || "";
  const mr = new MediaRecorder(stream, type ? { mimeType: type } : undefined), chunks = [], at = S.T, seq = S.seq, p = P(), was = S.muted;
  mr.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
  S.rec = { t0: Date.now(), stop: () => { if (mr.state !== "inactive") mr.stop(); } };
  mr.onstop = async () => {
    stream.getTracks().forEach(t => t.stop());
    S.rec = null;
    S.muted = was;
    pause();
    renderRec();
    const blob = new Blob(chunks, { type: mr.mimeType });
    if (blob.size < 800 || P() !== p) return;
    const ext = mr.mimeType.includes("mp4") ? "m4a" : mr.mimeType.includes("ogg") ? "ogg" : "webm";
    toast("Preparando a narração…", false, 15000);
    const item = await uploadLibrary(new File([blob], `narracao.${ext}`, { type: mr.mimeType }), true);
    if (!item || P() !== p) return;
    if (S.seq !== seq) selectSeq(seq);
    soundMedia(item.id, at, true);
    seekOut(at);
    toast(`Narração de ${fmt(item.duration)} colocada em ${fmt(at)}. O jogo abaixa sozinho enquanto você fala.`);
  };
  S.muted = true;                                         // para o som da prévia não entrar no microfone
  mr.start(500);
  play();
  renderRec();
}
function renderRec() {
  const b = $('#tools [data-tool="mic"]');
  clearInterval(S.recTimer);
  b.classList.toggle("rec", !!S.rec);
  const show = () => { b.innerHTML = S.rec ? `<i class="recdot"></i><span>${fmt((Date.now() - S.rec.t0) / 1000, 0)} · Parar</span>` : ico("mic"); };
  show();
  if (S.rec) S.recTimer = setInterval(show, 500);
  if (S.tab === "media") renderMedia();
}

/* ------------------------------------------------------ esconder área */
function addMask(area) {
  if (!ready()) return;
  if (!area) {                                            // desenha na prévia
    pause();
    S.drawMask = {};
    $("#screen").style.cursor = "crosshair";
    toast("Arraste na prévia em volta do que você quer esconder.");
    return;
  }
  const a = S.hideAreas[area], b = a.boxes[P().mode] || a.boxes.free;
  checkpoint();
  const m = { id: rid(), x: b[0], y: b[1], w: b[2], h: b[3], kind: "blur", enabled: true, label: area };
  P().masks = [...(P().masks || []).filter(k => k.label !== area), m];
  select("mask", m.id, { render: false });
  changed();
}
const maskName = (m, i) => (m.label && S.hideAreas[m.label] && m.label !== "area" ? S.hideAreas[m.label].label.replace(/^./, x => x.toUpperCase()) : `Área ${i + 1}`);

/* ------------------------------------------------------------- versões */
async function openVersions() {
  const p = P();
  if (!ready()) return;
  await flushSave();
  try { S.versions = await api("GET", `/api/projects/${p.id}/versions`); } catch (e) { return toast(e.message, true); }
  drawVersions();
}
function drawVersions() {
  const when = t => new Date(t * 1000).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  const rows = (S.versions || []).map(v => `<div class="ver-row"><div><b>${esc(v.name)}</b><span class="muted small">${when(v.at ?? v.created ?? 0)}${v.auto ? " · automática" : ""}${v.duration ? ` · ${fmt(v.duration, 0)}` : ""}</span></div>
    <button class="btn small" data-ver="${v.id}">Voltar a esta</button><button class="x" data-verdel="${v.id}" title="Apagar esta versão" aria-label="Apagar esta versão">✕</button></div>`).join("");
  openModal("Versões da edição", `<p class="hint">Guarde como está agora antes de testar outra ideia. O editor também guarda sozinho antes de refazer a pré-edição.</p>
    <form class="row gap" id="verForm"><input type="text" id="verName" maxlength="80" placeholder="Nome (ex.: versão curta)" style="flex:1"><button class="btn primary">Salvar versão atual</button></form>
    <div class="ver-list">${rows || '<p class="hint">Nenhuma versão guardada ainda.</p>'}</div>`, card => {
    $("#verForm", card).addEventListener("submit", async e => {
      e.preventDefault();
      try { S.versions = await api("POST", `/api/projects/${P().id}/versions`, { name: $("#verName", card).value.trim() }); drawVersions(); toast("Versão guardada."); } catch (err) { toast(err.message, true); }
    });
    card.querySelector(".ver-list").addEventListener("click", async e => {
      const go = e.target.closest("[data-ver]"), del = e.target.closest("[data-verdel]");
      try {
        if (del) { S.versions = await api("DELETE", `/api/projects/${P().id}/versions/${del.dataset.verdel}`); drawVersions(); }
        if (go) {
          const before = snapshot(), q = await api("POST", `/api/projects/${P().id}/versions/${go.dataset.ver}/restore`);
          pause();
          pushHist(before);
          takeProject(q);
          closeModal();
          changed({ save: false });
          toast("Versão recuperada. Ctrl+Z volta para como estava.");
        }
      } catch (err) { toast(err.message, true); }
    });
  });
}

/* ---------------------------------------------------- janela, menu e ajuda */
function openModal(title, html, bind) {
  const card = $("#modalCard");
  card.innerHTML = `<div class="modal-head"><h2>${esc(title)}</h2><button class="x" data-close title="Fechar (Esc)" aria-label="Fechar">✕</button></div><div class="modal-body">${html}</div>`;
  $("#modal").classList.remove("hidden");
  if (bind) bind($(".modal-body", card));
  const f = $("input, button:not([data-close]), select", card);
  if (f) f.focus();
}
function closeModal() { $("#modal").classList.add("hidden"); $("#modalCard").innerHTML = ""; }

/* itens: [rótulo, função, atalho] ou null para separar. */
function openMenu(x, y, items) {
  const el = $("#ctxMenu");
  el.innerHTML = items.map((it, i) => (it ? `<button role="menuitem" data-i="${i}"><span>${esc(it[0])}</span>${it[2] ? `<kbd>${esc(it[2])}</kbd>` : ""}</button>` : "<hr>")).join("");
  el.classList.remove("hidden");
  el.style.left = `${Math.min(x, innerWidth - el.offsetWidth - 8)}px`;
  el.style.top = `${Math.min(y, innerHeight - el.offsetHeight - 8)}px`;
  el.onclick = e => { const b = e.target.closest("[data-i]"); if (b) { hideMenu(); items[+b.dataset.i][1](); } };
}
function hideMenu() { $("#ctxMenu").classList.add("hidden"); }

const SHORTCUTS = [
  ["Tocar", [["Espaço", "Tocar ou pausar"], ["← →", "Um quadro (com Shift, 1 segundo)"], ["J / L", "Clipe anterior / próximo"], ["Home / End", "Começo / fim"], ["C", "Segurar: ver sem a correção de cor"], ["E", "Quadro exato do vídeo final"]]],
  ["Cortar", [["S", "Dividir no cursor"], ["Q / W", "Cortar do início até o cursor / do cursor até o fim"], ["Delete", "Apagar o selecionado"], ["D", "Ligar ou desligar o clipe"], ["Ctrl + clique", "Selecionar vários clipes (Shift: um intervalo)"], ["Ctrl+A", "Selecionar todos"]]],
  ["Copiar", [["Ctrl+C / X / V", "Copiar, recortar e colar clipes"], ["Ctrl+Shift+C / V", "Copiar e colar só os efeitos"], ["Ctrl+Z / Shift+Z", "Desfazer / refazer"]]],
  ["Colocar", [["T", "Texto"], ["F", "Congelar o quadro"], ["R", "Replay do lance"], ["M", "Marcador"], ["/", "Escrever um comando"]]],
  ["Linha do tempo", [["Roda do mouse", "Zoom (Shift: rolar)"], ["Shift+Z", "Ver o vídeo inteiro"], ["N", "Ligar ou desligar o ímã"], ["Botão direito", "Menu do clipe ou da emenda"]]],
];
function openHelp() {
  openModal("Atalhos do teclado", `<div class="keys">${SHORTCUTS.map(([t, l]) => `<section><h4>${t}</h4>${l.map(([k, d]) => `<div><kbd>${esc(k)}</kbd><span>${esc(d)}</span></div>`).join("")}</section>`).join("")}</div>`);
}
