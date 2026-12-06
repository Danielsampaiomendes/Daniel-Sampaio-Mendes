// Linha do tempo nível editor profissional (Estúdio e modo simples): desfazer e refazer, atalhos completos
// (espaço, J K L, quadro a quadro, I e O, Delete, S, "?"), zoom pela roda, pinça e controle deslizante, ímã na agulha,
// nos cortes e nas palavras, forma de onda do áudio e aparar efeitos e clipes pelas bordas, com mouse ou dedo.
// Regras em config/estudio.yaml (linha_do_tempo). Usa o estado do editor.js (ed) e não duplica nada dele.

const tl = { hist: [], pos: 0, timer: null, restaurando: false, carregando: false, projeto: null, ima: true,
  shuttle: null, vel: 0, entrada: null, saida: null, trecho: false, picos: null, picosRef: null, palavras: [], gesto: null };
const TL_MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
const TL_CMD = TL_MAC ? "⌘" : "Ctrl+";
const TL_CAMPOS = ["#ed-selo", "#ed-cta", "#ed-fech-frase", "#ed-fech-cta"];
const tlR2 = (x) => Math.round(x * 100) / 100;

function tlCfg() {
  const base = { ima_px: 10, desfazer_max: 200, zoom_min: 6, zoom_max: 400, quadros_por_segundo: 30, velocidades_jkl: [1, 2, 4] };
  const c = typeof es !== "undefined" && es.cfg && es.cfg.linha_do_tempo;
  return c ? { ...base, ...c } : base;
}

// ---------------------------------------------------------------- desfazer e refazer
// Fotografias do estado editável inteiro (linha do tempo e inspetor). Toda edição já passa por sujar(): é ali que a
// foto é tirada (com um respiro curto, para arrastar um controle virar um passo só, e não cinquenta).
function tlFoto() {
  return JSON.stringify({ efeitos: ed.efeitos, mensagens: ed.mensagens, versoes: ed.versoes, sons: ed.sons, dubs: ed.dubs,
    clipes: ed.clipes || [], clipesInfo: ed.clipesInfo || [], cor: ed.cor || {}, audio: ed.audio || {}, licenca: !!ed.licenca,
    correcoes: ed.correcoes || {}, legendas: ed.legendas || [], legEstilo: ed.legEstilo || {}, legEstiloMudou: !!ed.legEstiloMudou,
    sfxAuto: !!($("#tl-sfx-auto") || {}).checked, campos: TL_CAMPOS.map((s) => ($(s) || {}).value || "") });
}
function tlIniciar() {
  const f = tlFoto();
  if (tl.projeto === atual && tl.hist.length) {          // mesmo projeto recarregado (salvar, trocar versão): o histórico continua
    if (f !== tl.hist[tl.pos]) { tl.hist = tl.hist.slice(0, tl.pos + 1); tl.hist.push(f); tl.pos = tl.hist.length - 1; }
  } else { tl.hist = [f]; tl.pos = 0; tl.projeto = atual; tl.entrada = tl.saida = null; }
  clearTimeout(tl.timer); tl.timer = null; tlBotoes();
}
function tlRegistrar() {
  clearTimeout(tl.timer); tl.timer = null;
  if (!ed.proj || tl.restaurando || tl.carregando || tl.projeto !== atual) return;
  const f = tlFoto();
  if (f === tl.hist[tl.pos]) return;
  tl.hist = tl.hist.slice(0, tl.pos + 1); tl.hist.push(f);
  const max = Math.max(10, Number(tlCfg().desfazer_max) || 200);
  if (tl.hist.length > max) tl.hist.splice(0, tl.hist.length - max);
  tl.pos = tl.hist.length - 1; tlBotoes();
}
function tlAgendar() { clearTimeout(tl.timer); tl.timer = setTimeout(tlRegistrar, 250); }
function tlRestaurar(f) {
  const s = JSON.parse(f);
  tl.restaurando = true;
  try {
    ["efeitos", "mensagens", "versoes", "sons", "dubs", "clipes", "clipesInfo", "cor", "audio", "licenca", "correcoes", "legendas",
      "legEstilo", "legEstiloMudou"].forEach((k) => { ed[k] = s[k]; });
    if ($("#tl-sfx-auto")) $("#tl-sfx-auto").checked = s.sfxAuto;
    TL_CAMPOS.forEach((sel, i) => { if ($(sel)) $(sel).value = s.campos[i]; });
    const listas = { ef: ed.efeitos, msg: ed.mensagens, som: ed.sons, voz: ed.dubs, clip: ed.clipes, leg: ed.legendas };
    if (ed.sel && listas[ed.sel.tipo] && !listas[ed.sel.tipo][ed.sel.i]) ed.sel = null;
    sujar(true);
    desenharMsgs(); desenharVersoes(); desenharCorAudio(); desenharTimeline(); desenharForm();
  } finally { tl.restaurando = false; clearTimeout(tl.timer); tl.timer = null; }
  tl.hist[tl.pos] = tlFoto();
  tlBotoes();
}
function tlDesfazer() {
  tlRegistrar();
  if (tl.pos <= 0) return aviso("Nada para desfazer.");
  tl.pos--; tlRestaurar(tl.hist[tl.pos]); aviso("Desfeito.");
}
function tlRefazer() {
  tlRegistrar();
  if (tl.pos >= tl.hist.length - 1) return aviso("Nada para refazer.");
  tl.pos++; tlRestaurar(tl.hist[tl.pos]); aviso("Refeito.");
}
function tlBotoes() {
  const d = $("#tl-desfazer"), r = $("#tl-refazer");
  if (d) d.disabled = !(tl.pos > 0 || tl.timer);
  if (r) r.disabled = tl.pos >= tl.hist.length - 1;
}

