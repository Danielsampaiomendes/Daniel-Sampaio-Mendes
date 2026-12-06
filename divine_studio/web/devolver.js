// ↩ Devolver (como no CapCut): o cartão mostra o que o corte automático tirou com fala (tomadas repetidas e
// gaguejos longos) e devolve com um toque. A frase exata vai para manter_trechos do projeto.yaml
// (POST /api/cortes/devolver) e volta na próxima prévia. A lista vem de trabalho/cortes.json (GET /api/cortes/tirados).
(function () {
  const dv = { projeto: null, aberto: false, pedido: 0 };
  const escDv = (t) => String(t == null ? "" : t).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const tempoDv = (s) => { s = Math.round(Math.max(0, +s || 0)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); };
  const projetoAberto = () => (typeof atual !== "undefined" ? atual : null);

  // o cartão fica logo abaixo do próximo passo (no Estúdio, o próximo passo muda de lugar: o cartão vai junto)
  function caixa() {
    const pp = document.getElementById("proximo-passo"); if (!pp) return null;
    let box = document.getElementById("dv-cartao");
    if (!box) {
      box = document.createElement("details");
      box.id = "dv-cartao"; box.className = "dv-cartao"; box.hidden = true;
      box.addEventListener("toggle", () => { dv.aberto = box.open; });
    }
    if (box.previousElementSibling !== pp) pp.insertAdjacentElement("afterend", box);
    return box;
  }

  async function desenhar() {
    const box = caixa(); if (!box) return;
    const nome = projetoAberto();
    if (!nome) { box.hidden = true; return; }
    if (dv.projeto !== nome) { dv.projeto = nome; dv.aberto = false; }
    const meu = ++dv.pedido;
    let r = null;
    try {
      const resp = await fetch("/api/cortes/tirados?p=" + encodeURIComponent(nome));
      r = resp.ok ? await resp.json() : null;
    } catch (e) { r = null; }
    if (meu !== dv.pedido || nome !== projetoAberto()) return;     // trocou de projeto no meio: não mistura
    const itens = (r && r.trechos) || [];
    if (!itens.length) { box.hidden = true; box.innerHTML = ""; return; }
    const n = itens.length;
    box.innerHTML = `<summary><span class="dv-titulo">✂ O corte tirou ${n} ${n === 1 ? "trecho" : "trechos"} com fala</span>
        <span class="dv-ver">ver</span></summary>
      <p class="dv-dica">Saiu algo bom? Toque em ↩ Devolver: o trecho volta na próxima prévia.</p>
      <ul class="dv-lista">${itens.map((t, k) => `<li>
        <div class="dv-frase"><q>${escDv(t.texto)}</q>
          <small>${escDv(t.motivo)}${t.inicio != null ? ` · aos ${tempoDv(t.inicio)} do bruto` : ""}</small>
          <small class="dv-volta"${t.devolvido ? "" : " hidden"}>Volta na próxima prévia</small></div>
        <button type="button" class="dv-botao${t.devolvido ? " feito" : ""}" data-dv="${k}"${t.devolvido ? " disabled" : ""}>${t.devolvido ? "✓ Vai voltar" : "↩ Devolver"}</button>
      </li>`).join("")}</ul>`;
    box.open = dv.aberto;
    box.hidden = false;
    box.querySelectorAll("[data-dv]").forEach((b) => b.addEventListener("click", async (ev) => {
      ev.preventDefault();
      const t = itens[+b.dataset.dv]; if (!t || b.disabled) return;
      b.disabled = true; b.textContent = "Guardando…";
      try {
        await api("/api/cortes/devolver", { p: nome, texto: t.texto });
        t.devolvido = true;
        b.textContent = "✓ Vai voltar"; b.classList.add("feito");
        const nota = b.parentElement.querySelector(".dv-volta"); if (nota) nota.hidden = false;
        if (typeof aviso === "function") aviso("Volta na próxima prévia.", "ok");
      } catch (e) {
        b.disabled = false; b.textContent = "↩ Devolver";
        if (typeof aviso === "function") aviso(e.message || "Não deu para guardar. Tente de novo.", "erro");
      }
    }));
  }

  window.dvDesenhar = () => desenhar().catch((e) => console.warn(e));
  if (typeof abrir === "function") {                // depois de abrir o projeto (vale também com o fluxo simples)
    const _abrirDv = abrir;
    abrir = async function (nome) { const r = await _abrirDv(nome); window.dvDesenhar(); return r; };
  }
  // prévia ou edição terminou: o corte pode ter mudado a lista
  document.addEventListener("ds:tarefa", (ev) => { if (ev.detail && ev.detail.estado !== "rodando") window.dvDesenhar(); });
  // o Estúdio monta a grade e leva o próximo passo para o inspetor: o cartão acompanha
  new MutationObserver(() => { if (document.getElementById("dv-cartao")) caixa(); })
    .observe(document.body, { attributes: true, attributeFilter: ["class"] });
})();
