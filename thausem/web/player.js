"use strict";
/* ---------------------------------------------------------- reprodução
 *
 * Três <video> se revezam para a prévia não travar nos cortes:
 *   atual    toca o clipe que está na tela;
 *   próximo  já fica parado no começo do clipe seguinte, pronto para entrar;
 *   cauda    continua tocando o clipe que saiu, para a transição de imagem e a
 *            mistura de som (a mesma "continuação" que o arquivo exportado usa).
 * Imagens e quadros congelados andam pelo relógio.
 */
const POOL = [];
const slot = () => POOL[S.cur];
const video = () => (POOL.length ? POOL[S.cur].el : $("#video"));
const nowS = () => performance.now() / 1000;

function initPool() {
  for (const el of [$("#video"), $("#video2"), $("#video3")]) {
    const s = { el, key: null, want: null, sent: null, seeking: false };
    POOL.push(s);
    el.addEventListener("seeked", () => {
      s.seeking = false;
      if (s.want !== null && s.want !== s.sent && !(S.playing && s === slot())) { slotSeek(s, s.key, s.want); return; }
      s.want = null;
      requestDraw();
    });
    const ready = () => {
      if (s.want !== null && !s.seeking) slotSeek(s, s.key, s.want);
      requestDraw();
    };
    el.addEventListener("loadedmetadata", ready);
    el.addEventListener("loadeddata", ready);
    el.addEventListener("error", () => {
      if (!P() || !el.getAttribute("src")) return;
      s.seeking = false;
      if (s === slot()) toast(s.key === "main" ? "Não consegui carregar a prévia do vídeo." : "Não consegui carregar a prévia desta mídia.", true);
    });
  }
}
function resetPool() {
  for (const s of POOL) {
    s.el.pause();
    if (s.el.getAttribute("src")) { s.el.removeAttribute("src"); s.el.load(); }
    s.key = s.want = s.sent = null;
    s.seeking = false;
  }
  S.cur = 0;
  S.tail = S.next = S.waitT = null;
  stopSounds();
}
function mediaUrl(key) {
  const p = P();
  if (key === "main") return `/api/projects/${p.id}/media/video?v=${p.media && p.media.proxy ? "proxy" : "source"}`;
  return `/api/projects/${p.id}/media/library/${key}`;
}
function loadPool() {
  resetPool();
  for (const s of POOL.slice(0, 2)) slotLoad(s, "main");
}
function slotLoad(s, key) {
  s.key = key;
  s.seeking = false;
  s.want = s.sent = null;
  s.el.src = mediaUrl(key);
  s.el.load();
}
function slotSeek(s, key, t) {
  if (s.key !== key) slotLoad(s, key);
  t = Math.max(0, t);
  s.want = t;
  if (s.el.readyState < 1 || s.seeking) return;        // vai quando os metadados chegarem ou a busca atual terminar
  if (Math.abs(s.el.currentTime - t) < 0.0005 && s.el.readyState >= 2) { s.want = null; requestDraw(); return; }
  s.seeking = true;
  s.sent = t;
  s.el.currentTime = t;
}
const slotReady = (s, key, t) => s.key === key && !s.seeking && s.want === null && s.el.readyState >= 2 && Math.abs(s.el.currentTime - t) < 0.06;
const clipKey = c => c.media || "main";

/* Um elemento que não está em uso (de preferência já com esta mídia carregada). */
function freeSlot(key, busy) {
  const list = POOL.filter(s => !busy.includes(s));
  return list.find(s => s.key === key) || list.find(s => s.key === null) || list.find(s => s.key !== "main") || list[0] || null;
}

