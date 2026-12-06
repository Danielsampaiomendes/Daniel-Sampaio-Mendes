"""Legenda da fala na tela, sincronizada palavra a palavra (nível CapCut).

Fonte fixa da marca (não entra no rodízio). A fala passa por limpeza ("né", "ahn", gagueira), dicionário da marca
(Divine, Endolaser, CO2, HIPRO...), nomes, números e unidades que nunca se separam e pontuação com maiúscula no
começo da frase. Blocos curtos de até 2 linhas equilibradas, com tempo mínimo de leitura e emenda sem piscar;
palavra falada acesa e uma palavra-chave dourada por bloco; entrada sutil configurável. Some no fechamento e fica
fora das zonas mortas do Reels. Regras do texto em config/legenda.yaml > fala; estilo visual em
config/preferencias.yaml > legendas e config/estilos.yaml. Liga no projeto.yaml com `legendas: true`.
"""
from __future__ import annotations

import json
import re
from dataclasses import replace

from .compositor import Camada
from .config import ROOT, cor, load
from .corte import normalizar
from .fonts import marca
from .text import Estilo, render

PONTUACAO_FIM = re.compile(r"[.!?…:;]$")
CONECTIVOS = {"a", "o", "as", "os", "e", "de", "da", "do", "das", "dos", "em", "na", "no", "nas", "nos", "um",
              "uma", "que", "por", "para", "pra", "com", "se", "ao", "sua", "seu", "meu", "minha"}


PADRAO = ROOT / "projetos" / ".legenda_padrao.json"      # estilo salvo no painel ("usar nos próximos vídeos")
EDITAVEIS = ("posicao", "tamanho", "fonte", "cor", "cor_chave", "caixa", "glow", "caixa_alta", "max_palavras",
             "palavra_a_palavra", "opacidade_outras")


def estilo_padrao() -> dict:
    try:
        d = json.loads(PADRAO.read_text(encoding="utf-8"))
        return {k: v for k, v in d.items() if k in EDITAVEIS}
    except (OSError, ValueError):
        return {}


def salvar_padrao(estilo: dict) -> dict:
    d = {k: v for k, v in (estilo or {}).items() if k in EDITAVEIS}
    PADRAO.parent.mkdir(exist_ok=True)
    PADRAO.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


def _cfg(projeto: dict) -> dict:
    c = dict(load("preferencias").get("legendas", {}))
    c.update(estilo_padrao())
    p = projeto.get("legendas")
    if isinstance(p, dict):
        c.update(p)
    return c


def ativas(projeto: dict) -> bool:
    p = projeto.get("legendas", False)
    return bool(p) and (not isinstance(p, dict) or p.get("ativo", True))


def palavras_na_base(clipes_meta: list, transcricoes: dict) -> list:
    """Leva as palavras do tempo de cada bruto para o tempo da base (cortes, velocidade e dissolves)."""
    out = []
    for c in clipes_meta:
        pal = transcricoes.get(c.get("caminho"))
        if not pal:
            continue
        ini, vel, dur = float(c["inicio"]), float(c.get("velocidade", 1.0)), float(c["duracao"])
        fim_src = ini + dur * vel
        for w in pal:
            if ini <= w["inicio"] < fim_src:
                a = c["inicio_base"] + (w["inicio"] - ini) / vel
                b = c["inicio_base"] + (min(w["fim"], fim_src) - ini) / vel
                novo = {"texto": w["texto"], "inicio": round(a, 3), "fim": round(max(b, a + 0.06), 3)}
                if "conf" in w:                  # certeza do transcritor: alertas.py marca o trecho para dublar
                    novo["conf"] = w["conf"]
                out.append(novo)
    out.sort(key=lambda w: w["inicio"])
    return out


