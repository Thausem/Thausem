/* Thausem Editor — interface (JS puro, sem dependências). */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const uid = () => Math.random().toString(16).slice(2, 10);

const S = {
  info: null,
  project: null,
  mode: "lol",
  seq: "main",           // "main" ou id de um short
  sel: null,             // id do clipe selecionado
  playMode: "edit",
  playIdx: 0,
  hist: [], fut: [],
  tl: { zoom: 0, scroll: 0 },
  compare: false,
  drag: null,
  job: null,
};

// ---------------------------------------------------------------- util
function fmt(t, dec = 1) {
  t = Math.max(0, t || 0);
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
  const ss = s.toFixed(dec).padStart(dec ? 3 + dec : 2, "0");
  return (h ? h + ":" + String(m).padStart(2, "0") : String(m).padStart(2, "0")) + ":" + ss;
}
function parseTime(str) {
  str = String(str).trim().replace(",", ".");
  if (!str) return NaN;
  const parts = str.split(":").map(Number);
  if (parts.some(isNaN)) return NaN;
  return parts.reduce((acc, v) => acc * 60 + v, 0);
}
async function api(method, url, body) {
  const opt = { method, headers: {} };
  if (body instanceof FormData) opt.body = body;
  else if (body !== undefined) { opt.body = JSON.stringify(body); opt.headers["Content-Type"] = "application/json"; }
  const r = await fetch(url, opt);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch (e) { /* ignore */ }
    throw new Error(msg);
  }
  return r.json();
}
let toastTimer;
function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg; t.classList.toggle("err", err); t.classList.remove("hidden");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.add("hidden"), err ? 6000 : 2800);
}
const P = () => S.project;
function currentShort() { return S.seq === "main" ? null : (P().shorts || []).find(s => s.id === S.seq) || null; }
function clips() { const sh = currentShort(); return sh ? sh.clips : P().timeline; }
function enabledClips() { return clips().filter(c => c.enabled !== false); }
const outLen = c => Math.max(0, (c.end - c.start) / (c.speed || 1));
const seqLen = list => list.filter(c => c.enabled !== false).reduce((a, c) => a + outLen(c), 0);
const srcDur = () => P().source.duration;
const PLAT_LABEL = { tiktok: "TikTok", reels: "Instagram Reels", shorts: "YouTube Shorts" };

// ---------------------------------------------------------------- histórico / salvar
function snapshot() {
  const p = P();
  return JSON.stringify({ timeline: p.timeline, shorts: p.shorts, color: p.color, audio: p.audio, export: p.export });
}
function checkpoint() { S.hist.push(snapshot()); if (S.hist.length > 200) S.hist.shift(); S.fut = []; }
function restore(snap) { Object.assign(P(), JSON.parse(snap)); if (S.seq !== "main" && !currentShort()) S.seq = "main"; }
function undo() { if (!S.hist.length) return; S.fut.push(snapshot()); restore(S.hist.pop()); changed(); }
function redo() { if (!S.fut.length) return; S.hist.push(snapshot()); restore(S.fut.pop()); changed(); }
let saveTimer;
function saveSoon() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    const p = P(); if (!p || p.status !== "ready") return;
    try {
      await api("PUT", `/api/projects/${p.id}`, {
        timeline: p.timeline, shorts: p.shorts, color: p.color, audio: p.audio, export: p.export,
        target_duration: p.target_duration,
      });
    } catch (e) { toast("Falha ao salvar: " + e.message, true); }
  }, 500);
}
function changed(save = true) { renderPanels(); drawTimeline(); if (save) saveSoon(); }

// ---------------------------------------------------------------- tela inicial
async function init() {
  S.info = await api("GET", "/api/info");
  renderModeCards();
  bindHome();
  bindEditor();
  const id = new URLSearchParams(location.search).get("p");
  if (id) openProject(id).catch(() => showHome()); else showHome();
  requestAnimationFrame(frame);
}

function renderModeCards() {
  $("#modeCards").innerHTML = S.info.modes.map(m =>
    `<div class="mode-card ${m.key === S.mode ? "on" : ""}" data-mode="${m.key}"><b>${m.label}</b><p>${m.description}</p></div>`).join("");
  $$("#modeCards .mode-card").forEach(el => el.onclick = () => { S.mode = el.dataset.mode; renderModeCards(); });
  $("#modeSeg").innerHTML = S.info.modes.map(m =>
    `<button data-mode="${m.key}" class="${P() && P().mode === m.key ? "on" : ""}">${m.key === "free" ? "Livre" : m.key === "lol" ? "LoL" : "CS2"}</button>`).join("");
  $$("#modeSeg button").forEach(b => b.onclick = () => {
    if (!P()) return;
    P().mode = b.dataset.mode; renderModeCards();
    toast(`Modo ${b.textContent}: clique em ⚡ Pré-editar para aplicar.`);
  });
}

async function showHome() {
  history.replaceState(null, "", location.pathname);
  pauseAll();
  S.project = null;
  $("#home").classList.remove("hidden");
  $("#editor").classList.add("hidden");
  $("#topControls").classList.add("hidden");
  $("#projName").textContent = "";
  const list = await api("GET", "/api/projects");
  const box = $("#recentList");
  if (!list.length) { box.innerHTML = '<p class="muted">Nenhum projeto ainda.</p>'; return; }
  box.innerHTML = list.map(p => `
    <div class="recent-item" data-id="${p.id}">
      <span class="tag ${p.mode}">${p.mode === "free" ? "Livre" : p.mode.toUpperCase()}</span>
      <span class="name" title="${esc(p.name)}">${esc(p.name)}</span>
      <span class="muted small">${fmt(p.duration, 0)}</span>
      <button class="x" data-del="${p.id}" title="Apagar projeto">✕</button>
    </div>`).join("");
  $$(".recent-item", box).forEach(el => el.onclick = e => {
    if (e.target.dataset.del) {
      if (confirm("Apagar este projeto (e os arquivos gerados)?"))
        api("DELETE", `/api/projects/${e.target.dataset.del}`).then(showHome);
      return;
    }
    openProject(el.dataset.id);
  });
}
function esc(s) { return String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

function bindHome() {
  const drop = $("#drop"), input = $("#fileInput");
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, () => drop.classList.remove("over")));
  drop.addEventListener("drop", e => {
    e.preventDefault();
    if (e.dataTransfer.files.length) { input.files = e.dataTransfer.files; input.onchange(); }
  });
  input.onchange = () => { $("#fileName").textContent = input.files[0] ? input.files[0].name : ""; };
  $("#btnCreate").onclick = createProject;
}

