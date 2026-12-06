// Editar foto: post, capa e Stories com acabamento de app profissional (divine_studio/imagem.py, config/imagem.yaml).
// A prévia ao vivo usa a MESMA matriz de cor do servidor (feColorMatrix), então o que se vê é o que sai.
(function () {
  const el = (id) => document.getElementById(id);
  const sec = el("imagem");
  if (!sec) return;
  const NOMES = { exposicao: "Exposição", contraste: "Contraste", saturacao: "Saturação", temperatura: "Temperatura",
                  nitidez: "Nitidez", vinheta: "Vinheta" };
  let C = null;            // config da tela (formatos, ajustes...)
  let ed = null;           // edição aberta
  let fmt = "feed45";
  let src = { w: 1, h: 1 };
  let modoFoco = false;
  let tSalvar = null, tCamada = null, pendente = {};

  // ---------------------------------------------------------------- navegação (o menu do topo chama mostrarTela)
  const mostrarOriginal = window.mostrarTela;
  if (typeof mostrarOriginal === "function") {
    window.mostrarTela = function (nome) {
      mostrarOriginal(nome);
      sec.hidden = nome !== "imagem";
      if (nome === "imagem") { document.body.classList.remove("com-lista", "projeto-aberto"); carregar(); }
    };
  }
  document.querySelectorAll('.topo nav button[data-tela="imagem"]').forEach((b) => b.onclick = () => window.mostrarTela("imagem"));

  // ---------------------------------------------------------------- matemática igual à do servidor
  function matriz(a) {
    const c = C.ajustes, v = (k) => Math.max(c[k].min, Math.min(c[k].max, +a[k] || 0));
    const b = 1 + v("exposicao") * c.exposicao.fator, k = 1 + v("contraste") * c.contraste.fator;
    const s = 1 + v("saturacao") * c.saturacao.fator, t = v("temperatura") * c.temperatura.fator;
    const S = [[0.213 + 0.787 * s, 0.715 - 0.715 * s, 0.072 - 0.072 * s],
               [0.213 - 0.213 * s, 0.715 + 0.285 * s, 0.072 - 0.072 * s],
               [0.213 - 0.213 * s, 0.715 - 0.715 * s, 0.072 + 0.928 * s]];
    const T = [1 + t, 1, 1 - t];
    return [0, 1, 2].map((i) => [...S[i].map((x) => T[i] * x * k * b), 0, T[i] * 0.5 * (1 - k)]).flat().concat([0, 0, 0, 1, 0]);
  }
  function caixa(W, H, fx, fy, zoom) {
    const w = src.w, h = src.h;
    zoom = Math.max(1, Math.min(+zoom || 1, 6));
    let cw, ch;
    if (w / h > W / H) { ch = h; cw = h * W / H; } else { cw = w; ch = w * H / W; }
    cw /= zoom; ch /= zoom;
    const cx = Math.min(Math.max(fx * w, cw / 2), w - cw / 2), cy = Math.min(Math.max(fy * h, ch / 2), h - ch / 2);
    return [cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2];
  }
  function recorte() {
    const r = (ed.recortes || {})[fmt] || {}, f = ed.foco || { x: 0.5, y: 0.5 };
    return { x: r.x ?? f.x ?? 0.5, y: r.y ?? f.y ?? 0.5, zoom: r.zoom || 1 };
  }

  // ---------------------------------------------------------------- abrir
  async function carregar() {
    if (!C) {
      try { C = await api("/api/imagem/config"); } catch (e) { alert(e.message); return; }
      montarControles();
    } else {
      try { C.recentes = (await api("/api/imagem/config")).recentes; } catch (e) { /* segue com a lista antiga */ }
    }
    desenharRecentes();
  }
  function desenharRecentes() {
    const r = C.recentes || [];
    el("im-recentes").innerHTML = r.length ? `<h2>Fotos recentes</h2><div class="im-recentes">${r.map((x) =>
      `<button class="im-rec" data-id="${esc(x.id)}" title="${esc(x.nome)}"><img loading="lazy" alt="" src="/imagem/foto.jpg?id=${encodeURIComponent(x.id)}&w=240">
        <span>${esc(x.nome)}${x.antes_depois ? " · antes e depois" : ""}${x.exportados ? ` · ${x.exportados} exportado(s)` : ""}</span></button>`).join("")}</div>` : "";
    document.querySelectorAll("#im-recentes [data-id]").forEach((b) => b.onclick = () => abrir(b.dataset.id));
  }
  async function abrir(id) {
    let st;
    try { st = await api("/api/imagem/estado?id=" + encodeURIComponent(id)); } catch (e) { alert(e.message); return; }
    ed = st.edicao; src = { w: st.largura, h: st.altura };
    fmt = C.formatos[ed.formato] ? ed.formato : Object.keys(C.formatos)[0];
    el("im-vazio").hidden = true; el("im-editor").hidden = false; el("im-acervo").hidden = true;
    el("im-nome").textContent = ed.nome || "";
    const foto = el("im-foto");
    foto.onload = () => posicionar();
    foto.src = `/imagem/foto.jpg?id=${encodeURIComponent(ed.id)}&w=1600`;
    const t = ed.texto || {};
    el("im-frase").value = t.frase || ""; el("im-chave").value = t.chave || ""; el("im-fecho").value = t.fecho || "";
    el("im-posicao").value = t.posicao || C.texto.posicao || "baixo";
    el("im-versao").value = t.versao || C.texto.versao || "escura";
    el("im-logo").checked = ed.logo !== false;
    el("im-ad").checked = !!ed.antes_depois;
    el("im-saida").innerHTML = "";
    desenharFormatos(); lerAjustes(); revisao(st.revisao); camada();
  }
  async function enviar(arquivo) {
    if (!arquivo) return;
    if (!/^image\//.test(arquivo.type) && !/\.(jpe?g|png|webp)$/i.test(arquivo.name)) { alert("Só fotos: JPG, PNG ou WEBP."); return; }
    aviso("Abrindo a foto…");
    try {
      const r = await fetch("/api/imagem/enviar?nome=" + encodeURIComponent(arquivo.name), { method: "POST", body: arquivo });
      const j = await r.json();
      if (!r.ok) throw new Error(j.erro || "falha no envio");
      if (j.antes_depois) aviso("O nome parece de antes e depois: a foto ficou marcada e não sai para postar.", "erro");
      await abrir(j.id);
    } catch (e) { alert(e.message); }
  }

  // ---------------------------------------------------------------- controles
  function montarControles() {
    el("im-ajustes").innerHTML = Object.keys(NOMES).map((k) => {
      const a = C.ajustes[k];
      return `<label class="im-aj"><span>${NOMES[k]}</span><input type="range" id="im-a-${k}" min="${a.min}" max="${a.max}" step="1" value="0">
        <output id="im-v-${k}">0</output></label>`;
    }).join("");
    Object.keys(NOMES).forEach((k) => {
      const r = el("im-a-" + k);
      r.oninput = () => { ed.ajustes[k] = +r.value; el("im-v-" + k).textContent = r.value; filtro(); salvarDepois({ ajustes: ed.ajustes }); camada(); };
      r.ondblclick = () => { r.value = 0; r.oninput(); };
    });
  }
  function lerAjustes() {
    ed.ajustes = ed.ajustes || {};
    Object.keys(NOMES).forEach((k) => { const v = Math.round(+ed.ajustes[k] || 0); el("im-a-" + k).value = v; el("im-v-" + k).textContent = v; });
    filtro();
  }
  function filtro() {
    el("im-matriz").setAttribute("values", matriz(ed.ajustes).map((x) => x.toFixed(5)).join(" "));
    const n = Math.max(0, +ed.ajustes.nitidez || 0) / 100 * 0.45;
    el("im-nitidez").setAttribute("kernelMatrix", `0 ${-n} 0 ${-n} ${1 + 4 * n} ${-n} 0 ${-n} 0`);
    const v = C.ajustes.vinheta, a = Math.min(1, Math.max(0, +ed.ajustes.vinheta || 0) * v.fator);
    el("im-vinheta").style.background = a > 0 ?
      `radial-gradient(ellipse farthest-corner at center, rgba(0,0,0,0) ${v.inicio * 100}%, rgba(0,0,0,${a.toFixed(3)}) 100%)` : "none";
  }
  function desenharFormatos() {
    el("im-formatos").innerHTML = Object.entries(C.formatos).map(([k, f]) =>
      `<button class="chip ${k === fmt ? "ativo" : ""}" data-fmt="${k}">${esc(f.nome)}</button>`).join("");
    document.querySelectorAll("#im-formatos [data-fmt]").forEach((b) => b.onclick = () => {
      fmt = b.dataset.fmt; ed.formato = fmt; desenharFormatos(); posicionar(); camada(); salvarDepois({ formato: fmt });
    });
  }

  // ---------------------------------------------------------------- palco: quadro, foto, guias
  function posicionar() {
    if (!ed || el("im-editor").hidden) return;
    const f = C.formatos[fmt], W = f.largura, H = f.altura;
    const palco = el("im-palco"), q = el("im-quadro");
    const maxW = Math.max(200, palco.clientWidth - 8), maxH = Math.max(260, Math.min(window.innerHeight * 0.7, 720));
    let qh = maxH, qw = qh * W / H;
    if (qw > maxW) { qw = maxW; qh = qw * H / W; }
    q.style.width = qw + "px"; q.style.height = qh + "px";
    const r = recorte(), [x0, y0, x1] = caixa(W, H, r.x, r.y, r.zoom), esc_ = qw / (x1 - x0);
    const foto = el("im-foto");
    foto.style.width = src.w * esc_ + "px"; foto.style.height = src.h * esc_ + "px";
    foto.style.left = -x0 * esc_ + "px"; foto.style.top = -y0 * esc_ + "px";
    el("im-zoom").value = r.zoom;
    const fo = ed.foco || { x: 0.5, y: 0.5 }, mk = el("im-marca-foco");
    mk.style.left = (fo.x * src.w - x0) * esc_ + "px"; mk.style.top = (fo.y * src.h - y0) * esc_ + "px";
    guias(f, qh);
  }
  function guias(f, qh) {
    const k = qh / f.altura, z = f.zona_morta, af = f.area_feed;
    let h = "";
    if (z) h += `<div class="im-zona" style="top:0;height:${z.topo * k}px"><span>zona morta</span></div>
                 <div class="im-zona" style="bottom:0;height:${z.base * k}px"><span>zona morta</span></div>`;
    if (af) { const t = (f.altura - af.altura) / 2 * k;
      h += `<div class="im-feed" style="top:${t}px;height:${af.altura * k}px"><span>área do feed (grade do perfil 3:4)</span></div>`; }
    el("im-guias").innerHTML = h;
  }
  window.addEventListener("resize", () => posicionar());

  (function arrastar() {
    const q = el("im-quadro");
    let ini = null;
    q.addEventListener("pointerdown", (e) => {
      if (!ed) return;
      if (modoFoco) {                                 // ◎ toque no rosto: todos os formatos centram nele
        const f = C.formatos[fmt], r = recorte(), [x0, y0, x1] = caixa(f.largura, f.altura, r.x, r.y, r.zoom);
        const b = q.getBoundingClientRect(), k = (x1 - x0) / b.width;
        ed.foco = { x: Math.min(1, Math.max(0, (x0 + (e.clientX - b.left) * k) / src.w)),
                    y: Math.min(1, Math.max(0, (y0 + (e.clientY - b.top) * k) / src.h)) };
        const zooms = {};
        Object.entries(ed.recortes || {}).forEach(([fk, v]) => { if (v.zoom > 1) zooms[fk] = { x: ed.foco.x, y: ed.foco.y, zoom: v.zoom }; });
        ed.recortes = zooms;
        modoFoco = false; el("im-b-foco").classList.remove("ativo"); q.classList.remove("mirando");
        posicionar(); camada(); salvarDepois({ foco: ed.foco, recortes: ed.recortes });
        aviso("Ponto de foco marcado: todos os formatos centram nele ✓");
        return;
      }
      ini = { x: e.clientX, y: e.clientY, r: recorte() };
      q.setPointerCapture(e.pointerId); q.classList.add("arrastando");
    });
    q.addEventListener("pointermove", (e) => {
      if (!ini) return;
      const f = C.formatos[fmt], [x0, , x1] = caixa(f.largura, f.altura, ini.r.x, ini.r.y, ini.r.zoom);
      const k = (x1 - x0) / q.getBoundingClientRect().width;
      const cx = ini.r.x * src.w - (e.clientX - ini.x) * k, cy = ini.r.y * src.h - (e.clientY - ini.y) * k;
      const [a0, b0, a1, b1] = caixa(f.largura, f.altura, cx / src.w, cy / src.h, ini.r.zoom);   // preso nas bordas
      ed.recortes = ed.recortes || {};
      ed.recortes[fmt] = { x: (a0 + a1) / 2 / src.w, y: (b0 + b1) / 2 / src.h, zoom: ini.r.zoom };
      posicionar();
    });
    const soltar = () => { if (!ini) return; ini = null; q.classList.remove("arrastando"); camada(); salvarDepois({ recortes: ed.recortes }); };
    q.addEventListener("pointerup", soltar); q.addEventListener("pointercancel", soltar);
    q.addEventListener("wheel", (e) => {
      if (!ed) return;
      e.preventDefault();
      zoom(recorte().zoom * (e.deltaY < 0 ? 1.06 : 1 / 1.06));
    }, { passive: false });
  })();
  function zoom(z) {
    const r = recorte();
    ed.recortes = ed.recortes || {};
    ed.recortes[fmt] = { x: r.x, y: r.y, zoom: Math.max(1, Math.min(4, z)) };
    posicionar(); camada(); salvarDepois({ recortes: ed.recortes });
  }
  el("im-zoom").oninput = (e) => zoom(+e.target.value);

  // ---------------------------------------------------------------- salvar, camada do texto e revisão
  function salvarDepois(campos) {
    Object.assign(pendente, campos);
    clearTimeout(tSalvar);
    tSalvar = setTimeout(salvarJa, 350);
  }
  async function salvarJa() {
    clearTimeout(tSalvar);
    if (!ed || !Object.keys(pendente).length) return;
    const campos = pendente; pendente = {};
    try {
      const r = await api("/api/imagem/salvar", { id: ed.id, ...campos });
      revisao(r.revisao);
    } catch (e) { alert(e.message); }
  }
  function camada() {
    clearTimeout(tCamada);
    tCamada = setTimeout(async () => {
      if (!ed) return;
      await salvarJa();
      const img = el("im-camada"), url = `/imagem/camada.png?id=${encodeURIComponent(ed.id)}&fmt=${fmt}&w=720&v=${Date.now()}`;
      const nova = new Image();
      nova.onload = () => { img.src = url; img.hidden = false; };
      nova.src = url;
    }, 420);
  }
  function revisao(r) {
    r = r || { erros: [], avisos: [] };
    el("im-revisao").innerHTML = r.erros.map((x) => `<p class="im-erro">⛔ ${esc(x)}</p>`).join("") +
      r.avisos.map((x) => `<p class="im-aviso">⚠ ${esc(x)}</p>`).join("") +
      (!r.erros.length && (el("im-frase").value || el("im-chave").value || el("im-fecho").value) ? '<p class="im-ok">Texto revisado pelo compliance ✓</p>' : "");
    const ad = el("im-ad").checked;
    el("im-b-exportar").disabled = ad || r.erros.length > 0;
    el("im-bloqueio").textContent = ad ? C.antes_depois : (r.erros.length ? "Corrija o texto para exportar." : "");
  }

  el("im-b-texto").onclick = () => {
    ed.texto = { frase: el("im-frase").value.trim(), chave: el("im-chave").value.trim(), fecho: el("im-fecho").value.trim(),
                 posicao: el("im-posicao").value, versao: el("im-versao").value };
    salvarDepois({ texto: ed.texto }); camada();
  };
  ["im-frase", "im-chave", "im-fecho"].forEach((id) => el(id).addEventListener("keydown", (e) => { if (e.key === "Enter") el("im-b-texto").click(); }));
  ["im-posicao", "im-versao"].forEach((id) => el(id).onchange = () => el("im-b-texto").click());
  el("im-b-tirar-texto").onclick = () => {
    ["im-frase", "im-chave", "im-fecho"].forEach((id) => el(id).value = "");
    el("im-b-texto").click();
  };
  el("im-logo").onchange = () => { ed.logo = el("im-logo").checked; salvarDepois({ logo: ed.logo }); camada(); };
  el("im-ad").onchange = () => { ed.antes_depois = el("im-ad").checked; salvarDepois({ antes_depois: ed.antes_depois }); salvarJa(); };
  el("im-b-auto").onclick = async () => {
    await salvarJa();
    try {
      const r = await api("/api/imagem/auto", { id: ed.id, fmt });
      ed.ajustes = r.ajustes; lerAjustes(); camada();
      aviso("✦ Auto: luz e contraste ajustados, cor natural mantida");
    } catch (e) { alert(e.message); }
  };
  el("im-b-zerar").onclick = () => { Object.keys(NOMES).forEach((k) => ed.ajustes[k] = 0); lerAjustes(); salvarDepois({ ajustes: ed.ajustes }); camada(); };
  el("im-b-foco").onclick = () => {
    modoFoco = !modoFoco;
    el("im-b-foco").classList.toggle("ativo", modoFoco); el("im-quadro").classList.toggle("mirando", modoFoco);
    if (modoFoco) aviso("Toque no rosto (ou no ponto principal) da foto");
  };
  el("im-b-final").onclick = async () => {
    await salvarJa();
    const caixaFinal = el("im-final");
    caixaFinal.innerHTML = `<figure><img alt="Como sai" src="/imagem/render.jpg?id=${encodeURIComponent(ed.id)}&fmt=${fmt}&w=1080&v=${Date.now()}">
      <figcaption>${esc(C.formatos[fmt].nome)}: arquivo final, feito no Mac (toque para fechar)</figcaption></figure>`;
    caixaFinal.hidden = false;
  };
  el("im-final").onclick = () => { el("im-final").hidden = true; };
  el("im-b-exportar").onclick = async () => {
    await salvarJa();
    const b = el("im-b-exportar");
    b.disabled = true; b.textContent = "Exportando…";
    try {
      const r = await api("/api/imagem/exportar", { id: ed.id });
      el("im-saida").innerHTML = `<p class="im-ok">${r.arquivos.length} formatos prontos ✓ · cópia em <code>${esc(r.pasta)}</code></p>
        <div class="im-exportados">${r.arquivos.map((a) => {
          const u = `/imagem/arquivo?id=${encodeURIComponent(ed.id)}&f=${encodeURIComponent(a.arquivo)}`;
          return `<a href="${u}" download="${esc(a.arquivo)}" target="_blank" rel="noopener"><img alt="" src="${u}&v=${Date.now()}"><span>${esc(a.nome)}</span></a>`;
        }).join("")}</div>` + (r.avisos || []).map((x) => `<p class="im-aviso">⚠ ${esc(x)}</p>`).join("");
      aviso("Exportado: Feed, Stories, Quadrado e Capa ✓");
    } catch (e) { alert(e.message); }
    finally { b.textContent = "⬇ Exportar todos os formatos"; revisaoAtual(); }
  };
  async function revisaoAtual() {
    try { revisao((await api("/api/imagem/estado?id=" + encodeURIComponent(ed.id))).revisao); } catch (e) { /* mantém */ }
  }

  // ---------------------------------------------------------------- abrir foto: arquivo, arrastar e soltar, acervo
  el("im-arquivo").onchange = (e) => { enviar(e.target.files[0]); e.target.value = ""; };
  el("im-arquivo2").onchange = (e) => { enviar(e.target.files[0]); e.target.value = ""; };
  ["dragover", "drop"].forEach((ev) => sec.addEventListener(ev, (e) => {
    if (!e.dataTransfer || ![...(e.dataTransfer.types || [])].includes("Files")) return;
    e.preventDefault();
    if (ev === "drop") enviar(e.dataTransfer.files[0]);
  }));
  el("im-b-nova").onclick = async () => { await salvarJa(); el("im-editor").hidden = true; el("im-vazio").hidden = false; ed = null; carregar(); };
  el("im-b-acervo").onclick = () => { const a = el("im-acervo"); a.hidden = !a.hidden; if (!a.hidden) buscarAcervo(); };
  let tBusca = null;
  el("im-ac-busca").oninput = () => { clearTimeout(tBusca); tBusca = setTimeout(buscarAcervo, 350); };
  async function buscarAcervo() {
    const g = el("im-ac-grade");
    let r;
    try { r = await api("/api/acervo?n=30&q=" + encodeURIComponent(el("im-ac-busca").value.trim())); }
    catch (e) { g.innerHTML = `<p class="dica">${esc(e.message)}</p>`; return; }
    g.innerHTML = r.imagens.map((x) => `<button class="im-ac" data-f="${esc(x.arquivo)}" title="${esc(x.arquivo)}">
        <img loading="lazy" alt="" src="/acervo.img?f=${encodeURIComponent(x.arquivo)}&w=200"><span>${esc(x.arquivo.split("/").pop())}</span></button>`).join("")
      || '<p class="dica">Nada no acervo com essas palavras.</p>';
    document.querySelectorAll("#im-ac-grade [data-f]").forEach((b) => b.onclick = async () => {
      try { const j = await api("/api/imagem/acervo", { f: b.dataset.f }); await abrir(j.id); }
      catch (e) { alert(e.message); }
    });
  }
})();
