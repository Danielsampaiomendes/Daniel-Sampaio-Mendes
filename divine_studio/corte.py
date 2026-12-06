"""Corte limpo: tira enrolação, muletas ("hum", "ééé"), gaguejos, takes repetidos e pausas longas, a partir da transcrição.

Liga no projeto.yaml com `corte_limpo: true` (vale para todos os clipes com fala) ou por clipe.
Trechos que o automático não pega: `remover_trechos: ["frase exata que saiu ruim"]`.
Trecho bom que o automático tirou: `manter_trechos: ["frase exata"]` (nenhuma palavra dela sai).
O resultado de cada clipe fica em trabalho/cortes.md (resumo no topo) para revisar antes de exportar.
Regras: config/edicao.yaml > corte (respiro, gaguejo, tomadas, começo do hook) e preferencias.yaml > corte.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .config import load

_FIM_FRASE = re.compile(r"[.!?…]+[\"')\]]*$")


def _cfg() -> dict:
    """Regras do corte. As do corte profissional ficam em config/edicao.yaml > corte; as de sempre
    (preferencias.yaml > corte, que o painel e o comando `regra` ajustam) valem por cima quando a chave é a mesma."""
    cfg = dict(load("edicao").get("corte") or {})
    cfg.update(load("preferencias").get("corte") or {})
    return cfg


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", t)


def _padroes_muleta(cfg: dict) -> list:
    out = []
    for p in cfg.get("muletas_padroes") or []:
        try:
            out.append(re.compile(str(p)))
        except re.error:
            pass                                      # regra mal escrita no YAML não derruba a edição
    return out


def _e_muleta(texto: str, muletas: set, padroes: list | tuple = ()) -> bool:
    bruto = texto.lower().strip(" .,!?…:;\"'")
    n = normalizar(texto)
    if bruto in muletas or n in {normalizar(m) for m in muletas if normalizar(m)}:
        return True
    return bool(n) and any(rx.fullmatch(n) for rx in padroes)


def _gap(p: dict, q: dict) -> float:
    """Silêncio entre duas palavras (0 quando a transcrição não trouxe o tempo)."""
    try:
        return float(q["inicio"]) - float(p["fim"])
    except (KeyError, TypeError, ValueError):
        return 0.0


def _fim_de_frase(texto: str) -> bool:
    return bool(_FIM_FRASE.search(str(texto).strip()))


def _cobertura(a: list, b: list) -> float:
    """Quanto das palavras de `a` aparece em `b` (0 a 1)."""
    if not a:
        return 0.0
    resto = list(b)
    n = 0
    for w in a:
        if w in resto:
            resto.remove(w)
            n += 1
    return n / len(a)


def _fim_da_tomada(palavras: list, vivos: list, j: int, pausa_frase: float) -> int:
    """Posição (em `vivos`) da última palavra da tomada que começa em j: vai até o fim da frase ou uma pausa longa."""
    k = j
    while k + 1 < len(vivos):
        p, q = palavras[vivos[k]], palavras[vivos[k + 1]]
        if _fim_de_frase(p["texto"]) or _gap(p, q) >= pausa_frase:
            break
        k += 1
    return k


def _tomadas_repetidas(palavras: list, norm: list, fora: dict, cfg: dict) -> None:
    """A pessoa errou e falou de novo: fica só a última tomada boa (marca as outras em `fora`)."""
    k_min = int(cfg.get("retake_min_palavras", 3))
    janela = int(cfg.get("retake_janela_palavras", 25))
    semelhanca = float(cfg.get("retake_semelhanca", 0.5))
    cobertura_min = float(cfg.get("retake_cobertura", 0.8))
    boa = float(cfg.get("retake_tomada_boa", 0.6))
    pausa_frase = float(cfg.get("frase_pausa_s", 0.7))

    # 1) recomeço com as mesmas palavras ("O laser de CO2 ele... O laser de CO2 trabalha por dentro")
    vivos = [i for i in range(len(norm)) if i not in fora and norm[i]]
    seq = [norm[x] for x in vivos]
    i = 0
    while i < len(vivos):
        achou = False
        for j in range(i + 1, min(len(vivos) - k_min + 1, i + janela + 1)):
            if seq[i:i + k_min] != seq[j:j + k_min]:
                continue
            a_txt = [palavras[vivos[x]]["texto"] for x in range(i, j)]
            if any(_fim_de_frase(t) for t in a_txt[:-1]):
                break                     # já havia uma frase inteira antes: é outra frase, não outra tomada
            a, b = seq[i:j], seq[j:j + (j - i)]
            fim_b = _fim_da_tomada(palavras, vivos, min(j + k_min - 1, len(vivos) - 1), pausa_frase)
            nova = seq[j:fim_b + 1]
            if len(nova) < boa * len(a) and nova[:-1] == a[:len(nova) - 1]:
                # a nova tomada foi largada no meio ("...da pele. O laser de [pausa]"): fica a anterior, que estava boa
                for x in range(j, fim_b + 1):
                    fora.setdefault(vivos[x], "take repetido")
                i = fim_b + 1
                achou = True
                break
            if len(a) > k_min + 2 and SequenceMatcher(None, a, b).ratio() < semelhanca:
                continue                  # só o começo se repete ("O laser de CO2..." em duas frases diferentes)
            if _fim_de_frase(a_txt[-1]) and _cobertura(a, seq[j:j + 2 * len(a)]) < cobertura_min:
                continue                  # frase completa com conteúdo próprio (estrutura paralela, não erro)
            for x in range(i, j):
                fora.setdefault(vivos[x], "take repetido")
            i = j
            achou = True
            break
        if not achou:
            i += 1

    # 2) a frase inteira dita de novo, com outras palavras no meio ("O laser elimina gordura. O laser de CO2
    #    elimina a gordura localizada."): começa igual e a primeira cabe quase toda na segunda
    vivos = [i for i in range(len(norm)) if i not in fora and norm[i]]
    frases, atual = [], []
    for k, x in enumerate(vivos):
        atual.append(x)
        prox = vivos[k + 1] if k + 1 < len(vivos) else None
        if prox is None or _fim_de_frase(palavras[x]["texto"]) or _gap(palavras[x], palavras[prox]) >= pausa_frase:
            frases.append(atual)
            atual = []
    k = 0
    while k + 1 < len(frases):
        f1, f2 = [norm[x] for x in frases[k]], [norm[x] for x in frases[k + 1]]
        if len(f1) >= 2 and f1[:2] == f2[:2]:
            if len(f2) < boa * len(f1):
                if _cobertura(f2, f1) >= cobertura_min:     # a de depois é o começo da anterior, largado no meio
                    for x in frases[k + 1]:
                        fora.setdefault(x, "take repetido")
                    del frases[k + 1]
                    continue
            elif _cobertura(f1, f2) >= cobertura_min:
                for x in frases[k]:
                    fora.setdefault(x, "take repetido")
        k += 1


def _gaguejos(palavras: list, norm: list, fora: dict, cfg: dict) -> None:
    """Palavra repetida colada ("eu eu acho", "o o laser") e palavra começada e largada ("co- colágeno")."""
    if not cfg.get("gaguejo_ativo", True):
        return
    manter = {normalizar(str(x)) for x in cfg.get("gaguejo_manter") or []}
    gap_max = float(cfg.get("gaguejo_pausa_max_s", 0.8))
    vivos = [i for i in range(len(norm)) if i not in fora and norm[i]]
    for a, b in zip(vivos, vivos[1:]):
        t = str(palavras[a]["texto"]).strip()
        if _fim_de_frase(t) or _gap(palavras[a], palavras[b]) > gap_max:
            continue                      # "...é. É muito bom": são duas frases, não gaguejo
        if t.endswith("-") or (norm[a] == norm[b] and norm[a] not in manter):
            fora[a] = "gaguejo"
    # duas palavras repetidas coladas ("o laser o laser de CO2"): sai o primeiro par
    vivos = [i for i in range(len(norm)) if i not in fora and norm[i]]
    for k in range(len(vivos) - 3):
        w = vivos[k:k + 4]
        if any(x in fora for x in w):
            continue
        par1, par2 = [norm[x] for x in w[:2]], [norm[x] for x in w[2:]]
        if par1 != par2 or set(par1) <= manter or any(_fim_de_frase(palavras[x]["texto"]) for x in w[:2]):
            continue
        if all(_gap(palavras[x], palavras[y]) <= gap_max for x, y in zip(w, w[1:])):
            fora[w[0]] = fora[w[1]] = "gaguejo"


def _marcar_frases(palavras: list, norm: list, fora: dict, frases: list, motivo: str | None) -> None:
    """Acha cada frase no texto bruto e no texto que sobra; motivo None = devolve as palavras (manter_trechos)."""
    vivos = [i for i in range(len(norm)) if i not in fora and norm[i]]
    seq = [norm[i] for i in vivos]
    for frase in frases or []:
        alvo = [normalizar(w) for w in str(frase).split() if normalizar(w)]
        n = len(alvo)
        if not n:
            continue
        idxs = []
        for i in range(len(norm) - n + 1):
            if norm[i:i + n] == alvo:
                idxs.append(range(i, i + n))
        for k in range(len(seq) - n + 1):
            if seq[k:k + n] == alvo:
                idxs.append(range(vivos[k], vivos[k + n - 1] + 1))
        for r in idxs:
            for x in r:
                if motivo:
                    fora[x] = motivo
                elif norm[x]:
                    fora.pop(x, None)


def marcar_remocoes(palavras: list, remover_trechos: list | None = None, so_pedidas: bool = False,
                    manter_trechos: list | None = None) -> dict:
    """{índice: motivo} das palavras que saem. `so_pedidas`: só as frases de remover_trechos (corte_limpo: so_frases).
    `manter_trechos`: frases que nunca saem (o automático tirou algo bom)."""
    cfg = _cfg()
    fora: dict = {}
    norm = [normalizar(str(p["texto"])) for p in palavras]

    if not so_pedidas:
        muletas = set(cfg.get("muletas", []))
        padroes = _padroes_muleta(cfg)
        for i, p in enumerate(palavras):
            if _e_muleta(str(p["texto"]), muletas, padroes):
                fora[i] = "muleta"
        _gaguejos(palavras, norm, fora, cfg)
        _tomadas_repetidas(palavras, norm, fora, cfg)
        if manter_trechos:
            _marcar_frases(palavras, norm, fora, manter_trechos, None)

    # frases pedidas: procuradas no texto bruto e também no texto que SOBRA depois de tirar muletas e takes, que é
    # o texto que aparece na legenda e nos pontos "!" (ex.: "O laser né elimina..." some com "O laser elimina...")
    _marcar_frases(palavras, norm, fora, remover_trechos or [], "removido no projeto")
    return fora


def segmentos(palavras: list, fora: dict, inicio: float, fim: float, gancho: bool = False) -> list:
    """Trechos [(a, b)] mantidos, com pausas longas encurtadas para um respiro natural antes e depois da fala.

    Nenhum corte cai dentro de uma palavra que fica: o respiro é limitado pela palavra vizinha (mesmo a que saiu).
    `gancho`: é o começo do vídeo; a fala entra direto e, nos primeiros segundos, as pausas ficam curtas.
    """
    cfg = _cfg()
    limite = float(cfg.get("cortar_pausas_acima_s", 0.9))
    natural = float(cfg.get("pausa_natural_s", 0.5))
    r_antes = float(cfg.get("respiro_antes_s", natural / 2))
    r_depois = float(cfg.get("respiro_depois_s", natural / 2))
    r_meio = float(cfg.get("respiro_corte_meio_s", 0.08))
    guarda = float(cfg.get("protecao_palavra_s", 0.02))
    antes, depois = float(cfg.get("margem_antes_s", 0.12)), float(cfg.get("margem_depois_s", 0.3))
    minimo = float(cfg.get("trecho_minimo_s", 0.5))
    g = cfg.get("gancho") or {}
    g_ativo = gancho and g.get("ativo", True)
    g_janela = float(g.get("janela_s", 3.0))

    todas = sorted(range(len(palavras)), key=lambda i: float(palavras[i]["inicio"]))
    mantidas = [i for i in todas if i not in fora and inicio <= float(palavras[i]["inicio"]) < fim]
    if not mantidas:
        return []
    pos = {i: k for k, i in enumerate(todas)}

    def vizinho(i, passo):
        k = pos[i] + passo
        return palavras[todas[k]] if 0 <= k < len(todas) else None

    def depois_de(i, respiro):
        # respiro depois da palavra, sem encostar na próxima (nem na que saiu: ela não pode vazar no áudio)
        p, nx = palavras[i], vizinho(i, 1)
        livre = (float(nx["inicio"]) if nx else fim) - float(p["fim"])
        return min(fim, float(p["fim"]) + max(0.0, min(respiro, livre - guarda)))

    def antes_de(i, respiro):
        p, pv = palavras[i], vizinho(i, -1)
        livre = float(p["inicio"]) - (float(pv["fim"]) if pv else inicio)
        return max(inicio, float(p["inicio"]) - max(0.0, min(respiro, livre - guarda)))

    a = antes_de(mantidas[0], float(g.get("respiro_inicio_s", 0.05)) if g_ativo else antes)
    segs, motivos_meio, acum = [], [], 0.0
    for i, j in zip(mantidas, mantidas[1:]):
        p, q = palavras[i], palavras[j]
        no_meio = [fora[x] for x in todas[pos[i] + 1:pos[j]] if x in fora]
        gap = float(q["inicio"]) - float(p["fim"])
        no_gancho = g_ativo and acum + (float(p["fim"]) - a) < g_janela
        lim = float(g.get("pausa_max_s", 0.35)) if no_gancho else limite
        if no_meio or gap > lim:
            if no_gancho:
                rd, ra = float(g.get("respiro_depois_s", 0.1)), float(g.get("respiro_antes_s", 0.06))
            else:
                rd, ra = r_depois, r_antes
            if no_meio and not any(m in ("take repetido", "removido no projeto") for m in no_meio):
                # muleta ou gaguejo no meio da frase: emenda quase colada; o respiro inteiro só do lado em que
                # havia mesmo uma pausa longa ("...por dentro. [pausa] eu eu acho")
                if _gap(p, vizinho(i, 1)) <= lim:
                    rd = min(rd, r_meio)
                if _gap(vizinho(j, -1), q) <= lim:
                    ra = min(ra, r_meio)
            b, a2 = depois_de(i, rd), antes_de(j, ra)
            if a2 <= b and not no_meio:
                continue                                # o respiro dos dois lados já cobre a pausa: não corta
            segs.append((a, b))
            # o corte do hook não volta na junção de trechos curtos (é ele que faz a fala entrar direto)
            motivos_meio.append(no_meio or (["gancho"] if no_gancho else []))
            acum += b - a
            a = max(a2, b)                              # tempos encavalados na transcrição: nunca repete áudio
    segs.append((a, depois_de(mantidas[-1], depois)))

    # junta trechos curtos demais com o vizinho (corte em cima de corte fica nervoso), mas só quando o que foi
    # tirado entre eles era pausa: juntar por cima de uma muleta ou tomada cortada traria ela de volta
    junt = []
    for k, s in enumerate(segs):
        so_pausa = k > 0 and not motivos_meio[k - 1]
        if junt and so_pausa and (s[1] - s[0] < minimo or junt[-1][1] - junt[-1][0] < minimo) \
                and s[0] - junt[-1][1] < 1.2:
            junt[-1] = (junt[-1][0], s[1])
        else:
            junt.append(s)
    return [(round(x, 3), round(y, 3)) for x, y in junt if y - x > 0.05]


def segmentos_sem_frases(palavras: list, fora: dict, inicio: float, fim: float) -> list:
    """corte_limpo: so_frases (ligado por "✂ Tirar esta frase" num projeto sem corte limpo): o clipe fica inteiro,
    com pausas e muletas, e só os trechos das frases marcadas saem."""
    buracos, k = [], 0
    idx = sorted(i for i in fora if inicio <= palavras[i]["inicio"] < fim)
    while k < len(idx):
        j = k
        while j + 1 < len(idx) and idx[j + 1] == idx[j] + 1:
            j += 1
        a = float(palavras[idx[k]]["inicio"]) - 0.04
        b = float(palavras[idx[j]]["fim"]) + 0.04
        prox = idx[j] + 1
        if prox < len(palavras):
            b = min(b, float(palavras[prox]["inicio"]) - 0.02)
        buracos.append((max(inicio, a), min(fim, b)))
        k = j + 1
    segs, t = [], inicio
    for a, b in buracos:
        if a - t > 0.05:
            segs.append((round(t, 3), round(a, 3)))
        t = max(t, b)
    if fim - t > 0.05:
        segs.append((round(t, 3), round(fim, 3)))
    return segs


def inicio_pelo_som(arquivo, palavra_ini: float, nao_antes_de: float = 0.0) -> float | None:
    """Onde a voz começa de verdade perto da 1ª palavra do hook (a transcrição às vezes marca a palavra tarde e o
    corte comeria o começo dela). Procura só um pouco antes da marcação: nunca traz um respiro de volta."""
    g = _cfg().get("gancho") or {}
    if not g.get("ajuste_pelo_som", True):
        return None
    a = max(nao_antes_de, palavra_ini - float(g.get("busca_som_s", 0.15)), 0.0)
    dur = palavra_ini + 0.1 - a
    if dur <= 0.05:
        return None
    try:
        import subprocess

        import numpy as np
        sr = 16000
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{dur:.3f}", "-i", str(arquivo),
                            "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True, timeout=30)
        x = np.frombuffer(r.stdout, np.float32)
        hop = sr // 100                                   # janelas de 10 ms
        n = len(x) // hop
        if r.returncode != 0 or n < 5:
            return None
        db = 20 * np.log10(np.sqrt((x[:n * hop].reshape(n, hop).astype(np.float64) ** 2).mean(axis=1)) + 1e-6)
        piso, pico = float(np.percentile(db, 10)), float(db.max())
        if pico - piso < 12:
            return None                                   # sem silêncio claro antes da voz: fica a marcação
        k = int(np.argmax(db >= piso + 0.3 * (pico - piso)))
        return round(a + k * hop / sr, 3)
    except Exception:
        return None


_NOMES_MOTIVO = {"pausa": "Pausas longas encurtadas", "muleta": "Muletas (\"ahn\", \"éé\", \"hum\")",
                 "gaguejo": "Gaguejos e palavra repetida", "take repetido": "Tomadas repetidas (ficou a última boa)",
                 "removido no projeto": "Frases tiradas por você", "inicio": "Silêncio antes da primeira palavra",
                 "fim": "Silêncio depois da última palavra"}


def balanco(palavras: list, fora: dict, segs: list, inicio: float, fim: float) -> dict:
    """{motivo: [vezes, segundos]} do que saiu entre os trechos mantidos (para o relatório do corte).

    Cada palavra que saiu conta o próprio tempo no motivo dela; o resto do buraco é silêncio (pausa, começo, fim).
    """
    out: dict = {}

    def soma(motivo, n, seg):
        v = out.setdefault(motivo, [0, 0.0])
        v[0] += n
        v[1] += max(0.0, seg)

    if not segs:
        return out
    buracos = [(inicio, segs[0][0], "inicio")] + [(b1, a2, "pausa") for (_, b1), (a2, _) in zip(segs, segs[1:])] \
        + [(segs[-1][1], fim, "fim")]
    for x, y, silencio in buracos:
        if y - x <= 0.01:
            continue
        dentro = sorted(i for i in fora if x - 0.01 <= float(palavras[i]["inicio"]) < y)
        usado, grupos = 0.0, set()
        for i in dentro:
            w, m = palavras[i], fora[i]
            d = max(0.0, min(y, float(w["fim"])) - max(x, float(w["inicio"])))
            usado += d
            if m in ("muleta", "gaguejo"):
                soma(m, 1, d)                            # muleta e gaguejo contam por palavra
            else:
                soma(m, 0 if m in grupos else 1, d)      # tomada e frase tirada contam uma vez por buraco
                grupos.add(m)
        resto = (y - x) - usado
        if resto > (0.3 if silencio == "pausa" else 0.01):
            soma(silencio, 1, resto)
    return out


def resumo_md(totais: dict, antes_s: float, depois_s: float, entrada_s: float | None = None) -> str:
    """O resumo curto do topo de trabalho/cortes.md (para o Renato conferir de relance)."""
    if antes_s <= 0:
        return ""
    menos = antes_s - depois_s
    linhas = ["## Resumo", "",
              f"Bruto com fala: {antes_s:.1f}s viraram {depois_s:.1f}s ({menos:.1f}s a menos, {100 * menos / antes_s:.0f}%).", ""]
    if entrada_s is not None:
        linhas.append(f"- Hook: a primeira palavra entra em {entrada_s:.2f}s, sem respiro")
    for motivo in ("inicio", "pausa", "muleta", "gaguejo", "take repetido", "removido no projeto", "fim"):
        if motivo in totais:
            n, s = totais[motivo]
            vezes = "" if motivo in ("inicio", "fim") else f"{n}x, "
            linhas.append(f"- {_NOMES_MOTIVO[motivo]}: {vezes}{s:.1f}s".replace(", 0.0s", ""))
    linhas += ["", "Saiu algo que devia ficar? `manter_trechos: [\"frase exata\"]` no projeto.yaml. "
               "Ficou algo ruim? `remover_trechos: [\"frase exata\"]`.", ""]
    return "\n".join(linhas)


_NOMES_DEVOLVER = {"take repetido": "tomada repetida", "gaguejo": "gaguejo"}


def trechos_com_fala(palavras: list, fora: dict, inicio: float, fim: float, arquivo: str = "") -> list:
    """Trechos com palavras que o corte tirou (tomadas repetidas e gaguejos longos), para o cartão ↩ Devolver.

    Cada trecho é a sequência exata de palavras do bruto (com a muleta do meio, se houver), então a mesma frase em
    `manter_trechos` devolve tudo. Regras em config/edicao.yaml > corte > devolver. Não muda o que o corte decide."""
    regra = _cfg().get("devolver") or {}
    motivos = list(regra.get("motivos") or ["take repetido", "gaguejo"])
    min_pal = int(regra.get("min_palavras", 2))
    norm = [normalizar(str(p["texto"])) for p in palavras]
    grupos, atual = [], []
    for i, p in enumerate(palavras):
        dentro = i in fora and inicio <= float(p["inicio"]) < fim and norm[i] and fora[i] != "removido no projeto"
        if dentro:
            atual.append(i)
        elif atual:
            grupos.append(atual)
            atual = []
    if atual:
        grupos.append(atual)
    out = []
    for g in grupos:
        while g and fora[g[0]] == "muleta":
            g = g[1:]                     # muleta na ponta do trecho fica de fora (só a do meio volta junto)
        while g and fora[g[-1]] == "muleta":
            g = g[:-1]
        tipos = [fora[i] for i in g]
        motivo = next((m for m in motivos if m in tipos), None)
        if motivo is None or sum(1 for t in tipos if t != "muleta") < min_pal:
            continue
        texto = " ".join(str(palavras[i]["texto"]).strip() for i in g)
        if [normalizar(w) for w in texto.split() if normalizar(w)] != [norm[i] for i in g]:
            continue                      # palavra com espaço dentro: a frase não voltaria pelo manter_trechos
        out.append({"texto": texto, "motivo": _NOMES_DEVOLVER.get(motivo, motivo), "arquivo": arquivo,
                    "inicio": round(float(palavras[g[0]]["inicio"]), 2), "fim": round(float(palavras[g[-1]]["fim"]), 2)})
    return out


def _gravar_tirados(projeto: dict, tirados: list) -> None:
    """trabalho/cortes.json ao lado do cortes.md: a lista que o painel mostra no cartão ↩ Devolver."""
    if not projeto.get("_pasta"):
        return
    import json
    from pathlib import Path
    try:
        out = Path(projeto["_pasta"]) / "trabalho" / "cortes.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(".cortes.json.tmp")
        tmp.write_text(json.dumps(tirados, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(out)
    except OSError:
        pass                              # a lista é só para a tela: nunca derruba a edição


def expandir_clipes(projeto: dict, transcrever_fn) -> tuple:
    """Troca cada clipe com corte limpo por subclipes (corte seco entre eles). Devolve (clipes, relatorio_md).
    A lista do que saiu com fala vai para trabalho/cortes.json (cartão ↩ Devolver do painel)."""
    from .ingest import probe, resolver
    geral = bool(projeto.get("corte_limpo", False))
    remover = projeto.get("remover_trechos") or []
    manter = projeto.get("manter_trechos") or []
    tirados: list = []
    novos, md = [], []
    totais: dict = {}
    soma_antes = soma_depois = 0.0
    entrada = None
    for n_clipe, c in enumerate(projeto.get("clipes") or []):
        if not c.get("corte_limpo", geral) or c.get("mudo"):
            novos.append(c)
            continue
        arq = resolver(projeto, c["arquivo"])
        info = probe(arq)
        if not info["audio"]:
            novos.append(c)            # b-roll sem trilha de áudio: nada para transcrever
            continue
        pal = transcrever_fn(arq)
        ini = float(c.get("inicio", 0))
        fim = min(float(c.get("fim", info["duracao"])), info["duracao"] or 1e9)
        so_frases = str(c.get("corte_limpo", projeto.get("corte_limpo"))) == "so_frases"
        fora = marcar_remocoes(pal, remover, so_pedidas=so_frases, manter_trechos=manter)
        # o primeiro clipe do vídeo é o do hook: a fala entra direto, sem respiro (config/edicao.yaml > corte.gancho)
        segs = segmentos_sem_frases(pal, fora, ini, fim) if so_frases else \
            segmentos(pal, fora, ini, fim, gancho=n_clipe == 0)
        if not segs:
            novos.append(c)
            md.append(f"## {c['arquivo']}\n\nSem fala reconhecida: clipe mantido inteiro.\n")
            continue
        # hook: a 1ª palavra começa onde a voz começa de verdade (nunca mais tarde que a transcrição)
        if n_clipe == 0 and not so_frases:
            vivas = [i for i, w in enumerate(pal) if i not in fora and segs[0][0] <= w["inicio"] < fim]
            if vivas:
                p0 = min(vivas, key=lambda i: float(pal[i]["inicio"]))
                antes_dela = [float(w["fim"]) for w in pal if float(w["fim"]) <= float(pal[p0]["inicio"])]
                piso = max([ini] + [t + float(_cfg().get("protecao_palavra_s", 0.02)) for t in antes_dela])
                som = inicio_pelo_som(arq, float(pal[p0]["inicio"]), piso)
                resp = float((_cfg().get("gancho") or {}).get("respiro_inicio_s", 0.05))
                if som is not None and max(piso, som - resp) < segs[0][0]:
                    segs[0] = (round(max(piso, som - resp), 3), segs[0][1])   # a voz começou antes da marcação
                entrada = round(min(float(pal[p0]["inicio"]), som if som is not None else 1e9) - segs[0][0], 3)
        for k, (a, b) in enumerate(segs):
            sub = {kk: v for kk, v in c.items() if kk not in ("inicio", "fim", "corte_limpo")}
            sub.update({"inicio": a, "fim": b})
            if k:
                sub["_corte_seco"] = True
            novos.append(sub)
        antes_s = fim - ini
        depois_s = sum(b - a for a, b in segs)
        soma_antes += antes_s
        soma_depois += depois_s
        if not so_frases:
            for motivo, (n, s) in balanco(pal, fora, segs, ini, fim).items():
                t = totais.setdefault(motivo, [0, 0.0])
                t[0] += n
                t[1] += s
        md.append(f"## {c['arquivo']}\n\n{antes_s:.1f}s → {depois_s:.1f}s ({len(segs)} trechos)\n")
        for a, b in segs:
            txt = " ".join(p["texto"] for i, p in enumerate(pal) if i not in fora and a <= p["inicio"] < b)
            md.append(f"- {a:6.2f} a {b:6.2f}: {txt}")
        saiu = {}
        for i, motivo in sorted(fora.items()):
            if ini <= pal[i]["inicio"] < fim:
                saiu.setdefault(motivo, []).append(pal[i]["texto"])
        for motivo, ws in saiu.items():
            md.append(f"- **saiu ({motivo}):** {' '.join(ws)}")
        md.append("")
        if not so_frases:
            tirados += trechos_com_fala(pal, fora, ini, fim, str(c["arquivo"]))
    _gravar_tirados(projeto, tirados)
    topo = resumo_md(totais, soma_antes, soma_depois, entrada)
    return novos, (topo + "\n" if topo else "") + "\n".join(md)