function createProject() {
  const file = $("#fileInput").files[0];
  const path = $("#pathInput").value.trim();
  const target = parseTime($("#newTarget").value);
  if (!file && !path) return toast("Escolha um vídeo primeiro.", true);
  if (!(target > 0)) return toast("Duração inválida. Use mm:ss (ex.: 10:00).", true);
  const fd = new FormData();
  if (file) fd.append("file", file); else fd.append("path", path);
  fd.append("mode", S.mode);
  fd.append("target_duration", String(target));
  fd.append("shorts_count", String(clamp(+$("#newShorts").value || 0, 0, 8)));
  const bar = $("#uploadBar");
  bar.classList.remove("hidden");
  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/api/projects");
  xhr.upload.onprogress = e => {
    if (!e.lengthComputable) return;
    const f = e.loaded / e.total;
    $("div", bar).style.width = (f * 100).toFixed(1) + "%";
    $("span", bar).textContent = f < 1 ? `Enviando… ${(f * 100).toFixed(0)}%` : "Lendo arquivo…";
  };
  xhr.onload = () => {
    bar.classList.add("hidden");
    if (xhr.status >= 300) {
      let m = xhr.statusText; try { m = JSON.parse(xhr.responseText).detail; } catch (e) { /* */ }
      return toast(m, true);
    }
    openProject(JSON.parse(xhr.responseText).id);
  };
  xhr.onerror = () => { bar.classList.add("hidden"); toast("Falha no envio.", true); };
  xhr.send(fd);
}

// ---------------------------------------------------------------- editor
async function openProject(id) {
  S.project = await api("GET", `/api/projects/${id}`);
  S.seq = "main"; S.sel = null; S.hist = []; S.fut = []; S.tl = { zoom: 0, scroll: 0 };
  history.replaceState(null, "", `?p=${id}`);
  $("#home").classList.add("hidden");
  $("#editor").classList.remove("hidden");
  $("#topControls").classList.remove("hidden");
  $("#projName").textContent = P().name;
  $("#targetInput").value = fmt(P().target_duration, 0);
  renderModeCards();
  const v = $("#video");
  v.src = `/api/projects/${id}/media`;
  v.load();
  loadMusic();
  if (P().status !== "ready") return pollAnalysis(id);
  $("#busy").classList.add("hidden");
  resizeCanvases();
  changed(false);
}

async function pollAnalysis(id) {
  const busy = $("#busy");
  busy.classList.remove("hidden");
  while (S.project && S.project.id === id) {
    const p = await api("GET", `/api/projects/${id}`);
    $("#busyMsg").textContent = p.message || "Analisando…";
    $("#busyBar").style.width = ((p.progress || 0) * 100).toFixed(0) + "%";
    if (p.status === "ready") {
      S.project = p; busy.classList.add("hidden");
      if (p.proxy) { $("#video").src = `/api/projects/${id}/media?proxy=1`; }
      resizeCanvases(); changed(false);
      toast("Pré-edição pronta! Revise e ajuste o que quiser.");
      return;
    }
    if (p.status === "error") { $("#busyMsg").textContent = p.message; $(".spinner", busy).classList.add("hidden"); return; }
    await new Promise(r => setTimeout(r, 900));
  }
}

function bindEditor() {
  $("#btnHome").onclick = showHome;
  $("#btnUndo").onclick = undo;
  $("#btnRedo").onclick = redo;
  $("#btnAuto").onclick = rerunAuto;
  $("#targetInput").onchange = () => {
    const t = parseTime($("#targetInput").value);
    if (!(t > 0)) return toast("Duração inválida.", true);
    P().target_duration = t; renderOutLen(); saveSoon();
    toast("Duração alterada: clique em ⚡ Pré-editar para recalcular os cortes.");
  };
  $$("#tabs button").forEach(b => b.onclick = () => {
    $$("#tabs button").forEach(x => x.classList.toggle("on", x === b));
    $$(".tab").forEach(t => t.classList.toggle("on", t.id === "tab-" + b.dataset.tab));
  });
  $$("#playMode button").forEach(b => b.onclick = () => {
    S.playMode = b.dataset.v;
    $$("#playMode button").forEach(x => x.classList.toggle("on", x === b));
  });
  $("#btnPlay").onclick = togglePlay;
  $("#btnPrev").onclick = () => jumpClip(-1);
  $("#btnNext").onclick = () => jumpClip(1);
  const cmp = $("#btnCompare");
  cmp.onmousedown = () => { S.compare = true; };
  ["mouseup", "mouseleave"].forEach(ev => cmp.addEventListener(ev, () => { S.compare = false; }));
  $("#btnAddClip").onclick = addClipAtPlayhead;
  $("#btnSplit").onclick = splitAtPlayhead;
  $("#btnSort").onclick = () => { checkpoint(); clips().sort((a, b) => a.start - b.start); changed(); };
  $("#btnMain").onclick = () => selectSeq("main");
  $("#btnRegenShorts").onclick = async () => {
    if (!confirm("Gerar os cortes verticais novamente? Os cortes atuais serão substituídos.")) return;
    checkpoint();
    const p = await api("POST", `/api/projects/${P().id}/autoedit`,
      { mode: P().mode, target_duration: P().target_duration, parts: ["shorts"], shorts_count: shortsCount() });
    P().shorts = p.shorts; selectSeq("main");
  };
  $$("[data-color]").forEach(b => b.onclick = () => {
    checkpoint();
    const p = P(), auto = p.color_auto || {}, look = p.color_look || {};
    const neutral = { brightness: 0, contrast: 1, saturation: 1, gamma: 1, vibrance: 0, warmth: 0, sharpen: 0 };
    if (b.dataset.color === "neutral") p.color = { ...neutral };
    else if (b.dataset.color === "autoonly") p.color = { ...neutral, ...auto };
    else {
      p.color = { ...neutral, ...look };
      p.color.brightness = +((look.brightness || 0) + (auto.brightness || 0)).toFixed(3);
      const lim = { gamma: [0.8, 1.4], contrast: [0.9, 1.3], saturation: [0.8, 1.5] };
      for (const k in lim) p.color[k] = +clamp((look[k] ?? 1) * (auto[k] ?? 1), ...lim[k]).toFixed(3);
    }
    changed();
  });
  $("#musicInput").onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    const p = await api("POST", `/api/projects/${P().id}/music`, fd);
    P().music = p.music; loadMusic(); renderAudio(); toast("Música adicionada.");
  };
  $("#btnMusicDel").onclick = async () => {
    const p = await api("DELETE", `/api/projects/${P().id}/music`);
    P().music = p.music; loadMusic(); renderAudio();
  };
  ["expRes", "expFps", "expQ"].forEach(id => $("#" + id).onchange = () => {
    P().export = { resolution: +$("#expRes").value, fps: +$("#expFps").value, quality: $("#expQ").value };
    saveSoon();
  });
  $("#btnRender").onclick = startRender;
  bindTimeline();
  window.addEventListener("resize", () => { resizeCanvases(); drawTimeline(); });
  window.addEventListener("keydown", onKey);
}

