"use strict";
/* --------------------------------------------------- ligações de campos
 * data-bind="raiz.chave" liga um campo ao projeto. A raiz diz de qual objeto. */
const isField = el => el && el.matches && el.matches("input[data-bind], select[data-bind], textarea[data-bind], input[data-cap], input[data-mcap]");
const TIME_KEYS = ["start", "end", "speed", "ramp", "hold", "enabled"];      // mudam a duração do clipe

function bindObj(root, el) {
  const p = P(), id = el.dataset.id, find = list => (list || []).find(x => x.id === id);
  switch (root) {
    case "color": return p.color || (p.color = { ...S.neutral });
    case "audio": return p.audio || (p.audio = {});
    case "export": return p.export || (p.export = {});
    case "joins": return p.joins || (p.joins = { style: joinsCfg().style });
    case "clip": return find(curClips());
    case "text": return find(seqTexts());
    case "sfx": return find(seqSfx());
    case "overlay": return find(seqOverlays());
    case "mask": return find(p.masks);
    case "logo": return p.logo || null;
    case "short": return (p.shorts || []).find(s => s.id === el.dataset.sid);
    case "track": return ((p.audio || {}).tracks || [])[+el.dataset.idx];
    case "fc": {
      const sh = (p.shorts || []).find(s => s.id === el.dataset.sid);
      if (!sh) return null;
      return sh.facecam || (sh.facecam = { x: 0, y: 0, w: 0.25, h: 0.25 });
    }
    default: return null;
  }
}

function readVal(el) {
  if (el.type === "checkbox") return el.checked;
  const t = el.dataset.t || (el.type === "range" || el.type === "number" ? "num" : "str");
  if (t === "num") { const v = parseFloat(String(el.value).replace(",", ".")); return Number.isFinite(v) ? v : undefined; }
  if (t === "time") { const v = parseTime(el.value); return Number.isFinite(v) ? v : undefined; }
  if (t === "nullstr") return el.value || null;
  return el.value;
}

/* Começo de uma mudança num campo: guarda como estava (para o Ctrl+Z e para os
 * textos e sons acompanharem o clipe). */
function beginEdit() { S.pre = snapshot(); S.preFollow = anchorMarks(); }

function applyBind(el, commit) {
  const [root, key] = el.dataset.bind.split(".");
  let v = readVal(el);
  if (v === undefined) return;
  if (typeof v === "number" && el.min && el.max && el.type !== "range") {
    const c = clamp(v, +el.min, +el.max);
    if (commit && c !== v) el.value = c;
    v = c;
  }
  // Mantém o par (controle deslizante + número) igual.
  for (const o of $$(`[data-bind="${el.dataset.bind}"]`, el.closest(".panel") || document)) {
    if (o === el || o.dataset.id !== el.dataset.id || o.dataset.sid !== el.dataset.sid || o.dataset.idx !== el.dataset.idx) continue;
    if (o.type === "checkbox") o.checked = !!v; else o.value = typeof v === "number" ? +v.toFixed(3) : v ?? "";
  }
  const objs = root === "clips" ? selClips() : [bindObj(root, el)].filter(Boolean);
  if (!objs.length) return;
  for (const o of objs) { o[key] = v; if (root === "clips" || root === "clip") cleanClip(o, key); }
  afterBind(root === "clips" ? "clip" : root, key, objs[0], el, commit);
  if (commit) commitField(el);
}

/* Deixa o clipe dentro dos limites depois de um campo mudar. */
function cleanClip(c, key) {
  if (key === "zoom" && +c.zoom > 1.001 && c.zoom_ease == null) c.zoom_ease = 0.12;
  if (key === "transition") setTransition(c, c.transition);
  if (key === "transition_dur") delete c.tr_auto;
  if (key === "flip" && !c.flip) delete c.flip;
  if (key !== "start" && key !== "end") return;
  const lim = clipLimit(c);
  if (c.freeze) { c.start = clamp(+c.start, 0, Math.max(0, lim - FREEZE_SPAN)); c.end = +(c.start + FREEZE_SPAN).toFixed(3); return; }
  if (isImageClip(c)) { c.start = 0; c.end = clamp(+c.end, 0.2, IMAGE_MAX); return; }
  c.start = clamp(+c.start, 0, lim); c.end = clamp(+c.end, 0, lim);
  if (c.end - c.start < 0.1) { if (key === "start") c.start = Math.max(0, c.end - 0.1); else c.end = Math.min(lim, c.start + 0.1); }
  if (c.fx_t != null) c.fx_t = clamp(c.fx_t, c.start, c.end);
}