// ---------------------------------------------------------------- ímã (snap)
// Gruda o que você arrasta na agulha, nos cortes entre clipes, no começo e fim de cada palavra, nas bordas dos
// outros efeitos e nos pontos de entrada e saída, quando chega a poucos pixels (ima_px).
function tlAlvos(excluir) {
  const a = [0, $("#tl-video").src ? $("#tl-video").currentTime : $("#cc-rolagem").scrollLeft / px()];
  if (ed.base) a.push(ed.base);
  if (!ed.corteLimpo) posicoesClipes().forEach(([x, d]) => a.push(x, x + d));
  (tl.palavras.length ? tl.palavras : (ed.legendas || []).map((l) => [l.inicio, l.fim])).forEach(([x, y]) => a.push(x, y));
  ed.efeitos.forEach((e) => { if (e !== excluir && e.tipo) { const s = Number(e.inicio) || 0; a.push(s, s + duracaoEf(e)); } });
  if (tl.entrada !== null) a.push(tl.entrada);
  if (tl.saida !== null) a.push(tl.saida);
  return a;
}
// devolve o início ajustado: gruda o começo (ou o fim, se dur for dado) no alvo mais perto
function tlIma(t, excluir, dur) {
  if (!tl.ima) { tlGuia(null); return t; }
  const lim = (Number(tlCfg().ima_px) || 10) / px();
  let melhor = null, dist = lim, guia = null;
  for (const x of tlAlvos(excluir)) {
    const d1 = Math.abs(x - t);
    if (d1 <= dist) { dist = d1; melhor = x; guia = x; }
    if (dur) { const d2 = Math.abs(x - (t + dur)); if (d2 < dist) { dist = d2; melhor = x - dur; guia = x; } }
  }
  tlGuia(guia);
  return melhor === null ? t : Math.max(0, melhor);
}
function tlGuia(t) {
  let g = $("#tl-guia");
  if (t === null || t === undefined) { if (g) g.hidden = true; return; }
  if (!g) { g = document.createElement("div"); g.id = "tl-guia"; g.className = "tl-guia"; $("#tl-barra").appendChild(g); }
  g.hidden = false; g.style.left = t * px() + "px";
}
function tlTrocarIma() {
  tl.ima = !tl.ima;
  try { localStorage.setItem("ds_ima", tl.ima ? "1" : "0"); } catch (e) { /* segue */ }
  const b = $("#tl-ima"); if (b) b.classList.toggle("ativo", tl.ima);
  aviso(tl.ima ? "Ímã ligado: os itens grudam na agulha, nos cortes e nas palavras." : "Ímã desligado.");
}