function shortsCount() {
  const n = (P().shorts || []).filter(s => s.platform === "tiktok").length;
  return n || 3;
}

async function rerunAuto() {
  const p = P();
  if (S.hist.length && !confirm("Refazer a pré-edição automática? Seus ajustes manuais nos cortes serão substituídos (dá para desfazer com Ctrl+Z).")) return;
  checkpoint();
  $("#btnAuto").disabled = true;
  try {
    const r = await api("POST", `/api/projects/${p.id}/autoedit`,
      { mode: p.mode, target_duration: p.target_duration, shorts_count: shortsCount() });
    Object.assign(p, r);
    S.seq = "main"; S.sel = null;
    changed();
    toast(`Pré-edição (${r.mode_label}) aplicada.`);
  } catch (e) { toast(e.message, true); }
  $("#btnAuto").disabled = false;
}

function selectSeq(id) {
  S.seq = id; S.sel = null; S.playIdx = 0;
  const c = enabledClips()[0];
  if (c) seek(c.start);
  changed(false);
}

// ---------------------------------------------------------------- painéis
function renderPanels() {
  renderClipList(); renderColor(); renderAudio(); renderShorts(); renderExport(); renderOutLen();
  const sh = currentShort();
  $("#seqBadge").textContent = sh ? `${PLAT_LABEL[sh.platform]} — ${sh.name}` : "Vídeo principal (YouTube)";
  $("#seqBadge").classList.toggle("short", !!sh);
  $("#seqTitle").textContent = sh ? `Editando corte: ${PLAT_LABEL[sh.platform]} — ${sh.name}` : "Vídeo principal (YouTube 16:9)";
  $("#btnUndo").disabled = !S.hist.length; $("#btnRedo").disabled = !S.fut.length;
}

function renderOutLen() {
  const sh = currentShort();
  const len = seqLen(clips());
  let html;
  if (sh) {
    const pl = S.info.platforms[sh.platform];
    const ok = len >= pl.min_duration - 0.5 && len <= pl.max_duration + 0.5;
    html = `Saída <b class="${ok ? "ok" : "warn"}">${fmt(len)}</b> · ideal ${pl.min_duration}–${pl.max_duration}s`;
  } else {
    const t = P().target_duration;
    const ok = Math.abs(len - t) <= Math.max(2, t * 0.03);
    html = `Saída <b class="${ok ? "ok" : "warn"}">${fmt(len)}</b> / alvo ${fmt(t, 0)}`;
  }
  $("#outLen").innerHTML = html;
}

function clipClass(c) {
  return [c.kind === "teaser" ? "teaser" : "", (c.speed !== 1 || c.zoom > 1) ? "fx" : "",
    c.enabled === false ? "off" : "", c.id === S.sel ? "sel" : ""].join(" ");
}

function renderClipList() {
  const list = clips();
  const box = $("#clipList");
  let acc = 0;
  box.innerHTML = list.map((c, i) => {
    const pos = acc; if (c.enabled !== false) acc += outLen(c);
    const sel = c.id === S.sel;
    return `<div class="clip-row ${clipClass(c)}" draggable="true" data-id="${c.id}" data-i="${i}">
      <input type="checkbox" data-k="enabled" ${c.enabled !== false ? "checked" : ""} title="Usar este clipe">
      <div class="lbl"><input data-k="label" value="${esc(c.label)}">
        <div class="meta">#${i + 1} · ${fmt(c.start)}→${fmt(c.end)} · ${outLen(c).toFixed(1)}s · saída ${fmt(pos, 0)}${c.speed !== 1 ? ` · ${c.speed}x` : ""}${c.zoom > 1 ? ` · zoom ${c.zoom}` : ""}</div></div>
      <div class="ctrl"><button class="x" data-act="up" title="Subir">▲</button><button class="x" data-act="down" title="Descer">▼</button><button class="x" data-act="del" title="Remover">✕</button></div>
      ${sel ? `<div class="clip-edit">
        <label>Início<input data-k="start" value="${fmt(c.start, 2)}"></label>
        <label>Fim<input data-k="end" value="${fmt(c.end, 2)}"></label>
        <label>Velocidade<select data-k="speed">${[0.25, 0.5, 0.6, 0.75, 1, 1.25, 1.5, 2].map(v => `<option ${v === c.speed ? "selected" : ""}>${v}</option>`).join("")}</select></label>
        <label>Zoom<input data-k="zoom" type="number" step="0.05" min="1" max="2.5" value="${c.zoom || 1}"></label>
      </div>` : ""}
    </div>`;
  }).join("") || '<p class="muted">Sem clipes. Dê duplo clique na timeline ou use "+ Clipe no cursor".</p>';

  $$(".clip-row", box).forEach(row => {
    const c = list[+row.dataset.i];
    row.onclick = e => {
      if (e.target.closest("input,select,button")) return;
      S.sel = c.id; seek(c.start); S.playIdx = enabledClips().indexOf(c); changed(false);
    };
    $$("[data-k]", row).forEach(inp => {
      inp.onclick = e => e.stopPropagation();
      inp.onchange = () => {
        checkpoint();
        const k = inp.dataset.k;
        if (k === "enabled") c.enabled = inp.checked;
        else if (k === "label") c.label = inp.value;
        else if (k === "start" || k === "end") {
          const t = parseTime(inp.value);
          if (isNaN(t)) return toast("Tempo inválido", true);
          c[k] = clamp(t, 0, srcDur());
          if (c.end - c.start < 0.2) c.end = Math.min(srcDur(), c.start + 0.2);
        } else if (k === "speed") c.speed = +inp.value;
        else if (k === "zoom") c.zoom = clamp(+inp.value || 1, 1, 2.5);
        changed();
      };
    });
    $$("[data-act]", row).forEach(b => b.onclick = e => {
      e.stopPropagation(); checkpoint();
      const i = +row.dataset.i;
      if (b.dataset.act === "del") list.splice(i, 1);
      else {
        const j = b.dataset.act === "up" ? i - 1 : i + 1;
        if (j < 0 || j >= list.length) return;
        [list[i], list[j]] = [list[j], list[i]];
      }
      changed();
    });
    row.ondragstart = e => { e.dataTransfer.setData("text/plain", row.dataset.i); };
    row.ondragover = e => { e.preventDefault(); row.classList.add("drag-over"); };
    row.ondragleave = () => row.classList.remove("drag-over");
    row.ondrop = e => {
      e.preventDefault(); row.classList.remove("drag-over");
      const from = +e.dataTransfer.getData("text/plain"), to = +row.dataset.i;
      if (from === to || isNaN(from)) return;
      checkpoint();
      const [m] = list.splice(from, 1); list.splice(to, 0, m); changed();
    };
  });
}

