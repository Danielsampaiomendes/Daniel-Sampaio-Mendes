// Fluxo simples do projeto, do jeito do Edits: uma ação principal por estado (desenharProximoPasso, app.js).
// Aqui: a etapa da tarefa em palavras com o tempo estimado, o erro em português simples dizendo o que fazer
// e o Postar de um toque (copia a legenda e abre o vídeo para mandar ao Instagram).

const fx = { ultimo: {}, erro: {}, mandou: {}, maxF: {}, abaEstado: {} };

// etapas da edição automática, na ordem em que o log aparece (cli.py: auto, editar, final); o 4º item limita a etapa a certas tarefas
// o peso é a fração do tempo total já passada quando a etapa começa (o render das versões é a parte longa)
const FX_ETAPAS = [
  [/instal/i, "Instalando a transcrição (uma vez só)", 0.05, ["instalar_fala", "fala_precisa"]],
  [/transcrev/i, "Ouvindo a sua fala", 0.04],
  [/v[íi]deo\(s\):|mensage|roteiro|formatos em teste|tema reconhecido|projeto montado|hook/i, "Escrevendo os textos e os ganchos pela sua fala", 0.07, ["auto"]],
  [/corte limpo|muletas|pausas/i, "Cortando pausas e repetições", 0.1],
  [/legenda do post/i, "Escrevendo a legenda do post", 0.12, ["auto", "legenda"]],
  [/montando base|base:/i, "Montando o vídeo base", 0.15],
  [/voz:|ru[íi]do/i, "Limpando o som da voz", 0.2],
  [/acima do limite|passou do limite/i, "Ajustando o tamanho para caber no limite", 0.5],   // final acima do limite_mb
  [/renderizando|estilo de edi|fontes [A-Z]\d|\[(V\d|IA)\]/i, "Gerando as versões", 0.25],
  [/revisor|exportando|registrad|[íi]ndice/i, "Conferindo e exportando a versão final", 0.9, ["final"]],
];
// tempo típico de cada tarefa num vídeo curto (segundos), só para a primeira estimativa
const FX_TIPICO = { auto: 240, previa: 150, final: 120, storyboard: 40, formatos: 180, formatos_final: 180, cortes: 240, instalar_fala: 240 };

function fxEtapa(e) {
  const linhas = String(e.log || "").split("\n").map((l) => l.trim()).filter(Boolean);
  for (let i = linhas.length - 1; i >= 0; i--) {
    for (const [re, nome, peso, acoes] of FX_ETAPAS) {
      if (acoes && !acoes.includes(e.acao)) continue;        // ex.: "hook" no log da final não é escrever os textos
      if (re.test(linhas[i])) {
        const v = (linhas[i].match(/\[(V\d|IA)\]/) || [])[1];
        if (peso === 0.25 && e.acao === "final") return { nome: "Gerando a versão final", peso };
        const r = fxRender(e);
        if (peso === 0.25 && r.total) return { nome: `Gerando as versões: ${r.prontas} de ${r.total} prontas`, peso };
        return { nome: nome + (v && peso === 0.25 ? ` (${v})` : ""), peso };
      }
    }
  }
  return { nome: e.titulo || "Preparando", peso: 0.05 };
}

// título da tarefa em palavras (ao reabrir o projeto no meio da tarefa o app só sabia "tarefa em andamento")
function fxTitulo(e) {
  const t = (e && e.titulo) || tituloDaTarefa || "";
  if (e && (!t || /tarefa em andamento/.test(t)) && typeof NOMES !== "undefined" && NOMES[e.acao]) return NOMES[e.acao];
  return t || "Editando o seu vídeo";
}

// render em paralelo: "Renderizando 4 versões" e uma linha "[V1] ✓ arquivo · render 35s" por versão pronta
function fxRender(e) {
  const log = String(e.log || "");
  const total = +((log.match(/Renderizando (\d+) vers/) || [])[1] || 0);
  return { total, prontas: Math.min(total, (log.match(/✓ .*render \d+/g) || []).length) };
}

