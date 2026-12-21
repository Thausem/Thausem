"use strict";
/* ------------------------------------------------ gravação original */
const TL = { ruler: 18, film: 30, wave: 18, curve: 30, lane: 22, gap: 3 };
const CLIP_COLORS = { teaser: "#a46cf5", slow: "#4aa3ff", fast: "#3dbf7a", base: "#e8a23a", full: "#7d8796", freeze: "#7fd3e6", media: "#e06c9f" };
function clipColor(c) {
  if (c.media) return CLIP_COLORS.media;
  if (c.freeze) return CLIP_COLORS.freeze;
  if (c.kind === "teaser") return CLIP_COLORS.teaser;
  if (+c.speed < 0.999) return CLIP_COLORS.slow;
  if (+c.speed > 1.001) return CLIP_COLORS.fast;
  if (c.kind === "full") return CLIP_COLORS.full;
  return CLIP_COLORS.base;
}

const tlCanvas = () => $(S.playMode === "edit" ? "#seqtl" : "#timeline");
function resizeTimeline() {
  const cv = tlCanvas();
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = cv.clientWidth, h = cv.clientHeight;
  if (!w || !h) return;
  const cw = Math.round(w * dpr), ch = Math.round(h * dpr);
  if (cv.width !== cw || cv.height !== ch) { cv.width = cw; cv.height = ch; }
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
  const cv = tlCanvas();
  if (!P() || P().status !== "ready" || !cv.width) return;
  if (S.playMode === "edit") drawSeqTl(cv); else drawSourceTl(cv);
  slidersFromView();
  drawPlayhead();
}
function drawSourceTl(cv) {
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
  const list = curClips().filter(isGame), lanes = laneLayout(list);
  const order = new Map(curClips().map((c, i) => [c.id, i + 1]));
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
    if (S.multi.has(c.id)) { ctx.strokeStyle = "#fff"; ctx.lineWidth = 2; roundRect(ctx, x0 + 1, y + 1, w - 2, h - 2, 4); ctx.stroke(); ctx.lineWidth = 1; }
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
  const cv = tlCanvas();
  if (!ready() || !S.tlCache || !cv.width) return;
  const ctx = cv.getContext("2d");
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.drawImage(S.tlCache, 0, 0);
  const dpr = cv.width / Math.max(1, cv.clientWidth), W = cv.clientWidth, H = cv.clientHeight, editing = S.playMode === "edit";
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  if (editing) drawSeqLive(ctx, W, H);
  const at = editing ? (S.free ? null : S.T) : curTime();
  if (at !== null) {
    const x = Math.round(editing ? sx(at, W) : tx(at, W)) + 0.5;
    if (x >= 0 && x <= W) {
      ctx.strokeStyle = editing ? "#ff4d4d" : "#f0c060";
      ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke();
      ctx.fillStyle = ctx.strokeStyle;
      ctx.beginPath(); ctx.moveTo(x - 6, 0); ctx.lineTo(x + 6, 0); ctx.lineTo(x + 6, 6); ctx.lineTo(x, 12); ctx.lineTo(x - 6, 6); ctx.fill();
    }
  }
  if (S.drag && S.drag.snapX != null) {
    ctx.strokeStyle = "#3ad1e8";
    ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(S.drag.snapX, 0); ctx.lineTo(S.drag.snapX, H); ctx.stroke();
    ctx.setLineDash([]);
  }
}