function sliderRow(obj, key, label, min, max, step, onCommit) {
  const id = "s_" + key;
  return { html: `<label><span>${label}</span><input type="range" id="${id}" min="${min}" max="${max}" step="${step}" value="${obj[key] ?? 0}"><input type="number" id="${id}n" min="${min}" max="${max}" step="${step}" value="${obj[key] ?? 0}"></label>`, id, key, onCommit };
}
function bindSliders(rows, obj) {
  rows.forEach(r => {
    const rng = $("#" + r.id), num = $("#" + r.id + "n");
    let started = false;
    const set = v => { if (!started) { checkpoint(); started = true; } obj[r.key] = +v; rng.value = v; num.value = v; };
    rng.oninput = () => set(rng.value);
    num.onchange = () => set(num.value);
    rng.onchange = () => { started = false; changed(); };
    num.addEventListener("change", () => { started = false; changed(); });
  });
}
function renderColor() {
  const c = P().color || {};
  const rows = [
    sliderRow(c, "brightness", "Brilho", -0.3, 0.3, 0.005),
    sliderRow(c, "contrast", "Contraste", 0.5, 1.8, 0.01),
    sliderRow(c, "saturation", "Saturação", 0, 2.5, 0.01),
    sliderRow(c, "gamma", "Gama (meios-tons)", 0.5, 2, 0.01),
    sliderRow(c, "vibrance", "Vibração", -1, 1.5, 0.01),
    sliderRow(c, "warmth", "Temperatura (frio ↔ quente)", -0.5, 0.5, 0.01),
    sliderRow(c, "sharpen", "Nitidez", 0, 1.5, 0.05),
  ];
  $("#colorSliders").innerHTML = rows.map(r => r.html).join("");
  bindSliders(rows, c);
}
function renderAudio() {
  const a = P().audio || {};
  const rows = [
    sliderRow(a, "game_volume", "Volume do jogo", 0, 2, 0.05),
    sliderRow(a, "loudness", "Loudness final (LUFS) — plataformas usam ≈ -14", -20, -8, 0.5),
    sliderRow(a, "compressor", "Compressor (segura picos de tiros/explosões)", 0, 2, 0.1),
    sliderRow(a, "highpass", "Corte de graves (Hz)", 0, 200, 5),
    sliderRow(a, "music_volume", "Volume da música", 0, 1, 0.01),
    sliderRow(a, "ducking", "Ducking da música", 0, 2, 0.1),
    sliderRow(a, "fade", "Fade início/fim (s)", 0, 3, 0.1),
  ];
  $("#audioSliders").innerHTML = rows.map(r => r.html).join("");
  bindSliders(rows, a);
  $("#musicName").textContent = P().music ? P().music.name : "Nenhuma";
}
function loadMusic() {
  const m = $("#music");
  if (P() && P().music) m.src = `/api/projects/${P().id}/media?music=${Date.now()}`.replace("/media?", "/music_file?");
  else m.removeAttribute("src");
}

function renderShorts() {
  const box = $("#shortsList");
  const shorts = P().shorts || [];
  if (!shorts.length) { box.innerHTML = '<p class="muted">Nenhum corte. Use "Gerar cortes novamente".</p>'; return; }
  box.innerHTML = Object.keys(PLAT_LABEL).map(pl => {
    const items = shorts.filter(s => s.platform === pl);
    if (!items.length) return "";
    const spec = S.info.platforms[pl];
    return `<div class="short-group"><h4>${PLAT_LABEL[pl]} · ${spec.min_duration}–${spec.max_duration}s</h4>` + items.map(s => {
      const len = seqLen(s.clips);
      const ok = len >= spec.min_duration - 0.5 && len <= spec.max_duration + 0.5;
      const sel = S.seq === s.id;
      return `<div class="short-card ${sel ? "sel" : ""} ${s.enabled === false ? "off" : ""}" data-id="${s.id}">
        <div class="head"><input type="checkbox" data-k="enabled" ${s.enabled !== false ? "checked" : ""}>
          <b>${esc(s.name)}</b><span class="${ok ? "dur-ok" : "dur-bad"}">${len.toFixed(1)}s</span>
          <button class="btn small" data-act="edit">${sel ? "Editando" : "Editar"}</button></div>
        ${sel ? `<div class="fields">
          <label class="full">Texto do gancho (aparece no início)<input type="text" data-k="hook_text" value="${esc(s.hook_text)}"></label>
          <label>Duração do texto (s)<input type="number" data-k="hook_seconds" step="0.5" min="0" max="10" value="${s.hook_seconds}"></label>
          <label>Enquadramento<select data-k="layout"><option value="crop" ${s.layout === "crop" ? "selected" : ""}>Recorte (tela cheia)</option><option value="blur" ${s.layout === "blur" ? "selected" : ""}>Inteiro + fundo desfocado</option></select></label>
          <label>Posição horizontal<input type="range" data-k="crop_x" min="0" max="1" step="0.01" value="${s.crop_x}"></label>
          <label>Zoom do recorte<input type="range" data-k="crop_zoom" min="1" max="2" step="0.05" value="${s.crop_zoom}"></label>
          <label class="full"><span class="row gap"><button class="btn small" data-act="dup">Duplicar</button>
          <button class="btn small" data-act="render">Renderizar este</button>
          <button class="btn small danger" data-act="del">Excluir</button></span></label>
        </div>` : ""}
      </div>`;
    }).join("") + "</div>";
  }).join("");
  $$(".short-card", box).forEach(card => {
    const s = shorts.find(x => x.id === card.dataset.id);
    $(".head", card).onclick = e => { if (!e.target.closest("input")) selectSeq(s.id); };
    $$("[data-k]", card).forEach(inp => {
      const k = inp.dataset.k;
      const apply = () => {
        if (k === "enabled") s.enabled = inp.checked;
        else if (["hook_seconds", "crop_x", "crop_zoom"].includes(k)) s[k] = +inp.value;
        else s[k] = inp.value;
      };
      if (inp.type === "range") {
        inp.onpointerdown = () => checkpoint();
        inp.oninput = apply;
        inp.onchange = () => { apply(); saveSoon(); drawTimeline(); };
      } else inp.onchange = () => { checkpoint(); apply(); changed(); };
    });
    $$("[data-act]", card).forEach(b => b.onclick = e => {
      e.stopPropagation();
      const act = b.dataset.act;
      if (act === "edit") return selectSeq(s.id);
      if (act === "render") return startRender([{ target: "short", short_id: s.id }]);
      checkpoint();
      if (act === "del") { P().shorts.splice(P().shorts.indexOf(s), 1); S.seq = "main"; }
      if (act === "dup") {
        const copy = JSON.parse(JSON.stringify(s));
        copy.id = uid(); copy.name += " (cópia)"; copy.clips.forEach(c => c.id = uid());
        P().shorts.splice(P().shorts.indexOf(s) + 1, 0, copy);
      }
      changed();
    });
  });
}