/* Onde o cursor está na gravação (ou na mídia do clipe atual). */
function curTime() {
  if (S.playMode === "edit" && !S.free && S.pi) {
    const loc = locate(S.T);
    if (loc) return loc.src;
  }
  const s = slot();
  return s ? (s.want !== null ? s.want : s.el.currentTime) : 0;
}
/* Tempo na gravação principal; null quando o cursor está numa mídia importada. */
function mainTime() {
  const it = S.playMode === "edit" && !S.free ? curItem() : null;
  return it && it.clip.media ? null : curTime();
}
function curItem() { return S.pi ? seqItems()[S.pi.i] || null : null; }
function currentPiece() { const it = curItem(); return it ? it.pieces[S.pi.j] : null; }

/* O clipe `b` continua a imagem do `a` (divisão sem corte ou quadro congelado no meio do lance). */
function flows(a, b) {
  if (!a || !b || a.image || b.image || clipKey(a.clip) !== clipKey(b.clip)) return false;
  const ta = a.clip.freeze ? +a.clip.start : +a.clip.end;
  return Math.abs(ta - +b.clip.start) < 0.06;
}
function nextCut(i) {
  const items = seqItems();
  for (let k = i + 1; k < items.length; k++) if (!flows(items[k - 1], items[k])) return k;
  return -1;
}
/* Quanto tempo o clipe que saiu ainda aparece (transição) ou soa (mistura). */
const tailLen = it => Math.max(it.tin && isDual(it.tin.kind) ? it.tin.d : 0, it.xa ? it.xa.len : 0);

/* Põe os elementos no ponto S.T, parados. */
function place() {
  const it = curItem();
  if (!it) return;
  const src = locate(S.T).src, c = it.clip;
  if (it.image) libImage(c.media);
  else {
    let s = slot();
    if (s.key !== clipKey(c)) {
      s = POOL.find(x => x.key === clipKey(c) && !(S.tail && S.tail.s === x)) || freeSlot(clipKey(c), []);
      S.cur = POOL.indexOf(s);
    }
    slotSeek(s, clipKey(c), src);
  }
  const u = S.T - it.o0;
  S.next = null;
  S.waitT = null;
  if (it.tin && isDual(it.tin.kind) && u < it.tin.d && it.cont) {
    const k = it.cont;
    let s = null;
    if (k.item.image) libImage(k.item.clip.media);
    else {
      s = freeSlot(clipKey(k.item.clip), [slot()]);
      slotSeek(s, clipKey(k.item.clip), clamp(k.t + u * k.speed, 0, Math.max(0, clipLimit(k.item.clip) - 0.05)));
    }
    S.tail = { s, i: S.pi.i };
  } else S.tail = null;
}
function setMainTime(t) {
  let s = slot();
  if (s.key !== "main") { s = POOL.find(x => x.key === "main") || freeSlot("main", []); S.cur = POOL.indexOf(s); }
  S.tail = S.next = null;
  t = clamp(t, 0, srcDur());
  if (S.playing) { if (s.key !== "main") slotLoad(s, "main"); s.want = null; s.el.currentTime = t; return; }
  slotSeek(s, "main", t);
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
  const was = S.playing;
  if (was) { S.playing = false; for (const s of POOL) s.el.pause(); }
  place();
  if (was) { S.playing = true; startPiece(); }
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
      const r = isGame(it.clip) ? srcToOutInClip(it.clip, t) : null;
      if (r !== null) outs.push(it.o0 + r);
    }
    if (outs.length) {
      seekOut(outs.reduce((a, b) => (Math.abs(b - S.T) < Math.abs(a - S.T) ? b : a)));
      return;
    }
    if (S.playing) pause();
  }
  S.free = S.playMode === "edit";
  setMainTime(t);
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
  if (S.playing) pause();
  S.T = clamp(S.T, 0, Math.max(0, seqTotal(items) - 1e-3));
  const loc = locate(S.T);
  S.pi = { i: loc.i, j: loc.j };
  place();
  updateTC();
  requestDraw();
}