def aplicar_correcoes(palavras: list, correcoes: dict | None) -> list:
    """correcoes: {"trecho errado": "trecho certo"}, por sequência de palavras (ex.: nome da clínica)."""
    try:                                  # correções de sempre (nomes da clínica e das tecnologias) + as do projeto
        from .config import load
        correcoes = {**(load("preferencias").get("transcricao", {}).get("correcoes") or {}), **(correcoes or {})}
    except Exception:
        pass
    if not correcoes:
        return palavras
    pal = [dict(w) for w in palavras]
    for errado, certo in correcoes.items():
        alvo = [normalizar(x) for x in str(errado).split() if normalizar(x)]
        novo = str(certo).split()
        n = len(alvo)
        i = 0
        while i <= len(pal) - n and n:
            if [normalizar(w["texto"]) for w in pal[i:i + n]] == alvo:
                a, b = pal[i]["inicio"], pal[i + n - 1]["fim"]
                passo = (b - a) / max(1, len(novo))
                pal[i:i + n] = [{"texto": t, "inicio": round(a + k * passo, 3), "fim": round(a + (k + 1) * passo, 3)}
                                for k, t in enumerate(novo)]
                i += len(novo)
            else:
                i += 1
    return [w for w in pal if w["texto"]]


def blocos(palavras: list, max_palavras: int = 4, max_caracteres: int = 24, pausa_quebra: float = 0.35) -> list:
    """Agrupa em blocos curtos: quebra na pontuação, na pausa e no limite de tamanho."""
    out, atual = [], []
    for k, w in enumerate(palavras):
        atual.append(w)
        prox = palavras[k + 1] if k + 1 < len(palavras) else None
        chars = sum(len(x["texto"]) + 1 for x in atual)
        natural = prox is None or PONTUACAO_FIM.search(w["texto"]) or prox["inicio"] - w["fim"] > pausa_quebra
        if natural or len(atual) >= max_palavras or chars + len(prox["texto"]) > max_caracteres:
            # quebra por tamanho não deixa "da", "de", "que" pendurado no fim do bloco
            sobra = []
            while not natural and len(atual) > 1 and normalizar(atual[-1]["texto"]) in CONECTIVOS:
                sobra.insert(0, atual.pop())
            out.append(atual)
            atual = sobra
    if atual:
        out.append(atual)
    return out


def _limpo(t: str, ultima: bool = True) -> str:
    """Texto da palavra na tela: sem marcação e sem vírgula ou ponto no fim (pergunta e exclamação ficam).
    No meio do bloco o ponto fica ("Olha. Isso muda tudo"), para a maiúscula seguinte fazer sentido."""
    t = t.strip().replace("*", "").replace("~", "")
    if t in ABREVIACOES:
        return t
    mostrar = set(regras().get("mostrar_pontuacao") or ["?", "!"])
    tirar = (".,;:…" if ultima else ",;:") + "".join(c for c in "?!" if c not in mostrar)
    return t.rstrip(tirar)


# ------------------------------------------------------------------------------------------------------------------
# Legenda nível CapCut: limpeza da fala, dicionário da marca, blocos de até 2 linhas equilibradas, tempo de leitura
# sem piscar e posição fora das zonas mortas. As regras ficam em config/legenda.yaml > fala.

NBSP = " "                 # espaço que não quebra: "Dr. Daniel", "30 minutos" e "Bumbum Up" nunca se separam
ABREVIACOES = {"Dr.", "Dra.", "Sr.", "Sra.", "Av.", "Prof.", "Profa."}
FIM_FRASE = re.compile(r"[.!?…]$")
NUMERO = re.compile(r"^(R\$)?\d+([.,]\d+)*(%|x)?$")
MULETA_SOM = re.compile(r"(?:[eéêaãâ]h?){3,}|h+u+m+|h+m+|u+h+m*|a+h+n+|ã+h*n*")


_REGRAS = {}


def regras() -> dict:
    """config/legenda.yaml > fala, relida só quando o arquivo muda (a legenda consulta as regras palavra a palavra)."""
    try:
        from .config import CONFIG
        marca_tempo = (CONFIG / "legenda.yaml").stat().st_mtime
        if _REGRAS.get("m") != marca_tempo:
            _REGRAS.clear()
            _REGRAS.update(m=marca_tempo, r=dict(load("legenda").get("fala") or {}))
        return dict(_REGRAS["r"])
    except Exception:
        return {}


def _nucleo(t: str) -> str:
    """Palavra em minúsculas sem pontuação nas pontas (mantém o acento: "né" não é "ne")."""
    return t.lower().strip(" .,!?…:;\"'()[]")