function renderExport() {
  const ex = P().export || { resolution: 1080, fps: 0, quality: "alta" };
  $("#expRes").value = String(ex.resolution); $("#expFps").value = String(ex.fps || 0); $("#expQ").value = ex.quality;
  const prev = new Set($$("#expTargets input:checked").map(i => i.value));
  const first = !$("#expTargets").children.length;
  const opts = [{ v: "main", l: `YouTube — vídeo principal (${fmt(seqLen(P().timeline), 0)})` }]
    .concat((P().shorts || []).filter(s => s.enabled !== false).map(s => ({ v: s.id, l: `${PLAT_LABEL[s.platform]} — ${s.name} (${seqLen(s.clips).toFixed(0)}s)` })));
  $("#expTargets").innerHTML = opts.map(o =>
    `<label><input type="checkbox" value="${o.v}" ${first || prev.has(o.v) ? "checked" : ""}> ${esc(o.l)}</label>`).join("");
  renderOutputs();
}
function renderOutputs() {
  const outs = P().outputs || [];
  $("#outputs").innerHTML = outs.length ? outs.map(o =>
    `<div class="out-item"><span title="${esc(o.file)}">${esc(o.label)}</span><a href="${o.url}" target="_blank">abrir</a><a href="${o.url}?download=1">baixar</a></div>`).join("")
    : '<p class="muted">Nada renderizado ainda.</p>';
}

async function startRender(targets) {
  if (!Array.isArray(targets)) {
    targets = $$("#expTargets input:checked").map(i => i.value === "main" ? { target: "main" } : { target: "short", short_id: i.value });
  }
  if (!targets.length) return toast("Selecione o que renderizar.", true);
  clearTimeout(saveTimer);
  const p = P();
  await api("PUT", `/api/projects/${p.id}`, { timeline: p.timeline, shorts: p.shorts, color: p.color, audio: p.audio, export: p.export });
  try {
    S.job = await api("POST", `/api/projects/${p.id}/render`, { targets });
  } catch (e) { return toast(e.message, true); }
  $$("#tabs button").find(b => b.dataset.tab === "export").click();
  $("#job").classList.remove("hidden");
  $("#btnRender").disabled = true;
  while (S.job && S.job.status === "running") {
    await new Promise(r => setTimeout(r, 800));
    S.job = await api("GET", `/api/jobs/${S.job.id}`);
    $("#jobBar").style.width = (S.job.progress * 100).toFixed(1) + "%";
    $("#jobMsg").textContent = S.job.message;
  }
  $("#btnRender").disabled = false;
  if (S.job.status === "done") {
    const fresh = await api("GET", `/api/projects/${p.id}`);
    P().outputs = fresh.outputs; renderOutputs(); toast("Renderização concluída!");
  } else toast("Erro na renderização: " + S.job.message, true);
}

// ---------------------------------------------------------------- reprodução
const video = () => $("#video");
function seek(t) { video().currentTime = clamp(t, 0, srcDur()); }
function pauseAll() { const v = $("#video"); if (v) v.pause(); $("#music").pause(); $("#btnPlay").textContent = "▶"; }
function togglePlay() {
  const v = video();
  if (!v.paused) return pauseAll();
  if (S.playMode === "edit") {
    const list = enabledClips();
    if (!list.length) return toast("Nenhum clipe habilitado.", true);
    let idx = list.findIndex(c => v.currentTime >= c.start - 0.05 && v.currentTime < c.end - 0.05);
    if (idx < 0) { idx = 0; seek(list[0].start); }
    S.playIdx = idx;
    v.playbackRate = list[idx].speed || 1;
    const m = $("#music");
    if (m.src) { m.currentTime = editTime() % (m.duration || 1e9); m.volume = clamp((P().audio.music_volume || 0) * 1.5, 0, 1); m.play().catch(() => { }); }
  } else v.playbackRate = 1;
  v.play();
  $("#btnPlay").textContent = "❚❚";
}
function jumpClip(dir) {
  const list = enabledClips(); if (!list.length) return;
  const t = video().currentTime;
  let idx = list.findIndex(c => t >= c.start - 0.05 && t < c.end);
  if (idx < 0) idx = dir > 0 ? -1 : list.length;
  idx = clamp(idx + dir, 0, list.length - 1);
  S.playIdx = idx; S.sel = list[idx].id; seek(list[idx].start);
  video().playbackRate = list[idx].speed || 1;
  changed(false);
}
function editTime() {
  // Posição atual na linha do tempo de saída.
  const list = enabledClips(); let acc = 0;
  const t = video().currentTime;
  for (let i = 0; i < list.length; i++) {
    const c = list[i];
    if (i === S.playIdx && t >= c.start - 0.1 && t <= c.end + 0.1) return acc + Math.max(0, t - c.start) / (c.speed || 1);
    acc += outLen(c);
  }
  return 0;
}
function activeClip() {
  const t = video().currentTime, list = enabledClips();
  if (S.playMode === "edit" && !video().paused) return list[S.playIdx];
  const sel = list.find(c => c.id === S.sel && t >= c.start && t <= c.end);
  return sel || list.find(c => t >= c.start && t <= c.end) || null;
}

