"use strict";
/* Thausem Editor — interface web (JavaScript puro, sem dependências).
 *
 * A prévia é desenhada num <canvas> a partir de um proxy leve do vídeo:
 * enquadramento (16:9, recorte/desfoque/facecam no vertical), kill feed,
 * zoom, cor aproximada, textos (gancho, legendas, contador de abates) e as
 * áreas cobertas pela interface dos apps. O botão "Quadro exato" pede ao
 * servidor o quadro renderizado de verdade.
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
  project: null, derived: null, seq: "main", sel: null, hist: [], fut: [], pre: null,
  playing: false, playMode: "edit", T: 0, pi: null, free: false, seqCache: null, raf: 0,
  view: { start: 0, span: 60 }, film: null, waves: {}, safe: true, compare: false,
  newMode: "lol", newFmt: null, file: null, upload: null,
  jobs: {}, jobSeen: {}, holdSave: 0, publish: null, thumbVer: 1, musicVer: 1,
  saveTimer: 0, saving: false, savingPromise: null, saveAgain: false, dirty: false, saveDerived: false,
  ccId: "cc", ccN: 0, topMode: "free", expSel: null, tab: "clips",
  wantSrc: null, seeking: false, drawPending: false, tlCache: null, drag: null, dragRow: null,
  selText: null, selSfx: null, selKind: null, pickZoom: null, logoImg: null, xf: null, frz: null, textHits: [], viewXf: null,
  textDrag: null, sbDrag: null, lastT: null, sfx: {},
};
const EDIT_KEYS = ["timeline", "shorts", "color", "audio", "export", "markers", "subtitles", "subtitles_edited", "texts",
  "sfx_marks", "logo"];
const DERIVED_KEYS = ["mode", "mode_label", "format", "format_label", "target_duration", "options", "curve",
  "events", "kills", "dead", "warnings", "color_auto", "color_look", "brief_result", "captions_auto"];
const PLATFORM_ORDER = ["tiktok", "reels", "shorts", "tiktok60"];

const P = () => S.project;
const srcDur = () => +P().source.duration || 0;
const video = () => $("#video");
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
const TR_DEF = { black: 0.4, flash: 0.3, dissolve: 0.5 };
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
    items.push({ clip: c, o0: t, o1: o, pieces });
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
function snapshot() { return { e: JSON.stringify(Object.fromEntries(EDIT_KEYS.map(k => [k, P()[k]]))), d: derived() }; }
function pushHist(snap) { S.hist.push(snap); if (S.hist.length > 150) S.hist.shift(); S.fut = []; }
function checkpoint() { pushHist(snapshot()); }
function restore(snap) {
  Object.assign(P(), JSON.parse(snap.e));
  if (snap.d !== derived()) { Object.assign(P(), snap.d); S.derived = snap.d; S.saveDerived = true; setupTopControls(); }
  if (S.seq !== "main" && !curShort()) S.seq = "main";
  if (S.sel && !selClip()) S.sel = null;
  S.pre = null;
  resizeScreen();
  changed();
}
function undo() { if (!S.hist.length) return toast("Nada para desfazer."); S.fut.push(snapshot()); restore(S.hist.pop()); }
function redo() { if (!S.fut.length) return toast("Nada para refazer."); S.hist.push(snapshot()); restore(S.fut.pop()); }

function saveSoon(delay = 700) {
  S.dirty = true;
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
    .then(r => applyServerCaptions(p, r))
    .catch(e => { S.dirty = true; if (body.derived) S.saveDerived = true; toast(`Não consegui salvar: ${e.message}`, true); })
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
    if (document.fonts) document.fonts.load("40px Anton").then(requestDraw).catch(() => {});
    $("#pathBox").classList.toggle("hidden", !info.allow_local_paths);
    $("#newCaps").disabled = !info.captions;
    if (!info.captions) {
      $("#newCaps").checked = false;
      $("#newCapsBox").title = "As legendas automáticas não estão instaladas neste servidor (pacote faster-whisper).";
      $("#newCapsBox").classList.add("muted");
    }
    $("#serverInfo").textContent = `Thausem ${info.version} · ${info.ffmpeg} · vídeo: ${info.encoder} · ` +
      `legendas automáticas: ${info.captions ? `sim (${info.whisper_model})` : "não instaladas"} · ` +
      `comandos: ${info.ai && info.ai.available ? "entendedor local + IA opcional (Claude)" : "entendedor local (sem internet)"} · envio até ${info.max_upload_gb} GB`;
    renderHomeCards();
    route();
  } catch (e) {
    toast(e.message, true, 8000);
  }
}

function route() {
  const m = location.hash.match(/p=([a-f0-9]{8,32})/);
  if (m) openProject(m[1]); else showHome();
}
function setRoute(hash) {
  const want = hash || location.pathname;
  if ((location.hash || "") !== (hash || "")) history.pushState(null, "", want);
}

function hideSections() {
  for (const id of ["login", "home", "editor"]) $(`#${id}`).classList.add("hidden");
  $("#topControls").classList.add("hidden");
  $("#projName").classList.add("hidden");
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
  const v = video();
  v.removeAttribute("src"); v.load();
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
  cs2: ["frag movie de 2 minutos", "só os aces e 4Ks", "câmera lenta nos abates", "flash entre os cortes",
    "3 cortes de 30 segundos", "só para TikTok e Reels"],
};
const BRIEF_PH = {
  free: "Ex.: vídeo de 5 minutos com os melhores momentos, tira as partes paradas e legenda em português",
  lol: "Ex.: vídeo de 8 minutos só com as teamfights, guarda o melhor pro final, legenda em português e 2 cortes por plataforma",
  cs2: "Ex.: frag movie de 2 minutos só com os aces e 4Ks, câmera lenta nos abates e flash entre os cortes",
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
function showBriefResult(p) {
  const r = p.brief_result;
  if (!r || !r.text) return;
  S.briefShown = S.briefShown || {};
  const key = `${p.id}:${r.at}`;
  if (S.briefShown[key]) return;
  S.briefShown[key] = true;
  const el = $("#cmdReply");
  el.className = `cmd-reply ${(r.failed || []).length || (r.unknown || []).length ? "info" : ""}`;
  el.innerHTML = `<button class="x" type="button" data-cmdclose title="Fechar">✕</button>` +
    `<div><b>Seu pedido:</b> “${esc(r.text)}”</div>${briefHtml(r, { suggest: false })}` +
    `<div class="meta">Tudo continua editável · Ctrl+Z desfaz · mude o pedido na aba Cortes</div>`;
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
  Object.assign(S, { project: p, derived: null, seq: "main", sel: null, hist: [], fut: [], pre: null, T: 0, pi: null,
    free: false, seqCache: null, publish: null, expSel: null, film: null, waves: {}, dirty: false, saveDerived: false });
  hideSections();
  $("#editor").classList.remove("hidden");
  $("#projName").classList.remove("hidden");
  $("#projName").value = p.name || "";
  $("#topControls").classList.remove("hidden");
  if (p.status !== "ready") {
    setupTopControls();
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
  p.color = p.color || { ...S.neutral };
  p.subtitles_edited = !!p.subtitles_edited;
  for (const s of p.shorts) s.captions_edited = !!s.captions_edited;
  p.captions_auto = p.captions_auto || { enabled: false, language: "pt" };
  S.derived = null;
  S.selText = S.selSfx = S.pickZoom = null;
  hideCmdReply();
  renderCmdChips();
  showBriefResult(p);
  S.xf = null;
  loadLogo();
  setupTopControls();
  loadMedia();
  S.view = { start: 0, span: srcDur() || 60 };
  $("#tlZoom").value = 0;
  $("#tlScroll").value = 0;
  updateColorFilter();
  updateSeqBadge();
  resizeScreen();
  resizeTimeline();
  renderPanels();
  updateOutLen();
  for (const j of p.jobs || []) watchJob(j);
  seekOut(0);
}

function loadMedia() {
  const p = P(), base = `/api/projects/${p.id}/media`;
  const v = video();
  v.src = `${base}/video?v=${p.media && p.media.proxy ? "proxy" : "source"}`;
  v.load();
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

function setupTopControls() {
  const p = P();
  S.topMode = p.mode || "free";
  $("#modeSeg").innerHTML = S.modeList.map(m =>
    `<button data-k="${m.key}" class="${m.key === S.topMode ? "on" : ""}" title="${esc(m.label)}">${esc(m.short_label)}</button>`).join("");
  fillFmtSel(p.format);
  $("#targetInput").value = fmt(p.target_duration || (p.options || {}).duration || 60, 0);
  const ready = p.status === "ready";
  for (const id of ["btnAuto", "btnUndo", "btnRedo"]) $(`#${id}`).disabled = !ready;
}
function fillFmtSel(sel) {
  const mode = S.modes[S.topMode] || S.modes.free;
  $("#fmtSel").innerHTML = mode.formats.map(f =>
    `<option value="${f.key}" ${f.key === sel ? "selected" : ""}>${esc(f.label)} (${rangeLabel(f.min_s, f.max_s)})</option>`).join("");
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
    const d = parseTime($("#targetInput").value);
    if (!(d > 0)) return toast("Duração inválida: use minutos:segundos (ex.: 10:00).", true);
    const fmtLabel = $("#fmtSel").selectedOptions[0] ? $("#fmtSel").selectedOptions[0].textContent : "";
    const stored = ((p.options || {}).brief || "").trim();
    const what = withBrief !== null ? (withBrief.trim() ? `seguindo o pedido “${withBrief.trim()}”` : "sem pedido")
      : `${modeInfo(S.topMode).label} · ${fmtLabel} · ${fmt(d, 0)}${stored ? " · seguindo o seu pedido" : ""}`;
    if (!confirm(`Refazer a pré-edição (${what})?\n\n` +
      "Os cortes atuais serão substituídos. Dá para voltar com Ctrl+Z. Os marcadores (M) entram na nova edição.")) return;
    body = { mode: S.topMode, format: $("#fmtSel").value, duration: d, shorts_count: pref.count, tiktok60: pref.tiktok60,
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
    } else {
      for (const k of [...EDIT_KEYS, ...DERIVED_KEYS, "edit_version"]) if (k in q) p[k] = q[k];
      if (!q.brief_result) delete p.brief_result;
      p.subtitles_edited = !!q.subtitles_edited;
      for (const s2 of p.shorts || []) s2.captions_edited = !!s2.captions_edited;
      S.briefDraft = null;
      S.derived = null;
      S.seq = "main"; S.sel = null;
      setupTopControls();
      updateColorFilter();
      updateSeqBadge();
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
  S.seq = id;
  if (S.seq !== "main" && !curShort()) S.seq = "main";
  S.sel = null;
  S.selText = S.selSfx = S.pickZoom = null;
  S.xf = null;
  S.seqCache = null;
  S.T = 0;
  updateSeqBadge();
  renderCmdChips();
  resizeScreen();
  if (render) renderPanels();
  drawTimeline();
  updateOutLen();
  seekOut(0);
}
function updateSeqBadge() {
  const sh = curShort(), b = $("#seqBadge");
  b.textContent = sh ? `${platLabel(sh.platform)} · ${sh.name || "corte"}` : "Vídeo principal (YouTube)";
  b.classList.toggle("short", !!sh);
}

/* ---------------------------------------------------------- reprodução */
function setVideoTime(t) {
  const v = video();
  t = clamp(t, 0, srcDur());
  if (S.playing) { S.wantSrc = null; v.currentTime = t; return; }
  S.wantSrc = t;
  if (S.seeking) return;
  if (Math.abs(v.currentTime - t) < 0.0005 && v.readyState >= 2) { S.wantSrc = null; requestDraw(); return; }
  S.seeking = true;
  v.currentTime = t;
}

function seekOut(T) {
  if (!P() || P().status !== "ready") return;
  hideExact();
  const items = seqItems();
  S.T = clamp(T, 0, Math.max(0, seqTotal(items) - 1e-3));
  S.free = false;
  const loc = locate(S.T);
  if (!loc) { S.pi = null; updateTC(); requestDraw(); drawPlayhead(); return; }
  S.pi = { i: loc.i, j: loc.j };
  setVideoTime(loc.src);
  if (S.playing) { applyPiece(); syncFreeze(); }
  S.lastT = null;
  updateTC();
  requestDraw();
  drawPlayhead();
}

function seekSrc(t, keepFree = false) {
  t = clamp(t, 0, srcDur());
  hideExact();
  if (S.playMode === "edit" && !keepFree) {
    const outs = [];
    for (const it of seqItems()) {
      const r = srcToOutInClip(it.clip, t);
      if (r !== null) outs.push(it.o0 + r);
    }
    if (outs.length) {
      seekOut(outs.reduce((a, b) => (Math.abs(b - S.T) < Math.abs(a - S.T) ? b : a)));
      return;
    }
    if (S.playing) pause();
  }
  S.free = S.playMode === "edit";
  setVideoTime(t);
  updateTC();
  requestDraw();
  drawPlayhead();
}

/* Depois de uma edição, mantém o cursor no mesmo ponto da saída. */
function syncPosition() {
  if (!P() || P().status !== "ready") return;
  if (S.playMode !== "edit" || S.free) { requestDraw(); return; }
  const items = seqItems();
  if (!items.length) { S.pi = null; requestDraw(); updateTC(); return; }
  S.T = clamp(S.T, 0, Math.max(0, seqTotal(items) - 1e-3));
  const loc = locate(S.T);
  S.pi = { i: loc.i, j: loc.j };
  if (!S.playing) setVideoTime(loc.src);
  else applyPiece();
  updateTC();
  requestDraw();
}

function currentPiece() {
  if (!S.pi) return null;
  const it = seqItems()[S.pi.i];
  return it ? it.pieces[S.pi.j] : null;
}

function syncFreeze() {
  const pc = currentPiece(), v = video();
  if (!S.playing || !pc) return;
  if (pc.freeze) {
    if (!v.paused) v.pause();
    S.frz = performance.now() / 1000 - clamp(S.T - pc.o0, 0, pc.o1 - pc.o0);
  } else {
    S.frz = null;
    if (v.paused) v.play().catch(() => {});
  }
}

function applyPiece() {
  const pc = currentPiece(), v = video();
  if (!pc || pc.freeze) return;
  const rate = clamp(pc.speed, 0.0625, 16);
  if (Math.abs(v.playbackRate - rate) > 1e-3) v.playbackRate = rate;
  const keep = !(pc.speed < 1 && exportCfg().slowmo_audio === "pitch");
  if ("preservesPitch" in v) v.preservesPitch = keep;
  else if ("webkitPreservesPitch" in v) v.webkitPreservesPitch = keep;
}

function play() {
  if (!P() || P().status !== "ready") return;
  const v = video();
  hideExact();
  if (S.playMode === "edit") {
    const items = seqItems();
    if (!items.length) return toast("Nenhum clipe ativo nesta sequência.");
    if (S.free) {
      const t = v.currentTime;
      const next = items.find(it => it.clip.start >= t - 0.01);
      seekOut(next ? next.o0 : 0);
    } else if (S.T >= seqTotal(items) - 0.05) seekOut(0);
    applyPiece();
  } else {
    v.playbackRate = 1;
    if ("preservesPitch" in v) v.preservesPitch = true;
  }
  S.playing = true;
  S.wantSrc = null;
  S.lastT = null;
  const pc0 = S.playMode === "edit" ? currentPiece() : null;
  if (pc0 && pc0.freeze) syncFreeze();
  else v.play().catch(err => { S.playing = false; updatePlayBtn(); if (err.name !== "AbortError") toast(`Não consegui tocar: ${err.message}`, true); });
  updatePlayBtn();
  cancelAnimationFrame(S.raf);
  S.raf = requestAnimationFrame(loop);
}

function pause() {
  const v = video();
  S.playing = false;
  S.frz = null;
  if (v && !v.paused) v.pause();
  const m = $("#music");
  if (m && !m.paused) m.pause();
  cancelAnimationFrame(S.raf);
  updatePlayBtn();
}
function togglePlay() { if (S.playing) pause(); else play(); }
function updatePlayBtn() { $("#btnPlay").textContent = S.playing ? "❚❚" : "▶"; }

function loop() {
  if (!S.playing) return;
  const v = video();
  if (S.playMode === "edit" && S.pi) {
    const items = seqItems();
    let it = items[S.pi.i], pc = it && it.pieces[S.pi.j];
    if (!pc) { pause(); return; }
    const now = performance.now() / 1000;
    if (pc.freeze && S.frz == null) S.frz = now - clamp(S.T - pc.o0, 0, pc.o1 - pc.o0);
    const done = pc.freeze ? now - S.frz >= pc.o1 - pc.o0 : (v.currentTime >= pc.end - 0.012 || v.ended);
    if (done) {
      let i = S.pi.i, j = S.pi.j + 1;
      if (j >= it.pieces.length) { i++; j = 0; }
      if (i >= items.length) {
        S.T = seqTotal(items);
        pause();
        seekOut(Math.max(0, S.T - 0.05));
        return;
      }
      const np = items[i].pieces[j];
      S.pi = { i, j };
      S.frz = null;
      if (np.freeze) {
        if (!v.paused) v.pause();
        if (Math.abs(v.currentTime - np.start) > 0.03) v.currentTime = np.start;
        S.frz = now;
      } else {
        if (Math.abs(np.start - v.currentTime) > 0.05) v.currentTime = np.start;
        if (v.paused) v.play().catch(() => {});
      }
      applyPiece();
      it = items[i]; pc = np;
    }
    S.T = pc.freeze ? pc.o0 + clamp(now - S.frz, 0, pc.o1 - pc.o0)
      : pc.o0 + clamp(v.currentTime - pc.start, 0, pc.end - pc.start) / pc.speed;
    sfxTick(S.lastT, S.T);
    S.lastT = S.T;
    syncMusic();
  } else if (v.ended) {
    pause();
  }
  followPlayhead();
  drawScreen();
  drawPlayhead();
  updateTC();
  S.raf = requestAnimationFrame(loop);
}

function syncMusic() {
  const m = $("#music"), p = P();
  if (!p.music || !m.getAttribute("src") || S.playMode !== "edit") return;
  const vol = clamp(num(p.audio.music_volume, 0.22) * 1.6, 0, 1);
  m.volume = vol;
  const dur = m.duration || p.music.duration || 0;
  if (!dur || vol <= 0) { if (!m.paused) m.pause(); return; }
  const want = (num(p.audio.music_offset, 0) + S.T) % dur;
  if (m.paused) { m.currentTime = want; m.play().catch(() => {}); }
  else if (Math.abs(m.currentTime - want) > 0.25) m.currentTime = want;
}

function jumpClip(dir) {
  pause();
  const items = seqItems();
  if (S.playMode === "edit" && items.length) {
    let i = S.pi && !S.free ? S.pi.i : 0;
    if (dir < 0 && S.pi && S.T - items[i].o0 > 0.3) seekOut(items[i].o0);
    else seekOut(items[clamp(i + dir, 0, items.length - 1)].o0);
    return;
  }
  const t = video().currentTime;
  const starts = curClips().map(c => c.start).sort((a, b) => a - b);
  const target = dir > 0 ? starts.find(s => s > t + 0.05) : [...starts].reverse().find(s => s < t - 0.05);
  if (target !== undefined) seekSrc(target, true);
}

function frameRate() {
  const f = num(P()?.source?.fps, 30);
  return f > 1 ? Math.min(f, 240) : 30;
}

function step(sec) {
  pause();
  if (S.playMode === "edit" && !S.free) seekOut(S.T + sec);
  else seekSrc(video().currentTime + sec, true);
}

function updateTC() {
  const v = video();
  let txt;
  if (S.playMode === "source") txt = `${fmt(v.currentTime)} · original`;
  else if (S.free) txt = `${fmt(v.currentTime)} · fora dos cortes`;
  else txt = `${fmt(S.T)} / ${fmt(seqTotal())}`;
  $("#tc").textContent = txt;
}

function updateOutLen() {
  if (!P() || P().status !== "ready") { $("#outLen").textContent = ""; return; }
  const total = seqTotal(), sh = curShort();
  let ok, target;
  if (sh) {
    const r = shortRule(sh);
    ok = total >= r.min - 0.5 && total <= r.max + 0.5;
    target = `${r.min}–${r.max} s`;
  } else {
    const td = +P().target_duration || 0;
    ok = Math.abs(total - td) <= Math.max(1.5, td * 0.02);
    target = fmt(td, 0);
  }
  $("#outLen").innerHTML = `Final <b class="${ok ? "ok" : "warn"}">${fmt(total)}</b> · alvo ${target}`;
}

/* -------------------------------------------------------------- exato */
async function exactFrame() {
  if (!P() || P().status !== "ready") return;
  if (S.playMode !== "edit" || S.free || !S.pi) return toast("O quadro exato mostra a edição: ponha o cursor dentro de um clipe.");
  pause();
  await flushSave();
  const img = $("#exact"), cv = $("#screen");
  const w = Math.min(1920, Math.max(320, cv.width));
  $("#btnExact").classList.add("on");
  $("#btnExact").textContent = "Gerando…";
  img.onload = () => { $("#btnExact").textContent = "Quadro exato"; img.classList.remove("hidden"); };
  img.onerror = () => { $("#btnExact").textContent = "Quadro exato"; $("#btnExact").classList.remove("on"); toast("Não consegui gerar o quadro exato.", true); };
  img.src = `/api/projects/${P().id}/still?target=${enc(S.seq)}&t=${S.T.toFixed(3)}&w=${w}&_=${Date.now()}`;
}
function hideExact() {
  const img = $("#exact");
  if (!img.classList.contains("hidden")) img.classList.add("hidden");
  $("#btnExact").classList.remove("on");
}

/* ---------------------------------------------------------------- cor */
function updateColorFilter() {
  if (!P()) return;
  const c = { ...S.neutral, ...(P().color || {}) };
  const b0 = clamp(num(c.black), 0, 0.3);
  let w0 = clamp(num(c.white, 1), 0.6, 1);
  if (w0 - b0 < 0.3) w0 = b0 + 0.3;
  const con = clamp(num(c.contrast, 1), 0.3, 2.5), br = clamp(num(c.brightness), -0.5, 0.5);
  const gam = clamp(num(c.gamma, 1), 0.3, 3), sat = clamp(num(c.saturation, 1), 0, 3);
  const vib = clamp(num(c.vibrance), -2, 2), temp = clamp(num(c.temperature), -1, 1), tint = clamp(num(c.tint), -1, 1);
  const k = 1 / (w0 - b0), A = k * con, B = -b0 * k * con - 0.5 * con + 0.5 + br;
  // Níveis/contraste/brilho só na luminância (como o lutyuv do render):
  // R' = R + (A-1)·Y + B, com Y = 0.2126R + 0.7152G + 0.0722B.
  const a1 = A - 1, row = d => [0.2126, 0.7152, 0.0722].map((w, i) => (w * a1 + (i === d ? 1 : 0)).toFixed(5)).join(" ") + ` 0 ${B.toFixed(5)}`;
  $("#ccLuma").setAttribute("values", `${row(0)}  ${row(1)}  ${row(2)}  0 0 0 1 0`);
  for (const f of $$("#ccGamma > *")) { f.setAttribute("amplitude", "1"); f.setAttribute("exponent", (1 / gam).toFixed(5)); f.setAttribute("offset", "0"); }
  $("#ccSat").setAttribute("values", Math.max(0, sat * (1 + 0.3 * vib)).toFixed(4));
  const r = 1 + 0.10 * temp + 0.03 * tint, g = 1 - 0.06 * tint, b = 1 - 0.10 * temp + 0.03 * tint;
  $("#ccTemp").setAttribute("values", `${r.toFixed(4)} 0 0 0 0  0 ${g.toFixed(4)} 0 0 0  0 0 ${b.toFixed(4)} 0 0  0 0 0 1 0`);
  // Um id novo força o navegador a reler o filtro no canvas.
  S.ccN += 1;
  S.ccId = `cc${S.ccN}`;
  $("filter", $("svg")).id = S.ccId;
  requestDraw();
}

