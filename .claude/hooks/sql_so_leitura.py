#!/usr/bin/env python3
"""Libera sem perguntar as consultas SQL do Divine App que comprovadamente só leem.

O Renato autorizou em 30/12/2026 a leitura sem pedir ok; a ferramenta está em permissions.allow.
Por isso este filtro é obrigatório: tudo que não passar em TODAS as checagens volta "ask" e pede ok.
Se o filtro quebrar, o settings.json bloqueia a chamada (exit 2). Não remover um sem o outro.
"""
import json
import re
import sys

PROJETO = "nhtgmjnhaiilvalvacwt"
# Funções conhecidas sem efeito colateral. Função fora da lista (inclusive as do schema app) pede ok.
FUNCOES = set("""
count sum avg min max round floor ceil abs coalesce nullif greatest least now date date_trunc
date_part extract age make_date to_char to_date to_timestamp to_number left right length lower upper trim
btrim ltrim rtrim replace split_part substring substr position concat concat_ws initcap
regexp_replace regexp_matches regexp_match string_agg array_agg array_length unnest
cardinality json_agg jsonb_agg json_build_object jsonb_build_object json_object_agg jsonb_object_agg
row_to_json to_json to_jsonb jsonb_array_elements jsonb_array_elements_text json_array_elements
jsonb_array_length jsonb_typeof jsonb_each jsonb_each_text jsonb_object_keys
row_number rank dense_rank lag lead first_value last_value ntile percentile_cont percentile_disc mode
bool_or bool_and stddev corr generate_series
""".split())
# Palavras que podem vir antes de parêntese sem ser função.
PALAVRAS = set("""
select from where and or not in exists any all some as on using over filter within group by values with
union intersect except case when then else having join lateral partition order distinct between like ilike
is limit offset interval numeric varchar char decimal timestamp time recursive materialized
""".split())
PROIBIDAS = re.compile(
    r"\b(insert|update|delete|merge|truncate|drop|alter|create|grant|revoke|copy|call|do|execute|prepare|"
    r"into|set|reset|lock|vacuum|analyze|refresh|reindex|cluster|comment|notify|listen|begin|commit|"
    r"rollback|security|explain|import|for)\b"
)
# Lugares com segredo ou fora do app continuam pedindo ok.
SENSIVEL = re.compile(r"\b(integration_secrets|clinic_access_codes|patient_access_codes|consent_signing_otp|"
                      r"push_subscriptions|vault|auth|storage|cron|net|pg_\w+)\b")


def so_leitura(sql):
    if "\\" in sql or "$$" in sql or "--" in sql or "/*" in sql or '"' in sql:
        return False
    s = re.sub(r"'(?:[^']|'')*'", " '' ", sql).lower()
    if s.count("'") % 2 or "$" in s:
        return False
    s = s.strip().rstrip(";").strip()
    if ";" in s or not re.match(r"(select|with)\b", s):
        return False
    if PROIBIDAS.search(s) or SENSIVEL.search(s):
        return False
    # CTE com lista de colunas, tipo com precisão etc. também caem aqui: na dúvida, pergunta.
    for nome in re.findall(r"([\w.]+)\s*\(", s):
        if nome not in FUNCOES and nome not in PALAVRAS:
            return False
    return True


def main():
    try:
        entrada = json.load(sys.stdin).get("tool_input", {})
        ok = entrada.get("project_id") == PROJETO and so_leitura(entrada.get("query", ""))
    except Exception:
        ok = False
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow" if ok else "ask",
        "permissionDecisionReason": "Consulta só de leitura no Divine App" if ok
        else "Não é leitura comprovada do Divine App: precisa de ok",
    }}))


if __name__ == "__main__":
    main()