function playbackTick() {
  const v = video();
  if (v.paused || S.playMode !== "edit") return;
  const list = enabledClips();
  let c = list[S.playIdx];
  if (!c) return pauseAll();
  if (v.currentTime >= c.end - 0.02 || v.currentTime < c.start - 0.6) {
    S.playIdx++;
    c = list[S.playIdx];
    if (!c) { pauseAll(); S.playIdx = 0; return; }
    v.currentTime = c.start;
    v.playbackRate = c.speed || 1;
  }
}

// ---------------------------------------------------------------- prévia (canvas)
function cssFilter() {
  if (S.compare) return "none";
  const c = P().color || {};
  const b = 1 + (c.brightness || 0) * 1.6 + ((c.gamma || 1) - 1) * 0.35;
  const sat = (c.saturation ?? 1) * (1 + (c.vibrance || 0) * 0.35);
  const warm = c.warmth || 0;
  let f = `brightness(${b.toFixed(3)}) contrast(${(c.contrast ?? 1).toFixed(3)}) saturate(${sat.toFixed(3)})`;
  if (warm > 0) f += ` sepia(${(warm * 0.5).toFixed(3)})`;
  if (warm < 0) f += ` hue-rotate(${(warm * 25).toFixed(1)}deg)`;
  return f;
}

function resizeCanvases() {
  const sh = currentShort();
  const scr = $("#screen");
  const vw = $("#viewer").clientWidth - 20, vh = $("#viewer").clientHeight - 20;
  const ar = sh ? 9 / 16 : 16 / 9;
  let w = vw, h = w / ar;
  if (h > vh) { h = vh; w = h * ar; }
  const dpr = window.devicePixelRatio || 1;
  scr.style.width = Math.max(10, w) + "px"; scr.style.height = Math.max(10, h) + "px";
  scr.width = Math.max(10, Math.round(w * dpr)); scr.height = Math.max(10, Math.round(h * dpr));
  const tl = $("#timeline");
  tl.width = tl.clientWidth * dpr; tl.height = tl.clientHeight * dpr;
}

let lastSeqAspect = null;
function frame() {
  requestAnimationFrame(frame);
  if (!P() || P().status !== "ready") return;
  const aspect = currentShort() ? "v" : "h";
  if (aspect !== lastSeqAspect) { lastSeqAspect = aspect; resizeCanvases(); }
  playbackTick();
  drawScreen();
  drawTimeline();
  const v = video();
  $("#tc").textContent = S.playMode === "edit" && !v.paused ? `${fmt(editTime())} (orig ${fmt(v.currentTime)})` : fmt(v.currentTime);
}

function drawScreen() {
  const cv = $("#screen"), ctx = cv.getContext("2d");
  const v = video(), W = cv.width, H = cv.height;
  ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, H);
  if (!v.videoWidth) return;
  const vw = v.videoWidth, vh = v.videoHeight;
  const c = activeClip();
  const z = c && c.zoom > 1 ? c.zoom : 1;
  const sh = currentShort();
  ctx.save();
  ctx.filter = cssFilter();
  if (!sh) {
    const sw = vw / z, shh = vh / z;
    const scale = Math.min(W / sw, H / shh);
    const dw = sw * scale, dh = shh * scale;
    ctx.drawImage(v, (vw - sw) / 2, (vh - shh) / 2, sw, shh, (W - dw) / 2, (H - dh) / 2, dw, dh);
  } else {
    const cx = sh.crop_x ?? 0.5, cz = sh.crop_zoom || 1;
    // zoom do clipe aplicado antes do enquadramento
    const zw = vw / z, zh = vh / z, zx = (vw - zw) / 2, zy = (vh - zh) / 2;
    if (sh.layout === "blur") {
      const s = Math.max(W / zw, H / zh);
      ctx.filter = cssFilter().replace("none", "") + " blur(" + Math.round(W / 40) + "px) brightness(0.85)";
      ctx.drawImage(v, zx, zy, zw, zh, (W - zw * s) / 2, (H - zh * s) / 2, zw * s, zh * s);
      ctx.filter = cssFilter();
      const fw = W * cz, fh = fw * zh / zw;
      const vis = Math.min(fw, W);
      const srcW = zw * vis / fw;
      ctx.drawImage(v, zx + (zw - srcW) * cx, zy, srcW, zh, (W - vis) / 2, (H - fh) / 2, vis, fh);
    } else {
      let cw = Math.min(zw, zh * 9 / 16) / cz, ch = cw * 16 / 9;
      ctx.drawImage(v, zx + (zw - cw) * cx, zy + (zh - ch) / 2, cw, ch, 0, 0, W, H);
    }
    ctx.restore(); ctx.save();
    const spec = S.info.platforms[sh.platform];
    // Texto do gancho
    const et = S.playMode === "edit" && !v.paused ? editTime() : (c && enabledClips()[0] === c ? (v.currentTime - c.start) / (c.speed || 1) : 99);
    if (sh.hook_text && et < (sh.hook_seconds || 0)) {
      const size = W * 0.085;
      ctx.font = `bold ${size}px DejaVu Sans, Arial, sans-serif`;
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      ctx.lineWidth = Math.max(3, size / 6); ctx.strokeStyle = "#000"; ctx.fillStyle = "#fff"; ctx.lineJoin = "round";
      wrapText(sh.hook_text.replace(/[\p{Extended_Pictographic}\u{FE0F}\u{200D}]/gu, "").trim().toUpperCase(), 16).forEach((line, i) => {
        const y = H * (spec.safe_top + 0.05) + i * size * 1.18;
        ctx.strokeText(line, W / 2, y); ctx.fillText(line, W / 2, y);
      });
    }
    // Guias de área segura (a interface do app cobre essas faixas)
    ctx.setLineDash([6, 6]); ctx.strokeStyle = "rgba(255,255,255,.25)"; ctx.lineWidth = 1;
    ctx.strokeRect(0.5, H * spec.safe_top, W - 1, H * (1 - spec.safe_top - spec.safe_bottom));
  }
  ctx.restore();
}
function wrapText(text, width) {
  const out = []; let cur = "";
  for (const w of text.split(/\s+/)) {
    if (cur && (cur + " " + w).length > width) { out.push(cur); cur = w; } else cur = (cur + " " + w).trim();
  }
  if (cur) out.push(cur);
  return out;
}