// ---------------------------------------------------------------- aparar pelas bordas (efeitos e clipes)
function tlArrastar(ev, mover, soltar) {
  ev.stopPropagation(); ev.preventDefault();
  const fim = () => { window.removeEventListener("pointermove", mover); window.removeEventListener("pointerup", fim);
    window.removeEventListener("pointercancel", fim); tlGuia(null); soltar(); };
  window.addEventListener("pointermove", mover); window.addEventListener("pointerup", fim); window.addEventListener("pointercancel", fim);
}
function tlApararEfeito(ev, lado, i, el) {
  const e = ed.efeitos[i]; if (!e) return;
  const x0 = ev.clientX, ini0 = Number(e.inicio) || 0, dur0 = duracaoEf(e), fim0 = ini0 + dur0;
  ed.sel = { tipo: "ef", i };
  let mexeu = false;
  tlArrastar(ev, (m) => {
    const dt = (m.clientX - x0) / px();
    if (Math.abs(m.clientX - x0) > 2) mexeu = true;
    if (lado === "e") {
      const ni = Math.min(fim0 - 0.3, tlIma(Math.max(0, ini0 + dt), e));
      e.inicio = tlR2(ni); e.duracao = tlR2(fim0 - e.inicio);
    } else {
      const nf = Math.max(ini0 + 0.3, tlIma(fim0 + dt, e));
      e.duracao = tlR2(nf - ini0);
    }
    el.style.left = e.inicio * px() + "px"; el.style.width = Math.max(18, duracaoEf(e) * px()) + "px";
  }, () => { if (mexeu) sujar(); desenharTimeline(); desenharForm(); });
}
function tlApararClipe(ev, lado, i) {
  const c = ed.clipes[i]; if (!c) return;
  const info = ed.clipesInfo[i] || {}, vel = Number(c.velocidade) || 1, x0 = ev.clientX;
  const ini0 = Number(c.inicio) || 0;
  const fim0 = c.fim !== undefined && c.fim !== null && c.fim !== "" ? Number(c.fim) : (info.duracao_arquivo || ini0 + duracaoClipe(c, i) * vel);
  const maxF = info.duracao_arquivo || Infinity;
  ed.sel = { tipo: "clip", i };
  let mexeu = false;
  tlArrastar(ev, (m) => {
    const dt = (m.clientX - x0) / px() * vel;
    if (Math.abs(m.clientX - x0) > 2) mexeu = true;
    if (lado === "e") c.inicio = tlR2(Math.max(0, Math.min(fim0 - 0.2, ini0 + dt)));
    else c.fim = tlR2(Math.max(ini0 + 0.2, Math.min(maxF, fim0 + dt)));
    desenharClipes(); tlAlcas();
  }, () => { if (mexeu) sujar(); desenharTimeline(); desenharForm(); });
}
function tlAlcas() {
  $$("#tl-barra .tl-marca.ef[data-i]:not(.auto)").forEach((el) => {
    if (el.querySelector(".tl-alca")) return;
    ["e", "d"].forEach((lado) => {
      const a = document.createElement("span");
      a.className = "tl-alca " + lado; a.title = lado === "e" ? "Arraste para mudar o começo" : "Arraste para mudar a duração";
      a.onpointerdown = (ev) => tlApararEfeito(ev, lado, +el.dataset.i, el);
      el.appendChild(a);
    });
  });
  $$("#tl-clipes .tl-clipe[data-i]").forEach((el) => {
    if (el.querySelector(".tl-alca")) return;
    ["e", "d"].forEach((lado) => {
      const a = document.createElement("span");
      a.className = "tl-alca " + lado; a.title = lado === "e" ? "Arraste para aparar o começo do clipe" : "Arraste para aparar o fim do clipe";
      a.onpointerdown = (ev) => tlApararClipe(ev, lado, +el.dataset.i);
      a.onclick = (ev) => ev.stopPropagation();
      el.appendChild(a);
    });
  });
}

