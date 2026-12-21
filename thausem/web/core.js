"use strict";
/* Thausem Editor — interface web (JavaScript puro, sem dependências).
 *
 * Arquivos, na ordem em que carregam (todos dividem o mesmo escopo):
 *   core.js      estado, velocidade, histórico, tela inicial, envio e abertura
 *   player.js    reprodução com troca de clipe sem travar e transições de som
 *   preview.js   desenho da prévia: enquadramento, cor, transições, textos
 *   timeline.js  linha do tempo da edição e a da gravação original
 *   tools.js     ferramentas de edição, mídia, narração, máscaras e versões
 *   panels.js    painéis laterais e o painel do item selecionado
 *   commands.js  barra de comandos e conexão com o Claude
 *   main.js      ligação dos campos, ações, eventos e atalhos
 */

/* ------------------------------------------------------------------ util */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const rid = () => Math.random().toString(16).slice(2, 10);
const num = (v, d = 0) => { const x = parseFloat(v); return Number.isFinite(x) ? x : d; };
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const enc = encodeURIComponent;
const ico = (name, cls = "") => `<svg class="ic ${cls}"><use href="#i-${name}"/></svg>`;
const CAN_FILTER = typeof CanvasRenderingContext2D !== "undefined" && "filter" in CanvasRenderingContext2D.prototype;

function fmt(t, dec = 1) {
  t = Math.max(0, +t || 0);
  const p = 10 ** dec;
  t = Math.round(t * p) / p;
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t - h * 3600 - m * 60;
  const ss = s.toFixed(dec).padStart(dec ? dec + 3 : 2, "0");
  return (h ? `${h}:${String(m).padStart(2, "0")}` : String(m).padStart(2, "0")) + ":" + ss;
}

function parseTime(str) {
  const s = String(str ?? "").trim().replace(",", ".");
  if (!s || !/^[\d.:]+$/.test(s)) return NaN;
  return s.split(":").reduce((a, x) => a * 60 + parseFloat(x || "0"), 0);
}

function mb(b) {
  b = +b || 0;
  return b >= 1024 ** 3 ? `${(b / 1024 ** 3).toFixed(2)} GB` : `${(b / 1024 ** 2).toFixed(b > 100 * 1024 ** 2 ? 0 : 1)} MB`;
}

function rangeLabel(a, b) {
  const m = x => String(+(x / 60).toFixed(1)).replace(".", ",");
  return a >= 60 && b > 120 ? `${m(a)}–${m(b)} min` : `${a}–${b} s`;
}

function eta(sec) {
  if (!Number.isFinite(sec) || sec <= 0) return "";
  if (sec < 60) return `${Math.ceil(sec)} s`;
  if (sec < 3600) return `${Math.floor(sec / 60)} min ${String(Math.round(sec % 60)).padStart(2, "0")} s`;
  return `${Math.floor(sec / 3600)} h ${Math.round((sec % 3600) / 60)} min`;
}

let toastTimer;
function toast(msg, err = false, ms = 3800) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("err", !!err);
  t.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add("hidden"), ms);
}

async function api(method, url, body) {
  const o = { method, headers: {} };
  if (body instanceof FormData) o.body = body;
  else if (body !== undefined) { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(body); }
  let r;
  try { r = await fetch(url, o); } catch { throw new Error("Sem conexão com o servidor."); }
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json().catch(() => null) : null;
  if (r.status === 401 && url !== "/api/login") showLogin();
  if (!r.ok) {
    let msg = data && data.detail;
    if (Array.isArray(msg)) msg = msg.map(d => d.msg || d).join("; ");
    const e = new Error(msg || `Erro ${r.status}`);
    e.status = r.status; e.data = data;
    throw e;
  }
  return data;
}

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); }
  catch {
    const ta = document.createElement("textarea");
    ta.value = text; document.body.appendChild(ta); ta.select();
    document.execCommand("copy"); ta.remove();
  }
  toast("Copiado.");
}

/* ---------------------------------------------------------------- estado */
const S = {
  info: null, modes: {}, modeList: [], platforms: {}, shortPlatforms: [], exportDefaults: {}, neutral: {},
  project: null, derived: null, seq: "main", hist: [], fut: [], pre: null,
  // seleção: um tipo por vez; `sel` é o clipe, `multi` são todos os clipes marcados
  selKind: null, sel: null, multi: new Set(), selText: null, selSfx: null, selOv: null, selMask: null,
  playing: false, playMode: "edit", T: 0, pi: null, free: false, seqCache: null, raf: 0, frz: null, lastT: null,
  cur: 0, tail: null, next: null, waitT: null, vol: 1, muted: false,
  view: { start: 0, span: 60 }, sv: { start: 0, span: 0 }, film: null, waves: {}, imgs: {}, safe: true, compare: false, snap: true,
  newMode: "lol", newFmt: null, file: null, upload: null, auto: null,
  jobs: {}, jobSeen: {}, holdSave: 0, publish: null, thumbVer: 1, musicVer: 1,
  saveTimer: 0, saving: false, savingPromise: null, saveAgain: false, dirty: false, saveDerived: false,
  ccId: "cc", ccN: 0, expSel: null, tab: "auto",
  drawPending: false, tlCache: null, drag: null, dragRow: null,
  pickZoom: null, drawMask: null, logoImg: null, hits: [], viewXf: null, screenDrag: null, sfx: {},
  transitions: {}, trGroups: {}, joinStyles: {}, ai: null, clip: null, fxClip: null, rec: null, versions: null,
  folds: {}, trHand: false, tileOn: null, transFor: null, inspKey: "", preFollow: null,
};
const EDIT_KEYS = ["timeline", "shorts", "color", "audio", "export", "markers", "subtitles", "subtitles_edited", "texts",
  "sfx_marks", "logo", "joins", "overlays", "masks"];
