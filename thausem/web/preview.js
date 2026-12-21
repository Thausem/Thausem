"use strict";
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
const newCanvas = () => document.createElement("canvas");
const blurCanvas = newCanvas(), maskCanvas = newCanvas(), miniCanvas = newCanvas();
const xfA = newCanvas(), xfB = newCanvas(), xfM = newCanvas();     // transições: quem sai, quem entra, máscara
const fw = v => v.videoWidth || v.naturalWidth || v.width || 0;     // <video>, <img> ou <canvas>
const fh = v => v.videoHeight || v.naturalHeight || v.height || 0;
function sized(cv, w, h) { if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; } return cv.getContext("2d"); }

/* Imagens da biblioteca (na sequência ou por cima do vídeo). */
function libImage(id) {
  if (!id) return null;
  let im = S.imgs[id];
  if (!im) {
    im = S.imgs[id] = new Image();
    im.onload = () => { requestDraw(); drawPlayhead(); };
    im.src = mediaUrl(id);
  }
  return im.complete && im.naturalWidth ? im : null;
}
function loadLibraryImages() {
  for (const m of P().library || []) {
    if (m.kind === "image") libImage(m.id);
    else if (m.thumb) libThumb(m.id);
  }
}
function libThumb(id) {
  const k = `t:${id}`;
  if (!S.imgs[k]) {
    const im = S.imgs[k] = new Image();
    im.onload = () => drawPlayhead();
    im.src = `${mediaUrl(id)}?thumb=1`;
  }
  return S.imgs[k].complete && S.imgs[k].naturalWidth ? S.imgs[k] : null;
}

function mainCanvas() {
  const src = P().source || {}, ex = exportCfg();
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
  const vw = fw(v), vh = fh(v), k = Math.max(w / vw, h / vh) * 1.12;
  o.filter = CAN_FILTER ? `blur(${(w * 0.037).toFixed(2)}px) brightness(0.88) saturate(1.15)` : "none";
  o.drawImage(v, (w - vw * k) / 2, (h - vh * k) / 2, vw * k, vh * k);
  o.filter = "none";
  ctx.drawImage(blurCanvas, 0, 0, W, H);
}

function drawMainFrame(ctx, v, W, H, mode) {
  const vw = fw(v), vh = fh(v);
  if (mode === "scale" || mode === "stretch") { ctx.drawImage(v, 0, 0, W, H); return; }
  if (mode === "fill") { const k = Math.max(W / vw, H / vh); ctx.drawImage(v, (W - vw * k) / 2, (H - vh * k) / 2, vw * k, vh * k); return; }
  if (mode === "fitblur") drawBlurBg(ctx, v, W, H);
  const k = Math.min(W / vw, H / vh);
  ctx.drawImage(v, (W - vw * k) / 2, (H - vh * k) / 2, vw * k, vh * k);
}

/* Onde a imagem inteira da gravação cai na tela: usado para desenhar e arrastar máscaras. */
function sourceRect(W, H, sh) {
  const vw = +P().source.width || 1920, vh = +P().source.height || 1080;
  if (!sh) {
    const mode = mainCanvas().mode;
    if (mode === "scale" || mode === "stretch") return { x: 0, y: 0, w: W, h: H };
    const k = mode === "fill" ? Math.max(W / vw, H / vh) : Math.min(W / vw, H / vh);
    return { x: (W - vw * k) / 2, y: (H - vh * k) / 2, w: vw * k, h: vh * k };
  }
  const geo = verticalGeo(sh, W, H, vw, vh);
  if (geo.layout === "blur") {
    const w = W * geo.cz, h = w * vh / vw;
    return { x: -(w - Math.min(w, W)) * geo.cx, y: (H - h) / 2, w, h };
  }
  const top = geo.layout === "split" ? geo.topH : 0, b = cropBox(vw, vh, W / (H - top), geo.cx, geo.cz), k = W / b.w;
  return { x: -b.x * k, y: top - b.y * k, w: vw * k, h: vh * k };
}