// ---------------------------------------------------------------- forma de onda (GET /api/picos, cache em trabalho/)
async function tlPicos() {
  if (!ed.ref || !atual) { tl.picos = null; tl.palavras = []; tl.picosRef = null; return tlOnda(); }
  const chave = atual + "|" + ed.ref;
  if (tl.picosRef === chave) return tlOnda();
  tl.picosRef = chave; tl.picos = null; tlOnda();
  try {
    const r = await api(`/api/picos?p=${encodeURIComponent(atual)}&f=${encodeURIComponent(ed.ref)}`);
    if (tl.picosRef !== chave) return;
    tl.picos = r; tl.palavras = r.palavras || [];
  } catch (e) { tl.picos = null; }
  tlOnda();
}
function tlOnda() {
  const f = $('#tl-barra [data-faixa="audio"]'); if (!f) return;
  let c = f.querySelector("canvas.tl-onda");
  const p = tl.picos && tl.picos.picos;
  if (!p || !p.length) { if (c) c.remove(); return; }
  if (!c) { c = document.createElement("canvas"); c.className = "tl-onda"; c.setAttribute("aria-hidden", "true"); f.prepend(c); }
  const larg = Math.max(1, Math.round(tl.picos.duracao * px())), alt = Math.max(16, f.clientHeight || 34);
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  c.width = Math.min(16000, Math.round(larg * dpr)); c.height = Math.round(alt * dpr);
  c.style.width = larg + "px"; c.style.height = alt + "px";
  const g = c.getContext("2d");
  if (!g) return;
  g.clearRect(0, 0, c.width, c.height);
  g.fillStyle = (getComputedStyle(document.documentElement).getPropertyValue("--dourado") || "#CCBD91").trim() || "#CCBD91";
  const n = p.length, meio = c.height / 2;
  for (let x = 0; x < c.width; x++) {
    const a = Math.floor(x / c.width * n), b = Math.max(a + 1, Math.floor((x + 1) / c.width * n));
    let m = 0;
    for (let j = a; j < b && j < n; j++) if (p[j] > m) m = p[j];
    const h = Math.max(1, m * c.height * 0.92);
    g.fillRect(x, meio - h / 2, 1, h);
  }
}

// ---------------------------------------------------------------- zoom: controle deslizante, pinça (iPhone) e trackpad
function tlZoomPara(pps) {
  const c = tlCfg();
  pps = Math.max(c.zoom_min, Math.min(c.zoom_max, pps));
  if (Math.abs(pps / px() - 1) > 0.005) zoom(pps / px());
}
function tlNivelDe(pps) { const c = tlCfg(); return Math.round(100 * Math.log(pps / c.zoom_min) / Math.log(c.zoom_max / c.zoom_min)); }
function tlPpsDe(nivel) { const c = tlCfg(); return c.zoom_min * Math.pow(c.zoom_max / c.zoom_min, nivel / 100); }