/* Zoom e rolagem valem para a linha do tempo que está aberta. */
function tlView() {
  if (S.playMode !== "edit") { const d = srcDur(); return { v: S.view, dur: d, min: Math.min(d, 5) }; }
  const total = Math.max(1, seqTotal()) * 1.02;
  // Quem está vendo o vídeo inteiro continua vendo tudo quando ele cresce ou encolhe.
  if (!(S.sv.span > 0) || S.sv.span > total) { S.sv.span = total; S.sv.whole = true; }
  else if (S.sv.whole && !S.drag) S.sv.span = total;
  if (!(S.drag && S.drag.kind === "trim")) S.sv.start = clamp(S.sv.start, 0, Math.max(0, total - S.sv.span));
  return { v: S.sv, dur: total, min: Math.min(total, 3) };
}
function setTlView(span, center = null, frac = 0.5) {
  const { v, dur, min } = tlView();
  const c = center === null ? v.start + v.span * frac : center;
  v.span = clamp(span, min, dur);
  v.whole = v.span >= dur - 0.01;
  v.start = clamp(c - v.span * frac, 0, Math.max(0, dur - v.span));
  drawTimeline();
}
function fitTimeline() { const { v, dur } = tlView(); v.span = dur; v.start = 0; v.whole = true; drawTimeline(); }
function followPlayhead() {
  const { v, dur } = tlView(), t = S.playMode === "edit" ? S.T : curTime();
  if (v.span >= dur - 0.01) return;
  if (t < v.start || t > v.start + v.span * 0.95) {
    v.start = clamp(t - v.span * 0.1, 0, dur - v.span);
    drawTimeline();
  }
}
function slidersFromView() {
  const { v, dur, min } = tlView();
  const z = dur > min ? Math.log(v.span / dur) / Math.log(min / dur) : 0;
  $("#tlZoom").value = Math.round(clamp(z, 0, 1) * 100);
  const sc = $("#tlScroll"), room = dur - v.span;
  sc.value = room > 0.01 ? Math.round(v.start / room * 1000) : 0;
  sc.classList.toggle("idle", room <= 0.01);
}
function bindTlView() {
  $("#tlZoom").addEventListener("input", () => {
    const { v, dur, min } = tlView(), z = +$("#tlZoom").value / 100;
    const t = S.playMode === "edit" ? S.T : curTime(), seen = t >= v.start && t <= v.start + v.span;
    setTlView(dur * Math.pow(min / Math.max(dur, 1e-3), z), seen ? t : null, seen ? (t - v.start) / v.span : 0.5);
  });
  $("#tlScroll").addEventListener("input", () => {
    const { v, dur } = tlView();
    v.start = Math.max(0, dur - v.span) * (+$("#tlScroll").value / 1000);
    drawTimeline();
  });
  $("#btnFit").addEventListener("click", fitTimeline);
  for (const id of ["#timeline", "#seqtl"]) {
    $(id).addEventListener("wheel", e => {
      if (!ready()) return;
      e.preventDefault();
      const cv = $(id), r = cv.getBoundingClientRect(), W = cv.clientWidth, { v, dur } = tlView();
      if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
        v.start = clamp(v.start + (e.deltaX || e.deltaY) / W * v.span, 0, Math.max(0, dur - v.span));
        drawTimeline();
      } else {
        const f = clamp((e.clientX - r.left) / W, 0, 1);
        setTlView(v.span * Math.exp(e.deltaY * 0.0015), v.start + f * v.span, f);
      }
    }, { passive: false });
  }
}

function hitClip(x, y) {
  const cv = $("#timeline"), W = cv.clientWidth, L = tlLayout();
  if (y < L.lanes) return null;
  const li = Math.floor((y - L.lanes) / (TL.lane + TL.gap));
  const list = curClips().filter(isGame), lanes = laneLayout(list);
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
  if (!S.snap) return { t, x: null };
  const thr = 8 / W * S.view.span;
  const cands = [0, srcDur(), S.playMode === "source" ? curTime() : 0, ...(P().markers || []), ...(P().kills || []).map(k => k.t)];
  for (const c of curClips()) if (c.id !== exclude && isGame(c)) cands.push(c.start, c.end);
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
      if (e.ctrlKey || e.metaKey || e.shiftKey) { select("clip", c.id, { add: true }); return; }
      if (S.sel !== c.id || S.multi.size > 1) select("clip", c.id);
      S.drag = { kind: hit.part, id: c.id, x0: x, start: c.start, end: c.end, fx: c.fx_t, snap: snapshot(), follow: anchorMarks(), moved: false };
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
    setMainTime(d.kind === "end" ? Math.max(c.start, edge - 0.04) : edge);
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
      d.follow();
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
    if (!hitClip(x, y)) addClipAt(t);
  });
}

/* ------------------------------------------------- linha do tempo da edição
 * De cima para baixo: régua, textos, imagens, clipes (com miniaturas, onda de
 * som e o selo de cada emenda), sons e música. */
const SQ = { pad: 10, ruler: 20, row: 20, gap: 3, head: 15, wave: 13 };
const sx = (t, W) => SQ.pad + (t - S.sv.start) / S.sv.span * (W - 2 * SQ.pad);
const xs = (x, W) => S.sv.start + (x - SQ.pad) / (W - 2 * SQ.pad) * S.sv.span;

function rowsOf(list, a, b, max) {
  const ends = [], out = new Map();
  for (const m of [...list].sort((p, q) => a(p) - a(q))) {
    let r = ends.findIndex(e => e <= a(m) + 1e-3);
    if (r < 0) r = ends.length < max ? ends.length : max - 1;
    ends[r] = Math.max(ends[r] || 0, b(m));
    out.set(m.id, r);
  }
  return { rows: Math.max(1, ends.length), of: out };
}
const markEnd = m => { const l = m.media ? libItem(m.media) : null; return m.t + (l ? l.duration : 0.01); };
function sqLayout(H) {
  const t = rowsOf(seqTexts(), m => m.start, m => m.end, 2), o = seqOverlays().length ? rowsOf(seqOverlays(), m => m.start, m => m.end, 2) : null;
  const f = rowsOf(seqSfx().filter(m => m.media), m => m.t, markEnd, 2), hasLib = seqSfx().some(m => m.media);
  const music = !!(P().music && P().music.file), st = SQ.row + SQ.gap;
  const above = SQ.ruler + 5 + (t.rows + (o ? o.rows : 0)) * st, below = ((hasLib ? f.rows : 0) + 1) * st + (music ? 17 : 0) + 4;
  const ch = clamp(H - above - below, 40, 132);
  let y = SQ.ruler + 5;
  const L = { texts: { y, ...t } };
  y += t.rows * st;
  if (o) { L.ov = { y, ...o }; y += o.rows * st; }
  L.clips = { y, h: ch };
  y += ch + SQ.gap + 1;
  L.sfx = { y };
  y += st;
  if (hasLib) { L.lib = { y, ...f }; y += f.rows * st; }
  if (music) L.music = { y, h: 14 };
  return L;
}