const DERIVED_KEYS = ["mode", "mode_label", "format", "format_label", "target_duration", "options", "curve",
  "events", "kills", "dead", "warnings", "color_auto", "color_look", "brief_result", "captions_auto"];
const PLATFORM_ORDER = ["tiktok", "reels", "shorts", "tiktok60"];

const P = () => S.project;
const srcDur = () => +P().source.duration || 0;
function curShort() { return S.seq === "main" ? null : (P().shorts || []).find(s => s.id === S.seq) || null; }
function curClips() { const sh = curShort(); return sh ? sh.clips : (P().timeline || []); }
function selClip() { return curClips().find(c => c.id === S.sel) || null; }
function exportCfg() { return { ...S.exportDefaults, ...(P().export || {}) }; }
function platLabel(k) { return (S.platforms[k] || {}).label || k; }
function modeInfo(k) { return S.modes[k || (P() && P().mode)] || S.modes.free; }
function shortRule(sh) {
  const m = modeInfo();
  return (m.short_rules || {})[sh.platform] || (S.modes.free.short_rules || {})[sh.platform] || { min: 15, max: 60, ideal: 30 };
}

/* ------------------------------------------------- velocidade (retime.py) */
const RAMP_STEPS = 4;
const FREEZE_SPAN = 0.05;
const IMAGE_MAX = 60;                 // duração máxima de uma imagem na sequência (s)
const TR_DEF = {}, TR_LABEL = {};     // preenchidos com /api/profiles (transitions.py)
const TR_DIPS = { black: 1, flash: 1 };
const isDual = k => !!TR_DEF[k] && !TR_DIPS[k];

/* Mídia importada (biblioteca do projeto). */
const libItem = id => ((P() && P().library) || []).find(m => m.id === id) || null;
const clipMedia = c => (c && c.media ? libItem(c.media) : null);
const isImageClip = c => { const m = clipMedia(c); return !!m && m.kind === "image"; };
const clipLimit = c => { const m = clipMedia(c); return c && c.media ? (m ? (m.kind === "image" ? IMAGE_MAX : +m.duration || 0) : 0) : srcDur(); };
const isGame = c => !c.media;
const freezeHold = c => clamp(num(c.hold, 1), 0.1, 10);
const smooth = x => x * x * (3 - 2 * x);
function pyRound(x) {
  const f = Math.floor(x);
  if (Math.abs(x - f - 0.5) < 1e-9) return f % 2 === 0 ? f : f + 1;
  return Math.round(x);
}
function clipPieces(c) {
  if (c.freeze) return [{ start: +c.start, end: +c.start + FREEZE_SPAN, speed: FREEZE_SPAN / freezeHold(c), freeze: true }];
  const s = +c.start, e = +c.end;
  const speed = Math.max(0.1, +c.speed || 1), ramp = Math.max(0, +c.ramp || 0);
  if (!(e > s)) return [];
  if (Math.abs(speed - 1) < 1e-3 || ramp <= 0) return [{ start: s, end: e, speed }];
  const r = Math.min(ramp, (e - s) / 3);
  if (r < 0.08) return [{ start: s, end: e, speed }];
  const steps = Math.max(1, Math.min(RAMP_STEPS, pyRound(r / 0.08)));
  const step = r / steps;
  const sp = [];
  for (let k = 0; k < steps; k++) sp.push(1 + (speed - 1) * smooth((k + 0.5) / steps));
  const out = sp.map((v, k) => ({ start: s + k * step, end: s + (k + 1) * step, speed: v }));
  out.push({ start: s + r, end: e - r, speed });
  [...sp].reverse().forEach((v, k) => out.push({ start: e - r + k * step, end: e - r + (k + 1) * step, speed: v }));
  return out.filter(p => p.end - p.start > 1e-4);
}
const pieceLen = p => Math.max(0, (p.end - p.start) / p.speed);
const clipOutLen = c => clipPieces(c).reduce((a, p) => a + pieceLen(p), 0);
function buildSeq(clips) {
  const items = [];
  let t = 0;
  for (const c of clips) {
    if (c.enabled === false) continue;
    let o = t;
    const pieces = [];
    for (const p of clipPieces(c)) { const L = pieceLen(p); pieces.push({ ...p, o0: o, o1: o + L }); o += L; }
    if (o - t <= 0) continue;
    const image = isImageClip(c);
    items.push({ clip: c, o0: t, o1: o, pieces, image, still: image || !!c.freeze });
    t = o;
  }
  return annotateTransitions(items);
}
function seqItems() { return S.seqCache || (S.seqCache = buildSeq(curClips())); }
function seqTotal(items = seqItems()) { return items.length ? items[items.length - 1].o1 : 0; }
function srcToOutInClip(c, t) {
  if (c.freeze) return null;
  if (!(c.start - 1e-6 <= t && t <= c.end + 1e-6)) return null;
  let acc = 0;
  for (const p of clipPieces(c)) {
    if (t <= p.end + 1e-9) return acc + Math.max(0, t - p.start) / p.speed;
    acc += pieceLen(p);
  }
  return acc;
}
function locate(T) {
  const items = seqItems();
  for (let i = 0; i < items.length; i++) {
    const it = items[i];
    if (T < it.o1 || i === items.length - 1) {
      for (let j = 0; j < it.pieces.length; j++) {
        const p = it.pieces[j];
        if (T < p.o1 || j === it.pieces.length - 1) {
          return { i, j, src: clamp(p.start + Math.max(0, T - p.o0) * p.speed, p.start, p.end) };
        }
      }
    }
  }
  return null;
}
function zoomAt(c, srcT, outT = 0) {
  const Z = Math.max(1, +c.zoom || 1);
  if (Z <= 1) return 1;
  if (c.freeze) {
    const hold = freezeHold(c), E = Math.max(0.05, Math.min(hold, num(c.zoom_ease, 0) || hold * 0.6));
    return 1 + (Z - 1) * smooth(clamp(outT / E, 0, 1));
  }
  const L = Math.max(0.05, c.end - c.start), E = Math.max(0.02, Math.min(L / 2, +c.zoom_ease || 0.12));
  const u = srcT - c.start;
  return 1 + (Z - 1) * smooth(clamp(u / E, 0, 1)) * smooth(clamp((L - u) / E, 0, 1));
}