function afterBind(root, key, obj, el, commit) {
  if (root === "color") { updateColorFilter(); return; }
  if (root === "text" || root === "overlay" || root === "sfx") {
    const total = seqTotal();
    if (key === "start" || key === "end") {
      obj.start = clamp(+obj.start, 0, total);
      obj.end = clamp(+obj.end, 0, total);
      if (obj.end - obj.start < 0.2) { if (key === "start") obj.start = Math.max(0, obj.end - 0.2); else obj.end = Math.min(total, obj.start + 0.2); }
      if (commit) seekOut(obj.start + Math.min(0.3, (obj.end - obj.start) / 2));
    }
    if (key === "t") { obj.t = clamp(+obj.t, 0, total); if (commit) seqSfx().sort((a, b) => a.t - b.t); }
    if (root === "sfx" && key === "name" && commit) playSfx(obj);
    if (commit) { renderTab(); if (key !== "text" && el.type !== "range") renderInspector(); }
    drawTimeline();
    requestDraw();
    return;
  }
  if (root === "mask") {
    if (key === "x" || key === "w") obj.w = Math.min(obj.w, +(1 - obj.x).toFixed(4));
    if (key === "y" || key === "h") obj.h = Math.min(obj.h, +(1 - obj.y).toFixed(4));
    if ((key === "start" || key === "end") && obj.end - obj.start < 0.1) obj.end = obj.start + 0.1;
    if (commit) { renderTab(); if (el.type !== "range") renderInspector(); }
    requestDraw();
    return;
  }
  if (root === "logo") { requestDraw(); return; }
  if (root === "joins") { obj.user = true; S.seqCache = null; seqItems(); if (commit) { drawTimeline(); requestDraw(); } return; }
  if (root === "clip") {
    S.seqCache = null;
    if (key === "label" && !commit) { drawTimeline(); return; }
    if (commit && TIME_KEYS.includes(key) && S.preFollow) S.preFollow();
    updateSummary();
    drawTimeline();
    updateOutLen();
    syncPosition();
    if (commit) {
      if (S.tab === "clips" || S.tab === "trans") renderTab();
      // Redesenha o painel quando o campo muda o que ele mostra (menos se a pessoa ainda arrasta).
      if (["transition", "mute", "enabled", "start", "end", "flip", "label"].includes(key) || el.type !== "range") renderInspector();
    } else for (const m of $$(`[data-meta="${obj.id}"]`)) m.innerHTML = clipMeta(obj, curClips().indexOf(obj));
    if (["zoom", "bright", "contrast", "sat"].includes(key)) requestDraw();
    return;
  }
  if (root === "short" || root === "fc") {
    if (commit && root === "short" && ["platform", "enabled", "name"].includes(key)) { updateSeqPicker(); renderTab(); }
    if (obj.id === S.seq || root === "fc") { updateOutLen(); if (key === "platform") drawTimeline(); }
    requestDraw();
    return;
  }
  if (root === "export") {
    if (key === "resolution" || key === "fit") resizeScreen();
    if (key === "burn_captions") requestDraw();
    if (key === "slowmo_audio" && S.playing) applyPiece();
    return;
  }
  if (root === "audio" && (key === "music_volume" || key === "music_offset") && S.playing) syncMusic();
  if (root === "track") drawTimeline();
}

function commitField(el) {
  if (S.pre && S.pre.e !== snapshot().e) pushHist(S.pre);
  S.pre = S.preFollow = null;
  if (el && document.activeElement === el) beginEdit();
  saveSoon();
}

/* --------------------------------------------------------- ações (clique) */
const byId = (list, id) => (list || []).find(x => x.id === id);
/* O texto, som ou imagem que está no painel, e "usar o ponto do cursor" nele. */
function markToCursor(id, side) {
  const m = byId([...seqTexts(), ...seqSfx(), ...seqOverlays()], id), k = byId(P().masks, id);
  if (k) {
    const t = mainTime();
    if (t === null) return toast("Ponha o cursor num clipe da gravação.");
    checkpoint();
    if (side === "in") { k.start = +t.toFixed(2); if (k.end <= k.start + 0.1) k.end = +(k.start + 2).toFixed(2); } else k.end = +Math.max(k.start + 0.1, t).toFixed(2);
    return changed();
  }
  if (!m || !inEditCursor()) return;
  checkpoint();
  if (m.t !== undefined) { m.t = +S.T.toFixed(2); seqSfx().sort((a, b) => a.t - b.t); }
  else if (side === "in") { const len = m.end - m.start; m.start = +S.T.toFixed(2); if (m.end <= m.start + 0.2) m.end = +Math.min(seqTotal(), m.start + len).toFixed(2); }
  else m.end = +Math.max(m.start + 0.2, S.T).toFixed(2);
  changed();
}