/* Áreas escondidas, aplicadas na imagem da gravação antes do enquadramento (como no render). */
function maskedFrame(v, srcT) {
  const list = (P().masks || []).filter(m => m.enabled !== false && (m.start == null || (srcT >= m.start && srcT <= m.end)));
  if (!list.length || !fw(v)) return v;
  const k = Math.min(1, 1280 / fw(v)), w = Math.round(fw(v) * k), h = Math.round(fh(v) * k), o = sized(maskCanvas, w, h);
  o.filter = "none";
  o.drawImage(v, 0, 0, w, h);
  for (const m of list) {
    const x = Math.round(m.x * w), y = Math.round(m.y * h), mw = Math.max(2, Math.round(m.w * w)), mh = Math.max(2, Math.round(m.h * h));
    if (m.kind === "black") { o.fillStyle = "#000"; o.fillRect(x, y, mw, mh); continue; }
    const pixel = m.kind === "pixel" || !CAN_FILTER;
    const n = pixel ? Math.max(4, Math.min(mw, mh) / 7) : 1;
    const c = sized(miniCanvas, Math.max(2, Math.round(mw / n)), Math.max(2, Math.round(mh / n)));
    c.imageSmoothingEnabled = true;
    c.drawImage(v, x / k, y / k, mw / k, mh / k, 0, 0, miniCanvas.width, miniCanvas.height);
    o.save();
    o.beginPath(); o.rect(x, y, mw, mh); o.clip();
    if (pixel) o.imageSmoothingEnabled = false;
    else o.filter = `blur(${Math.max(4, Math.min(mw, mh) * 0.16).toFixed(1)}px)`;
    o.drawImage(miniCanvas, x, y, mw, mh);
    o.restore();
  }
  return maskCanvas;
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
  const vw = fw(v), vh = fh(v);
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
  const rr = regionRect(r, fw(v), fh(v));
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
    if ((ownOnly && !k.own) || it.clip.media) continue;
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

/* Ajuste de cor só deste clipe (aproximado; o render usa o filtro eq). */
function lookFilter(c) {
  const b = num(c.bright), k = num(c.contrast, 1), t = num(c.sat, 1);
  if (Math.abs(b) < 1e-3 && Math.abs(k - 1) < 1e-3 && Math.abs(t - 1) < 1e-3) return "";
  return ` brightness(${Math.max(0, 1 + 2 * b).toFixed(3)}) contrast(${k.toFixed(3)}) saturate(${t.toFixed(3)})`;
}

/* Um clipe inteiro em W×H: enquadramento, cor, espelho, zoom e kill feed. Devolve false sem imagem pronta. */
function drawClip(ctx, W, H, c, frame, srcT, outT, sh, setXf = false) {
  if (!frame || !fw(frame)) return false;
  const game = isGame(c), z = zoomAt(c, srcT, outT);
  ctx.save();
  let x0 = 0, y0 = 0;
  if (z > 1.0005) {
    const cw = W / z, ch = H / z;
    x0 = clamp(W * num(c.zoom_x, 0.5) - cw / 2, 0, W - cw); y0 = clamp(H * num(c.zoom_y, 0.5) - ch / 2, 0, H - ch);
    ctx.setTransform(z, 0, 0, z, -x0 * z, -y0 * z);
  }
  if (setXf) S.viewXf = { z, x0, y0 };
  const flip = c.flip || "";
  if (flip) { ctx.translate(flip.includes("h") ? W : 0, flip.includes("v") ? H : 0); ctx.scale(flip.includes("h") ? -1 : 1, flip.includes("v") ? -1 : 1); }
  const look = lookFilter(c);
  if (CAN_FILTER) ctx.filter = `${game && !S.compare ? `url(#${S.ccId})` : ""}${look}`.trim() || "none";
  if (game) {
    const v = maskedFrame(frame, srcT);
    let geo = null;
    if (sh) geo = drawShortFrame(ctx, v, W, H, sh);
    else drawMainFrame(ctx, v, W, H, mainCanvas().mode);
    if (CAN_FILTER) ctx.filter = look.trim() || "none";
    if (sh && geo) drawHud(ctx, v, W, H, sh, geo);
  } else if (sh) drawShortFrame(ctx, frame, W, H, { ...sh, layout: "blur", crop_x: 0.5, crop_zoom: 1, facecam: null });
  else drawMainFrame(ctx, frame, W, H, Math.abs(fw(frame) / fh(frame) - W / H) < 0.03 ? "scale" : "fitblur");
  if (CAN_FILTER) ctx.filter = "none";
  ctx.restore();
  return true;
}
/* A imagem do clipe agora: o elemento atual, a cauda ou a figura da biblioteca. */
function frameOf(it, s) {
  if (it.image) return libImage(it.clip.media);
  return s && s.key === clipKey(it.clip) && s.el.readyState >= 2 && s.el.videoWidth ? s.el : null;
}

function drawScreen() {
  const cv = $("#screen"), ctx = cv.getContext("2d");
  const W = cv.width, H = cv.height;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  if (CAN_FILTER) ctx.filter = "none";
  ctx.globalAlpha = 1;
  const p = P();
  if (!p || p.status !== "ready") { ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, H); return; }
  const sh = curShort();
  const inEdit = S.playMode === "edit" && !S.free && !!S.pi;
  const it = inEdit ? curItem() : null;
  const u = it ? S.T - it.o0 : 0;
  const frame = it ? frameOf(it, slot()) : slot() && slot().key === "main" && slot().el.readyState >= 2 && slot().el.videoWidth ? slot().el : null;
  if (!frame) {
    if (S.drawnFor === `${p.id}:${S.seq}` && inEdit) return;       // mantém o último quadro enquanto o próximo chega
    ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = "#777";
    ctx.font = `${Math.round(Math.min(W, H) * 0.05)}px system-ui, sans-serif`;
    ctx.textAlign = "center";
    ctx.fillText(inEdit || S.playMode === "source" || S.free ? "Carregando a prévia…" : "Nenhum clipe nesta sequência", W / 2, H / 2);
    return;
  }
  S.drawnFor = `${p.id}:${S.seq}`;
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, W, H);
  S.viewXf = { z: 1, x0: 0, y0: 0 };
  if (!it) {
    drawClip(ctx, W, H, { start: 0, end: srcDur() }, frame, curTime(), 0, sh, true);
  } else {
    const srcT = it.still ? it.clip.start : slot().el.currentTime;
    const k = it.cont, dual = it.tin && isDual(it.tin.kind) && u < it.tin.d && k && S.tail && S.tail.i === S.pi.i;
    const cf = dual ? frameOf(k.item, S.tail.s) : null;
    if (cf) {
      const a = sized(xfA, W, H), b = sized(xfB, W, H), pc = k.item.clip;
      a.setTransform(1, 0, 0, 1, 0, 0); b.setTransform(1, 0, 0, 1, 0, 0);
      for (const o of [a, b]) { o.fillStyle = "#000"; o.fillRect(0, 0, W, H); }
      drawClip(a, W, H, pc, cf, k.t, freezeHold(pc), sh);
      drawClip(b, W, H, it.clip, frame, srcT, u, sh, true);
      drawTransition(ctx, it.tin.kind, xfA, xfB, clamp(u / it.tin.d, 0, 1), W, H);
    } else drawClip(ctx, W, H, it.clip, frame, srcT, u, sh, true);
    const [al, rgb] = dipAt(it, u);
    if (al > 0.004) { ctx.fillStyle = `rgba(${rgb},${al.toFixed(3)})`; ctx.fillRect(0, 0, W, H); }
  }
  S.hits = [];
  if (inEdit) {
    drawOverlays(ctx, W, H, seqOverlays(), S.T, S.hits);
    if (sh) drawShortOverlay(ctx, W, H, sh, S.T);
    else if (exportCfg().burn_captions && (p.subtitles || []).length) drawCaptions(ctx, W, H, p.subtitles, S.T, false, {});
    drawUserTexts(ctx, W, H, seqTexts(), S.T, S.hits);
  }
  drawLogo(ctx, W, H, sh);
  if (inEdit && !sh) {
    const fo = num(exportCfg().fade_out_video), left = seqTotal() - S.T;
    if (fo > 0.01 && left < fo) { ctx.fillStyle = `rgba(0,0,0,${clamp(1 - left / fo, 0, 1).toFixed(3)})`; ctx.fillRect(0, 0, W, H); }
  }
  if (sh && S.safe) drawSafe(ctx, W, H, sh.platform);
  drawMaskBoxes(ctx, W, H, sh);
  if (!S.playing) drawSelBox(ctx, W);
  if (S.compare) tag(ctx, W, "ANTES: sem correção de cor", "rgba(200,60,60,0.75)");
  else if (S.playMode === "source") tag(ctx, W, "ORIGINAL");
  else if (S.free) tag(ctx, W, "Fora dos cortes (não entra no vídeo)", "rgba(120,90,20,0.8)");
}