/* ------------------------------------------------ histórico e salvamento */
function derived() {
  if (!S.derived) S.derived = Object.fromEntries(DERIVED_KEYS.map(k => [k, P()[k]]));
  return S.derived;
}
function setSaveState(st) {
  const el = $("#saveState");
  if (!el) return;
  el.textContent = { saved: "Salvo", dirty: "Salvando…", error: "Não salvou" }[st];
  el.className = `save-state ed-only ${st === "error" ? "bad" : st === "saved" ? "ok" : ""}`;
}
function snapshot() { return { e: JSON.stringify(Object.fromEntries(EDIT_KEYS.map(k => [k, P()[k]]))), d: derived() }; }
function pushHist(snap) { S.hist.push(snap); if (S.hist.length > 150) S.hist.shift(); S.fut = []; }
function checkpoint() { pushHist(snapshot()); }
function restore(snap) {
  Object.assign(P(), JSON.parse(snap.e));
  if (snap.d !== derived()) { Object.assign(P(), snap.d); S.derived = snap.d; S.saveDerived = true; resetAutoForm(); }
  if (S.seq !== "main" && !curShort()) S.seq = "main";
  fixSelection();
  S.pre = null;
  updateColorFilter();
  loadLogo();
  resizeScreen();
  changed();
}
function undo() { if (!S.hist.length) return toast("Nada para desfazer."); S.fut.push(snapshot()); restore(S.hist.pop()); }
function redo() { if (!S.fut.length) return toast("Nada para refazer."); S.hist.push(snapshot()); restore(S.fut.pop()); }

function saveSoon(delay = 700) {
  S.dirty = true;
  setSaveState("dirty");
  clearTimeout(S.saveTimer);
  S.saveTimer = setTimeout(saveNow, delay);
}
function saveNow() {
  clearTimeout(S.saveTimer);
  const p = P();
  if (!S.dirty || !p || p.status !== "ready" || S.holdSave > 0) return Promise.resolve();
  if (S.saving) { S.saveAgain = true; return S.savingPromise; }
  S.dirty = false; S.saving = true;
  const body = Object.fromEntries(EDIT_KEYS.map(k => [k, p[k]]));
  body.name = p.name;
  if (S.saveDerived) { body.derived = derived(); S.saveDerived = false; }
  body.subtitles_edited = !!p.subtitles_edited;
  S.savingPromise = api("PUT", `/api/projects/${p.id}`, body)
    .then(r => { if (!S.dirty) setSaveState("saved"); applyServerCaptions(p, r); })
    .catch(e => { S.dirty = true; setSaveState("error"); if (body.derived) S.saveDerived = true; toast(`Não consegui salvar: ${e.message}`, true); })
    .finally(() => { S.saving = false; if (S.saveAgain) { S.saveAgain = false; saveNow(); } });
  return S.savingPromise;
}
async function flushSave() {
  if (S.saving) await S.savingPromise;
  if (S.dirty) await saveNow();
}
window.addEventListener("beforeunload", e => {
  if (S.dirty || S.saving) { saveNow(); e.preventDefault(); e.returnValue = ""; }
});

/* Mudou algo na edição: recalcula a sequência, a posição e redesenha. */
function changed(opts = {}) {
  S.seqCache = null;
  if (opts.panels !== false) renderPanels();
  else updateSummary();
  drawTimeline();
  updateOutLen();
  syncPosition();
  if (opts.save !== false) saveSoon();
}

/* ----------------------------------------------------------- inicialização */
async function boot() {
  if (!S.booted) { bindAll(); S.booted = true; }
  try {
    const ses = await api("GET", "/api/session");
    if (ses.auth_required && !ses.logged_in) return showLogin();
    $("#btnLogout").classList.toggle("hidden", !ses.auth_required);
    const [info, prof] = await Promise.all([api("GET", "/api/info"), api("GET", "/api/profiles")]);
    S.info = info;
    S.modeList = prof.modes;
    S.modes = Object.fromEntries(prof.modes.map(m => [m.key, m]));
    S.platforms = prof.platforms;
    S.shortPlatforms = prof.short_platforms;
    S.exportDefaults = prof.export_defaults;
    S.neutral = prof.neutral_color;
    S.sfx = prof.sfx || {};
    for (const t of prof.transitions || []) {
      S.transitions[t.id] = t;
      TR_LABEL[t.id] = t.label;
      if (t.id !== "cut") TR_DEF[t.id] = t.dur;
    }
    S.trGroups = prof.transition_groups || {};
    S.joinStyles = Object.fromEntries((prof.join_styles || []).map(j => [j.id, j]));
    S.joinDefault = prof.join_default || "suave";
    S.joinFar = prof.join_far_gap || 45;
    S.hideAreas = prof.hide_areas || {};
    S.ai = info.ai || null;
    $("#sfxQuick").innerHTML = '<option value="">Efeito sonoro no cursor…</option>' + Object.entries(S.sfx).map(([k, v]) => `<option value="${k}">${esc(v.label)}</option>`).join("");
    if (document.fonts) document.fonts.load("40px Anton").then(requestDraw).catch(() => {});
    $("#pathBox").classList.toggle("hidden", !info.allow_local_paths);
    $("#newCaps").disabled = !info.captions;
    if (!info.captions) {
      $("#newCaps").checked = false;
      $("#newCapsBox").title = "As legendas automáticas não estão instaladas neste servidor (pacote faster-whisper).";
      $("#newCapsBox").classList.add("muted");
    }
    $("#serverInfo").textContent = `Thausem ${info.version} · ${info.ffmpeg} · vídeo: ${info.encoder} · ` +
      `legendas automáticas: ${info.captions ? `sim (${info.whisper_model})` : "não instaladas"} · envio até ${info.max_upload_gb} GB`;
    renderAiState();
    renderHomeCards();
    route();
  } catch (e) {
    $("#boot").innerHTML = `<p>Não consegui abrir o editor: ${esc(e.message)}</p><button class="btn" onclick="location.reload()">Tentar de novo</button>`;
  }
}