// ---------------------------------------------------------------- entrada e saída (I e O)
function tlTempoAgulha() { const v = $("#tl-video"); return v.src ? v.currentTime : $("#cc-rolagem").scrollLeft / px(); }
function tlEntradaSaida(qual) {
  const t = tlR2(tlTempoAgulha()), s = ed.sel;
  const pronto = () => { sujar(); desenharMsgs(); desenharTimeline(); desenharForm(); };
  if (s && s.tipo === "ef" && ed.efeitos[s.i] && ed.efeitos[s.i].tipo) {
    const e = ed.efeitos[s.i], ini = Number(e.inicio) || 0, fim = ini + duracaoEf(e);
    if (qual === "i") { if (t > fim - 0.3) return aviso("Para o começo, ponha a agulha antes do fim do efeito."); e.inicio = t; e.duracao = tlR2(fim - t); }
    else { if (t < ini + 0.3) return aviso("Para o fim, ponha a agulha depois do começo do efeito."); e.duracao = tlR2(t - ini); }
    return pronto();
  }
  if (s && s.tipo === "clip" && ed.clipes[s.i] && !ed.corteLimpo) {
    const [a, d] = posicoesClipes()[s.i], c = ed.clipes[s.i], vel = Number(c.velocidade) || 1;
    if (t < a || t > a + d) return aviso("Ponha a agulha dentro do clipe selecionado para aparar.");
    const fonte = tlR2((Number(c.inicio) || 0) + (t - a) * vel);
    const fimAtual = c.fim !== undefined && c.fim !== null && c.fim !== "" ? Number(c.fim) : Infinity;
    if (qual === "i") { if (fonte > fimAtual - 0.2) return aviso("O clipe ficaria curto demais."); c.inicio = fonte; }
    else { if (fonte < (Number(c.inicio) || 0) + 0.2) return aviso("O clipe ficaria curto demais."); c.fim = fonte; }
    return pronto();
  }
  if (s && qual === "i" && ["msg", "som", "voz"].includes(s.tipo)) {
    const l = { msg: ed.mensagens, som: ed.sons, voz: ed.dubs }[s.tipo][s.i];
    if (l) { l.inicio = t; return pronto(); }
  }
  // sem item escolhido: marca o trecho (o espaço toca só ele e o ímã gruda nas bordas)
  if (qual === "i") tl.entrada = t; else tl.saida = t;
  if (tl.entrada !== null && tl.saida !== null && tl.saida <= tl.entrada) { if (qual === "i") tl.saida = null; else tl.entrada = null; }
  tlZonaTrecho();
  aviso(qual === "i" ? `Entrada em ${t.toFixed(2)} s (O marca a saída, Esc limpa).` : `Saída em ${t.toFixed(2)} s (Esc limpa).`);
}
function tlZonaTrecho() {
  const barra = $("#tl-barra"); if (!barra) return;
  barra.querySelectorAll(".tl-trecho").forEach((x) => x.remove());
  if (tl.entrada === null && tl.saida === null) return;
  const a = tl.entrada ?? 0, b = tl.saida ?? ed.total;
  const z = document.createElement("div");
  z.className = "tl-trecho"; z.style.left = a * px() + "px"; z.style.width = Math.max(2, (b - a) * px()) + "px";
  barra.appendChild(z);
}

// ---------------------------------------------------------------- tocar: espaço, J K L e quadro a quadro
// play() devolve uma promessa que falha se o vídeo for pausado logo em seguida (J K L rápidos): não é erro
function tlTocarVideo(v) { const r = v.play(); if (r && r.catch) r.catch(() => {}); }
function tlParar() { clearInterval(tl.shuttle); tl.shuttle = null; tl.vel = 0; $("#tl-video").playbackRate = 1; }
function tlEspaco() {
  const v = $("#tl-video");
  if (!v.src) return aviso("Gere uma prévia para ver o vídeo aqui.");
  const tocando = !v.paused || tl.shuttle;
  tlParar();
  if (tocando) return v.pause();
  if (tl.entrada !== null && tl.saida !== null) {          // trecho marcado: toca de I até O
    if (v.currentTime < tl.entrada || v.currentTime >= tl.saida - 0.05) irPara(tl.entrada);
    tl.trecho = true;
  } else tl.trecho = false;
  tlTocarVideo(v);
}
function tlProxVel(atualVel) {
  const vs = tlCfg().velocidades_jkl;
  const i = vs.indexOf(Math.abs(atualVel));
  return vs[Math.min(vs.length - 1, i + 1)] || vs[0];
}
function tlL() {
  const v = $("#tl-video"); if (!v.src) return;
  const vel = tl.vel > 0 && !v.paused ? tlProxVel(tl.vel) : tlCfg().velocidades_jkl[0];
  clearInterval(tl.shuttle); tl.shuttle = null;
  tl.vel = vel; tl.trecho = false; v.playbackRate = vel; tlTocarVideo(v);
  if (vel !== 1) aviso(`▶ ${vel}x`);
}
function tlJ() {
  const v = $("#tl-video"); if (!v.src) return;
  const vel = tl.vel < 0 ? -tlProxVel(tl.vel) : -tlCfg().velocidades_jkl[0];
  v.pause(); v.playbackRate = 1; clearInterval(tl.shuttle);
  tl.vel = vel;
  let ult = performance.now();
  tl.shuttle = setInterval(() => {
    const t = performance.now(), dt = (t - ult) / 1000; ult = t;
    const nt = Math.max(0, v.currentTime + tl.vel * dt);
    irPara(nt);
    if (nt <= 0) tlParar();
  }, 1000 / 20);
  aviso(`◀ ${Math.abs(vel)}x para trás`);
}
function tlK() { tlParar(); $("#tl-video").pause(); }
function tlPasso(seg) {
  const v = $("#tl-video");
  tlParar(); v.pause();
  irPara(Math.max(0, Math.min(ed.total, tlTempoAgulha() + seg)));
}
// ↑ ↓: pula para o corte, a marca ou a palavra anterior / seguinte
function tlPular(dir) {
  const t = tlTempoAgulha();
  const pontos = [...new Set(tlAlvos(null).map(tlR2))].sort((a, b) => a - b);
  const alvo = dir > 0 ? pontos.find((x) => x > t + 0.02) : [...pontos].reverse().find((x) => x < t - 0.02);
  if (alvo !== undefined) { tlParar(); $("#tl-video").pause(); irPara(alvo); }
}