function drawSeqTl(cv) {
  const dpr = cv.width / Math.max(1, cv.clientWidth), W = cv.clientWidth, H = cv.clientHeight;
  if (!S.tlCache) S.tlCache = newCanvas();
  const ctx = sized(S.tlCache, cv.width, cv.height);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.globalAlpha = 1;
  ctx.fillStyle = "#14171c";
  ctx.fillRect(0, 0, W, H);
  tlView();
  const items = seqItems(), total = seqTotal(items), L = sqLayout(H), pps = (W - 2 * SQ.pad) / S.sv.span;
  const clipText = (txt, x, y, w, h, font, color) => {
    ctx.save(); ctx.beginPath(); ctx.rect(x, y, w, h); ctx.clip();
    ctx.font = font; ctx.fillStyle = color; ctx.textBaseline = "middle"; ctx.fillText(txt, x, y + h / 2 + 0.5); ctx.restore();
  };
  ctx.textAlign = "left";
  // Régua
  const step = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900].find(s => s * pps >= 64) || 1800;
  ctx.fillStyle = "#1b1f26"; ctx.fillRect(0, 0, W, SQ.ruler);
  ctx.strokeStyle = "#3a404c"; ctx.fillStyle = "#8b92a0"; ctx.font = "10px system-ui, sans-serif"; ctx.textBaseline = "alphabetic";
  ctx.beginPath();
  for (let t = Math.floor(S.sv.start / step) * step; t <= S.sv.start + S.sv.span; t += step) {
    const x = Math.round(sx(t, W)) + 0.5;
    ctx.moveTo(x, SQ.ruler - 7); ctx.lineTo(x, SQ.ruler);
    ctx.fillText(fmt(t, step < 1 ? 1 : 0), x + 3, 12);
  }
  ctx.stroke();
  // Fundo das faixas
  const lane = (y, h, label, empty) => {
    ctx.fillStyle = "#181c22"; ctx.fillRect(0, y, W, h);
    if (empty) { ctx.fillStyle = "#4d5461"; ctx.font = "10px system-ui, sans-serif"; ctx.textBaseline = "middle"; ctx.fillText(label, SQ.pad, y + h / 2 + 0.5); }
  };
  for (let r = 0; r < L.texts.rows; r++) lane(L.texts.y + r * (SQ.row + SQ.gap), SQ.row, "Textos (T)", !seqTexts().length);
  if (L.ov) for (let r = 0; r < L.ov.rows; r++) lane(L.ov.y + r * (SQ.row + SQ.gap), SQ.row, "", false);
  lane(L.sfx.y, SQ.row, "Efeitos sonoros", !seqSfx().some(m => !m.media));
  if (L.lib) for (let r = 0; r < L.lib.rows; r++) lane(L.lib.y + r * (SQ.row + SQ.gap), SQ.row, "", false);
  const bar = (x0, x1, y, h, color, on, label, icon) => {
    if (x1 < 0 || x0 > W) return;
    const w = Math.max(3, x1 - x0);
    ctx.fillStyle = color; roundRect(ctx, x0, y, w, h, 4); ctx.fill();
    if (on) { ctx.strokeStyle = "#fff"; ctx.lineWidth = 2; roundRect(ctx, x0 + 1, y + 1, w - 2, h - 2, 3); ctx.stroke(); ctx.lineWidth = 1; }
    if (w > 20) clipText(`${icon} ${label}`, Math.max(x0, 0) + 6, y, x1 - Math.max(x0, 0) - 10, h, "600 11px system-ui, sans-serif", "#fff");
  };
  for (const t of seqTexts()) bar(sx(t.start, W), sx(Math.min(t.end, total), W), L.texts.y + (L.texts.of.get(t.id) || 0) * (SQ.row + SQ.gap), SQ.row,
    "#7a5cc7", S.selKind === "text" && t.id === S.selText, textLines(t.text).join(" ") || "(vazio)", "T");
  if (L.ov) for (const o of seqOverlays()) bar(sx(o.start, W), sx(Math.min(o.end, total), W), L.ov.y + (L.ov.of.get(o.id) || 0) * (SQ.row + SQ.gap), SQ.row,
    "#b0527a", S.selKind === "overlay" && o.id === S.selOv, (libItem(o.media) || {}).name || "Imagem", "▣");
  if (L.lib) for (const m of seqSfx()) if (m.media) bar(sx(m.t, W), sx(Math.min(markEnd(m), total), W), L.lib.y + (L.lib.of.get(m.id) || 0) * (SQ.row + SQ.gap), SQ.row,
    m.voice ? "#2f8f83" : "#a8741f", S.selKind === "sfx" && m.id === S.selSfx, markLabel(m), m.voice ? "●" : "♪");
  for (const m of seqSfx()) {
    if (m.media) continue;
    const x = sx(m.t, W), y = L.sfx.y + SQ.row / 2, on = S.selKind === "sfx" && m.id === S.selSfx;
    if (x < -40 || x > W + 10) continue;
    ctx.fillStyle = on ? "#fff" : "#e8a23a";
    ctx.beginPath(); ctx.moveTo(x, y - 7); ctx.lineTo(x + 6, y); ctx.lineTo(x, y + 7); ctx.lineTo(x - 6, y); ctx.fill();
    if (pps > 25) clipText(sfxLabel(m.name), x + 9, L.sfx.y, 80, SQ.row, "10px system-ui, sans-serif", on ? "#fff" : "#c9a061");
  }
  if (L.music) {
    ctx.fillStyle = "#24513a"; ctx.fillRect(sx(0, W), L.music.y, Math.max(2, sx(total, W) - sx(0, W)), L.music.h);
    clipText(`♫ ${P().music.name || "Música"}`, Math.max(SQ.pad, sx(0, W)) + 5, L.music.y, 260, L.music.h, "10px system-ui, sans-serif", "#b9e6cc");
  }
  // Clipes
  const { y, h } = L.clips, th = h - SQ.head - SQ.wave;
  if (!items.length) { ctx.fillStyle = "#5d6470"; ctx.font = "12px system-ui, sans-serif"; ctx.textBaseline = "middle"; ctx.fillText("Sem clipes. Abra “Gravação inteira” e dê dois cliques onde quer um clipe.", SQ.pad, y + h / 2); }
  const waveIdx = (((P().audio || {}).tracks || []).find(t => t.role === "game") || {}).index ?? +Object.keys(S.waves)[0];
  const wave = S.waves[waveIdx] || S.waves[Object.keys(S.waves)[0]];
  items.forEach((it, i) => {
    const x0 = sx(it.o0, W), x1 = sx(it.o1, W);
    if (x1 < -2 || x0 > W + 2) return;
    const c = it.clip, w = Math.max(1.5, x1 - x0 - 1), col = clipColor(c), on = S.multi.has(c.id) && S.selKind === "clip";
    ctx.save();
    roundRect(ctx, x0 + 0.5, y, w, h, 5);
    ctx.clip();
    ctx.fillStyle = "#23272f"; ctx.fillRect(x0, y, w + 1, h);
    const srcAt = x => { const T = xs(x, W), p = it.pieces.find(q => T < q.o1) || it.pieces[it.pieces.length - 1]; return clamp(p.start + (T - p.o0) * p.speed, p.start, p.end); };
    const vx0 = Math.max(x0, 0), vx1 = Math.min(x1, W);
    if (w > 14 && th > 12) {                                     // miniaturas
      const m = clipMedia(c), im = m ? (m.kind === "image" ? libImage(m.id) : m.thumb ? libThumb(m.id) : null) : null;
      const tw = th * 16 / 9;
      if (im) {
        const iw = th * im.naturalWidth / im.naturalHeight;
        for (let x = x0; x < vx1; x += iw) if (x + iw > 0) ctx.drawImage(im, x, y + SQ.head, iw, th);
      } else if (!m && S.film) {
        const fm = S.film;
        for (let x = x0; x < vx1; x += tw) {
          if (x + tw < 0) continue;
          const k = clamp(Math.floor((c.freeze ? c.start : srcAt(Math.max(x, x0 + 0.01))) / fm.interval), 0, fm.count - 1);
          ctx.drawImage(fm.img, (k % fm.cols) * fm.w, Math.floor(k / fm.cols) * fm.h, fm.w, fm.h, x, y + SQ.head, tw, th);
        }
      }
    }
    if (wave && !c.media && !c.freeze && !c.mute && w > 6) {      // som
      ctx.fillStyle = "#6f9fd0";
      const base = y + h, g = clamp(num(c.volume, 1), 0, 1.5);
      for (let x = Math.floor(vx0); x < vx1; x += 2) {
        const a = Math.floor(srcAt(x) * 50), b = Math.max(a + 1, Math.floor(srcAt(x + 2) * 50));
        let mx = 0;
        for (let q = a; q < b && q < wave.length; q++) if (wave[q] > mx) mx = wave[q];
        const v = Math.min(SQ.wave, mx / 255 * SQ.wave * g);
        if (v > 0.5) ctx.fillRect(x, base - v, 1.5, v);
      }
    }
    ctx.fillStyle = col; ctx.fillRect(x0, y, w + 1, SQ.head);
    if (w > 16) {
      const tags = [c.freeze ? "❄" : "", !c.freeze && +c.speed !== 1 ? `${+(+c.speed).toFixed(2)}x` : "", +c.zoom > 1.001 ? "zoom" : "", c.mute ? "mudo" : ""].filter(Boolean).join(" · ");
      const lab = w > 58 ? `${i + 1}  ${c.label || (c.media ? "Mídia" : "Clipe")}${tags && w > 110 ? ` · ${tags}` : ""}` : String(i + 1);
      clipText(lab, vx0 + 6, y, Math.max(0, vx1 - vx0 - 8), SQ.head, "600 10.5px system-ui, sans-serif", "#15110a");
    }
    ctx.restore();
    if (on) { ctx.strokeStyle = "#fff"; ctx.lineWidth = 2; roundRect(ctx, x0 + 1.5, y + 1, Math.max(1, w - 2), h - 2, 5); ctx.stroke(); ctx.lineWidth = 1; }
  });
  // Emendas
  for (const j of joinSpots(W, H)) {
    const it = j.it;
    if (it.tin && it.tin.d) {
      ctx.fillStyle = "rgba(74,163,255,0.28)";
      const x0 = sx(it.o0, W), x1 = sx(it.o0 + it.tin.d, W);
      ctx.beginPath(); ctx.moveTo(x0, y + h); ctx.lineTo(x0, y + SQ.head); ctx.lineTo(x1, y + SQ.head); ctx.fill();
    }
    if (!j.show) continue;
    const has = !!it.tin;
    ctx.fillStyle = has ? "#4aa3ff" : "#2c313b";
    ctx.strokeStyle = has ? "#cfe5ff" : "#6b7280";
    roundRect(ctx, j.x - 8, j.y - 8, 16, 16, 4); ctx.fill(); ctx.stroke();
    ctx.fillStyle = has ? "#06203c" : "#aab1bd";
    if (has) { ctx.beginPath(); ctx.moveTo(j.x - 5, j.y - 4); ctx.lineTo(j.x, j.y); ctx.lineTo(j.x - 5, j.y + 4); ctx.moveTo(j.x + 5, j.y - 4); ctx.lineTo(j.x, j.y); ctx.lineTo(j.x + 5, j.y + 4); ctx.fill(); }
    else { ctx.fillRect(j.x - 0.75, j.y - 4, 1.5, 8); ctx.fillRect(j.x - 4, j.y - 0.75, 8, 1.5); }
  }
  // Abates (onde estão na edição)
  ctx.fillStyle = "#ff5050";
  if (P().kills) for (const it of items) {
    if (it.clip.media || it.still) continue;
    for (const k of P().kills) {
      if (k.t < it.clip.start || k.t > it.clip.end || (P().mode === "cs2" && !k.own && P().kills.some(q => q.own))) continue;
      const x = sx(it.o0 + srcToOutInClip(it.clip, k.t), W);
      ctx.beginPath(); ctx.moveTo(x - 4, SQ.ruler); ctx.lineTo(x + 4, SQ.ruler); ctx.lineTo(x, SQ.ruler + 5); ctx.fill();
    }
  }
}
/* Selo de cada corte: aparece quando há espaço ou transição. */
function joinSpots(W, H) {
  const { y, h } = sqLayout(H).clips, items = seqItems(), out = [];
  let last = -99;
  items.forEach((it, i) => {
    if (!i || flows(items[i - 1], it)) return;
    const x = sx(it.o0, W), room = Math.min(sx(items[i - 1].o1, W) - sx(items[i - 1].o0, W), sx(it.o1, W) - x);
    const show = x - last > 18 && (it.tin ? room > 12 : room > 26);
    if (show) last = x;
    out.push({ it, i, x, y: y + SQ.head + (h - SQ.head) / 2, show });
  });
  return out;
}
/* O que muda durante um arraste (por cima do desenho guardado). */
function drawSeqLive(ctx, W, H) {
  const d = S.drag;
  if (!d) return;
  const L = sqLayout(H), { y, h } = L.clips;
  if (d.kind === "order" && d.moved) {
    ctx.fillStyle = "#4aa3ff"; ctx.fillRect(d.dropX - 1.5, y - 4, 3, h + 8);
    ctx.globalAlpha = 0.75; ctx.fillStyle = "#e6e8ec"; roundRect(ctx, d.x - 34, y + 6, 68, 22, 5); ctx.fill();
    ctx.globalAlpha = 1; ctx.fillStyle = "#15110a"; ctx.font = "600 11px system-ui, sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(S.multi.size > 1 ? `${S.multi.size} clipes` : "Mover", d.x, y + 17.5); ctx.textAlign = "left";
  }
  if (d.tip) {
    ctx.font = "600 11px system-ui, sans-serif";
    const w = ctx.measureText(d.tip).width + 14, x = clamp(d.x - w / 2, 2, W - w - 2);
    ctx.fillStyle = "#e6e8ec"; roundRect(ctx, x, y - 24, w, 20, 5); ctx.fill();
    ctx.fillStyle = "#15110a"; ctx.textBaseline = "middle"; ctx.fillText(d.tip, x + 7, y - 13.5);
  }
}