function combineColor(auto, look) {
  const lim = { gamma: [0.8, 1.4], contrast: [0.9, 1.3], saturation: [0.8, 1.5] };
  const out = { ...look };
  out.black = auto.black ?? look.black ?? 0;
  out.white = auto.white ?? look.white ?? 1;
  for (const [k, [lo, hi]] of Object.entries(lim)) out[k] = +clamp((look[k] ?? 1) * (auto[k] ?? 1), lo, hi).toFixed(3);
  return out;
}

/* --------------------------------------------------------------- prévia */
const EM = 2048 / 3550, ASC = 2876 / 3550;   // métricas da Anton (libass usa ascent+descent)
const blurCanvas = document.createElement("canvas");

function mainCanvas() {
  const src = P().source, ex = exportCfg();
  const sw = +src.width || 1920, sh = +src.height || 1080, aspect = sw / Math.max(1, sh);
  const even = x => Math.max(2, Math.round(x / 2) * 2);
  let H = ex.resolution === "auto" || !ex.resolution ? (sh >= 1440 ? 1440 : sh >= 900 ? 1080 : 720) : +ex.resolution;
  H = clamp(H, 360, 2160);
  const W = even(H * 16 / 9);
  const fit = ex.fit || "auto";
  if (fit === "auto") {
    if (Math.abs(aspect - 16 / 9) < 0.03) return { W, H, mode: "scale" };
    if (aspect > 16 / 9) return { W: even(H * Math.min(aspect, 2.4)), H, mode: aspect <= 2.4 ? "scale" : "fill" };
    return { W, H, mode: "fitblur" };
  }
  return { W, H, mode: ["fill", "fit", "stretch"].includes(fit) ? fit : "scale" };
}

function resizeScreen() {
  const cv = $("#screen"), vw = $("#viewer");
  const aw = vw.clientWidth - 16, ah = vw.clientHeight - 16;
  if (aw <= 10 || ah <= 10) return;
  const sh = P() && P().status === "ready" ? curShort() : null;
  let asp = 16 / 9;
  if (sh) asp = 9 / 16;
  else if (P() && P().source && P().source.width) { const m = mainCanvas(); asp = m.W / m.H; }
  let w = aw, h = aw / asp;
  if (h > ah) { h = ah; w = ah * asp; }
  cv.style.width = `${Math.round(w)}px`;
  cv.style.height = `${Math.round(h)}px`;
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const iw = Math.min(sh ? 1080 : 1920, Math.round(w * dpr));
  cv.width = iw;
  cv.height = Math.round(iw / asp);
  const ex = $("#exact");
  ex.style.width = cv.style.width;
  ex.style.height = cv.style.height;
  requestDraw();
}

function requestDraw() {
  if (S.drawPending) return;
  S.drawPending = true;
  requestAnimationFrame(() => { S.drawPending = false; if (!S.playing) { drawScreen(); drawPlayhead(); } });
}

function drawBlurBg(ctx, v, W, H) {
  const w = Math.max(16, Math.round(W / 6)), h = Math.max(16, Math.round(H / 6));
  if (blurCanvas.width !== w || blurCanvas.height !== h) { blurCanvas.width = w; blurCanvas.height = h; }
  const o = blurCanvas.getContext("2d");
  const vw = v.videoWidth, vh = v.videoHeight, k = Math.max(w / vw, h / vh) * 1.12;
  o.filter = CAN_FILTER ? `blur(${(w * 0.037).toFixed(2)}px) brightness(0.88) saturate(1.15)` : "none";
  o.drawImage(v, (w - vw * k) / 2, (h - vh * k) / 2, vw * k, vh * k);
  o.filter = "none";
  ctx.drawImage(blurCanvas, 0, 0, W, H);
}

function drawMainFrame(ctx, v, W, H) {
  const m = mainCanvas(), vw = v.videoWidth, vh = v.videoHeight;
  if (m.mode === "scale" || m.mode === "stretch") { ctx.drawImage(v, 0, 0, W, H); return; }
  if (m.mode === "fill") { const k = Math.max(W / vw, H / vh); ctx.drawImage(v, (W - vw * k) / 2, (H - vh * k) / 2, vw * k, vh * k); return; }
  if (m.mode === "fitblur") drawBlurBg(ctx, v, W, H);
  const k = Math.min(W / vw, H / vh);
  ctx.drawImage(v, (W - vw * k) / 2, (H - vh * k) / 2, vw * k, vh * k);
}

function cropBox(sw, sh, aspect, cx, cz) {
  const cw = Math.min(sw, Math.min(sw, sh * aspect) / cz), ch = Math.min(sh, cw / aspect);
  return { x: (sw - cw) * cx, y: (sh - ch) / 2, w: cw, h: ch };
}

function verticalGeo(sh, W, H, vw, vh) {
  let layout = sh.layout || "crop";
  const fc = sh.facecam;
  if (layout === "split" && !(fc && fc.w > 0.02 && fc.h > 0.02)) layout = "crop";
  const geo = { layout, cx: clamp(num(sh.crop_x, 0.5), 0, 1), cz: clamp(num(sh.crop_zoom, 1), 1, 3) };
  if (layout === "blur") {
    const fgw = W * geo.cz, fgh = Math.min(H, fgw * vh / vw);
    geo.fgY = (H - fgh) / 2;
  } else if (layout === "split") {
    geo.topH = Math.round(H * clamp(num(sh.split_ratio, 0.38), 0.25, 0.5));
  }
  return geo;
}

function drawShortFrame(ctx, v, W, H, sh) {
  const vw = v.videoWidth, vh = v.videoHeight;
  const geo = verticalGeo(sh, W, H, vw, vh);
  if (geo.layout === "blur") {
    drawBlurBg(ctx, v, W, H);
    const fgw = W * geo.cz, k = fgw / vw, fgh = vh * k;
    const ow = Math.min(fgw, W), oh = Math.min(fgh, H);
    const ox = (fgw - ow) * geo.cx, oy = (fgh - oh) / 2;
    ctx.drawImage(v, ox / k, oy / k, ow / k, oh / k, (W - ow) / 2, (H - oh) / 2, ow, oh);
  } else if (geo.layout === "split") {
    const fc = sh.facecam, topH = geo.topH, botH = H - topH;
    const fx = fc.x * vw, fy = fc.y * vh;
    const fw = Math.max(4, Math.min(vw - fx, fc.w * vw)), fh = Math.max(4, Math.min(vh - fy, fc.h * vh));
    const k = Math.max(W / fw, topH / fh), cw = W / k, chh = topH / k;
    ctx.drawImage(v, fx + (fw - cw) / 2, fy + (fh - chh) / 2, cw, chh, 0, 0, W, topH);
    const b = cropBox(vw, vh, W / botH, geo.cx, geo.cz);
    ctx.drawImage(v, b.x, b.y, b.w, b.h, 0, topH, W, botH);
  } else {
    const b = cropBox(vw, vh, W / H, geo.cx, geo.cz);
    ctx.drawImage(v, b.x, b.y, b.w, b.h, 0, 0, W, H);
  }
  return geo;
}

function regionRect(r, width, height) {
  const wref = height * 16 / 9;
  let w = r.w * wref, x;
  if (r.anchor === "right") x = width - (1 - r.x) * wref;
  else if (r.anchor === "left") x = r.x * wref;
  else x = width / 2 + (r.x - 0.5) * wref;
  x = clamp(x, 0, width - 4);
  w = clamp(w, 4, width - x);
  const y = clamp(r.y * height, 0, height - 4), h = clamp(r.h * height, 4, height - y);
  return { x, y, w, h };
}

function drawHud(ctx, v, W, H, sh, geo) {
  if (!sh.hud) return;
  const r = (modeInfo().regions || []).find(x => x.role === "killfeed");
  if (!r) return;
  const rr = regionRect(r, v.videoWidth, v.videoHeight);
  const plat = S.platforms[sh.platform] || {};
  const bw = W * 0.56, bh = bw * rr.h / Math.max(1, rr.w), margin = W * 0.03, bx = W - bw - margin;
  let by;
  if (geo.layout === "split") by = geo.topH + margin;
  else if (geo.layout === "blur" && geo.fgY - bh - margin >= H * (plat.safe_top ?? 0.1)) by = geo.fgY - bh - margin;
  else by = H * 0.27;
  const pad = 4 * W / 1080;
  ctx.fillStyle = "rgba(0,0,0,0.55)";
  ctx.fillRect(bx - pad, by - pad, bw + 2 * pad, bh + 2 * pad);
  ctx.drawImage(v, rr.x, rr.y, rr.w, rr.h, bx, by, bw, bh);
}

function textBox(W, H, plat) {
  if (H >= W) {
    const side = W * 0.07;
    return { top: H * ((plat.safe_top ?? 0.08) + 0.035), bottom: H * ((plat.safe_bottom ?? 0.15) + 0.07), side,
      right: W * (plat.safe_right ?? 0) + side, hook: W * 0.125, cap: W * 0.10, call: W * 0.20 };
  }
  return { top: H * 0.06, bottom: H * 0.08, side: W * 0.08, right: W * 0.08, hook: H * 0.09, cap: H * 0.062, call: H * 0.14 };
}

function setFont(ctx, size, spacing) {
  ctx.font = `${(size * EM).toFixed(1)}px Anton, Impact, "Arial Narrow", sans-serif`;
  if ("letterSpacing" in ctx) ctx.letterSpacing = `${spacing.toFixed(1)}px`;
}

/* Quebra em linhas equilibradas (como o modo de quebra padrão do ASS). */
function wrapWords(ctx, words, maxW) {
  const sp = ctx.measureText(" ").width;
  const ws = words.map(w => ctx.measureText(w.text).width);
  const width = (a, b) => ws.slice(a, b).reduce((s, x) => s + x, 0) + sp * Math.max(0, b - a - 1);
  if (width(0, words.length) <= maxW || words.length < 2) return [words];
  let best = 1, bestW = Infinity;
  for (let k = 1; k < words.length; k++) {
    const m = Math.max(width(0, k), width(k, words.length));
    if (m < bestW) { bestW = m; best = k; }
  }
  if (bestW <= maxW) return [words.slice(0, best), words.slice(best)];
  const lines = [];
  let cur = [], cw = 0;
  words.forEach((w, i) => {
    const add = (cur.length ? sp : 0) + ws[i];
    if (cur.length && cw + add > maxW) { lines.push(cur); cur = []; cw = 0; }
    cw += (cur.length ? sp : 0) + ws[i];
    cur.push(w);
  });
  if (cur.length) lines.push(cur);
  return lines;
}

/* Texto com contorno e sombra, palavra a palavra (cada uma com sua cor). */
function drawLine(ctx, words, cx, baseline, o) {
  const sp = ctx.measureText(" ").width;
  const ws = words.map(w => ctx.measureText(w.text).width);
  const total = ws.reduce((a, b) => a + b, 0) + sp * (words.length - 1);
  const x0 = cx - total / 2;
  ctx.lineJoin = "round";
  ctx.textAlign = "left";
  ctx.textBaseline = "alphabetic";
  const pass = fn => { let x = x0; words.forEach((w, i) => { fn(w, x); x += ws[i] + sp; }); };
  if (o.shadow > 0) {
    ctx.fillStyle = ctx.strokeStyle = `rgba(0,0,0,${(o.shadowAlpha ?? 0.41) * (o.alpha ?? 1)})`;
    if (o.outline > 0) ctx.lineWidth = o.outline * 2;
    pass((w, x) => { if (o.outline > 0) ctx.strokeText(w.text, x + o.shadow, baseline + o.shadow); ctx.fillText(w.text, x + o.shadow, baseline + o.shadow); });
  }
  if (o.outline > 0) {
    ctx.strokeStyle = `rgba(0,0,0,${o.alpha ?? 1})`;
    ctx.lineWidth = o.outline * 2;
    pass((w, x) => ctx.strokeText(w.text, x, baseline));
  }
  ctx.globalAlpha = o.alpha ?? 1;
  pass((w, x) => { ctx.fillStyle = w.color || o.fill || "#fff"; ctx.fillText(w.text, x, baseline); });
  ctx.globalAlpha = 1;
}

function drawText(ctx, words, size, o) {
  // o: {anchor: "top"|"bottom"|"center", x, y, maxW, outline, shadow, spacing, scale, alpha}
  setFont(ctx, size, o.spacing || 0);
  const lines = wrapWords(ctx, words, o.maxW);
  const n = lines.length;
  let topY;
  if (o.anchor === "top") topY = o.y;
  else if (o.anchor === "bottom") topY = o.y - n * size;
  else topY = o.y - n * size / 2;
  const sc = o.scale || 1;
  ctx.save();
  if (Math.abs(sc - 1) > 1e-3) {
    const ay = o.anchor === "top" ? topY : o.anchor === "bottom" ? topY + n * size : o.y;
    ctx.translate(o.x, ay); ctx.scale(sc, sc); ctx.translate(-o.x, -ay);
  }
  lines.forEach((ln, i) => drawLine(ctx, ln, o.x, topY + i * size + ASC * size, o));
  ctx.restore();
}

function upperWords(text) { return String(text || "").toUpperCase().split(/\s+/).filter(Boolean); }

function drawCaptions(ctx, W, H, caps, T, vertical, plat) {
  const tb = textBox(W, H, plat);
  const cap = caps.find(c => c.start <= T && T < c.end);
  if (!cap) return;
  const size = tb.cap;
  let words;
  if (vertical && cap.words && cap.words.length > 1) {
    let j = 0;
    cap.words.forEach((w, i) => { if (w.start <= T) j = i; });
    words = cap.words.map((w, i) => ({ text: String(w.text).toUpperCase(), color: i === j ? "#FFE500" : "#FFFFFF" }));
  } else {
    words = (vertical ? upperWords(cap.text) : String(cap.text || "").split(/\s+/).filter(Boolean)).map(t => ({ text: t }));
  }
  if (!words.length) return;
  const left = tb.side, right = W - tb.right;
  drawText(ctx, words, size, { anchor: "bottom", x: (left + right) / 2, y: H - tb.bottom, maxW: right - left,
    outline: Math.max(4, Math.floor(size / 13)) , shadow: Math.max(2, Math.floor(size / 30)), spacing: 1 });
}

function calloutTimes() {
  const kills = P().kills || [];
  const ownOnly = P().mode === "cs2" && kills.some(k => k.own);
  const times = [];
  for (const it of seqItems()) for (const k of kills) {
    if (ownOnly && !k.own) continue;
    const r = srcToOutInClip(it.clip, k.t);
    if (r !== null) times.push(it.o0 + r);
  }
  times.sort((a, b) => a - b);
  const labels = { 2: "2K", 3: "3K", 4: "4K", 5: "ACE" };
  const out = [];
  let n = 0, last = -99;
  for (const t of times) {
    if (t - last < 0.5) continue;
    n = t - last <= 30 ? n + 1 : 1;
    last = t;
    if (n >= 2) out.push([t, labels[n] || "ACE"]);
  }
  return out;
}

function popScale(ms, from, peak, t1, t2) {
  if (ms <= t1) return from + (peak - from) * (ms / t1);
  if (ms <= t2) return peak + (1 - peak) * ((ms - t1) / (t2 - t1));
  return 1;
}

function drawShortOverlay(ctx, W, H, sh, T) {
  const plat = S.platforms[sh.platform] || {};
  const tb = textBox(W, H, plat);
  const k = W / 1080;
  const hook = upperWords(sh.hook_text);
  const secs = num(sh.hook_seconds, 2.5);
  if (hook.length && T < secs) {
    const ms = T * 1000, fadeOut = clamp((secs - T) / 0.18, 0, 1);
    drawText(ctx, hook.map(t => ({ text: t })), tb.hook, { anchor: "top", x: W / 2, y: tb.top, maxW: W - 2 * tb.side,
      outline: Math.max(4, Math.floor(tb.hook / 14)), shadow: Math.max(2, Math.floor(tb.hook / 30)), spacing: k,
      scale: popScale(ms, 0.85, 1.06, 140, 260), alpha: fadeOut });
  }
  if (sh.captions_enabled !== false && (sh.captions || []).length) drawCaptions(ctx, W, H, sh.captions, T, true, plat);
  if (sh.callouts && (P().kills || []).length) {
    for (const [t, label] of calloutTimes()) {
      if (T >= t && T < t + 1.1) {
        const ms = (T - t) * 1000;
        const alpha = Math.min(clamp(ms / 40, 0, 1), clamp((1100 - ms) / 220, 0, 1));
        const size = tb.call;
        ctx.save();
        drawText(ctx, [{ text: label, color: "#FFD700" }], size, { anchor: "center", x: W / 2, y: H * 0.60, maxW: W,
          outline: Math.max(5, Math.floor(size / 12)), shadow: Math.max(2, Math.floor(size / 28)), spacing: 2 * k,
          scale: popScale(ms, 0.7, 1.15, 120, 240), alpha });
        ctx.restore();
      }
    }
  }
}

function drawSafe(ctx, W, H, platform) {
  const p = S.platforms[platform] || {};
  const t = (p.safe_top || 0) * H, b = (p.safe_bottom || 0) * H, r = (p.safe_right || 0) * W;
  ctx.save();
  ctx.fillStyle = "rgba(255,70,70,0.12)";
  ctx.fillRect(0, 0, W, t);
  ctx.fillRect(0, H - b, W, b);
  ctx.fillRect(W - r, t, r, H - t - b);
  ctx.setLineDash([W / 90, W / 120]);
  ctx.strokeStyle = "rgba(255,120,120,0.75)";
  ctx.lineWidth = Math.max(1, W / 540);
  ctx.beginPath();
  ctx.moveTo(0, t); ctx.lineTo(W - r, t); ctx.lineTo(W - r, H - b); ctx.lineTo(0, H - b);
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.fillStyle = "rgba(255,190,190,0.9)";
  ctx.font = `${Math.round(W * 0.026)}px system-ui, sans-serif`;
  ctx.textAlign = "left";
  ctx.fillText(`Interface do ${platLabel(platform)}`, W * 0.03, t - W * 0.015);
  ctx.fillText("Legenda/descrição e botões do app", W * 0.03, H - b + W * 0.04);
  ctx.restore();
}

function tag(ctx, W, text, color = "rgba(0,0,0,0.6)") {
  ctx.save();
  ctx.font = `600 ${Math.max(11, Math.round(W * 0.018))}px system-ui, sans-serif`;
  const w = ctx.measureText(text).width + 16, h = Math.max(18, W * 0.03);
  ctx.fillStyle = color;
  ctx.fillRect(8, 8, w, h);
  ctx.fillStyle = "#fff";
  ctx.textAlign = "left"; ctx.textBaseline = "middle";
  ctx.fillText(text, 16, 8 + h / 2);
  ctx.restore();
}

function drawScreen() {
  const cv = $("#screen"), ctx = cv.getContext("2d"), v = video();
  const W = cv.width, H = cv.height;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  if (CAN_FILTER) ctx.filter = "none";
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, W, H);
  const p = P();
  if (!p || p.status !== "ready") return;
  if (v.readyState < 2 || !v.videoWidth) {
    ctx.fillStyle = "#777";
    ctx.font = `${Math.round(Math.min(W, H) * 0.05)}px system-ui, sans-serif`;
    ctx.textAlign = "center";
    ctx.fillText("Carregando a prévia…", W / 2, H / 2);
    return;
  }
  const sh = curShort();
  const inEdit = S.playMode === "edit" && !S.free && !!S.pi;
  const items = inEdit ? seqItems() : null;
  const item = inEdit ? items[S.pi.i] : null;
  const u = item ? S.T - item.o0 : 0;
  const z = item ? zoomAt(item.clip, v.currentTime, u) : 1;
  S.viewXf = { z: 1, x0: 0, y0: 0 };
  ctx.save();
  if (z > 1.0005) {
    const cw = W / z, ch = H / z;
    const x0 = clamp(W * num(item.clip.zoom_x, 0.5) - cw / 2, 0, W - cw), y0 = clamp(H * num(item.clip.zoom_y, 0.5) - ch / 2, 0, H - ch);
    ctx.setTransform(z, 0, 0, z, -x0 * z, -y0 * z);
    S.viewXf = { z, x0, y0 };
  }
  if (CAN_FILTER && !S.compare) ctx.filter = `url(#${S.ccId})`;
  let geo = null;
  if (sh) geo = drawShortFrame(ctx, v, W, H, sh);
  else drawMainFrame(ctx, v, W, H);
  if (CAN_FILTER) ctx.filter = "none";
  if (sh && geo) drawHud(ctx, v, W, H, sh, geo);
  ctx.restore();
  if (item) {
    // Dissolver: o último quadro do clipe anterior some por cima deste (prévia aproximada).
    if (item.tin && item.tin.kind === "dissolve" && u < item.tin.d && S.xf && S.xf.i === S.pi.i - 1 && S.xf.seq === S.seq) {
      ctx.globalAlpha = clamp(1 - u / item.tin.d, 0, 1);
      ctx.drawImage(S.xf.canvas, 0, 0, W, H);
      ctx.globalAlpha = 1;
    }
    const nxt = items[S.pi.i + 1];
    if (nxt && nxt.tin && nxt.tin.kind === "dissolve" && item.o1 - S.T < 0.35) {
      const xc = (S.xf && S.xf.canvas) || document.createElement("canvas");
      if (xc.width !== W || xc.height !== H) { xc.width = W; xc.height = H; }
      xc.getContext("2d").drawImage(cv, 0, 0);
      S.xf = { i: S.pi.i, seq: S.seq, canvas: xc };
    }
    const [a, rgb] = dipAt(item, u);
    if (a > 0.004) { ctx.fillStyle = `rgba(${rgb},${a.toFixed(3)})`; ctx.fillRect(0, 0, W, H); }
  }
  if (inEdit && sh) drawShortOverlay(ctx, W, H, sh, S.T);
  if (inEdit && !sh && exportCfg().burn_captions && (p.subtitles || []).length) drawCaptions(ctx, W, H, p.subtitles, S.T, false, {});
  S.textHits = [];
  if (inEdit) drawUserTexts(ctx, W, H, seqTexts(), S.T, S.textHits);
  drawLogo(ctx, W, H, sh);
  if (sh && S.safe) drawSafe(ctx, W, H, sh.platform);
  if (S.compare) tag(ctx, W, "ANTES: sem correção de cor", "rgba(200,60,60,0.75)");
  else if (S.playMode === "source") tag(ctx, W, "ORIGINAL");
  else if (S.free) tag(ctx, W, "Fora dos cortes (não entra no vídeo)", "rgba(120,90,20,0.8)");
}