// ---------------------------------------------------------------- apagar o item escolhido
function tlApagar() {
  if (!ed.sel || ed.sel.tipo.endsWith(" auto")) return;
  const listas = { ef: ed.efeitos, msg: ed.mensagens, som: ed.sons, voz: ed.dubs, clip: ed.clipes };
  const l = listas[ed.sel.tipo];
  if (!l || !l[ed.sel.i]) return;
  if (ed.sel.tipo === "clip") {
    if (ed.clipes.length < 2) return aviso("O vídeo precisa de pelo menos um clipe.");
    ed.clipesInfo.splice(ed.sel.i, 1);
  }
  l.splice(ed.sel.i, 1); ed.sel = null;
  sujar(); desenharMsgs(); desenharTimeline(); desenharForm();
  aviso(`Apagado. ${TL_CMD}Z desfaz.`);
}

// ---------------------------------------------------------------- lista de atalhos ("?")
const TL_ATALHOS = [
  ["Espaço", "toca e pausa (com I e O marcados, toca só o trecho)"], ["J  K  L", "volta, pausa e avança (aperte de novo: 2x, 4x)"],
  ["← →", "um quadro para trás ou para frente"], ["Shift + ← →", "um segundo para trás ou para frente"],
  ["↑ ↓", "pula para o corte, a marca ou a palavra anterior / seguinte"], ["Home  End", "começo e fim do vídeo"],
  ["I  O", "começo e fim do item escolhido (efeito ou clipe); sem item, marca o trecho"],
  ["S", "divide o clipe na agulha"], ["Delete", "apaga o item escolhido"], ["Esc", "tira a seleção e limpa o trecho"],
  [`${TL_CMD}Z`, "desfaz"], [TL_MAC ? "⇧⌘Z" : "Ctrl+Shift+Z ou Ctrl+Y", "refaz"], [`${TL_CMD}S`, "salva"],
  ["+  −", "aproxima e afasta a linha do tempo"], ["\\", "cabe o vídeo inteiro na tela"],
  [TL_MAC ? "⌘ + roda" : "Ctrl + roda", "zoom (no iPhone, pinça com dois dedos)"], ["N", "liga e desliga o ímã"], ["?", "esta lista"],
];
function tlAjuda() {
  if ($("#tl-ajuda")) return $("#tl-ajuda").remove();
  const m = document.createElement("div");
  m.className = "modal"; m.id = "tl-ajuda";
  m.innerHTML = `<div class="cartao tl-ajuda-caixa"><div class="linha-titulo"><h2>Atalhos da linha do tempo</h2><button class="link" data-f>fechar</button></div>
    <p class="dica">Valem quando o cursor não está num campo de texto. Arraste as bordas de um efeito ou clipe para aparar.</p>
    <dl class="tl-atalhos">${TL_ATALHOS.map(([k, d]) => `<dt><kbd>${esc(k)}</kbd></dt><dd>${esc(d)}</dd>`).join("")}</dl></div>`;
  document.body.appendChild(m);
  m.onclick = (e) => { if (e.target === m || e.target.dataset.f !== undefined) m.remove(); };
}