function hitSeq(x, y) {
  const cv = $("#seqtl"), W = cv.clientWidth, H = cv.clientHeight, L = sqLayout(H), st = SQ.row + SQ.gap;
  if (y < SQ.ruler) return { kind: "ruler" };
  const j = joinSpots(W, H).find(k => k.show && Math.abs(k.x - x) <= 9 && Math.abs(k.y - y) <= 9);
  if (j) return { kind: "join", it: j.it };
  const span = (list, lane, a, b, kind) => {
    if (!lane || y < lane.y || y >= lane.y + lane.rows * st) return null;
    const r = Math.floor((y - lane.y) / st);
    for (const m of [...list].reverse()) {
      if ((lane.of.get(m.id) || 0) !== r) continue;
      const x0 = sx(a(m), W), x1 = Math.max(x0 + 3, sx(b(m), W));
      if (x >= x0 - 4 && x <= x1 + 4) {
        const part = kind === "sfx" ? "move" : x1 - x0 > 16 && x - x0 < 7 ? "start" : x1 - x < 7 ? "end" : "move";
        return { kind, m, part };
      }
    }
    return null;
  };
  const hit = span(seqTexts(), L.texts, m => m.start, m => m.end, "text") || span(seqOverlays(), L.ov, m => m.start, m => m.end, "overlay") ||
    span(seqSfx().filter(m => m.media), L.lib, m => m.t, markEnd, "sfx");
  if (hit) return hit;
  if (y >= L.sfx.y && y < L.sfx.y + SQ.row) {
    let best = null;
    for (const m of seqSfx()) { if (m.media) continue; const d = Math.abs(sx(m.t, W) - x); if (d <= 9 && (!best || d < best.d)) best = { kind: "sfx", m, part: "move", d }; }
    if (best) return best;
  }
  if (y >= L.clips.y && y <= L.clips.y + L.clips.h) {
    const items = seqItems(), i = items.findIndex(k => x >= sx(k.o0, W) && x < sx(k.o1, W));
    if (i >= 0) {
      const it = items[i], x0 = sx(it.o0, W), x1 = sx(it.o1, W), e = Math.min(8, (x1 - x0) / 4);
      return { kind: "clip", it, i, part: x - x0 < e ? "start" : x1 - x < e ? "end" : "move" };
    }
  }
  return null;
}