// ---------------------------------------------------------------- timeline
const TL = { ruler: 20, curveTop: 22, curveH: 64, laneTop: 94, laneH: 30, laneGap: 4 };
function view() {
  const dur = srcDur();
  const maxZoom = Math.max(1, dur / 8);
  const factor = Math.pow(maxZoom, S.tl.zoom / 100);
  const span = dur / factor;
  const start = (dur - span) * (S.tl.scroll / 1000);
  return { start, span, dur };
}
function tx(t, W) { const v = view(); return (t - v.start) / v.span * W; }
function xt(x, W) { const v = view(); return v.start + x / W * v.span; }

function laneLayout(list) {
  const lanes = []; const pos = new Map();
  [...list].sort((a, b) => a.start - b.start).forEach(c => {
    let l = lanes.findIndex(end => end <= c.start + 1e-3);
    if (l < 0) { l = lanes.length; lanes.push(0); }
    lanes[l] = c.end; pos.set(c.id, l);
  });
  return pos;
}

function drawTimeline() {
  const cv = $("#timeline"); if (!cv || !P() || P().status !== "ready") return;
  const ctx = cv.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const W = cv.width / dpr, H = cv.height / dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = "#14171c"; ctx.fillRect(0, 0, W, H);
  const v = view();

  // Régua
  const steps = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1200];
  const step = steps.find(s => s / v.span * W > 70) || 1800;
  ctx.fillStyle = "#8b92a0"; ctx.font = "10px ui-monospace, monospace"; ctx.textBaseline = "top";
  ctx.strokeStyle = "#2c313b"; ctx.lineWidth = 1;
  for (let t = Math.floor(v.start / step) * step; t <= v.start + v.span; t += step) {
    const x = Math.round(tx(t, W)) + 0.5;
    ctx.beginPath(); ctx.moveTo(x, 12); ctx.lineTo(x, H); ctx.stroke();
    ctx.fillText(fmt(t, step < 1 ? 1 : 0), x + 3, 3);
  }

  // Curva de intensidade
  const curve = P().curve;
  if (curve && curve.values.length) {
    const vals = curve.values, hop = curve.hop;
    const top = TL.curveTop, ch = TL.curveH;
    const grad = ctx.createLinearGradient(0, top, 0, top + ch);
    grad.addColorStop(0, "rgba(232,162,58,.85)"); grad.addColorStop(1, "rgba(232,162,58,.08)");
    ctx.fillStyle = grad; ctx.beginPath(); ctx.moveTo(0, top + ch);
    for (let x = 0; x <= W; x += 1) {
      const t0 = xt(x, W), t1 = xt(x + 1, W);
      let m = 0;
      for (let i = Math.max(0, Math.floor(t0 / hop)); i <= Math.min(vals.length - 1, Math.ceil(t1 / hop)); i++) m = Math.max(m, vals[i]);
      ctx.lineTo(x, top + ch - m * ch);
    }
    ctx.lineTo(W, top + ch); ctx.closePath(); ctx.fill();
    ctx.fillStyle = "#fff";
    (P().events || []).forEach(e => {
      const x = tx(e.t, W); if (x < 0 || x > W) return;
      ctx.beginPath(); ctx.arc(x, top + ch - e.v * ch, 2.5, 0, 7); ctx.fill();
    });
    ctx.fillStyle = "#8b92a0"; ctx.fillText("intensidade", 4, top + 2);
  }

  // Clipes
  const list = clips();
  const lanes = laneLayout(list);
  const order = new Map(list.map((c, i) => [c.id, i + 1]));
  list.forEach(c => {
    const l = lanes.get(c.id) || 0;
    const y = TL.laneTop + l * (TL.laneH + TL.laneGap);
    const x0 = tx(c.start, W), x1 = tx(c.end, W);
    if (x1 < 0 || x0 > W) return;
    const fx = c.speed !== 1 || c.zoom > 1;
    let col = c.kind === "teaser" ? "#7d4fc0" : fx ? "#b8434a" : "#2f6fb8";
    if (c.enabled === false) col = "#3a3f48";
    ctx.fillStyle = col; roundRect(ctx, x0, y, Math.max(2, x1 - x0), TL.laneH, 4); ctx.fill();
    if (c.id === S.sel) { ctx.strokeStyle = "#e8a23a"; ctx.lineWidth = 2; roundRect(ctx, x0, y, Math.max(2, x1 - x0), TL.laneH, 4); ctx.stroke(); }
    ctx.fillStyle = "rgba(255,255,255,.35)";
    ctx.fillRect(x0, y + 4, 3, TL.laneH - 8); ctx.fillRect(x1 - 3, y + 4, 3, TL.laneH - 8);
    if (x1 - x0 > 30) {
      ctx.save(); ctx.beginPath(); ctx.rect(x0 + 5, y, x1 - x0 - 10, TL.laneH); ctx.clip();
      ctx.fillStyle = "#fff"; ctx.font = "600 11px Inter, sans-serif"; ctx.textBaseline = "middle";
      ctx.fillText(`#${order.get(c.id)} ${c.label || ""}${c.speed !== 1 ? " · " + c.speed + "x" : ""}`, x0 + 7, y + TL.laneH / 2);
      ctx.restore();
    }
  });

  // Cursor
  const px = tx(video().currentTime, W);
  ctx.strokeStyle = "#ff4f4f"; ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.moveTo(px, 0); ctx.lineTo(px, H); ctx.stroke();
  ctx.fillStyle = "#ff4f4f"; ctx.beginPath(); ctx.moveTo(px - 5, 0); ctx.lineTo(px + 5, 0); ctx.lineTo(px, 7); ctx.fill();
}
function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}