function route() {
  if (!S.modeList.length) return;                 // ainda carregando: boot() chama de novo no fim
  const m = location.hash.match(/p=([a-f0-9]{8,32})/);
  if (m) openProject(m[1]); else showHome();
}
function setRoute(hash) {
  const want = hash || location.pathname;
  if ((location.hash || "") !== (hash || "")) history.pushState(null, "", want);
}

function hideSections() {
  for (const id of ["boot", "login", "home", "editor"]) $(`#${id}`).classList.add("hidden");
  for (const el of $$(".ed-only")) el.classList.add("hidden");
  hideMenu();
  closeModal();
}

function showLogin() {
  pause();
  hideSections();
  $("#login").classList.remove("hidden");
  setTimeout(() => $("#loginPass").focus(), 50);
}

/* ------------------------------------------------------------------- home */
async function showHome() {
  if (S.project) await flushSave().catch(() => {});
  pause();
  S.project = null;
  S.derived = null;
  hideSections();
  $("#home").classList.remove("hidden");
  setRoute("");
  resetPool();
  renderHomeCards();
  loadRecent();
}

function renderHomeCards() {
  if (!S.modeList.length) return;
  if (!S.modes[S.newMode]) S.newMode = S.modeList[0].key;
  const mode = S.modes[S.newMode];
  if (!mode.formats.find(f => f.key === S.newFmt)) {
    S.newFmt = mode.formats[0].key;
    $("#newTarget").value = fmt(mode.formats[0].ideal_s, 0);
  }
  $("#modeCards").innerHTML = S.modeList.map(m =>
    `<div class="mode-card ${m.key === S.newMode ? "on" : ""}" data-k="${m.key}"><b>${esc(m.label)}</b><p>${esc(m.description)}</p></div>`).join("");
  const rules = mode.short_rules || {};
  $("#fmtCards").innerHTML = mode.formats.map(f =>
    `<div class="fmt-card ${f.key === S.newFmt ? "on" : ""}" data-k="${f.key}"><b>${esc(f.label)}</b><span class="rng">${rangeLabel(f.min_s, f.max_s)}</span><p>${esc(f.description)}</p></div>`).join("") +
    `<p class="hint" style="grid-column:1/-1;margin:0">Cortes verticais deste modo: ` +
    ["tiktok", "reels", "shorts"].filter(k => rules[k]).map(k => `${esc(platLabel(k))} ${rules[k].min}–${rules[k].max} s`).join(" · ") +
    `. O compilado de 1 min+ é para o programa de recompensas do TikTok.</p>`;
  renderBriefChips();
}

/* ------------------------------------------------ pedido inicial (brief) */
const BRIEF_EX = {
  free: ["vídeo de 5 minutos com os melhores momentos", "tira as partes paradas", "começa com o melhor momento",
    "legenda em português", "3 cortes por plataforma", "sem firula"],
  lol: ["vídeo de 8 minutos só com as teamfights", "guarda o melhor pro final", "legenda em português",
    "2 cortes por plataforma", "estilo trailer", "câmera lenta nos abates"],
  cs2: ["frag movie de 2 minutos", "só os aces e 4Ks", "câmera lenta nos abates", "chicote entre os cortes",
    "3 cortes de 30 segundos", "só para TikTok e Reels"],
};
const BRIEF_PH = {
  free: "Ex.: vídeo de 5 minutos com os melhores momentos, tira as partes paradas e legenda em português",
  lol: "Ex.: vídeo de 8 minutos só com as teamfights, guarda o melhor pro final, legenda em português e 2 cortes por plataforma",
  cs2: "Ex.: frag movie de 2 minutos só com os aces e 4Ks, câmera lenta nos abates e chicote entre os cortes",
};
function renderBriefChips() {
  const el = $("#briefChips");
  if (!el) return;
  const m = S.newMode in BRIEF_EX ? S.newMode : "free";
  $("#briefInput").placeholder = BRIEF_PH[m];
  el.innerHTML = BRIEF_EX[m].map(t => `<button type="button" data-brief="${esc(t)}">+ ${esc(t)}</button>`).join("");
}
function briefHtml(r, { suggest = true } = {}) {
  const parts = [];
  if ((r.understood || []).length) parts.push(`<ul class="ok">${r.understood.map(x => `<li>${esc(x)}</li>`).join("")}</ul>`);
  for (const x of r.done || []) parts.push(`<div>${esc(x)}</div>`);
  for (const x of r.failed || []) parts.push(`<div class="fail">${esc(x)}</div>`);
  for (const x of r.notes || []) parts.push(`<div class="note">ⓘ ${esc(x)}</div>`);
  for (const x of r.hints || []) parts.push(`<div class="note">ⓘ ${esc(x)}</div>`);
  if ((r.fixes || []).length) parts.push(`<div class="muted small">Entendi ${r.fixes.map(([a, b]) => `“${esc(a)}” como “${esc(b)}”`).join(", ")}.</div>`);
  if ((r.unknown || []).length) {
    let h = `<div class="fail">Não entendi: ${r.unknown.map(x => `“${esc(x)}”`).join(", ")}.</div>`;
    if (suggest && (r.suggestions || []).length) {
      h += `<div class="cmd-sugg">Você quis dizer: ${r.suggestions.map(t => `<button type="button" data-brief="${esc(t)}">${esc(t)}</button>`).join("")}</div>`;
    }
    parts.push(h);
  }
  return parts.join("");
}
/* O que o pedido muda no formulário aparece nos próprios campos (com destaque);
 * se a pessoa apagar essa parte do texto, o campo volta ao que era. */