// ---------------------------------------------------------------- teclado
function tlDigitando() {
  const a = document.activeElement;
  if (!a) return false;
  if (a.isContentEditable || a.tagName === "TEXTAREA" || a.tagName === "SELECT") return true;
  if (a.tagName === "INPUT") return !/^(checkbox|radio|button|submit|reset|color|file)$/i.test(a.type || "");
  return false;
}
function tlTeclado(e) {
  // vale onde a linha do tempo está na tela: aba Ajustar ou Estúdio (lá a aba fica escondida e a linha mora na grade)
  const rol = $("#cc-rolagem");
  if (!ed.proj || !atual || !rol || !rol.getClientRects().length) return;
  const mod = e.metaKey || e.ctrlKey, k = (e.key || "").toLowerCase();
  if (mod && k === "s") { e.preventDefault(); salvarEditor(false); return; }
  if (tlDigitando()) return;                                   // digitando: as teclas são do campo (⌘Z do texto inclusive)
  const ajuda = $("#tl-ajuda");
  if (ajuda) { if (e.key === "Escape" || e.key === "?") { e.preventDefault(); ajuda.remove(); } return; }
  if (document.querySelector(".modal")) return;
  if (mod && k === "z") { e.preventDefault(); return e.shiftKey ? tlRefazer() : tlDesfazer(); }
  if (mod && k === "y") { e.preventDefault(); return tlRefazer(); }
  if (mod || e.altKey) return;
  const acoes = {
    " ": tlEspaco, k: tlK, l: tlL, j: tlJ, i: () => tlEntradaSaida("i"), o: () => tlEntradaSaida("o"),
    s: () => $("#tl-dividir").click(), n: tlTrocarIma, "?": tlAjuda, delete: tlApagar, backspace: tlApagar,
    arrowleft: () => tlPasso(-(e.shiftKey ? 1 : 1 / tlCfg().quadros_por_segundo)),
    arrowright: () => tlPasso(e.shiftKey ? 1 : 1 / tlCfg().quadros_por_segundo),
    arrowup: () => tlPular(-1), arrowdown: () => tlPular(1),
    home: () => { tlParar(); $("#tl-video").pause(); irPara(0); }, end: () => { tlParar(); $("#tl-video").pause(); irPara(ed.total); },
    "+": () => zoom(1.5), "=": () => zoom(1.5), "-": () => zoom(1 / 1.5), "_": () => zoom(1 / 1.5), "\\": () => $("#cc-ajustar").click(),
    escape: () => { ed.sel = null; tl.entrada = tl.saida = null; desenharTimeline(); desenharForm(); },
  };
  const f = acoes[e.key === " " ? " " : e.key === "?" ? "?" : k];
  if (!f) return;
  e.preventDefault();
  const foco = document.activeElement;
  if (foco && foco !== document.body && /BUTTON|INPUT/.test(foco.tagName)) foco.blur();   // espaço não "clica" o botão em foco
  f();
}

