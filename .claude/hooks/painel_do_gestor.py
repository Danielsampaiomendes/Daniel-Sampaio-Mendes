#!/usr/bin/env python3
"""Libera sem perguntar a escrita no painel Dia do Dr. Daniel / Gestor IA, sem exclusão.

Qualquer outro artefato (por exemplo, a galeria de aprovação) continua pedindo ok.
"""
import json
import sys

PAINEL = "b2c821e0-0255-4773-9dcb-90d3b3412a7b"
COLECOES = {"itens", "agenda", "habitos", "perfil", "gestor", "licoes"}

try:
    e = json.load(sys.stdin).get("tool_input", {})
    ops = e.get("ops")
    ok = (e.get("slug") == PAINEL and isinstance(ops, list) and bool(ops) and all(
        o.get("op") in ("set", "merge", "update") and o.get("path", "").split("/")[0] in COLECOES for o in ops))
except Exception:
    ok = False
if ok:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                              "permissionDecisionReason": "Escrita no painel do Gestor IA"}}))