/* ------------------------------------------------------------- timeline */
const TL = { ruler: 18, film: 30, wave: 18, curve: 30, lane: 22, gap: 3 };
const CLIP_COLORS = { teaser: "#a46cf5", slow: "#4aa3ff", fast: "#3dbf7a", base: "#e8a23a", full: "#7d8796", freeze: "#7fd3e6" };
function clipColor(c) {
  if (c.freeze) return CLIP_COLORS.freeze;
  if (c.kind === "teaser") return CLIP_COLORS.teaser;
  if (+c.speed < 0.999) return CLIP_COLORS.slow;
  if (+c.speed > 1.001) return CLIP_COLORS.fast;
  if (c.kind === "full") return CLIP_COLORS.full;
  return CLIP_COLORS.base;
}

function resizeTimeline() {
  resizeSeqbar();
  const cv = $("#timeline");
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = cv.clientWidth, h = cv.clientHeight;
  if (!w || !h) return;
  cv.width = Math.round(w * dpr);
  cv.height = Math.round(h * dpr);
  drawTimeline();
}

function tlLayout() {
  let y = TL.ruler + 2;
  const L = {};
  if (S.film) { L.film = [y, TL.film]; y += TL.film + 2; }
  L.waves = Object.keys(S.waves).map(Number).sort((a, b) => a - b).slice(0, 2).map(i => { const r = [y, TL.wave, i]; y += TL.wave + 1; return r; });
  L.curve = [y, TL.curve];
  y += TL.curve + 4;
  L.lanes = y;
  return L;
}
const tx = (t, W) => (t - S.view.start) / S.view.span * W;
const xt = (x, W) => S.view.start + x / W * S.view.span;

function laneLayout(list) {
  const lanes = [], out = new Map();
  [...list].sort((a, b) => a.start - b.start).forEach(c => {
    let li = lanes.findIndex(end => end <= c.start + 1e-3);
    if (li < 0) { lanes.push(c.end); li = lanes.length - 1; } else lanes[li] = c.end;
    out.set(c.id, Math.min(li, 5));
  });
  return out;
}

function drawTimeline() {
  const cv = $("#timeline");
  if (!P() || P().status !== "ready" || !cv.width) return;
  const dpr = cv.width / Math.max(1, cv.clientWidth);
  const W = cv.clientWidth, H = cv.clientHeight;
  if (!S.tlCache) S.tlCache = document.createElement("canvas");
  const off = S.tlCache;
  if (off.width !== cv.width || off.height !== cv.height) { off.width = cv.width; off.height = cv.height; }
  const ctx = off.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = "#14171c";
  ctx.fillRect(0, 0, W, H);
  const p = P(), dur = srcDur(), L = tlLayout();
  const pps = W / S.view.span;
  // Régua
  const steps = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];
  const stepT = steps.find(s => s * pps >= 64) || 3600;
  ctx.fillStyle = "#1b1f26";
  ctx.fillRect(0, 0, W, TL.ruler);
  ctx.strokeStyle = "#3a404c";
  ctx.fillStyle = "#8b92a0";
  ctx.font = "10px system-ui, sans-serif";
  ctx.textAlign = "left";
  ctx.beginPath();
  for (let t = Math.floor(S.view.start / stepT) * stepT; t <= S.view.start + S.view.span; t += stepT) {
    const x = Math.round(tx(t, W)) + 0.5;
    ctx.moveTo(x, TL.ruler - 6); ctx.lineTo(x, TL.ruler);
    ctx.fillText(fmt(t, stepT < 1 ? 1 : 0), x + 3, 11);
  }
  ctx.stroke();
  // Miniaturas
  if (L.film && S.film) {
    // Cada miniatura cobre `interval` s; repete o quadro para preencher o
    // intervalo (zoom aproximado) ou pula miniaturas (zoom afastado).
    const f = S.film, [y, h] = L.film, tw = h * 16 / 9, iv = f.interval;
    const skip = Math.max(1, Math.ceil(tw / (iv * pps)));
    const k0 = Math.max(0, Math.floor(S.view.start / iv / skip) * skip);
    for (let k = k0; k < f.count && k * iv < S.view.start + S.view.span; k += skip) {
      const sx = (k % f.cols) * f.w, sy = Math.floor(k / f.cols) * f.h;
      const x0 = tx(k * iv, W), x1 = tx((k + skip) * iv, W);
      for (let x = x0; x < x1 && x < W; x += tw) {
        if (x + tw < 0) continue;
        const w = Math.min(tw, x1 - x);
        ctx.drawImage(f.img, sx, sy, f.w * (w / tw), f.h, x, y, w + 0.5, h);
      }
    }
  }
  // Ondas de áudio
  const waveColors = ["#4f79a8", "#8a67c4"];
  L.waves.forEach(([y, h, idx], wi) => {
    const arr = S.waves[idx];
    if (!arr) return;
    ctx.fillStyle = "#171b21";
    ctx.fillRect(0, y, W, h);
    ctx.fillStyle = waveColors[wi % 2];
    const mid = y + h / 2;
    for (let x = 0; x < W; x++) {
      const i0 = Math.max(0, Math.floor(xt(x, W) * 50)), i1 = Math.min(arr.length, Math.max(i0 + 1, Math.floor(xt(x + 1, W) * 50)));
      let m = 0;
      for (let i = i0; i < i1; i++) if (arr[i] > m) m = arr[i];
      const a = m / 255 * (h / 2 - 1);
      if (a > 0.3) ctx.fillRect(x, mid - a, 1, a * 2);
    }
    ctx.fillStyle = "#8b92a0";
    ctx.font = "9px system-ui, sans-serif";
    const roles = { game: "jogo", voice: "voz", off: "desligada" };
    const tr = ((p.audio || {}).tracks || []).find(t => t.index === idx);
    ctx.fillText(`Faixa ${idx + 1}${tr ? ` · ${roles[tr.role] || ""}` : ""}`, 4, y + 9);
  });
  // Curva de intensidade
  const [cy, ch] = L.curve;
  ctx.fillStyle = "#171b21";
  ctx.fillRect(0, cy, W, ch);
  const cv2 = p.curve || { hop: 0.25, values: [] };
  if (cv2.values && cv2.values.length) {
    const hop = cv2.hop || 0.25, vals = cv2.values;
    let vmax = 0.01;
    for (const v of vals) if (v > vmax) vmax = v;
    vmax = Math.min(vmax, 1.5);
    const grad = ctx.createLinearGradient(0, cy, 0, cy + ch);
    grad.addColorStop(0, "rgba(232,162,58,0.85)");
    grad.addColorStop(1, "rgba(232,162,58,0.08)");
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.moveTo(0, cy + ch);
    for (let x = 0; x <= W; x += 1) {
      const i0 = Math.max(0, Math.floor(xt(x, W) / hop)), i1 = Math.min(vals.length, Math.max(i0 + 1, Math.floor(xt(x + 1, W) / hop)));
      let m = 0;
      for (let i = i0; i < i1; i++) if (vals[i] > m) m = vals[i];
      ctx.lineTo(x, cy + ch - Math.min(1, m / vmax) * (ch - 3));
    }
    ctx.lineTo(W, cy + ch);
    ctx.fill();
  }
  ctx.fillStyle = "#8b92a0";
  ctx.font = "9px system-ui, sans-serif";
  ctx.fillText("intensidade", 4, cy + 9);
  // Trechos parados / tela de morte
  const top = TL.ruler, bottom = cy + ch;
  ctx.fillStyle = "rgba(0,0,0,0.45)";
  for (const [a, b] of p.dead || []) {
    const x0 = tx(a, W), x1 = tx(b, W);
    if (x1 < 0 || x0 > W) continue;
    ctx.fillRect(x0, top, x1 - x0, bottom - top);
  }
  // Abates
  for (const k of p.kills || []) {
    const x = tx(k.t, W);
    if (x < -5 || x > W + 5) continue;
    ctx.fillStyle = k.own ? "#ff5050" : k.source === "anuncio" ? "#c8aa6e" : "#a3abb8";
    ctx.beginPath();
    ctx.moveTo(x - 4, cy); ctx.lineTo(x + 4, cy); ctx.lineTo(x, cy + 7);
    ctx.fill();
  }
  // Marcadores
  ctx.strokeStyle = "#3ad1e8";
  ctx.fillStyle = "#3ad1e8";
  for (const m of p.markers || []) {
    const x = Math.round(tx(m, W)) + 0.5;
    if (x < 0 || x > W) continue;
    ctx.beginPath(); ctx.moveTo(x, 2); ctx.lineTo(x, bottom); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x, 2); ctx.lineTo(x + 7, 5); ctx.lineTo(x, 9); ctx.fill();
  }
  // Clipes
  const list = curClips(), lanes = laneLayout(list);
  const order = new Map(list.map((c, i) => [c.id, i + 1]));
  for (const c of list) {
    const li = lanes.get(c.id) || 0;
    const y = L.lanes + li * (TL.lane + TL.gap), h = TL.lane;
    if (y + h > H) continue;
    let x0 = tx(c.start, W), x1 = tx(c.end, W);
    if (c.freeze) { x0 -= 5; x1 = x0 + 12; }
    if (x1 < 0 || x0 > W) continue;
    const w = Math.max(2, x1 - x0);
    const col = clipColor(c);
    ctx.globalAlpha = c.enabled === false ? 0.3 : 0.9;
    ctx.fillStyle = col;
    roundRect(ctx, x0, y, w, h, 4);
    ctx.fill();
    ctx.globalAlpha = 1;
    if (+c.zoom > 1.001) { ctx.fillStyle = "rgba(255,255,255,0.75)"; ctx.fillRect(x0 + 2, y + h - 3, w - 4, 2); }
    if (c.id === S.sel) { ctx.strokeStyle = "#fff"; ctx.lineWidth = 2; roundRect(ctx, x0 + 1, y + 1, w - 2, h - 2, 4); ctx.stroke(); ctx.lineWidth = 1; }
    if (w > 18) {
      ctx.save();
      ctx.beginPath(); ctx.rect(x0 + 3, y, w - 6, h); ctx.clip();
      ctx.fillStyle = "#15110a";
      ctx.font = "600 11px system-ui, sans-serif";
      let lab = `${c.freeze ? "❄" : ""}${order.get(c.id)}`;
      if (w > 44) lab += ` ${c.label || ""}`;
      if (+c.speed !== 1 && w > 70) lab += ` · ${+(+c.speed).toFixed(2)}x`;
      ctx.fillText(lab, x0 + 5, y + 15);
      ctx.restore();
    }
  }
  // Fim do vídeo
  const xe = tx(dur, W);
  if (xe < W) { ctx.fillStyle = "rgba(0,0,0,0.5)"; ctx.fillRect(xe, 0, W - xe, H); }
  drawPlayhead();
}

function roundRect(ctx, x, y, w, h, r) {
  r = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function drawPlayhead() {
  const cv = $("#timeline");
  if (!P() || P().status !== "ready" || !S.tlCache || !cv.width) return;
  const ctx = cv.getContext("2d");
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.drawImage(S.tlCache, 0, 0);
  const dpr = cv.width / Math.max(1, cv.clientWidth), W = cv.clientWidth, H = cv.clientHeight;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  drawSeqbar();
  const x = Math.round(tx(video().currentTime || 0, W)) + 0.5;
  if (x >= 0 && x <= W) {
    ctx.strokeStyle = S.free || S.playMode === "source" ? "#f0c060" : "#ff4040";
    ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke();
    ctx.fillStyle = ctx.strokeStyle;
    ctx.beginPath(); ctx.moveTo(x - 5, 0); ctx.lineTo(x + 5, 0); ctx.lineTo(x, 7); ctx.fill();
  }
  if (S.drag && S.drag.snapX != null) {
    ctx.strokeStyle = "#3ad1e8";
    ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(S.drag.snapX, 0); ctx.lineTo(S.drag.snapX, H); ctx.stroke();
    ctx.setLineDash([]);
  }
}

function followPlayhead() {
  const t = video().currentTime, dur = srcDur();
  if (S.view.span >= dur - 0.01) return;
  if (t < S.view.start || t > S.view.start + S.view.span * 0.95) {
    S.view.start = clamp(t - S.view.span * 0.1, 0, dur - S.view.span);
    slidersFromView();
    drawTimeline();
  }
}

function viewFromSliders() {
  const dur = srcDur(), minSpan = Math.min(dur, 5);
  const z = +$("#tlZoom").value / 100;
  const span = dur * Math.pow(minSpan / Math.max(dur, 1e-3), z);
  S.view = { span, start: (dur - span) * (+$("#tlScroll").value / 1000) };
  drawTimeline();
}
function slidersFromView() {
  const dur = srcDur(), minSpan = Math.min(dur, 5);
  const z = dur > minSpan ? Math.log(S.view.span / dur) / Math.log(minSpan / dur) : 0;
  $("#tlZoom").value = Math.round(clamp(z, 0, 1) * 100);
  $("#tlScroll").value = dur - S.view.span > 0.01 ? Math.round(S.view.start / (dur - S.view.span) * 1000) : 0;
}

function hitClip(x, y) {
  const cv = $("#timeline"), W = cv.clientWidth, L = tlLayout();
  if (y < L.lanes) return null;
  const li = Math.floor((y - L.lanes) / (TL.lane + TL.gap));
  const list = curClips(), lanes = laneLayout(list);
  const inLane = list.filter(c => (lanes.get(c.id) || 0) === li).map(c => (c.freeze ? { c, x0: tx(c.start, W) - 5, x1: tx(c.start, W) + 7 } : { c, x0: tx(c.start, W), x1: tx(c.end, W) }));
  // Dentro de um clipe (em clipes encostados, vale o lado em que o cursor está).
  let best = null;
  for (const h of inLane) {
    if (x >= h.x0 && x <= h.x1) {
      const depth = Math.min(x - h.x0, h.x1 - x);
      if (!best || depth > best.depth) best = { ...h, depth };
    }
  }
  if (!best) {   // perto de uma borda (até 4 px fora)
    for (const h of inLane) {
      const d = Math.min(Math.abs(x - h.x0), Math.abs(x - h.x1));
      if (d <= 4 && (!best || d < best.d)) best = { ...h, d };
    }
  }
  if (!best) return null;
  const { c, x0, x1 } = best;
  let part = "move";
  if (c.freeze) return { clip: c, part };
  if (x1 - x0 <= 14) part = x < (x0 + x1) / 2 ? "start" : "end";
  else if (x - x0 < 7) part = "start";
  else if (x1 - x < 7) part = "end";
  return { clip: c, part };
}

function snapTime(t, W, exclude) {
  if (!$("#snapChk").checked) return { t, x: null };
  const thr = 8 / W * S.view.span;
  const cands = [0, srcDur(), video().currentTime, ...(P().markers || []), ...(P().kills || []).map(k => k.t)];
  for (const c of curClips()) if (c.id !== exclude) cands.push(c.start, c.end);
  let best = null, bd = thr;
  for (const c of cands) { const d = Math.abs(c - t); if (d < bd) { bd = d; best = c; } }
  return best === null ? { t, x: null } : { t: best, x: tx(best, W) };
}

function bindTimeline() {
  const cv = $("#timeline");
  cv.addEventListener("pointerdown", e => {
    if (!P() || P().status !== "ready" || e.button !== 0) return;
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, W = cv.clientWidth;
    const hit = hitClip(x, y);
    cv.setPointerCapture(e.pointerId);
    pause();
    if (hit) {
      const c = hit.clip;
      S.selKind = "clip";
      if (S.sel !== c.id) { S.sel = c.id; renderClips(); }
      S.drag = { kind: hit.part, id: c.id, x0: x, start: c.start, end: c.end, fx: c.fx_t, snap: snapshot(), moved: false };
      drawTimeline();
    } else {
      S.drag = { kind: "scrub" };
      seekSrc(xt(x, W));
    }
  });
  cv.addEventListener("pointermove", e => {
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, W = cv.clientWidth;
    const d = S.drag;
    if (!d) {
      const hit = P() && P().status === "ready" ? hitClip(x, y) : null;
      cv.style.cursor = hit ? (hit.part === "move" ? "grab" : "ew-resize") : "pointer";
      return;
    }
    if (d.kind === "scrub") { seekSrc(xt(x, W)); return; }
    const c = curClips().find(k => k.id === d.id);
    if (!c) return;
    const dt = (x - d.x0) / W * S.view.span;
    if (!d.moved && Math.abs(x - d.x0) < 3) return;
    d.moved = true;
    const dur = srcDur(), minLen = 0.2;
    let edge;
    if (d.kind === "move") {
      const len = d.end - d.start;
      let s = clamp(d.start + dt, 0, dur - len);
      const sn1 = snapTime(s, W, c.id), sn2 = snapTime(s + len, W, c.id);
      d.snapX = null;
      if (sn1.x !== null) { s = sn1.t; d.snapX = sn1.x; } else if (sn2.x !== null) { s = sn2.t - len; d.snapX = sn2.x; }
      s = clamp(s, 0, dur - len);
      c.start = +s.toFixed(3); c.end = +(s + len).toFixed(3);
      if (d.fx != null) c.fx_t = +(d.fx + (s - d.start)).toFixed(3);
      edge = c.start;
    } else if (d.kind === "start") {
      const sn = snapTime(clamp(d.start + dt, 0, c.end - minLen), W, c.id);
      d.snapX = sn.x;
      c.start = +clamp(sn.t, 0, c.end - minLen).toFixed(3);
      edge = c.start;
    } else {
      const sn = snapTime(clamp(d.end + dt, c.start + minLen, dur), W, c.id);
      d.snapX = sn.x;
      c.end = +clamp(sn.t, c.start + minLen, dur).toFixed(3);
      edge = c.end;
    }
    if (c.fx_t != null) c.fx_t = clamp(c.fx_t, c.start, c.end);
    S.seqCache = null;
    S.free = true;
    setVideoTime(d.kind === "end" ? Math.max(c.start, edge - 0.04) : edge);
    drawTimeline();
    updateOutLen();
    updateSummary();
  });
  const end = e => {
    const d = S.drag;
    S.drag = null;
    if (!d) return;
    try { cv.releasePointerCapture(e.pointerId); } catch { /* já liberado */ }
    if (d.kind !== "scrub" && d.moved) {
      pushHist(d.snap);
      const c = curClips().find(k => k.id === d.id);
      changed();
      if (c) seekSrc(d.kind === "end" ? Math.max(c.start, c.end - 0.05) : c.start);
    } else if (d.kind !== "scrub") {
      const c = curClips().find(k => k.id === d.id);
      const r = cv.getBoundingClientRect();
      if (c) seekSrc(clamp(xt(e.clientX - r.left, cv.clientWidth), c.start, c.end));
    }
    drawTimeline();
  };
  cv.addEventListener("pointerup", end);
  cv.addEventListener("pointercancel", end);
  cv.addEventListener("dblclick", e => {
    if (!P() || P().status !== "ready") return;
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    const t = xt(x, cv.clientWidth);
    if (y < TL.ruler + 2) {   // na régua: apaga o marcador mais próximo
      const ms = P().markers || [];
      const thr = 8 / cv.clientWidth * S.view.span;
      const i = ms.findIndex(m => Math.abs(m - t) < thr);
      if (i >= 0) { checkpoint(); ms.splice(i, 1); changed(); toast("Marcador removido."); }
      return;
    }
    if (!hitClip(x, y) && y >= tlLayout().lanes) addClipAt(t);
  });
  cv.addEventListener("wheel", e => {
    if (!P() || P().status !== "ready") return;
    e.preventDefault();
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, W = cv.clientWidth, dur = srcDur();
    if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
      const d = (e.deltaX || e.deltaY) / W * S.view.span;
      S.view.start = clamp(S.view.start + d, 0, Math.max(0, dur - S.view.span));
    } else {
      const t = xt(x, W), minSpan = Math.min(dur, 5);
      const span = clamp(S.view.span * Math.exp(e.deltaY * 0.0015), minSpan, dur);
      S.view = { span, start: clamp(t - x / W * span, 0, Math.max(0, dur - span)) };
    }
    slidersFromView();
    drawTimeline();
  }, { passive: false });
  $("#tlZoom").addEventListener("input", () => {
    const dur = srcDur(), minSpan = Math.min(dur, 5), z = +$("#tlZoom").value / 100;
    const center = S.view.start + S.view.span / 2;
    const span = dur * Math.pow(minSpan / Math.max(dur, 1e-3), z);
    S.view = { span, start: clamp(center - span / 2, 0, Math.max(0, dur - span)) };
    slidersFromView();
    drawTimeline();
  });
  $("#tlScroll").addEventListener("input", viewFromSliders);
}

/* ------------------------------------------------------- edição de clipes */
function newClip(start, end, extra = {}) {
  return { id: rid(), start: +start.toFixed(3), end: +end.toFixed(3), speed: 1, ramp: 0, zoom: 1, zoom_ease: 0.12,
    enabled: true, label: "", score: 0, kind: "highlight", group: rid(), kills: 0, ...extra };
}

function addClipAt(t) {
  const dur = srcDur();
  const s = clamp(t, 0, Math.max(0, dur - 0.5)), e = Math.min(dur, s + 3);
  checkpoint();
  const c = newClip(s, e, { label: "Novo clipe" });
  const list = curClips();
  let idx = list.findIndex(k => k.start > s);
  if (S.playMode === "edit" && !S.free && S.pi) {
    const cur = seqItems()[S.pi.i];
    if (cur) idx = list.indexOf(cur.clip) + 1;
  }
  if (idx < 0) idx = list.length;
  list.splice(idx, 0, c);
  S.sel = c.id;
  changed();
  seekSrc(c.start);
}

function splitAtCursor() {
  const t = video().currentTime;
  const list = curClips();
  let c = selClip();
  if (!c || !(t > c.start + 0.1 && t < c.end - 0.1)) c = list.find(k => k.enabled !== false && t > k.start + 0.1 && t < k.end - 0.1);
  if (!c) return toast("Ponha o cursor dentro de um clipe para dividir.");
  if (c.freeze) return toast("Quadro congelado não se divide: mude a duração dele no clipe.");
  checkpoint();
  const a = { ...c, end: +t.toFixed(3) };
  const b = { ...c, id: rid(), start: +t.toFixed(3) };
  delete b.transition; delete b.transition_dur;
  if (c.fx_t != null) { if (c.fx_t < t) delete b.fx_t; else delete a.fx_t; }
  list.splice(list.indexOf(c), 1, a, b);
  S.sel = b.id;
  changed();
}

function deleteClip(id) {
  const list = curClips(), i = list.findIndex(c => c.id === id);
  if (i < 0) return;
  checkpoint();
  list.splice(i, 1);
  if (S.sel === id) S.sel = null;
  changed();
}

function moveClip(id, dir) {
  const list = curClips(), i = list.findIndex(c => c.id === id), j = i + dir;
  if (i < 0 || j < 0 || j >= list.length) return;
  checkpoint();
  [list[i], list[j]] = [list[j], list[i]];
  changed();
}