function hitClip(x, y, W) {
  const list = clips(), lanes = laneLayout(list);
  for (const c of list) {
    const l = lanes.get(c.id) || 0;
    const top = TL.laneTop + l * (TL.laneH + TL.laneGap);
    if (y < top || y > top + TL.laneH) continue;
    const x0 = tx(c.start, W), x1 = tx(c.end, W);
    if (x < x0 - 5 || x > x1 + 5) continue;
    if (Math.abs(x - x0) <= 6) return { c, part: "left" };
    if (Math.abs(x - x1) <= 6) return { c, part: "right" };
    if (x >= x0 && x <= x1) return { c, part: "body" };
  }
  return null;
}

function bindTimeline() {
  const cv = $("#timeline");
  const pos = e => { const r = cv.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top, W: r.width }; };
  cv.addEventListener("mousedown", e => {
    const { x, y, W } = pos(e);
    const hit = hitClip(x, y, W);
    if (hit) {
      S.sel = hit.c.id;
      S.drag = { ...hit, t0: xt(x, W), start: hit.c.start, end: hit.c.end, saved: false };
      if (hit.part === "body") seek(hit.c.start);
      renderPanels();
    } else {
      S.drag = { part: "seek" };
      seek(xt(x, W));
    }
  });
  window.addEventListener("mousemove", e => {
    const { x, y, W } = pos(e);
    if (!S.drag) {
      if (e.target !== cv) return;
      const hit = hitClip(x, y, W);
      cv.style.cursor = hit ? (hit.part === "body" ? "grab" : "ew-resize") : "text";
      return;
    }
    const t = clamp(xt(x, W), 0, srcDur());
    if (S.drag.part === "seek") { seek(t); return; }
    const d = S.drag, c = d.c;
    if (!d.saved) {
      // Salva no histórico o estado antes do arraste.
      const before = JSON.parse(snapshot());
      S.hist.push(JSON.stringify(before)); S.fut = []; d.saved = true;
      Object.assign(c, { start: d.start, end: d.end });
    }
    const dt = t - d.t0;
    if (d.part === "left") { c.start = +clamp(d.start + dt, 0, c.end - 0.2).toFixed(3); seek(c.start); }
    else if (d.part === "right") { c.end = +clamp(d.end + dt, c.start + 0.2, srcDur()).toFixed(3); seek(c.end); }
    else {
      const len = d.end - d.start;
      const ns = clamp(d.start + dt, 0, srcDur() - len);
      c.start = +ns.toFixed(3); c.end = +(ns + len).toFixed(3); seek(c.start);
    }
    renderClipList(); renderOutLen();
  });
  window.addEventListener("mouseup", () => {
    if (S.drag && S.drag.saved) changed();
    S.drag = null;
  });
  cv.addEventListener("dblclick", e => {
    const { x, y, W } = pos(e);
    if (hitClip(x, y, W)) return;
    addClipAt(xt(x, W));
  });
  cv.addEventListener("wheel", e => {
    e.preventDefault();
    if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
      S.tl.scroll = clamp(S.tl.scroll + (e.deltaX || e.deltaY) * 0.8, 0, 1000);
    } else {
      const { x, W } = pos(e);
      const tMouse = xt(x, W);
      S.tl.zoom = clamp(S.tl.zoom - e.deltaY * 0.08, 0, 100);
      // mantém o tempo sob o mouse no lugar
      const v = view();
      const start = tMouse - x / W * v.span;
      S.tl.scroll = v.dur - v.span > 0 ? clamp(start / (v.dur - v.span) * 1000, 0, 1000) : 0;
    }
    $("#tlZoom").value = S.tl.zoom; $("#tlScroll").value = S.tl.scroll;
  }, { passive: false });
  $("#tlZoom").oninput = e => { S.tl.zoom = +e.target.value; };
  $("#tlScroll").oninput = e => { S.tl.scroll = +e.target.value; };
}

function addClipAt(t) {
  checkpoint();
  const s = clamp(t - 2, 0, srcDur()), e = clamp(s + 5, 0, srcDur());
  const c = { id: uid(), start: +s.toFixed(3), end: +e.toFixed(3), speed: 1, zoom: 1, enabled: true, label: "Manual", score: 0, kind: "manual", group: uid() };
  const list = clips();
  // Insere na posição cronológica da saída.
  const idx = list.findIndex(x => x.start > c.start && x.kind !== "teaser");
  if (idx < 0) list.push(c); else list.splice(idx, 0, c);
  S.sel = c.id; changed();
}
function addClipAtPlayhead() { addClipAt(video().currentTime + 2); }
function splitAtPlayhead() {
  const t = video().currentTime, list = clips();
  const i = list.findIndex(c => (S.sel ? c.id === S.sel : true) && t > c.start + 0.1 && t < c.end - 0.1);
  if (i < 0) return toast("Posicione o cursor dentro de um clipe para dividir.", true);
  checkpoint();
  const c = list[i];
  const b = { ...c, id: uid(), start: +t.toFixed(3) };
  c.end = +t.toFixed(3);
  list.splice(i + 1, 0, b);
  S.sel = b.id; changed();
}

function onKey(e) {
  if (!P() || $("#editor").classList.contains("hidden")) return;
  if (e.target.closest("input,select,textarea")) return;
  const k = e.key.toLowerCase();
  if ((e.ctrlKey || e.metaKey) && k === "z") { e.preventDefault(); return e.shiftKey ? redo() : undo(); }
  if ((e.ctrlKey || e.metaKey) && k === "y") { e.preventDefault(); return redo(); }
  const list = clips(), c = list.find(x => x.id === S.sel);
  const t = video().currentTime;
  if (k === " ") { e.preventDefault(); togglePlay(); }
  else if (k === "s") splitAtPlayhead();
  else if (k === "a") addClipAtPlayhead();
  else if ((k === "delete" || k === "backspace") && c) { checkpoint(); list.splice(list.indexOf(c), 1); S.sel = null; changed(); }
  else if (k === "i" && c) { checkpoint(); c.start = +Math.min(t, c.end - 0.2).toFixed(3); changed(); }
  else if (k === "o" && c) { checkpoint(); c.end = +Math.max(t, c.start + 0.2).toFixed(3); changed(); }
  else if (k === "arrowleft") seek(t - (e.shiftKey ? 1 : 1 / 30));
  else if (k === "arrowright") seek(t + (e.shiftKey ? 1 : 1 / 30));
  else if (k === "j") seek(t - 5);
  else if (k === "l") seek(t + 5);
}

init().catch(e => toast(e.message, true));
