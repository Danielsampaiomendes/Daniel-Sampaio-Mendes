"""Polimento do painel inteiro (Mac e iPhone): amostra de fonte de reserva quando a fonte falta neste computador,
zoom da linha do tempo numa linha só no celular e a aba "Aprovar e postar" do Estúdio com a altura do inspetor."""
import io
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image

from divine_studio import fonts, painel

WEB = Path(painel.__file__).parent / "web"


@pytest.fixture()
def servidor():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), painel.Painel)
    fio = threading.Thread(target=srv.serve_forever, daemon=True)
    fio.start()
    try:
        yield f"http://127.0.0.1:{srv.server_port}"
    finally:
        srv.shutdown()
        srv.server_close()


def _pegar(url):
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def _sem_fontes(monkeypatch, tmp_path):
    vazia = tmp_path / "sem_fontes"
    vazia.mkdir()
    monkeypatch.setattr(fonts, "pasta_fontes", lambda: vazia)
    fonts.fonte.cache_clear()                    # nada de fonte guardada de outro teste
    monkeypatch.setattr(painel, "_CACHE_IMG", {})


def test_fonte_png_de_reserva_quando_a_fonte_falta(servidor, monkeypatch, tmp_path):
    _sem_fontes(monkeypatch, tmp_path)
    try:
        cod, cab, corpo = _pegar(servidor + "/fonte.png?c=A&t=Sua%20frase%20/%20em%20*destaque.*")
    finally:
        fonts.fonte.cache_clear()
    assert cod == 200
    assert cab["Content-Type"] == "image/png"
    assert "no-store" in cab["Cache-Control"]      # quando a fonte chegar, a amostra certa aparece sem reiniciar
    im = Image.open(io.BytesIO(corpo))
    assert im.size == (480, 230)
    menor, maior = im.convert("L").getextrema()
    assert maior - menor > 60                        # tem texto desenhado, não é um quadro liso


@pytest.mark.parametrize("consulta", ["?c=NAO_EXISTE", "", "?c=" + "Z" * 300])
def test_fonte_png_combinacao_que_nao_existe_nao_da_erro(servidor, consulta):
    cod, cab, corpo = _pegar(servidor + "/fonte.png" + consulta)
    assert cod == 200 and corpo[:8] == b"\x89PNG\r\n\x1a\n"


def test_reserva_desenha_frase_longa_sem_quebrar():
    corpo = painel.amostra_fonte_reserva("Q5", "Uma frase bem comprida para a amostra / com *destaque* dourado " * 2)
    assert Image.open(io.BytesIO(corpo)).size == (480, 230)


def test_fonte_png_com_fonte_instalada_segue_em_cache(servidor):
    if not any(fonts.pasta_fontes().glob("*.ttf")):
        pytest.skip("fontes da biblioteca não estão nesta máquina")
    cod, cab, corpo = _pegar(servidor + "/fonte.png?c=A")
    assert cod == 200 and "max-age" in cab["Cache-Control"]


def test_zoom_da_linha_do_tempo_numa_linha_so_no_iphone():
    css = (WEB / "timeline.css").read_text(encoding="utf-8")
    celular = css[css.index("@media (max-width: 600px)"):]
    assert "flex-wrap: nowrap" in celular
    assert "grid-column: 1 / -1" in celular              # a linha inteira embaixo do tempo e do play
    assert "#tl-atalhos { display: none; }" in celular   # sem teclado no celular, sem o botão de atalhos
    assert "flex-shrink: 0" in css                       # os botões nunca encolhem; só a régua de zoom


def test_aprovar_e_postar_usa_a_altura_do_inspetor_no_estudio():
    css = (WEB / "fluxo.css").read_text(encoding="utf-8")
    assert '.es-pane[data-pane="fluxo"]:not([hidden]) [data-aprovar]) > #ip' in css   # ideia some só com versões a aprovar
    assert '"fonte prog insp"' in css                    # até 1560 px o inspetor ocupa também o lugar dos scopes
    js = (WEB / "estudio.js").read_text(encoding="utf-8")
    assert 'data-pane="fluxo"' in js and "p.hidden = p.dataset.pane !== nome" in js
