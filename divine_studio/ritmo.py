"""Ritmo automático da edição: o padrão viral com cara de luxo e o "Vídeo Épico".

A cada 2 a 3 s (viral) ou 1,3 a 1,9 s (épico) algo muda no espaço: câmera, foco, luz, cartão 3D, vertigem.
Os efeitos automáticos só entram onde não há efeito seu na linha do tempo, têm som discreto e mudam a cada versão.
Regras e listas em config/viral.yaml. No projeto.yaml: ritmo: viral | epico | calmo.
"""
from __future__ import annotations

import random

import numpy as np

from .config import ROOT, load

SEM_RITMO = {"tv"}


def _cfg() -> dict:
    return load("viral")


def modo(projeto: dict, versao: dict | None = None) -> str:
    versao = versao or {}
    if versao.get("epico") or projeto.get("epico"):
        return "epico"
    m = versao.get("ritmo") or projeto.get("ritmo") or _cfg().get("padrao", "viral")
    if projeto.get("template") in SEM_RITMO or projeto.get("tipo") in ("antes_depois",) or m in ("calmo", None, False):
        return "calmo"
    return m if m in _cfg()["modos"] else "viral"


def _som(familia: str, semente: int) -> str | None:
    pasta = ROOT / load("sfx")["pasta"]
    opcoes = sorted(f.stem for f in pasta.glob(f"{familia}*.wav")) if pasta.exists() else []
    return opcoes[semente % len(opcoes)] if opcoes else None


_BPM_CACHE: dict = {}


def batida(projeto: dict) -> float | None:
    """Segundos por batida da música do vídeo (trilha Divine pelo bpm do config; música própria pela análise)."""
    aud = projeto.get("audio") or {}
    if aud.get("trilha") is False:
        return None
    if aud.get("musica"):
        try:
            from .ingest import resolver
            arq = resolver(projeto, aud["musica"])
            if str(arq) not in _BPM_CACHE:
                _BPM_CACHE[str(arq)] = estimar_bpm(arq)
            bpm = _BPM_CACHE[str(arq)]
            return 60.0 / bpm if bpm else None
        except Exception:
            return None
    bpm = float((load("preferencias").get("trilha") or {}).get("bpm", 84))
    return 60.0 / bpm