/* Caixa do item selecionado, com alça para mudar o tamanho. */
function drawSelBox(ctx, W) {
  const sel = S.hits.find(h => (h.kind === "text" && S.selKind === "text" && h.id === S.selText) ||
    (h.kind === "overlay" && S.selKind === "overlay" && h.id === S.selOv));
  if (!sel) return;
  const r = Math.max(5, W / 130);
  ctx.save();
  ctx.setLineDash([6, 4]);
  ctx.strokeStyle = "#4aa3ff";
  ctx.lineWidth = Math.max(1, W / 600);
  ctx.strokeRect(sel.x0, sel.y0, sel.x1 - sel.x0, sel.y1 - sel.y0);
  ctx.setLineDash([]);
  ctx.fillStyle = "#4aa3ff";
  ctx.fillRect(sel.x1 - r, sel.y1 - r, 2 * r, 2 * r);
  ctx.restore();
}
/* As áreas escondidas aparecem com contorno quando a ferramenta está aberta. */
function maskScreenBox(m, W, H, sh) {
  const r = sourceRect(W, H, sh), xf = S.viewXf || { z: 1, x0: 0, y0: 0 };
  const X = v => (v - xf.x0) * xf.z, Y = v => (v - xf.y0) * xf.z;
  return { x0: X(r.x + m.x * r.w), y0: Y(r.y + m.y * r.h), x1: X(r.x + (m.x + m.w) * r.w), y1: Y(r.y + (m.y + m.h) * r.h) };
}
function drawMaskBoxes(ctx, W, H, sh) {
  if (S.playing || (S.tab !== "hide" && S.selKind !== "mask" && !S.drawMask)) return;
  ctx.save();
  ctx.lineWidth = Math.max(1, W / 600);
  for (const m of [...(P().masks || []), ...(S.drawMask && S.drawMask.box ? [S.drawMask.box] : [])]) {
    const b = maskScreenBox(m, W, H, sh), on = m.id === S.selMask && S.selKind === "mask", r = Math.max(5, W / 130);
    ctx.strokeStyle = on || !m.id ? "#4aa3ff" : "rgba(255,255,255,0.7)";
    ctx.setLineDash(on ? [] : [6, 4]);
    ctx.strokeRect(b.x0, b.y0, b.x1 - b.x0, b.y1 - b.y0);
    if (on) { ctx.fillStyle = "#4aa3ff"; ctx.fillRect(b.x1 - r, b.y1 - r, 2 * r, 2 * r); }
    if (m.id) S.hits.push({ kind: "mask", id: m.id, ...b });
  }
  ctx.restore();
}