function impactClip(id) {
  const list = curClips(), c = list.find(k => k.id === id);
  if (!c) return;
  const m = modeInfo();
  const slow = { cs2: [0.5, 0.9, 1.15], lol: [0.6, 1.2, 1.06] }[P().mode] || [0.5, 1.0, 1.1];
  const [speed, secs, zoom] = slow;
  const t = c.fx_t != null ? c.fx_t : (c.start + c.end) / 2;
  checkpoint();
  const s0 = Math.max(c.start, t - 0.25), s1 = Math.min(c.end, s0 + Math.max(0.4, secs));
  const fx = { speed, ramp: m.key === "lol" ? 0.25 : 0.2, zoom, zoom_ease: m.key === "lol" ? 0.18 : 0.12 };
  if (c.end - c.start > secs + 0.8) {
    const parts = [];
    if (s0 - c.start >= 0.1) parts.push({ ...c, id: rid(), end: +s0.toFixed(3), speed: 1, ramp: 0, zoom: 1 });
    parts.push({ ...c, id: rid(), start: +s0.toFixed(3), end: +s1.toFixed(3), ...fx, fx_t: +t.toFixed(3) });
    if (c.end - s1 >= 0.1) parts.push({ ...c, id: rid(), start: +s1.toFixed(3), speed: 1, ramp: 0, zoom: 1 });
    parts.forEach(pt => { if (pt.fx_t !== undefined && !(pt.start <= pt.fx_t && pt.fx_t <= pt.end)) delete pt.fx_t; });
    list.splice(list.indexOf(c), 1, ...parts);
    S.sel = parts.find(pt => pt.speed !== 1).id;
  } else {
    Object.assign(c, fx, { fx_t: +clamp(t, c.start, c.end).toFixed(3) });
  }
  changed();
  toast("Efeito de impacto aplicado (câmera lenta com rampa + zoom).");
}

function clearFx(id) {
  const c = curClips().find(k => k.id === id);
  if (!c) return;
  checkpoint();
  Object.assign(c, { speed: 1, ramp: 0, zoom: 1 });
  changed();
}

function dupClip(id) {
  const list = curClips(), c = list.find(k => k.id === id);
  if (!c) return;
  checkpoint();
  const d = { ...c, id: rid() };
  list.splice(list.indexOf(c) + 1, 0, d);
  S.sel = d.id;
  changed();
}

function sortClips() {
  checkpoint();
  curClips().sort((a, b) => a.start - b.start);
  changed();
  toast("Clipes em ordem cronológica.");
}

function addMarker() {
  if (!P() || P().status !== "ready") return;
  const t = +video().currentTime.toFixed(2);
  const ms = P().markers || (P().markers = []);
  if (ms.some(m => Math.abs(m - t) < 0.3)) return toast("Já existe um marcador aqui.");
  checkpoint();
  ms.push(t);
  ms.sort((a, b) => a - b);
  changed();
  toast(`Marcador em ${fmt(t)}. A próxima pré-edição sempre inclui os momentos marcados.`);
}

function newShortFromClip() {
  const p = P();
  const src = S.seq === "main" ? selClip() : null;
  const t = video().currentTime;
  const c = src || p.timeline.find(k => k.enabled !== false && k.start <= t && t <= k.end);
  if (!c) return toast("Selecione um clipe do vídeo principal (ou ponha o cursor nele).");
  checkpoint();
  const m = modeInfo();
  const sh = {
    id: rid(), platform: "tiktok", name: c.label || "Novo corte", label: c.label || "",
    clips: [{ ...c, id: rid(), enabled: true }], layout: m.vertical_layout || "crop", crop_x: 0.5, crop_zoom: 1,
    split_ratio: 0.38, hook_text: (c.label || "").toUpperCase().slice(0, 40), hook_seconds: 2.5, captions: [],
    captions_enabled: true, callouts: !!m.callouts, hud: !!m.short_hud, loudness: num(p.audio.short_loudness, -14),
    cover_t: +(c.fx_t ?? (c.start + c.end) / 2).toFixed(2), enabled: true,
  };
  p.shorts.push(sh);
  selectSeq(sh.id, false);
  switchTab("shorts");
  changed();
  toast("Corte vertical criado. Ajuste a duração na linha do tempo (o selo mostra se está na faixa ideal).");
}

/* ------------------------------------------------- ferramentas de edição */
const TR_LABEL = { cut: "Corte seco", black: "Escurecer", flash: "Flash branco", dissolve: "Dissolver" };
const TEXT_STYLE_LABEL = { outline: "Contorno", box: "Caixa", shadow: "Sombra" };
const TEXT_ANIM_LABEL = { pop: "Pop (cresce)", fade: "Aparecer", slide: "Subir", none: "Sem animação" };
const TEXT_PRESETS = {
  title: { label: "Título", text: "TÍTULO", size: 0.11, y: [0.2, 0.4], style: "outline", anim: "pop", color: "#FFFFFF" },
  hype: { label: "Destaque", text: "QUE JOGADA!", size: 0.095, y: [0.5, 0.4], style: "outline", anim: "pop", color: "#FFE500" },
  lower: { label: "Rodapé", text: "Nome do jogador", size: 0.055, y: [0.86, 0.72], style: "box", anim: "slide", color: "#FFFFFF" },
  cta: { label: "Inscreva-se", text: "INSCREVA-SE", size: 0.075, y: [0.82, 0.68], style: "box", anim: "pop", color: "#FFFFFF", box_color: "#E5484D" },
};
const LOGO_POS_LABEL = { tl: "Canto superior esquerdo", tr: "Canto superior direito", bl: "Canto inferior esquerdo", br: "Canto inferior direito" };

function seqOwner() { return curShort() || P(); }
function seqTexts(create) { const o = seqOwner(); if (!o.texts && create) o.texts = []; return o.texts || []; }
function seqSfx(create) { const o = seqOwner(); if (!o.sfx_marks && create) o.sfx_marks = []; return o.sfx_marks || []; }
function sfxLabel(k) { return ((S.sfx || {})[k] || {}).label || k; }
function sfxLead(k) { return num(((S.sfx || {})[k] || {}).lead, 0); }
function inEditCursor() {
  if (S.playMode !== "edit" || S.free || !S.pi) { toast("Use o modo Editado com o cursor dentro de um clipe."); return false; }
  return true;
}

/* Transições (mesma regra do render.annotate_transitions). */
function annotateTransitions(items) {
  let prev = null;
  for (const it of items) {
    it.tin = null; it.tout = null;
    const c = it.clip, kind = c.transition;
    if (TR_DEF[kind]) {
      let d = num(c.transition_dur, 0) || TR_DEF[kind];
      const L = it.o1 - it.o0;
      const tin = { kind, first: !prev };
      if (!prev) { if (kind === "dissolve") tin.kind = "black"; d = Math.min(d, 0.8 * L); }
      else if (kind === "flash") d = Math.min(d, 0.8 * L);
      else if (kind === "black") d = Math.min(d, L, prev.o1 - prev.o0);
      else d = Math.min(d, 0.6 * L);
      if (d >= 0.04) {
        tin.d = d;
        it.tin = tin;
        if (tin.kind === "black" && !tin.first) prev.tout = { kind: "black", d };
      }
    }
    prev = it;
  }
  return items;
}
function dipAt(it, u) {
  const L = it.o1 - it.o0, tin = it.tin, tout = it.tout;
  if (tin && (tin.kind === "black" || tin.kind === "flash")) {
    const d = tin.first || tin.kind === "flash" ? tin.d : tin.d / 2;
    if (u < d) return [1 - u / d, tin.kind === "flash" ? "255,255,255" : "0,0,0"];
  }
  if (tout && tout.kind === "black") {
    const d = tout.d / 2;
    if (u > L - d) return [Math.min(1, (u - (L - d)) / d), "0,0,0"];
  }
  return [0, "0,0,0"];
}

/* Logo (mesma regra do render.logo_box). */
function loadLogo() {
  const p = P();
  S.logoImg = null;
  if (!p.logo || !p.logo.file) { requestDraw(); return; }
  const img = new Image();
  img.onload = () => { if (P() === p) { S.logoImg = img; requestDraw(); } };
  img.src = `/api/projects/${p.id}/media/logo?v=${p.logo.v || 1}`;
}
function logoBox(W, H, sh) {
  const lg = P().logo;
  if (!lg || !lg.file || lg.enabled === false || !S.logoImg) return null;
  if ((!sh && lg.main === false) || (sh && lg.shorts === false)) return null;
  const base = Math.min(W, H), lw = base * clamp(num(lg.size, 0.14), 0.04, 0.5);
  const lh = lw * num(lg.height, 1) / Math.max(1, num(lg.width, 1)), m = base * 0.035;
  let top = m, left = m, right = W - lw - m, bottom = H - lh - m;
  if (sh) {
    const pl = S.platforms[sh.platform] || {};
    top = H * (pl.safe_top ?? 0.08) + m;
    bottom = H - H * (pl.safe_bottom ?? 0.15) - lh - m;
    right = W - W * (pl.safe_right ?? 0) - lw - m;
  }
  const pos = LOGO_POS_LABEL[lg.pos] ? lg.pos : "tr";
  return { x: pos[1] === "l" ? left : right, y: pos[0] === "t" ? top : bottom, w: lw, h: lh, a: clamp(num(lg.opacity, 0.85), 0.05, 1) };
}
function drawLogo(ctx, W, H, sh) {
  const b = logoBox(W, H, sh);
  if (!b) return;
  ctx.save();
  ctx.globalAlpha = b.a;
  ctx.drawImage(S.logoImg, b.x, b.y, b.w, b.h);
  ctx.restore();
}

/* Textos livres (mesma regra do overlay.text_events). */
function textLines(text) {
  return String(text || "").split("\n").map(s => s.replace(/\s+/g, " ").trim()).filter(Boolean).slice(0, 4);
}
function drawUserTexts(ctx, W, H, texts, T, hits) {
  for (const t of texts || []) {
    if (!(t.start <= T && T < t.end)) continue;
    const lines = textLines(t.text);
    if (!lines.length) continue;
    const fs = Math.max(8, Math.min(W, H) * clamp(num(t.size, 0.08), 0.02, 0.3));
    const ms = (T - t.start) * 1000, durMs = (t.end - t.start) * 1000, fo = Math.min(180, durMs / 4);
    const anim = TEXT_ANIM_LABEL[t.anim] ? t.anim : "pop", style = TEXT_STYLE_LABEL[t.style] ? t.style : "outline";
    let alpha = 1, scale = 1, dy = 0;
    if (anim !== "none" && fo > 0) alpha = clamp((durMs - ms) / fo, 0, 1);
    if (anim === "fade") alpha *= clamp(ms / Math.max(1, Math.min(220, durMs / 4)), 0, 1);
    else if (anim === "slide") { alpha *= clamp(ms / 140, 0, 1); dy = H * 0.05 * (1 - clamp(ms / 220, 0, 1)); }
    else if (anim === "pop") scale = popScale(ms, 0.7, 1.12, 120, 220);
    const x = W * clamp(num(t.x, 0.5), 0, 1), y = H * clamp(num(t.y, 0.5), 0, 1) + dy;
    setFont(ctx, fs, Math.min(W, H) / 1080);
    const maxW = W * 0.92;
    const rows = [];
    for (const ln of lines) for (const r of wrapWords(ctx, ln.split(" ").map(w => ({ text: w })), maxW)) rows.push(r);
    const sp = ctx.measureText(" ").width;
    const widths = rows.map(r => r.reduce((a, w) => a + ctx.measureText(w.text).width, 0) + sp * (r.length - 1));
    const bw = Math.max(...widths), bh = rows.length * fs, top = y - bh / 2;
    const pad = style === "box" ? Math.max(4, fs / 5) : 0;
    ctx.save();
    if (Math.abs(scale - 1) > 1e-3) { ctx.translate(x, y); ctx.scale(scale, scale); ctx.translate(-x, -y); }
    if (style === "box") {
      const bc = /^#[0-9a-f]{6}$/i.test(t.box_color || "") ? t.box_color : "#000000";
      const rgb = [1, 3, 5].map(i => parseInt(bc.slice(i, i + 2), 16)).join(",");
      ctx.fillStyle = `rgba(${rgb},${0.75 * alpha})`;
      rows.forEach((r, i) => ctx.fillRect(x - widths[i] / 2 - pad, top + i * fs - pad, widths[i] + 2 * pad, fs + 2 * pad));
    }
    const o = style === "outline" ? { outline: Math.max(2, fs / 14), shadow: Math.max(1, fs / 30) }
      : style === "box" ? { outline: 0, shadow: 0 } : { outline: 0, shadow: Math.max(2, fs / 12), shadowAlpha: 0.69 };
    rows.forEach((r, i) => drawLine(ctx, r, x, top + i * fs + ASC * fs, { ...o, alpha, fill: t.color || "#FFFFFF" }));
    ctx.restore();
    if (hits) hits.push({ id: t.id, x0: x - bw / 2 - pad - 6, y0: top - pad - 6, x1: x + bw / 2 + pad + 6, y1: top + bh + pad + 6 });
    if (t.id === S.selText && S.tab === "text" && !S.playing) {
      ctx.save();
      ctx.setLineDash([6, 4]);
      ctx.strokeStyle = "rgba(74,163,255,0.9)";
      ctx.lineWidth = Math.max(1, W / 600);
      ctx.strokeRect(x - bw / 2 - pad - 4, top - pad - 4, bw + 2 * pad + 8, bh + 2 * pad + 8);
      ctx.restore();
    }
  }
}

/* Efeitos sonoros: prévia ao tocar (os automáticos só aparecem no arquivo exportado). */
function playSfx(m) {
  const a = new Audio(`/api/sfx/${enc(m.name)}`);
  a.volume = clamp(num(m.volume, 1) * 0.8, 0, 1);
  a.play().catch(() => {});
}
function sfxTick(prevT, T) {
  if (prevT == null || T <= prevT || T - prevT > 0.5) return;
  for (const m of seqSfx()) {
    const st = m.t - sfxLead(m.name);
    if (st > prevT && st <= T) playSfx(m);
  }
}

/* Ações das ferramentas */
function addText(key = "title") {
  if (!P() || P().status !== "ready" || !inEditCursor()) return;
  const pr = TEXT_PRESETS[key] || TEXT_PRESETS.title, vert = !!curShort(), total = seqTotal();
  const start = clamp(S.T, 0, Math.max(0, total - 0.5));
  const t = { id: rid(), text: pr.text, start: +start.toFixed(2), end: +Math.min(total, start + 2.5).toFixed(2), x: 0.5,
    y: pr.y[vert ? 1 : 0], size: pr.size, color: pr.color, box_color: pr.box_color || "#000000", style: pr.style, anim: pr.anim };
  checkpoint();
  seqTexts(true).push(t);
  S.selText = t.id; S.selKind = "text";
  switchTab("text");
  changed();
  setTimeout(() => { const el = $(`textarea[data-id="${t.id}"]`); if (el) { el.focus(); el.select(); } }, 30);
}
function addSfx(name) {
  if (!P() || P().status !== "ready" || !inEditCursor()) return;
  const m = { id: rid(), name, t: +S.T.toFixed(2), volume: 1 };
  checkpoint();
  seqSfx(true).push(m);
  seqSfx().sort((a, b) => a.t - b.t);
  S.selSfx = m.id; S.selKind = "sfx";
  changed();
  playSfx(m);
  toast(`${sfxLabel(name)} em ${fmt(m.t)}. Ajuste na aba Áudio ou arrastando na faixa da sequência.`);
}
function freezeAtCursor() {
  if (!P() || P().status !== "ready" || !inEditCursor()) return;
  const it = seqItems()[S.pi.i];
  if (!it) return;
  const c = it.clip;
  if (c.freeze) return toast("O cursor já está num quadro congelado.");
  const t = clamp(video().currentTime, c.start, Math.max(c.start, c.end - 0.05));
  const list = curClips(), idx = list.indexOf(c);
  checkpoint();
  const f = newClip(t, t + 0.05, { freeze: true, hold: 1.5, zoom: 1.15, zoom_ease: 0, label: "Congelado", kind: "freeze",
    zoom_x: num(c.zoom_x, 0.5), zoom_y: num(c.zoom_y, 0.5) });
  if (t - c.start < 0.1) list.splice(idx, 0, f);
  else if (c.end - t < 0.1) list.splice(idx + 1, 0, f);
  else {
    const a = { ...c, end: +t.toFixed(3) }, b = { ...c, id: rid(), start: +t.toFixed(3) };
    delete b.transition; delete b.transition_dur;
    if (c.fx_t != null) { if (c.fx_t < t) delete b.fx_t; else delete a.fx_t; }
    list.splice(idx, 1, a, f, b);
  }
  S.sel = f.id;
  changed();
  toast("Quadro congelado por 1,5 s com zoom leve. Ajuste a duração e o zoom no clipe.");
}
function transitionAll(id) {
  const c = curClips().find(k => k.id === id);
  if (!c) return;
  checkpoint();
  let n = 0;
  curClips().forEach((k, i) => {
    if (i === 0 || k.enabled === false) return;
    k.transition = c.transition || "cut";
    k.transition_dur = num(c.transition_dur, 0) || TR_DEF[k.transition] || 0;
    n++;
  });
  changed();
  toast(`${TR_LABEL[c.transition || "cut"]} aplicado em ${n} corte(s).`);
}
function delSelected() {
  if (S.selKind === "sfx" && S.selSfx && seqSfx().some(m => m.id === S.selSfx)) {
    checkpoint();
    const o = seqOwner();
    o.sfx_marks = seqSfx().filter(m => m.id !== S.selSfx);
    S.selSfx = S.selKind = null;
    changed();
    return;
  }
  if (S.tab === "text" && S.selText && seqTexts().some(t => t.id === S.selText)) {
    checkpoint();
    const o = seqOwner();
    o.texts = seqTexts().filter(t => t.id !== S.selText);
    S.selText = null;
    changed();
    return;
  }
  if (S.sel) deleteClip(S.sel);
}

