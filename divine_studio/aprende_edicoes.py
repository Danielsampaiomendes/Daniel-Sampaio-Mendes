"""Auto aprendizado pelas edições: o app aprende com o que o Renato muda à mão, sem ele precisar pedir.

1. A edição automática termina: o plano gerado fica guardado em trabalho/plano_auto.yaml (`guardar_retrato`).
2. Ele aprova ou exporta a final: o retrato é comparado com o projeto.yaml final (`comparar`) e o que ele mudou à
   mão fica anotado em projetos/.edicoes_observadas.json, uma vez por vídeo (`registrar`): posição e tamanho da
   legenda, efeitos tirados ou trocados (por tipo), hook trocado, volume da trilha, ritmo e fontes.
3. A mesma mudança em `vira_padrao_em` vídeos diferentes (config/aprende_edicoes.yaml) vira padrão: entra em
   projetos/.padroes_aprendidos.json pelas funções de pedidos.py, no mesmo formato, e aparece na lista
   "O que já aprendi com você" com o botão Esquecer.
4. A próxima edição automática já sai com ela: pedidos.aplicar_padroes (campos) e `aplicar` (efeitos que ele tira e
   tipo de hook da versão 1).
Nada aqui derruba a edição: quem chama envolve em try.
"""
from __future__ import annotations

import contextlib
import json
import time
from pathlib import Path

import yaml

from .config import load

try:                                   # Mac e Linux: as três versões da final podem terminar ao mesmo tempo
    import fcntl
except ImportError:                    # pragma: no cover
    fcntl = None

RETRATO = "plano_auto.yaml"


def cfg() -> dict:
    return load("aprende_edicoes") or {}


def _vira_padrao_em() -> int:
    return max(1, int(cfg().get("vira_padrao_em", 2)))


# ---------------------------------------------------------------- 1. retrato do plano automático

def guardar_retrato(pasta: Path, plano: dict) -> Path:
    """Guarda o plano que a edição automática gerou (o ponto de partida das mudanças à mão)."""
    from . import guardar
    arq = Path(pasta) / "trabalho" / RETRATO
    limpo = {k: v for k, v in dict(plano).items() if not str(k).startswith("_")}
    guardar.gravar_texto(arq, "# Plano gerado pela edição automática (não edite: é a base do aprendizado)\n"
                         + yaml.safe_dump(limpo, allow_unicode=True, sort_keys=False, width=1000))
    return arq


