"""Fluxo simples do projeto (fluxo.js / fluxo.css): arquivos ligados no painel e servidos, ação principal por estado."""
import re
import threading
import urllib.request
from pathlib import Path

import pytest

from divine_studio import painel

WEB = Path(painel.__file__).parent / "web"


@pytest.fixture
def servidor(tmp_path, monkeypatch):
    proj = tmp_path / "projetos"
    (proj / "2026-12-06_x" / "bruto").mkdir(parents=True)
    (proj / "2026-12-06_x" / "projeto.yaml").write_text("titulo: X\n", encoding="utf-8")
    monkeypatch.setattr(painel, "PROJETOS", proj)
    srv = painel.ThreadingHTTPServer(("127.0.0.1", 0), painel.Painel)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def test_index_liga_o_fluxo_depois_do_app_e_do_estudio():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    cabeca, corpo = html.split("</head>", 1)
    assert '<link rel="stylesheet" href="/fluxo.css">' in cabeca
    scripts = re.findall(r'<script src="/([\w.]+)"></script>', corpo)
    assert scripts.index("fluxo.js") > scripts.index("app.js")
    assert scripts.index("fluxo.js") > scripts.index("estudio.js")      # embrulha o abrir já embrulhado pelo Estúdio


def test_acao_principal_aparece_antes_da_ideia_e_nada_some_do_menu():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert html.index('id="proximo-passo"') < html.index('id="ip"')     # a ação do momento vem primeiro
    # o refazer do zero continua acessível: no topo (avançado) e no ⋯ Mais (simples)
    assert html.count('data-acao="auto"') == 2 and 'class="so-simples"' in html
    app = (WEB / "app.js").read_text(encoding="utf-8")
    for botao in ("pp-escolher", "pp-auto", "data-aprovar", "pp-postar", "pp-postei", "pp-baixar", "pp-legenda", "pp-agendar", "pp-outra"):
        assert botao in app, botao


def test_textos_do_fluxo_sem_travessao():
    for nome in ("fluxo.js", "fluxo.css"):
        texto = (WEB / nome).read_text(encoding="utf-8")
        assert "—" not in texto and "–" not in texto, nome


def test_painel_serve_os_arquivos_do_fluxo(servidor):
    for caminho, tipo in (("/fluxo.js", "javascript"), ("/fluxo.css", "text/css")):
        with urllib.request.urlopen(servidor + caminho, timeout=10) as r:
            assert r.status == 200 and tipo in r.headers["Content-Type"]
            assert len(r.read()) > 500