async function onAction(act, el, ev) {
  const p = P(), { cid, sid, id, v } = el.dataset;
  switch (act) {
    // Geral
    case "goTab": switchTab(v); break;
    case "help": openHelp(); break;
    case "unselect": clearSelection(); break;
    case "delSel": delSelected(); break;
    // Automático
    case "autoMode": {
      const m = modeInfo(v);
      S.auto = { mode: v, format: m.formats[0].key, duration: fmt(m.formats[0].ideal_s, 0) };
      renderAuto();
      break;
    }
    case "briefRedo": S.auto.duration = $("#autoDur").value; rerunAuto(false, $("#briefEdit").value); break;
    // Clipes
    case "addClip": addClipAt(mainTime() ?? 0); break;
    case "sort": sortClips(); break;
    case "del": deleteClip(cid); break;
    case "toShort": if (cid && S.sel !== cid) select("clip", cid, { render: false }); newShortFromClip(); break;
    case "clipSpeed": edit(() => { byId(curClips(), id).speed = +v; }); break;
    case "clipsSpeed": edit(() => { for (const c of selClips()) if (!c.freeze && !isImageClip(c)) c.speed = +v; }); break;
    case "clipIn": case "clipOut": {
      const c = byId(curClips(), id);
      if (c.freeze || S.playMode === "source" || S.free) {
        const t = c.media ? null : curTime();
        if (t === null) return toast("Ponha o cursor dentro deste clipe.");
        edit(() => { c[act === "clipIn" ? "start" : "end"] = +t.toFixed(3); cleanClip(c, act === "clipIn" ? "start" : "end"); });
      } else if (cursorClip() === c) trimToCursor(act === "clipIn" ? "start" : "end");
      else toast("Ponha o cursor dentro deste clipe (ou use a Gravação inteira para esticar).");
      break;
    }
    case "pickZoom": S.pickZoom = cid; $("#screen").style.cursor = "crosshair"; { const it = seqItems().find(k => k.clip.id === cid); if (it && !(S.T >= it.o0 && S.T < it.o1)) seekOut((it.o0 + it.o1) / 2); } toast("Clique na prévia no ponto que o zoom deve aproximar."); break;
    case "impact": impactClip(cid); break;
    case "replay": replayAtCursor(); break;
    case "copyFx": copyFx(); break;
    case "pasteFx": pasteFx(); break;
    case "clearfx": clearFx(new Set(S.multi)); break;
    case "dup": dupClips(new Set(S.multi)); break;
    case "toggleClip": toggleClips(); break;
    case "goMarker": ev.preventDefault(); seekSrc(+el.dataset.t); break;
    case "delMarker": checkpoint(); p.markers.splice(+el.dataset.i, 1); changed(); break;
    // Transições
    case "joinStyle": applyJoinStyle(v, !$("#trHand").checked); break;
    case "pickTr": pickJoint(v); break;
    case "trAll": { const it = focusJoint(); if (it) { const k = it.tin ? it.tin.kind : "cut", d = it.clip.transition_dur; edit(() => { for (const j of joints()) setTransition(j.clip, k, d); }); toast(`${TR_LABEL[k]} em ${joints().length} corte(s).`); } break; }
    case "jointGo": { const js = joints(), i = js.indexOf(focusJoint()), it = js[clamp(i + +v, 0, js.length - 1)]; if (it) { select("clip", it.clip.id); seekOut(it.o0); } break; }
    case "jointPlay": { const it = focusJoint(); if (it) playJoin(it); break; }
    // Texto, sons e imagens
    case "addText": addText(el.dataset.k); break;
    case "selText": { const t = byId(seqTexts(), id); if (t && !ev.target.closest("button")) { select("text", id); seekOut(t.start + Math.min(0.4, (t.end - t.start) / 2)); } break; }
    case "delText": checkpoint(); seqOwner().texts = seqTexts().filter(t => t.id !== id); fixSelection(); changed(); break;
    case "dupText": {
      const t = byId(seqTexts(), id), total = seqTotal();
      if (!t) break;
      checkpoint();
      const d = { ...t, id: rid(), start: +Math.min(total - 0.2, t.end).toFixed(2), end: +Math.min(total, t.end + (t.end - t.start)).toFixed(2) };
      seqTexts().push(d);
      select("text", d.id, { render: false });
      changed();
      seekOut(d.start);
      break;
    }
    case "markIn": markToCursor(id, "in"); break;
    case "markOut": markToCursor(id, "out"); break;
    case "textPos": { const t = byId(seqTexts(), id); if (t) { checkpoint(); t.y = +v; t.x = 0.5; changed(); } break; }
    case "delLogo":
      try { await api("DELETE", `/api/projects/${p.id}/logo`); p.logo = null; loadLogo(); renderText(); } catch (e) { toast(e.message, true); }
      break;
    case "addSfx": addSfx(v); break;
    case "sfxHear": playSfx({ name: v, volume: 1 }); break;
    case "sfxPlay": { const m = byId(seqSfx(), id); if (m) playSfx(m); break; }
    case "sfxGo": { const m = byId(seqSfx(), id); if (m && !ev.target.closest("button")) { select("sfx", id); seekOut(Math.max(0, m.t - 0.6)); } break; }
    case "delSfx": checkpoint(); seqOwner().sfx_marks = seqSfx().filter(m => m.id !== id); fixSelection(); changed(); break;
    case "ovFull": { const o = byId(seqOverlays(), id); if (o) { checkpoint(); o.start = 0; o.end = +seqTotal().toFixed(2); changed(); } break; }
    // Mídia
    case "narrate": toggleNarration(); break;
    case "libAdd": insertMedia(id, v); break;
    case "libOver": overlayMedia(id); break;
    case "libSound": soundMedia(id); break;
    case "libDel": deleteMedia(id); break;
    // Esconder
    case "maskAdd": { const has = (p.masks || []).find(m => m.label === v); if (has) select("mask", has.id); else addMask(v); break; }
    case "maskDraw": addMask(null); break;
    case "selMask": if (!ev.target.closest("button, input")) select("mask", id); break;
    case "maskDel": checkpoint(); p.masks = p.masks.filter(m => m.id !== id); fixSelection(); changed(); break;
    case "maskKind": { const m = byId(p.masks, id); if (m) { checkpoint(); m.kind = v; changed(); } break; }
    // Cor e música
    case "cpreset": colorPreset(el.dataset.k); break;
    case "delLut":
      try { await api("DELETE", `/api/projects/${p.id}/lut`); p.lut = null; p.color.lut = false; renderColor(); toast("LUT removida."); } catch (e) { toast(e.message, true); }
      break;
    case "delMusic":
      try { await api("DELETE", `/api/projects/${p.id}/music`); p.music = null; loadMusic(); renderAudio(); resizeTimeline(); } catch (e) { toast(e.message, true); }
      break;
    case "beat": {
      await flushSave();
      try {
        const before = snapshot(), r = await api("POST", `/api/projects/${p.id}/beatsync`, { target: S.seq });
        const q = await api("GET", `/api/projects/${p.id}`);
        pushHist(before);
        takeProject(q);
        changed({ save: false });
        toast(r.changed ? `${r.changed} corte(s) movidos para cair na batida.` : "Os cortes já estavam na batida (ou não havia corte perto de uma batida).");
      } catch (e) { toast(e.message, true); }
      break;
    }
    // Verticais
    case "seqMain": selectSeq("main"); break;
    case "regenShorts": rerunAuto(true); break;
    case "selShort": if (!ev.target.matches("input") && S.seq !== sid) selectSeq(sid); break;
    case "layout": {
      const s = byId(p.shorts, sid);
      if (!s) break;
      checkpoint();
      s.layout = v;
      if (s.layout === "split" && !(s.facecam && s.facecam.w > 0.02)) s.facecam = { x: 0, y: 0, w: 0.25, h: 0.25 };
      renderShorts(); requestDraw(); saveSoon();
      break;
    }
    case "fcPreset": {
      const s = byId(p.shorts, sid), w = 0.25, h = 0.25, m = 0.01;
      if (!s) break;
      checkpoint();
      s.facecam = { tl: { x: m, y: m, w, h }, tr: { x: 1 - w - m, y: m, w, h }, bl: { x: m, y: 1 - h - m, w, h }, br: { x: 1 - w - m, y: 1 - h - m, w, h } }[v];
      renderShorts(); requestDraw(); saveSoon();
      break;
    }
    case "coverHere": {
      const s = byId(p.shorts, sid), t = mainTime();
      if (!s) break;
      if (t === null) return toast("A capa sai da gravação: ponha o cursor num clipe do jogo.");
      checkpoint();
      s.cover_t = +t.toFixed(2);
      renderShorts(); saveSoon();
      toast(`Capa em ${fmt(s.cover_t)}. Gere as capas na aba Publicar.`);
      break;
    }
    case "dupShort": {
      const s = byId(p.shorts, sid);
      if (!s) break;
      checkpoint();
      const d = JSON.parse(JSON.stringify(s));
      d.id = rid();
      d.name = `${s.name} (cópia)`;
      d.clips.forEach(c => { c.id = rid(); });
      p.shorts.splice(p.shorts.indexOf(s) + 1, 0, d);
      selectSeq(d.id, false);
      changed();
      toast("Corte duplicado. Troque a plataforma para usar em outro app.");
      break;
    }
    case "delShort": {
      const s = byId(p.shorts, sid);
      if (!s) break;
      checkpoint();
      p.shorts.splice(p.shorts.indexOf(s), 1);
      if (S.seq === sid) selectSeq("main", false);
      changed();
      toast("Corte apagado. Ctrl+Z traz de volta.");
      break;
    }
    case "exportOne": startRender([sid]); break;
    // Legendas
    case "genCaps": {
      const targets = [];
      if ($("#capShorts").checked) targets.push("shorts");
      if ($("#capMain").checked) targets.push("main");
      if (!targets.length) return toast("Marque onde gerar as legendas, em Idioma e qualidade.", true);
      const hand = (targets.includes("main") && p.subtitles_edited) || (targets.includes("shorts") && (p.shorts || []).some(s => s.captions_edited));
      if (hand && !confirm("Você corrigiu legendas à mão. Gerar de novo substitui essas correções. Continuar?")) return;
      if (targets.includes("main")) p.subtitles_edited = false;
      if (targets.includes("shorts")) for (const s of p.shorts || []) s.captions_edited = false;
      await startJob(`/api/projects/${p.id}/captions`, { targets, language: $("#capLang").value, model: $("#capModel").value, force: true }, "Legendas");
      break;
    }
    case "capReauto":
      checkpoint();
      if (sid) { const s = byId(p.shorts, sid); if (s) s.captions_edited = false; } else p.subtitles_edited = false;
      changed();
      toast("Legenda de volta ao automático: ela vai acompanhar as edições.");
      break;
    // Publicar e exportar
    case "loadPublish":
      await flushSave();
      try { S.publish = await api("GET", `/api/projects/${p.id}/publish`); renderPublish(); } catch (e) { toast(e.message, true); }
      break;
    case "genThumbs": await startJob(`/api/projects/${p.id}/thumbnails`, {}, "Thumbnails"); break;
    case "thumbHere": {
      const t = mainTime();
      if (t === null) return toast("A thumbnail sai da gravação: ponha o cursor num clipe do jogo.");
      await flushSave();
      el.disabled = true;
      try {
        await api("POST", `/api/projects/${p.id}/thumbnails/custom`, { t, text: $("#thumbText").value, vertical: S.seq !== "main" });
        await refreshFromServer("thumbnails");
      } catch (e) { toast(e.message, true); }
      el.disabled = false;
      break;
    }
    case "exportSel": startRender([...S.expSel].filter(t => t === "main" || p.shorts.some(s => s.id === t))); break;
    case "exportAll": startRender(["main", ...p.shorts.filter(s => s.enabled !== false).map(s => s.id)]); break;
    case "cancelJob":
      try { await api("POST", `/api/jobs/${el.dataset.jid}/cancel`); toast("Cancelando…"); } catch (e) { toast(e.message, true); }
      break;
    case "delOut":
      ev.preventDefault();
      if (!confirm("Apagar este arquivo exportado?")) break;
      try { await api("DELETE", `/api/projects/${p.id}/outputs/${enc(el.dataset.name)}`); p.outputs = p.outputs.filter(o => o.name !== el.dataset.name); renderExport(); } catch (e) { toast(e.message, true); }
      break;
    default: break;
  }
}
/* Transição escolhida na grade: vale para os clipes marcados ou para a emenda em foco. */
function pickJoint(kind) {
  const it = focusJoint();
  if (S.multi.size > 1) return pickTransition(kind);
  if (!it) return;
  if (S.sel !== it.clip.id || S.selKind !== "clip") select("clip", it.clip.id, { render: false });
  pickTransition(kind);
}