/* ------------------------------------------------------- transições
 * Mesma regra do render.annotate_transitions: a transição acontece no começo do
 * clipe que entra, por cima da continuação do anterior; a duração não muda. */
const JOIN_AUDIO = { suave: 0.35, dinamico: 0.2, cinema: 0.45, seco: 0.08 };
function joinsCfg() {
  const j = (P() && P().joins) || {}, style = S.joinStyles[j.style] ? j.style : S.joinDefault || "suave";
  const dflt = (S.joinStyles[style] || {}).audio ?? JOIN_AUDIO[style] ?? 0.35;
  return { ...j, style, audio: clamp(num(j.audio, dflt), 0, 1.5) };
}
function annotateTransitions(items) {
  const xf = joinsCfg().audio;
  let prev = null;
  for (const it of items) {
    it.tin = it.tout = it.xa = it.cont = null;
    const c = it.clip, kind = c.transition, L = it.o1 - it.o0;
    if (prev) {
      const pc = prev.clip;
      it.cont = { item: prev, t: pc.freeze ? +pc.start : +pc.end, frozen: prev.still,
        speed: prev.still ? 1 : prev.pieces[prev.pieces.length - 1].speed };
    }
    if (TR_DEF[kind]) {
      let d = num(c.transition_dur, 0) || TR_DEF[kind];
      const tin = { kind, first: !prev };
      if (!prev) { tin.kind = kind === "flash" ? "flash" : "black"; d = Math.min(d, 0.8 * L); }
      else if (kind === "flash") d = Math.min(d, 0.8 * L);
      else if (kind === "black") d = Math.min(d, L, prev.o1 - prev.o0);
      else d = Math.min(d, 0.6 * L);
      if (d >= 0.04) {
        tin.d = d;
        it.tin = tin;
        if (tin.kind === "black" && !tin.first) prev.tout = { kind: "black", d };
      }
    }
    if (prev && !(it.tin && it.tin.kind === "black")) {
      const pc = prev.clip, dual = it.tin && isDual(it.tin.kind);
      const cont = !prev.still && !it.still && isGame(pc) && isGame(c) && Math.abs(+pc.end - +c.start) < 0.02;
      if (dual || !cont) {
        const d = Math.min(Math.max(xf, dual ? it.tin.d : 0), 0.5 * L);
        if (d >= 0.01) {
          const room = (clipLimit(pc) - it.cont.t) / it.cont.speed - 0.05;
          const silent = prev.still || num(pc.fade_out) > 0 || clipGain(pc) <= 0 || room < 0.03;
          it.xa = { d, len: Math.min(d, Math.max(0, room)), gain: silent ? 0 : clipGain(pc) };
        }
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


/* Desenha a transição `kind` com A (quem sai) e B (quem entra), `p` de 0 a 1. */
/* Quanto do clipe novo aparece em cada ponto: as mesmas contas do filtro xfade, que gera o vídeo final. */
const shapeCanvas = newCanvas();
function shapeMask(kind, p, W, H) {
  const w = 192, h = Math.max(2, Math.round(w * H / W)), x = sized(shapeCanvas, w, h), im = x.createImageData(w, h), d = im.data, q = 1 - p;
  const ss = v => smooth(clamp(v, 0, 1)), asp = H / W, R = Math.hypot(0.5, 0.5 * asp);
  for (let j = 0, k = 3; j < h; j++) {
    const v = (j + 0.5) / h;
    for (let i = 0; i < w; i++, k += 4) {
      const u = (i + 0.5) / w;
      d[k] = 255 * (kind === "wipe_left" ? ss(1 + u - 2 * q) : kind === "wipe_right" ? ss(2 - u - 2 * q)
        : kind === "diagonal" ? 1 - ss(2 * q - u * v)
          : kind === "circle" ? 1 - ss(Math.hypot(u - 0.5, (v - 0.5) * asp) / R + 3 * (q - 0.5))
            : ss(Math.atan2(u - 0.5, (v - 0.5) * asp) - (q - 0.5) * 2.5 * Math.PI));
    }
  }
  x.putImageData(im, 0, 0);
  return shapeCanvas;
}
function drawTransition(ctx, kind, A, B, p, W, H) {
  const e = smooth(p), hump = Math.sin(Math.PI * p);
  const img = (im, x = 0, y = 0, w = W, h = H, a = 1) => { ctx.globalAlpha = a; ctx.drawImage(im, x, y, w, h); ctx.globalAlpha = 1; };
  const scaled = (im, z, a) => img(im, W * (1 - z) / 2, H * (1 - z) / 2, W * z, H * z, a);
  const blur = px => { if (CAN_FILTER) ctx.filter = px > 0.3 ? `blur(${px.toFixed(1)}px)` : "none"; };
  ctx.save();
  switch (kind) {
case "blur": {                                         // borrão horizontal, mais forte no meio
      const n = Math.max(2, Math.round(2 * W / (1 + W / 2 * (1 - Math.abs(2 * p - 1))))), m = sized(miniCanvas, Math.min(n, W), H);
      m.imageSmoothingEnabled = ctx.imageSmoothingEnabled = true;
      m.globalAlpha = 1; m.drawImage(A, 0, 0, miniCanvas.width, H);
      m.globalAlpha = p; m.drawImage(B, 0, 0, miniCanvas.width, H); m.globalAlpha = 1;
      img(miniCanvas);
      break;
    }
    case "zoom": scaled(B, 1 + 0.45 * (1 - p) ** 2, 1); scaled(A, 1 + 0.9 * p * p, 1 - p); break;
    case "whip": case "push_left": blur(kind === "whip" ? hump * W * 0.02 : 0); img(A, -W * e, 0); img(B, W * (1 - e), 0); blur(0); break;
    case "push_right": img(A, W * e, 0); img(B, -W * (1 - e), 0); break;
    case "push_up": img(A, 0, -H * e); img(B, 0, H * (1 - e)); break;
    case "push_down": img(A, 0, H * e); img(B, 0, -H * (1 - e)); break;
    case "slices": {
      img(A);
      ctx.beginPath();
      for (let i = 0; i < 10; i++) {                       // cada fatia abre da esquerda para a direita, começando pela última
        const x0 = i / 10, f = smooth(clamp((x0 + 0.05 - 1.5 * (1 - p)) / 0.5 + 1, 0, 1));
        if (f > 0.002) ctx.rect(x0 * W, 0, f * W / 10 + (f > 0.99 ? 0.6 : 0), H);
      }
      ctx.clip();
      img(B);
      break;
    }
    case "wipe_left": case "wipe_right": case "circle": case "clock": case "diagonal": {
      img(A);
      const m = sized(xfM, W, H);
      m.setTransform(1, 0, 0, 1, 0, 0);
      m.globalCompositeOperation = "source-over";
      m.clearRect(0, 0, W, H);
      m.imageSmoothingEnabled = true;
      m.drawImage(shapeMask(kind, p, W, H), 0, 0, W, H);
      m.globalCompositeOperation = "source-in";
      m.drawImage(B, 0, 0, W, H);
      m.globalCompositeOperation = "source-over";
      ctx.drawImage(xfM, 0, 0);
      break;
    }
    case "glitch": {                                       // canais de cor fora do lugar, como o rgbashift do render
      const im = p < 0.5 ? A : B, k = Math.max(4, W * 0.012), t = Math.min(2, Math.floor(p * 3));
      const [rx, bx, gy, by] = [[-k, k, 0, 0], [2 * k, -2 * k, k / 2, 0], [-k, 0, 0, k / 2]][t];
      ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, H);
      ctx.globalCompositeOperation = "lighter";
      for (const [color, dx, dy] of [["#f00", rx, 0], ["#0f0", 0, gy], ["#00f", bx, by]]) {
        const m = sized(xfM, W, H);
        m.setTransform(1, 0, 0, 1, 0, 0);
        m.globalCompositeOperation = "copy"; m.drawImage(im, 0, 0, W, H);
        m.globalCompositeOperation = "multiply"; m.fillStyle = color; m.fillRect(0, 0, W, H);
        m.globalCompositeOperation = "source-over";
        ctx.drawImage(xfM, dx, dy);
        if (dx) ctx.drawImage(xfM, dx > 0 ? 0 : W - 1, 0, 1, H, dx > 0 ? 0 : W + dx, 0, Math.abs(dx), H);     // a borda se repete, como no render
        if (dy) ctx.drawImage(xfM, 0, 0, W, 1, 0, 0, W, dy);
      }
      ctx.globalCompositeOperation = "source-over";
      break;
    }
    case "pixel": {
      const q = Math.max(1, Math.ceil(Math.min(p, 1 - p) * 50) / 50 * Math.min(W, H) / 10), w = Math.max(2, Math.round(W / q)), h = Math.max(2, Math.round(H / q));
      const m = sized(miniCanvas, w, h);
      m.globalAlpha = 1; m.drawImage(A, 0, 0, w, h);
      m.globalAlpha = p; m.drawImage(B, 0, 0, w, h); m.globalAlpha = 1;
      ctx.imageSmoothingEnabled = false;
      img(miniCanvas);
      break;
    }
    default: img(B); img(A, 0, 0, W, H, 1 - p);      // dissolver
  }
  ctx.restore();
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
/* Parado e selecionado: aparece inteiro, sem a animação, mesmo com o cursor bem na borda dele. */
const editing = (kind, m, T) => !S.playing && S.selKind === kind && m.id === (kind === "text" ? S.selText : S.selOv) && T >= m.start - 0.05 && T <= m.end + 0.05;
function drawUserTexts(ctx, W, H, texts, T, hits) {
  for (const t of texts || []) {
    const hold = editing("text", t, T);
    if (!hold && !(t.start <= T && T < t.end)) continue;
    const lines = textLines(t.text);
    if (!lines.length) continue;
    const fs = Math.max(8, Math.min(W, H) * clamp(num(t.size, 0.08), 0.02, 0.3));
    const ms = (T - t.start) * 1000, durMs = (t.end - t.start) * 1000, fo = Math.min(180, durMs / 4);
    const anim = hold ? "none" : TEXT_ANIM_LABEL[t.anim] ? t.anim : "pop", style = TEXT_STYLE_LABEL[t.style] ? t.style : "outline";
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
    if (hits) hits.push({ kind: "text", id: t.id, x0: x - bw / 2 - pad - 6, y0: top - pad - 6, x1: x + bw / 2 + pad + 6, y1: top + bh + pad + 6 });
  }
}

/* Efeitos sonoros: prévia ao tocar (os automáticos só aparecem no arquivo exportado). */
function playSfx(m) {
  if (m.media) {
    const a = new Audio(mediaUrl(m.media));
    a.volume = clamp(num(m.volume, 1) * S.vol, 0, 1);
    a.play().catch(() => {});
    setTimeout(() => a.pause(), 4000);
    return;
  }
  const a = new Audio(`/api/sfx/${enc(m.name)}`);
  a.volume = S.muted ? 0 : clamp(num(m.volume, 1) * 0.8 * S.vol, 0, 1);
  a.play().catch(() => {});
}
function sfxTick(prevT, T) {
  if (prevT == null || T <= prevT || T - prevT > 0.5) return;
  for (const m of seqSfx()) {
    if (m.media) continue;                 // narração e sons próprios: syncSounds
    const st = m.t - sfxLead(m.name);
    if (st > prevT && st <= T) playSfx(m);
  }
}


/* Imagens por cima do vídeo (mesma regra do render._post). */
function drawOverlays(ctx, W, H, list, T, hits) {
  for (const o of list) {
    const hold = editing("overlay", o, T);
    if (!hold && !(T >= o.start && T < o.end)) continue;
    const im = libImage(o.media);
    if (!im) continue;
    const w = W * clamp(num(o.w, 0.3), 0.03, 1.5), h = w * im.naturalHeight / im.naturalWidth;
    const d = Math.min(0.25, (o.end - o.start) / 3), tin = clamp((T - o.start) / d, 0, 1);
    let a = clamp(num(o.opacity, 1), 0.05, 1), dy = 0;
    if (o.anim !== "none" && !hold) a *= tin * clamp((o.end - T) / d, 0, 1);
    if (o.anim === "slide" && !hold) dy = H * 0.06 * (1 - tin);
    const x = W * num(o.x, 0.5) - w / 2, y = H * num(o.y, 0.5) - h / 2;
    ctx.globalAlpha = a;
    ctx.drawImage(im, x, y + dy, w, h);
    ctx.globalAlpha = 1;
    hits.push({ kind: "overlay", id: o.id, x0: x, y0: y, x1: x + w, y1: y + h });
  }
}

/* ------------------------------------------------- arrastar na prévia
 * Textos e imagens: arraste move, canto azul muda o tamanho. Áreas escondidas:
 * desenhar uma nova, mover e redimensionar. E o ponto do zoom, com um clique. */
function bindScreen() {
  const cv = $("#screen");
  const pos = e => { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) * cv.width / r.width, (e.clientY - r.top) * cv.height / r.height]; };
  const itemOf = h => ({ text: seqTexts(), overlay: seqOverlays(), mask: P().masks || [] })[h.kind].find(k => k.id === h.id);
  const isSel = h => S.selKind === h.kind && h.id === { text: S.selText, overlay: S.selOv, mask: S.selMask }[h.kind];
  const hitAt = (px, py) => {
    const r = Math.max(9, cv.width / 80), sel = S.hits.find(isSel);
    if (sel && Math.abs(px - sel.x1) <= r && Math.abs(py - sel.y1) <= r) return { h: sel, part: "size" };
    const inside = h => px >= h.x0 && px <= h.x1 && py >= h.y0 && py <= h.y1;
    const h = sel && inside(sel) ? sel : [...S.hits].reverse().find(inside);
    return h ? { h, part: "move" } : null;
  };
  const toSource = (px, py) => {                    // tela → fração da imagem da gravação
    const xf = S.viewXf || { z: 1, x0: 0, y0: 0 }, r = sourceRect(cv.width, cv.height, curShort());
    return [clamp((px / xf.z + xf.x0 - r.x) / r.w, 0, 1), clamp((py / xf.z + xf.y0 - r.y) / r.h, 0, 1)];
  };
  const r4 = x => +x.toFixed(4);
  cv.addEventListener("pointerdown", e => {
    if (!ready() || e.button !== 0) return;
    const [px, py] = pos(e);
    hideExact();
    if (S.pickZoom) {
      const c = curClips().find(k => k.id === S.pickZoom), xf = S.viewXf || { z: 1, x0: 0, y0: 0 };
      cancelPick();
      if (!c) return;
      checkpoint();
      c.zoom_x = r4(clamp((px / xf.z + xf.x0) / cv.width, 0, 1));
      c.zoom_y = r4(clamp((py / xf.z + xf.y0) / cv.height, 0, 1));
      if (num(c.zoom, 1) <= 1.001) c.zoom = 1.3;
      changed();
      toast("Ponto do zoom definido. O zoom aproxima nesse ponto.");
      return;
    }
    cv.setPointerCapture(e.pointerId);
    if (S.drawMask) {
      const [x, y] = toSource(px, py);
      S.drawMask.from = [x, y];
      S.screenDrag = { kind: "draw" };
      return;
    }
    const hit = hitAt(px, py);
    if (!hit) { if (["text", "overlay", "mask"].includes(S.selKind)) clearSelection(); return; }
    const { h, part } = hit, m = itemOf(h);
    if (!m) return;
    pause();
    S.screenDrag = { kind: h.kind, part, id: h.id, px, py, m0: { ...m }, h: { ...h }, snap: snapshot(), moved: false };
    if (!isSel(h)) select(h.kind, h.id);
  });
  cv.addEventListener("pointermove", e => {
    if (!ready()) return;
    const [px, py] = pos(e), d = S.screenDrag, W = cv.width, H = cv.height;
    if (!d) {
      const hit = S.pickZoom || S.drawMask ? null : hitAt(px, py);
      cv.style.cursor = S.pickZoom || S.drawMask ? "crosshair" : hit ? (hit.part === "size" ? "nwse-resize" : "move") : "";
      return;
    }
    if (d.kind === "draw") {
      const [x, y] = toSource(px, py), [fx, fy] = S.drawMask.from;
      S.drawMask.box = { x: Math.min(x, fx), y: Math.min(y, fy), w: Math.abs(x - fx), h: Math.abs(y - fy) };
      requestDraw();
      return;
    }
    const m = itemOf(d);
    if (!m || (!d.moved && Math.hypot(px - d.px, py - d.py) < 3)) return;
    d.moved = true;
    if (d.kind === "mask") {
      const [ax, ay] = toSource(d.px, d.py), [bx, by] = toSource(px, py);
      if (d.part === "move") { m.x = r4(clamp(d.m0.x + bx - ax, 0, 1 - m.w)); m.y = r4(clamp(d.m0.y + by - ay, 0, 1 - m.h)); }
      else { m.w = r4(clamp(d.m0.w + bx - ax, 0.01, 1 - m.x)); m.h = r4(clamp(d.m0.h + by - ay, 0.01, 1 - m.y)); }
    } else if (d.part === "move") {
      let x = clamp(d.m0.x + (px - d.px) / W, 0.02, 0.98), y = clamp(d.m0.y + (py - d.py) / H, 0.02, 0.98);
      if (Math.abs(x - 0.5) < 0.012) x = 0.5;
      if (d.kind === "overlay" && Math.abs(y - 0.5) < 0.012) y = 0.5;
      m.x = r4(x); m.y = r4(y);
    } else {
      const cx = (d.h.x0 + d.h.x1) / 2, cy = (d.h.y0 + d.h.y1) / 2;
      const k = clamp(Math.hypot(px - cx, py - cy) / Math.max(4, Math.hypot(d.h.x1 - cx, d.h.y1 - cy)), 0.1, 12);
      if (d.kind === "overlay") m.w = r4(clamp(d.m0.w * k, 0.03, 1.5));
      else m.size = r4(clamp(d.m0.size * k, 0.03, 0.2));
    }
    requestDraw();
  });
  const end = () => {
    const d = S.screenDrag;
    S.screenDrag = null;
    if (!d) return;
    if (d.kind === "draw") {
      const b = S.drawMask && S.drawMask.box;
      cancelPick();
      if (!b || b.w < 0.01 || b.h < 0.01) { requestDraw(); return toast("Arraste para desenhar a área (um clique só não basta)."); }
      checkpoint();
      const m = { id: rid(), x: r4(b.x), y: r4(b.y), w: r4(b.w), h: r4(b.h), kind: "blur", enabled: true, label: "" };
      P().masks = [...(P().masks || []), m];
      select("mask", m.id, { render: false });
      changed();
    } else if (d.moved) { pushHist(d.snap); changed(); }
  };
  cv.addEventListener("pointerup", end);
  cv.addEventListener("pointercancel", end);
}
/* Sai do modo "escolher ponto" ou "desenhar área". */
function cancelPick() { S.pickZoom = S.drawMask = null; $("#screen").style.cursor = ""; requestDraw(); }