function setRate(el, speed) {
  const rate = clamp(speed, 0.0625, 16);
  if (Math.abs(el.playbackRate - rate) > 1e-3) el.playbackRate = rate;
  const keep = !(speed < 1 && exportCfg().slowmo_audio === "pitch");
  if ("preservesPitch" in el) el.preservesPitch = keep;
  else if ("webkitPreservesPitch" in el) el.webkitPreservesPitch = keep;
}
function applyPiece() {
  const pc = currentPiece(), it = curItem();
  if (pc && !it.still) setRate(video(), pc.speed);
}
function playEl(el) {
  el.play().catch(err => {
    if (err.name === "AbortError" || !S.playing) return;
    if (err.name === "NotAllowedError" && el !== $("#video")) { S.noSwap = true; return; }   // navegador só deixa um tocar: volta ao modo simples
    S.playing = false;
    updatePlayBtn();
    toast(`Não consegui tocar: ${err.message}`, true);
  });
}
/* Começa a tocar o pedaço atual (e a cauda, se o cursor estiver numa transição). */
function startPiece() {
  const it = curItem(), pc = currentPiece();
  if (!pc) return;
  applyPiece();
  if (it.still) {
    S.frz = nowS() - clamp(S.T - pc.o0, 0, pc.o1 - pc.o0);
    if (!video().paused) video().pause();
  } else {
    S.frz = null;
    slot().want = null;
    if (video().paused) playEl(video());
  }
  const k = it.cont;
  if (S.tail && S.tail.s && k && !k.frozen) { S.tail.s.want = null; setRate(S.tail.s.el, k.speed); S.tail.s.el.volume = 0; playEl(S.tail.s.el); }
}

function play() {
  if (!P() || P().status !== "ready") return;
  hideExact();
  if (S.playMode === "edit") {
    const items = seqItems();
    if (!items.length) return toast("Nenhum clipe ativo nesta sequência.");
    if (S.free) {
      const t = curTime();
      const next = items.find(it => isGame(it.clip) && it.clip.start >= t - 0.01);
      seekOut(next ? next.o0 : 0);
    } else if (S.T >= seqTotal(items) - 0.05) seekOut(0);
    S.playing = true;
    startPiece();
  } else {
    S.playing = true;
    slot().want = null;
    setRate(video(), 1);
    video().volume = S.muted ? 0 : S.vol;
    playEl(video());
  }
  S.lastT = null;
  updatePlayBtn();
  cancelAnimationFrame(S.raf);
  S.raf = requestAnimationFrame(loop);
}

function pause() {
  const was = S.playing;
  S.playing = false;
  S.frz = null;
  S.waitT = null;
  for (const s of POOL) if (!s.el.paused) s.el.pause();
  const m = $("#music");
  if (m && !m.paused) m.pause();
  stopSounds();
  cancelAnimationFrame(S.raf);
  updatePlayBtn();
  if (was && S.playMode === "edit" && !S.free && S.pi && P()) { place(); requestDraw(); }
}
function togglePlay() { if (S.playing) pause(); else { if (P() && !$("#cmdReply").matches(":hover")) hideCmdReply(); play(); } }
function updatePlayBtn() { $("#btnPlay").innerHTML = ico(S.playing ? "pause" : "play"); }

