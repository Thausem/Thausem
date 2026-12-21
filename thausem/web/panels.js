"use strict";
/* ------------------------------------------------------------- painéis
 * À esquerda, uma ferramenta por vez (só a aba aberta é desenhada). À direita,
 * o painel do que está selecionado na linha do tempo ou na prévia. */
const TABS = {
  auto: () => renderAuto(), clips: () => renderClips(), trans: () => renderTrans(), text: () => renderText(),
  media: () => renderMedia(), audio: () => renderAudio(), color: () => renderColor(), hide: () => renderHide(),
  captions: () => renderCaptions(), shorts: () => renderShorts(), publish: () => renderPublish(), export: () => renderExport(),
};
const tabOpen = name => S.tab === name && !!P() && P().status === "ready";

function switchTab(name) {
  if (!TABS[name]) return;
  const was = S.tab;
  S.tab = name;
  for (const b of $$("#tabs button")) {
    b.classList.toggle("on", b.dataset.tab === name);
    if (b.dataset.tab === name && was !== name && b.scrollIntoView && innerWidth <= 900) b.scrollIntoView({ block: "nearest", inline: "center" });
  }
  for (const t of $$("#side .tab")) t.classList.toggle("on", t.id === `tab-${name}`);
  renderTab();
  $("#side").scrollTop = 0;
  requestDraw();                       // as áreas escondidas só aparecem com contorno na aba delas
}
function renderTab() {
  const el = $(`#tab-${S.tab}`);
  if (!el || !P()) return;
  if (P().status !== "ready") { el.innerHTML = '<p class="hint">Aguardando a análise do vídeo…</p>'; return; }
  const box = $("#side"), y = box.scrollTop;
  TABS[S.tab]();
  box.scrollTop = y;
  markRows();
}
function renderPanels() {
  if (!P()) return;
  renderTab();
  renderInspector();
  if (P().status === "ready") updateSeqPicker();
}

