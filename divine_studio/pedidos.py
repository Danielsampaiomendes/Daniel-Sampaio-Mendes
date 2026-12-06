"""Ideia do vídeo e pedidos de edição escritos (ou ditados) em português, no mesmo campo do painel.

- A IDEIA (`ideia:` no projeto.yaml) é o roteirinho que o Renato escreve antes de gerar: o app usa para reconhecer o
  tema, escolher as frases que vão para a tela e, sem fala no vídeo, escrever as mensagens a partir dela.
- Os PEDIDOS são frases como "aos 10 segundos tira o efeito", "em 0:12 troca o texto por Pele firme",
  "coloca um zoom aos 8 s", "legenda mais para baixo", "menos efeitos". Cada frase vira uma mudança no projeto.yaml.
  As palavras que o app entende ficam em config/pedidos.yaml. O que ele não entende volta com exemplos (e, com a
  chave do Claude, pode ir para a IA do projeto).
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from .config import load


def cfg() -> dict:
    return load("pedidos")


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(t or "")) if unicodedata.category(c) != "Mn").lower()


# ---------------------------------------------------------------- ideia

def frases_da_ideia(ideia: str, n: int = 3) -> list:
    """Frases curtas da ideia, prontas para a tela (quando o vídeo não tem fala para tirar o texto)."""
    from .auto import _destacar
    from .roteirista import _ok
    partes = [p.strip(" .;:") for p in re.split(r"[.\n;!?]+", str(ideia or "")) if p.strip()]
    out = []
    for p in partes:
        palavras = p.split()
        if not 2 <= len(palavras) <= 10 or not _ok(p):
            continue
        out.append({"titulo": _destacar(p[:1].upper() + p[1:])})
        if len(out) >= n:
            break
    return out


def plano_da_ideia(projeto: dict) -> dict | None:
    """Vídeo sem fala: hooks e mensagens saem da ideia escrita (em vez dos textos genéricos do tema)."""
    msgs = frases_da_ideia(projeto.get("ideia") or "", 4)
    if not msgs:
        return None
    return {"fonte": "ideia", "tema": None, "ganchos": [[msgs[0]]], "mensagens": msgs[1:], "efeitos": []}


# ---------------------------------------------------------------- pedidos

_UNIDADES = ("zero um dois tres quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis "
             "dezessete dezoito dezenove").split()
_DEZENAS = {"vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60}
_EXTENSO = "|".join(sorted(list(_UNIDADES) + ["catorze", "uma", "duas"] + list(_DEZENAS), key=len, reverse=True))


def _valor_extenso(txt: str) -> int | None:
    total = 0
    for w in txt.split():
        if w == "e":
            continue
        if w in _DEZENAS:
            total += _DEZENAS[w]
        elif w in _UNIDADES:
            total += _UNIDADES.index(w)
        elif w in ("uma", "duas", "catorze"):
            total += {"uma": 1, "duas": 2, "catorze": 14}[w]
        else:
            return None
    return total


def _numeros_por_extenso(s: str) -> str:
    """"aos dez segundos" -> "aos 10 segundos" (o ditado às vezes escreve o número por extenso). Só troca o número
    que está no lugar de um tempo: depois de "aos" ou antes de "segundos"; "coloca um zoom" continua como está."""
    num = rf"((?:{_EXTENSO})(?:\s+e\s+(?:{_EXTENSO}))?)"

    def troca(m):
        v = _valor_extenso(m.group("n"))
        return m.group(0) if v is None else f"{m.group('a')}{v}{m.group('d')}"
    s = re.sub(rf"(?P<a>\baos?\s+(?:segundos?\s+)?)(?P<n>{num[1:-1]})(?P<d>\b)", troca, s)
    return re.sub(rf"(?P<a>\b)(?P<n>{num[1:-1]})(?P<d>\s+(?:segundos?|seg)\b)", troca, s)


def _tempo_em_numero(frase: str) -> bool:
    """A frase diz um segundo exato ("aos 10 segundos", "0:12"), e não só "no começo" ou "no final"."""
    s = _numeros_por_extenso(_sem_acento(frase))
    return bool(re.search(r"\b\d{1,2}:\d{2}\b|\b(?:aos?|segundo)\s+(?:segundo\s+)?\d|\b\d+(?:[.,]\d+)?\s*(?:s|seg|segundos?)\b", s))


def _tempo(frase: str, duracao: float) -> float | None:
    s = _numeros_por_extenso(_sem_acento(frase))
    m = re.search(r"\b(\d{1,2}):(\d{2})\b", s)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    m = re.search(r"\b(?:aos?|em|no|nos|segundo)\s+(?:segundo\s+)?(\d+(?:[.,]\d+)?)\s*(?:s\b|seg\b|segundos?\b)?", s)
    if m and re.search(r"\b(aos?|segundos?|seg|s)\b", s[m.start():m.end() + 10]):
        return float(m.group(1).replace(",", "."))
    m = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(?:s|seg|segundos?)\b", s)
    if m and not re.search(r"\b(mais|menos)\s+" + re.escape(m.group(0)), s):
        return float(m.group(1).replace(",", "."))
    if re.search(r"\b(comeco|inicio|abertura)\b", s):
        return 0.5
    if re.search(r"\b(final|fim|encerramento)\b", s):
        return max(0.0, duracao - 3.0)
    return None


def _entre_aspas(frase: str) -> str | None:
    m = re.search(r"[\"“']([^\"”']{2,})[\"”']", frase)
    if m:
        return m.group(1).strip()
    m = re.search(r"\b(?:por|para|escreve|escreva|escrito)\b[: ]+(.{3,})$", frase, re.I)
    return m.group(1).strip(" .") if m else None


def _efeito_pedido(frase: str) -> str | None:
    """Tipo do efeito citado na frase: apelidos de config/pedidos.yaml, depois o nome no catálogo."""
    s = _sem_acento(frase)
    for apelido, tipo in (cfg().get("efeitos") or {}).items():
        if re.search(r"\b" + re.escape(_sem_acento(apelido)) + r"\b", s):
            return tipo
    try:
        from .efeitos import NOMES
        for tipo, nome in NOMES.items():
            if len(nome) > 4 and _sem_acento(nome.split("(")[0].strip()) in s:
                return tipo
    except Exception:
        pass
    return None


def _perto(lista: list, t: float, raio: float):
    """(índice, item) do item com `inicio` mais perto de t, dentro do raio."""
    melhor = None
    for i, x in enumerate(lista or []):
        if not isinstance(x, dict) or x.get("inicio") in (None, ""):
            continue
        d = abs(float(x["inicio"]) - t)
        if d <= raio and (melhor is None or d < melhor[0]):
            melhor = (d, i, x)
    return (melhor[1], melhor[2]) if melhor else (None, None)


def _fora_das_aspas(frase: str) -> str:
    """A frase sem o texto entre aspas: "coloca o texto \"Pele sem pressa\"" é colocar, o "sem" é do texto."""
    return re.sub(r"\"[^\"]*\"|“[^”]*”", " ", str(frase or ""))


def _acao(frase: str) -> str | None:
    """O verbo que aparece PRIMEIRO na frase manda: em "troca o texto por Pele firme e sem manchas" é trocar (o
    "sem" já é do texto). Empate: a ordem de config/pedidos.yaml."""
    s = _sem_acento(_fora_das_aspas(frase))
    melhor = None
    for ordem, (nome, palavras) in enumerate((cfg().get("acoes") or {}).items()):
        for p in palavras:
            m = re.search(r"\b" + re.escape(_sem_acento(p)) + r"\b", s)
            if m and (melhor is None or (m.start(), ordem) < melhor[:2]):
                melhor = (m.start(), ordem, nome)
    return melhor[2] if melhor else None


def _esconder_aspas(texto: str):
    """(texto com cada trecho entre aspas trocado por uma marca, função que devolve os trechos). Nenhum corte de
    pedido acontece dentro das aspas: o texto pedido para a tela chega inteiro ao revisor de compliance."""
    guardados = []

    def esconder(m):
        guardados.append(m.group(0))
        return "\x00" + "q" * len(guardados) + "\x00"
    s = re.sub(r"\"[^\"]*\"|“[^”]*”", esconder, str(texto or ""))
    return s, lambda t: re.sub(r"\x00(q+)\x00", lambda m: guardados[len(m.group(1)) - 1], t)


def _abre_pedido(pedaco: str) -> bool:
    """O pedaço começa outro pedido: tem verbo, segundo ou é um ajuste do vídeo todo."""
    return bool(_acao(pedaco) or _tempo_em_numero(pedaco) or _geral(pedaco))


def interpretar(texto: str) -> list:
    """Uma frase por pedido (ponto, ponto e vírgula, quebra de linha ou ' e depois ' seguido de outro pedido)."""
    escondido, volta = _esconder_aspas(texto)
    out = []
    for p in re.split(r"[;\n]+|\.\s+(?=[A-ZÀ-Ú0-9a\x00])", escondido):
        pedacos = [volta(x) for x in re.split(r"\s+e depois\s+", p)]
        juntos = pedacos[:1]
        for x in pedacos[1:]:
            if _abre_pedido(x):
                juntos.append(x)
            else:                                    # "troca o texto por Cuide hoje e depois agradeça": é o texto
                juntos[-1] += " e depois " + x
        for j in juntos:
            if len(j.strip(" .")) > 2:
                out += _separar(j.strip(" ."))
    return out


def _geral(frase: str) -> bool:
    s = _sem_acento(frase)
    return any(re.search(g["padrao"], s) for g in cfg().get("gerais") or []) or _pedido_de_fontes(s) is not None


def _completo(pedaco: str) -> bool:
    """O pedaço já é um pedido inteiro: tem o segundo e o verbo, ou é um ajuste do vídeo todo sem segundo."""
    if _tempo_em_numero(pedaco):
        return _acao(pedaco) is not None
    return _geral(pedaco)


def _herda_tempo(pedaco: str) -> bool:
    """Pedido sem tempo que vem logo depois de um pedido com tempo ("... e coloca um zoom"): começa pelo verbo e diz
    em quê mexer. Sem as duas coisas ele é o resto do pedido anterior ("troca o texto por Pele firme e macia")."""
    s = _sem_acento(_fora_das_aspas(pedaco)).strip()
    if _tempo_em_numero(pedaco):
        return False
    verbos = [v for nome in ("tirar", "trocar", "por") for v in (cfg().get("acoes") or {}).get(nome, []) if v != "sem"]
    if not any(re.match(r"(?:e\s+)?" + re.escape(_sem_acento(v)) + r"\b", s) for v in verbos):
        return False
    return bool(re.search(r"\b(efeitos?|texto|frase|titulo|som|sfx)\b", s) or _efeito_pedido(s))


def _separar(frase: str) -> list:
    """Dois ou mais pedidos ditados de uma vez ("aos 10 segundos tira o efeito e aos 12 troca o texto por X").

    Corta em vírgula, " e " e antes de "aos N"; depois junta de volta o que ficou incompleto (sem segundo ou sem
    verbo), com o separador original. Assim "troca o texto por Pele firme e macia" e "mude, troque, melhore" não se
    partem, e o que está entre aspas nunca é cortado."""
    s, devolve = _esconder_aspas(frase)
    pedacos = re.split(r"(\s*,\s*|\s+e\s+|\s+(?=aos?\s+(?:\d|(?:%s)\b)))" % _EXTENSO, s, flags=re.I)
    textos, seps = pedacos[0::2], pedacos[1::2] + [""]
    if len(textos) < 2:
        return [frase]
    grupos, atual, ultimo_sep = [], "", " "
    for k, t in enumerate(textos):
        atual += t
        seguinte = textos[k + 1] if k + 1 < len(textos) else None
        # só fecha o pedido quando o que vem depois abre outro (tem verbo, segundo ou é um ajuste geral)
        abre_outro = seguinte is not None and (_acao(seguinte) or _tempo_em_numero(seguinte) or _geral(seguinte))
        if _completo(atual) and abre_outro:
            grupos.append(atual)
            atual, ultimo_sep = "", seps[k]
        elif grupos and _herda_tempo(devolve(atual)) and (seguinte is None or (
                abre_outro and not (_tempo_em_numero(seguinte) and not _acao(seguinte)))):   # o tempo dele vem depois
            # "aos 10 tira o efeito e coloca um zoom": o segundo pedido vale para o mesmo segundo do primeiro
            grupos.append(f"aos {_tempo(devolve(grupos[-1]), 30.0):g} segundos {atual.strip()}")
            atual, ultimo_sep = "", seps[k]
        else:
            atual += seps[k] if seguinte is not None else ""
    if atual.strip():
        if grupos and not _completo(atual):
            grupos[-1] += (ultimo_sep or " ") + atual           # sobra volta para o anterior, como foi escrita
        else:
            grupos.append(atual)
    if any(not _completo(devolve(g)) for g in grupos):
        return [frase]                                   # na dúvida, a frase fica inteira (como sempre foi)
    volta = lambda t: devolve(t).strip(" .,")
    return [volta(g) for g in grupos if volta(g)]


def _pedido_de_fontes(s: str) -> str | None:
    """'padronizar', 'evitar' ou None: a frase (sem acento) fala de gostar ou não da combinação de fontes."""
    f = cfg().get("fontes") or {}
    if re.search(r"\blegendas?\b", s):               # letra da LEGENDA é outro ajuste (tamanho, posição)
        return None
    if f.get("nao_e_combinacao") and re.search(f["nao_e_combinacao"], s):
        return None                                  # tamanho, cor, "não quero mais testar": não é gostar ou não das fontes
    if f.get("evitar") and re.search(f["evitar"], s):
        return "evitar"
    if f.get("padronizar") and re.search(f["padronizar"], s):
        return "padronizar"
    return None


def _versao_citada(s: str, atual: str) -> str:
    m = re.search(r"\b(?:versao|opcao|v)\s*(\d)\b", s) or re.search(r"\b(?:da|na|do|no)\s+([1-9])\b", s)
    if m:
        return f"V{m.group(1)}"
    for k, nome in enumerate(("primeira", "segunda", "terceira"), 1):
        if re.search(rf"\b{nome}\b", s):
            return f"V{k}"
    return atual


def _motivo_compliance(texto: str) -> str | None:
    """Texto pedido para a tela passa pelo revisor na hora (CFM/Anvisa valem mais que o pedido)."""
    from .compliance import revisar
    ruins = [a for a in revisar({"legenda": "", "conteudo_medico": False}, [texto]) if a.nivel == "erro"]
    if ruins:
        return ruins[0].motivo
    # texto de TELA pedido por escrito: também sem quantidade prometida nem prazo (config/pedidos.yaml > texto_proibido)
    for regra in cfg().get("texto_proibido") or []:
        if re.search(regra["padrao"], _sem_acento(texto)):
            return regra["motivo"]
    return None


def _o_que_tem(efeitos: list, autos: list, msgs: list) -> str:
    ef = sorted({round(float(e["inicio"]), 1) for e in list(efeitos) + list(autos)
                 if isinstance(e, dict) and e.get("inicio") not in (None, "")})
    tx = sorted({round(float(m["inicio"]), 1) for m in msgs if isinstance(m, dict) and m.get("inicio") not in (None, "")})
    partes = ([f"efeitos em {', '.join(f'{x:g} s' for x in ef[:8])}"] if ef else []) + \
             ([f"textos em {', '.join(f'{x:g} s' for x in tx[:8])}"] if tx else [])
    return "; ".join(partes) or "nada com segundo marcado (gere a prévia primeiro)"


def _nome_efeito(tipo: str) -> str:
    try:
        from .efeitos import NOMES
        return str(NOMES.get(tipo, tipo)).split("(")[0].strip().lower()
    except Exception:
        return tipo


def _nome_fonte(cod: str) -> str:
    c = (load("fontes").get("combinacoes") or {}).get(cod) or {}
    return f"{cod} {c['nome']}" if c.get("nome") else str(cod)


def _alternativa(tipo_atual: str | None, fora: set) -> str | None:
    """Outro efeito equilibrado para "mude, troque, melhore" (config/pedidos.yaml > trocas_sem_alvo): nunca o
    mesmo, nunca um que já foi recusado neste ponto e nunca um que ele tira sempre."""
    try:
        from .efeitos import QUADRO, TIPOS
        existe = lambda c: c in TIPOS or c in QUADRO
    except Exception:
        existe = lambda c: True
    fora = set(fora) | efeitos_que_o_renato_tira() | {tipo_atual}
    return next((c for c in cfg().get("trocas_sem_alvo") or [] if c not in fora and existe(c)), None)


def _fontes(p: dict, s: str, modo: str, ctx: dict) -> dict:
    """"Gostei das fontes da versão 2, padroniza" e "não gostei das fontes da versão 3"."""
    versao = _versao_citada(s, str(ctx.get("versao") or "V1"))
    usadas = dict(ctx.get("fontes") or {})
    cod = usadas.get(versao)
    if not cod:
        return {"motivo": f"Ainda não sei quais são as fontes da {versao}: gere a prévia e peça de novo."}
    if modo == "padronizar":
        return {"feito": f"Fontes da {versao} ({_nome_fonte(cod)}) viraram o padrão: a versão 1 dos próximos vídeos "
                         "já sai com elas (as outras versões continuam testando alternativas)",
                "aprende": {"fontes_padrao": cod}}
    evitadas = set(padroes()["fontes_evitar"]) | {cod}
    alt = next((c for c in ctx.get("alternativas") or [] if c not in evitadas and c not in usadas.values()), None)
    vs = [dict(v) if isinstance(v, dict) else v for v in p.get("versoes") or []]
    alvo = next((v for v in vs if isinstance(v, dict) and v.get("nome") == versao), None)
    if alt and alvo is not None:
        alvo["fontes"] = alt
        p["versoes"] = vs
        feito = (f"Troquei as fontes da {versao} por {_nome_fonte(alt)} e não uso mais {_nome_fonte(cod)} "
                 "nos próximos vídeos")
    else:
        feito = f"Não uso mais as fontes {_nome_fonte(cod)} nos próximos vídeos"
    return {"feito": feito, "aprende": {"fontes_evitar": cod}}


def aplicar(projeto: dict, texto: str, duracao: float = 30.0, autos: list | None = None,
            contexto: dict | None = None) -> dict:
    """Aplica os pedidos no dicionário do projeto. Devolve {projeto, aplicados, nao_entendi, avisos, mudou}.

    `autos`: efeitos automáticos da versão (trabalho/linha_<V>.json), para "tira o efeito aos 10 s" alcançar também
    o que o ritmo colocou sozinho (vai para efeitos_evitar e não volta).
    `contexto`: {"versao": a versão aberta, "fontes": {versão: código da combinação}, "alternativas": [códigos],
    "duracao_certa": True quando `duracao` foi medida (aí um segundo depois do fim do vídeo é recusado)}.
    `avisos`: para cada frase não aplicada, o motivo em português (o que faltou dizer, o que existe perto).
    """
    p = dict(projeto)
    ctx = contexto or {}
    raio = float(cfg().get("raio_s", 2.5))
    aplicados, nao, avisos = [], [], []

    def recusar(frase: str, motivo: str | None = None) -> None:
        nao.append(frase)
        if motivo:
            avisos.append({"pedido": frase, "motivo": motivo})

    for frase in interpretar(texto):
        frase = re.sub(r"\s*\bpor favor\b", "", frase, flags=re.I).strip(" ,.") or frase
        s = _numeros_por_extenso(_sem_acento(frase))
        t = _tempo(frase, duracao)
        acao = _acao(frase)
        com_segundo = _tempo_em_numero(frase)
        feito, aprende, tirado_tipo, motivo = None, None, None, None
        # ---- combinação de fontes: "gostei das fontes da versão 2, padroniza"
        modo_f = _pedido_de_fontes(s) if not com_segundo else None
        if modo_f:
            r = _fontes(p, s, modo_f, ctx)
            if r.get("feito"):
                aplicados.append({"pedido": frase, "feito": r["feito"], "aprende": r["aprende"]})
            else:
                recusar(frase, r.get("motivo"))
            # "gostei das fontes, mas testa outras": padroniza E liga o teste nas versões 2 e 3 (regra geral abaixo)
            if not (r.get("feito") and any(g["campo"] == "fontes_livres" and re.search(g["padrao"], s)
                                           for g in cfg().get("gerais") or [])):
                continue
        # ---- ajustes do vídeo inteiro: só frase SEM tempo. Com qualquer tempo ("aos 10 segundos", "no começo", "no
        # final") o pedido é daquele ponto: nunca vira regra do vídeo todo nem padrão dos próximos
        gerais_feitos, campos = [], set()
        casa_geral = any(re.search(g["padrao"], s) for g in cfg().get("gerais") or [])
        so_no_ponto = ("Com tempo no pedido eu mexo só naquele ponto. Para o vídeo todo, diga sem o tempo."
                       if t is not None and casa_geral else None)
        for g in (cfg().get("gerais") or []) if t is None else []:
            if g["campo"] in campos or not re.search(g["padrao"], s):
                continue
            alvo = p
            chaves = g["campo"].split(".")
            for k in chaves[:-1]:
                atual = alvo.get(k)
                alvo[k] = dict(atual) if isinstance(atual, dict) else ({"ativo": True} if atual else {})
                alvo = alvo[k]
            if "soma" in g:
                base = float(alvo.get(chaves[-1], g.get("base", 0)) or g.get("base", 0))
                alvo[chaves[-1]] = round(min(g.get("max", 1e9), max(g.get("min", -1e9), base + float(g["soma"]))), 3)
            else:
                alvo[chaves[-1]] = g["valor"]
            campos.add(g["campo"])
            aprende = {"campo": g["campo"], "valor": alvo[chaves[-1]]} if g.get("aprende", True) else None
            gerais_feitos.append({"pedido": frase, "feito": g["resposta"], **({"aprende": aprende} if aprende else {})})
        if gerais_feitos:
            aplicados += gerais_feitos
            continue
        if t is None or acao is None:
            if modo_f:                               # o pedido de fontes já foi respondido acima
                continue
            if t is None and re.search(r"\b(padroniz|como padrao|usa sempre|use sempre)", s):
                recusar(frase, "Diga o que padronizar. Para as fontes: \"gostei das fontes da versão 2, padroniza\". "
                               "A versão inteira você aprova no botão Aprovar.")
                continue
            recusar(frase, "Faltou dizer o segundo. Ex.: \"aos 8 segundos " + frase[:1].lower() + frase[1:] + "\""
                    if acao else ("Diga o que fazer nesse ponto: tira, troca ou coloca. " + (so_no_ponto or "")).strip()
                    if t is not None else None)
            continue
        if com_segundo and ctx.get("duracao_certa") and t > float(duracao) + 0.05:
            recusar(frase, f"O vídeo tem {float(duracao):.0f} segundos: não existe o segundo {t:g}.")
            continue
        efeitos = list(p.get("efeitos") or [])
        msgs = list(p.get("mensagens") or [])
        sons = list(p.get("sons") or [])
        evitados = [(e.get("tipo"), float(e.get("inicio", 0) or 0)) for e in p.get("efeitos_evitar") or []
                    if isinstance(e, dict)]
        # automático que já foi tirado (a prévia ainda não foi refeita) não conta de novo
        vivos = [a for a in autos or [] if isinstance(a, dict) and a.get("inicio") not in (None, "") and not any(
            a.get("tipo") == tp and abs(float(a["inicio"]) - ti) < 0.05 for tp, ti in evitados)]
        ja_tirado = len(vivos) < len(autos or []) and _perto(vivos, t, raio)[1] is None \
            and _perto([a for a in autos or [] if isinstance(a, dict)], t, raio)[1] is not None
        # "tira os efeitos e deixa só o texto": o que ele manda MANTER não é o alvo do pedido
        manter = cfg().get("manter")
        alvo_s = re.sub(rf"[,\s]*\b(?:e\s+|mas\s+)?(?:{manter})\b.*$", "", s) if manter else s
        alvo_s = alvo_s if _acao(alvo_s) else s
        quer_texto = bool(re.search(r"\b(texto|frase|mensagem|titulo|escrit)", alvo_s))
        quer_som = bool(re.search(r"\b(som|sfx|barulho|efeito sonoro)\b", alvo_s))
        diz_efeito = not quer_texto and not quer_som and bool(re.search(r"\befeitos?\b", alvo_s) or _efeito_pedido(alvo_s))
        # "tira isso", "mude esse elemento": sem dizer se é efeito ou texto, vale o que está mais perto do segundo dito
        texto_mais_perto = False
        if not quer_texto and not quer_som and not diz_efeito:
            _, mt = _perto(msgs, t, raio)
            _, e1 = _perto(efeitos, t, raio)
            _, e2 = _perto(vivos, t, raio)
            d_ef = min([abs(float(x["inicio"]) - t) for x in (e1, e2) if x] or [1e9])
            texto_mais_perto = mt is not None and abs(float(mt["inicio"]) - t) < d_ef
        if acao == "tirar":
            quer_texto = quer_texto or texto_mais_perto
            i, meu = _perto(msgs if quer_texto else sons if quer_som else efeitos, t, raio)
            _, ef = _perto(vivos, t, raio) if not quer_texto and not quer_som else (None, None)
            if ef and meu and abs(float(meu["inicio"]) - t) <= abs(float(ef["inicio"]) - t):
                ef = None                                     # o seu está mais perto do tempo dito
            if ef or (i is None and not quer_texto and not quer_som):
                i = None if ef else i
                if ef:
                    p["efeitos_evitar"] = list(p.get("efeitos_evitar") or []) + [{"tipo": ef["tipo"], "inicio": ef["inicio"]}]
                    feito = f"Tirei o efeito automático ({ef['tipo']}) de {float(ef['inicio']):.1f} s"
                    tirado_tipo = ef["tipo"]
                elif not diz_efeito:                           # "tira isso aos 10": pode ser o texto
                    i, _ = _perto(msgs, t, raio)
                    if i is not None:
                        quer_texto = True
            if not feito and i is not None:
                alvo = msgs if quer_texto else sons if quer_som else efeitos
                tirado = alvo.pop(i)
                feito = f"Tirei {'o texto' if quer_texto else 'o som' if quer_som else 'o efeito'} de {float(tirado['inicio']):.1f} s"
            if not feito:
                motivo = ("Esse efeito já foi tirado: gere a prévia para ver sem ele." if ja_tirado and diz_efeito else
                          f"Não achei {'texto' if quer_texto else 'som' if quer_som else 'efeito'} perto de {t:g} s. "
                          f"O que existe: {_o_que_tem(efeitos, vivos, msgs)}.")
        elif acao == "trocar":
            novo_txt = _entre_aspas(frase)
            tipo = _efeito_pedido(frase.split(" por ", 1)[-1]) if " por " in frase.lower() else None
            sem_alvo = not tipo and not novo_txt and not quer_texto        # "mude, troque, melhore"
            if sem_alvo and texto_mais_perto:
                motivo = (f"O que está mais perto de {t:g} s é um texto: diga o novo entre aspas, ex.: aos {t:g} segundos "
                          "troca o texto por \"Pele firme\".")
            elif (tipo and not quer_texto) or sem_alvo:
                i, ef = _perto(efeitos, t, raio)
                _, auto = _perto(vivos, t, raio)
                if auto and ef and abs(float(ef["inicio"]) - t) <= abs(float(auto["inicio"]) - t):
                    auto = None                               # o seu está mais perto do tempo dito
                velho = auto or ef
                if sem_alvo and velho:
                    ponto = float(velho["inicio"])
                    tipo = _alternativa(velho.get("tipo"), {tp for tp, ti in evitados if abs(ti - ponto) < 0.6})
                    if not tipo:
                        motivo = "Já testei as alternativas neste ponto. Diga qual efeito quer, ex.: \"troca por luz dourada\"."
                elif sem_alvo:
                    _, m = _perto(msgs, t, raio)
                    motivo = (f"Em {float(m['inicio']):g} s tem um texto: diga o novo entre aspas, ex.: aos {t:g} segundos "
                              "troca o texto por \"Pele firme\"." if m else
                              f"Não achei efeito perto de {t:g} s. O que existe: {_o_que_tem(efeitos, vivos, msgs)}.")
                if tipo:
                    if ef is None or auto:
                        if auto:
                            # sai SÓ deste ponto deste vídeo: "mude, troque, melhore" não é "nunca mais use" e
                            # não entra na conta dos efeitos tirados
                            p["efeitos_evitar"] = list(p.get("efeitos_evitar") or []) + [{"tipo": auto["tipo"], "inicio": auto["inicio"]}]
                        efeitos.append({"tipo": tipo, "inicio": round(float((auto or {}).get("inicio", t)), 2)})
                    else:
                        if sem_alvo and (ef.get("tipo"), float(ef["inicio"])) not in evitados:
                            # o que ele recusou neste ponto fica anotado: o próximo "melhore" não volta nele
                            p["efeitos_evitar"] = list(p.get("efeitos_evitar") or []) + [
                                {"tipo": ef.get("tipo"), "inicio": ef["inicio"]}]
                        efeitos[i] = {"tipo": tipo, "inicio": ef["inicio"]}
                    feito = (f"Troquei o efeito de {float(velho['inicio']):.1f} s ({_nome_efeito(velho.get('tipo'))}) por "
                             f"{_nome_efeito(tipo)}" if sem_alvo else f"Troquei o efeito de {t:.1f} s por {tipo}")
            elif novo_txt:
                motivo = _motivo_compliance(novo_txt)
                if motivo:
                    motivo = f"Não pus o texto \"{novo_txt}\": {motivo}"
                else:
                    i, m = _perto(msgs, t, raio)
                    if m is None:
                        msgs.append({"titulo": novo_txt, "inicio": round(t, 2)})
                        feito = f"Pus o texto \"{novo_txt}\" em {t:.1f} s"
                    else:
                        msgs[i] = {**m, "titulo": novo_txt}
                        feito = f"Troquei o texto de {float(m['inicio']):.1f} s por \"{novo_txt}\""
            else:
                motivo = f"Diga o novo texto entre aspas, ex.: aos {t:g} segundos troca o texto por \"Pele firme\"."
        elif acao == "por":
            tipo = _efeito_pedido(frase)
            novo_txt = _entre_aspas(frase) if quer_texto else None
            if novo_txt:
                motivo = _motivo_compliance(novo_txt)
                if motivo:
                    motivo = f"Não pus o texto \"{novo_txt}\": {motivo}"
                else:
                    msgs.append({"titulo": novo_txt, "inicio": round(t, 2)})
                    feito = f"Pus o texto \"{novo_txt}\" em {t:.1f} s"
            elif tipo == "insert_foto":                  # a imagem vem do acervo, pelas palavras do pedido
                from .acervo import buscar
                achadas = buscar(re.sub(r"\d+[.,:]?\d*\s*(s|seg|segundos?)?\b", " ", frase), n=1)
                if achadas:
                    efeitos.append({"tipo": tipo, "inicio": round(t, 2), "foto": achadas[0]["arquivo"]})
                    feito = f"Pus a imagem {Path(achadas[0]['arquivo']).name} em {t:.1f} s"
                else:
                    motivo = "Não achei imagem com essas palavras no acervo. Diga o que aparece nela, ex.: \"imagem do laser\"."
            elif tipo:
                efeitos.append({"tipo": tipo, "inicio": round(t, 2)})
                feito = f"Pus {tipo} em {t:.1f} s"
            else:
                motivo = "Diga o que colocar: um efeito (zoom, luz dourada, foco) ou o texto entre aspas."
        elif acao in ("antes", "depois"):
            passo = float(cfg().get("passo_s", 0.5)) * (-1 if acao == "antes" else 1)
            alvo = msgs if quer_texto else sons if quer_som else efeitos
            i, x = _perto(alvo, t, raio)
            if x is not None:
                alvo[i] = {**x, "inicio": round(max(0.0, float(x["inicio"]) + passo), 2)}
                feito = f"Movi para {alvo[i]['inicio']:.1f} s"
            else:
                motivo = f"Não achei o que mover perto de {t:g} s. O que existe: {_o_que_tem(efeitos, [], msgs)}."
        if not feito and so_no_ponto:
            motivo = f"{motivo} {so_no_ponto}" if motivo else so_no_ponto
        if feito:
            p["efeitos"], p["mensagens"], p["sons"] = efeitos, msgs, sons
            aplicados.append({"pedido": frase, "feito": feito,
                              **({"aprende": {"efeito_tirado": tirado_tipo}} if tirado_tipo else {})})
        else:
            recusar(frase, motivo)
    for k in ("efeitos", "mensagens", "sons"):
        if k in p and not p[k] and k not in projeto:
            del p[k]
    return {"projeto": p, "aplicados": aplicados, "nao_entendi": nao, "avisos": avisos, "mudou": bool(aplicados),
            "aprendidos": [a for a in aplicados if a.get("aprende")]}


# ---------------------------------------------------------------- o que o Renato pede vira padrão dos próximos

def _arq_padroes() -> Path:
    from .aprendizado import PROJETOS
    return Path(PROJETOS) / ".padroes_aprendidos.json"


def padroes() -> dict:
    """{"campos": {"legendas.posicao": 0.7, "ritmo": "calmo"}, "efeitos_tirados": {"congelar": 2},
    "fontes_padrao": "P1", "fontes_evitar": ["C"], "esquecidos": [...]} (só no Mac)."""
    import json
    try:
        d = json.loads(_arq_padroes().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    return {"campos": dict(d.get("campos") or {}), "efeitos_tirados": dict(d.get("efeitos_tirados") or {}),
            "fontes_padrao": d.get("fontes_padrao") or None, "fontes_evitar": list(d.get("fontes_evitar") or []),
            "esquecidos": list(d.get("esquecidos") or [])}


def _gravar_padroes(d: dict) -> bool:
    import json
    try:
        from . import guardar
        _arq_padroes().parent.mkdir(parents=True, exist_ok=True)
        guardar.gravar_texto(_arq_padroes(), json.dumps(d, ensure_ascii=False, indent=1))
        return True
    except OSError:
        return False


def aprender(itens: list) -> list:
    """Guarda cada pedido geral como padrão e conta os efeitos tirados. Devolve frases para a tela."""
    d, frases = padroes(), []
    for it in itens:
        if "campo" in it:
            d["campos"][it["campo"]] = it["valor"]
            frases.append("Guardei como padrão dos próximos vídeos.")
        elif it.get("efeito_tirado"):
            t = it["efeito_tirado"]
            d["efeitos_tirados"][t] = int(d["efeitos_tirados"].get(t, 0)) + 1
            if d["efeitos_tirados"][t] == int(cfg().get("tirar_vira_regra", 2)):
                frases.append(f"Você já tirou o efeito {t} mais de uma vez: ele sai do sorteio dos próximos vídeos.")
        elif it.get("fontes_padrao"):
            d["fontes_padrao"] = it["fontes_padrao"]
            d["fontes_evitar"] = [c for c in d["fontes_evitar"] if c != it["fontes_padrao"]]
            frases.append("Guardei esta combinação de fontes como padrão dos próximos vídeos.")
        elif it.get("fontes_evitar"):
            if it["fontes_evitar"] not in d["fontes_evitar"]:
                d["fontes_evitar"].append(it["fontes_evitar"])
            if d["fontes_padrao"] == it["fontes_evitar"]:
                d["fontes_padrao"] = None
            frases.append("Guardei: esta combinação de fontes não entra mais nos próximos vídeos.")
    _gravar_padroes(d)
    return sorted(set(frases))


def fontes_padrao() -> str | None:
    """A combinação que ele mandou padronizar (só vale se ainda existe em config/fontes.yaml)."""
    cod = padroes()["fontes_padrao"]
    return cod if cod in (load("fontes").get("combinacoes") or {}) else None


def fontes_evitadas() -> set:
    return set(padroes()["fontes_evitar"])


def lista_padroes() -> list:
    """O que o app aprendeu, em frases, para a tela ("O que já aprendi com você"). Cada item tem a `chave` que
    `esquecer` recebe."""
    d = padroes()
    nomes = cfg().get("nomes_dos_campos") or {}
    regra = int(cfg().get("tirar_vira_regra", 2))
    out = []
    if d["fontes_padrao"]:
        out.append({"chave": "fontes_padrao", "texto": f"Fontes padrão da versão 1: {_nome_fonte(d['fontes_padrao'])}"})
    for cod in d["fontes_evitar"]:
        out.append({"chave": f"fontes_evitar:{cod}", "texto": f"Fontes que não uso mais: {_nome_fonte(cod)}"})
    for campo, valor in d["campos"].items():
        v = {True: "sim", False: "não"}.get(valor, valor) if isinstance(valor, bool) else valor
        out.append({"chave": f"campo:{campo}", "texto": f"{nomes.get(campo, campo)}: {v}"})
    for tipo, n in d["efeitos_tirados"].items():
        if int(n) >= regra:
            out.append({"chave": f"efeito:{tipo}", "texto": f"Efeito que não entra mais sozinho: {_nome_efeito(tipo)} "
                                                             f"(você tirou {int(n)} vezes)"})
    return out


def esquecer(chave: str) -> bool:
    """Desfaz um padrão aprendido. Nada some: o que foi esquecido fica em `esquecidos`, com a data."""
    import time
    d = padroes()
    tipo, _, nome = str(chave).partition(":")
    velho = None
    if tipo == "fontes_padrao" and d["fontes_padrao"]:
        velho, d["fontes_padrao"] = d["fontes_padrao"], None
    elif tipo == "fontes_evitar" and nome in d["fontes_evitar"]:
        velho = nome
        d["fontes_evitar"].remove(nome)
    elif tipo == "campo" and nome in d["campos"]:
        velho = d["campos"].pop(nome)
    elif tipo == "efeito" and nome in d["efeitos_tirados"]:
        velho = d["efeitos_tirados"].pop(nome)
    else:
        return False
    d["esquecidos"].append({"chave": str(chave), "valor": velho, "em": time.strftime("%Y-%m-%d %H:%M")})
    return _gravar_padroes(d)


def efeitos_que_o_renato_tira() -> set:
    n = int(cfg().get("tirar_vira_regra", 2))
    return {t for t, k in padroes()["efeitos_tirados"].items() if int(k) >= n}


def aplicar_padroes(projeto: dict) -> list:
    """Na edição automática de um vídeo novo: aplica o que ele já pediu antes. O padrão aprendido vale mais que o
    valor que a edição automática montou (ex.: a trilha que ela liga sozinha em todo vídeo); só não religa
    um recurso desligado no projeto (ex.: `legendas: false`). Devolve as frases do que mudou."""
    feitos = []
    for campo, valor in padroes()["campos"].items():
        chaves = campo.split(".")
        alvo = projeto
        for k in chaves[:-1]:
            atual = alvo.get(k)
            if atual is False:                       # recurso desligado neste projeto: não religa
                alvo = None
                break
            alvo[k] = dict(atual) if isinstance(atual, dict) else ({"ativo": True} if atual else {})
            alvo = alvo[k]
        if alvo is None or alvo.get(chaves[-1]) == valor:
            continue
        alvo[chaves[-1]] = valor
        feitos.append(f"{campo} = {valor}")
    return feitos


CAMPOS = ("efeitos", "mensagens", "sons", "efeitos_evitar", "legendas", "ritmo", "audio", "sfx_automaticos",
          "ritmo_fixo", "fontes_livres", "versoes")


def aplicar_no_projeto(pasta: Path, texto: str, versao: str = "V1") -> dict:
    """Lê o projeto e aplica os pedidos. Devolve o resumo para a tela e `dados`: só os campos que mudaram
    (quem grava é o painel, pelo mesmo caminho seguro de todo salvamento)."""
    import json

    import yaml
    pasta = Path(pasta)
    d = yaml.safe_load((pasta / "projeto.yaml").read_text(encoding="utf-8")) or {}
    try:
        linha = json.loads((pasta / "trabalho" / f"linha_{versao}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        linha = {}
    try:
        dur = float(json.loads((pasta / "trabalho" / "base.json").read_text(encoding="utf-8")).get("duracao") or 0)
    except (OSError, ValueError, TypeError):
        dur = 0.0
    dur_certa = dur > 0                           # sem a base montada, não dá para dizer que um segundo não existe
    dur = dur or 30.0
    try:
        rod = json.loads((pasta / "trabalho" / "rodizio_escolhido.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rod = {}
    fontes = {v: x.get("fontes") for v, x in rod.items() if isinstance(x, dict) and x.get("fontes")}
    for v in d.get("versoes") or []:
        if isinstance(v, dict) and v.get("fontes") and v.get("nome"):
            fontes[v["nome"]] = v["fontes"]
    try:
        from .estilos import fontes_do
        from .fonts import todas_combinacoes
        alternativas = list(fontes_do(d)) + [c for c in todas_combinacoes() if c not in fontes_do(d)]
    except Exception:
        alternativas = []
    r = aplicar(d, texto, dur, linha.get("efeitos") or [],
                {"versao": versao, "fontes": fontes, "alternativas": alternativas, "duracao_certa": dur_certa})
    dados = {k: r["projeto"].get(k) for k in CAMPOS if r["projeto"].get(k) != d.get(k)}
    novos = aprender([a["aprende"] for a in r["aprendidos"]]) if (r.get("aprendidos")) else []
    for a in r["aplicados"]:
        a.pop("aprende", None)
    return {"aplicados": r["aplicados"], "nao_entendi": r["nao_entendi"], "avisos": r["avisos"],
            "exemplos": cfg().get("exemplos") or [], "dados": dados, "aprendi": novos}


def pedido_canva(pasta: Path, texto: str = "", t: float | None = None) -> str:
    """Instrução pronta para colar no Claude (com o conector do Canva): gerar um fundo ou elemento gráfico no padrão
    Liquid Glass para este vídeo. O app não fala com o Canva sozinho; a imagem volta para o projeto pelo botão de
    enviar arquivo (pasta bruto/) e entra no vídeo como "Foto que entra na fala"."""
    import yaml
    pasta = Path(pasta)
    d = yaml.safe_load((pasta / "projeto.yaml").read_text(encoding="utf-8")) or {}
    c = (load("identidade").get("liquid_glass") or {}).get("canva") or {}
    onde = f" para entrar aos {float(t):.0f} segundos do vídeo" if t not in (None, "") else ""
    return (c.get("abertura", "Gere no Canva (IA) uma imagem para um vídeo da Divine Medical Spa.") + "\n\n"
            f"Vídeo: {d.get('titulo', pasta.name)}\n"
            + (f"Ideia do vídeo: {d['ideia']}\n" if d.get("ideia") else "")
            + (f"O que eu preciso{onde}: {texto.strip()}\n" if texto.strip() else
               f"O que eu preciso{onde}: um elemento gráfico ou fundo que combine com a ideia acima.\n")
            + "\nPadrão visual (Liquid Glass Divine):\n" + str(c.get("receita", "")).strip() + "\n\n"
            + str(c.get("entrega", "")).strip().replace("{pasta}", f"projetos/{pasta.name}/bruto"))