async function uploadAsset(kind, file) {
  const p = P(), fd = new FormData();
  fd.append("file", file);
  toast({ music: "Enviando a música e procurando a batida…", lut: "Enviando a LUT…", logo: "Enviando o logo…" }[kind], false, 20000);
  try {
    const r = await api("POST", `/api/projects/${p.id}/${kind}`, fd);
    if (kind === "music") {
      p.music = r.music;
      p.audio = { ...p.audio, ...r.audio };
      S.musicVer++;
      loadMusic();
      renderAudio();
      resizeTimeline();
      toast(`Música pronta: ${Math.round(r.music.bpm || 0)} BPM. Início ajustado para o drop cair no melhor lance.`);
    } else if (kind === "logo") {
      p.logo = r.logo;
      loadLogo();
      renderText();
      toast("Logo aplicado. Ajuste em Texto → Logo.");
    } else {
      p.lut = r.lut;
      p.color = { ...p.color, ...r.color };
      renderColor();
      toast("LUT aplicada. Confira com Quadro exato (E).");
    }
  } catch (e) { toast(e.message, true, 8000); }
}

/* ------------------------------------------------------------- eventos */
function bindAll() {
  bindCommandBar();
  initPool();
  // Login
  $("#loginForm").addEventListener("submit", async e => {
    e.preventDefault();
    try {
      await api("POST", "/api/login", { password: $("#loginPass").value });
      $("#loginPass").value = "";
      boot();
    } catch (err) { toast(err.message, true); }
  });
  $("#btnLogout").addEventListener("click", async () => {
    await flushSave().catch(() => {});
    await api("POST", "/api/logout").catch(() => {});
    location.hash = "";
    location.reload();
  });

  // Home
  $("#modeCards").addEventListener("click", e => {
    const c = e.target.closest(".mode-card");
    if (!c) return;
    S.newMode = c.dataset.k;
    S.newFmt = null;
    S.briefPrev = {};
    renderHomeCards();
    if ($("#briefInput").value.trim()) previewBrief();
  });
  $("#fmtCards").addEventListener("click", e => {
    const c = e.target.closest(".fmt-card");
    if (!c) return;
    S.newFmt = c.dataset.k;
    const f = S.modes[S.newMode].formats.find(x => x.key === S.newFmt);
    if (f) $("#newTarget").value = fmt(f.ideal_s, 0);
    if (S.briefPrev) delete S.briefPrev.duration;
    renderHomeCards();
    if ($("#briefInput").value.trim()) previewBrief();
  });
  $("#briefInput").addEventListener("input", scheduleBrief);
  $("#briefInput").addEventListener("keydown", e => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); createProject(); }
  });
  for (const id of ["#briefChips", "#briefOut"]) {
    $(id).addEventListener("click", e => {
      const b = e.target.closest("[data-brief]");
      if (b) addBriefText(b.dataset.brief);
    });
  }
  for (const id of ["#newTarget", "#newShorts", "#newTiktok60", "#newCaps"]) {
    $(id).addEventListener("change", () => {
      const k = Object.keys(BRIEF_FIELDS).find(x => BRIEF_FIELDS[x][0] === id);
      if (S.briefPrev && k) delete S.briefPrev[k];      // mudou à mão: vale o que a pessoa escolheu
      const box = $(id).closest("label");
      if (box) box.classList.remove("from-brief");
    });
  }
  $("#fileInput").addEventListener("change", e => {
    const f = e.target.files[0];
    S.file = f || null;
    $("#fileName").textContent = f ? `${f.name} · ${mb(f.size)}` : "";
  });
  const drop = $("#drop");
  ["dragenter", "dragover"].forEach(t => drop.addEventListener(t, () => drop.classList.add("over")));
  ["dragleave", "drop"].forEach(t => drop.addEventListener(t, () => drop.classList.remove("over")));
  $("#btnCreate").addEventListener("click", createProject);
  $("#btnUpCancel").addEventListener("click", cancelUpload);
  $("#recentList").addEventListener("click", async e => {
    const del = e.target.closest("[data-del]");
    if (del) {
      e.stopPropagation();
      if (!confirm("Apagar este projeto e todos os arquivos dele?")) return;
      try { await api("DELETE", `/api/projects/${del.dataset.del}`); loadRecent(); } catch (err) { toast(err.message, true); }
      return;
    }
    const it = e.target.closest(".recent-item");
    if (it) openProject(it.dataset.id);
  });
  $("#busy").addEventListener("click", async e => {
    const b = e.target.closest("[data-busy]");
    if (!b || !P()) return;
    if (b.dataset.busy === "home") return showHome();
    try { await api("POST", `/api/projects/${P().id}/reanalyze`); waitAnalysis(P().id); } catch (err) { toast(err.message, true); }
  });

  // Barra superior
  $("#projName").addEventListener("change", e => {
    if (!P()) return;
    P().name = e.target.value.trim() || P().name;
    e.target.value = P().name;
    saveSoon(100);
  });
  $("#btnUndo").addEventListener("click", undo);
  $("#btnRedo").addEventListener("click", redo);
  $("#btnHome").addEventListener("click", showHome);
  $("#btnHelp").addEventListener("click", openHelp);
  $("#btnVersions").addEventListener("click", openVersions);
  $("#btnExport").addEventListener("click", () => switchTab("export"));

  // Transporte
  $("#btnPlay").addEventListener("click", togglePlay);
  $("#btnPrev").addEventListener("click", () => jumpClip(-1));
  $("#btnNext").addEventListener("click", () => jumpClip(1));
  $("#btnExact").addEventListener("click", () => ($("#exact").classList.contains("hidden") ? exactFrame() : hideExact()));
  $("#exact").addEventListener("click", hideExact);
  $("#btnSafe").addEventListener("click", () => { S.safe = !S.safe; $("#btnSafe").classList.toggle("on", S.safe); requestDraw(); });
  const cmp = on => { S.compare = on; $("#btnCompare").classList.toggle("on", on); requestDraw(); };
  $("#btnCompare").addEventListener("pointerdown", () => cmp(true));
  ["pointerup", "pointerleave", "pointercancel"].forEach(t => $("#btnCompare").addEventListener(t, () => S.compare && cmp(false)));
  $("#playMode").addEventListener("click", e => { const b = e.target.closest("button"); if (b) setPlayMode(b.dataset.v); });
  try { S.vol = clamp(num(localStorage.getItem("thausem.vol"), 1), 0, 1); } catch { /* sem armazenamento */ }
  const showVol = () => {
    $("#volume").value = S.vol;
    $("#btnMute").innerHTML = ico(S.muted || S.vol === 0 ? "mute" : "vol");
    if (S.playing) { const it = curItem(); if (it) mixVolumes(it, S.T - it.o0); else video().volume = S.muted ? 0 : S.vol; syncMusic(); }
  };
  $("#volume").addEventListener("input", () => { S.vol = +$("#volume").value; S.muted = false; try { localStorage.setItem("thausem.vol", S.vol); } catch { /* sem armazenamento */ } showVol(); });
  $("#btnMute").addEventListener("click", () => { S.muted = !S.muted; showVol(); });
  showVol();
  $("#seqSel").addEventListener("change", e => { selectSeq(e.target.value); e.target.blur(); });

  // Ferramentas à esquerda e o painel do selecionado à direita
  $("#tabs").addEventListener("click", e => { const b = e.target.closest("button"); if (b) switchTab(b.dataset.tab); });
  for (const panel of [$("#side"), $("#inspector")]) bindPanel(panel);
  $("#side").addEventListener("pointerover", e => hoverTile(e.target.closest(".tr-tile") ? $("canvas", e.target.closest(".tr-tile")) : null));
  $("#side").addEventListener("pointerleave", () => hoverTile(null));

  // Arquivos soltos em qualquer lugar do editor vão para a biblioteca de mídia
  const hasFiles = e => ready() && !$("#editor").classList.contains("hidden") && [...(e.dataTransfer ? e.dataTransfer.types : [])].includes("Files");
  $("#editor").addEventListener("dragover", e => { if (hasFiles(e)) { e.preventDefault(); $("#editor").classList.add("dropping"); } });
  $("#editor").addEventListener("dragleave", e => { if (!e.relatedTarget || !$("#editor").contains(e.relatedTarget)) $("#editor").classList.remove("dropping"); });
  $("#editor").addEventListener("drop", e => {
    $("#editor").classList.remove("dropping");
    if (!hasFiles(e)) return;
    e.preventDefault();
    importFiles(e.dataTransfer.files);
  });

  // Linha do tempo
  bindTimeline();
  bindSeqTl();
  bindTlView();
  bindScreen();
  $("#snapBtn").addEventListener("click", toggleSnap);
  $("#tools").addEventListener("click", e => {
    const b = e.target.closest("[data-tool]");
    if (!b || !ready()) return;
    const cur = () => (S.multi.size ? null : cursorClip());
    const run = {
      split: splitAtCursor, trimStart: () => trimToCursor("start"), trimEnd: () => trimToCursor("end"), del: delSelected,
      dup: () => { const c = cur(); if (c) select("clip", c.id, { render: false }); if (S.multi.size) dupClips(new Set(S.multi)); else toast("Selecione um clipe para duplicar."); },
      freeze: freezeAtCursor, replay: replayAtCursor, text: () => addText("title"), mic: toggleNarration,
      impact: () => { const c = selClip() || cursorClip(); if (c) impactClip(c.id); else toast("Ponha o cursor no lance."); },
    }[b.dataset.tool];
    run();
    b.blur();
  });
  $("#sfxQuick").addEventListener("change", e => { const v = e.target.value; e.target.value = ""; e.target.blur(); if (v && ready()) addSfx(v); });

  // Menu e janela
  document.addEventListener("pointerdown", e => { if (!e.target.closest("#ctxMenu")) hideMenu(); });
  $("#modal").addEventListener("click", e => { if (e.target === $("#modal") || e.target.closest("[data-close]")) closeModal(); });

  bindKeys(cmp);
  window.addEventListener("popstate", route);
  const ro = new ResizeObserver(() => { resizeScreen(); resizeTimeline(); });
  ro.observe($("#viewer"));
  ro.observe($("#tlBody"));
}
function toggleSnap() { S.snap = !S.snap; $("#snapBtn").classList.toggle("on", S.snap); toast(S.snap ? "Ímã ligado." : "Ímã desligado."); }
async function importFiles(files) {
  const list = [...files];
  if (!list.length || !ready()) return;
  switchTab("media");
  for (const f of list) await uploadLibrary(f);
}