def _e_muleta(pal: list, i: int, r: dict, muletas: set) -> bool:
    n = _nucleo(pal[i]["texto"])
    if n in muletas or (n and MULETA_SOM.fullmatch(n)):
        return True
    if n == "tipo":
        regra = r.get("muleta_tipo") or {}
        antes = _nucleo(pal[i - 1]["texto"]) if i > 0 else ""
        depois = _nucleo(pal[i + 1]["texto"]) if i + 1 < len(pal) else ""
        if pal[i]["texto"].rstrip().endswith((",", "…", "...")) or depois == "assim":
            return True
        if depois in set(regra.get("manter_depois") or []) or antes in set(regra.get("manter_antes") or []):
            return False
        return i == 0 or bool(re.search(r"[,.!?…]$", pal[i - 1]["texto"].strip()))
    return False


def limpar_fala(palavras: list, r: dict | None = None) -> list:
    """Tira da legenda as muletas soltas ("né", "ahn", "éé", "tipo," de enrolação) e as repetições gaguejadas
    ("o o laser", "eu vou eu vou"), sem perder o tempo da fala: a palavra que fica herda o início da que saiu."""
    r = regras() if r is None else r
    return tirar_gagueira(tirar_muletas(palavras, r), r)


def tirar_muletas(palavras: list, r: dict | None = None) -> list:
    r = regras() if r is None else r
    muletas = {_nucleo(str(m)) for m in r.get("muletas") or []}
    pal = [dict(w, texto=str(w.get("texto", "")).strip()) for w in palavras if str(w.get("texto", "")).strip()]
    out = []
    for i, w in enumerate(pal):
        if _e_muleta(pal, i, r, muletas):
            if re.search(r"[.!?…]+$", w["texto"]) and out and not FIM_FRASE.search(out[-1]["texto"]):
                out[-1]["texto"] = re.sub(r"[,;:]+$", "", out[-1]["texto"]) + "."
            if out:                                   # o buraco da muleta não vira pausa (não quebra o bloco)
                out[-1]["fim"] = max(out[-1]["fim"], w["fim"])
            continue
        out.append(w)
    return out


def tirar_gagueira(palavras: list, r: dict | None = None) -> list:
    """Palavra cortada ("trat- tratamento") e repetição de 1 a 3 palavras seguidas ("eu vou eu vou")."""
    r = regras() if r is None else r
    enfaticas = {_nucleo(str(m)) for m in r.get("repeticao_enfatica") or []}
    out = [dict(w) for w in palavras]
    i = 0
    while i < len(out):
        t = out[i]["texto"]
        if t.endswith("-") and i + 1 < len(out) and _nucleo(out[i + 1]["texto"]).startswith(_nucleo(t[:-1]) or "#"):
            out[i + 1]["inicio"] = out[i]["inicio"]
            del out[i]
            continue
        removeu = False
        for n in (3, 2, 1):
            a = [normalizar(x["texto"]) for x in out[i:i + n]]
            b = [normalizar(x["texto"]) for x in out[i + n:i + 2 * n]]
            if len(b) == n and a == b and all(a) and not (n == 1 and _nucleo(out[i]["texto"]) in enfaticas):
                out[i + n]["inicio"] = out[i]["inicio"]
                if i == 0 or FIM_FRASE.search(out[i - 1]["texto"]):
                    primeira = out[i + n]["texto"]          # "Eu eu vou" -> "Eu vou": a maiúscula fica
                    out[i + n]["texto"] = out[i]["texto"][:1] + primeira[1:] if primeira else primeira
                del out[i:i + n]
                removeu = True
                break
        if not removeu:
            i += 1
    return out


def _dicionario(r: dict) -> list:
    """[(variante normalizada em palavras, grafia certa, é tecnologia)], da mais longa para a mais curta."""
    itens = []
    for grupo, tabela in (r.get("dicionario") or {}).items():
        for certo, variantes in (tabela or {}).items():
            for v in [certo] + list(variantes or []):
                alvo = [normalizar(x) for x in str(v).split() if normalizar(x)]
                if alvo:
                    itens.append((alvo, str(certo), grupo == "tecnologias"))
    itens.sort(key=lambda x: -len(x[0]))
    return itens


def _juntar(ws: list, texto: str, **extra) -> dict:
    novo = {"texto": texto, "inicio": ws[0]["inicio"], "fim": ws[-1]["fim"], "fixo": True, **extra}
    confs = [w["conf"] for w in ws if "conf" in w]
    if confs:
        novo["conf"] = min(confs)
    return novo