function fxTempo(s) {
  s = Math.max(0, Math.round(s));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min${s % 60 >= 10 ? " " + String(s % 60).padStart(2, "0") + " s" : ""}`;
}

// fração concluída e o que falta, em palavras (estimativa honesta: "cerca de")
function fxEstimar(e, etapa) {
  let f = etapa.peso;
  if (e.progresso && etapa.peso >= 0.25 && etapa.peso < 0.9) f = 0.25 + 0.65 * Math.min(1, e.progresso[0] / Math.max(0.1, e.progresso[1]));
  if (e.acao === "final" && e.progresso) f = Math.max(f, 0.1 + 0.8 * Math.min(1, e.progresso[0] / Math.max(0.1, e.progresso[1])));
  const r = fxRender(e);
  if (r.total && etapa.peso >= 0.25 && etapa.peso < 0.9) f = Math.max(f, 0.25 + 0.7 * r.prontas / r.total);
  if (e.porcentagem != null) {                 // porcentagem real (quadros do render e -progress do FFmpeg), média das versões
    const p = Math.min(1, Math.max(0, e.porcentagem / 100));
    if (e.acao === "final") f = Math.max(f, 0.1 + 0.85 * p);
    else if (etapa.peso >= 0.25 && etapa.peso < 0.9) f = Math.max(f, 0.25 + 0.7 * p);
  }
  f = Math.max(f, fx.maxF[e.id] || 0);          // renders em paralelo recomeçam a contagem: a barra nunca volta
  fx.maxF[e.id] = f;
  const tipico = FX_TIPICO[e.acao] || 90;
  // no começo vale o tempo típico; com o render andando, vale o ritmo real
  const falta = f >= 0.3 ? e.segundos * (1 - f) / f : Math.max(tipico - e.segundos, 30);
  const texto = /caber no limite/.test(etapa.nome) ? "mais uma passada no vídeo, para o arquivo caber no limite"
    : e.segundos > tipico && f < 0.3 ? "está levando mais que o normal (o Mac pode estar ocupado)"
    : falta < 15 && f >= 0.85 ? "quase pronto" : `faltam cerca de ${fxTempo(Math.max(15, Math.ceil(falta / 15) * 15))}`;
  return { f: Math.min(0.97, Math.max(0.04, f)), texto };
}

// bloco de progresso que entra no lugar da ação principal enquanto a tarefa roda
function fxProgressoHtml() {
  const e = fx.ultimo[atual];
  const et = e ? fxEtapa(e) : { nome: "Começando", peso: 0.04 };
  const est = e ? fxEstimar(e, et) : { f: 0.04, texto: "calculando o tempo…" };
  return `<div class="fx-progresso" id="fx-progresso" role="status" aria-live="polite">
      <div class="fx-prog-topo"><span class="giro"></span><div><b id="fx-titulo">${esc(fxTitulo(e))}</b>
        <div id="fx-etapa" class="fx-etapa">${esc(et.nome)}…</div></div></div>
      <div class="fx-barra"><i id="fx-barra" style="width:${Math.round(est.f * 100)}%"></i></div>
      <div class="fx-prog-rodape"><span id="fx-tempo">${esc(est.texto)}</span><span id="fx-decorrido">${e ? "há " + fxTempo(e.segundos) : ""}</span></div>
      <p class="dica">Pode sair desta tela ou bloquear o celular: o aviso chega quando ficar pronto.
        <button class="link" id="fx-detalhes" type="button">ver detalhes</button></p></div>`;
}

// erro da última tarefa deste projeto, em português simples e dizendo o que fazer
const FX_ERROS = [
  [/fonte n[ãa]o encontrada|baixar_fontes/i, "Faltam as fontes do app neste Mac.", "Feche e abra de novo o Divine Studio.command: ele baixa as fontes sozinho. Depois toque em Tentar de novo."],
  [/no space left|espa[çc]o (em disco|livre)|disco cheio/i, "O disco do Mac está cheio.", "Libere espaço (esvazie a Lixeira, apague vídeos baixados) e toque em Tentar de novo."],
  [/memoryerror|killed|sem mem[óo]ria/i, "O Mac ficou sem memória no meio da edição.", "Feche outros programas pesados e toque em Tentar de novo."],
  [/revisor bloqueou|compliance|vedad/i, "O revisor de compliance barrou um texto.", "Toque em Ver detalhes para ver qual frase, troque na aba Ajustar e aprove de novo."],
  [/nenhum motor de transcri|faster-whisper|transcri[çc][ãa]o/i, "O app não conseguiu entender a fala.", "Toque em Instalar a transcrição (aparece acima) ou tente de novo. A edição pode sair sem os textos da fala."],
  [/no such file|n[ãa]o existe|not found|n[ãa]o encontrad/i, "Um arquivo do projeto sumiu da pasta.", "Confira se o vídeo bruto continua no projeto (Vídeos brutos, mais abaixo) e toque em Tentar de novo."],
  [/ffmpeg|filtro|encoder|codec/i, "O FFmpeg do Mac não conseguiu processar o vídeo.", "Abra ⋯ Mais ferramentas › Novo vídeo › Saúde do app para ver o que falta. Se o vídeo veio do iPhone em HDR, tente exportá-lo de novo."],
];
function fxErroSimples(log) {
  const fim = String(log || "").split("\n").slice(-15).join("\n");     // a causa fica no fim do log
  for (const [re, oque, fazer] of FX_ERROS) if (re.test(fim)) return { oque, fazer };
  return { oque: "A tarefa parou por um erro.", fazer: "Toque em Tentar de novo. Se repetir, toque em Ver detalhes e mande um print para o Claude." };
}
function fxErroHtml(projeto) {
  const e = fx.erro[projeto]; if (!e) return "";
  const s = fxErroSimples(e.log);
  return `<div class="fx-erro" role="alert"><b>⚠ ${esc(s.oque)}</b><span>${esc(s.fazer)}</span>
      <div class="pp-linha"><button class="dourado fx-principal" id="fx-de-novo" data-acao-de-novo="${esc(e.acao)}">↻ Tentar de novo</button>
        <button id="fx-ver" type="button">Ver detalhes</button><button class="link" id="fx-ok" type="button">fechar aviso</button></div></div>`;
}

// Postar em um toque: copia a legenda (no próprio toque, o Safari só deixa assim), lê a fala uma vez (compliance)
// e abre o vídeo: no iPhone a folha de compartilhar (Instagram ou Salvar vídeo), no Mac baixa o arquivo.
async function fxPostar(fin) {
  const legenda = dados.legenda || "";
  let copiou = false;
  if (legenda) { try { await copiar(legenda); copiou = true; } catch (e) { /* segue: o botão Copiar fica em ⋯ Mais */ } }
  if (!(await leuAFala(atual, fin.versao, "salvar"))) return;
  await salvarNaGaleria(`/arquivo?p=${encodeURIComponent(atual)}&f=${encodeURIComponent(fin.arquivo)}`, fin.arquivo.split("/").pop());
  fx.mandou[atual + "|" + fin.versao] = true;
  aviso(copiou ? "Legenda copiada ✓ No Instagram, escolha o vídeo e cole a legenda. Depois toque em ✓ Já postei."
    : legenda ? "Não consegui copiar a legenda sozinho: use ⋯ Mais › Copiar a legenda. Depois toque em ✓ Já postei."
      : "A legenda do post ainda não foi gerada (aba Relatório e legenda). Depois de postar, toque em ✓ Já postei.");
  desenharProximoPasso();
}

// cada passo da tarefa chega aqui (app.js > acompanhar): atualiza o cartão sem redesenhar a tela
document.addEventListener("ds:tarefa", (ev) => {
  const e = ev.detail; if (!e || !e.projeto) return;
  fx.ultimo[e.projeto] = e;
  if (e.estado === "erro") fx.erro[e.projeto] = { acao: e.acao, log: e.log };
  else if (e.estado === "rodando" || e.estado === "ok") delete fx.erro[e.projeto];
  if (e.projeto !== atual || e.estado !== "rodando") return;
  const caixa = $("#proximo-passo");
  if (caixa && !$("#fx-progresso") && dados && !$("#projeto").hidden) desenharProximoPasso();   // começou agora (ex.: Aprovar esta)
  const et = fxEtapa(e), est = fxEstimar(e, et);
  const set = (id, t) => { const el = $(id); if (el) el.textContent = t; };
  set("#fx-titulo", fxTitulo(e));
  set("#fx-etapa", et.nome + "…");
  set("#fx-tempo", est.texto);
  set("#fx-decorrido", "há " + fxTempo(e.segundos));
  const b = $("#fx-barra"); if (b) b.style.width = Math.round(est.f * 100) + "%";
  // no modo simples o cartão já mostra o andamento: a janela técnica da tarefa fica pequena no canto (toque em abrir)
  if (document.body.classList.contains("simples") && $("#fx-progresso") && !fx.miniJaFeito) {
    fx.miniJaFeito = true;
    $("#tarefa").classList.add("mini"); $("#t-fechar").textContent = "abrir";
  }
});

// botões do cartão que nascem a cada desenho (delegação: um ouvinte só)
document.addEventListener("click", (ev) => {
  const t = ev.target.closest("#fx-detalhes, #fx-ver, #fx-ok, #fx-de-novo"); if (!t) return;
  if (t.id === "fx-detalhes" || t.id === "fx-ver") {
    $("#tarefa").hidden = false; $("#tarefa").classList.remove("mini"); $("#tarefa").classList.add("com-detalhes");
    $("#t-fechar").textContent = "fechar";
  } else if (t.id === "fx-ok") { delete fx.erro[atual]; desenharProximoPasso(); }
  else if (t.id === "fx-de-novo") { const a = t.dataset.acaoDeNovo; delete fx.erro[atual]; fx.miniJaFeito = false;
    if (a === "final") $('[data-aba="versoes"]').click(); else rodar(a || "auto"); }
});
// No Estúdio (computador): quando o estado pede uma ação (escolher o vídeo, criar a edição, acompanhar, postar),
// a aba "Aprovar e postar" do inspetor abre sozinha uma vez por estado; o botão do topo diz Criar edição quando ainda não há edição.
function fxEstudio() {
  if (!document.body.classList.contains("estudio")) return;
  const caixa = $("#proximo-passo"); if (!caixa) return;
  const est = caixa.dataset.estado;
  const b = $("#es-auto-edicao");
  if (b) { const criar = est === "sem-edicao"; b.textContent = criar ? "✦ Criar edição" : "✦ Refazer do zero"; b.classList.toggle("dourado", criar); }
  if (fx.abaEstado[atual] === est) return;
  fx.abaEstado[atual] = est;
  if (["sem-video", "sem-edicao", "gerando", "aprovado"].includes(est) && typeof esAba === "function") esAba("fluxo");
}
// o Estúdio monta a grade depois de abrir o projeto (e pode montar antes deste arquivo carregar): segue a classe do body
new MutationObserver(() => { if (document.body.classList.contains("estudio")) { try { fxEstudio(); } catch (e) { console.warn(e); } } })
  .observe(document.body, { attributes: true, attributeFilter: ["class"] });
if (typeof abrir === "function") {
  const _abrirFx = abrir;
  abrir = async function (nome) { const r = await _abrirFx(nome); try { fxEstudio(); } catch (e) { console.warn(e); } return r; };
}

// Storyboard também no ⋯ Mais do modo simples (o botão do topo é do modo avançado)
if ($("#b-storyboard-mais")) $("#b-storyboard-mais").onclick = () => $("#b-storyboard").click();
// nova tarefa: a janela técnica pode encolher de novo
document.addEventListener("ds:tarefa", (ev) => { if (ev.detail && ev.detail.estado !== "rodando") fx.miniJaFeito = false; });