// ---------------------------------------------------------------- montar: botões, controle de zoom, gestos e ganchos
function tlDepoisDeDesenhar() {
  tlAlcas(); tlOnda(); tlZonaTrecho();
  const z = $("#cc-zoom-nivel"); if (z && document.activeElement !== z) z.value = tlNivelDe(px());
  const g = $("#tl-guia"); if (g) g.hidden = true;
}
(function tlMontar() {
  try { tl.ima = localStorage.getItem("ds_ima") !== "0"; } catch (e) { /* segue */ }
  const controles = $(".cc-controles"), caixaZoom = $(".cc-zoom");
  if (controles && caixaZoom && !$("#tl-desfazer")) {
    const h = document.createElement("div");
    h.className = "tl-hist";
    h.innerHTML = `<button id="tl-desfazer" title="Desfazer (${TL_CMD}Z)" aria-label="Desfazer" disabled>↶</button>` +
      `<button id="tl-refazer" title="Refazer (${TL_MAC ? "⇧⌘Z" : "Ctrl+Shift+Z"})" aria-label="Refazer" disabled>↷</button>`;
    caixaZoom.prepend(h);
    $("#tl-desfazer").onclick = tlDesfazer; $("#tl-refazer").onclick = tlRefazer;
  }
  if (caixaZoom && !$("#cc-zoom-nivel")) {
    const r = document.createElement("input");
    r.type = "range"; r.id = "cc-zoom-nivel"; r.min = 0; r.max = 100; r.step = 1; r.value = 30;
    r.title = "Zoom da linha do tempo"; r.setAttribute("aria-label", "Zoom da linha do tempo");
    r.oninput = () => tlZoomPara(tlPpsDe(Number(r.value)));
    caixaZoom.insertBefore(r, $("#cc-mais"));
    const ima = document.createElement("button");
    ima.id = "tl-ima"; ima.className = tl.ima ? "ativo" : ""; ima.title = "Ímã: gruda na agulha, nos cortes e nas palavras (N)";
    ima.setAttribute("aria-label", "Ímã"); ima.textContent = "🧲"; ima.onclick = tlTrocarIma;
    const aj = document.createElement("button");
    aj.id = "tl-atalhos"; aj.title = "Atalhos do teclado (?)"; aj.setAttribute("aria-label", "Atalhos do teclado"); aj.textContent = "?";
    aj.onclick = tlAjuda;
    caixaZoom.append(ima, aj);
  }
  document.addEventListener("keydown", tlTeclado);
  // ⌘S com a linha do tempo na tela salva só o editor: o atalho geral do app.js salvava junto o texto do projeto.yaml
  // carregado na abertura, e as duas gravações disputavam (a mais velha podia apagar o que acabou de ser ajustado)
  window.addEventListener("keydown", (e) => {
    if (!(e.metaKey || e.ctrlKey) || (e.key || "").toLowerCase() !== "s" || document.activeElement === $("#yaml")) return;
    const rol = $("#cc-rolagem");
    if (!ed.proj || !atual || !rol || !rol.getClientRects().length) return;
    e.preventDefault(); e.stopPropagation();
    salvarEditor(false);
  }, true);
  // pinça com dois dedos no iPhone e no iPad; no Mac, o Safari manda a pinça do trackpad como "gesture"
  const rol = $("#cc-rolagem");
  if (rol) {
    const dist = (t) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
    let pinca = null;
    rol.addEventListener("touchstart", (e) => { if (e.touches.length === 2) pinca = { d: dist(e.touches), pps: px() }; }, { passive: true });
    rol.addEventListener("touchmove", (e) => {
      if (!pinca || e.touches.length !== 2) return;
      e.preventDefault();
      tlZoomPara(pinca.pps * dist(e.touches) / Math.max(1, pinca.d));
    }, { passive: false });
    rol.addEventListener("touchend", (e) => { if (e.touches.length < 2) pinca = null; });
    rol.addEventListener("gesturestart", (e) => { e.preventDefault(); tl.gesto = NO_IPHONE ? null : px(); });
    rol.addEventListener("gesturechange", (e) => { e.preventDefault(); if (tl.gesto) tlZoomPara(tl.gesto * e.scale); });
    rol.addEventListener("gestureend", () => { tl.gesto = null; });
  }
  const v = $("#tl-video");
  v.addEventListener("pause", () => { if (!tl.shuttle) { tl.vel = 0; v.playbackRate = 1; } });
  v.addEventListener("timeupdate", () => {
    if (tl.trecho && tl.saida !== null && !v.paused && v.currentTime >= tl.saida) { v.pause(); tl.trecho = false; irPara(tl.saida); }
  });
  // ganchos: o editor.js (e o estudio.js) chamam estas funções pelo nome global
  const _sujar = sujar;
  sujar = function (sim = true) { _sujar(sim); if (sim && !tl.restaurando && !tl.carregando) { tlAgendar(); tlBotoes(); } };
  const _carregar = carregarEditor;
  carregarEditor = async function () {
    tlRegistrar(); tl.carregando = true;
    let r;
    try { r = await _carregar(); } finally { tl.carregando = false; }
    tlIniciar(); tlPicos();
    return r;
  };
  const _desenhar = desenharTimeline;
  desenharTimeline = function () { _desenhar(); tlDepoisDeDesenhar(); };
  const _clipes = desenharClipes;                       // o formulário do clipe redesenha só a faixa de vídeo
  desenharClipes = function () { _clipes(); tlAlcas(); };
})();