def ler_retrato(pasta: Path) -> dict | None:
    try:
        d = yaml.safe_load((Path(pasta) / "trabalho" / RETRATO).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    return d if isinstance(d, dict) else None


# ---------------------------------------------------------------- 2. o que ele mudou à mão

def _valor(d: dict, campo: str):
    alvo = d
    for k in campo.split("."):
        if not isinstance(alvo, dict):
            return None
        alvo = alvo.get(k)
    return alvo


def _efeitos(d: dict) -> list:
    return [e for e in d.get("efeitos") or [] if isinstance(e, dict) and e.get("tipo")]


def _v1(d: dict) -> dict:
    vs = [v for v in d.get("versoes") or [] if isinstance(v, dict)]
    return next((v for v in vs if v.get("nome") == "V1"), vs[0] if vs else {})


def _titulos(hook) -> list:
    if isinstance(hook, list):
        return [str(b.get("titulo") if isinstance(b, dict) else b) for b in hook]
    return [str(hook)] if hook not in (None, "", "auto") else []


def _nome_efeito(tipo: str) -> str:
    from .pedidos import _nome_efeito as nome
    return nome(tipo)


def comparar(plano: dict, final: dict, fontes_do_plano: str | None = None) -> list:
    """Lista das mudanças feitas à mão entre o plano automático e o projeto final. Cada uma tem `chave` (a mesma
    mudança em outro vídeo tem a mesma chave), `tipo`, `valor` e `texto` (a frase para a tela).
    `fontes_do_plano`: a combinação que o app usou na V1 quando o plano não fixa uma (quem souber, passa)."""
    c = cfg()
    out = []
    nomes = load("pedidos").get("nomes_dos_campos") or {}
    # legenda (posição e tamanho) e volume da trilha: vale o sentido da mudança
    for campo, regra in (c.get("numeros") or {}).items():
        novo = _valor(final, campo)
        if not isinstance(novo, (int, float)) or isinstance(novo, bool):
            continue
        velho = _valor(plano, campo)
        velho = float(velho) if isinstance(velho, (int, float)) and not isinstance(velho, bool) else float(regra.get("base", 0))
        if abs(float(novo) - velho) <= float(regra.get("tolerancia", 0)):
            continue
        sentido = "+" if float(novo) > velho else "-"
        out.append({"chave": f"campo:{campo}:{sentido}", "tipo": "campo", "campo": campo, "valor": float(novo),
                    "de": velho, "texto": f"{nomes.get(campo, campo)}: de {velho:g} para {float(novo):g}"})
    # ritmo, efeitos automáticos, trilha e sons: vale o valor novo
    escolhas = c.get("escolhas") or {}
    for campo, padrao in (escolhas.items() if isinstance(escolhas, dict) else ((x, None) for x in escolhas)):
        novo, velho = _valor(final, campo), _valor(plano, campo)
        velho = padrao if velho is None else velho
        if novo is None or novo == velho or isinstance(novo, (dict, list)):
            continue
        out.append({"chave": f"campo:{campo}={json.dumps(novo, ensure_ascii=False)}", "tipo": "campo",
                    "campo": campo, "valor": novo, "de": velho, "texto": f"{nomes.get(campo, campo)}: {novo}"})
    # efeitos tirados ou trocados por outro no mesmo ponto (por tipo, uma vez por vídeo)
    raio = float(c.get("troca_raio_s", 0.8))
    restam = list(_efeitos(final))
    novos_no_final = [e for e in restam if not any(
        e.get("tipo") == x.get("tipo") and e.get("inicio") == x.get("inicio") for x in _efeitos(plano))]
    vistos = set()
    for e in _efeitos(plano):
        igual = next((x for x in restam if x.get("tipo") == e["tipo"] and x.get("inicio") == e.get("inicio")), None) \
            or next((x for x in restam if x.get("tipo") == e["tipo"]), None)
        if igual is not None:
            restam.remove(igual)                  # continua no vídeo (talvez em outro segundo): não foi tirado
            continue
        if e["tipo"] in vistos:
            continue
        vistos.add(e["tipo"])
        t = e.get("inicio")
        troca = next((x for x in novos_no_final if t not in (None, "") and x.get("inicio") not in (None, "")
                      and x.get("tipo") != e["tipo"] and abs(float(x["inicio"]) - float(t)) <= raio), None)
        texto = (f"Trocou o efeito {_nome_efeito(e['tipo'])} por {_nome_efeito(troca['tipo'])}" if troca
                 else f"Tirou o efeito {_nome_efeito(e['tipo'])}")
        out.append({"chave": f"efeito:{e['tipo']}", "tipo": "efeito_tirado", "valor": e["tipo"],
                    **({"por": troca["tipo"]} if troca else {}), "texto": texto})
    # efeitos automáticos do ritmo tirados à mão (linha do tempo ou pedido): ficam em efeitos_evitar
    ja = {(x.get("tipo"), x.get("inicio")) for x in plano.get("efeitos_evitar") or [] if isinstance(x, dict)}
    for x in final.get("efeitos_evitar") or []:
        if isinstance(x, dict) and x.get("tipo") and (x.get("tipo"), x.get("inicio")) not in ja \
                and x["tipo"] not in vistos:
            vistos.add(x["tipo"])
            out.append({"chave": f"efeito:{x['tipo']}", "tipo": "efeito_tirado", "valor": x["tipo"],
                        "texto": f"Tirou o efeito {_nome_efeito(x['tipo'])}"})
    # fontes da versão 1
    f_plano = _v1(plano).get("fontes") or fontes_do_plano
    f_final = _v1(final).get("fontes")
    if f_final and f_final != f_plano:
        out.append({"chave": f"fontes:{f_final}", "tipo": "fontes", "valor": f_final, "de": f_plano,
                    "texto": f"Fontes da versão 1: {f_final}"})
    # hook da versão 1
    h_plano, h_final = _v1(plano), _v1(final)
    if (h_final.get("hook_id") or None) != (h_plano.get("hook_id") or None) or (
            not h_final.get("hook_id") and _titulos(h_final.get("hook")) != _titulos(h_plano.get("hook"))
            and _titulos(h_final.get("hook"))):
        tipo = None
        if h_final.get("hook_id"):
            with contextlib.suppress(Exception):
                from .hooks import por_id
                tipo = (por_id(h_final["hook_id"]) or {}).get("tipo")
        texto = " / ".join(_titulos(h_final.get("hook"))) or str(h_final.get("hook_id") or "")
        out.append({"chave": f"hook_tipo:{tipo}" if tipo else "hook:proprio", "tipo": "hook", "valor": tipo,
                    "hook_id": h_final.get("hook_id"),
                    "texto": f"Trocou o hook da versão 1 por \"{texto[:60]}\"" + (f" ({tipo})" if tipo else "")})
    return out


# ---------------------------------------------------------------- 3. anotar por vídeo e virar padrão

def _arq() -> Path:
    from . import pedidos
    return pedidos._arq_padroes().parent / ".edicoes_observadas.json"     # ao lado dos padrões (só no Mac)


def _ler() -> dict:
    try:
        d = json.loads(_arq().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    return {"projetos": dict(d.get("projetos") or {}), "promovidos": dict(d.get("promovidos") or {})}


@contextlib.contextmanager
def _trava():
    fh = None
    if fcntl is not None:
        try:
            _arq().parent.mkdir(parents=True, exist_ok=True)
            fh = open(_arq().with_suffix(".lock"), "w")
            fcntl.flock(fh, fcntl.LOCK_EX)
        except OSError:
            fh = None
    try:
        yield
    finally:
        if fh is not None:
            with contextlib.suppress(OSError):
                fcntl.flock(fh, fcntl.LOCK_UN)
            fh.close()


def _gravar(d: dict) -> None:
    from . import guardar
    guardar.gravar_texto(_arq(), json.dumps(d, ensure_ascii=False, indent=1))


def _ja_e_padrao(m: dict) -> bool:
    """A mudança já está entre os padrões (ele pediu antes pelo campo de pedidos, por exemplo)."""
    from . import pedidos
    d = pedidos.padroes()
    if m["tipo"] == "campo":
        return d["campos"].get(m["campo"]) == m["valor"]
    if m["tipo"] == "efeito_tirado":
        return m["valor"] in pedidos.efeitos_que_o_renato_tira()
    if m["tipo"] == "fontes":
        return d["fontes_padrao"] == m["valor"]
    if m["tipo"] == "hook":
        return d["campos"].get("hook_tipo") == m["valor"]
    return False


def _promover(chave: str, vezes: list) -> str | None:
    """Grava o padrão pelas funções de pedidos.py (mesmo formato, mesma lista, mesmo Esquecer)."""
    from . import pedidos
    m = vezes[-1]
    if m["tipo"] == "campo":
        valor = m["valor"]
        regra = (cfg().get("numeros") or {}).get(m["campo"])
        if regra:                                  # números: a média do que ele escolheu, dentro dos limites
            media = sum(float(x["valor"]) for x in vezes) / len(vezes)
            media = min(float(regra.get("max", 1e9)), max(float(regra.get("min", -1e9)), media))
            casas = int(regra.get("casas", 2))
            valor = int(round(media)) if casas == 0 else round(media, casas)
            valor = int(valor) if float(valor).is_integer() else valor     # -26, não -26.0
        pedidos.aprender([{"campo": m["campo"], "valor": valor}])
        nome = (load("pedidos").get("nomes_dos_campos") or {}).get(m["campo"], m["campo"])
        return f"{nome}: {valor}"
    if m["tipo"] == "efeito_tirado":
        falta = int(pedidos.cfg().get("tirar_vira_regra", 2)) - int(pedidos.padroes()["efeitos_tirados"].get(m["valor"], 0))
        pedidos.aprender([{"efeito_tirado": m["valor"]}] * max(1, falta))
        return f"Efeito que não entra mais sozinho: {_nome_efeito(m['valor'])}"
    if m["tipo"] == "fontes":
        pedidos.aprender([{"fontes_padrao": m["valor"]}])
        return f"Fontes padrão da versão 1: {m['valor']}"
    if m["tipo"] == "hook" and m.get("valor") and cfg().get("hook_tipo", True):
        pedidos.aprender([{"campo": "hook_tipo", "valor": m["valor"]}])
        return f"Tipo de hook da versão 1: {m['valor']}"
    return None


def registrar(pasta: Path, final: dict | None = None) -> dict:
    """Na aprovação ou na exportação da final: anota as mudanças à mão DESTE vídeo (uma vez por vídeo: aprovar de
    novo só atualiza) e promove a padrão o que já se repetiu em `vira_padrao_em` vídeos.
    Devolve {"mudancas": [...], "novos_padroes": [frases]}."""
    pasta = Path(pasta)
    plano = ler_retrato(pasta)
    if plano is None:                              # projeto feito sem a edição automática: nada a comparar
        return {"mudancas": [], "novos_padroes": []}
    if final is None:
        final = yaml.safe_load((pasta / "projeto.yaml").read_text(encoding="utf-8")) or {}
    # hook sorteado pelo app (hook: auto) e gravado depois no projeto não é troca à mão
    with contextlib.suppress(OSError, ValueError, AttributeError, TypeError):
        sorteado = json.loads((pasta / "trabalho" / "hooks_sorteados.json").read_text(encoding="utf-8")).get("V1")
        v1_plano = _v1(plano)
        if sorteado and v1_plano and not v1_plano.get("hook_id") and _v1(final).get("hook_id") == sorteado:
            v1_plano["hook_id"] = sorteado
    # fontes: vale a escolha explícita da V1 (o rodízio guardado já foi refeito com ela na final)
    mudancas = comparar(plano, final)
    nome = pasta.name
    novos = []
    with _trava():
        d = _ler()
        d["projetos"][nome] = {"em": time.strftime("%Y-%m-%d %H:%M"), "mudancas": mudancas}
        n = _vira_padrao_em()
        for m in mudancas:
            usados = set((d["promovidos"].get(m["chave"]) or {}).get("projetos") or [])
            if nome in usados:
                continue                           # este vídeo já ensinou esta mudança
            vezes = [x for p, reg in sorted(d["projetos"].items(), key=lambda kv: kv[1].get("em", ""))
                     if p not in usados for x in reg.get("mudancas") or [] if x.get("chave") == m["chave"]]
            if len(vezes) < n or _ja_e_padrao(m):
                continue
            frase = _promover(m["chave"], vezes)
            if frase:
                quem = [p for p, reg in d["projetos"].items() if p not in usados
                        and any(x.get("chave") == m["chave"] for x in reg.get("mudancas") or [])]
                d["promovidos"][m["chave"]] = {"em": time.strftime("%Y-%m-%d %H:%M"), "padrao": frase,
                                               "projetos": sorted(usados | set(quem))}
                novos.append(frase)
        _gravar(d)
    return {"mudancas": mudancas, "novos_padroes": novos}


def do_projeto(nome: str) -> dict:
    """Deste vídeo: o que virou padrão por causa dele e o que ainda está aprendendo (falta repetir)."""
    d, n = _ler(), _vira_padrao_em()
    reg = d["projetos"].get(nome) or {}
    aprendidos, aprendendo = [], []
    for m in reg.get("mudancas") or []:
        prom = d["promovidos"].get(m["chave"]) or {}
        if nome in (prom.get("projetos") or []):
            aprendidos.append(prom.get("padrao") or m["texto"])
            continue
        vezes = sum(1 for p, r in d["projetos"].items() if p not in (prom.get("projetos") or [])
                    and any(x.get("chave") == m["chave"] for x in r.get("mudancas") or []))
        aprendendo.append({**m, "faltam": max(0, n - vezes)})
    return {"aprendidos": aprendidos, "aprendendo": aprendendo}


def observadas() -> list:
    """Mudanças à mão que ainda não viraram padrão (para a tela: "vi você fazer isso 1 vez")."""
    d, n, out = _ler(), _vira_padrao_em(), {}
    for p, reg in d["projetos"].items():
        usados_por = d["promovidos"]
        for m in reg.get("mudancas") or []:
            if p in set((usados_por.get(m["chave"]) or {}).get("projetos") or []):
                continue
            item = out.setdefault(m["chave"], {"chave": m["chave"], "texto": m["texto"], "videos": 0, "faltam": n})
            item["videos"] += 1
            item["faltam"] = max(0, n - item["videos"])
    return sorted(out.values(), key=lambda x: -x["videos"])


# ---------------------------------------------------------------- 4. a próxima edição automática já sai com eles

def aplicar(projeto: dict, antes: dict | None = None) -> list:
    """Na edição automática (depois do roteiro): tira os efeitos que ele já tirou `tirar_vira_regra` vezes e põe o
    tipo de hook aprendido na versão 1 que usa hook do banco. Os campos (legenda, ritmo, trilha) já entram por
    pedidos.aplicar_padroes. `antes`: o projeto como estava antes desta edição automática; o que já estava nele
    (efeito ou hook posto à mão) fica como está. Devolve frases do que foi feito."""
    from . import pedidos
    antes = antes or {}
    feitos = []
    fora = pedidos.efeitos_que_o_renato_tira()
    efs = list(projeto.get("efeitos") or [])
    ja_tinha = [(e.get("tipo"), e.get("inicio")) for e in _efeitos(antes)]
    tirados = [e for e in efs if isinstance(e, dict) and e.get("tipo") in fora
               and (e.get("tipo"), e.get("inicio")) not in ja_tinha]
    if tirados:
        projeto["efeitos"] = [e for e in efs if e not in tirados]
        feitos.append("sem " + ", ".join(sorted({_nome_efeito(e["tipo"]) for e in tirados})))
    tipo = pedidos.padroes()["campos"].get("hook_tipo")
    v1 = _v1(projeto)
    if tipo and cfg().get("hook_tipo", True) and v1 and v1.get("hook_id") \
            and v1.get("hook_id") != _v1(antes).get("hook_id"):
        with contextlib.suppress(Exception):
            from .hooks import por_id, sortear
            atual = por_id(v1["hook_id"]) or {}
            if atual.get("tipo") != tipo:
                usados = {v.get("hook_id") for v in projeto.get("versoes") or [] if isinstance(v, dict)}
                cand = [h for h in sortear(12, tema=projeto.get("titulo"), semente=11, excluir=usados)
                        if h.get("tipo") == tipo]
                if cand:
                    v1["hook_id"], v1["hook"] = cand[0]["id"], None
                    feitos.append(f"hook da versão 1 de {tipo} ({cand[0]['id']})")
    return feitos