const BRIEF_FIELDS = {
  duration: ["#newTarget", () => $("#newTarget").value, v => { $("#newTarget").value = typeof v === "number" ? fmt(v, 0) : v; }],
  shorts_count: ["#newShorts", () => $("#newShorts").value, v => { $("#newShorts").value = v; }],
  tiktok60: ["#newTiktok60", () => $("#newTiktok60").checked, v => { $("#newTiktok60").checked = !!v; }],
  captions_auto: ["#newCaps", () => $("#newCaps").checked, v => { if (!$("#newCaps").disabled) $("#newCaps").checked = !!v; }],
};
function applyBriefToForm(o) {
  S.briefPrev = S.briefPrev || {};
  let cards = false;
  if (o.mode && o.mode !== S.newMode && S.modes[o.mode]) { S.newMode = o.mode; S.newFmt = null; cards = true; }
  if (o.format && o.format !== S.newFmt && S.modes[S.newMode] && S.modes[S.newMode].formats.some(f => f.key === o.format)) {
    S.newFmt = o.format; cards = true;
  }
  if (cards) {
    const keep = $("#newTarget").value;
    renderHomeCards();
    $("#newTarget").value = keep;
  }
  for (const [k, [sel, get, set]] of Object.entries(BRIEF_FIELDS)) {
    const el = $(sel);
    const box = el.closest("label") || el;
    if (k in o) {
      if (!(k in S.briefPrev)) S.briefPrev[k] = get();
      set(o[k]);
      box.classList.add("from-brief");
    } else if (k in S.briefPrev) {
      set(S.briefPrev[k]);
      delete S.briefPrev[k];
      box.classList.remove("from-brief");
    }
  }
}
function briefFormBody(text) {
  const o = newOptions();
  return { ...o, text, duration: o.duration };
}
function scheduleBrief() {
  clearTimeout(S.briefTimer);
  S.briefTimer = setTimeout(previewBrief, 350);
}
async function previewBrief() {
  const text = $("#briefInput").value.trim();
  const out = $("#briefOut");
  if (!text) {
    out.classList.add("hidden");
    out.innerHTML = "";
    applyBriefToForm({});
    return;
  }
  const seq = (S.briefSeq || 0) + 1;
  S.briefSeq = seq;
  let r;
  try { r = await api("POST", "/api/brief", briefFormBody(text)); } catch (e) { if (seq === S.briefSeq) { out.classList.remove("hidden"); out.innerHTML = `<div class="fail">${esc(e.message)}</div>`; } return; }
  if (seq !== S.briefSeq) return;
  applyBriefToForm(r.options || {});
  const html = briefHtml(r);
  out.innerHTML = html ? `<div class="muted small">O editor vai seguir:</div>${html}` :
    `<div class="muted">Nada para mudar ainda. Tente um dos exemplos acima.</div>`;
  out.classList.remove("hidden");
}
function addBriefText(t) {
  const el = $("#briefInput");
  const cur = el.value.trim().replace(/[,;.]+$/, "");
  el.value = cur ? `${cur}, ${t}` : t;
  el.focus();
  previewBrief();
}
/* Preferências deste navegador (lê com um argumento, grava com dois). */
function store(key, value) {
  try {
    if (value === undefined) return JSON.parse(localStorage.getItem(`thausem.${key}`));
    localStorage.setItem(`thausem.${key}`, JSON.stringify(value));
  } catch { /* navegador sem armazenamento */ }
  return null;
}
function showBriefResult(p) {
  const r = p.brief_result;
  if (!r || !r.text) return;
  const key = `${p.id}:${r.at}`;
  S.briefShown = S.briefShown || store("brief") || [];
  if (S.briefShown.includes(key)) return;     // cada resultado aparece uma vez só; depois fica em Automático
  S.briefShown = [...S.briefShown, key].slice(-40);
  store("brief", S.briefShown);
  const el = $("#cmdReply");
  el.className = `cmd-reply ${(r.failed || []).length || (r.unknown || []).length ? "info" : ""}`;
  el.innerHTML = `<button class="x" type="button" data-cmdclose title="Fechar">✕</button>` +
    `<div><b>Seu pedido:</b> “${esc(r.text)}”</div>${briefHtml(r, { suggest: false })}` +
    (r.claude ? `<div class="note">✦ Claude: ${esc(r.claude.reply || "")}</div>` : "") +
    `<div class="meta">Tudo continua editável · Ctrl+Z desfaz · mude o pedido em Automático</div>`;
}