function bindSeqTl() {
  const cv = $("#seqtl");
  const pos = e => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const snapOut = (t, W, skip) => {
    if (!S.snap) return t;
    const thr = 7 / (W - 2 * SQ.pad) * S.sv.span, total = seqTotal();
    let best = t, bd = thr;
    for (const c of [0, total, ...(skip === "T" ? [] : [S.drag.T0]), ...seqItems().map(k => k.o0)]) { const d = Math.abs(c - t); if (d < bd) { bd = d; best = c; } }
    return best;
  };
  cv.addEventListener("pointerdown", e => {
    if (!ready() || e.button !== 0) return;
    hideMenu();
    const [x, y] = pos(e), W = cv.clientWidth, hit = hitSeq(x, y);
    cv.setPointerCapture(e.pointerId);
    pause();
    const base = { x0: x, x, T0: S.T, snap: snapshot(), moved: false };
    if (hit && hit.kind === "join") {
      // Clique: escolhe a transição. Arrastar: muda o ponto do corte sem mudar a duração.
      const its = seqItems(), k = its.indexOf(hit.it), a = its[k - 1], b = hit.it;
      const rolls = it => it && !it.image && !it.still;
      S.drag = { ...base, kind: "roll", it: b, can: rolls(a) && rolls(b), follow: anchorMarks() };
      if (S.drag.can) Object.assign(S.drag, { a: a.clip, b: b.clip, a0: a.clip.end, b0: b.clip.start,
        sa: a.pieces[a.pieces.length - 1].speed, sb: b.pieces[0].speed });
    } else if (hit && hit.kind === "clip") {
      const c = hit.it.clip;
      if (e.ctrlKey || e.metaKey || e.shiftKey) { select("clip", c.id, { add: !e.shiftKey, range: e.shiftKey }); return; }
      const inMulti = S.multi.has(c.id) && S.multi.size > 1;
      if (!inMulti) select("clip", c.id);
      if (hit.part === "move") S.drag = { ...base, kind: "order", id: c.id, inMulti };
      else S.drag = { ...base, kind: "trim", side: hit.part, id: c.id, o0: hit.it.o0, len: hit.it.o1 - hit.it.o0, start: c.start, end: c.end,
        hold: freezeHold(c), v0: S.sv.start, speed: hit.it.pieces[0].speed, follow: anchorMarks() };
    } else if (hit && hit.m) {
      const m = hit.m;
      select(hit.kind, m.id);
      S.drag = { ...base, kind: "mark", what: hit.kind, part: hit.part, id: m.id, t: m.t, start: m.start, end: m.end };
    } else {
      if (!hit) clearSelection();
      S.drag = { ...base, kind: "scrub" };
      seekOut(xs(x, W));
    }
  });
  cv.addEventListener("pointermove", e => {
    const [x, y] = pos(e), W = cv.clientWidth, d = S.drag;
    if (!d) {
      const hit = ready() ? hitSeq(x, y) : null;
      cv.style.cursor = !hit || hit.kind === "ruler" ? "default" : hit.kind === "join" ? "col-resize" : hit.part === "move" ? "grab" : "ew-resize";
      cv.title = hit && hit.kind === "join" ? (hit.it.tin ? `${TR_LABEL[hit.it.tin.kind]} · ${hit.it.tin.d.toFixed(2)} s — clique para trocar, arraste para mudar o ponto do corte` : "Corte seco — clique para pôr uma transição, arraste para mudar o ponto do corte") : "";
      return;
    }
    d.x = x;
    if (d.kind === "scrub") { seekOut(xs(x, W)); return; }
    if (!d.moved && Math.abs(x - d.x0) < 4) return;
    d.moved = true;
    const dt = (x - d.x0) / (W - 2 * SQ.pad) * S.sv.span;
    if (d.kind === "order") {
      const edge = 30, { v, dur } = tlView();                      // rola sozinho perto das bordas
      if (x < edge || x > W - edge) { v.start = clamp(v.start + (x < edge ? -1 : 1) * v.span * 0.02, 0, Math.max(0, dur - v.span)); drawTimeline(); }
      const items = seqItems(), T = xs(x, W);
      let i = items.findIndex(k => T < (k.o0 + k.o1) / 2);
      if (i < 0) i = items.length;
      d.to = i;
      d.dropX = i < items.length ? sx(items[i].o0, W) : sx(seqTotal(), W);
      cv.style.cursor = "grabbing";
      drawPlayhead();
    } else if (d.kind === "trim") trimDrag(d, dt, W);
    else if (d.kind === "roll") {
      if (!d.can) return;
      const lo = Math.max((d.a.start + 0.15 * d.sa - d.a0) / d.sa, -d.b0 / d.sb);
      const hi = Math.min((clipLimit(d.a) - d.a0) / d.sa, (d.b.end - 0.15 * d.sb - d.b0) / d.sb);
      const k = clamp(dt, Math.min(0, lo), Math.max(0, hi));
      d.a.end = +(d.a0 + k * d.sa).toFixed(3);
      d.b.start = +(d.b0 + k * d.sb).toFixed(3);
      S.seqCache = null;
      const it = seqItems().find(q => q.clip === d.b);
      d.tip = `Corte ${k >= 0 ? "+" : "−"}${Math.abs(k).toFixed(2)} s`;
      if (it) seekOut(Math.max(0, it.o0 - 0.04));
      drawTimeline();
    }
    else {
      const list = { text: seqTexts(), overlay: seqOverlays(), sfx: seqSfx() }[d.what], m = list.find(k => k.id === d.id), total = seqTotal();
      if (!m) return;
      if (d.what === "sfx") { m.t = +clamp(snapOut(d.t + dt, W), 0, total).toFixed(2); d.tip = fmt(m.t, 2); }
      else {
        const len = d.end - d.start;
        if (d.part === "move") { const s = clamp(snapOut(d.start + dt, W), 0, Math.max(0, total - len)); m.start = +s.toFixed(2); m.end = +(s + len).toFixed(2); d.tip = fmt(m.start, 2); }
        else if (d.part === "start") { m.start = +clamp(snapOut(d.start + dt, W), 0, m.end - 0.2).toFixed(2); d.tip = `${(m.end - m.start).toFixed(1)} s`; }
        else { m.end = +clamp(snapOut(d.end + dt, W), m.start + 0.2, total).toFixed(2); d.tip = `${(m.end - m.start).toFixed(1)} s`; }
        seekOut(d.part === "end" ? Math.max(m.start, m.end - 0.05) : m.start + (d.part === "move" ? Math.min(0.3, len / 2) : 0));
      }
      drawTimeline();
    }
  });
  const trimDrag = (d, dt, W) => {
    const c = curClips().find(k => k.id === d.id);
    if (!c) return;
    const left = d.side === "start", sg = left ? -1 : 1;
    if (c.freeze) c.hold = +clamp(d.hold + sg * dt, 0.1, 10).toFixed(2);
    else if (isImageClip(c)) c.end = +clamp(d.end + sg * dt, 0.2, IMAGE_MAX).toFixed(2);
    else {
      const sp = Math.max(0.1, +c.speed || 1), lim = clipLimit(c), min = 0.15 * sp;
      let t = left ? clamp(d.start + dt * sp, 0, d.end - min) : clamp(d.end + dt * sp, d.start + min, lim);
      if (S.snap && isGame(c)) {
        const thr = 7 / (W - 2 * SQ.pad) * S.sv.span * sp;
        for (const k of [...(P().kills || []).map(q => q.t), ...(P().markers || [])]) if (Math.abs(k - t) < thr) t = clamp(k, left ? 0 : d.start + min, left ? d.end - min : lim);
      }
      if (left) c.start = +t.toFixed(3); else c.end = +t.toFixed(3);
    }
    S.seqCache = null;
    const it = seqItems().find(k => k.clip === c);
    if (!it) return;
    const len = it.o1 - it.o0;
    if (left) S.sv.start = d.v0 + (len - d.len);                    // a borda acompanha o mouse; o resto fica parado
    d.tip = `${len.toFixed(1)} s (${len >= d.len ? "+" : "−"}${Math.abs(len - d.len).toFixed(1)})`;
    seekOut(left ? it.o0 : Math.max(it.o0, it.o1 - 0.04));
    drawTimeline();
    updateOutLen();
  };
  const end = e => {
    const d = S.drag;
    S.drag = null;
    if (!d) return;
    try { cv.releasePointerCapture(e.pointerId); } catch { /* já liberado */ }
    cv.style.cursor = "default";
    if (d.kind === "order") {
      if (!d.moved) { if (d.inMulti) select("clip", d.id); seekOut(xs(d.x0, cv.clientWidth)); }
      else {
        const items = seqItems(), list = curClips(), to = d.to < items.length ? list.indexOf(items[d.to].clip) : list.length;
        moveClipsTo(new Set(S.multi), to);
        const it = seqItems().find(k => k.clip.id === d.id);
        if (it) seekOut(it.o0);
      }
    } else if (d.kind === "roll") {
      if (d.moved && d.can) {
        for (const c of [d.a, d.b]) if (c.fx_t != null) c.fx_t = clamp(c.fx_t, c.start, c.end);
        d.follow();
        pushHist(d.snap);
        changed();
      } else {
        select("clip", d.it.clip.id);
        switchTab("trans");
        seekOut(d.it.o0 + (d.it.tin ? d.it.tin.d / 2 : 0));
      }
    } else if (d.kind === "trim") {
      if (d.moved) {
        const c = curClips().find(k => k.id === d.id);
        if (c && c.fx_t != null) c.fx_t = clamp(c.fx_t, c.start, c.end);
        d.follow();
        pushHist(d.snap);
        changed();
      } else seekOut(d.side === "start" ? d.o0 : d.o0 + d.len - 0.05);
    } else if (d.kind === "mark") {
      if (d.moved) { pushHist(d.snap); seqSfx().sort((a, b) => a.t - b.t); changed(); }
      else {
        const m = { text: seqTexts(), overlay: seqOverlays(), sfx: seqSfx() }[d.what].find(k => k.id === d.id);
        if (m) seekOut(m.t !== undefined ? m.t : m.start + Math.min(0.4, (m.end - m.start) / 2));
      }
    }
    drawTimeline();
  };
  cv.addEventListener("pointerup", end);
  cv.addEventListener("pointercancel", end);
  cv.addEventListener("contextmenu", e => {
    if (!ready()) return;
    e.preventDefault();
    const [x, y] = pos(e), hit = hitSeq(x, y);
    if (hit && hit.kind === "join") { select("clip", hit.it.clip.id); return joinMenu(e, hit.it); }
    if (hit && hit.kind === "clip") {
      if (!S.multi.has(hit.it.clip.id)) select("clip", hit.it.clip.id);
      if (!(S.T >= hit.it.o0 && S.T < hit.it.o1)) seekOut(xs(x, cv.clientWidth));
      return clipMenu(e);
    }
    if (hit && hit.m) { select(hit.kind, hit.m.id); return openMenu(e.clientX, e.clientY, [["Apagar", delSelected, "Del"]]); }
    openMenu(e.clientX, e.clientY, [["Colar clipe aqui", pasteClips, "Ctrl+V"], ["Texto no cursor", () => addText("title"), "T"], ["Selecionar todos os clipes", selectAll, "Ctrl+A"], null, ["Ver o vídeo inteiro", fitTimeline, "Shift+Z"]]);
  });
}
function selectAll() { const l = curClips(); if (!l.length) return; S.selKind = "clip"; S.sel = S.sel || l[0].id; S.multi = new Set(l.map(c => c.id)); renderInspector(); markRows(); drawTimeline(); }
function clipMenu(e) {
  const n = S.multi.size, c = selClip();
  openMenu(e.clientX, e.clientY, [
    ["Dividir no cursor", splitAtCursor, "S"], ["Cortar o início até o cursor", () => trimToCursor("start"), "Q"], ["Cortar o fim depois do cursor", () => trimToCursor("end"), "W"], null,
    ["Copiar", () => copyClips(), "Ctrl+C"], ["Recortar", () => copyClips(true), "Ctrl+X"], ["Colar depois", pasteClips, "Ctrl+V"], ["Duplicar", () => dupClips(new Set(S.multi))], null,
    ["Copiar efeitos", copyFx, "Ctrl+Shift+C"], ["Colar efeitos", pasteFx, "Ctrl+Shift+V"], null,
    ...(n === 1 && c && !c.freeze && !isImageClip(c) ? [["Impacto no lance", () => impactClip(c.id)], ["Replay do lance", replayAtCursor, "R"]] : []),
    ["Transição de entrada…", () => switchTab("trans")],
    ...(S.seq === "main" && n === 1 && c && !c.media ? [["Criar corte vertical", newShortFromClip]] : []), null,
    [n > 1 ? `Apagar ${n} clipes` : "Apagar", delSelected, "Del"]]);
}
function joinMenu(e, it) {
  const cur = it.clip.transition || "cut";
  openMenu(e.clientX, e.clientY, [...["cut", "dissolve", "black", "flash", "zoom", "whip"].map(k => [`${k === cur ? "✓ " : ""}${TR_LABEL[k]}`, () => pickTransition(k)]), null,
    ["Ver todas as transições…", () => switchTab("trans")], ["Tocar esta emenda", () => playJoin(it)]]);
}
