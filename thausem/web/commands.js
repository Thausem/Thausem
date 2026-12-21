"use strict";
/* ------------------------------------------------------ barra de comandos */
const CMD_IDEAS = {
  main: ["deixa as emendas mais suaves", "o meio tá arrastado", "câmera lenta nos abates", "replay do melhor lance", "tá escuro", "estilo trailer",
    "legenda em português", "a música tá abafando a voz", "deixa com 8 minutos", "esconde o chat"],
  short: ["fundo desfocado", "legenda em português", "deixa com 30 segundos", "zoom no abate", "pra viralizar",
    "texto \"QUE JOGADA\" no começo", "música mais baixa"],
  free: ["tira as partes paradas", "deixa as emendas mais suaves", "tá escuro", "deixa com 1 minuto", "legenda em português", "sem firula",
    "tira os primeiros 5 segundos"],
};
function renderIdeas() {
  const list = S.seq !== "main" ? CMD_IDEAS.short : P().mode === "free" ? CMD_IDEAS.free : CMD_IDEAS.main, last = [...(S.cmdHist || [])].reverse().slice(0, 5);
  const row = l => l.map(t => `<button type="button" data-cmd="${esc(t)}">${esc(t)}</button>`).join("");
  $("#cmdIdeas").innerHTML = `<h4>Ideias</h4><div>${row(list)}</div>${last.length ? `<h4>Últimos comandos</h4><div>${row(last)}</div>` : ""}
    <p class="hint">Escreva do seu jeito. Pode pedir várias coisas na mesma frase.</p>`;
}
function toggleIdeas(on = $("#cmdIdeas").classList.contains("hidden")) {
  if (on && ready()) renderIdeas();
  $("#cmdIdeas").classList.toggle("hidden", !on || !ready());
}
function hideCmdReply() { const r = $("#cmdReply"); r.classList.add("hidden"); r.innerHTML = ""; }
function showCmdReply(r) {
  const el = $("#cmdReply"), claude = r.engine === "claude";
  const li = a => a.map(x => `<li>${esc(x)}</li>`).join("");
  const failed = r.failed || [], bad = !(r.done || []).length && !(r.client || []).length;
  el.className = `cmd-reply ${bad ? "err" : failed.length || (r.unknown || []).length ? "info" : ""}`;
  let html = `<button class="x" type="button" data-cmdclose title="Fechar" aria-label="Fechar">✕</button><div>${claude ? ico("spark", "ai") : ""}${esc(r.reply || "")}</div>`;
  if ((r.done || []).length > 1 && claude) html += `<ul>${li(r.done)}</ul>`;
  if (failed.length) html += `<ul class="fail">${li(failed)}</ul>`;
  if ((r.unknown || []).length && (r.done || []).length) html += `<div class="fail">Não entendi: ${esc(r.unknown.join("; "))}</div>`;
  if ((r.suggestions || []).length) {
    html += `<div class="cmd-sugg">${(r.unknown || []).length || bad ? "Você quis dizer:" : "Veja também:"} ` +
      r.suggestions.map(t => `<button type="button" data-cmdrun="${esc(t)}">${esc(t)}</button>`).join("") + `</div>`;
  }
  const meta = [];
  if (claude) meta.push("Claude");
  if (r.note) meta.push(r.note);
  if ((r.done || []).length) meta.push("Ctrl+Z desfaz o comando inteiro");
  if (meta.length) html += `<div class="meta">${esc(meta.join(" · "))}</div>`;
  if (bad && S.ai && !S.ai.available && ["credentials", "sdk"].includes(S.ai.code) && (r.unknown || []).length) {
    html += `<div class="cmd-sugg"><button type="button" data-aisetup>${ico("spark")} Conectar o Claude para pedidos mais livres</button></div>`;
  }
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
  toggleIdeas(false);
  $("#cmdBar").classList.add("busy-cmd");
  $("#cmdGo").disabled = true;
  const el = $("#cmdReply");
  el.className = "cmd-reply info";
  el.innerHTML = `<span class="spinner mini"></span> ${S.ai && S.ai.available && S.ai.mode !== "local" ? "Pensando…" : "Aplicando…"}`;
  pause();
  try {
    await flushSave();
    const before = snapshot();
    const r = await api("POST", `/api/projects/${p.id}/command`, { text, target: S.seq, t: S.T || 0, sel: S.sel });
    if (P() !== p) return;
    if (r.project) {
      const T = S.T, libs = (p.library || []).length;
      if ("captions_auto" in r.project) p.captions_auto = r.project.captions_auto;
      takeProject(r.project);
      if (r.changed && snapshot().e !== before.e) pushHist(before);
      if ((p.library || []).length !== libs) loadLibraryImages();
      changed({ save: false });
      seekOut(Math.min(T, Math.max(0, seqTotal() - 0.05)));
    }
    for (const a of r.client || []) {
      if (a === "undo") undo();
      else if (a === "redo") redo();
      else if (a === "shorts" && S.seq === "main") switchTab("shorts");
      else if (a === "mask") { switchTab("hide"); const m = (P().masks || []).slice(-1)[0]; if (m) select("mask", m.id); }
    }
    for (const j of r.jobs || []) { watchJob(j); if (j.kind === "render") switchTab("export"); }
    if ((r.client || []).length && !(r.done || []).length) r.reply = r.client.includes("undo") ? "Desfeito." : r.client.includes("redo") ? "Refeito." : r.reply;
    showCmdReply(r);
    $("#cmdInput").value = "";
    if (S.ai && S.ai.available && r.engine !== "claude" && r.note) refreshAi();       // o Claude pode ter caído
  } catch (e) {
    showCmdReply({ reply: e.message, failed: [], done: [] });
  } finally {
    S.cmdBusy = false;
    $("#cmdBar").classList.remove("busy-cmd");
    $("#cmdGo").disabled = false;
  }
}