/* ------------------------------------------------- faixa da sequência editada */
const SB = { clips: [4, 22], texts: [30, 14], sfx: [47, 10] };
function resizeSeqbar() {
  const cv = $("#seqbar");
  if (!cv) return;
  const dpr = Math.min(2, window.devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight;
  if (!w || !h) return;
  cv.width = Math.round(w * dpr);
  cv.height = Math.round(h * dpr);
  drawSeqbar();
}
function sbX(t, W, total) { return 6 + t / Math.max(0.001, total) * (W - 12); }
function sbT(x, W, total) { return clamp((x - 6) / Math.max(1, W - 12) * total, 0, total); }
function drawSeqbar() {
  const cv = $("#seqbar");
  if (!cv || !cv.width || !P() || P().status !== "ready") return;
  const ctx = cv.getContext("2d"), dpr = cv.width / Math.max(1, cv.clientWidth), W = cv.clientWidth, H = cv.clientHeight;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = "#101318";
  ctx.fillRect(0, 0, W, H);
  const items = seqItems(), total = seqTotal(items) || 1;
  ctx.font = "600 10px system-ui, sans-serif";
  ctx.textBaseline = "middle";
  items.forEach((it, i) => {
    const x0 = sbX(it.o0, W, total), x1 = sbX(it.o1, W, total), [y, h] = SB.clips;
    ctx.fillStyle = clipColor(it.clip);
    ctx.globalAlpha = 0.85;
    roundRect(ctx, x0 + 0.5, y, Math.max(1.5, x1 - x0 - 1), h, 3);
    ctx.fill();
    ctx.globalAlpha = 1;
    if (it.clip.id === S.sel) { ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.5; roundRect(ctx, x0 + 1, y + 0.5, Math.max(1, x1 - x0 - 2), h - 1, 3); ctx.stroke(); }
    if (x1 - x0 > 16) {
      ctx.save(); ctx.beginPath(); ctx.rect(x0 + 2, y, x1 - x0 - 4, h); ctx.clip();
      ctx.fillStyle = "#15110a";
      const vol = it.clip.mute ? " 🔇" : num(it.clip.volume, 1) !== 1 ? ` ${Math.round(num(it.clip.volume, 1) * 100)}%` : "";
      ctx.fillText(`${it.clip.freeze ? "❄ " : ""}${i + 1}${x1 - x0 > 60 && it.clip.label ? ` ${it.clip.label}` : ""}${vol}`, x0 + 4, y + h / 2 + 1);
      ctx.restore();
    }
    if (it.tin) {
      const sym = { black: "◐", flash: "✦", dissolve: "⧖" }[it.tin.kind] || "";
      ctx.fillStyle = it.tin.kind === "flash" ? "#ffffff" : "#3ad1e8";
      ctx.textAlign = "center";
      ctx.fillText(sym, x0, y - 1 + h / 2 + 1);
      ctx.textAlign = "left";
    }
  });
  // Textos
  const [ty, th] = SB.texts;
  ctx.fillStyle = "#8b92a0";
  for (const t of seqTexts()) {
    const x0 = sbX(t.start, W, total), x1 = Math.max(x0 + 3, sbX(Math.min(t.end, total), W, total));
    ctx.fillStyle = t.id === S.selText ? "#b993ff" : "#7a5cc7";
    roundRect(ctx, x0, ty, x1 - x0, th, 3);
    ctx.fill();
    if (x1 - x0 > 18) {
      ctx.save(); ctx.beginPath(); ctx.rect(x0 + 2, ty, x1 - x0 - 4, th); ctx.clip();
      ctx.fillStyle = "#fff"; ctx.font = "600 9px system-ui, sans-serif";
      ctx.fillText(`T ${textLines(t.text).join(" ")}`, x0 + 3, ty + th / 2 + 1);
      ctx.restore();
    }
  }
  // Efeitos sonoros
  const [fy, fh] = SB.sfx;
  for (const m of seqSfx()) {
    const x = sbX(m.t, W, total);
    ctx.fillStyle = m.id === S.selSfx ? "#ffd166" : "#e8a23a";
    ctx.beginPath(); ctx.moveTo(x, fy); ctx.lineTo(x + 5, fy + fh / 2); ctx.lineTo(x, fy + fh); ctx.lineTo(x - 5, fy + fh / 2); ctx.fill();
  }
  if (!seqTexts().length && !seqSfx().length) {
    ctx.fillStyle = "#5d6470"; ctx.font = "10px system-ui, sans-serif";
    ctx.fillText("Textos e efeitos sonoros aparecem aqui (T: texto · ♪: efeito)", 8, ty + 10);
  }
  // Cursor
  if (S.playMode === "edit" && !S.free) {
    const x = Math.round(sbX(S.T, W, total)) + 0.5;
    ctx.strokeStyle = "#ff4040"; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke();
  }
}
function hitSeqbar(x, y) {
  const cv = $("#seqbar"), W = cv.clientWidth, total = seqTotal() || 1;
  if (y >= SB.sfx[0] - 3) {
    let best = null;
    for (const m of seqSfx()) { const d = Math.abs(sbX(m.t, W, total) - x); if (d <= 7 && (!best || d < best.d)) best = { kind: "sfx", m, d }; }
    if (best) return best;
  }
  if (y >= SB.texts[0] - 2 && y <= SB.texts[0] + SB.texts[1] + 2) {
    const list = seqTexts();
    for (let i = list.length - 1; i >= 0; i--) {
      const t = list[i], x0 = sbX(t.start, W, total), x1 = Math.max(x0 + 3, sbX(t.end, W, total));
      if (x >= x0 - 4 && x <= x1 + 4) return { kind: "text", t, part: x - x0 < 6 ? "start" : x1 - x < 6 ? "end" : "move" };
    }
  }
  if (y <= SB.clips[0] + SB.clips[1] + 2) {
    const it = seqItems().find(k => x >= sbX(k.o0, W, total) && x <= sbX(k.o1, W, total));
    if (it) return { kind: "clip", it };
  }
  return null;
}
function bindSeqbar() {
  const cv = $("#seqbar");
  const pos = e => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  cv.addEventListener("pointerdown", e => {
    if (!P() || P().status !== "ready" || e.button !== 0) return;
    const [x, y] = pos(e), W = cv.clientWidth, total = seqTotal() || 1, hit = hitSeqbar(x, y);
    cv.setPointerCapture(e.pointerId);
    pause();
    if (S.playMode !== "edit") $("#playMode button[data-v=edit]").click();
    if (hit && hit.kind === "text") {
      S.selText = hit.t.id;
      S.sbDrag = { kind: "text", part: hit.part, id: hit.t.id, x0: x, start: hit.t.start, end: hit.t.end, snap: snapshot(), moved: false };
      if (S.tab !== "text") switchTab("text"); else renderText();
      seekOut(hit.part === "end" ? Math.max(hit.t.start, hit.t.end - 0.05) : hit.t.start);
    } else if (hit && hit.kind === "sfx") {
      S.selSfx = hit.m.id; S.selKind = "sfx";
      S.sbDrag = { kind: "sfx", id: hit.m.id, x0: x, t: hit.m.t, snap: snapshot(), moved: false };
      seekOut(hit.m.t);
    } else {
      if (hit && hit.kind === "clip") S.selKind = "clip";
      if (hit && hit.kind === "clip" && S.sel !== hit.it.clip.id) { S.sel = hit.it.clip.id; renderClips(); drawTimeline(); }
      S.sbDrag = { kind: "scrub" };
      seekOut(sbT(x, W, total));
    }
    drawSeqbar();
  });
  cv.addEventListener("pointermove", e => {
    const [x, y] = pos(e), W = cv.clientWidth, total = seqTotal() || 1, d = S.sbDrag;
    if (!d) {
      const hit = P() && P().status === "ready" ? hitSeqbar(x, y) : null;
      cv.style.cursor = hit && hit.kind === "text" ? (hit.part === "move" ? "grab" : "ew-resize") : hit && hit.kind === "sfx" ? "grab" : "pointer";
      return;
    }
    if (d.kind === "scrub") { seekOut(sbT(x, W, total)); return; }
    if (!d.moved && Math.abs(x - d.x0) < 3) return;
    d.moved = true;
    const dt = (x - d.x0) / Math.max(1, W - 12) * total;
    const snapT = t => {
      const thr = 6 / Math.max(1, W - 12) * total;
      for (const c of [0, total, ...seqItems().map(k => k.o0)]) if (Math.abs(c - t) < thr) return c;
      return t;
    };
    if (d.kind === "sfx") {
      const m = seqSfx().find(k => k.id === d.id);
      if (m) m.t = +clamp(snapT(d.t + dt), 0, total).toFixed(2);
    } else {
      const t = seqTexts().find(k => k.id === d.id);
      if (!t) return;
      const len = d.end - d.start;
      if (d.part === "move") { const s = clamp(snapT(d.start + dt), 0, Math.max(0, total - len)); t.start = +s.toFixed(2); t.end = +(s + len).toFixed(2); }
      else if (d.part === "start") t.start = +clamp(snapT(d.start + dt), 0, t.end - 0.2).toFixed(2);
      else t.end = +clamp(snapT(d.end + dt), t.start + 0.2, total).toFixed(2);
      seekOut(d.part === "end" ? Math.max(t.start, t.end - 0.05) : t.start);
    }
    drawSeqbar();
  });
  const end = () => {
    const d = S.sbDrag;
    S.sbDrag = null;
    if (!d || d.kind === "scrub" || !d.moved) return;
    pushHist(d.snap);
    if (d.kind === "sfx") seqSfx().sort((a, b) => a.t - b.t);
    changed();
  };
  cv.addEventListener("pointerup", end);
  cv.addEventListener("pointercancel", end);
}

/* Arrastar textos e escolher o ponto do zoom direto na prévia. */
function bindScreen() {
  const cv = $("#screen");
  const pos = e => { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) * cv.width / r.width, (e.clientY - r.top) * cv.height / r.height]; };
  const textAt = (px, py) => [...(S.textHits || [])].reverse().find(h => px >= h.x0 && px <= h.x1 && py >= h.y0 && py <= h.y1);
  cv.addEventListener("pointerdown", e => {
    if (!P() || P().status !== "ready" || e.button !== 0) return;
    const [px, py] = pos(e);
    if (S.pickZoom) {
      const c = curClips().find(k => k.id === S.pickZoom);
      S.pickZoom = null;
      cv.style.cursor = "";
      if (!c) return;
      const xf = S.viewXf || { z: 1, x0: 0, y0: 0 };
      checkpoint();
      c.zoom_x = +clamp((px / xf.z + xf.x0) / cv.width, 0, 1).toFixed(4);
      c.zoom_y = +clamp((py / xf.z + xf.y0) / cv.height, 0, 1).toFixed(4);
      if (num(c.zoom, 1) <= 1.001) c.zoom = 1.3;
      changed();
      toast("Ponto do zoom definido. O zoom aproxima nesse ponto.");
      return;
    }
    const hit = textAt(px, py);
    if (!hit) return;
    const t = seqTexts().find(k => k.id === hit.id);
    if (!t) return;
    pause();
    cv.setPointerCapture(e.pointerId);
    S.textDrag = { id: t.id, dx: px - t.x * cv.width, dy: py - t.y * cv.height, snap: snapshot(), moved: false };
    if (S.selText !== t.id || S.tab !== "text") { S.selText = t.id; if (S.tab !== "text") switchTab("text"); else renderText(); }
    requestDraw();
  });
  cv.addEventListener("pointermove", e => {
    const [px, py] = pos(e), d = S.textDrag;
    if (!d) {
      cv.style.cursor = S.pickZoom ? "crosshair" : (P() && textAt(px, py) ? "move" : "");
      return;
    }
    const t = seqTexts().find(k => k.id === d.id);
    if (!t) return;
    d.moved = true;
    let x = clamp((px - d.dx) / cv.width, 0.02, 0.98), y = clamp((py - d.dy) / cv.height, 0.02, 0.98);
    if (Math.abs(x - 0.5) < 0.012) x = 0.5;
    t.x = +x.toFixed(4); t.y = +y.toFixed(4);
    requestDraw();
  });
  const end = () => {
    const d = S.textDrag;
    S.textDrag = null;
    if (!d || !d.moved) return;
    pushHist(d.snap);
    saveSoon();
    if (S.tab === "text") renderText();
  };
  cv.addEventListener("pointerup", end);
  cv.addEventListener("pointercancel", end);
}

/* ---------------------------------------------------------- aba Texto */
function textCard(t) {
  const sel = t.id === S.selText;
  const head = `<div class="head" data-act="selText" data-id="${t.id}"><b>${esc(textLines(t.text).join(" · ") || "(vazio)")}</b>
    <span class="muted small">${fmt(t.start)}–${fmt(t.end)}</span>
    <button class="x" data-act="delText" data-id="${t.id}" title="Apagar">✕</button></div>`;
  if (!sel) return `<div class="short-card">${head}</div>`;
  const opts = (map, v) => Object.entries(map).map(([k, l]) => `<option value="${k}" ${k === v ? "selected" : ""}>${l}</option>`).join("");
  return `<div class="short-card sel">${head}<div class="fields">
    <label class="full">Texto (Enter quebra a linha) <textarea rows="2" data-bind="text.text" data-id="${t.id}" maxlength="200">${esc(t.text)}</textarea></label>
    <label>Início <span class="tin"><input type="text" data-bind="text.start" data-t="time" data-id="${t.id}" value="${fmt(t.start, 2)}"><button class="btn small" data-act="textIn" data-id="${t.id}" title="Começa no cursor">⇤</button></span></label>
    <label>Fim <span class="tin"><input type="text" data-bind="text.end" data-t="time" data-id="${t.id}" value="${fmt(t.end, 2)}"><button class="btn small" data-act="textOut" data-id="${t.id}" title="Termina no cursor">⇥</button></span></label>
    <label>Estilo <select data-bind="text.style" data-id="${t.id}">${opts(TEXT_STYLE_LABEL, t.style)}</select></label>
    <label>Animação <select data-bind="text.anim" data-id="${t.id}">${opts(TEXT_ANIM_LABEL, t.anim)}</select></label>
    <label>Cor do texto <input type="color" data-bind="text.color" data-id="${t.id}" value="${esc(t.color || "#FFFFFF")}"></label>
    <label>Cor da caixa <input type="color" data-bind="text.box_color" data-id="${t.id}" value="${esc(t.box_color || "#000000")}" ${t.style === "box" ? "" : "disabled"}></label>
    <div class="full sliders">
      ${sliderRow("text.size", "Tamanho", 0.03, 0.2, 0.005, t.size, { def: 0.08, data: { id: t.id } })}
      ${sliderRow("text.x", "Posição horizontal", 0, 1, 0.01, t.x, { def: 0.5, data: { id: t.id } })}
      ${sliderRow("text.y", "Posição vertical", 0, 1, 0.01, t.y, { def: 0.5, data: { id: t.id } })}
    </div>
    <div class="full row gap">
      <button class="btn small" data-act="textPos" data-id="${t.id}" data-v="0.18">Topo</button>
      <button class="btn small" data-act="textPos" data-id="${t.id}" data-v="0.5">Centro</button>
      <button class="btn small" data-act="textPos" data-id="${t.id}" data-v="${curShort() ? 0.7 : 0.85}">Base</button>
      <span class="spacer"></span>
      <button class="btn small" data-act="dupText" data-id="${t.id}">Duplicar</button>
    </div></div></div>`;
}
function renderText() {
  const el = $("#tab-text");
  if (!el || !P() || P().status !== "ready") return;
  const sh = curShort(), lg = P().logo;
  const list = [...seqTexts()].sort((a, b) => a.start - b.start);
  const presets = Object.entries(TEXT_PRESETS).map(([k, v]) => `<button class="btn small" data-act="addText" data-k="${k}">+ ${v.label}</button>`).join("");
  let logo = `<label class="btn small file">Enviar logo (PNG transparente)<input type="file" accept=".png,.jpg,.jpeg,.webp" data-act="logoFile"></label>`;
  if (lg && lg.file) {
    const pos = Object.entries(LOGO_POS_LABEL).map(([k, l]) => `<option value="${k}" ${k === (lg.pos || "tr") ? "selected" : ""}>${l}</option>`).join("");
    logo = `<div class="row gap"><img class="logo-thumb" src="/api/projects/${P().id}/media/logo?v=${lg.v || 1}" alt="">
      <span class="small">${esc(lg.name || "logo")}</span><span class="spacer"></span>
      <button class="btn small" data-act="delLogo">Remover</button></div>
      <div class="sliders">
        <label class="check"><input type="checkbox" data-bind="logo.enabled" ${lg.enabled !== false ? "checked" : ""}> Mostrar o logo</label>
        <label class="sel-row">Posição <select data-bind="logo.pos">${pos}</select></label>
        ${sliderRow("logo.size", "Tamanho", 0.05, 0.35, 0.01, lg.size ?? 0.14, { def: 0.14 })}
        ${sliderRow("logo.opacity", "Opacidade", 0.1, 1, 0.05, lg.opacity ?? 0.85, { def: 0.85 })}
        <label class="check"><input type="checkbox" data-bind="logo.main" ${lg.main !== false ? "checked" : ""}> No vídeo principal</label>
        <label class="check"><input type="checkbox" data-bind="logo.shorts" ${lg.shorts !== false ? "checked" : ""}> Nos cortes verticais (fora da área da interface do app)</label>
      </div>`;
  }
  el.innerHTML = `
    <p class="hint">Textos da sequência <b>${esc(sh ? `${platLabel(sh.platform)}: ${sh.name}` : "Vídeo principal")}</b>. Entram no ponto do cursor; arraste na prévia para posicionar e na faixa roxa (acima da linha do tempo) para mudar o tempo. Atalho: <b>T</b>.</p>
    <div class="row gap">${presets}</div>
    <div class="clip-list">${list.map(textCard).join("") || '<p class="hint">Nenhum texto nesta sequência.</p>'}</div>
    <h4>Logo / marca d'água</h4>
    <p class="hint">Fica no vídeo inteiro, por cima de tudo. No vertical, o editor desvia da área coberta pelos botões do app.</p>
    ${logo}`;
}

/* ------------------------------------------------------------- painéis */
function switchTab(name) {
  S.tab = name;
  for (const b of $$("#tabs button")) b.classList.toggle("on", b.dataset.tab === name);
  for (const t of $$(".tab")) t.classList.toggle("on", t.id === `tab-${name}`);
}

function renderPanels() {
  if (!P()) return;
  if (P().status !== "ready") {
    for (const t of $$(".tab")) t.innerHTML = `<p class="hint">Aguardando a análise do vídeo…</p>`;
    return;
  }
  renderClips();
  renderText();
  renderColor();
  renderAudio();
  renderShorts();
  renderCaptions();
  renderPublish();
  renderExport();
}

function sliderRow(bind, label, min, max, step, val, extra = {}) {
  const attrs = Object.entries(extra.data || {}).map(([k, v]) => `data-${k}="${esc(v)}"`).join(" ");
  const v = num(val, extra.def ?? min);
  return `<label><span>${label}${extra.slow ? ' <span class="slow">· exporta mais devagar</span>' : ""}</span>` +
    `<input type="range" data-bind="${bind}" ${attrs} min="${min}" max="${max}" step="${step}" value="${v}"${extra.def !== undefined ? ` data-def="${extra.def}"` : ""}>` +
    `<input type="number" data-bind="${bind}" ${attrs} min="${min}" max="${max}" step="${step}" value="${+v.toFixed(3)}"></label>`;
}

function summaryHtml() {
  const p = P(), sh = curShort(), items = seqItems(), total = seqTotal(items);
  let ok, target;
  if (sh) {
    const r = shortRule(sh);
    ok = total >= r.min - 0.5 && total <= r.max + 0.5;
    target = `${r.min}–${r.max} s (ideal ${r.ideal} s)`;
  } else {
    const td = +p.target_duration || 0;
    ok = Math.abs(total - td) <= Math.max(1.5, td * 0.02);
    target = fmt(td, 0);
  }
  return `Duração final <b class="${ok ? "ok" : "warn"}">${fmt(total)}</b> · alvo ${target} · ${items.length} clipe(s) ativos`;
}
function updateSummary() { const el = $("#clipSum"); if (el) el.innerHTML = summaryHtml(); }

function clipMeta(c, i) {
  const fx = [];
  if (c.freeze) {
    if (+c.zoom > 1.001) fx.push(`zoom ${(+c.zoom).toFixed(2)}`);
    if (c.transition && c.transition !== "cut") fx.push(TR_LABEL[c.transition]);
    return `<span class="dot" style="background:${clipColor(c)}"></span>${i + 1}. ❄ quadro em ${fmt(c.start)} · ${freezeHold(c).toFixed(1)} s${fx.length ? ` · ${fx.join(" · ")}` : ""}`;
  }
  if (c.transition && c.transition !== "cut") fx.push(TR_LABEL[c.transition]);
  if (c.mute) fx.push("mudo"); else if (num(c.volume, 1) !== 1) fx.push(`som ${Math.round(num(c.volume, 1) * 100)}%`);
  if (+c.speed !== 1) fx.push(`${+(+c.speed).toFixed(2)}x${+c.ramp > 0 ? " com rampa" : ""}`);
  if (+c.zoom > 1.001) fx.push(`zoom ${(+c.zoom).toFixed(2)}`);
  return `<span class="dot" style="background:${clipColor(c)}"></span>${i + 1}. ${fmt(c.start)}–${fmt(c.end)} · ${clipOutLen(c).toFixed(1)} s${fx.length ? ` · ${fx.join(" · ")}` : ""}${c.kind === "teaser" ? " · abertura" : ""}`;
}

function renderClips() {
  const p = P(), sh = curShort(), list = curClips();
  const seqOpts = [`<option value="main">Vídeo principal (YouTube)</option>`].concat((p.shorts || []).map(s =>
    `<option value="${s.id}" ${s.id === S.seq ? "selected" : ""}>${esc(platLabel(s.platform))}: ${esc(s.name)}</option>`)).join("");
  const speeds = [0.25, 0.33, 0.5, 0.6, 0.75, 1, 1.25, 1.5, 2, 3, 4];
  const rows = list.map((c, i) => {
    let edit = "";
    if (c.id === S.sel) {
      const sp = speeds.includes(+c.speed) ? speeds : [...speeds, +c.speed].sort((a, b) => a - b);
      const trOpts = Object.entries(TR_LABEL).map(([k, l]) => `<option value="${k}" ${(c.transition || "cut") === k ? "selected" : ""}>${l}</option>`).join("");
      const common = `
        <label>Transição de entrada <select data-bind="clip.transition" data-id="${c.id}">${trOpts}</select></label>
        <label>Duração da transição (s) <input type="number" data-bind="clip.transition_dur" data-id="${c.id}" min="0.1" max="2" step="0.05" value="${num(c.transition_dur, 0) || TR_DEF[c.transition] || 0.3}" ${TR_DEF[c.transition] ? "" : "disabled"}></label>
        <label>Ponto do zoom (horizontal) <input type="range" data-bind="clip.zoom_x" data-id="${c.id}" min="0" max="1" step="0.01" value="${num(c.zoom_x, 0.5)}"></label>
        <label>Ponto do zoom (vertical) <input type="range" data-bind="clip.zoom_y" data-id="${c.id}" min="0" max="1" step="0.01" value="${num(c.zoom_y, 0.5)}"></label>`;
      const audio = c.freeze ? "" : `
        <label>Volume do som (1 = original) <input type="range" data-bind="clip.volume" data-id="${c.id}" min="0" max="2" step="0.05" value="${num(c.volume, 1)}" ${c.mute ? "disabled" : ""}></label>
        <label class="check-inline"><input type="checkbox" data-bind="clip.mute" data-id="${c.id}" ${c.mute ? "checked" : ""}> Sem som (mudo)</label>`;
      edit = c.freeze ? `<div class="clip-edit">
        <label>Quadro em <input type="text" data-bind="clip.start" data-t="time" data-id="${c.id}" value="${fmt(c.start, 2)}"></label>
        <label>Duração (s) <input type="number" data-bind="clip.hold" data-id="${c.id}" min="0.1" max="10" step="0.1" value="${freezeHold(c)}"></label>
        <label>Zoom <input type="number" data-bind="clip.zoom" data-id="${c.id}" min="1" max="2" step="0.01" value="${+c.zoom || 1}"></label>
        <label>Tempo do zoom (s, 0 = automático) <input type="number" data-bind="clip.zoom_ease" data-id="${c.id}" min="0" max="10" step="0.05" value="${num(c.zoom_ease, 0)}"></label>
        ${common}
        <div class="full row gap">
          <button class="btn small" data-act="pickZoom" data-cid="${c.id}" title="Clique na prévia no ponto que o zoom deve aproximar">⌖ Escolher ponto na imagem</button>
          <button class="btn small" data-act="trAll" data-cid="${c.id}" title="Usa esta transição em todos os cortes">Transição em todos</button>
          <button class="btn small" data-act="dup" data-cid="${c.id}">Duplicar</button>
        </div></div>` : `<div class="clip-edit">
        <label>Início <input type="text" data-bind="clip.start" data-t="time" data-id="${c.id}" value="${fmt(c.start, 2)}"></label>
        <label>Fim <input type="text" data-bind="clip.end" data-t="time" data-id="${c.id}" value="${fmt(c.end, 2)}"></label>
        <label>Velocidade <select data-bind="clip.speed" data-t="num" data-id="${c.id}">${sp.map(s => `<option value="${s}" ${+c.speed === s ? "selected" : ""}>${s}x${s < 1 ? " (lenta)" : s > 1 ? " (rápida)" : ""}</option>`).join("")}</select></label>
        <label>Rampa (s) <input type="number" data-bind="clip.ramp" data-id="${c.id}" min="0" max="2" step="0.05" value="${+c.ramp || 0}"></label>
        <label>Zoom <input type="number" data-bind="clip.zoom" data-id="${c.id}" min="1" max="2" step="0.01" value="${+c.zoom || 1}"></label>
        <label>Entrada do zoom (s) <input type="number" data-bind="clip.zoom_ease" data-id="${c.id}" min="0" max="2" step="0.02" value="${+c.zoom_ease || 0.12}"></label>
        ${common}${audio}
        <div class="full row gap">
          <button class="btn small" data-act="pickZoom" data-cid="${c.id}" title="Clique na prévia no ponto que o zoom deve aproximar">⌖ Ponto do zoom</button>
          <button class="btn small" data-act="trAll" data-cid="${c.id}" title="Usa esta transição em todos os cortes">Transição em todos</button>
          <button class="btn small" data-act="impact" data-cid="${c.id}" title="Câmera lenta com rampa e zoom no lance">⚡ Impacto</button>
          <button class="btn small" data-act="clearfx" data-cid="${c.id}">Sem efeitos</button>
          <button class="btn small" data-act="dup" data-cid="${c.id}">Duplicar</button>
          ${S.seq === "main" ? `<button class="btn small" data-act="toShort" data-cid="${c.id}" title="Cria um corte vertical com este clipe">→ Vertical</button>` : ""}
        </div></div>`;
    }
    return `<div class="clip-row ${c.id === S.sel ? "sel" : ""} ${c.enabled === false ? "off" : ""}" data-cid="${c.id}">
      <span class="handle" title="Arraste para mudar a ordem">⠿</span>
      <input type="checkbox" data-bind="clip.enabled" data-id="${c.id}" ${c.enabled !== false ? "checked" : ""} title="Usar este clipe">
      <div><div class="lbl"><input type="text" data-bind="clip.label" data-id="${c.id}" value="${esc(c.label)}" placeholder="Clipe ${i + 1}" maxlength="80"></div>
        <div class="meta" data-meta="${c.id}">${clipMeta(c, i)}</div></div>
      <div class="acts"><button class="x" data-act="up" data-cid="${c.id}" title="Subir">↑</button><button class="x" data-act="down" data-cid="${c.id}" title="Descer">↓</button><button class="x" data-act="del" data-cid="${c.id}" title="Apagar">✕</button></div>
      ${edit}</div>`;
  }).join("");
  const markers = (p.markers || []).map((m, i) =>
    `<span class="chip"><a href="#" data-act="goMarker" data-t="${m}">${fmt(m)}</a><button class="x" data-act="delMarker" data-i="${i}" title="Remover">✕</button></span>`).join("");
  const briefText = S.briefDraft ?? ((p.options || {}).brief || "");
  const br = p.brief_result;
  const briefBox = sh ? "" : `<details class="box brief-edit" ${S.briefOpen ? "open" : ""} data-briefbox>
      <summary>Seu pedido${(p.options || {}).brief ? "" : " (nenhum)"}</summary>
      <textarea id="briefEdit" rows="3" maxlength="1000" placeholder="${esc(BRIEF_PH[p.mode] || BRIEF_PH.free)}">${esc(briefText)}</textarea>
      ${br && br.text ? `<div class="brief-out">${briefHtml(br, { suggest: false })}</div>` : ""}
      <div class="row gap"><button class="btn small primary" data-act="briefRedo">⚡ Refazer a pré-edição com este pedido</button></div>
      <p class="hint">O pedido escolhe os lances, a ordem, o ritmo e os cortes, e depois aplica os comandos (cor, efeitos, textos). O botão ⚡ Pré-editar do topo também segue o pedido salvo.</p>
    </details>`;
  $("#tab-clips").innerHTML = `
    ${briefBox}
    <label class="sel-row muted small">Sequência em edição <select data-act="seq">${seqOpts}</select></label>
    <div class="box small" id="clipSum">${summaryHtml()}</div>
    ${!sh ? (p.warnings || []).map(w => `<div class="warnbox">${esc(w)}</div>`).join("") : ""}
    <div class="row gap">
      <button class="btn small" data-act="addClip" title="Novo clipe de 3 s no cursor (ou duplo clique na linha do tempo)">+ Clipe</button>
      <button class="btn small" data-act="split" title="Divide o clipe no cursor (S)">Dividir</button>
      <button class="btn small" data-act="freeze" title="Congela o quadro do cursor (F)">❄ Congelar</button>
      <button class="btn small" data-act="sort" title="Coloca os clipes em ordem cronológica">Ordem do jogo</button>
      ${S.seq === "main" ? `<button class="btn small" data-act="toShort" title="Cria um corte vertical com o clipe selecionado">→ Vertical</button>` : ""}
    </div>
    <p class="hint">Cores: <span style="color:${CLIP_COLORS.base}">■</span> normal · <span style="color:${CLIP_COLORS.slow}">■</span> câmera lenta · <span style="color:${CLIP_COLORS.fast}">■</span> acelerado · <span style="color:${CLIP_COLORS.teaser}">■</span> abertura (gancho) · <span style="color:${CLIP_COLORS.freeze}">■</span> congelado. A ordem da lista é a ordem do vídeo. Clique num clipe para ver velocidade, zoom, transição e volume.</p>
    <div class="clip-list" id="clipList">${rows || '<p class="hint">Nenhum clipe. Dê um duplo clique na linha do tempo para criar.</p>'}</div>
    <h4>Marcadores</h4>
    <p class="hint">Aperte <b>M</b> para marcar o momento atual. A pré-edição sempre inclui os momentos marcados. Duplo clique no marcador (na régua) apaga.</p>
    <div class="chips">${markers || '<span class="muted small">Nenhum marcador.</span>'}</div>`;
}