async function loadRecent() {
  clearTimeout(S.recentTimer);
  let list = [];
  try { list = await api("GET", "/api/projects"); } catch (e) { if (e.status !== 401) toast(e.message, true); return; }
  const el = $("#recentList");
  el.innerHTML = list.length ? list.map(p => {
    let st;
    if (p.status === "ready") st = `<span class="muted">${fmt(p.duration || 0, 0)}</span>`;
    else if (p.status === "error") st = `<span class="bad">erro</span>`;
    else st = `<span class="warn">${Math.round((p.progress || 0) * 100)}% · ${esc(p.message || "analisando")}</span>`;
    const m = S.modes[p.mode];
    return `<div class="recent-item" data-id="${p.id}"><span class="tag ${esc(p.mode)}">${esc(m ? m.short_label : p.mode)}</span>` +
      `<span class="name" title="${esc(p.name)}">${esc(p.name)}</span><span class="st">${st}</span>` +
      `<button class="x" data-del="${p.id}" title="Apagar projeto">✕</button></div>`;
  }).join("") : `<p class="muted">Nenhum projeto ainda.</p>`;
  if (list.some(p => p.status === "queued" || p.status === "analyzing")) {
    S.recentTimer = setTimeout(() => { if (!$("#home").classList.contains("hidden")) loadRecent(); }, 2000);
  }
}

function newOptions() {
  const d = parseTime($("#newTarget").value);
  return {
    mode: S.newMode, format: S.newFmt, duration: d > 0 ? d : null,
    shorts_count: clamp(parseInt($("#newShorts").value, 10) || 0, 0, 8), tiktok60: $("#newTiktok60").checked,
    captions_auto: !!(S.info && S.info.captions) && $("#newCaps").checked, captions_language: "pt",
    brief: ($("#briefInput") ? $("#briefInput").value : "").trim().slice(0, 1000), brief_applied: true,
  };
}
const nameFromFile = n => n.replace(/\.[^.]+$/, "").replace(/[_]+/g, " ").trim().slice(0, 120) || "Projeto";

async function createProject() {
  if ($("#briefInput").value.trim()) {       // o formulário precisa mostrar o pedido antes de enviar
    clearTimeout(S.briefTimer);
    await previewBrief();
  }
  const opts = newOptions();
  if (!S.file) {
    const path = $("#pathInput").value.trim();
    if (path && S.info.allow_local_paths) {
      try {
        const p = await api("POST", "/api/projects/local", { path, name: nameFromFile(path.split(/[\\/]/).pop()), ...opts });
        openProject(p.id);
      } catch (e) { toast(e.message, true); }
      return;
    }
    toast("Escolha um vídeo primeiro.", true);
    return;
  }
  uploadFile(S.file, opts);
}

/* Envio em partes com retomada: se a conexão cair, tenta de novo; se a
 * página fechar, o mesmo arquivo continua de onde parou. */
async function uploadFile(file, opts) {
  if (S.upload) return;
  const maxB = (S.info.max_upload_gb || 20) * 1024 ** 3;
  if (file.size > maxB) return toast(`O arquivo tem ${mb(file.size)}; o limite deste servidor é ${S.info.max_upload_gb} GB.`, true, 8000);
  const key = `thausem-up:${file.name}:${file.size}:${file.lastModified}`;
  const box = $("#upload"), bar = $("#upBar"), msg = $("#upMsg");
  const ctl = { abort: new AbortController(), cancelled: false, id: null, key };
  S.upload = ctl;
  box.classList.remove("hidden");
  $("#btnCreate").disabled = true;
  const show = (off, speed, note) => {
    const pct = file.size ? off / file.size * 100 : 0;
    bar.style.width = `${pct.toFixed(1)}%`;
    msg.textContent = note || `${pct.toFixed(0)}% · ${mb(off)} de ${mb(file.size)}` +
      (speed > 0 ? ` · ${mb(speed)}/s · faltam ${eta((file.size - off) / speed)}` : "");
  };
  try {
    let id = localStorage.getItem(key), received = 0;
    if (id) {
      try { received = (await api("GET", `/api/uploads/${id}`)).received; } catch { id = null; }
    }
    if (!id) {
      const r = await api("POST", "/api/uploads", { name: file.name, size: file.size, project_name: nameFromFile(file.name), ...opts });
      id = r.id; received = r.received || 0;
      localStorage.setItem(key, id);
    } else if (received > 0) {
      toast(`Continuando o envio de onde parou (${mb(received)}).`);
    }
    ctl.id = id;
    const chunk = S.info.chunk_size || 8 * 1024 * 1024;
    let offset = received;
    const t0 = performance.now(), off0 = offset;
    show(offset, 0);
    while (offset < file.size) {
      if (ctl.cancelled) throw new Error("cancelled");
      const end = Math.min(file.size, offset + chunk);
      for (let attempt = 0; ; attempt++) {
        try {
          const r = await fetch(`/api/uploads/${id}?offset=${offset}`, {
            method: "PUT", body: file.slice(offset, end), signal: ctl.abort.signal,
            headers: { "Content-Type": "application/octet-stream" },
          });
          if (r.status === 401) { showLogin(); const e = new Error("Sessão expirada. Entre de novo e envie o mesmo arquivo: o envio continua de onde parou."); e.fatal = true; throw e; }
          const d = await r.json().catch(() => ({}));
          if (r.status === 409 && typeof d.received === "number") { offset = d.received; break; }
          if (!r.ok) { const e = new Error(d.detail || `Erro ${r.status}`); e.fatal = [400, 404, 413, 507].includes(r.status); throw e; }
          offset = d.received;
          break;
        } catch (e) {
          if (ctl.cancelled || e.name === "AbortError") throw new Error("cancelled");
          if (e.fatal || attempt >= 8) throw e;
          show(offset, 0, `Conexão instável: tentando de novo (${attempt + 1}/8)…`);
          await sleep(Math.min(30000, 1000 * 2 ** attempt));
        }
      }
      const el = (performance.now() - t0) / 1000;
      show(offset, (offset - off0) / Math.max(0.001, el));
    }
    show(file.size, 0, "Finalizando…");
    const p = await api("POST", `/api/uploads/${id}/complete`, { ...opts, project_name: nameFromFile(file.name) });
    localStorage.removeItem(key);
    S.file = null;
    $("#fileName").textContent = "";
    $("#fileInput").value = "";
    openProject(p.id);
  } catch (e) {
    if (e.message === "cancelled") toast("Envio cancelado.");
    else toast(`Falha no envio: ${e.message}`, true, 9000);
  } finally {
    box.classList.add("hidden");
    $("#btnCreate").disabled = false;
    S.upload = null;
  }
}