/* Campos, ações, cópias e reordenação dos dois painéis. */
function bindPanel(panel) {
  panel.addEventListener("focusin", e => { if (isField(e.target)) beginEdit(); });
  panel.addEventListener("pointerdown", e => { if (isField(e.target) && document.activeElement !== e.target) beginEdit(); });
  panel.addEventListener("input", e => {
    const el = e.target;
    if (el.id === "briefEdit") { S.briefDraft = el.value; return; }
    if (el.id === "autoDur") { S.auto.duration = el.value; return; }
    if (el.dataset.bind && el.dataset.t !== "time" && el.type !== "checkbox" && el.tagName !== "SELECT") applyBind(el, false);
  });
  panel.addEventListener("toggle", e => { if (e.target.dataset && e.target.dataset.fold) S.folds[e.target.dataset.fold] = e.target.open; }, true);
  panel.addEventListener("change", e => {
    const el = e.target, act = el.dataset.act;
    if (act === "musicFile" || act === "lutFile" || act === "logoFile") {
      const f = el.files[0];
      if (f) uploadAsset({ musicFile: "music", lutFile: "lut", logoFile: "logo" }[act], f);
      el.value = "";
      return;
    }
    if (act === "libFile") { importFiles(el.files).catch(x => toast(x.message, true)); return; }
    if (el.id === "autoFmt") {
      const f = modeInfo(S.auto.mode).formats.find(x => x.key === el.value);
      S.auto.format = f.key;
      S.auto.duration = fmt(f.ideal_s, 0);
      renderAuto();
      return;
    }
    if (el.id === "trHand") { S.trHand = el.checked; return; }
    if (act === "clipsTr") { if (el.value) { const k = el.value; edit(() => { for (const c of selClips()) setTransition(c, k); }); } return; }
    if (act === "maskAll") {
      const m = byId(P().masks, el.dataset.id), it = curItem(), t = mainTime() ?? 0;
      if (!m) return;
      checkpoint();
      if (el.checked) { delete m.start; delete m.end; }
      else { const c = it && isGame(it.clip) ? it.clip : null; m.start = +(c ? c.start : t).toFixed(2); m.end = +(c ? c.end : t + 5).toFixed(2); }
      changed();
      return;
    }
    if (el.dataset.exp) { if (el.checked) S.expSel.add(el.dataset.exp); else S.expSel.delete(el.dataset.exp); return; }
    if (el.dataset.cap !== undefined) {
      const s = byId(P().shorts, el.dataset.sid), c = s && s.captions[+el.dataset.cap];
      if (c) { retimeCaption(c, el.value.trim()); s.captions_edited = true; commitField(el); requestDraw(); updateCapStates(); }
      return;
    }
    if (el.dataset.mcap !== undefined) {
      const c = P().subtitles[+el.dataset.mcap];
      if (c) { c.text = el.value.trim(); c.words = []; P().subtitles_edited = true; commitField(el); requestDraw(); updateCapStates(); }
      return;
    }
    if (act === "capAuto" || act === "capLang") { setCaptionsAuto(); return; }
    if (el.dataset.bind) applyBind(el, true);
  });
  panel.addEventListener("dblclick", e => {
    const el = e.target;
    if (el.type === "range" && el.dataset.def !== undefined) { beginEdit(); el.value = el.dataset.def; applyBind(el, true); }
  });
  panel.addEventListener("click", e => {
    const cp = e.target.closest("[data-copy], [data-copy-el]");
    if (cp) { copyText(cp.dataset.copy !== undefined ? cp.dataset.copy : $(cp.dataset.copyEl).value); return; }
    const a = e.target.closest("[data-act]");
    if (a && a.tagName !== "SELECT" && a.tagName !== "INPUT") { onAction(a.dataset.act, a, e); return; }
    const row = e.target.closest(".clip-row");
    if (row && !e.target.closest("input, button")) {
      const it = seqItems().find(k => k.clip.id === row.dataset.cid);
      select("clip", row.dataset.cid, { add: e.ctrlKey || e.metaKey, range: e.shiftKey });
      if (it && !(e.ctrlKey || e.metaKey || e.shiftKey)) seekOut(it.o0);
    }
  });
  // Reordenar clipes arrastando a alça
  panel.addEventListener("pointerdown", e => { const h = e.target.closest(".handle"); if (h) h.closest(".clip-row").draggable = true; });
  panel.addEventListener("dragstart", e => {
    const row = e.target.closest && e.target.closest(".clip-row");
    if (!row) return;
    S.dragRow = row.dataset.cid;
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", S.dragRow);
  });
  const over = (row, e) => { const r = row.getBoundingClientRect(); return e.clientY > r.top + r.height / 2; };
  panel.addEventListener("dragover", e => {
    const row = e.target.closest(".clip-row");
    if (!row || !S.dragRow) return;
    e.preventDefault();
    for (const r of $$(".clip-row.over-a, .clip-row.over-b")) r.classList.remove("over-a", "over-b");
    row.classList.add(over(row, e) ? "over-b" : "over-a");
  });
  panel.addEventListener("drop", e => {
    const row = e.target.closest(".clip-row"), id = S.dragRow;
    if (!row || !id) return;
    e.preventDefault();
    const to = curClips().findIndex(c => c.id === row.dataset.cid) + (over(row, e) ? 1 : 0);
    S.dragRow = null;
    moveClipsTo(S.multi.has(id) ? new Set(S.multi) : new Set([id]), to);
  });
  panel.addEventListener("dragend", () => {
    S.dragRow = null;
    for (const r of $$(".clip-row")) { r.draggable = false; r.classList.remove("over-a", "over-b"); }
  });
}