def estimar_bpm(arq) -> float | None:
    """Andamento da música (autocorrelação da energia), entre 70 e 160 bpm."""
    from .audio import ler_audio
    x = ler_audio(arq, 60)
    if x is None or not len(x):
        return None
    mono = np.abs(x.mean(axis=1) if x.ndim == 2 else x)
    sr = 48000
    hop = sr // 100                                            # envelope a 100 Hz
    env = mono[: len(mono) // hop * hop].reshape(-1, hop).mean(axis=1)
    env = np.maximum(0, np.diff(env))
    env -= env.mean()
    ac = np.correlate(env, env, "full")[len(env) - 1:]
    lags = np.arange(len(ac))
    ok = (lags >= 100 * 60 / 160) & (lags <= 100 * 60 / 70)
    if not ok.any():
        return None
    lag = lags[ok][np.argmax(ac[ok])]
    return round(6000 / lag, 1)


def _som_viral(tipo: str) -> str | None:
    from .efeitos_viral import SONS
    return SONS.get(tipo)


def _banidos() -> set:
    """Efeitos que o Renato tirou mais de uma vez pelo campo de pedidos (pedidos.efeitos_que_o_renato_tira)."""
    try:
        from .pedidos import efeitos_que_o_renato_tira
        return set(efeitos_que_o_renato_tira())
    except Exception:
        return set()


def _livre(t: float, dur: float, ocupados: list, folga: float, espaco: float = 0.0) -> bool:
    return all((t + dur + folga <= a or t >= b + folga) and abs(t - a) >= espaco for a, b in ocupados)


def planejar(projeto: dict, versao: dict, fim: float, cortes: list | None = None) -> list:
    """Lista de efeitos automáticos para esta versão (com '_auto': True), sem bater nos seus efeitos."""
    from .efeitos import _EXTRA_EXEMPLOS, DURACAO_PADRAO, resolver_tipo
    from .efeitos import EXEMPLOS as _EX
    EXEMPLOS = {**_EX, **_EXTRA_EXEMPLOS}
    m = modo(projeto, versao)
    if m == "calmo" or fim < 3 or projeto.get("ritmo_fixo"):     # ritmo_fixo: os automáticos já estão na linha do tempo
        return []
    cfg = _cfg()["modos"][m]
    sons = _cfg().get("sons") or {}
    semente = sum(map(ord, str(versao.get("nome", "V1")))) + (7 if m == "epico" else 0)
    rnd = random.Random(semente)
    manuais = list(projeto.get("efeitos") or []) + list(versao.get("efeitos") or [])
    ocupados = []
    for e in manuais:
        tipo = resolver_tipo(dict(e))
        ini = float(e.get("inicio", 0))
        ocupados.append((ini, ini + float(e.get("duracao", DURACAO_PADRAO.get(tipo, 3.0)))))
    folga = 0.3
    espaco = float(cfg.get("espacamento_minimo_s", 1.5)) + 0.05     # o mesmo mínimo do render: nada é empurrado
    try:
        from .feedback import ajustes as _aj
        espaco *= min(1.0, float(_aj().get("intervalo_efeitos", 1.0)))
    except Exception:
        pass
    out = []
    evitar = [(e.get("tipo"), float(e.get("inicio", 0))) for e in projeto.get("efeitos_evitar") or []]
    banidos = _banidos()

    def por(ef: dict, t: float) -> bool:
        tipo = ef["tipo"]
        if tipo in banidos:                     # ele já tirou este efeito mais de uma vez: abertura, meio e fim sem ele
            return False
        dur = float(ef.get("duracao", DURACAO_PADRAO.get(tipo, 2.0)))
        if t < 0 or t + dur > fim - 0.2 or not _livre(t, dur, ocupados, folga, espaco):
            return False
        if any(tipo == et and abs(t - ei) < 0.6 for et, ei in evitar):     # você tirou este no storyboard
            return False
        novo = {**EXEMPLOS.get(tipo, {}), **ef, "inicio": round(t, 2), "duracao": dur, "_auto": True}
        if "som" in novo:
            novo["som"] = _som(novo["som"], semente + len(out))
        elif m == "epico" and (sons.get(tipo) or _som_viral(tipo)):
            novo["som"] = _som(sons.get(tipo) or _som_viral(tipo), semente + len(out))
        if not novo.get("som") or projeto.get("sfx_automaticos") is False:
            novo.pop("som", None)
        out.append(novo)
        ocupados.append((t, t + dur))
        return True

    for ef in cfg.get("abertura") or []:
        por(dict(ef), float(ef.get("inicio", 0)))
    # fim: pausa dramática antes do CTA/fechamento
    if cfg.get("antes_do_cta"):
        ef = dict(cfg["antes_do_cta"])
        if projeto.get("_fala") and ef.get("tipo") == "congelar":   # vídeo falado: congelar trava a boca com a voz correndo
            ef = {"tipo": "zoom_batida", "som": ef.get("som")}
        por(ef, fim - float(ef.get("duracao", 1.5)) - 0.4)
    # cortes entre takes: transição em chicote (épico)
    trans = list(cfg.get("nos_cortes") or [])
    rnd.shuffle(trans)
    # corte que só tirou uma muleta, um gaguejo ou um respiro no meio da frase fica seco: transição com whoosh só na
    # troca de tomada (outro bruto, frase refeita ou pausa longa tirada). Corte sem essa medida conta como troca.
    minimo_salto = float(cfg.get("nos_cortes_minimo_s", 0) or 0)
    cortes = [c if isinstance(c, (tuple, list)) else (c, float("inf")) for c in (cortes or [])]
    cortes = [float(t) for t, salto in cortes if salto is None or float(salto) >= minimo_salto]
    for k, c in enumerate(cortes):                            # uma transição por corte, alternando os tipos
        if trans:
            ef = dict(trans[k % len(trans)])
            por(ef, max(0.0, c - float(ef.get("duracao", 0.4)) / 2))
    # meio: uma interrupção de padrão a cada intervalo, alternando os efeitos sem repetir em seguida
    a, b = cfg.get("intervalo_s", [2.6, 3.4])
    try:                                                     # suas opiniões: mais efeitos = intervalo menor
        from .feedback import ajustes
        k_int = float(ajustes().get("intervalo_efeitos", 1.0))
    except Exception:
        k_int = 1.0
    a, b = a * k_int, b * k_int
    lista = list(projeto.get("_estilo_meio") or cfg.get("meio") or [])      # o estilo de edição troca a lista
    if projeto.get("_fala") and not projeto.get("_estilo_meio") and cfg.get("meio_com_fala"):
        lista = list(cfg["meio_com_fala"])      # vídeo falado: só efeitos que não brigam com quem fala
    try:                                    # aprende: efeito que foi mal nas suas peças (nota negativa) sai do sorteio
        from .aprendizado import preferencias
        from .instagram import conta_do_projeto
        tab = (preferencias(conta_do_projeto(projeto)).get("efeitos") or {})
        ruins = {e for e, (nota, n) in tab.items() if nota < -0.3 and n >= 2}
        try:                                    # efeito que ele já tirou mais de uma vez pelo campo de pedidos
            from .pedidos import efeitos_que_o_renato_tira
            ruins |= efeitos_que_o_renato_tira()
        except Exception:
            pass
        bons = {e for e, (nota, n) in tab.items() if nota > 0.8 and n >= 2}
        if len([x for x in lista if x not in ruins]) >= 3:
            lista = [x for x in lista if x not in ruins]
        lista += [x for x in lista if x in bons]           # os que funcionam aparecem mais
    except Exception:
        pass
    rnd.shuffle(lista)
    bt = batida(projeto)
    if bt and bt < 0.45:                                       # música muito rápida: a cada 2 batidas
        bt *= 2
    # vídeo falado: menos efeitos e sempre no começo de uma frase (nunca no meio de uma palavra importante)
    fala = projeto.get("_fala") or []
    inicios_frase = [float(w["inicio"]) for i, w in enumerate(fala)
                     if i == 0 or float(w["inicio"]) - float(fala[i - 1].get("fim", w["inicio"])) > 0.35]
    if fala:
        a, b = a * 1.6, b * 1.6
        bt = None
        eq = _cfg().get("equilibrio") or {}
        if eq.get("so_frases_com_motivo", True) and not projeto.get("_estilo_meio"):
            # equilíbrio: o efeito do meio nasce do que é dito (config/viral.yaml > equilibrio.por_motivo), sem sorteio
            return _um_zoom(sorted(out + _efeitos_pela_fala(fala, eq, lista, fim, por, versao, m, _giro(projeto, versao)),
                                   key=lambda e: e["inicio"]), eq, versao, banidos)
        teto = int(eq.get("max_por_10s", 2))
    # vídeo SEM fala: o mesmo equilíbrio do falado (teto de efeitos a cada 10 s e um zoom por vídeo), em vez de um
    # efeito a cada 3 s com vários zooms. O Vídeo Épico continua denso de propósito. config/viral.yaml > equilibrio
    eq_sf = _cfg().get("equilibrio") or {}
    sem_fala_eq = not fala and m != "epico" and bool(eq_sf.get("vale_sem_fala", False))
    if sem_fala_eq:
        teto = int(eq_sf.get("max_por_10s", 2))
        folga_sf = max(1.0, float(eq_sf.get("intervalo_sem_fala_x", 1.0) or 1.0))
        a, b = a * folga_sf, b * folga_sf
    t, k = (2.2 if m == "viral" else 1.4), 0
    anterior = ((cfg.get("abertura") or [{}])[-1]).get("tipo")
    while t < fim - 2.0 and lista:
        colocou = False
        for j in range(len(lista)):                       # tenta os efeitos na vez; se não cabe, o próximo
            tipo = lista[(k + j) % len(lista)]
            if tipo == anterior or tipo == "camera_elegante" or \
                    any(e["tipo"] == tipo and abs(e["inicio"] - t) < 3.0 for e in out):   # sem repetir colado
                continue
            ef = {"tipo": tipo}
            if tipo == "cartao_3d":
                ef["modo"] = rnd.choice(["inclinar", "inclinar", "girar"]) if m == "epico" else "inclinar"
            if tipo in ("zoom_digital", "congelar"):
                ef["duracao"] = 1.6 if m == "epico" else 2.0
                ef["zoom"] = 1.18 if m == "epico" else 1.1
            if m == "epico":                               # épico: tudo mais curto e mais seguido
                ef["duracao"] = min(float(ef.get("duracao", DURACAO_PADRAO.get(tipo, 2.0))), 1.8)
            t_ef = round(round(t / bt) * bt, 3) if bt else t           # efeito cai na batida da música
            if inicios_frase:
                perto = min(inicios_frase, key=lambda x: abs(x - t))
                if abs(perto - t) > 1.2:
                    continue
                t_ef = round(perto, 2)
            if (fala or sem_fala_eq) and sum(1 for e in out if abs(e["inicio"] - t_ef) < 5.0) >= teto:
                continue                                # equilíbrio: já tem efeito suficiente nestes 10 s
            if por(ef, t_ef):
                anterior, k, colocou = tipo, k + j + 1, True
                break
        t += rnd.uniform(a, b) if colocou else 0.5
    if sem_fala_eq:
        return _um_zoom(sorted(out, key=lambda e: e["inicio"]), eq_sf, versao, banidos)
    return sorted(out, key=lambda e: e["inicio"])


def _giro(projeto: dict, versao: dict | None) -> int:
    """Posição da versão no projeto (V1 = 0, V2 = 1, V3 = 2, IA = 3...). Pelo lugar na lista, não pelos algarismos
    do nome: "IA" e "TV" não têm número e copiavam a V1."""
    nome = str((versao or {}).get("nome") or "V1")
    nomes = [str(v.get("nome") or f"V{k + 1}") for k, v in enumerate(projeto.get("versoes") or [])]
    if nome in nomes:
        return nomes.index(nome)
    import re as _re
    return max(0, int(_re.sub(r"\D", "", nome) or 0) - 1)


def _escolha(opcoes: list, giro: int, vez: int) -> int:
    """Qual efeito do motivo usar na `vez`-ésima frase daquele motivo, nesta versão. Com 3 opções, V1, V2 e V3 nunca
    usam o mesmo efeito na mesma frase ((vez + giro) muda de opção para cada versão), e a 4ª versão (IA) percorre as
    opções em outra ordem. O mesmo motivo também alterna de efeito ao longo do vídeo. Sem sorteio."""
    n = len(opcoes)
    return (vez * (1 + giro // n) + giro) % n


def _efeitos_pela_fala(fala: list, eq: dict, permitidos: list, fim: float, por, versao: dict | None, m: str,
                       giro: int = 0) -> list:
    """Vídeo falado: um efeito só no começo de uma frase com motivo, e o TIPO vem do motivo (pergunta aproxima,
    alerta bate, virada muda a luz, dado foca). Entre os efeitos do motivo, a versão escolhe um por `_escolha`
    (determinístico). `por` é o mesmo encaixe do resto do planejamento (respeita o que você pôs à mão e o que tirou)."""
    import re as _re
    from .roteirista import frases as _frases
    regras = [(r.get("motivo", ""), _re.compile(r["padrao"], _re.I), list(r.get("efeitos") or []))
              for r in eq.get("por_motivo") or [] if r.get("padrao")]
    ok = set(permitidos or [])
    teto = int(eq.get("max_por_10s", 2))
    ini_min, fim_max = float(eq.get("longe_do_inicio_s", 2.0)), fim - float(eq.get("longe_do_fim_s", 2.5))
    colocados, anterior, vezes = [], None, {}
    for fr in _frases(fala):
        t = round(float(fr["inicio"]), 2)
        if t < ini_min or t > fim_max:
            continue
        regra = next(((mo, efs) for mo, pad, efs in regras if pad.search(fr["texto"].strip())), None)
        if not regra:
            continue
        opcoes = [e for e in regra[1] if e in ok]
        if not opcoes or sum(1 for c in colocados if abs(c - t) < 5.0) >= teto:
            continue
        vez = vezes.get(regra[0], 0)
        vezes[regra[0]] = vez + 1
        tipo = opcoes[_escolha(opcoes, giro, vez)]
        ef = {"tipo": tipo, "motivo": regra[0]}
        if tipo in ("zoom_digital", "congelar"):
            ef["duracao"], ef["zoom"] = (1.6, 1.18) if m == "epico" else (2.0, 1.1)
        if por(ef, t):
            colocados.append(t)
            anterior = tipo
    return []                       # `por` já guardou cada efeito na lista do planejamento


def intensidade_camera(projeto: dict, versao: dict | None = None) -> float:
    m = modo(projeto, versao)
    return 0.0 if m == "calmo" else float(_cfg()["modos"][m].get("camera", 0.8))


def espacamento(projeto: dict, versao: dict | None = None, padrao: float = 1.5) -> float:
    m = modo(projeto, versao)
    return padrao if m == "calmo" else float(_cfg()["modos"][m].get("espacamento_minimo_s", padrao))


def grade_epica(forca: float):
    """Contraste de cinema e luzes douradas (LUT por canal: rápido)."""
    x = np.arange(256, dtype=np.float32) / 255
    curva = x + forca * 0.18 * (x - 0.5) * (1 - np.abs(2 * x - 1))          # curva em S suave
    luz = np.clip((x - 0.6) / 0.4, 0, 1) * forca
    r = np.clip((curva + luz * 0.035) * 255, 0, 255).astype(np.uint8)
    g = np.clip((curva + luz * 0.015) * 255, 0, 255).astype(np.uint8)
    b = np.clip((curva - luz * 0.03 - forca * 0.01) * 255, 0, 255).astype(np.uint8)

    def f(q, t):
        out = np.empty_like(q)
        out[..., 0], out[..., 1], out[..., 2] = r[q[..., 0]], g[q[..., 1]], b[q[..., 2]]
        return out
    return f


ZOOMS = ("zoom_batida", "zoom_digital", "zoom_blur", "zoom_atravessa", "dolly_zoom", "congelar", "visor")


def _um_zoom(efeitos: list, eq: dict, versao=None, banidos=()) -> list:
    """No máximo N zooms por vídeo (config/viral.yaml > equilibrio.max_zoom_por_video): fica o primeiro."""
    teto = int(eq.get("max_zoom_por_video", 0) or 0)
    if teto <= 0:
        return efeitos
    out, n = [], 0
    for e in efeitos:
        if e.get("tipo") in ZOOMS:
            n += 1
            if n > teto:                       # a frase continua com destaque, só que sem outro zoom
                trocas = eq.get("troca_do_zoom", "foco_lente")
                trocas = [trocas] if isinstance(trocas, str) else list(trocas or [])
                trocas = [x for x in trocas if x not in banidos]     # nunca troca por um efeito que ele tira sempre
                nome = str((versao or {}).get("nome", "") if isinstance(versao, dict) else versao or "")
                troca = trocas[sum(map(ord, nome)) % len(trocas)] if trocas else None    # cada versão, um destaque
                if not troca or any(x.get("tipo") == troca and abs(x["inicio"] - e["inicio"]) < 3.0 for x in out):
                    continue
                e = {**e, "tipo": troca}
        out.append(e)
    return out