/* Entra no clipe `i`. Devolve false enquanto o próximo elemento ainda procura o quadro. */
function enterItem(i) {
  const items = seqItems(), it = items[i], prev = items[i - 1], c = it.clip, old = slot(), key = clipKey(c), t0 = it.pieces[0].start;
  if (prev && flows(prev, it)) {                       // a imagem continua: o mesmo elemento segue tocando
    if (Math.abs(old.el.currentTime - t0) > 0.12) old.el.currentTime = t0;
    S.pi = { i, j: 0 };
    startPiece();
    return true;
  }
  let s = null;
  if (!it.image) {
    const nx = S.next && S.next.i === i ? S.next.s : null;
    if (nx && slotReady(nx, key, t0)) s = nx;
    else if (!S.noSwap && !(S.waitT !== null && nowS() - S.waitT > 1.5)) {
      if (S.waitT === null) S.waitT = nowS();
      if (!nx) preroll(i);
      return false;
    } else {                                           // sem elemento pronto: procura no próprio elemento, como antes
      s = old.key === key ? old : freeSlot(key, [old]);
      if (s.key !== key) slotLoad(s, key);
      s.want = null;
      s.seeking = false;
      s.el.currentTime = t0;
    }
  }
  const d = tailLen(it);
  if (S.tail && S.tail.s && S.tail.s !== s && S.tail.s !== old) S.tail.s.el.pause();
  if (s === old) S.tail = null;
  else if (d > 0.01 && prev && !prev.image) {
    S.tail = { s: old, i };
    if (it.cont && it.cont.frozen) old.el.pause();
  } else {
    old.el.pause();
    S.tail = d > 0.01 ? { s: null, i } : null;
  }
  if (s) S.cur = POOL.indexOf(s);
  S.pi = { i, j: 0 };
  S.next = null;
  S.waitT = null;
  startPieceKeepTail();
  return true;
}
function startPieceKeepTail() {
  const t = S.tail;
  S.tail = null;
  startPiece();
  S.tail = t;
}
/* Deixa o próximo corte pronto num elemento livre. */
function preroll(i) {
  const it = seqItems()[i];
  if (!it) return;
  if (it.image) { libImage(it.clip.media); S.next = { i, s: null }; return; }
  const s = freeSlot(clipKey(it.clip), [slot(), S.tail && S.tail.s].filter(Boolean));
  if (!s) return;
  S.next = { i, s };
  s.el.pause();
  slotSeek(s, clipKey(it.clip), it.pieces[0].start);
}

/* Volume de cada elemento: volume do clipe, fades, mistura entre clipes e escurecer. */
const clipGain = c => (c.mute ? 0 : clamp(num(c.volume, 1), 0, 2));
const qsin = x => Math.sin(clamp(x, 0, 1) * Math.PI / 2);
function mixVolumes(it, u) {
  const master = S.muted ? 0 : S.vol, c = it.clip, L = it.o1 - it.o0;
  let g = clipGain(c);
  const fi = Math.min(num(c.fade_in), L), fo = Math.min(num(c.fade_out), L);
  if (fi > 0.01) g *= clamp(u / fi, 0, 1);
  if (fo > 0.01) g *= clamp((L - u) / fo, 0, 1);
  if (it.xa) g *= qsin(u / it.xa.d);
  const [dip] = dipAt(it, u);
  if (dip > 0 && !(it.tin && it.tin.kind === "flash" && u < it.tin.d)) g *= 1 - dip;
  video().volume = clamp(g * master, 0, 1);
  const t = S.tail;
  if (t && t.s) {
    const xa = it.xa;
    t.s.el.volume = xa && xa.gain > 0 && u < xa.len ? clamp(xa.gain * qsin(1 - u / xa.len) * master, 0, 1) : 0;
  }
}