function cancelUpload() {
  const ctl = S.upload;
  if (!ctl) return;
  ctl.cancelled = true;
  ctl.abort.abort();
  if (ctl.id) api("DELETE", `/api/uploads/${ctl.id}`).catch(() => {});
  localStorage.removeItem(ctl.key);
}

/* ----------------------------------------------------------------- editor */
async function openProject(id) {
  if (S.project && S.project.id === id && !$("#editor").classList.contains("hidden")) return;
  if (S.project) await flushSave().catch(() => {});
  pause();
  let p;
  try { p = await api("GET", `/api/projects/${id}`); }
  catch (e) { if (e.status !== 401) { toast(e.message, true); showHome(); } return; }
  setRoute(`#p=${id}`);
  Object.assign(S, { project: p, derived: null, seq: "main", hist: [], fut: [], pre: null, T: 0, pi: null,
    free: false, seqCache: null, publish: null, expSel: null, film: null, waves: {}, imgs: {}, dirty: false, saveDerived: false,
    briefDraft: null, versions: null, playMode: "edit", tab: "auto" });
  clearSelection(false);
  resetPool();
  hideSections();
  $("#editor").classList.remove("hidden");
  for (const el of $$(".ed-only")) el.classList.remove("hidden");
  $("#projName").value = p.name || "";
  setSaveState("saved");
  resetAutoForm();
  setPlayMode("edit", false);
  switchTab("auto");
  if (p.status !== "ready") {
    renderPanels();
    waitAnalysis(id);
    return;
  }
  enterEditor();
}

function showBusy(msg, frac, hint) {
  $("#busy").classList.remove("hidden");
  $("#busyMsg").textContent = msg || "Processando…";
  $("#busyBar").style.width = `${Math.round(clamp(frac || 0, 0, 1) * 100)}%`;
  $("#busyHint").innerHTML = hint || "";
}
function hideBusy() { $("#busy").classList.add("hidden"); }

async function waitAnalysis(id) {
  const t0 = Date.now();
  let lastP = -1, lastChange = Date.now();
  for (;;) {
    if (!S.project || S.project.id !== id) return;
    let p;
    try { p = await api("GET", `/api/projects/${id}`); } catch (e) { if (e.status === 401 || e.status === 404) return; await sleep(2000); continue; }
    if (!S.project || S.project.id !== id) return;
    if (p.status === "ready") { S.project = p; S.derived = null; enterEditor(); return; }
    if (p.status === "error") {
      showBusy("A análise falhou", 0,
        `<span class="bad">${esc(p.error || "erro desconhecido")}</span><br><br>` +
        `<button class="btn" data-busy="retry">Tentar de novo</button> <button class="btn" data-busy="home">Voltar</button>`);
      return;
    }
    const pct = Math.round((p.progress || 0) * 100);
    if ((p.progress || 0) !== lastP) { lastP = p.progress || 0; lastChange = Date.now(); }
    const el = Math.round((Date.now() - t0) / 1000);
    const elTxt = el >= 60 ? `${Math.floor(el / 60)} min ${el % 60} s` : `${el} s`;
    const stuck = Date.now() - lastChange > 180000;
    const queued = p.status === "queued";
    showBusy(`${p.message || (queued ? "Na fila" : "Analisando")}… ${pct}%`, p.progress,
      `Tempo: ${elTxt}. Vídeos longos levam alguns minutos (uma partida de 30 min, uns 3 a 10 min).<br>` +
      "Pode fechar esta página: a análise continua no servidor." +
      (stuck ? `<br><br><span class="bad">A barra não anda há mais de 3 minutos.</span> Veja se apareceu algum erro ` +
        `na janela do editor (terminal) ou no arquivo <code>workspace/thausem.log</code>.<br>` +
        `<button class="btn" data-busy="home">Voltar ao início</button>` : ""));
    await sleep(1200);
  }
}

function enterEditor() {
  const p = P();
  hideBusy();
  p.export = p.export || {};
  p.markers = p.markers || [];
  p.subtitles = p.subtitles || [];
  p.shorts = p.shorts || [];
  p.texts = p.texts || [];
  p.sfx_marks = p.sfx_marks || [];
  p.library = p.library || [];
  p.overlays = p.overlays || [];
  p.masks = p.masks || [];
  p.color = p.color || { ...S.neutral };
  p.subtitles_edited = !!p.subtitles_edited;
  for (const s of p.shorts) s.captions_edited = !!s.captions_edited;
  p.captions_auto = p.captions_auto || { enabled: false, language: "pt" };
  S.derived = null;
  clearSelection(false);
  S.pickZoom = S.drawMask = null;
  hideCmdReply();
  showBriefResult(p);
  loadLogo();
  resetAutoForm();
  loadMedia();
  S.view = { start: 0, span: srcDur() || 60 };
  S.sv = { start: 0, span: 0 };
  updateColorFilter();
  updateSeqPicker();
  resizeScreen();
  resizeTimeline();
  renderPanels();
  updateOutLen();
  for (const j of p.jobs || []) watchJob(j);
  seekOut(0);
}