/* Peças repetidas */
function sliderRow(bind, label, min, max, step, val, extra = {}) {
  const attrs = Object.entries(extra.data || {}).map(([k, v]) => `data-${k}="${esc(v)}"`).join(" ");
  const v = num(val, extra.def ?? min);
  return `<label title="${esc(extra.hint || (extra.def !== undefined ? "Duplo clique volta ao padrão" : ""))}"><span>${label}${extra.slow ? ' <span class="slow">· exporta mais devagar</span>' : ""}</span>` +
    `<input type="range" data-bind="${bind}" ${attrs} min="${min}" max="${max}" step="${step}" value="${v}"${extra.def !== undefined ? ` data-def="${extra.def}"` : ""}>` +
    `<input type="number" data-bind="${bind}" ${attrs} min="${min}" max="${max}" step="${step}" value="${+v.toFixed(3)}" aria-label="${esc(label)}"></label>`;
}
const optHtml = (list, cur) => list.map(([v, l]) => `<option value="${esc(v)}" ${String(cur) === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("");
/* Seção que abre e fecha; o editor lembra quais estavam abertas. */
function fold(key, title, html, open = false, badge = "") {
  const on = S.folds[key] ?? open;
  return `<details class="fold" data-fold="${key}" ${on ? "open" : ""}><summary>${title}${badge ? ` <small>${badge}</small>` : ""}</summary><div class="fold-body">${html}</div></details>`;
}
const seqName = () => { const sh = curShort(); return sh ? `${platLabel(sh.platform)}: ${sh.name}` : "Vídeo principal"; };

/* ---------------------------------------------------------- Automático */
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
  return `Duração final <b class="${ok ? "ok" : "warn"}">${fmt(total)}</b> · alvo ${target} · ${items.length} clipe${items.length === 1 ? "" : "s"}`;
}
function updateSummary() { for (const el of $$("[data-sum]")) el.innerHTML = summaryHtml(); }

function renderAuto() {
  const p = P(), a = S.auto, mode = modeInfo(a.mode);
  const fm = mode.formats.find(f => f.key === a.format) || mode.formats[0];
  const text = S.briefDraft ?? ((p.options || {}).brief || ""), br = p.brief_result;
  const caps = (p.captions_auto || {}).enabled;
  const joins = S.joinStyles[joinsCfg().style] || {};
  const steps = [
    ["clips", "Confira os clipes", `${(p.timeline || []).filter(c => c.enabled !== false).length} no vídeo principal`],
    ["trans", "Emendas e transições", `estilo ${esc(joins.label || "Suave")}`],
    ["captions", "Legendas", caps ? "automáticas ligadas" : (p.subtitles || []).length ? `${p.subtitles.length} no vídeo` : "desligadas"],
    ["shorts", "Cortes verticais", `${(p.shorts || []).length} corte(s)`],
    ["publish", "Título, descrição e capa", ""],
    ["export", "Exportar", `${(p.outputs || []).length} pronto(s)`],
  ];
  $("#tab-auto").innerHTML = `
    <h3>Pré-edição automática</h3>
    <p class="hint">O editor escolhe os lances, corta, corrige cor e som e monta os verticais. Mude aqui e refaça quando quiser.</p>
    <div class="seg full" id="autoMode">${S.modeList.map(m => `<button data-act="autoMode" data-v="${m.key}" class="${m.key === a.mode ? "on" : ""}" title="${esc(m.label)}">${esc(m.short_label || m.label)}</button>`).join("")}</div>
    <label class="field">Formato <select id="autoFmt">${mode.formats.map(f => `<option value="${f.key}" ${f.key === fm.key ? "selected" : ""}>${esc(f.label)} (${rangeLabel(f.min_s, f.max_s)})</option>`).join("")}</select></label>
    <p class="hint">${esc(fm.description || "")}</p>
    <label class="field">Duração do vídeo principal <input type="text" id="autoDur" value="${esc(a.duration)}" title="minutos:segundos"></label>
    <label class="field">O que você espera do vídeo?
      <textarea id="briefEdit" rows="3" maxlength="1000" placeholder="${esc(BRIEF_PH[a.mode] || BRIEF_PH.free)}">${esc(text)}</textarea></label>
    <button class="btn primary wide" data-act="briefRedo">${ico("auto")} Pré-editar</button>
    ${br && br.text ? `<div class="brief-out">${briefHtml(br, { suggest: false })}${br.claude ? `<div class="note">✦ Claude: ${esc(br.claude.reply || "")}</div>` : ""}</div>` : ""}
    ${(p.warnings || []).map(w => `<div class="warnbox">${esc(w)}</div>`).join("")}
    <h4>Próximos passos</h4>
    <div class="steps">${steps.map(([t, l, d], i) => `<button data-act="goTab" data-v="${t}"><i>${i + 1}</i><span>${l}</span><small>${d}</small></button>`).join("")}</div>`;
}

/* -------------------------------------------------------------- Clipes */
function clipMeta(c, i) {
  const fx = [];
  if (c.transition && c.transition !== "cut") fx.push(TR_LABEL[c.transition]);
  if (c.mute) fx.push("mudo"); else if (num(c.volume, 1) !== 1) fx.push(`som ${Math.round(num(c.volume, 1) * 100)}%`);
  if (!c.freeze && +c.speed !== 1) fx.push(`${+(+c.speed).toFixed(2)}x`);
  if (+c.zoom > 1.001) fx.push("zoom");
  if (lookFilter(c)) fx.push("cor");
  if (c.flip) fx.push("espelhado");
  const where = c.freeze ? "quadro parado" : c.media ? (isImageClip(c) ? "imagem" : "vídeo importado") : fmt(c.start, 0);
  return `${clipOutLen(c).toFixed(1)} s · ${where}${fx.length ? ` · ${esc(fx.join(" · "))}` : ""}${c.kind === "teaser" ? " · abertura" : ""}`;
}
/* Miniatura do clipe: um quadro do filme de análise, ou a imagem da mídia. */
function clipThumb(c, w = 54, h = 30) {
  const m = clipMedia(c), base = `/api/projects/${P().id}/media`;
  if (m) return m.thumb || m.kind === "image" ? `<i class="th" style="width:${w}px;height:${h}px;background:#000 center/cover url('${base}/library/${m.id}${m.kind === "image" ? "" : "?thumb=1"}')"></i>` : `<i class="th" style="width:${w}px;height:${h}px"></i>`;
  const fm = P().media && P().media.filmstrip;
  if (!fm) return `<i class="th" style="width:${w}px;height:${h}px"></i>`;
  const k = clamp(Math.floor(((c.fx_t ?? (c.start + c.end) / 2)) / fm.interval), 0, fm.count - 1), rows = Math.ceil(fm.count / fm.cols);
  return `<i class="th" style="width:${w}px;height:${h}px;background-image:url('${base}/filmstrip.jpg');background-size:${w * fm.cols}px ${h * rows}px;background-position:-${(k % fm.cols) * w}px -${Math.floor(k / fm.cols) * h}px"></i>`;
}
function renderClips() {
  const p = P(), list = curClips();
  const rows = list.map((c, i) => `<div class="clip-row ${c.enabled === false ? "off" : ""}" data-cid="${c.id}">
      <span class="handle" title="Arraste para mudar a ordem">⠿</span>
      <input type="checkbox" data-bind="clip.enabled" data-id="${c.id}" ${c.enabled !== false ? "checked" : ""} title="Usar este clipe" aria-label="Usar este clipe">
      <span class="thumb" style="--c:${clipColor(c)}">${clipThumb(c)}</span>
      <div class="info"><b>${i + 1}. ${esc(c.label || (c.media ? "Mídia" : "Clipe"))}</b><small data-meta="${c.id}">${clipMeta(c, i)}</small></div>
      <button class="x" data-act="del" data-cid="${c.id}" title="Apagar" aria-label="Apagar clipe">✕</button></div>`).join("");
  const markers = (p.markers || []).map((m, i) =>
    `<span class="chip"><a href="#" data-act="goMarker" data-t="${m}">${fmt(m)}</a><button class="x" data-act="delMarker" data-i="${i}" title="Remover" aria-label="Remover marcador">✕</button></span>`).join("");
  $("#tab-clips").innerHTML = `
    <h3>Clipes <small class="muted">${esc(seqName())}</small></h3>
    <div class="box small" data-sum>${summaryHtml()}</div>
    <div class="row gap">
      <button class="btn small" data-act="addClip" title="Um clipe de 3 s a partir do cursor da gravação original">+ Clipe da gravação</button>
      <button class="btn small" data-act="sort" title="Coloca os clipes na ordem em que aconteceram">Ordem do jogo</button>
      ${S.seq === "main" ? `<button class="btn small" data-act="toShort" title="Cria um corte vertical com o clipe selecionado">→ Vertical</button>` : ""}
    </div>
    <p class="hint">A ordem da lista é a ordem do vídeo: arraste para mudar. Clique num clipe para ver as opções dele à direita. <b>Ctrl</b> + clique marca vários.</p>
    <div class="clip-list" id="clipList">${rows || '<p class="hint">Nenhum clipe. Abra “Gravação inteira” embaixo e dê dois cliques onde quer um.</p>'}</div>
    <p class="hint legend"><span style="--c:${CLIP_COLORS.base}">normal</span><span style="--c:${CLIP_COLORS.slow}">lento</span><span style="--c:${CLIP_COLORS.fast}">acelerado</span><span style="--c:${CLIP_COLORS.teaser}">abertura</span><span style="--c:${CLIP_COLORS.freeze}">congelado</span><span style="--c:${CLIP_COLORS.media}">mídia</span></p>
    ${fold("markers", "Marcadores", `<p class="hint">Aperte <b>M</b> para marcar o momento do cursor. A pré-edição sempre inclui os momentos marcados.</p>
      <div class="chips">${markers || '<span class="muted small">Nenhum marcador.</span>'}</div>`, (p.markers || []).length > 0)}`;
}

/* ---------------------------------------------------------- Transições */
/* A emenda em foco: a do clipe selecionado ou a mais perto do cursor. */
function focusJoint() {
  const js = joints();
  if (!js.length) return null;
  const own = S.selKind === "clip" && js.find(it => it.clip.id === S.sel);
  if (own) return own;
  return js.reduce((b, it) => (Math.abs(it.o0 - S.T) < Math.abs(b.o0 - S.T) ? it : b));
}
function renderTrans() {
  const cfg = joinsCfg(), items = seqItems(), js = joints(), it = focusJoint();
  const cur = it ? (it.tin ? it.tin.kind : "cut") : "cut", n = it ? items.indexOf(it) : 0;
  const count = js.filter(k => k.tin).length;
  const styles = Object.entries(S.joinStyles).map(([k, s]) => `<button class="join-card ${k === cfg.style ? "on" : ""}" data-act="joinStyle" data-v="${k}"><b>${esc(s.label)}</b><small>${esc(s.hint)}</small></button>`).join("");
  const tiles = Object.entries(S.trGroups).map(([g, label]) => `<h4>${esc(label)}</h4><div class="tr-grid">${Object.values(S.transitions).filter(t => t.group === g).map(t =>
    `<button class="tr-tile ${t.id === cur ? "on" : ""}" data-act="pickTr" data-v="${t.id}" title="${esc(t.hint || t.label)}"><canvas width="120" height="68" data-tr="${t.id}"></canvas><span>${esc(t.label)}</span></button>`).join("")}</div>`).join("");
  $("#tab-trans").innerHTML = `
    <h3>Emendas do vídeo</h3>
    <p class="hint">Escolha um estilo e todos os ${js.length} cortes de <b>${esc(seqName())}</b> ficam suaves de uma vez. A duração do vídeo não muda.</p>
    <div class="join-cards">${styles}</div>
    <label class="check small"><input type="checkbox" id="trHand" ${S.trHand ? "checked" : ""}> Trocar também as transições que escolhi à mão</label>
    <div class="sliders">${sliderRow("joins.audio", "Mistura do som em cada corte (s)", 0, 1.5, 0.05, cfg.audio, { def: (S.joinStyles[cfg.style] || {}).audio ?? 0.35, hint: "O fim de um clipe se mistura com o começo do outro, mesmo no corte seco" })}</div>
    <h3>Uma emenda</h3>
    ${it ? `<div class="box joint"><div class="row gap nav"><button class="btn small icon" data-act="jointGo" data-v="-1" title="Emenda anterior" aria-label="Emenda anterior">‹</button>
        <span><b>Clipe ${n} → ${n + 1}</b><small class="muted">${fmt(it.o0)} · ${esc(TR_LABEL[cur])}</small></span>
        <button class="btn small icon" data-act="jointGo" data-v="1" title="Próxima emenda" aria-label="Próxima emenda">›</button>
        <span class="spacer"></span><button class="btn small" data-act="jointPlay">${ico("play")} Ouvir e ver</button></div>
        ${it.tin ? `<div class="sliders">${sliderRow("clip.transition_dur", "Duração (s)", 0.1, 2, 0.05, num(it.clip.transition_dur, TR_DEF[cur]), { def: TR_DEF[cur], data: { id: it.clip.id } })}</div>
          ${num(it.clip.transition_dur) > it.tin.d + 0.02 ? `<p class="hint">Neste clipe cabe até ${it.tin.d.toFixed(2)} s: ele é curto.</p>` : ""}` : ""}
        <button class="btn small" data-act="trAll" title="Usa esta mesma transição em todos os cortes">Usar em todos os cortes</button></div>
      <p class="hint">${count} de ${js.length} cortes têm transição. Passe o mouse para ver, clique para aplicar.</p>${tiles}`
      : '<p class="hint">Ainda não há cortes neste vídeo. Divida um clipe (S) ou acrescente outro.</p>'}`;
  drawTiles();
}
/* Miniaturas das transições, com os dois lados do corte de verdade quando dá. */
const tileA = newCanvas(), tileB = newCanvas();
function tileFrames() {
  const it = focusJoint(), items = seqItems(), prev = it ? items[items.indexOf(it) - 1] : null;
  const paint = (cv, clip, t, a, b, ch) => {
    const x = sized(cv, 120, 68);
    x.globalAlpha = 1;
    const m = clip ? clipMedia(clip) : null, im = m ? (m.kind === "image" ? libImage(m.id) : m.thumb ? libThumb(m.id) : null) : null;
    if (im) { x.drawImage(im, 0, 0, 120, 68); return; }
    if (clip && !m && S.film) {
      const f = S.film, k = clamp(Math.floor(t / f.interval), 0, f.count - 1);
      x.drawImage(f.img, (k % f.cols) * f.w, Math.floor(k / f.cols) * f.h, f.w, f.h, 0, 0, 120, 68);
      return;
    }
    const g = x.createLinearGradient(0, 0, 120, 68);
    g.addColorStop(0, a); g.addColorStop(1, b);
    x.fillStyle = g; x.fillRect(0, 0, 120, 68);
    x.fillStyle = "rgba(255,255,255,.85)"; x.font = "700 30px system-ui, sans-serif"; x.textAlign = "center"; x.textBaseline = "middle"; x.fillText(ch, 60, 36);
  };
  paint(tileA, prev && prev.clip, prev ? prev.clip.end : 0, "#24507c", "#0f2a44", "1");
  paint(tileB, it && it.clip, it ? it.clip.start : 0, "#8a5a1d", "#4b2c0a", "2");
}
function drawTile(cv, kind, p) {
  const x = cv.getContext("2d"), W = cv.width, H = cv.height;
  x.setTransform(1, 0, 0, 1, 0, 0);
  x.globalAlpha = 1;
  if (isDual(kind)) { drawTransition(x, kind, tileA, tileB, p, W, H); return; }
  if (kind === "flash") x.drawImage(p < 0.15 ? tileA : tileB, 0, 0, W, H);
  else x.drawImage(p < 0.5 ? tileA : tileB, 0, 0, W, H);
  if (kind === "cut") { if (p === 0.5) { x.drawImage(tileA, 0, 0, W / 2, H, 0, 0, W / 2, H); x.fillStyle = "#fff"; x.fillRect(W / 2 - 1, 0, 2, H); } return; }
  const al = kind === "flash" ? (p < 0.15 ? 0 : 1 - (p - 0.15) / 0.85) : 1 - Math.abs(p - 0.5) * 2;
  x.fillStyle = kind === "flash" ? `rgba(255,255,255,${al})` : `rgba(0,0,0,${al})`;
  x.fillRect(0, 0, W, H);
}
const TILE_REST = { black: 0.32, flash: 0.45, glitch: 0.4, pixel: 0.42, clock: 0.6 };
function drawTiles() {
  if (!$("#tab-trans canvas")) return;
  tileFrames();
  for (const cv of $$("#tab-trans canvas[data-tr]")) drawTile(cv, cv.dataset.tr, TILE_REST[cv.dataset.tr] ?? 0.5);
}
function hoverTile(cv) {
  if (S.tileOn === cv) return;
  const old = S.tileOn;
  S.tileOn = cv;
  if (old && old.isConnected) drawTile(old, old.dataset.tr, TILE_REST[old.dataset.tr] ?? 0.5);
  if (!cv) return;
  const t0 = performance.now();
  const tick = now => {
    if (S.tileOn !== cv || !cv.isConnected) return;
    const u = ((now - t0) % 1500) / 1500;
    drawTile(cv, cv.dataset.tr, clamp((u - 0.2) / 0.5, 0, 1) || 0.001);
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

/* --------------------------------------------------------------- Texto */
function renderText() {
  const lg = P().logo, list = [...seqTexts()].sort((a, b) => a.start - b.start);
  const presets = Object.entries(TEXT_PRESETS).map(([k, v]) => `<button class="btn" data-act="addText" data-k="${k}">+ ${v.label}</button>`).join("");
  let logo = `<label class="btn small file">Enviar logo (PNG transparente)<input type="file" accept=".png,.jpg,.jpeg,.webp" data-act="logoFile"></label>`;
  if (lg && lg.file) {
    logo = `<div class="row gap"><img class="logo-thumb" src="/api/projects/${P().id}/media/logo?v=${lg.v || 1}" alt="">
      <span class="small ell">${esc(lg.name || "logo")}</span><span class="spacer"></span>
      <button class="btn small" data-act="delLogo">Remover</button></div>
      <div class="sliders">
        <label class="check"><input type="checkbox" data-bind="logo.enabled" ${lg.enabled !== false ? "checked" : ""}> Mostrar o logo</label>
        <label class="sel-row">Posição <select data-bind="logo.pos">${optHtml(Object.entries(LOGO_POS_LABEL), lg.pos || "tr")}</select></label>
        ${sliderRow("logo.size", "Tamanho", 0.05, 0.35, 0.01, lg.size ?? 0.14, { def: 0.14 })}
        ${sliderRow("logo.opacity", "Opacidade", 0.1, 1, 0.05, lg.opacity ?? 0.85, { def: 0.85 })}
        <label class="check"><input type="checkbox" data-bind="logo.main" ${lg.main !== false ? "checked" : ""}> No vídeo principal</label>
        <label class="check"><input type="checkbox" data-bind="logo.shorts" ${lg.shorts !== false ? "checked" : ""}> Nos cortes verticais</label>
      </div>`;
  }
  $("#tab-text").innerHTML = `
    <h3>Textos <small class="muted">${esc(seqName())}</small></h3>
    <div class="grid2">${presets}</div>
    <p class="hint">Entra no ponto do cursor (atalho <b>T</b>). Arraste na prévia para posicionar; o canto azul muda o tamanho. As opções do texto ficam à direita.</p>
    <div class="list">${list.map(t => `<div class="item" data-act="selText" data-sid2="text:${t.id}" data-id="${t.id}"><b>${esc(textLines(t.text).join(" · ") || "(vazio)")}</b>
      <small>${fmt(t.start)} – ${fmt(t.end)}</small><button class="x" data-act="delText" data-id="${t.id}" title="Apagar" aria-label="Apagar texto">✕</button></div>`).join("") || '<p class="hint">Nenhum texto neste vídeo.</p>'}</div>
    ${fold("logo", "Logo / marca d'água", `<p class="hint">Fica no vídeo inteiro. No vertical, desvia dos botões do app.</p>${logo}`, !!(lg && lg.file))}`;
}

/* --------------------------------------------------------------- Mídia */
function renderMedia() {
  if (!tabOpen("media")) return;
  const lib = P().library || [], base = `/api/projects/${P().id}/media/library`;
  const uses = id => [P(), ...(P().shorts || [])].reduce((n, o) => n + [...(o.timeline || o.clips || []), ...(o.overlays || []), ...(o.sfx_marks || [])].filter(x => x.media === id).length, 0);
  const items = lib.map(m => {
    const vis = m.kind !== "audio", n = uses(m.id);
    return `<div class="lib-item"><div class="lib-top">
        ${vis ? `<img src="${base}/${m.id}${m.kind === "video" ? "?thumb=1" : ""}" alt="" loading="lazy">` : `<span class="lib-ic">${ico(m.voice ? "mic" : "audio")}</span>`}
        <div class="info"><b title="${esc(m.name)}">${esc(m.name)}</b><small>${m.kind === "image" ? "Imagem" : m.kind === "video" ? "Vídeo" : m.voice ? "Narração" : "Som"}${m.duration ? ` · ${fmt(m.duration)}` : ""}${n ? ` · usado ${n}x` : ""}</small></div>
        <button class="x" data-act="libDel" data-id="${m.id}" title="Apagar da biblioteca" aria-label="Apagar mídia">✕</button></div>
      <div class="lib-acts">${vis ? `<button class="btn small" data-act="libAdd" data-id="${m.id}" data-v="start" title="Como abertura do vídeo">No início</button>
        <button class="btn small" data-act="libAdd" data-id="${m.id}" data-v="cursor" title="Entre os clipes, no ponto do cursor">No cursor</button>
        <button class="btn small" data-act="libAdd" data-id="${m.id}" data-v="end" title="Como encerramento do vídeo">No fim</button>` : `<button class="btn small" data-act="libSound" data-id="${m.id}">Pôr no cursor</button>`}
        ${m.kind === "image" ? `<button class="btn small" data-act="libOver" data-id="${m.id}" title="Fica por cima da jogada, sem parar o vídeo">Por cima do vídeo</button>` : ""}</div></div>`;
  }).join("");
  $("#tab-media").innerHTML = `
    <h3>Sua mídia</h3>
    <div class="grid2">
      <label class="btn file">${ico("media")} Importar<input type="file" multiple accept="video/*,image/*,audio/*,.mkv,.mp3,.wav,.m4a,.ogg,.flac,.opus" data-act="libFile"></label>
      <button class="btn ${S.rec ? "danger" : ""}" data-act="narrate">${ico("mic")} ${S.rec ? "Parar" : "Gravar narração"}</button>
    </div>
    <p class="hint">Intro, encerramento, imagens, memes e sons. Também dá para arrastar arquivos para cá. A narração grava enquanto a prévia toca, e o som do jogo abaixa sozinho.</p>
    ${S.libBusy ? '<div class="box row gap"><span class="spinner mini"></span> Preparando a mídia…</div>' : ""}
    <div id="libJob"></div>
    <div class="lib">${items || '<p class="hint">Nada importado ainda.</p>'}</div>`;
  renderJobs();
}

/* ------------------------------------------------------------ Esconder */
function renderHide() {
  const list = P().masks || [];
  const areas = Object.entries(S.hideAreas).filter(([k]) => k !== "area").map(([k, a]) =>
    `<button class="btn ${list.some(m => m.label === k) ? "on" : ""}" data-act="maskAdd" data-v="${k}">${esc(a.label.replace(/^./, x => x.toUpperCase()))}</button>`).join("");
  $("#tab-hide").innerHTML = `
    <h3>Esconder uma área</h3>
    <p class="hint">Cobre chat, nick, notificação ou qualquer canto da gravação, no vídeo principal e nos verticais.</p>
    <div class="grid2">${areas}<button class="btn primary" data-act="maskDraw">Desenhar na prévia</button></div>
    <div class="list">${list.map((m, i) => `<div class="item ${m.enabled === false ? "off" : ""}" data-act="selMask" data-sid2="mask:${m.id}" data-id="${m.id}">
      <input type="checkbox" data-bind="mask.enabled" data-id="${m.id}" ${m.enabled !== false ? "checked" : ""} title="Usar" aria-label="Usar esta área"><b>${esc(maskName(m, i))}</b>
      <small>${MASK_KIND_LABEL[m.kind] || ""} · ${m.start == null ? "vídeo todo" : `${fmt(m.start, 0)}–${fmt(m.end, 0)}`}</small>
      <button class="x" data-act="maskDel" data-id="${m.id}" title="Apagar" aria-label="Apagar área">✕</button></div>`).join("") || '<p class="hint">Nenhuma área escondida.</p>'}</div>`;
}

/* ----------------------------------------------------------------- Cor */
const COLOR_PRESETS = { auto: "Automático", neutral: "Só correção", vivid: "Vivo", punchy: "Contraste forte", soft: "Suave" };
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
  const p = P(), c = { ...S.neutral, ...(p.color || {}) }, n = S.neutral, lut = p.lut;
  const sl = (k, label, min, max, step, slow) => sliderRow(`color.${k}`, label, min, max, step, c[k], { def: n[k], slow });
  $("#tab-color").innerHTML = `
    <h3>Cor do vídeo todo</h3>
    <div class="grid2">${Object.entries(COLOR_PRESETS).map(([k, v]) => `<button class="btn" data-act="cpreset" data-k="${k}">${v}</button>`).join("")}</div>
    <p class="hint">A pré-edição já corrigiu luz e cor. Segure <b>Antes</b> (ou C) para comparar; duplo clique num controle volta ao neutro. Para mudar um clipe só, selecione ele e use <b>Cor</b> à direita.</p>
    <div class="sliders">
      ${sl("brightness", "Brilho", -0.3, 0.3, 0.005)}
      ${sl("contrast", "Contraste", 0.5, 1.8, 0.01)}
      ${sl("saturation", "Saturação", 0, 2.5, 0.01)}
      ${sl("temperature", "Temperatura (frio ↔ quente)", -1, 1, 0.02, true)}
      ${sl("sharpen", "Nitidez", 0, 1.5, 0.05)}
    </div>
    ${fold("color2", "Ajuste fino", `<div class="sliders">
      ${sl("gamma", "Meios-tons (gama)", 0.5, 2, 0.01)}
      ${sl("black", "Preto (níveis)", 0, 0.3, 0.005)}
      ${sl("white", "Branco (níveis)", 0.6, 1, 0.005)}
      ${sl("vibrance", "Vibrance", -1, 1.5, 0.05, true)}
      ${sl("tint", "Tom (verde ↔ magenta)", -1, 1, 0.02, true)}</div>`)}
    ${fold("lut", "LUT (.cube)", lut ? `<div class="small"><b>${esc(lut.name)}</b> · ${lut.size}³</div><div class="sliders">
        <label class="check"><input type="checkbox" data-bind="color.lut" ${c.lut ? "checked" : ""}> Usar a LUT</label>
        ${sliderRow("color.lut_mix", "Intensidade da LUT", 0, 1, 0.01, c.lut_mix ?? 1, { def: 1 })}</div>
        <div class="row gap"><button class="btn small danger" data-act="delLut">Remover LUT</button></div>
        <p class="hint">A LUT não aparece na prévia ao vivo: confira com <b>Quadro exato</b> (E).</p>`
      : `<label class="btn small file">Enviar LUT .cube<input type="file" accept=".cube" data-act="lutFile"></label>
         <p class="hint">Use uma LUT para vídeo Rec.709 (as de "log" deixam o jogo estranho).</p>`, !!lut)}
    <p class="hint">A prévia de cor é aproximada; o arquivo final usa os filtros do FFmpeg. ${CAN_FILTER ? "" : "<b>Este navegador não mostra a cor na prévia</b>: use Quadro exato."}</p>`;
}

/* --------------------------------------------------------------- Áudio */
function renderAudio() {
  const p = P(), a = p.audio || {}, tracks = a.tracks || [], m = p.music;
  const sl = (k, label, min, max, step, def) => sliderRow(`audio.${k}`, label, min, max, step, a[k] ?? def, { def });
  const trackHtml = tracks.map((t, i) => `<div class="track">
      <span class="tname" title="${esc(t.title)}">Faixa ${t.index + 1}: ${esc(t.title || "")}</span>
      <select data-bind="track.role" data-idx="${i}">${optHtml([["game", "Jogo"], ["voice", "Voz (microfone)"], ["off", "Desligada"]], t.role)}</select>
      <div class="tctl">
        <label>Volume <input type="range" data-bind="track.volume" data-idx="${i}" min="0" max="2" step="0.05" value="${num(t.volume, 1)}"></label>
        <label>Canais <select data-bind="track.mono_fix" data-t="nullstr" data-idx="${i}">${optHtml([["", "Normal (estéreo)"], ["left", "Só o esquerdo → centro"], ["right", "Só o direito → centro"]], t.mono_fix || "")}</select></label>
      </div></div>`).join("");
  const music = m ? `<div class="small"><b>${esc(m.name)}</b> <span class="muted">${m.bpm ? `${Math.round(m.bpm)} BPM · ` : ""}${m.drop != null ? `drop em ${fmt(m.drop)} · ` : ""}${fmt(m.duration || 0, 0)}</span></div>
      <div class="sliders">
        ${sl("music_volume", "Volume da música", 0, 1, 0.01, 0.22)}
        ${sl("ducking", "Abaixar a música sob a voz e o jogo", 0, 2, 0.05, 1)}
        ${sliderRow("audio.music_offset", "Começar a música em (s)", 0, Math.max(1, Math.floor(m.duration || 1)), 0.1, num(a.music_offset))}
      </div>
      <div class="row gap">
        <button class="btn small" data-act="beat" title="Move o fim dos clipes para cair na batida">Cortes na batida</button>
        <label class="btn small file">Trocar<input type="file" accept="audio/*,.mp3,.wav,.m4a,.ogg,.flac,.opus" data-act="musicFile"></label><button class="btn small danger" data-act="delMusic">Remover</button></div>`
    : `<label class="btn file">${ico("audio")} Adicionar música<input type="file" accept="audio/*,.mp3,.wav,.m4a,.ogg,.flac,.opus" data-act="musicFile"></label>
      <p class="hint">Use música livre de direitos (biblioteca do YouTube ou sons do próprio app): música com dono pode bloquear ou desmonetizar o vídeo.</p>`;
  $("#tab-audio").innerHTML = `
    <h3>Volumes</h3>
    <div class="sliders">
      ${sl("game_volume", "Jogo", 0, 2, 0.05, 1)}
      ${sl("voice_volume", "Voz", 0, 2, 0.05, 1)}
    </div>
    <h3>Música</h3>
    ${music}
    <h3>Efeitos sonoros</h3>
    ${sfxHtml()}
    ${fold("tracks", "Faixas da gravação", (tracks.length ? trackHtml : '<p class="hint">O vídeo não tem áudio.</p>') +
      (tracks.length > 1 ? '<p class="hint">Detectadas sozinhas (jogo × microfone). Confira se está certo.</p>' : ""), tracks.length > 1)}
    ${fold("audio2", "Ajuste fino do som", `<div class="sliders">
      ${sl("voice_enhance", "Tratamento da voz (ruído, sibilância)", 0, 2, 0.05, 1)}
      ${sl("compressor", "Compressor (segura tiros e explosões)", 0, 2, 0.05, 1)}
      ${sl("highpass", "Corte de graves (Hz)", 0, 200, 5, 30)}
      ${sl("sfx", "Efeitos automáticos nas câmeras lentas", 0, 2, 0.05, 0)}
      ${sl("fade_in", "Som entra em (s)", 0, 5, 0.05, 0.15)}
      ${sl("fade_out", "Som some em (s)", 0, 10, 0.1, 1)}
      ${sl("loudness", "Volume final do vídeo principal (LUFS)", -24, -8, 0.5, -14)}
      ${sl("short_loudness", "Volume final dos verticais (LUFS)", -24, -8, 0.5, -14)}
    </div><p class="hint">−14 LUFS é o nível que YouTube, TikTok e Instagram usam: acima disso o app abaixa sozinho.</p>`)}`;
}
function sfxHtml() {
  const chips = Object.keys(S.sfx || {}).map(k => `<span class="sfx-chip"><button data-act="sfxHear" data-v="${k}" title="Ouvir" aria-label="Ouvir ${esc(sfxLabel(k))}">▶</button><button data-act="addSfx" data-v="${k}" title="Colocar no cursor">${esc(sfxLabel(k))}</button></span>`).join("");
  const rows = seqSfx().map(m => `<div class="item" data-act="sfxGo" data-sid2="sfx:${m.id}" data-id="${m.id}"><b>${esc(markLabel(m))}</b><small>${fmt(m.t)}</small>
      <button class="x" data-act="delSfx" data-id="${m.id}" title="Apagar" aria-label="Apagar som">✕</button></div>`).join("");
  return `<div class="sfx-chips">${chips}</div><p class="hint">▶ ouve; o nome coloca no cursor de <b>${esc(seqName())}</b>. Para o seu próprio som, use a aba Mídia.</p><div class="list">${rows}</div>`;
}

/* ----------------------------------------------------------- Verticais */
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
    <h3>Cortes verticais</h3>
    <p class="hint">Clique num corte para abrir: a prévia e a linha do tempo passam a mostrar ele. Todos abrem no lance e desviam dos botões do app.</p>
    ${S.seq !== "main" ? `<button class="btn small" data-act="seqMain">← Voltar ao vídeo principal</button>` : ""}
    ${groups}
    <div class="row gap"><button class="btn small" data-act="toShort">+ Novo corte do clipe do cursor</button></div>
    ${fold("regen", "Refazer os cortes", `<div class="row gap">
      <label class="small muted">Por plataforma <input type="number" id="shortsCount" min="0" max="8" value="${pref.count}" style="width:52px"></label>
      <label class="small check"><input type="checkbox" id="shortsT60" ${pref.tiktok60 ? "checked" : ""}> + compilado 1 min</label></div>
      <button class="btn small" data-act="regenShorts">Gerar de novo</button><p class="hint">Troca os cortes atuais por outros, escolhidos de novo a partir da análise.</p>`)}`;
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
      <div class="full row gap"><span class="muted small">Capa em ${fmt(s.cover_t || 0)}</span><button class="btn small" data-act="coverHere" data-sid="${s.id}">Usar o quadro atual</button></div>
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
    <h3>Legendas em português</h3>
    ${!info.captions ? '<div class="warnbox">Legendas automáticas não estão instaladas neste servidor (pacote <b>faster-whisper</b>). Veja o README.</div>' : ""}
    <label class="check"><input type="checkbox" id="capAuto" data-act="capAuto" ${auto.enabled ? "checked" : ""} ${info.captions ? "" : "disabled"}>
      <b>Automáticas: acompanham cada corte</b></label>
    <p class="hint">O editor transcreve só a fala que entra no vídeo. Se você corrigir uma legenda à mão, ela fica como você deixou.</p>
    <div class="row gap"><button class="btn primary" data-act="genCaps" ${info.captions ? "" : "disabled"}>${subs.length || (p.shorts || []).some(s => (s.captions || []).length) ? "Gerar de novo agora" : "Gerar legendas"}</button></div>
    <div id="capJob"></div>
    <div class="box" id="capStates">${capStatesHtml()}</div>
    ${fold("cap2", "Idioma e qualidade", `<div class="row gap">
      <label class="small muted">Idioma da fala <select id="capLang" data-act="capLang">${optHtml(Object.entries(langs), auto.language || "pt")}</select></label>
      <label class="small muted">Modelo <select id="capModel">${optHtml(models.map(m => [m, m]), info.whisper_model)}</select></label></div>
      <label class="check small"><input type="checkbox" id="capShorts" checked> Gerar nos cortes verticais (gravadas no vídeo)</label>
      <label class="check small"><input type="checkbox" id="capMain" checked> Gerar no vídeo principal (arquivo .srt)</label>
      <p class="hint"><b>small</b> é o melhor custo-benefício sem placa de vídeo; <b>medium</b> erra menos e demora mais. Microfone em faixa separada? Marque como Voz em Áudio.</p>`)}
    <h3>Texto do vídeo principal</h3>
    ${subs.length ? `<div class="row gap"><a class="btn small" href="/api/projects/${p.id}/subtitles.srt">Baixar .srt</a>
        <label class="check small"><input type="checkbox" data-bind="export.burn_captions" ${exportCfg().burn_captions ? "checked" : ""}> Gravar no vídeo</label></div>
        <div class="cap-list">${rows}</div>`
      : `<p class="hint">${auto.enabled && info.captions ? "Ainda sem fala transcrita no vídeo principal." : "Ainda sem legendas."}</p>`}
    <p class="hint">No YouTube, envie o .srt como legenda: ajuda na busca. As legendas dos verticais ficam em cada corte, na aba Verticais.</p>`;
  renderJobs();
}

/* Estado de cada legenda: automática (acompanha as edições), editada à mão ou manual. */
function capStatesHtml() {
  const p = P(), auto = p.captions_auto || {};
  const state = (label, edited, sid, n) => `<div class="cap-state"><span>${esc(label)}</span><span class="muted">${n ? `${n} legenda${n === 1 ? "" : "s"}` : "sem legendas"}</span>` +
    (!auto.enabled ? (n ? '<span class="tag">manual</span>' : "")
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
  if (S.tab === "captions" || S.tab === "shorts") renderTab();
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
      <div class="titles">${yt.titles.map((t, i) => `<label><span style="flex:1">${esc(t)}</span><button class="x" data-copy="${esc(t)}" title="Copiar" aria-label="Copiar título">⧉</button></label>`).join("")}</div>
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
    <h3>Textos para publicar</h3>
    <div class="row gap"><button class="btn primary" data-act="loadPublish">${pub ? "Atualizar textos" : "Gerar textos"}</button></div>
    ${body}
    <h3>Thumbnails e capas</h3>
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
    <h3>O que exportar</h3>
    <div class="exp-targets">${targets.map(([id, l]) => `<label><input type="checkbox" data-exp="${id}" ${S.expSel.has(id) ? "checked" : ""}> ${esc(l)}</label>`).join("")}</div>
    <div class="sliders"><label class="sel-row">Qualidade ${opt("quality", [["rapida", "Rápida (rascunho)"], ["alta", "Alta (recomendada)"], ["maxima", "Máxima (mais lenta)"]])}</label></div>
    <div class="grid2"><button class="btn primary" data-act="exportSel">${ico("export")} Exportar</button><button class="btn" data-act="exportAll">Exportar tudo</button></div>
    <p class="hint">Sai em MP4 pronto para postar, com o som já em −14 LUFS. O .srt vai junto.</p>
    <div id="jobsList"></div>
    <h3>Arquivos prontos</h3>
    <div class="outputs">${outs || '<p class="hint">Nada exportado ainda.</p>'}</div>
    ${fold("export2", "Configurações do vídeo", `<div class="sliders">
      <label class="sel-row">Resolução do vídeo principal ${opt("resolution", [["auto", "Automática (pela gravação)"], ["720", "720p"], ["1080", "1080p"], ["1440", "1440p (mais nitidez no YouTube)"], ["2160", "4K"]])}</label>
      <label class="sel-row">Quadros por segundo ${opt("fps", [["auto", "Automático (igual à gravação, até 60)"], ["30", "30"], ["60", "60"], ["24", "24"], ["25", "25"], ["50", "50"]])}</label>
      <label class="sel-row">Gravação fora de 16:9 ${opt("fit", [["auto", "Automático"], ["fill", "Preencher (corta as bordas)"], ["fit", "Caber (barras pretas)"], ["stretch", "Esticar"]])}</label>
      <label class="sel-row">Câmera lenta ${opt("smoothing", [["blend", "Suave (mistura quadros)"], ["optical", "Interpolada (mais fluida, bem mais lenta)"], ["off", "Sem suavização"]])}</label>
      <label class="sel-row">Som na câmera lenta ${opt("slowmo_audio", [["pitch", "Grave (efeito câmera lenta)"], ["tempo", "Tom normal"]])}</label>
      <label class="sel-row">Codificador ${opt("encoder", [["auto", `Automático (${esc(enc0)})`], ["libx264", "CPU (x264)"], ["h264_nvenc", "NVIDIA (NVENC)"], ["h264_qsv", "Intel (Quick Sync)"], ["h264_videotoolbox", "Apple (VideoToolbox)"]])}</label>
      ${sliderRow("export.end_screen", "Espaço no fim para a tela final do YouTube (s)", 0, 20, 1, ex.end_screen, { def: 0 })}
      ${sliderRow("export.fade_out_video", "Escurecer no fim (s)", 0, 5, 0.1, ex.fade_out_video, { def: 0.5 })}
      <label class="check"><input type="checkbox" data-bind="export.burn_captions" ${ex.burn_captions ? "checked" : ""}> Gravar as legendas no vídeo principal</label>
    </div>`)}`;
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
  set("libJob", by("library"));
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
        else if (j.status === "done") { if (j.kind !== "library") toast(`${j.label}: pronto.`); }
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
  const a = document.activeElement;
  if (!(a && a.dataset && (a.dataset.cap !== undefined || a.dataset.mcap !== undefined))) renderTab();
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

/* ------------------------------------------------- painel do selecionado */
const SPEEDS = [0.25, 0.5, 0.75, 1, 1.5, 2, 4];
const FLIP_LABEL = { "": "Normal", h: "Espelhar na horizontal", v: "Espelhar na vertical", hv: "Virar nos dois" };
const speedChips = (cur, act, extra = "") => `<div class="chipset">${SPEEDS.map(s => `<button data-act="${act}" ${extra} data-v="${s}" class="${Math.abs(cur - s) < 1e-3 ? "on" : ""}">${String(s).replace(".", ",")}x</button>`).join("")}</div>`;
const inspHead = (icon, title, sub = "") => `<div class="insp-head">${ico(icon)}<div><b>${title}</b>${sub ? `<small>${sub}</small>` : ""}</div><button class="x" data-act="unselect" title="Fechar (Esc)" aria-label="Tirar a seleção">✕</button></div>`;

function renderInspector() {
  const el = $("#inspector");
  if (!el || !P()) return;
  if (P().status !== "ready") { el.innerHTML = ""; return; }
  const y = el.scrollTop, kind = S.selKind;
  const pick = (list, id) => (list || []).find(x => x.id === id);
  const t = kind === "text" && pick(seqTexts(), S.selText), s = kind === "sfx" && pick(seqSfx(), S.selSfx);
  const o = kind === "overlay" && pick(seqOverlays(), S.selOv), m = kind === "mask" && pick(P().masks, S.selMask);
  el.innerHTML = t ? inspText(t) : s ? inspSfx(s) : o ? inspOverlay(o) : m ? inspMask(m)
    : kind === "clip" && S.multi.size > 1 ? inspMulti() : kind === "clip" && selClip() ? inspClip(selClip()) : inspNone();
  el.classList.toggle("empty", !kind);
  const key = `${kind}:${S.sel || S.selText || S.selSfx || S.selOv || S.selMask}`;
  el.scrollTop = key === S.inspKey ? y : 0;
  S.inspKey = key;
}

function inspNone() {
  const j = S.joinStyles[joinsCfg().style] || {}, caps = (P().captions_auto || {}).enabled;
  return `<div class="insp-none"><b>${esc(seqName())}</b><div class="small" data-sum>${summaryHtml()}</div>
    <p class="hint">Clique num clipe, texto, som ou numa emenda para ver as opções dele aqui.</p>
    <button class="line" data-act="goTab" data-v="trans"><span>Emendas</span><b>${esc(j.label || "")}</b></button>
    <button class="line" data-act="goTab" data-v="color"><span>Cor</span><b>do vídeo todo</b></button>
    <button class="line" data-act="goTab" data-v="audio"><span>Música</span><b>${P().music ? esc(P().music.name) : "nenhuma"}</b></button>
    <button class="line" data-act="goTab" data-v="captions"><span>Legendas</span><b>${caps ? "automáticas" : "manuais"}</b></button>
    <button class="line" data-act="help"><span>Atalhos do teclado</span><b>?</b></button></div>`;
}

const timeField = (bind, id, label, v, act) => `<label>${label}<span class="tin"><input type="text" data-bind="${bind}" data-t="time" data-id="${id}" value="${fmt(v, 2)}"><button class="btn small" data-act="${act}" data-id="${id}" title="Usar o ponto do cursor" aria-label="${label}: usar o cursor">⌖</button></span></label>`;

function inspClip(c) {
  const list = curClips(), i = list.indexOf(c), d = { data: { id: c.id } }, img = isImageClip(c), still = img || !!c.freeze;
  const items = seqItems(), it = items.find(k => k.clip === c), n = items.indexOf(it);
  const canJoin = n > 0 && !flows(items[n - 1], it), tr = c.transition || "cut", tin = it && it.tin;
  const tempo = c.freeze ? `<div class="grid2">${timeField("clip.start", c.id, "Quadro em", c.start, "clipIn")}</div>
      <div class="sliders">${sliderRow("clip.hold", "Fica na tela (s)", 0.1, 10, 0.1, freezeHold(c), { def: 1.5, ...d })}</div>`
    : img ? `<div class="sliders">${sliderRow("clip.end", "Fica na tela (s)", 0.2, IMAGE_MAX, 0.1, c.end, { def: 3, ...d })}</div>`
      : `<div class="grid2">${timeField("clip.start", c.id, "Início", c.start, "clipIn")}${timeField("clip.end", c.id, "Fim", c.end, "clipOut")}</div>
        <p class="hint">Tempos da ${c.media ? "mídia" : "gravação original"}. Também dá para arrastar as bordas do clipe na linha do tempo.</p>`;
  const speed = still ? "" : fold("i-speed", "Velocidade", `${speedChips(+c.speed, "clipSpeed", `data-id="${c.id}"`)}<div class="sliders">
      ${sliderRow("clip.speed", "Velocidade (abaixo de 1 = câmera lenta)", 0.1, 8, 0.05, c.speed, { def: 1, ...d })}
      ${sliderRow("clip.ramp", "Entrada e saída graduais (s)", 0, 2, 0.05, c.ramp, { def: 0, ...d })}</div>`, true, +c.speed !== 1 ? `${+(+c.speed).toFixed(2)}x` : "");
  const zoom = fold("i-zoom", "Zoom e posição", `<div class="sliders">
      ${sliderRow("clip.zoom", "Zoom", 1, 3, 0.01, c.zoom, { def: 1, ...d })}
      ${sliderRow("clip.zoom_ease", c.freeze ? "Tempo do zoom (s, 0 = automático)" : "Tempo para aproximar (s)", 0, 5, 0.02, num(c.zoom_ease, 0.12), { def: 0.12, ...d })}</div>
      <button class="btn small" data-act="pickZoom" data-cid="${c.id}" title="Depois clique na prévia">⌖ Escolher o ponto na imagem</button>
      <label class="field">Espelhar <select data-bind="clip.flip" data-id="${c.id}">${optHtml(Object.entries(FLIP_LABEL), c.flip || "")}</select></label>`,
    +c.zoom > 1.001 || !!c.flip, +c.zoom > 1.001 ? `${(+c.zoom).toFixed(2)}x` : "");
  const trans = fold("i-trans", "Transição de entrada", n === 0
    ? `<label class="field">Começo do vídeo <select data-bind="clip.transition" data-id="${c.id}">${optHtml([["cut", "Direto"], ["black", "Abrir do preto"], ["flash", "Abrir com flash"]], tr)}</select></label>`
    : canJoin ? `<label class="field">Efeito <select data-bind="clip.transition" data-id="${c.id}">${Object.entries(S.trGroups).map(([g, l]) => `<optgroup label="${esc(l)}">${optHtml(Object.values(S.transitions).filter(t => t.group === g).map(t => [t.id, t.label]), tr)}</optgroup>`).join("")}</select></label>
        ${tin ? `<div class="sliders">${sliderRow("clip.transition_dur", "Duração (s)", 0.1, 2, 0.05, num(c.transition_dur, TR_DEF[tr]), { def: TR_DEF[tr], ...d })}</div>` : ""}
        <div class="row gap"><button class="btn small" data-act="jointPlay">${ico("play")} Ver</button><button class="btn small" data-act="goTab" data-v="trans">Todas as transições</button></div>`
      : '<p class="hint">Este clipe continua o anterior sem corte: não precisa de transição.</p>', canJoin, tr !== "cut" ? esc(TR_LABEL[tr]) : "");
  const cor = fold("i-color", "Cor deste clipe", `<div class="sliders">
      ${sliderRow("clip.bright", "Brilho", -0.5, 0.5, 0.01, c.bright, { def: 0, ...d })}
      ${sliderRow("clip.contrast", "Contraste", 0.4, 2, 0.01, c.contrast, { def: 1, ...d })}
      ${sliderRow("clip.sat", "Saturação (0 = preto e branco)", 0, 3, 0.01, c.sat, { def: 1, ...d })}</div>`, !!lookFilter(c), lookFilter(c) ? "alterada" : "");
  const som = still ? "" : fold("i-sound", "Som deste clipe", `<label class="check"><input type="checkbox" data-bind="clip.mute" data-id="${c.id}" ${c.mute ? "checked" : ""}> Sem som</label>
      <div class="sliders">
      ${sliderRow("clip.volume", "Volume", 0, 2, 0.05, num(c.volume, 1), { def: 1, ...d })}
      ${sliderRow("clip.fade_in", "Som entra aos poucos (s)", 0, 5, 0.05, num(c.fade_in), { def: 0, ...d })}
      ${sliderRow("clip.fade_out", "Som some aos poucos (s)", 0, 5, 0.05, num(c.fade_out), { def: 0, ...d })}</div>`,
    !!c.mute || num(c.volume, 1) !== 1 || !!c.fade_in || !!c.fade_out, c.mute ? "mudo" : "");
  return `${inspHead(c.media ? "media" : "clips", `Clipe ${i + 1}`, `${clipOutLen(c).toFixed(1)} s no vídeo${it ? ` · entra em ${fmt(it.o0)}` : " · desligado"}`)}
    <div class="insp-body">
      <label class="field">Nome <input type="text" data-bind="clip.label" data-id="${c.id}" value="${esc(c.label)}" placeholder="Clipe ${i + 1}" maxlength="80"></label>
      ${fold("i-time", "Tempo", tempo, true)}${speed}${zoom}${trans}${cor}${som}
      <div class="insp-acts">
        ${still ? "" : `<button class="btn small" data-act="impact" data-cid="${c.id}" title="Câmera lenta com rampa e zoom no lance">${ico("bolt")} Impacto</button><button class="btn small" data-act="replay" title="Repete o lance do cursor em câmera lenta">${ico("replay")} Replay</button>`}
        <button class="btn small" data-act="copyFx" title="Velocidade, zoom, cor e som (Ctrl+Shift+C)">Copiar efeitos</button>
        <button class="btn small" data-act="pasteFx" title="Ctrl+Shift+V" ${S.fxClip ? "" : "disabled"}>Colar efeitos</button>
        <button class="btn small" data-act="clearfx">Tirar efeitos</button>
        <button class="btn small" data-act="dup">${ico("dup")} Duplicar</button>
        ${S.seq === "main" && !c.media ? `<button class="btn small" data-act="toShort" data-cid="${c.id}">${ico("shorts")} Virar vertical</button>` : ""}
        <button class="btn small" data-act="toggleClip">${c.enabled === false ? "Ligar" : "Desligar"}</button>
        <button class="btn small danger" data-act="delSel">${ico("trash")} Apagar</button>
      </div></div>`;
}

function inspMulti() {
  const cs = selClips(), len = cs.reduce((a, c) => a + (c.enabled === false ? 0 : clipOutLen(c)), 0), one = k => (cs.every(c => c[k] === cs[0][k]) ? cs[0][k] : undefined);
  return `${inspHead("clips", `${cs.length} clipes`, `${fmt(len)} no total`)}
    <div class="insp-body"><p class="hint">O que você mudar aqui vale para todos os marcados.</p>
      <h4>Velocidade</h4>${speedChips(num(one("speed"), -1), "clipsSpeed")}
      <h4>Transição de entrada</h4><select data-act="clipsTr" class="wide"><option value="">Escolher…</option>${optHtml(Object.values(S.transitions).map(t => [t.id, t.label]), "")}</select>
      <div class="sliders" style="margin-top:10px">
        ${sliderRow("clips.volume", "Volume do som", 0, 2, 0.05, num(one("volume"), 1), { def: 1 })}
        ${sliderRow("clips.zoom", "Zoom", 1, 3, 0.01, num(one("zoom"), 1), { def: 1 })}
        ${sliderRow("clips.bright", "Brilho", -0.5, 0.5, 0.01, num(one("bright"), 0), { def: 0 })}
        ${sliderRow("clips.contrast", "Contraste", 0.4, 2, 0.01, num(one("contrast"), 1), { def: 1 })}
        ${sliderRow("clips.sat", "Saturação", 0, 3, 0.01, num(one("sat"), 1), { def: 1 })}
      </div>
      <div class="insp-acts">
        <button class="btn small" data-act="pasteFx" ${S.fxClip ? "" : "disabled"}>Colar efeitos</button>
        <button class="btn small" data-act="clearfx">Tirar efeitos</button>
        <button class="btn small" data-act="dup">${ico("dup")} Duplicar</button>
        <button class="btn small" data-act="toggleClip">Ligar / desligar</button>
        <button class="btn small danger" data-act="delSel">${ico("trash")} Apagar ${cs.length}</button>
      </div></div>`;
}

function inspText(t) {
  const d = { data: { id: t.id } };
  return `${inspHead("text", "Texto", `${fmt(t.start)} – ${fmt(t.end)}`)}
    <div class="insp-body">
      <label class="field">Texto (Enter quebra a linha) <textarea rows="2" data-bind="text.text" data-id="${t.id}" maxlength="200">${esc(t.text)}</textarea></label>
      <div class="grid2">${timeField("text.start", t.id, "Aparece em", t.start, "markIn")}${timeField("text.end", t.id, "Some em", t.end, "markOut")}</div>
      <div class="grid2">
        <label class="field">Estilo <select data-bind="text.style" data-id="${t.id}">${optHtml(Object.entries(TEXT_STYLE_LABEL), t.style)}</select></label>
        <label class="field">Animação <select data-bind="text.anim" data-id="${t.id}">${optHtml(Object.entries(TEXT_ANIM_LABEL), t.anim)}</select></label>
        <label class="field">Cor <input type="color" data-bind="text.color" data-id="${t.id}" value="${esc(t.color || "#FFFFFF")}"></label>
        <label class="field">Cor da caixa <input type="color" data-bind="text.box_color" data-id="${t.id}" value="${esc(t.box_color || "#000000")}" ${t.style === "box" ? "" : "disabled"}></label>
      </div>
      <div class="sliders">${sliderRow("text.size", "Tamanho", 0.03, 0.2, 0.005, t.size, { def: 0.08, ...d })}
        ${sliderRow("text.x", "Posição horizontal", 0, 1, 0.01, t.x, { def: 0.5, ...d })}
        ${sliderRow("text.y", "Posição vertical", 0, 1, 0.01, t.y, { def: 0.5, ...d })}</div>
      <div class="chipset"><button data-act="textPos" data-id="${t.id}" data-v="0.18">Topo</button><button data-act="textPos" data-id="${t.id}" data-v="0.5">Centro</button><button data-act="textPos" data-id="${t.id}" data-v="${curShort() ? 0.7 : 0.85}">Base</button></div>
      <div class="insp-acts"><button class="btn small" data-act="dupText" data-id="${t.id}">${ico("dup")} Duplicar</button>
        <button class="btn small danger" data-act="delSel">${ico("trash")} Apagar</button></div></div>`;
}

function inspSfx(m) {
  const d = { data: { id: m.id } }, lib = m.media ? libItem(m.media) : null;
  return `${inspHead(m.voice ? "mic" : "audio", m.voice ? "Narração" : "Som", esc(markLabel(m)))}
    <div class="insp-body">
      ${lib ? `<p class="hint">Dura ${fmt(lib.duration)}.</p>` : `<label class="field">Som <select data-bind="sfx.name" data-id="${m.id}">${optHtml(Object.entries(S.sfx).map(([k, v]) => [k, v.label]), m.name)}</select></label>`}
      <div class="grid2">${timeField("sfx.t", m.id, lib ? "Começa em" : "Batida em", m.t, "markIn")}</div>
      <div class="sliders">${sliderRow("sfx.volume", "Volume", 0, 2, 0.05, num(m.volume, 1), { def: 1, ...d })}</div>
      ${lib ? `<label class="check"><input type="checkbox" data-bind="sfx.voice" data-id="${m.id}" ${m.voice ? "checked" : ""}> É voz: abaixar o jogo e a música enquanto toca</label>` : '<p class="hint">O whoosh e a subida terminam na batida; o impacto começa nela.</p>'}
      <div class="insp-acts"><button class="btn small" data-act="sfxPlay" data-id="${m.id}">${ico("play")} Ouvir</button>
        <button class="btn small danger" data-act="delSel">${ico("trash")} Apagar</button></div></div>`;
}

function inspOverlay(o) {
  const d = { data: { id: o.id } };
  return `${inspHead("image", "Imagem por cima", esc((libItem(o.media) || {}).name || ""))}
    <div class="insp-body">
      <div class="grid2">${timeField("overlay.start", o.id, "Aparece em", o.start, "markIn")}${timeField("overlay.end", o.id, "Some em", o.end, "markOut")}</div>
      <div class="sliders">${sliderRow("overlay.w", "Tamanho", 0.03, 1.5, 0.01, o.w, { def: 0.3, ...d })}
        ${sliderRow("overlay.opacity", "Opacidade", 0.05, 1, 0.05, o.opacity, { def: 1, ...d })}
        ${sliderRow("overlay.x", "Posição horizontal", 0, 1, 0.01, o.x, { def: 0.5, ...d })}
        ${sliderRow("overlay.y", "Posição vertical", 0, 1, 0.01, o.y, { def: 0.5, ...d })}</div>
      <label class="field">Animação <select data-bind="overlay.anim" data-id="${o.id}">${optHtml(Object.entries(OV_ANIM_LABEL), o.anim || "fade")}</select></label>
      <button class="btn small" data-act="ovFull" data-id="${o.id}">Durar o vídeo todo</button>
      <div class="insp-acts"><button class="btn small danger" data-act="delSel">${ico("trash")} Apagar</button></div></div>`;
}

function inspMask(m) {
  const d = { data: { id: m.id } }, all = m.start == null;
  return `${inspHead("hide", "Área escondida", esc(maskName(m, (P().masks || []).indexOf(m))))}
    <div class="insp-body">
      <h4>Como cobrir</h4>
      <div class="chipset">${Object.entries(MASK_KIND_LABEL).map(([k, l]) => `<button data-act="maskKind" data-id="${m.id}" data-v="${k}" class="${m.kind === k ? "on" : ""}">${l}</button>`).join("")}</div>
      <label class="check"><input type="checkbox" data-act="maskAll" data-id="${m.id}" ${all ? "checked" : ""}> No vídeo todo</label>
      ${all ? "" : `<div class="grid2">${timeField("mask.start", m.id, "De", m.start, "markIn")}${timeField("mask.end", m.id, "Até", m.end, "markOut")}</div><p class="hint">Tempos da gravação original.</p>`}
      <div class="sliders">${sliderRow("mask.x", "Posição horizontal", 0, 0.99, 0.005, m.x, d)}${sliderRow("mask.y", "Posição vertical", 0, 0.99, 0.005, m.y, d)}
        ${sliderRow("mask.w", "Largura", 0.01, 1, 0.005, m.w, d)}${sliderRow("mask.h", "Altura", 0.01, 1, 0.005, m.h, d)}</div>
      <p class="hint">Na prévia: arraste para mover, puxe o canto azul para mudar o tamanho.</p>
      <div class="insp-acts"><button class="btn small danger" data-act="delSel">${ico("trash")} Apagar</button></div></div>`;
}

/* Marca nas listas o que está selecionado, sem redesenhar a aba. */
function markRows() {
  for (const r of $$("#side .clip-row")) r.classList.toggle("sel", S.selKind === "clip" && S.multi.has(r.dataset.cid));
  const cur = { text: S.selText, sfx: S.selSfx, mask: S.selMask, overlay: S.selOv }[S.selKind];
  for (const r of $$("#side [data-sid2]")) r.classList.toggle("sel", r.dataset.sid2 === `${S.selKind}:${cur}`);
  const row = $("#side .clip-row.sel");
  if (row && S.tab === "clips" && !S.dragRow) row.scrollIntoView({ block: "nearest" });
  const key = S.selKind === "clip" ? S.sel : null;
  if (S.tab === "trans" && key && key !== S.transFor && P().status === "ready") { S.transFor = key; renderTrans(); }
}
