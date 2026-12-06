"""↩ Devolver: o que o corte automático tirou com fala, e um toque para trazer de volta (como no CapCut).

O corte (corte.py) grava trabalho/cortes.json com os trechos tirados (tomadas repetidas e gaguejos longos).
O painel mostra a lista (GET /api/cortes/tirados?p=) e, no toque em ↩ Devolver (POST /api/cortes/devolver),
a frase exata entra em `manter_trechos` do projeto.yaml, por guardar.gravar_projeto, sem repetir frase já guardada.
O trecho volta na próxima prévia. O que entra na lista: config/edicao.yaml > corte > devolver.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from . import guardar
from .corte import normalizar

LIMITE_FRASE = 400          # caracteres: uma frase falada, nunca um texto colado por engano


def _chave(frase) -> str:
    """A mesma frase com maiúscula, acento ou vírgula diferente conta como a mesma."""
    return " ".join(n for n in (normalizar(w) for w in str(frase).split()) if n)


def _manter(d: dict) -> list:
    m = d.get("manter_trechos") or []
    return [str(m)] if isinstance(m, str) else [str(x) for x in m]


def _corte_ligado(d: dict) -> bool:
    return bool(d.get("corte_limpo")) or any(isinstance(c, dict) and c.get("corte_limpo")
                                             for c in d.get("clipes") or [])


def trechos_tirados(pasta: Path) -> dict:
    """{"trechos": [{texto, motivo, inicio, fim, arquivo, devolvido}], "n": N} do último corte do projeto."""
    pasta = Path(pasta)
    d = yaml.safe_load((pasta / "projeto.yaml").read_text(encoding="utf-8")) or {}
    try:
        lista = json.loads((pasta / "trabalho" / "cortes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        lista = []
    if not isinstance(lista, list) or not _corte_ligado(d):
        lista = []                     # corte desligado depois: a lista antiga não vale mais
    guardadas = {_chave(f) for f in _manter(d)}
    itens = []
    for t in lista:
        if not isinstance(t, dict) or not _chave(t.get("texto") or ""):
            continue
        itens.append({"texto": str(t["texto"]), "motivo": str(t.get("motivo") or ""),
                      "inicio": t.get("inicio"), "fim": t.get("fim"), "arquivo": str(t.get("arquivo") or ""),
                      "devolvido": _chave(t["texto"]) in guardadas})
    return {"trechos": itens, "n": len(itens)}


def _com_lista(texto: str, d: dict, campo: str, lista: list) -> str:
    """Troca só esse campo (lista numa linha, em JSON, que também é YAML) e deixa o resto como estava, comentários
    inclusive. Se o resultado não for o esperado, grava o projeto inteiro de novo (nunca um YAML quebrado)."""
    linhas = texto.splitlines(keepends=True)
    nova = f"{campo}: {json.dumps(lista, ensure_ascii=False)}\n"
    i = next((k for k, linha in enumerate(linhas) if re.match(rf"{campo}\s*:", linha)), None)
    if i is None:
        if linhas and not linhas[-1].endswith("\n"):
            linhas[-1] += "\n"
        linhas.append(nova)
    else:
        j = i + 1
        while j < len(linhas) and (linhas[j][:1] in (" ", "\t", "-") or not linhas[j].strip()):
            j += 1                     # lista em bloco ("  - frase") também sai inteira
        while j > i + 1 and not linhas[j - 1].strip():
            j -= 1                     # a linha em branco antes do próximo campo fica
        linhas[i:j] = [nova]
    novo = "".join(linhas)
    esperado = {**d, campo: lista}
    try:
        certo = yaml.safe_load(novo) == esperado
    except yaml.YAMLError:
        certo = False
    if not certo:
        novo = yaml.safe_dump(esperado, allow_unicode=True, sort_keys=False, width=1000, default_flow_style=None)
    return novo


def devolver_trecho(pasta: Path, texto: str) -> dict:
    """Acrescenta a frase exata a `manter_trechos` (uma vez só). Volta na próxima prévia."""
    pasta = Path(pasta)
    frase = " ".join(str(texto or "").split())
    if not _chave(frase):
        raise ValueError("frase vazia: escolha um trecho da lista")
    if len(frase) > LIMITE_FRASE:
        raise ValueError("frase longa demais: escolha um trecho da lista")
    with guardar.trava(pasta):         # ler, mudar e gravar de uma vez: Mac e iPhone não se atropelam
        bruto = (pasta / "projeto.yaml").read_text(encoding="utf-8")
        d = yaml.safe_load(bruto) or {}
        atual = _manter(d)
        if _chave(frase) in {_chave(f) for f in atual}:
            return {"ok": True, "ja_estava": True, "manter_trechos": atual}
        nova = atual + [frase]
        guardar.gravar_projeto(pasta, _com_lista(bruto, d, "manter_trechos", nova))
    return {"ok": True, "ja_estava": False, "manter_trechos": nova}