def aplicar_dicionario(palavras: list, r: dict | None = None) -> list:
    """Grafia certa da marca (Divine, Endolaser, CO2, HIPRO, CMSlim, Bumbum Up, Dr. Daniel Mendes...). Nome de mais de
    uma palavra vira um bloco só que nunca quebra; a pontuação que vinha no fim da fala fica."""
    r = regras() if r is None else r
    itens = _dicionario(r)
    norm = [normalizar(w["texto"]) for w in palavras]
    out, i = [], 0
    while i < len(palavras):
        achou = None
        for alvo, certo, tec in itens:
            if norm[i:i + len(alvo)] == alvo:
                achou = (len(alvo), certo, tec)
                break
        if not achou:
            out.append(dict(palavras[i]))
            i += 1
            continue
        n, certo, tec = achou
        ws = palavras[i:i + n]
        pont = re.search(r"[.,!?…:;]+$", ws[-1]["texto"].strip())
        out.append(_juntar(ws, certo.replace(" ", NBSP) + (pont.group(0) if pont else ""), tecnologia=tec))
        i += n
    return out


def unir_inseparaveis(palavras: list, r: dict | None = None) -> list:
    """Número e unidade ("30 minutos", "2 sessões", "10 por cento") e abreviação e nome ("Dra. Ana") num bloco só."""
    r = regras() if r is None else r
    unidades = [[_nucleo(x) for x in str(u).split()] for u in r.get("unidades") or []]
    unidades.sort(key=lambda u: -len(u))
    abrev = {a.lower() for a in (r.get("abreviacoes") or ABREVIACOES)}
    out, i = [], 0
    while i < len(palavras):
        w = palavras[i]
        t = w["texto"].strip()
        prox = palavras[i + 1] if i + 1 < len(palavras) else None
        if prox is not None and t.lower() in abrev:
            out.append(_juntar([w, prox], t + NBSP + prox["texto"].strip(), tecnologia=prox.get("tecnologia", False)))
            i += 2
            continue
        if NUMERO.match(t) and prox is not None:
            for u in unidades:
                seg = [_nucleo(x["texto"]) for x in palavras[i + 1:i + 1 + len(u)]]
                if seg == u:
                    ws = palavras[i:i + 1 + len(u)]
                    out.append(_juntar(ws, NBSP.join(x["texto"].strip() for x in ws)))
                    i += 1 + len(u)
                    break
            else:
                out.append(dict(w))
                i += 1
            continue
        out.append(dict(w))
        i += 1
    return out


def pontuar(palavras: list, r: dict | None = None) -> list:
    """Pontuação limpa ("..." vira "…", sem ",," nem "?.") e maiúscula no começo de cada frase."""
    r = regras() if r is None else r
    out = []
    inicio = True
    for w in palavras:
        t = w["texto"].strip()
        t = re.sub(r"\.{3,}", "…", t)
        t = re.sub(r"([,.!?…:;])[,.:;]+$", r"\1", t)
        if inicio and r.get("maiuscula_inicio_frase", True) and t[:1].islower():
            t = t[0].upper() + t[1:]
        inicio = bool(re.search(r"[.!?]$", t)) and t not in ABREVIACOES     # depois de "…" a frase continua
        out.append(dict(w, texto=t))
    return out


def preparar(palavras: list, projeto: dict | None = None, r: dict | None = None) -> list:
    """Fala pronta para a tela: correções do projeto, limpeza, dicionário da marca, inseparáveis e pontuação."""
    r = regras() if r is None else r
    pal = aplicar_correcoes(palavras, (projeto or {}).get("correcoes"))
    # o dicionário vem antes da gagueira: "bum bum up" é Bumbum Up, não repetição
    pal = tirar_gagueira(aplicar_dicionario(tirar_muletas(pal, r), r), r)
    return pontuar(unir_inseparaveis(pal, r), r)