const COLOR_PRESETS = {
  auto: "Automático", neutral: "Só correção", vivid: "Vivo", punchy: "Contraste forte", soft: "Suave",
};
function colorPreset(k) {
  const p = P(), auto = p.color_auto || {}, look = p.color_look || S.neutral;
  const base = combineColor(auto, look);
  const keep = { lut: p.color.lut, lut_mix: p.color.lut_mix };
  let c;
  if (k === "auto") c = { ...S.neutral, ...base };
  else if (k === "neutral") c = { ...S.neutral, black: auto.black ?? 0, white: auto.white ?? 1, gamma: clamp(auto.gamma ?? 1, 0.8, 1.4), sharpen: 0.2 };
  else if (k === "vivid") c = { ...S.neutral, ...base, saturation: clamp((base.saturation || 1) * 1.15, 0, 3), contrast: clamp((base.contrast || 1) * 1.04, 0.3, 2.5), sharpen: Math.max(0.4, base.sharpen || 0) };
  else if (k === "punchy") c = { ...S.neutral, ...base, contrast: clamp((base.contrast || 1) * 1.12, 0.3, 2.5), gamma: clamp((base.gamma || 1) * 1.05, 0.3, 3), saturation: clamp((base.saturation || 1) * 1.08, 0, 3), sharpen: 0.6 };
  else c = { ...S.neutral, ...base, contrast: clamp((base.contrast || 1) * 0.92, 0.3, 2.5), saturation: clamp((base.saturation || 1) * 0.92, 0, 3), sharpen: 0.15 };
  checkpoint();
  p.color = { ...c, ...Object.fromEntries(Object.entries(keep).filter(([, v]) => v !== undefined)) };
  updateColorFilter();
  renderColor();
  saveSoon();
}

function renderColor() {
  const p = P(), c = { ...S.neutral, ...(p.color || {}) }, n = S.neutral;
  const sl = (k, label, min, max, step, slow) => sliderRow(`color.${k}`, label, min, max, step, c[k], { def: n[k], slow });
  const lut = p.lut;
  $("#tab-color").innerHTML = `
    <div class="row gap">${Object.entries(COLOR_PRESETS).map(([k, v]) => `<button class="btn small" data-act="cpreset" data-k="${k}">${v}</button>`).join("")}</div>
    <p class="hint">A pré-edição já corrigiu níveis, gama e saturação a partir da análise e aplicou o visual do modo. Duplo clique num controle volta ao neutro. Segure <b>Antes/Depois</b> (ou a tecla C) para comparar.</p>
    <div class="sliders">
      ${sl("black", "Preto (níveis)", 0, 0.3, 0.005)}
      ${sl("white", "Branco (níveis)", 0.6, 1, 0.005)}
      ${sl("brightness", "Brilho", -0.3, 0.3, 0.005)}
      ${sl("contrast", "Contraste", 0.5, 1.8, 0.01)}
      ${sl("gamma", "Meios-tons (gama)", 0.5, 2, 0.01)}
      ${sl("saturation", "Saturação", 0, 2.5, 0.01)}
      ${sl("sharpen", "Nitidez (compensa a compressão das plataformas)", 0, 1.5, 0.05)}
      ${sl("vibrance", "Vibrance", -1, 1.5, 0.05, true)}
      ${sl("temperature", "Temperatura (frio ↔ quente)", -1, 1, 0.02, true)}
      ${sl("tint", "Tom (verde ↔ magenta)", -1, 1, 0.02, true)}
    </div>
    <h4>LUT (.cube)</h4>
    ${lut ? `<div class="box small"><b>${esc(lut.name)}</b> · ${lut.size}³
        <label class="check"><input type="checkbox" data-bind="color.lut" ${c.lut ? "checked" : ""}> Usar a LUT</label>
        ${sliderRow("color.lut_mix", "Intensidade da LUT", 0, 1, 0.01, c.lut_mix ?? 1, { def: 1 })}
        <div class="row gap"><button class="btn small danger" data-act="delLut">Remover LUT</button></div>
        <p class="hint">A LUT não aparece na prévia ao vivo: confira com <b>Quadro exato</b> (E).</p></div>`
      : `<label class="btn small file">Enviar LUT .cube<input type="file" accept=".cube" data-act="lutFile"></label>
         <p class="hint">Use uma LUT de cor feita para vídeo Rec.709 (as de "log" deixam o jogo estranho).</p>`}
    <p class="hint">A prévia de cor é aproximada; o arquivo final usa os filtros do FFmpeg. ${CAN_FILTER ? "" : "<b>Este navegador não mostra a cor na prévia</b>: use Quadro exato."}</p>`;
}

function renderAudio() {
  const p = P(), a = p.audio || {}, tracks = a.tracks || [];
  const roleOpts = r => [["game", "Jogo"], ["voice", "Voz (microfone)"], ["off", "Desligada"]].map(([k, v]) => `<option value="${k}" ${r === k ? "selected" : ""}>${v}</option>`).join("");
  const monoOpts = m => [["", "Normal (estéreo)"], ["left", "Só no canal esquerdo → centro"], ["right", "Só no canal direito → centro"]].map(([k, v]) => `<option value="${k}" ${(m || "") === k ? "selected" : ""}>${v}</option>`).join("");
  const trackHtml = tracks.map((t, i) => `<div class="track">
      <span class="tname" title="${esc(t.title)}">Faixa ${t.index + 1}: ${esc(t.title || "")}</span>
      <select data-bind="track.role" data-idx="${i}">${roleOpts(t.role)}</select>
      <div class="tctl">
        <label>Volume <input type="range" data-bind="track.volume" data-idx="${i}" min="0" max="2" step="0.05" value="${num(t.volume, 1)}"></label>
        <label>Canais <select data-bind="track.mono_fix" data-t="nullstr" data-idx="${i}">${monoOpts(t.mono_fix)}</select></label>
      </div></div>`).join("");
  const m = p.music;
  const sl = (k, label, min, max, step, def) => sliderRow(`audio.${k}`, label, min, max, step, a[k] ?? def, { def });
  $("#tab-audio").innerHTML = `
    <h4>Faixas do arquivo</h4>
    ${tracks.length ? trackHtml : '<p class="hint">O vídeo não tem áudio.</p>'}
    ${tracks.length > 1 ? '<p class="hint">Detectei as faixas automaticamente (jogo × microfone e voz gravada em um canal só). Confira se está certo.</p>' : ""}
    <h4>Mixagem</h4>
    <div class="sliders">
      ${sl("game_volume", "Volume do jogo", 0, 2, 0.05, 1)}
      ${sl("voice_volume", "Volume da voz", 0, 2, 0.05, 1)}
      ${sl("voice_enhance", "Tratamento da voz (ruído, sibilância, presença)", 0, 2, 0.05, 1)}
      ${sl("compressor", "Compressor (segura tiros e explosões)", 0, 2, 0.05, 1)}
      ${sl("highpass", "Corte de graves (Hz)", 0, 200, 5, 30)}
      ${sl("sfx", "Efeitos automáticos (whoosh/impacto nas câmeras lentas)", 0, 2, 0.05, 0)}
      ${sl("fade_in", "Fade in (s)", 0, 5, 0.05, 0.15)}
      ${sl("fade_out", "Fade out (s)", 0, 10, 0.1, 1)}
      ${sl("loudness", "Volume final do vídeo principal (LUFS)", -24, -8, 0.5, -14)}
      ${sl("short_loudness", "Volume final dos verticais (LUFS)", -24, -8, 0.5, -14)}
    </div>
    <p class="hint">−14 LUFS com pico de −1 dBTP é o nível que YouTube, TikTok e Instagram usam: mais alto que isso, o app abaixa (e o limitador já teria esmagado os tiros); mais baixo, o vídeo soa fraco.</p>
    <h4>Efeitos sonoros</h4>
    ${sfxHtml()}
    <h4>Música</h4>
    ${m ? `<div class="box small"><b>${esc(m.name)}</b><br><span class="muted">${m.bpm ? `${Math.round(m.bpm)} BPM` : ""}${m.drop != null ? ` · drop em ${fmt(m.drop)}` : ""} · ${fmt(m.duration || 0, 0)}</span>
        <div class="sliders" style="margin-top:8px">
          ${sl("music_volume", "Volume da música", 0, 1, 0.01, 0.22)}
          ${sl("ducking", "Abaixar sob a voz e o jogo", 0, 2, 0.05, 1)}
          <label><span>Começar a música em (s)</span><input type="range" data-bind="audio.music_offset" min="0" max="${Math.max(1, Math.floor(m.duration || 1))}" step="0.1" value="${num(a.music_offset)}"><input type="number" data-bind="audio.music_offset" min="0" max="3600" step="0.1" value="${num(a.music_offset)}"></label>
        </div>
        <div class="row gap">
          <button class="btn small" data-act="beatMain" title="Move o fim dos clipes normais para cair na batida">Cortes na batida (principal)</button>
          ${curShort() ? `<button class="btn small" data-act="beatShort">Cortes na batida (este vertical)</button>` : ""}
        </div>
        <div class="row gap"><label class="btn small file">Trocar música<input type="file" accept="audio/*,.mp3,.wav,.m4a,.ogg,.flac,.opus" data-act="musicFile"></label><button class="btn small danger" data-act="delMusic">Remover</button></div>
        <p class="hint">O início sugerido alinha o drop da música com o melhor lance.</p></div>`
      : `<label class="btn small file">Adicionar música<input type="file" accept="audio/*,.mp3,.wav,.m4a,.ogg,.flac,.opus" data-act="musicFile"></label>
         <p class="hint">Use música livre de direitos (biblioteca de áudio do YouTube ou sons do próprio app). Música com direitos pode bloquear ou tirar a monetização do vídeo.</p>`}`;
}

function sfxHtml() {
  const sh = curShort();
  const names = Object.keys(S.sfx || {});
  const opt = v => names.map(k => `<option value="${k}" ${k === v ? "selected" : ""}>${esc(sfxLabel(k))}</option>`).join("");
  const rows = seqSfx().map(m => `<div class="sfx-row ${m.id === S.selSfx ? "sel" : ""}">
      <input type="text" data-bind="sfx.t" data-t="time" data-id="${m.id}" value="${fmt(m.t, 2)}" title="Momento do som (o whoosh e a subida terminam aqui)">
      <select data-bind="sfx.name" data-id="${m.id}">${opt(m.name)}</select>
      <input type="range" data-bind="sfx.volume" data-id="${m.id}" min="0" max="2" step="0.05" value="${num(m.volume, 1)}" title="Volume">
      <button class="x" data-act="sfxPlay" data-id="${m.id}" title="Ouvir">▶</button>
      <button class="x" data-act="sfxGo" data-id="${m.id}" title="Ir até ele">↦</button>
      <button class="x" data-act="delSfx" data-id="${m.id}" title="Apagar">✕</button></div>`).join("");
  return `<p class="hint">Na sequência <b>${esc(sh ? `${platLabel(sh.platform)}: ${sh.name}` : "Vídeo principal")}</b>, no ponto do cursor. O tempo marcado é o "batida" do som: o whoosh e a subida terminam nele, o impacto começa nele.</p>
    <div class="row gap"><select id="sfxAdd">${opt("whoosh")}</select><button class="btn small" data-act="addSfx">+ No cursor</button></div>
    <div class="sfx-list">${rows || '<p class="hint">Nenhum efeito colocado à mão.</p>'}</div>`;
}

function renderShorts() {
  const p = P(), pref = shortsPref();
  const groups = PLATFORM_ORDER.map(pk => {
    const list = (p.shorts || []).filter(s => s.platform === pk);
    if (!list.length && pk === "tiktok60") return "";
    const r = (modeInfo().short_rules || {})[pk];
    return `<div class="short-group"><h4><span>${esc(platLabel(pk))}</span><span>${r ? `${r.min}–${r.max} s · ideal ${r.ideal} s` : ""}</span></h4>
      ${list.map(shortCard).join("") || '<p class="hint">Nenhum corte para esta plataforma.</p>'}</div>`;
  }).join("");
  $("#tab-shorts").innerHTML = `
    <div class="row gap">
      <label class="small muted">Por plataforma <input type="number" id="shortsCount" min="0" max="8" value="${pref.count}" style="width:52px"></label>
      <label class="small check"><input type="checkbox" id="shortsT60" ${pref.tiktok60 ? "checked" : ""}> + compilado 1 min</label>
      <button class="btn small" data-act="regenShorts" title="Gera os cortes de novo a partir da análise">Refazer cortes</button>
    </div>
    <p class="hint">Cada corte já abre no lance (gancho nos 2 primeiros segundos), tem texto de gancho, legendas e respeita a área coberta pelo app. Clique num corte para editá-lo: a prévia e a linha do tempo passam a mostrar ele.</p>
    ${groups}
    <div class="row gap"><button class="btn small" data-act="toShort">+ Novo corte do clipe selecionado</button></div>`;
}

function shortCard(s) {
  const sel = s.id === S.seq;
  const items = sel ? seqItems() : buildSeq(s.clips || []);
  const len = seqTotal(items), r = shortRule(s);
  const ok = len >= r.min - 0.5 && len <= r.max + 0.5;
  let fields = "";
  if (sel) {
    const fc = s.facecam || {};
    const lay = (v, l) => `<button data-act="layout" data-sid="${s.id}" data-v="${v}" class="${(s.layout || "crop") === v ? "on" : ""}">${l}</button>`;
    const caps = (s.captions || []).map((c, i) => `<div class="cap-row"><span class="muted">${fmt(c.start)}</span><input type="text" data-cap="${i}" data-sid="${s.id}" value="${esc(c.text)}"></div>`).join("");
    const hasKillfeed = (modeInfo().regions || []).some(x => x.role === "killfeed");
    fields = `<div class="fields">
      <label class="full">Nome <input type="text" data-bind="short.name" data-sid="${s.id}" value="${esc(s.name)}" maxlength="80"></label>
      <label class="full">Texto do gancho (aparece no começo) <input type="text" data-bind="short.hook_text" data-sid="${s.id}" value="${esc(s.hook_text)}" maxlength="60" placeholder="Ex.: ESSE FLICK..."></label>
      <label>Gancho na tela (s) <input type="number" data-bind="short.hook_seconds" data-sid="${s.id}" min="0" max="10" step="0.5" value="${num(s.hook_seconds, 2.5)}"></label>
      <label>Plataforma <select data-bind="short.platform" data-sid="${s.id}">${PLATFORM_ORDER.map(k => `<option value="${k}" ${s.platform === k ? "selected" : ""}>${esc(platLabel(k))}</option>`).join("")}</select></label>
      <div class="full"><span class="muted small">Enquadramento</span><br><div class="seg small">${lay("crop", "Recorte")}${lay("blur", "Desfocado")}${lay("split", "Facecam + jogo")}</div></div>
      <label>Posição horizontal <input type="range" data-bind="short.crop_x" data-sid="${s.id}" min="0" max="1" step="0.01" value="${num(s.crop_x, 0.5)}"></label>
      <label>Zoom do recorte <input type="range" data-bind="short.crop_zoom" data-sid="${s.id}" min="1" max="3" step="0.01" value="${num(s.crop_zoom, 1)}"></label>
      ${s.layout === "split" ? `
        <label class="full">Altura da facecam <input type="range" data-bind="short.split_ratio" data-sid="${s.id}" min="0.25" max="0.5" step="0.01" value="${num(s.split_ratio, 0.38)}"></label>
        <div class="full"><span class="muted small">Onde está a facecam na gravação</span><br>
          <div class="row gap">${[["tl", "↖"], ["tr", "↗"], ["bl", "↙"], ["br", "↘"]].map(([k, l]) => `<button class="btn small" data-act="fcPreset" data-sid="${s.id}" data-v="${k}">${l}</button>`).join("")}</div>
          <div class="row gap">${["x", "y", "w", "h"].map(k => `<label class="small muted">${{ x: "X", y: "Y", w: "Largura", h: "Altura" }[k]} <input type="number" data-bind="fc.${k}" data-sid="${s.id}" min="0" max="1" step="0.01" value="${num(fc[k], k === "w" || k === "h" ? 0.25 : 0)}" style="width:62px"></label>`).join("")}</div></div>` : ""}
      ${hasKillfeed ? `<label class="check full"><input type="checkbox" data-bind="short.hud" data-sid="${s.id}" ${s.hud ? "checked" : ""}> Mostrar o kill feed (o recorte vertical o cortaria)</label>` : ""}
      ${(P().kills || []).length ? `<label class="check full"><input type="checkbox" data-bind="short.callouts" data-sid="${s.id}" ${s.callouts ? "checked" : ""}> Contador de abates (2K, 3K, 4K, ACE)</label>` : ""}
      <label class="check full"><input type="checkbox" data-bind="short.captions_enabled" data-sid="${s.id}" ${s.captions_enabled !== false ? "checked" : ""}> Legendas na tela (metade assiste sem som)</label>
      <label>Volume final (LUFS) <input type="number" data-bind="short.loudness" data-sid="${s.id}" min="-24" max="-8" step="0.5" value="${num(s.loudness, -14)}"></label>
      <div><span class="muted small">Capa em ${fmt(s.cover_t || 0)}</span><br><button class="btn small" data-act="coverHere" data-sid="${s.id}">Usar o quadro atual</button></div>
      <div class="full"><h4>Legendas (${(s.captions || []).length})</h4>${caps ? `<div class="cap-list">${caps}</div>` : '<p class="hint">Gere na aba Legendas. Elas aparecem palavra por palavra, com a palavra falada em amarelo.</p>'}</div>
      <div class="full row gap">
        <button class="btn small" data-act="dupShort" data-sid="${s.id}">Duplicar</button>
        <button class="btn small primary" data-act="exportOne" data-sid="${s.id}">Exportar este</button>
        <button class="btn small danger" data-act="delShort" data-sid="${s.id}">Apagar</button>
      </div></div>`;
  }
  return `<div class="short-card ${sel ? "sel" : ""} ${s.enabled === false ? "off" : ""}" data-sid="${s.id}">
    <div class="head" data-act="selShort" data-sid="${s.id}">
      <input type="checkbox" data-bind="short.enabled" data-sid="${s.id}" ${s.enabled !== false ? "checked" : ""} title="Incluir em Exportar tudo">
      <b>${esc(s.name || "Corte")}</b><span class="${ok ? "dur-ok" : "dur-bad"}" title="${ok ? "Dentro da faixa ideal" : `Fora da faixa ideal (${r.min}–${r.max} s)`}">${fmt(len)}</span>
    </div>${fields}</div>`;
}