/* ------------------------------------------------------------- teclado */
function bindKeys(cmp) {
  document.addEventListener("keydown", e => {
    const tgt = e.target, k = e.key, low = k.toLowerCase(), mod = e.ctrlKey || e.metaKey;
    const typing = tgt.matches && tgt.matches("input[type=text], input[type=number], input[type=password], textarea, select");
    const modal = !$("#modal").classList.contains("hidden");
    if (k === "Escape") {
      if (modal) closeModal();
      else if (!$("#ctxMenu").classList.contains("hidden")) hideMenu();
      else if (S.pickZoom || S.drawMask) cancelPick();
      else if (!typing) { hideExact(); clearSelection(); }
      return;
    }
    if (modal || $("#editor").classList.contains("hidden") || !ready()) return;
    if (typing) return;
    if (mod) {
      const run = low === "z" ? (e.shiftKey ? redo : undo) : low === "y" ? redo : low === "a" ? selectAll
        : low === "c" ? (e.shiftKey ? copyFx : window.getSelection().toString() ? null : () => copyClips()) : low === "x" ? () => copyClips(true)
          : low === "v" ? (e.shiftKey ? pasteFx : pasteClips) : low === "s" ? () => { saveNow(); toast("O projeto já salva sozinho."); } : null;
      if (run) { e.preventDefault(); run(); }
      return;
    }
    if (e.altKey) return;
    const keys = {
      "/": () => $("#cmdInput").focus(), " ": togglePlay, "?": openHelp,
      arrowleft: () => step(e.shiftKey ? -1 : -1 / frameRate()), arrowright: () => step(e.shiftKey ? 1 : 1 / frameRate()),
      home: () => { pause(); seekOut(0); }, end: () => { pause(); seekOut(Math.max(0, seqTotal() - 0.05)); },
      j: () => jumpClip(-1), l: () => jumpClip(1), k: togglePlay, m: addMarker, s: splitAtCursor, q: () => trimToCursor("start"), w: () => trimToCursor("end"),
      e: () => ($("#exact").classList.contains("hidden") ? exactFrame() : hideExact()), c: () => { if (!S.compare) cmp(true); },
      f: freezeAtCursor, r: replayAtCursor, t: () => addText("title"), n: toggleSnap, d: toggleClips,
      z: () => { if (e.shiftKey) fitTimeline(); }, delete: delSelected, backspace: delSelected,
    };
    const run = keys[low];
    if (!run || (e.repeat && !low.startsWith("arrow"))) return;
    e.preventDefault();
    run();
  });
  document.addEventListener("keyup", e => { if (e.key.toLowerCase() === "c" && S.compare) cmp(false); });
}

boot();