def quebrar_linhas(tokens: list, chars_linha: int, linhas_max: int = 2, r: dict | None = None) -> list:
    """Até 2 linhas equilibradas (a de cima não termina em conectivo; prefere quebrar na vírgula ou no ponto)."""
    r = regras() if r is None else r
    total = len(" ".join(tokens))
    if linhas_max < 2 or len(tokens) < 2 or total <= chars_linha:
        return [list(tokens)]
    melhor, custo_min = 1, None
    for k in range(1, len(tokens)):
        a, b = " ".join(tokens[:k]), " ".join(tokens[k:])
        custo = max(len(a), len(b)) + 0.25 * abs(len(a) - len(b))
        if max(len(a), len(b)) > chars_linha:
            custo += 100
        if normalizar(tokens[k - 1]) in CONECTIVOS:
            custo += float(r.get("penalidade_conectivo_fim", 6))
        if re.search(r"[,.!?…:;]$", tokens[k - 1]):
            custo -= float(r.get("bonus_pontuacao", 4))
        if len(a) > len(b):
            custo += 0.5                    # empate: a linha de baixo um pouco maior (pirâmide)
        if custo_min is None or custo < custo_min:
            melhor, custo_min = k, custo
    return [list(tokens[:melhor]), list(tokens[melhor:])]


def juntar_curtos(grupos: list, curto_s: float, max_chars: int, max_palavras: int) -> list:
    """Bloco falado rápido demais para ler (ex.: "Olha." colado na frase seguinte) junta com o próximo, se couber."""
    out = [list(g) for g in grupos]
    i = 0
    while i < len(out) - 1:
        g, h = out[i], out[i + 1]
        junto = g + h
        if (h[0]["inicio"] - g[0]["inicio"] < curto_s and len(" ".join(w["texto"] for w in junto)) <= max_chars
                and len(junto) <= max_palavras + 1):
            out[i:i + 2] = [junto]
            continue
        i += 1
    return out


def tempos(grupos: list, ate: float, r: dict | None = None, segurar_s: float = 0.35) -> list:
    """[(t0, t1)] de cada bloco: tempo mínimo de leitura (letras por segundo) sem invadir o próximo bloco e sem
    buraco menor que `buraco_min_s` entre blocos seguidos (emenda: a placa não pisca)."""
    r = regras() if r is None else r
    cps = float(r.get("caracteres_por_segundo", 17))
    minimo = float(r.get("minimo_s", 0.8))
    buraco = float(r.get("buraco_min_s", 0.15))
    out = []
    for i, g in enumerate(grupos):
        t0 = g[0]["inicio"]
        prox = grupos[i + 1][0]["inicio"] if i + 1 < len(grupos) else None
        letras = len(" ".join(_limpo(w["texto"], j == len(g) - 1) for j, w in enumerate(g)))
        t1 = max(g[-1]["fim"] + segurar_s, t0 + max(minimo, letras / cps))
        t1 = min(t1, min(prox, ate) if prox is not None else ate)
        if prox is not None and prox <= ate and prox - t1 < buraco:
            t1 = prox
        out.append((round(t0, 3), round(t1, 3)))
    return out


def faixa_segura(W: int, H: int, r: dict | None = None) -> tuple:
    """(esquerda, topo, direita, base) em px onde a legenda pode ficar: fora das zonas mortas do Reels
    (o maior entre config/legenda.yaml, config/identidade.yaml e a área segura de config/marca.yaml)."""
    r = regras() if r is None else r
    seg = dict(load("marca").get("area_segura") or {})
    try:
        ident = load("identidade")
    except Exception:
        ident = {}
    reels = (ident.get("reels") or {}).get("zona_morta") or {}
    zonas = [r.get("zona_morta_reels") or {}, reels, (ident.get("stories") or {}).get("zona_morta") or {}, seg]
    topo = max(float(z.get("topo", 0) or 0) for z in zonas)
    base = max(float(z.get("base", 0) or 0) for z in zonas)
    # lateral direita: os botões do Reels (identidade.yaml > reels.zona_morta) ou a área segura da marca, o maior
    direita = max(float(seg.get("direita", 140) or 0), float(reels.get("direita", 0) or 0))
    ey, ex = H / 1920.0, W / 1080.0
    return (int(float(seg.get("esquerda", 60)) * ex), int(topo * ey), W - int(direita * ex), H - int(base * ey))