function loop() {
  if (!S.playing) return;
  const v = video();
  if (S.playMode === "edit" && S.pi) {
    const items = seqItems();
    let it = items[S.pi.i], pc = it && it.pieces[S.pi.j];
    if (!pc) { pause(); return; }
    const now = nowS();
    if (it.still && S.frz === null) S.frz = now - clamp(S.T - pc.o0, 0, pc.o1 - pc.o0);
    const done = it.still ? now - S.frz >= pc.o1 - pc.o0 : (v.currentTime >= pc.end - 0.012 || v.ended);
    if (done) {
      if (S.pi.j + 1 < it.pieces.length) { S.pi.j++; applyPiece(); }
      else if (S.pi.i + 1 >= items.length) {
        S.T = seqTotal(items);
        pause();
        seekOut(Math.max(0, S.T - 0.05));
        return;
      } else if (!enterItem(S.pi.i + 1)) {             // espera o quadro ficar pronto (raro)
        S.raf = requestAnimationFrame(loop);
        return;
      }
      it = items[S.pi.i]; pc = it.pieces[S.pi.j];
    }
    const cv = video();
    S.T = it.still ? pc.o0 + clamp(nowS() - S.frz, 0, pc.o1 - pc.o0)
      : pc.o0 + clamp(cv.currentTime - pc.start, 0, pc.end - pc.start) / pc.speed;
    const u = S.T - it.o0;
    if (S.tail && (S.tail.i !== S.pi.i || u >= tailLen(it))) {
      if (S.tail.s && S.tail.s !== slot()) S.tail.s.el.pause();
      S.tail = null;
    }
    mixVolumes(it, u);
    if (!S.noSwap && !S.next && !S.tail) { const k = nextCut(S.pi.i); if (k > 0) preroll(k); }
    sfxTick(S.lastT, S.T);
    S.lastT = S.T;
    syncMusic();
    syncSounds();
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
  const base = clamp(num(p.audio.music_volume, 0.22) * 1.6, 0, 1), vol = S.muted ? 0 : base * S.vol;
  m.volume = vol;
  const dur = m.duration || p.music.duration || 0;
  if (!dur || base <= 0) { if (!m.paused) m.pause(); return; }
  const want = (num(p.audio.music_offset, 0) + S.T) % dur;
  if (m.paused) { m.currentTime = want; m.play().catch(() => {}); }
  else if (Math.abs(m.currentTime - want) > 0.25) m.currentTime = want;
}

/* Narração e sons da biblioteca: tocam no ponto certo mesmo começando no meio. */
const SOUNDS = new Map();
function syncSounds() {
  const on = new Set();
  for (const m of seqSfx()) {
    const lib = m.media ? libItem(m.media) : null;
    if (!lib || !(S.T >= m.t && S.T < m.t + lib.duration)) continue;
    on.add(m.id);
    let a = SOUNDS.get(m.id);
    if (!a || a.mid !== m.media) { a = { mid: m.media, el: new Audio(mediaUrl(m.media)) }; SOUNDS.set(m.id, a); }
    a.el.volume = S.muted ? 0 : clamp(num(m.volume, 1) * S.vol, 0, 1);
    const want = S.T - m.t;
    if (a.el.paused) { a.el.currentTime = want; a.el.play().catch(() => {}); }
    else if (Math.abs(a.el.currentTime - want) > 0.3) a.el.currentTime = want;
  }
  for (const [id, a] of SOUNDS) if (!on.has(id) && !a.el.paused) a.el.pause();
}
function stopSounds() { for (const a of SOUNDS.values()) if (!a.el.paused) a.el.pause(); }

/* Troca entre a linha do tempo editada e a gravação original. */
function setPlayMode(mode, seek = true) {
  const t = P() && P().status === "ready" ? curTime() : 0, was = S.playMode;
  if (S.playing) pause();
  S.playMode = mode;
  for (const x of $$("#playMode button")) x.classList.toggle("on", x.dataset.v === mode);
  $("#seqtl").classList.toggle("hidden", mode !== "edit");
  $("#timeline").classList.toggle("hidden", mode === "edit");
  resizeTimeline();
  if (!seek || was === mode) return;
  if (mode === "edit") seekOut(S.T);
  else {
    S.free = false;
    const it = curItem();
    setMainTime(it && it.clip.media ? 0 : t);
    updateTC();
    requestDraw();
    drawPlayhead();
  }
}

function jumpClip(dir) {
  pause();
  const items = seqItems();
  if (S.playMode === "edit" && items.length) {
    const i = S.pi && !S.free ? S.pi.i : 0;
    if (dir < 0 && S.pi && S.T - items[i].o0 > 0.3) seekOut(items[i].o0);
    else seekOut(items[clamp(i + dir, 0, items.length - 1)].o0);
    return;
  }
  const t = curTime();
  const starts = curClips().filter(isGame).map(c => c.start).sort((a, b) => a - b);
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
  else seekSrc(curTime() + sec, true);
}

function updateTC() {
  let txt;
  if (S.playMode === "source") txt = `${fmt(curTime())} · original`;
  else if (S.free) txt = `${fmt(curTime())} · fora dos cortes`;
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