function loadMedia() {
  const p = P(), base = `/api/projects/${p.id}/media`;
  loadPool();
  loadLibraryImages();
  const fm = p.media && p.media.filmstrip;
  if (fm) {
    const img = new Image();
    img.onload = () => { if (P() && P().id === p.id) { S.film = { img, ...fm }; resizeTimeline(); } };
    img.src = `${base}/filmstrip.jpg`;
  }
  for (const i of (p.media && p.media.waves) || []) {
    fetch(`${base}/wave/${i}`).then(r => (r.ok ? r.arrayBuffer() : null)).then(b => {
      if (b && P() && P().id === p.id) { S.waves[i] = new Uint8Array(b); resizeTimeline(); }
    }).catch(() => {});
  }
  loadMusic();
}

function loadMusic() {
  const m = $("#music"), p = P();
  m.pause();
  if (p.music && p.music.file) { m.src = `/api/projects/${p.id}/media/music?v=${S.musicVer}`; m.loop = true; m.load(); }
  else { m.removeAttribute("src"); m.load(); }
}

/* Formulário da pré-edição (painel Automático). */
function resetAutoForm() {
  const p = P();
  const mode = S.modes[p.mode] ? p.mode : "free";
  const f = S.modes[mode].formats;
  S.auto = { mode, format: (f.find(x => x.key === p.format) || f[0]).key,
    duration: fmt(p.target_duration || (p.options || {}).duration || 60, 0) };
  for (const id of ["btnUndo", "btnRedo", "btnVersions", "btnExport"]) $(`#${id}`).disabled = p.status !== "ready";
}

function shortsPref() {
  const o = P().options || {};
  return { count: o.shorts_count ?? 3, tiktok60: !!o.tiktok60 };
}

async function rerunAuto(partsOnlyShorts = false, withBrief = null) {
  const p = P();
  if (!p || p.status !== "ready") return;
  let body;
  const pref = shortsPref();
  if (partsOnlyShorts) {
    const count = clamp(parseInt(($("#shortsCount") || {}).value, 10) || pref.count, 0, 8);
    const t60 = $("#shortsT60") ? $("#shortsT60").checked : pref.tiktok60;
    body = { mode: p.mode, format: p.format, duration: p.target_duration, shorts_count: count, tiktok60: t60, parts: ["shorts"] };
  } else {
    const d = parseTime(S.auto.duration);
    if (!(d > 0)) return toast("Duração inválida: use minutos:segundos (ex.: 10:00).", true);
    const fm = modeInfo(S.auto.mode).formats.find(x => x.key === S.auto.format);
    const what = `${modeInfo(S.auto.mode).label} · ${fm ? fm.label : ""} · ${fmt(d, 0)}` +
      (withBrief && withBrief.trim() ? ` · seguindo o pedido “${withBrief.trim()}”` : "");
    if (!confirm(`Refazer a pré-edição (${what})?\n\n` +
      "Os cortes atuais serão substituídos. Dá para voltar com Ctrl+Z ou em Versões. Os marcadores (M) entram na nova edição.")) return;
    body = { mode: S.auto.mode, format: S.auto.format, duration: d, shorts_count: pref.count, tiktok60: pref.tiktok60,
      captions_auto: !!(p.captions_auto || {}).enabled, captions_language: (p.captions_auto || {}).language || "pt" };
    if (withBrief !== null) body.brief = withBrief.trim().slice(0, 1000);
  }
  await flushSave();
  const before = snapshot();
  pause();
  showBusy(partsOnlyShorts ? "Refazendo os cortes verticais…" : "Refazendo a pré-edição…", 0.5);
  try {
    const q = await api("POST", `/api/projects/${p.id}/autoedit`, body);
    pushHist(before);
    if (partsOnlyShorts) {
      p.shorts = q.shorts;
      p.options = { ...(p.options || {}), shorts_count: body.shorts_count, tiktok60: body.tiktok60 };
      S.derived = null;
      if (S.seq !== "main" && !curShort()) selectSeq("main", false);
      updateSeqPicker();
    } else {
      for (const k of [...EDIT_KEYS, ...DERIVED_KEYS, "edit_version"]) if (k in q) p[k] = q[k];
      if (!q.brief_result) delete p.brief_result;
      p.subtitles_edited = !!q.subtitles_edited;
      for (const s2 of p.shorts || []) s2.captions_edited = !!s2.captions_edited;
      S.briefDraft = null;
      S.derived = null;
      S.seq = "main";
      clearSelection(false);
      resetAutoForm();
      updateColorFilter();
      updateSeqPicker();
      S.sv = { start: 0, span: 0 };
      resizeScreen();
      showBriefResult(p);
      for (const j of q.jobs || []) watchJob(j);
    }
    S.publish = null;
    hideBusy();
    changed({ save: false });
    seekOut(0);
    toast(partsOnlyShorts ? "Cortes verticais refeitos." : "Pré-edição refeita.");
  } catch (e) {
    hideBusy();
    toast(e.message, true);
  }
}

function selectSeq(id, render = true) {
  pause();
  hideExact();
  if (S.seq !== id) hideCmdReply();
  S.seq = id;
  if (S.seq !== "main" && !curShort()) S.seq = "main";
  clearSelection(false);
  S.pickZoom = S.drawMask = null;
  S.seqCache = null;
  S.T = 0;
  S.sv = { start: 0, span: 0 };
  updateSeqPicker();
  resizeScreen();
  if (render) renderPanels();
  drawTimeline();
  updateOutLen();
  seekOut(0);
}
function updateSeqPicker() {
  $("#btnSafe").classList.toggle("hidden", !curShort());
  const p = P(), el = $("#seqSel");
  el.innerHTML = `<option value="main">Vídeo principal (YouTube)</option>` + (p.shorts || []).map(s =>
    `<option value="${s.id}">${esc(platLabel(s.platform))}: ${esc(s.name || "corte")}</option>`).join("");
  el.value = S.seq;
  el.classList.toggle("short", S.seq !== "main");
}