def _media_letra(estilo: Estilo, amostra: str) -> float:
    try:
        f = estilo.font(1)
        s = amostra.upper() if estilo.caixa_alta else amostra
        return max(1.0, f.getlength(s) / max(1, len(s)))
    except (Exception, SystemExit):
        return estilo.tamanho * 0.55


def _margem_acabamento(cfg: dict, escala: float) -> int:
    m = int(26 * escala) if cfg.get("glow") else 0
    return m + (int(22 * escala) if cfg.get("caixa") else 0)


def blocos_da_fala(projeto: dict, palavras: list, ate: float = 10 ** 6, W: int = 1080) -> list:
    """Blocos como saem no vídeo: [{"inicio", "fim", "texto", "linhas"}] (faixa Legendas do editor e testes)."""
    cfg, r = _cfg(projeto), regras()
    _, info = _montar(projeto, preparar(palavras, projeto, r), W, cfg, r, ate)
    return info


def _montar(projeto: dict, pal: list, W: int, cfg: dict, r: dict, ate: float) -> tuple:
    """(grupos, info) com os blocos, os tempos e as linhas de cada um."""
    escala = W / 1080.0
    tam = float(cfg.get("tamanho", 58)) * escala
    normal = Estilo(arquivo=cfg.get("fonte") or marca("legenda"), tamanho=tam, caixa_alta=bool(cfg.get("caixa_alta", False)))
    esq, _, dir_, _ = faixa_segura(W, int(W * 16 / 9), r)
    larg_area = 2 * min(W / 2 - esq, dir_ - W / 2)
    larg = max(200, min(larg_area, int(cfg.get("largura_max_px", 820) * escala)) - 2 * _margem_acabamento(cfg, escala))
    linhas_max = max(1, int(r.get("linhas_max", 2)))
    # letras por linha = largura útil (menos o respiro da sombra) / largura média da letra na fonte e tamanho reais
    chars_linha = int((larg - 0.9 * tam) / _media_letra(normal, str(r.get("amostra_largura") or "tratamento da pele")))
    chars_linha = max(int(r.get("caracteres_linha_min", 12)), min(int(r.get("caracteres_linha_max", 26)), chars_linha))
    max_pal = int(cfg.get("max_palavras", 4))
    max_chars = min(int(cfg.get("max_caracteres", 24)), linhas_max * chars_linha)
    grupos = blocos([w for w in pal if w["inicio"] < ate], max_pal, max_chars, float(cfg.get("pausa_quebra_s", 0.35)))
    # bloco rápido demais para ler junta com o seguinte: o tempo de leitura vale mais que o limite do estilo,
    # desde que caiba em 2 linhas
    grupos = juntar_curtos(grupos, float(r.get("juntar_bloco_curto_s", 0.45)), linhas_max * chars_linha, max_pal)
    grupos = _caber_em_linhas(grupos, chars_linha, linhas_max, r)
    ts = tempos(grupos, ate, r, float(cfg.get("segurar_s", 0.35)))
    info = []
    for g, (t0, t1) in zip(grupos, ts):
        txt = [_limpo(w["texto"], j == len(g) - 1) for j, w in enumerate(g)]
        linhas = _linhas(g, txt, chars_linha, linhas_max, r)
        info.append({"inicio": t0, "fim": t1, "texto": " ".join(txt).replace(NBSP, " "),
                     "linhas": [" ".join(ln).replace(NBSP, " ") for ln in linhas], "_cortes": _cortes(linhas),
                     "_larg": larg})
    return grupos, info