function renderCaptions() {
  const p = P(), info = S.info, subs = p.subtitles || [];
  const auto = p.captions_auto || { enabled: false, language: "pt" };
  const langs = info.caption_languages || { pt: "português (Brasil)", en: "inglês", es: "espanhol" };
  const models = ["tiny", "base", "small", "medium", "large-v3"];
  const rows = subs.map((c, i) => `<div class="cap-row"><span class="muted">${fmt(c.start)}</span><input type="text" data-mcap="${i}" value="${esc(c.text)}"></div>`).join("");
  $("#tab-captions").innerHTML = `
    ${!info.captions ? '<div class="warnbox">Legendas automáticas não estão instaladas neste servidor (pacote <b>faster-whisper</b>). Veja o README.</div>' : ""}
    <label class="check"><input type="checkbox" id="capAuto" data-act="capAuto" ${auto.enabled ? "checked" : ""} ${info.captions ? "" : "disabled"}>
      <b>Legendas automáticas</b> — acompanham cada corte, comando e pré-edição</label>
    <div class="row gap">
      <label class="small muted">Idioma da fala <select id="capLang" data-act="capLang">${Object.entries(langs).map(([k, v]) => `<option value="${k}" ${k === (auto.language || "pt") ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></label>
      <label class="small muted">Modelo <select id="capModel">${models.map(m => `<option value="${m}" ${m === info.whisper_model ? "selected" : ""}>${m}</option>`).join("")}</select></label>
    </div>
    <div class="box" id="capStates">${capStatesHtml()}</div>
    <label class="check small"><input type="checkbox" id="capShorts" checked> Cortes verticais (gravadas no vídeo)</label>
    <label class="check small"><input type="checkbox" id="capMain" checked> Vídeo principal (arquivo .srt)</label>
    <div class="row gap"><button class="btn primary" data-act="genCaps" ${info.captions ? "" : "disabled"}>${subs.length || (p.shorts || []).some(s => (s.captions || []).length) ? "Gerar de novo agora" : "Gerar legendas"}</button></div>
    <div id="capJob"></div>
    <p class="hint">Transcreve só a fala que entra nos vídeos e guarda o resultado: ao cortar ou refazer a edição, as legendas se ajustam sozinhas e só o trecho novo é transcrito. Se você corrigir uma legenda à mão, ela deixa de ser refeita (dá para voltar ao automático). O modelo <b>small</b> é o melhor custo-benefício para português sem placa de vídeo; <b>medium</b> erra menos e demora mais. Se gravou o microfone em faixa separada, marque a faixa como Voz na aba Áudio.</p>
    <h4>Vídeo principal</h4>
    ${subs.length ? `<div class="row gap"><a class="btn small" href="/api/projects/${p.id}/subtitles.srt">Baixar .srt</a>
        <label class="check small"><input type="checkbox" data-bind="export.burn_captions" ${exportCfg().burn_captions ? "checked" : ""}> Gravar no vídeo</label></div>
        <div class="cap-list">${rows}</div>`
      : `<p class="hint">${auto.enabled && info.captions ? "Ainda sem fala transcrita no vídeo principal." : "Ainda sem legendas."}</p>`}
    <p class="hint">No YouTube é melhor enviar o .srt como legenda (ajuda a busca e quem assiste sem som); gravar no vídeo é opcional. O .srt também sai junto com o vídeo exportado. Nos verticais a legenda é gravada no vídeo, em blocos curtos de até 3 palavras.</p>`;
  renderJobs();
}

/* Estado de cada legenda: automática (acompanha as edições), editada à mão ou manual. */
function capStatesHtml() {
  const p = P(), auto = p.captions_auto || {};
  const state = (label, edited, sid, n) => `<div class="cap-state"><span>${esc(label)}</span><span class="muted">${n} legenda(s)</span>` +
    (!auto.enabled ? '<span class="tag">manual</span>'
      : edited ? `<span class="tag hand">editada à mão</span><button class="btn small" data-act="capReauto" ${sid ? `data-sid="${sid}"` : ""} title="Volta a refazer esta legenda sozinha a cada edição (perde as correções)">Voltar ao automático</button>`
        : '<span class="tag auto">automática</span>') + "</div>";
  return state("Vídeo principal (.srt)", p.subtitles_edited, null, (p.subtitles || []).length) +
    (p.shorts || []).map(s => state(`${platLabel(s.platform)} · ${s.name || "corte"}`, s.captions_edited, s.id, (s.captions || []).length)).join("");
}
function updateCapStates() { const el = $("#capStates"); if (el) el.innerHTML = capStatesHtml(); }

/* Legendas que o servidor refez depois de uma edição (as automáticas acompanham os cortes). */
function applyServerCaptions(p, r) {
  if (!r || P() !== p) return;
  let n = 0;
  for (const [sid, caps] of Object.entries(r.captions || {})) {
    if (sid === "main") { if (!p.subtitles_edited) { p.subtitles = caps; n++; } continue; }
    const s = (p.shorts || []).find(x => x.id === sid);
    if (s && !s.captions_edited) { s.captions = caps; n++; }
  }
  for (const j of r.jobs || []) watchJob(j);
  if (n) { requestDraw(); refreshCaptionViews(); }
}
function refreshCaptionViews() {
  const a = document.activeElement;
  if (a && a.dataset && (a.dataset.cap !== undefined || a.dataset.mcap !== undefined)) return;   // alguém digitando
  if ($("#tab-captions").classList.contains("on")) renderCaptions();
  if ($("#tab-shorts").classList.contains("on")) renderShorts();
}
async function setCaptionsAuto() {
  const p = P(), enabled = $("#capAuto").checked, language = $("#capLang").value;
  await flushSave();
  try {
    const r = await api("PUT", `/api/projects/${p.id}/captions_auto`, { enabled, language });
    p.captions_auto = r.captions_auto;
    applyServerCaptions(p, r);
    const names = S.info.caption_languages || {};
    toast(enabled ? `Legendas automáticas em ${names[language] || language}: acompanham as edições.`
      : "Legendas automáticas desligadas: as atuais ficam como estão.");
  } catch (e) { toast(e.message, true); }
  renderCaptions();
}

function renderPublish() {
  const p = P(), pub = S.publish;
  let body = '<p class="hint">Títulos, descrição com capítulos, tags e legendas dos cortes prontos para copiar.</p>';
  if (pub) {
    const yt = pub.youtube;
    const ch = yt.chapters || {};
    body = `<h4>YouTube</h4>
      <div class="titles">${yt.titles.map((t, i) => `<label><span style="flex:1">${esc(t)}</span><button class="x" data-copy="${esc(t)}" title="Copiar">⧉</button></label>`).join("")}</div>
      <div class="copy-field"><textarea id="ytDesc" rows="8">${esc(yt.description)}</textarea><button class="btn small" data-copy-el="#ytDesc">Copiar</button></div>
      <div class="copy-field"><textarea id="ytTags" rows="2">${esc((yt.tags || []).join(", "))}</textarea><button class="btn small" data-copy-el="#ytTags">Copiar</button></div>
      ${ch.ok ? `<p class="hint ok">${ch.items.length} capítulos na descrição (o YouTube mostra na barra do vídeo).</p>` : `<p class="hint">${esc(ch.reason || "")}</p>`}
      ${(pub.shorts || []).length ? "<h4>Cortes</h4>" : ""}
      ${(pub.shorts || []).map(s => `<div class="box"><b>${esc(s.platform_label)}: ${esc(s.name)}</b>
        <div class="copy-field"><textarea id="sc_${s.id}" rows="3">${esc(s.caption)}</textarea><button class="btn small" data-copy-el="#sc_${s.id}">Copiar</button></div>
        <span class="muted small">Título: ${esc(s.title)}</span></div>`).join("")}`;
  }
  const thumbs = (p.thumbnails || []).map(th => {
    const url = `/api/projects/${p.id}/media/thumbs/${enc(th.name)}?v=${S.thumbVer}`;
    return `<div class="th ${th.kind === "cover" ? "v" : ""}"><a href="${url}" target="_blank" rel="noopener"><img src="${url}" loading="lazy" alt=""></a>
      <div><span>${th.kind === "cover" ? "Capa" : "YouTube"}${th.text ? ` · ${esc(th.text)}` : ""}</span><a href="${url}" download="${esc(th.name)}" title="Baixar">⬇</a></div></div>`;
  }).join("");
  $("#tab-publish").innerHTML = `
    <div class="row gap"><button class="btn primary" data-act="loadPublish">${pub ? "Atualizar textos" : "Gerar textos"}</button></div>
    ${body}
    <h4>Thumbnails e capas</h4>
    <div class="row gap"><button class="btn" data-act="genThumbs">Gerar automaticamente</button></div>
    <div class="row gap"><input type="text" id="thumbText" placeholder="Texto (ex.: ACE!)" maxlength="40" style="flex:1"><button class="btn small" data-act="thumbHere">Do quadro atual</button></div>
    <div id="thumbJob"></div>
    <p class="hint">Thumbnail 1280×720 com texto curto e grande (3 palavras no máximo); capa vertical 1080×1920 para os cortes. Os quadros são escolhidos por nitidez, cor e ação.</p>
    <div class="thumbs">${thumbs}</div>`;
  renderJobs();
}

function renderExport() {
  const p = P(), ex = exportCfg();
  const opt = (k, list) => `<select data-bind="export.${k}" data-t="str">${list.map(([v, l]) => `<option value="${v}" ${String(ex[k]) === v ? "selected" : ""}>${l}</option>`).join("")}</select>`;
  const enc0 = S.info.encoder;
  if (!S.expSel) S.expSel = new Set(["main", ...(p.shorts || []).filter(s => s.enabled !== false).map(s => s.id)]);
  const targets = [["main", "Vídeo principal (YouTube)"], ...(p.shorts || []).map(s => [s.id, `${platLabel(s.platform)}: ${s.name}`])];
  const outs = [...(p.outputs || [])].sort((a, b) => (b.created || 0) - (a.created || 0)).map(o => {
    const okL = o.loudness != null && Math.abs(o.loudness - o.target_loudness) <= 1;
    const okT = o.true_peak != null && o.true_peak <= -0.9;
    const base = `/api/projects/${p.id}/outputs/${enc(o.name)}`;
    return `<div class="out-item"><span class="t">${esc(o.label)}</span>
      <span class="m">${fmt(o.duration)} · ${o.width}×${o.height} · ${+(+o.fps).toFixed(2)} fps · ${mb(o.size)} · ${esc(o.encoder)}</span>
      <span class="m">Som: <b class="${okL ? "ok" : "warn"}">${o.loudness != null ? o.loudness.toFixed(1) : "?"} LUFS</b> (alvo ${o.target_loudness}) · pico <b class="${okT ? "ok" : "warn"}">${o.true_peak != null ? o.true_peak.toFixed(1) : "?"} dBTP</b></span>
      <div class="a"><a href="${base}" target="_blank" rel="noopener">▶ Assistir</a><a href="${base}?download=1">⬇ Baixar</a>${o.srt ? `<a href="/api/projects/${p.id}/outputs/${enc(o.srt)}?download=1">Legenda .srt</a>` : ""}<a href="#" data-act="delOut" data-name="${esc(o.name)}" class="bad">Apagar</a></div></div>`;
  }).join("");
  $("#tab-export").innerHTML = `
    <div class="sliders">
      <label class="sel-row">Resolução do vídeo principal ${opt("resolution", [["auto", "Automática (pela gravação)"], ["720", "720p"], ["1080", "1080p"], ["1440", "1440p (mais nitidez no YouTube)"], ["2160", "4K"]])}</label>
      <label class="sel-row">Quadros por segundo ${opt("fps", [["auto", "Automático (igual à gravação, até 60)"], ["30", "30"], ["60", "60"], ["24", "24"], ["25", "25"], ["50", "50"]])}</label>
      <label class="sel-row">Qualidade ${opt("quality", [["rapida", "Rápida (rascunho)"], ["alta", "Alta (recomendada)"], ["maxima", "Máxima (mais lenta)"]])}</label>
      <label class="sel-row">Gravação fora de 16:9 ${opt("fit", [["auto", "Automático"], ["fill", "Preencher (corta as bordas)"], ["fit", "Caber (barras pretas)"], ["stretch", "Esticar"]])}</label>
      <label class="sel-row">Câmera lenta ${opt("smoothing", [["blend", "Suave (mistura quadros)"], ["optical", "Interpolada (mais fluida, bem mais lenta)"], ["off", "Sem suavização"]])}</label>
      <label class="sel-row">Som na câmera lenta ${opt("slowmo_audio", [["pitch", "Grave (efeito câmera lenta)"], ["tempo", "Tom normal"]])}</label>
      <label class="sel-row">Codificador ${opt("encoder", [["auto", `Automático (${esc(enc0)})`], ["libx264", "CPU (x264)"], ["h264_nvenc", "NVIDIA (NVENC)"], ["h264_qsv", "Intel (Quick Sync)"], ["h264_videotoolbox", "Apple (VideoToolbox)"]])}</label>
      ${sliderRow("export.end_screen", "Tela final do YouTube (s): espaço para os elementos finais", 0, 20, 1, ex.end_screen, { def: 0 })}
      ${sliderRow("export.fade_out_video", "Escurecer no fim (s)", 0, 5, 0.1, ex.fade_out_video, { def: 0.5 })}
      <label class="check"><input type="checkbox" data-bind="export.burn_captions" ${ex.burn_captions ? "checked" : ""}> Queimar legendas no vídeo principal</label>
    </div>
    <p class="hint">Sai em MP4 H.264 High com GOP fechado, B-frames, cor BT.709 e áudio AAC 48 kHz nos bitrates que o YouTube recomenda, já normalizado para −14 LUFS. Verticais: 1080×1920.</p>
    <h4>O que exportar</h4>
    <div class="exp-targets">${targets.map(([id, l]) => `<label><input type="checkbox" data-exp="${id}" ${S.expSel.has(id) ? "checked" : ""}> ${esc(l)}</label>`).join("")}</div>
    <div class="row gap"><button class="btn primary" data-act="exportSel">Exportar selecionados</button><button class="btn" data-act="exportAll">Exportar tudo</button></div>
    <div id="jobsList"></div>
    <h4>Arquivos prontos</h4>
    <div class="outputs">${outs || '<p class="hint">Nada exportado ainda.</p>'}</div>`;
  renderJobs();
}

function jobHtml(j) {
  const pct = Math.round((j.progress || 0) * 100);
  let extra = "";
  const seen = S.jobSeen[j.id];
  if (j.status === "running" && seen && j.progress > seen.p + 0.01) {
    const rate = (j.progress - seen.p) / ((Date.now() - seen.t) / 1000);
    if (rate > 0) extra = ` · faltam ~${eta((1 - j.progress) / rate)}`;
  }
  return `<div class="job"><div class="jrow"><b>${esc(j.label)}</b><button class="btn small" data-act="cancelJob" data-jid="${j.id}">Cancelar</button></div>
    <div class="bar"><div style="width:${pct}%"></div></div><span class="muted small">${esc(j.message || "")} · ${pct}%${extra}</span></div>`;
}
function renderJobs() {
  const jobs = Object.values(S.jobs).filter(j => P() && j.project === P().id);
  const by = kind => jobs.filter(j => j.kind === kind).map(jobHtml).join("");
  const set = (id, html) => { const el = $(`#${id}`); if (el) el.innerHTML = html; };
  set("jobsList", by("render"));
  set("capJob", by("captions"));
  set("thumbJob", by("thumbnails"));
}

async function watchJob(job, onDone) {
  if (S.jobs[job.id] && S.jobs[job.id].watching) return;
  S.jobs[job.id] = { ...job, watching: true };
  renderJobs();
  try {
    for (;;) {
      await sleep(1000);
      let j;
      try { j = await api("GET", `/api/jobs/${job.id}`); }
      catch (e) { if (e.status === 404) break; if (e.status === 401) return; continue; }
      if (j.status === "running" && !S.jobSeen[j.id]) S.jobSeen[j.id] = { t: Date.now(), p: j.progress || 0 };
      S.jobs[job.id] = { ...j, watching: true };
      renderJobs();
      if (["done", "error", "cancelled"].includes(j.status)) {
        if (j.status === "error") toast(`${j.label}: ${j.error || "erro"}`, true, 12000);
        else if (j.status === "done") toast(`${j.label}: pronto.`);
        else toast(`${j.label}: cancelado.`);
        delete S.jobs[job.id];
        if (P() && P().id === j.project) await refreshFromServer(j.kind, j.status);
        if (onDone) onDone(j);
        break;
      }
    }
  } finally {
    delete S.jobs[job.id];
    renderJobs();
  }
}

async function refreshFromServer(kind, status) {
  const p = P();
  if (!p) return;
  let q;
  try { q = await api("GET", `/api/projects/${p.id}`); } catch { return; }
  p.outputs = q.outputs || [];
  p.thumbnails = q.thumbnails || [];
  if (kind === "thumbnails") S.thumbVer++;
  if (kind === "captions") {
    p.captions_auto = q.captions_auto || p.captions_auto;
    if (status === "done") {
      // o que foi editado à mão aqui depois de a tarefa começar fica como está
      if (!p.subtitles_edited || !q.subtitles_edited) { p.subtitles = q.subtitles || []; p.subtitles_edited = !!q.subtitles_edited; }
      for (const s of p.shorts || []) {
        const t = (q.shorts || []).find(x => x.id === s.id);
        if (t && (!s.captions_edited || !t.captions_edited)) { s.captions = t.captions || []; s.captions_edited = !!t.captions_edited; }
      }
    }
  }
  if (kind === "render") renderExport();
  else if (kind === "thumbnails") renderPublish();
  else { renderShorts(); renderCaptions(); }
  requestDraw();
}

async function startJob(url, body, label) {
  await flushSave();
  try {
    const job = await api("POST", url, body);
    watchJob(job);
    return job;
  } catch (e) {
    toast(`${label}: ${e.message}`, true, 8000);
    return null;
  }
}

async function startRender(targets) {
  if (!targets.length) return toast("Marque o que exportar.", true);
  const job = await startJob(`/api/projects/${P().id}/render`, { targets }, "Exportação");
  if (job) { switchTab("export"); toast("Exportação na fila. Pode continuar editando."); }
}

/* Editar o texto de uma legenda redistribui as palavras no mesmo tempo. */
function retimeCaption(cap, text) {
  cap.text = text;
  const words = text.split(/\s+/).filter(Boolean);
  if (!words.length) { cap.words = []; return; }
  const total = words.reduce((a, w) => a + w.length + 1, 0);
  let t = cap.start;
  const span = Math.max(0.05, cap.end - cap.start);
  cap.words = words.map(w => {
    const d = span * (w.length + 1) / total;
    const o = { start: +t.toFixed(3), end: +(t + d).toFixed(3), text: w };
    t += d;
    return o;
  });
}

/* ------------------------------------------------------ barra de comandos */
const CMD_CHIPS = {
  main: ["o meio tá arrastado", "câmera lenta nos abates", "tá escuro", "estilo trailer", "legenda em português",
    "a música tá abafando a voz", "deixa com 8 minutos", "flash entre os cortes"],
  short: ["fundo desfocado", "legenda em português", "deixa com 30 segundos", "zoom no abate", "pra viralizar",
    "texto \"QUE JOGADA\" no começo", "música mais baixa"],
  free: ["tira as partes paradas", "tá escuro", "deixa com 1 minuto", "legenda em português", "sem firula",
    "tira os primeiros 5 segundos"],
};
function renderCmdChips() {
  const el = $("#cmdChips");
  if (!el || !P()) return;
  const list = S.seq !== "main" ? CMD_CHIPS.short : P().mode === "free" ? CMD_CHIPS.free : CMD_CHIPS.main;
  el.innerHTML = list.map(t => `<button type="button" data-cmd="${esc(t)}">${esc(t)}</button>`).join("");
}
function hideCmdReply() { const r = $("#cmdReply"); if (r) { r.classList.add("hidden"); r.innerHTML = ""; } }
function showCmdReply(r) {
  const el = $("#cmdReply");
  const li = a => a.map(x => `<li>${esc(x)}</li>`).join("");
  const failed = r.failed || [];
  const bad = !(r.done || []).length && !(r.client || []).length;
  el.className = `cmd-reply ${bad ? "err" : failed.length || (r.unknown || []).length ? "info" : ""}`;
  let html = `<button class="x" type="button" data-cmdclose title="Fechar">✕</button>`;
  html += `<div>${esc(r.reply || "")}</div>`;
  if ((r.done || []).length > 1 && r.engine === "ai") html += `<ul>${li(r.done)}</ul>`;
  if (failed.length) html += `<ul class="fail">${li(failed)}</ul>`;
  if ((r.unknown || []).length && (r.done || []).length) html += `<div class="fail">Não entendi: ${esc(r.unknown.join("; "))}</div>`;
  if ((r.suggestions || []).length) {
    html += `<div class="cmd-sugg">${(r.unknown || []).length || bad ? "Você quis dizer:" : "Veja também:"} ` +
      r.suggestions.map(t => `<button type="button" data-cmdrun="${esc(t)}">${esc(t)}</button>`).join("") + `</div>`;
  }
  const meta = [];
  if (r.engine === "ai") meta.push("interpretado pela IA (Claude)");
  if (r.note) meta.push(r.note);
  if ((r.done || []).length) meta.push("Ctrl+Z desfaz o comando inteiro");
  if (meta.length) html += `<div class="meta">${esc(meta.join(" · "))}</div>`;
  el.innerHTML = html;
}
async function runCommand(text) {
  const p = P();
  text = (text || "").trim();
  if (!p || p.status !== "ready" || !text || S.cmdBusy) return;
  S.cmdHist = (S.cmdHist || []).filter(t => t !== text);
  S.cmdHist.push(text);
  if (S.cmdHist.length > 50) S.cmdHist.shift();
  S.cmdIdx = S.cmdHist.length;
  try { localStorage.setItem("thausem.cmdHist", JSON.stringify(S.cmdHist)); } catch { /* sem armazenamento */ }
  S.cmdBusy = true;
  $("#cmdBar").classList.add("busy-cmd");
  $("#cmdGo").disabled = true;
  const el = $("#cmdReply");
  el.className = "cmd-reply info";
  el.textContent = "Aplicando…";
  pause();
  try {
    await flushSave();
    const before = snapshot();
    const r = await api("POST", `/api/projects/${p.id}/command`, { text, target: S.seq, t: S.T || 0, sel: S.sel });
    if (P() !== p) return;
    if (r.project) {
      const q = r.project;
      for (const k of [...EDIT_KEYS, ...DERIVED_KEYS, "edit_version", "captions_auto"]) if (k in q) p[k] = q[k];
      p.subtitles_edited = !!q.subtitles_edited;
      for (const s of p.shorts || []) s.captions_edited = !!s.captions_edited;
      if (r.changed && snapshot().e !== before.e) pushHist(before);
      S.derived = null;
      if (S.seq !== "main" && !curShort()) S.seq = "main";
      if (S.sel && !selClip()) S.sel = null;
      S.selText = S.selSfx = null;
      S.publish = null;
      setupTopControls();
      updateColorFilter();
      updateSeqBadge();
      resizeScreen();
      changed({ save: false });
    }
    for (const a of r.client || []) {
      if (a === "undo") undo();
      else if (a === "redo") redo();
      else if (a === "shorts" && S.seq === "main") switchTab("shorts");
    }
    for (const j of r.jobs || []) {
      watchJob(j);
      if (j.kind === "render") switchTab("export");
    }
    if ((r.client || []).length && !(r.done || []).length) {
      r.reply = r.client.includes("undo") ? "Desfeito." : r.client.includes("redo") ? "Refeito." : r.reply;
    }
    showCmdReply(r);
    $("#cmdInput").value = "";
  } catch (e) {
    showCmdReply({ reply: e.message, failed: [], done: [] });
  } finally {
    S.cmdBusy = false;
    $("#cmdBar").classList.remove("busy-cmd");
    $("#cmdGo").disabled = false;
  }
}
function bindCommandBar() {
  try { S.cmdHist = JSON.parse(localStorage.getItem("thausem.cmdHist") || "[]").slice(-50); } catch { S.cmdHist = []; }
  S.cmdIdx = S.cmdHist.length;
  $("#cmdBar").addEventListener("submit", e => { e.preventDefault(); runCommand($("#cmdInput").value); });
  $("#cmdInput").addEventListener("keydown", e => {
    if (e.key === "ArrowUp" || e.key === "ArrowDown") {
      if (!S.cmdHist.length) return;
      e.preventDefault();
      S.cmdIdx = clamp(S.cmdIdx + (e.key === "ArrowUp" ? -1 : 1), 0, S.cmdHist.length);
      e.target.value = S.cmdHist[S.cmdIdx] || "";
    } else if (e.key === "Escape") { e.target.value = ""; e.target.blur(); hideCmdReply(); }
  });
  $("#cmdOut").addEventListener("click", e => {
    if (e.target.closest("[data-cmdclose]")) { hideCmdReply(); return; }
    const run = e.target.closest("[data-cmdrun]");
    if (run) { $("#cmdInput").value = run.dataset.cmdrun; runCommand(run.dataset.cmdrun); return; }
    const chip = e.target.closest("[data-cmd]");
    if (chip) { $("#cmdInput").value = chip.dataset.cmd; $("#cmdInput").focus(); }
  });
}

/* --------------------------------------------------- ligações de campos */
const isField = el => el && el.matches && el.matches("input[data-bind], select[data-bind], textarea[data-bind], input[data-cap], input[data-mcap]");

function bindObj(root, el) {
  const p = P();
  switch (root) {
    case "color": return p.color || (p.color = { ...S.neutral });
    case "audio": return p.audio || (p.audio = {});
    case "export": return p.export || (p.export = {});
    case "clip": return curClips().find(c => c.id === el.dataset.id);
    case "text": return seqTexts().find(t => t.id === el.dataset.id);
    case "sfx": return seqSfx().find(m => m.id === el.dataset.id);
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

function applyBind(el, commit) {
  const [root, key] = el.dataset.bind.split(".");
  const obj = bindObj(root, el);
  if (!obj) return;
  let v = readVal(el);
  if (v === undefined) return;
  if (typeof v === "number" && el.min !== "" && el.max !== "" && el.type !== "range") {
    const c = clamp(v, +el.min, +el.max);
    if (commit && c !== v) el.value = c;
    v = c;
  }
  obj[key] = v;
  // Mantém o par (controle deslizante + número) igual.
  const scope = el.closest(".tab") || document;
  for (const o of $$(`[data-bind="${el.dataset.bind}"]`, scope)) {
    if (o === el || o.dataset.id !== el.dataset.id || o.dataset.sid !== el.dataset.sid || o.dataset.idx !== el.dataset.idx) continue;
    if (o.type === "checkbox") o.checked = !!v; else o.value = typeof v === "number" ? +v.toFixed(3) : v ?? "";
  }
  afterBind(root, key, obj, el, commit);
  if (commit) commitField(el);
}

function afterBind(root, key, obj, el, commit) {
  if (root === "color") { updateColorFilter(); return; }
  if (root === "text" || root === "sfx") {
    const total = seqTotal();
    if (root === "text" && (key === "start" || key === "end")) {
      obj.start = clamp(+obj.start, 0, total);
      obj.end = clamp(+obj.end, 0, total);
      if (obj.end - obj.start < 0.2) { if (key === "start") obj.start = Math.max(0, obj.end - 0.2); else obj.end = Math.min(total, obj.start + 0.2); }
      if (commit) { renderText(); seekOut(obj.start); }
    }
    if (root === "text" && key === "style" && commit) renderText();
    if (root === "sfx" && key === "t") { obj.t = clamp(+obj.t, 0, total); if (commit) { seqSfx().sort((a, b) => a.t - b.t); renderAudio(); } }
    if (root === "sfx" && key === "name" && commit) playSfx(obj);
    drawSeqbar();
    requestDraw();
    return;
  }
  if (root === "logo") { requestDraw(); return; }
  if (root === "clip" && obj.freeze && (key === "start" || key === "end")) {
    obj.start = clamp(+obj.start, 0, Math.max(0, srcDur() - FREEZE_SPAN));
    obj.end = +(obj.start + FREEZE_SPAN).toFixed(3);
  } else if (root === "clip" && (key === "transition" || key === "mute") && commit) {
    if (key === "transition") obj.transition_dur = TR_DEF[obj.transition] || 0;
    S.seqCache = null;
    renderClips();
  }
  if (root === "clip") {
    const dur = srcDur();
    if (!obj.freeze && (key === "start" || key === "end")) {
      obj.start = clamp(+obj.start, 0, dur);
      obj.end = clamp(+obj.end, 0, dur);
      if (obj.end - obj.start < 0.1) {
        if (key === "start") obj.start = Math.max(0, obj.end - 0.1); else obj.end = Math.min(dur, obj.start + 0.1);
      }
      if (obj.fx_t != null) obj.fx_t = clamp(obj.fx_t, obj.start, obj.end);
    }
    if (key === "label" && !commit) { drawTimeline(); return; }
    S.seqCache = null;
    const i = curClips().indexOf(obj);
    const meta = $(`[data-meta="${obj.id}"]`);
    if (meta) meta.innerHTML = clipMeta(obj, i);
    const row = $(`.clip-row[data-cid="${obj.id}"]`);
    if (row && key === "enabled") row.classList.toggle("off", !obj.enabled);
    if (commit && (key === "start" || key === "end")) { renderClips(); }
    updateSummary();
    drawTimeline();
    updateOutLen();
    syncPosition();
    return;
  }
  if (root === "short" || root === "fc") {
    if (root === "short" && (key === "platform" || key === "enabled") && commit) { renderShorts(); renderClips(); renderExportTargets(); }
    if (root === "short" && key === "name" && commit) { renderClips(); renderExportTargets(); }
    if (obj.id === S.seq || root === "fc") { updateSeqBadge(); updateOutLen(); }
    requestDraw();
    return;
  }
  if (root === "export") {
    if (key === "resolution" || key === "fit") resizeScreen();
    if (key === "burn_captions") { requestDraw(); if (commit) { renderCaptions(); renderExport(); } }
    if (key === "slowmo_audio" && S.playing) applyPiece();
    return;
  }
  if (root === "audio" && (key === "music_volume" || key === "music_offset") && S.playing) syncMusic();
  if (root === "track") drawTimeline();
}

function renderExportTargets() {
  if (S.tab !== "export") return;
  renderExport();
}

function commitField(el) {
  if (S.pre) {
    if (S.pre.e !== snapshot().e) pushHist(S.pre);
    S.pre = null;
  }
  if (el && document.activeElement === el) S.pre = snapshot();
  saveSoon();
}

/* --------------------------------------------------------- ações (clique) */
async function onAction(act, el, ev) {
  const p = P();
  const cid = el.dataset.cid, sid = el.dataset.sid;
  switch (act) {
    case "addClip": addClipAt(video().currentTime); break;
    case "freeze": freezeAtCursor(); break;
    case "pickZoom":
      if (cid) { S.sel = cid; S.pickZoom = cid; $("#screen").style.cursor = "crosshair"; toast("Clique na prévia no ponto que o zoom deve aproximar."); }
      break;
    case "trAll": transitionAll(cid); break;
    case "briefRedo": rerunAuto(false, ($("#briefEdit") || {}).value || ""); break;
    case "addText": addText(el.dataset.k); break;
    case "selText": {
      if (ev.target.closest("button, input, textarea, select")) break;
      const t = seqTexts().find(x => x.id === el.dataset.id);
      if (!t) break;
      S.selText = S.selText === t.id ? null : t.id;
      renderText();
      if (S.selText) seekOut(t.start + Math.min(0.4, (t.end - t.start) / 2));
      break;
    }
    case "delText": {
      checkpoint();
      seqOwner().texts = seqTexts().filter(t => t.id !== el.dataset.id);
      if (S.selText === el.dataset.id) S.selText = null;
      changed();
      break;
    }
    case "dupText": {
      const t = seqTexts().find(x => x.id === el.dataset.id);
      if (!t) break;
      checkpoint();
      const d = { ...t, id: rid(), start: +Math.min(seqTotal() - 0.2, t.end).toFixed(2), end: +Math.min(seqTotal(), t.end + (t.end - t.start)).toFixed(2) };
      seqTexts().push(d);
      S.selText = d.id;
      changed();
      seekOut(d.start);
      break;
    }
    case "textIn": case "textOut": {
      const t = seqTexts().find(x => x.id === el.dataset.id);
      if (!t || !inEditCursor()) break;
      checkpoint();
      if (act === "textIn") { const len = t.end - t.start; t.start = +S.T.toFixed(2); if (t.end <= t.start + 0.2) t.end = +Math.min(seqTotal(), t.start + len).toFixed(2); }
      else t.end = +Math.max(t.start + 0.2, S.T).toFixed(2);
      changed();
      break;
    }
    case "textPos": {
      const t = seqTexts().find(x => x.id === el.dataset.id);
      if (!t) break;
      checkpoint();
      t.y = +el.dataset.v; t.x = 0.5;
      renderText(); requestDraw(); saveSoon();
      break;
    }
    case "delLogo":
      try { await api("DELETE", `/api/projects/${p.id}/logo`); p.logo = null; loadLogo(); renderText(); } catch (e) { toast(e.message, true); }
      break;
    case "addSfx": addSfx($("#sfxAdd").value); break;
    case "sfxPlay": { const m = seqSfx().find(x => x.id === el.dataset.id); if (m) playSfx(m); break; }
    case "sfxGo": { const m = seqSfx().find(x => x.id === el.dataset.id); if (m) { S.selSfx = m.id; S.selKind = "sfx"; seekOut(Math.max(0, m.t - 1)); drawSeqbar(); } break; }
    case "delSfx": {
      checkpoint();
      seqOwner().sfx_marks = seqSfx().filter(m => m.id !== el.dataset.id);
      changed();
      break;
    }
    case "split": splitAtCursor(); break;
    case "sort": sortClips(); break;
    case "toShort": if (cid) { S.sel = cid; } newShortFromClip(); break;
    case "up": moveClip(cid, -1); break;
    case "down": moveClip(cid, 1); break;
    case "del": deleteClip(cid); break;
    case "impact": impactClip(cid); break;
    case "clearfx": clearFx(cid); break;
    case "dup": dupClip(cid); break;
    case "goMarker": ev.preventDefault(); seekSrc(+el.dataset.t); break;
    case "delMarker": checkpoint(); p.markers.splice(+el.dataset.i, 1); changed(); break;
    case "cpreset": colorPreset(el.dataset.k); break;
    case "delLut":
      try { await api("DELETE", `/api/projects/${p.id}/lut`); p.lut = null; p.color.lut = false; renderColor(); toast("LUT removida."); } catch (e) { toast(e.message, true); }
      break;
    case "delMusic":
      try { await api("DELETE", `/api/projects/${p.id}/music`); p.music = null; loadMusic(); renderAudio(); } catch (e) { toast(e.message, true); }
      break;
    case "beatMain": case "beatShort": {
      await flushSave();
      const target = act === "beatMain" ? "main" : S.seq;
      try {
        const r = await api("POST", `/api/projects/${p.id}/beatsync`, { target });
        const q = await api("GET", `/api/projects/${p.id}`);
        checkpoint();
        if (target === "main") p.timeline = q.timeline;
        else { const s = p.shorts.find(x => x.id === target), t = q.shorts.find(x => x.id === target); if (s && t) s.clips = t.clips; }
        changed({ save: false });
        toast(r.changed ? `${r.changed} corte(s) movidos para cair na batida.` : "Os cortes já estavam na batida (ou não havia corte seco perto de uma batida).");
      } catch (e) { toast(e.message, true); }
      break;
    }
    case "regenShorts": rerunAuto(true); break;
    case "selShort": {
      if (ev.target.matches("input")) return;
      if (S.seq !== sid) { selectSeq(sid); }
      break;
    }
    case "layout": {
      const s = p.shorts.find(x => x.id === sid);
      if (!s) break;
      checkpoint();
      s.layout = el.dataset.v;
      if (s.layout === "split" && !(s.facecam && s.facecam.w > 0.02)) s.facecam = { x: 0, y: 0, w: 0.25, h: 0.25 };
      renderShorts(); requestDraw(); saveSoon();
      break;
    }
    case "fcPreset": {
      const s = p.shorts.find(x => x.id === sid);
      if (!s) break;
      checkpoint();
      const w = 0.25, h = 0.25, m = 0.01;
      s.facecam = { tl: { x: m, y: m, w, h }, tr: { x: 1 - w - m, y: m, w, h }, bl: { x: m, y: 1 - h - m, w, h }, br: { x: 1 - w - m, y: 1 - h - m, w, h } }[el.dataset.v];
      renderShorts(); requestDraw(); saveSoon();
      break;
    }
    case "coverHere": {
      const s = p.shorts.find(x => x.id === sid);
      if (!s) break;
      checkpoint();
      s.cover_t = +video().currentTime.toFixed(2);
      renderShorts(); saveSoon();
      toast(`Capa em ${fmt(s.cover_t)}. Gere as capas na aba Publicar.`);
      break;
    }
    case "dupShort": {
      const s = p.shorts.find(x => x.id === sid);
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
      const s = p.shorts.find(x => x.id === sid);
      if (!s || !confirm(`Apagar o corte "${s.name}"?`)) break;
      checkpoint();
      p.shorts.splice(p.shorts.indexOf(s), 1);
      if (S.seq === sid) selectSeq("main", false);
      changed();
      break;
    }
    case "exportOne": startRender([sid]); break;
    case "genCaps": {
      const targets = [];
      if ($("#capShorts").checked) targets.push("shorts");
      if ($("#capMain").checked) targets.push("main");
      if (!targets.length) return toast("Marque onde gerar as legendas.", true);
      const hand = (targets.includes("main") && p.subtitles_edited) ||
        (targets.includes("shorts") && (p.shorts || []).some(s => s.captions_edited));
      if (hand && !confirm("Você editou legendas à mão. Gerar de novo substitui essas edições. Continuar?")) return;
      if (targets.includes("main")) p.subtitles_edited = false;
      if (targets.includes("shorts")) for (const s of p.shorts || []) s.captions_edited = false;
      await startJob(`/api/projects/${p.id}/captions`, { targets, language: $("#capLang").value, model: $("#capModel").value, force: true }, "Legendas");
      break;
    }
    case "capReauto": {
      checkpoint();
      if (sid) { const s = p.shorts.find(x => x.id === sid); if (s) s.captions_edited = false; }
      else p.subtitles_edited = false;
      changed();
      toast("Legenda de volta ao automático: ela vai acompanhar as edições.");
      break;
    }
    case "loadPublish":
      await flushSave();
      try { S.publish = await api("GET", `/api/projects/${p.id}/publish`); renderPublish(); } catch (e) { toast(e.message, true); }
      break;
    case "genThumbs": await startJob(`/api/projects/${p.id}/thumbnails`, {}, "Thumbnails"); break;
    case "thumbHere": {
      await flushSave();
      el.disabled = true;
      try {
        await api("POST", `/api/projects/${p.id}/thumbnails/custom`, { t: video().currentTime, text: $("#thumbText").value, vertical: S.seq !== "main" });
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
    case "delOut": {
      ev.preventDefault();
      if (!confirm("Apagar este arquivo exportado?")) break;
      try { await api("DELETE", `/api/projects/${p.id}/outputs/${enc(el.dataset.name)}`); p.outputs = p.outputs.filter(o => o.name !== el.dataset.name); renderExport(); } catch (e) { toast(e.message, true); }
      break;
    }
    default: break;
  }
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
      toast(`Música pronta: ${Math.round(r.music.bpm || 0)} BPM. Início ajustado para o drop cair no melhor lance.`);
    } else if (kind === "logo") {
      p.logo = r.logo;
      loadLogo();
      renderText();
      toast("Logo aplicado. Ajuste posição, tamanho e opacidade na aba Texto.");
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
  $("#modeSeg").addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    S.topMode = b.dataset.k;
    for (const x of $$("#modeSeg button")) x.classList.toggle("on", x === b);
    const m = S.modes[S.topMode];
    fillFmtSel(m.formats[0].key);
    $("#targetInput").value = fmt(m.formats[0].ideal_s, 0);
    if (P() && S.topMode !== P().mode) toast(`Modo ${m.label}: clique em Pré-editar para aplicar.`);
  });
  $("#fmtSel").addEventListener("change", () => {
    const f = S.modes[S.topMode].formats.find(x => x.key === $("#fmtSel").value);
    if (f) $("#targetInput").value = fmt(f.ideal_s, 0);
  });
  $("#btnAuto").addEventListener("click", () => rerunAuto(false));
  $("#btnUndo").addEventListener("click", undo);
  $("#btnRedo").addEventListener("click", redo);
  $("#btnHome").addEventListener("click", showHome);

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
  $("#playMode").addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    const t = video().currentTime;
    pause();
    S.playMode = b.dataset.v;
    for (const x of $$("#playMode button")) x.classList.toggle("on", x === b);
    if (S.playMode === "edit") seekSrc(t); else { S.free = false; updateTC(); requestDraw(); drawPlayhead(); }
  });

  // Vídeo
  const v = video();
  v.addEventListener("seeked", () => {
    S.seeking = false;
    if (S.wantSrc !== null && Math.abs(v.currentTime - S.wantSrc) > 0.001 && !S.playing) { const t = S.wantSrc; S.wantSrc = null; setVideoTime(t); return; }
    S.wantSrc = null;
    requestDraw();
  });
  v.addEventListener("loadeddata", () => { requestDraw(); if (S.wantSrc !== null) { const t = S.wantSrc; S.seeking = false; S.wantSrc = null; setVideoTime(t); } });
  v.addEventListener("error", () => { if (P() && v.getAttribute("src")) toast("Não consegui carregar a prévia do vídeo.", true); });

  // Abas
  $("#tabs").addEventListener("click", e => { const b = e.target.closest("button"); if (b) switchTab(b.dataset.tab); });

  // Painel: campos, ações, cópias, reordenação
  const panel = $(".panel");
  panel.addEventListener("focusin", e => { if (isField(e.target)) S.pre = snapshot(); });
  panel.addEventListener("pointerdown", e => { if (isField(e.target) && document.activeElement !== e.target) S.pre = snapshot(); });
  panel.addEventListener("input", e => {
    const el = e.target;
    if (el.id === "briefEdit") { S.briefDraft = el.value; return; }
    if (el.dataset.bind && el.dataset.t !== "time") applyBind(el, false);
  });
  panel.addEventListener("toggle", e => {
    if (e.target.matches && e.target.matches("[data-briefbox]")) S.briefOpen = e.target.open;
  }, true);
  panel.addEventListener("change", e => {
    const el = e.target;
    if (el.dataset.act === "seq") { selectSeq(el.value); return; }
    if (el.dataset.act === "musicFile" || el.dataset.act === "lutFile" || el.dataset.act === "logoFile") {
      const f = el.files[0];
      if (f) uploadAsset({ musicFile: "music", lutFile: "lut", logoFile: "logo" }[el.dataset.act], f);
      el.value = "";
      return;
    }
    if (el.dataset.exp) { if (el.checked) S.expSel.add(el.dataset.exp); else S.expSel.delete(el.dataset.exp); return; }
    if (el.dataset.cap !== undefined) {
      const s = P().shorts.find(x => x.id === el.dataset.sid), c = s && s.captions[+el.dataset.cap];
      if (c) { retimeCaption(c, el.value.trim()); s.captions_edited = true; commitField(el); requestDraw(); updateCapStates(); }
      return;
    }
    if (el.dataset.mcap !== undefined) {
      const c = P().subtitles[+el.dataset.mcap];
      if (c) { c.text = el.value.trim(); c.words = []; P().subtitles_edited = true; commitField(el); requestDraw(); updateCapStates(); }
      return;
    }
    if (el.dataset.act === "capAuto" || el.dataset.act === "capLang") { setCaptionsAuto(); return; }
    if (el.dataset.bind) applyBind(el, true);
  });
  panel.addEventListener("dblclick", e => {
    const el = e.target;
    if (el.type === "range" && el.dataset.def !== undefined) {
      S.pre = snapshot();
      el.value = el.dataset.def;
      applyBind(el, true);
    }
  });
  panel.addEventListener("click", e => {
    const cp = e.target.closest("[data-copy], [data-copy-el]");
    if (cp) { copyText(cp.dataset.copy !== undefined ? cp.dataset.copy : $(cp.dataset.copyEl).value); return; }
    const a = e.target.closest("[data-act]");
    if (a && a.tagName !== "SELECT" && a.tagName !== "INPUT") { onAction(a.dataset.act, a, e); return; }
    const row = e.target.closest(".clip-row");
    if (row && !e.target.closest("input, select, button, .clip-edit")) {
      const c = curClips().find(k => k.id === row.dataset.cid);
      if (!c) return;
      S.selKind = "clip";
      if (S.sel !== c.id) { S.sel = c.id; renderClips(); drawTimeline(); }
      seekSrc(c.start);
    }
  });
  // Reordenar clipes arrastando a alça
  panel.addEventListener("pointerdown", e => {
    const h = e.target.closest(".handle");
    if (h) h.closest(".clip-row").draggable = true;
  });
  panel.addEventListener("dragstart", e => {
    const row = e.target.closest && e.target.closest(".clip-row");
    if (!row) return;
    S.dragRow = row.dataset.cid;
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", S.dragRow);
  });
  panel.addEventListener("dragover", e => {
    const row = e.target.closest(".clip-row");
    if (!row || !S.dragRow) return;
    e.preventDefault();
    for (const r of $$(".clip-row.drag-over")) if (r !== row) r.classList.remove("drag-over");
    row.classList.add("drag-over");
  });
  panel.addEventListener("drop", e => {
    const row = e.target.closest(".clip-row");
    if (!row || !S.dragRow) return;
    e.preventDefault();
    const list = curClips(), from = list.findIndex(c => c.id === S.dragRow);
    let to = list.findIndex(c => c.id === row.dataset.cid);
    const rect = row.getBoundingClientRect();
    if (e.clientY > rect.top + rect.height / 2) to += 1;
    S.dragRow = null;
    if (from < 0 || to < 0 || from === to || from + 1 === to) { renderClips(); return; }
    checkpoint();
    const [c] = list.splice(from, 1);
    list.splice(to > from ? to - 1 : to, 0, c);
    changed();
  });
  panel.addEventListener("dragend", () => {
    S.dragRow = null;
    for (const r of $$(".clip-row")) { r.draggable = false; r.classList.remove("drag-over"); }
  });

  bindTimeline();
  bindSeqbar();
  bindScreen();
  $("#tools").addEventListener("click", e => {
    const b = e.target.closest("[data-tool]");
    if (!b || !P() || P().status !== "ready") return;
    const k = b.dataset.tool;
    if (k === "split") splitAtCursor();
    else if (k === "dup") { if (S.sel) dupClip(S.sel); else toast("Selecione um clipe."); }
    else if (k === "del") { if (S.sel || S.selText || S.selSfx) delSelected(); else toast("Selecione um clipe, texto ou efeito."); }
    else if (k === "freeze") freezeAtCursor();
    else if (k === "text") addText("title");
    else if (k === "impact") { if (S.sel) impactClip(S.sel); else toast("Selecione um clipe."); }
  });
  $("#sfxQuick").addEventListener("change", e => {
    const v = e.target.value;
    e.target.value = "";
    if (v && P() && P().status === "ready") addSfx(v);
  });

  // Teclado
  document.addEventListener("keydown", e => {
    const tgt = e.target;
    const typing = tgt.matches && tgt.matches("input[type=text], input[type=number], input[type=password], textarea, select");
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === "z" && !typing) { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
    if (mod && e.key.toLowerCase() === "y" && !typing) { e.preventDefault(); redo(); return; }
    if (typing || mod || e.altKey) return;
    if (!P() || P().status !== "ready" || $("#editor").classList.contains("hidden")) return;
    const k = e.key;
    if (k === "/") { e.preventDefault(); $("#cmdInput").focus(); return; }
    if (k === " ") { e.preventDefault(); togglePlay(); }
    else if (k === "ArrowLeft") { e.preventDefault(); step(e.shiftKey ? -1 : -1 / frameRate()); }
    else if (k === "ArrowRight") { e.preventDefault(); step(e.shiftKey ? 1 : 1 / frameRate()); }
    else if (k === "Home") { e.preventDefault(); pause(); seekOut(0); }
    else if (k === "j" || k === "J") jumpClip(-1);
    else if (k === "l" || k === "L") jumpClip(1);
    else if (k === "m" || k === "M") addMarker();
    else if (k === "s" || k === "S") splitAtCursor();
    else if (k === "e" || k === "E") exactFrame();
    else if (k === "c" || k === "C") { if (!S.compare) cmp(true); }
    else if ((k === "Delete" || k === "Backspace") && (S.sel || S.selText || S.selSfx)) { e.preventDefault(); delSelected(); }
    else if (k === "f" || k === "F") freezeAtCursor();
    else if (k === "t" || k === "T") addText("title");
    else if (k === "Escape" && S.pickZoom) { S.pickZoom = null; $("#screen").style.cursor = ""; }
    else if ((k === "d" || k === "D") && S.sel) {
      const c = selClip();
      if (c) { checkpoint(); c.enabled = c.enabled === false; changed(); }
    }
  });
  document.addEventListener("keyup", e => { if ((e.key === "c" || e.key === "C") && S.compare) cmp(false); });

  window.addEventListener("popstate", route);
  const ro = new ResizeObserver(() => { resizeScreen(); resizeTimeline(); });
  ro.observe($("#viewer"));
  ro.observe($("#timeline"));
  ro.observe($("#seqbar"));
}

boot();