/* --------------------------------------------------- Claude nos comandos */
const AI_MODES = {
  auto: ["Automático", "Pedido simples o editor resolve na hora, sem internet; o resto vai para o Claude."],
  always: ["Sempre o Claude", "Todo comando passa pelo Claude: entende melhor, demora alguns segundos."],
  local: ["Só o editor", "Nunca usa a internet."],
};
async function refreshAi() { try { S.ai = await api("GET", "/api/ai"); renderAiState(); } catch { /* fica como estava */ } }
async function setAi(body) { S.ai = await api("PUT", "/api/ai", body); renderAiState(); return S.ai; }
function renderAiState() {
  const a = S.ai || { code: "off", mode: "auto" }, pill = $("#aiPill"), on = a.available && a.mode !== "local";
  pill.className = `ai-pill ${on ? "on" : a.available || a.code === "off" ? "" : a.code === "error" ? "bad" : "ask"}`;
  $("#aiPillText").textContent = on ? "Claude" : a.available || a.code === "off" ? "Só o editor" : a.code === "error" ? "Claude fora do ar" : "Conectar o Claude";
  pill.title = on ? `Claude ligado (${AI_MODES[a.mode][0]}). Clique para mudar.` : a.available ? "O Claude está desligado. Clique para mudar." : `Os comandos funcionam sem internet. Claude: ${a.reason || ""}.`;
  $("#cmdInput").placeholder = on ? "Peça ao Claude o que mudar: “deixa as emendas mais suaves e guarda o melhor pro final”…" : "Diga o que mudar: “deixa as emendas mais suaves”, “tá escuro”, “deixa com 8 minutos”…";
  $("#briefWho").textContent = on ? "Escreva como falaria com um editor. O Claude cuida do que o editor não entender sozinho." : "Escreva como falaria com um editor. Funciona sem internet.";
  const src = { key: "chave salva neste editor", env: "chave da configuração do servidor", login: "login da Anthropic neste computador" }[a.source] || "";
  $("#homeAi").innerHTML = a.code === "off" ? '<p class="hint">Desligado neste servidor. Os comandos usam o entendedor do próprio editor.</p>'
    : a.available ? `<p><b class="ok">Conectado</b> <span class="muted small">${esc(src)}</span></p><div class="seg small">${Object.entries(AI_MODES).map(([k, [l, h]]) => `<button data-aimode="${k}" class="${a.mode === k ? "on" : ""}" title="${esc(h)}">${l}</button>`).join("")}</div><button class="btn small" data-aisetup>Conexão…</button>`
      : `<p class="hint">${a.code === "error" ? `Fora do ar agora: ${esc(a.reason)}. O editor continua entendendo os comandos sozinho.` : "Os comandos já funcionam sem ele. Com o Claude conectado, dá para pedir coisas mais livres, do jeito que você falaria com um editor."}</p><button class="btn small" data-aisetup>${ico("spark")} ${a.code === "error" ? "Ver a conexão" : "Conectar o Claude"}</button>`;
}
function aiPillClick() {
  const a = S.ai || {}, r = $("#aiPill").getBoundingClientRect();
  if (a.code === "off") return toast("O Claude está desligado neste servidor (THAUSEM_AI=off). Os comandos usam o próprio editor.");
  if (!a.available && a.code !== "error") return openAiSetup();
  const pick = k => [`${a.mode === k ? "✓ " : ""}${AI_MODES[k][0]}`, async () => {
    try { await setAi({ mode: k }); toast(AI_MODES[k][1]); } catch (e) { toast(e.message, true); }
  }];
  openMenu(r.left, r.top - 160, [pick("auto"), pick("always"), pick("local"), null, ["Conexão com o Claude…", openAiSetup]]);
}
function openAiSetup() {
  const a = S.ai || {}, src = a.source;
  const state = a.available ? `<p><b class="ok">Conectado.</b> ${{ key: "Usando a chave salva neste editor.", env: "Usando a chave configurada no servidor.", login: "Usando o login da Anthropic deste computador." }[src] || ""}</p>`
    : a.code === "sdk" ? `<div class="warnbox">Falta uma peça do editor. Feche a janela preta e abra o <b>Iniciar-Thausem</b> de novo: ele instala sozinho.</div>`
      : a.code === "error" ? `<div class="warnbox">${esc(a.reason)}</div>` : "";
  openModal("Conectar o Claude", `${state}
    <p>O Claude interpreta pedidos mais livres e devolve as mudanças; o editor confere e aplica. Sem ele, os comandos continuam funcionando.</p>
    <h4>Jeito 1: entrar com o navegador</h4>
    <p>No computador onde o editor roda, abra um terminal, rode <code>ant auth login</code> e aprove no navegador. Você entra com uma conta do Claude Console (é outra conta, separada do claude.ai) e não precisa criar chave. Se o comando <code>ant</code> não existir, <a href="https://github.com/anthropics/anthropic-cli/releases" target="_blank" rel="noopener">baixe aqui</a>. Depois clique em <b>Verificar</b>.</p>
    <button class="btn small" id="aiCheck">Verificar</button>
    <h4>Jeito 2: colar uma chave</h4>
    <p>Crie uma chave em <a href="https://platform.claude.com/keys/api-keys" target="_blank" rel="noopener">platform.claude.com</a> e cole aqui. Ela fica guardada só neste editor.</p>
    <form class="row gap" id="aiForm"><input type="password" id="aiKey" placeholder="sk-ant-…" autocomplete="off" spellcheck="false" style="flex:1" aria-label="Chave da Anthropic"><button class="btn primary" id="aiSave">Conectar</button></form>
    <p class="bad small hidden" id="aiErr" role="alert"></p>
    ${src === "key" ? '<button class="btn small danger" id="aiForget">Esquecer a chave salva</button>' : ""}
    <div class="box small"><b>Bom saber</b><ul>
      <li>O uso é cobrado por comando na conta da Anthropic, à parte da assinatura do claude.ai.</li>
      <li>Vai só o seu pedido, os últimos comandos e um resumo da edição (tempos, ajustes, nomes dos clipes e os textos da tela). O vídeo e o som nunca saem daqui.</li>
      <li>Você usa o Claude Code neste computador? Se ele avisar que o <code>/login</code> dele está expirando, rode <code>/login</code> antes de continuar. Senão ele pode passar a usar este login sozinho, e a conversa vai para essa conta e é cobrada nela.</li></ul></div>`, card => {
    const err = m => { const e = $("#aiErr", card); e.textContent = m; e.classList.toggle("hidden", !m); };
    const done = () => { if (S.ai.available) { closeModal(); toast("Claude conectado. É só pedir na barra de comandos."); return true; } return false; };
    $("#aiCheck", card).addEventListener("click", async () => { await refreshAi(); if (!done()) err(`Ainda não: ${S.ai.reason}.`); });
    $("#aiForm", card).addEventListener("submit", async e => {
      e.preventDefault();
      const key = $("#aiKey", card).value.trim();
      if (!key) return err("Cole a chave primeiro.");
      $("#aiSave", card).disabled = true;
      err("");
      try { await setAi({ key, ...(S.ai.mode === "local" ? { mode: "auto" } : {}) }); $("#aiKey", card).value = ""; if (!done()) err(S.ai.reason); } catch (x) { err(x.message); }
      if ($("#aiSave", card)) $("#aiSave", card).disabled = false;
    });
    const f = $("#aiForget", card);
    if (f) f.addEventListener("click", async () => { try { S.ai = await api("DELETE", "/api/ai/key"); renderAiState(); closeModal(); toast("Chave apagada deste editor."); } catch (x) { err(x.message); } });
  });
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
    } else if (e.key === "Escape") { e.target.value = ""; e.target.blur(); hideCmdReply(); toggleIdeas(false); }
  });
  $("#btnIdeas").addEventListener("click", () => toggleIdeas());
  $("#aiPill").addEventListener("click", e => { e.stopPropagation(); aiPillClick(); });
  $("#cmdIdeas").addEventListener("click", e => {
    const chip = e.target.closest("[data-cmd]");
    if (!chip) return;
    $("#cmdInput").value = chip.dataset.cmd;
    toggleIdeas(false);
    $("#cmdInput").focus();
  });
  $("#cmdReply").addEventListener("click", e => {
    if (e.target.closest("[data-cmdclose]")) return hideCmdReply();
    const run = e.target.closest("[data-cmdrun]");
    if (run) { $("#cmdInput").value = run.dataset.cmdrun; runCommand(run.dataset.cmdrun); }
  });
  document.addEventListener("click", async e => {
    if (e.target.closest("[data-aisetup]")) return openAiSetup();
    const m = e.target.closest("[data-aimode]");
    if (m) { try { await setAi({ mode: m.dataset.aimode }); toast(AI_MODES[m.dataset.aimode][1]); } catch (x) { toast(x.message, true); } }
    if (!e.target.closest("#cmdOut")) toggleIdeas(false);
  });
}