def _caber_em_linhas(grupos: list, chars_linha: int, linhas_max: int, r: dict) -> list:
    """Garante no máximo `linhas_max` linhas de até `chars_linha` letras: o bloco que não cabe vira dois."""
    out = []
    for g in grupos:
        pilha = [list(g)]
        while pilha:
            h = pilha.pop(0)
            txt = [_limpo(w["texto"], j == len(h) - 1) for j, w in enumerate(h)]
            linhas = _linhas(h, txt, chars_linha, linhas_max, r)
            if len(h) > 1 and (len(linhas) > linhas_max or any(len(" ".join(ln)) > chars_linha for ln in linhas)):
                k = len(linhas[0]) if len(linhas) > 1 else max(1, len(h) // 2)
                pilha[:0] = [h[:k], h[k:]]
                continue
            out.append(h)
    return out


def _linhas(g: list, txt: list, chars_linha: int, linhas_max: int, r: dict) -> list:
    """Linhas do texto da tela, escolhidas olhando a pontuação da fala (a vírgula e os dois-pontos somem da tela,
    mas continuam sendo o melhor lugar para quebrar)."""
    if len(" ".join(txt)) <= chars_linha:
        return [list(txt)]
    brutas = quebrar_linhas([w["texto"].strip() for w in g], chars_linha, linhas_max, r)
    if len(brutas) < 2:
        return [list(txt)]
    k = len(brutas[0])
    linhas = [list(txt[:k]), list(txt[k:])]
    if any(len(" ".join(ln)) > chars_linha for ln in linhas):
        return quebrar_linhas(txt, chars_linha, linhas_max, r)
    return linhas


def _cortes(linhas: list) -> list:
    cortes, n = [], 0
    for ln in linhas[:-1]:
        n += len(ln)
        cortes.append(n)
    return cortes


def camadas(projeto: dict, palavras: list, W: int, H: int, ate: float) -> tuple:
    """(camadas, textos) da legenda até o tempo `ate` (início do fechamento)."""
    cfg = _cfg(projeto)
    r = regras()
    escala = W / 1080.0
    pal = preparar(palavras, projeto, r)
    grupos, info = _montar(projeto, pal, W, cfg, r, ate)
    tam = float(cfg.get("tamanho", 58)) * escala
    branco = cor(cfg.get("cor", "off_white"))
    outras = branco + (int(255 * float(cfg.get("opacidade_outras", 0.85))),)
    normal = Estilo(arquivo=cfg.get("fonte") or marca("legenda"), tamanho=tam, cor=outras,
                    caixa_alta=bool(cfg.get("caixa_alta", False)))
    # *palavra falada*: acesa (branco cheio); ~palavra-chave~: dourada (Glass Glow: Poppins Bold em caixa alta)
    dest = Estilo(arquivo=normal.arquivo, tamanho=tam * float(cfg.get("escala_falada", 1.06)), cor=branco,
                  caixa_alta=normal.caixa_alta)
    chave = Estilo(arquivo=cfg.get("fonte_chave", "Lora-Italic[wght].ttf"),
                   tamanho=tam * float(cfg.get("escala_chave", 1.04)), cor=cor(cfg.get("cor_chave", "dourado")),
                   peso=cfg.get("peso_chave", 500), caixa_alta=bool(cfg.get("caixa_alta_chave", False)))
    chave_acesa = replace(chave, tamanho=chave.tamanho * float(r.get("chave_acesa_escala", 1.0)))
    termos = {normalizar(str(x)) for x in cfg.get("palavras_chave") or []}
    esq, topo, dir_, base = faixa_segura(W, H, r)
    centro_y = H * float(cfg.get("posicao", 0.66))
    ent_cfg = r.get("entrada") or {}
    tipo_ent = str(ent_cfg.get("tipo", "subir"))
    ent = 0.0 if tipo_ent == "nenhuma" else float(cfg.get("entrada_s", ent_cfg.get("duracao_s", 0.14)))
    sai = 0.0 if tipo_ent == "nenhuma" else float(cfg.get("saida_s", ent_cfg.get("saida_s", 0.12)))
    desl = float(cfg.get("deslize_px", ent_cfg.get("deslize_px", 10))) * escala if tipo_ent == "subir" else 0.0
    palavra_a_palavra = bool(cfg.get("palavra_a_palavra", True))
    out, textos = [], []
    for g_i, (g, bl) in enumerate(zip(grupos, info)):
        t0, t1 = bl["inicio"], bl["fim"]
        if t1 - t0 < 0.05:
            continue
        emenda_antes = g_i > 0 and abs(info[g_i - 1]["fim"] - t0) < 1e-3
        emenda_depois = g_i + 1 < len(info) and abs(info[g_i + 1]["inicio"] - t1) < 1e-3
        palavras_txt = [_limpo(w["texto"], j == len(g) - 1) for j, w in enumerate(g)]
        # no máximo uma palavra-chave por bloco (a dor, a virada, o CTA ou o nome da tecnologia)
        i_chave = next((j for j, p in enumerate(palavras_txt) if normalizar(p) in termos), None)
        if i_chave is None and r.get("chave_tecnologias", True):
            i_chave = next((j for j, w in enumerate(g) if w.get("tecnologia")), None)
        textos.append(bl["texto"])
        larg, cortes = bl["_larg"], bl["_cortes"]
        estados = range(len(g)) if palavra_a_palavra else [None]
        fator = 1.0
        for k in estados:
            def marcar(j, p):
                if not p:
                    return p
                if j == i_chave:
                    return f"~{p}~"
                return f"*{p}*" if k == j else p
            txt = "".join(("\n" if j in cortes else (" " if j else "")) + marcar(j, p) for j, p in enumerate(palavras_txt))
            terceiro = chave_acesa if k == i_chave else chave
            ests = [replace(e, tamanho=e.tamanho * fator) for e in (normal, dest, terceiro)]
            bruto = render(txt, ests[0], ests[1], largura_max=10 ** 5, terceiro=ests[2])
            if bruto.width > larg + 4 and fator == 1.0:     # palavra comprida: a letra diminui, nunca vira 3 linhas
                fator = max(0.7, (larg - 4) / bruto.width)
                ests = [replace(e, tamanho=e.tamanho * fator) for e in (normal, dest, terceiro)]
                bruto = render(txt, ests[0], ests[1], largura_max=10 ** 5, terceiro=ests[2])
            img = _acabamento(bruto, cfg, escala)
            a = t0 if k in (None, 0) else g[k]["inicio"]
            b = t1 if k is None or k == len(g) - 1 else g[k + 1]["inicio"] - 1e-3
            if b <= a:
                continue
            primeiro, ultimo = k in (None, 0), k is None or k == len(g) - 1
            y = int(centro_y - img.height / 2)
            if img.height <= base - topo:                  # nunca nas zonas mortas do Reels
                y = max(topo, min(y, base - img.height))
            x = (W - img.width) // 2
            if img.width <= dir_ - esq:
                x = max(esq, min(x, dir_ - img.width))
            out.append(Camada(img, x, y, a, b,
                              entrada=ent if primeiro and not emenda_antes else 0,
                              saida=sai if ultimo and not emenda_depois else 0,
                              deslize=desl if primeiro and not emenda_antes else 0,
                              nome=f"legenda{g_i}_{k}"))
    return out, textos


def _acabamento(img, cfg: dict, escala: float):
    """Estilos de legenda: caixa escura translúcida (editorial) e/ou brilho (glow) em volta das letras."""
    from PIL import Image, ImageDraw, ImageFilter
    glow = cfg.get("glow")
    caixa = cfg.get("caixa")
    if not glow and not caixa:
        return img
    m = int(26 * escala) if glow else 0
    pad_x, pad_y = (int(22 * escala), int(10 * escala)) if caixa else (0, 0)
    out = Image.new("RGBA", (img.width + 2 * (m + pad_x), img.height + 2 * (m + pad_y)), (0, 0, 0, 0))
    if caixa:
        tom = cor(caixa if isinstance(caixa, str) else "fundo")
        ImageDraw.Draw(out).rounded_rectangle((m, m, out.width - m - 1, out.height - m - 1), int(8 * escala),
                                              fill=tom + (int(255 * float(cfg.get("caixa_opacidade", 0.72))),))
    if glow:
        brilho = Image.new("RGBA", img.size, cor(glow if isinstance(glow, str) else "dourado") + (0,))
        brilho.putalpha(img.getchannel("A"))
        halo = Image.new("RGBA", out.size, (0, 0, 0, 0))
        halo.alpha_composite(brilho, (m + pad_x, m + pad_y))
        halo = halo.filter(ImageFilter.GaussianBlur(int(14 * escala)))
        out.alpha_composite(halo)
        out.alpha_composite(halo)
    out.alpha_composite(img, (m + pad_x, m + pad_y))
    return out


def achar_fala(palavras: list, frase: str) -> float | None:
    """Início (na base) da primeira ocorrência de `frase` na fala, para sincronizar mensagens."""
    alvo = [normalizar(x) for x in frase.split() if normalizar(x)]
    norm = [normalizar(w["texto"]) for w in palavras]
    for i in range(len(norm) - len(alvo) + 1):
        if alvo and norm[i:i + len(alvo)] == alvo:
            return palavras[i]["inicio"]
    return None
