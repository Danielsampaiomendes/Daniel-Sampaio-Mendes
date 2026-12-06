"""Design do painel: fontes da marca servidas com segurança e tokens Liquid Glass no estilo.css."""
import re
from pathlib import Path

from divine_studio import painel

WEB = Path(painel.__file__).parent / "web"


def _pasta_falsa(tmp_path, monkeypatch, arquivos):
    for nome in arquivos:
        (tmp_path / nome).write_bytes(b"\x00\x01\x00\x00fonte")
    import divine_studio.fonts as fonts
    monkeypatch.setattr(fonts, "pasta_fontes", lambda: tmp_path)


def test_css_fontes_so_com_arquivos_que_existem(tmp_path, monkeypatch):
    _pasta_falsa(tmp_path, monkeypatch, ["Poppins-Light.ttf", "Lora-Italic[wght].ttf"])
    css = painel.css_fontes_app()
    assert 'font-family: "Poppins"' in css and "/fonte-app/Poppins-Light.ttf" in css
    assert "font-weight: 300 400" in css            # sem a Regular, a Light cobre o texto comum
    assert "/fonte-app/Lora-Italic%5Bwght%5D.ttf" in css and "font-style: italic" in css
    assert "Poppins-Bold" not in css                 # não existe: nada de 404 no console


def test_css_fontes_vazio_sem_pasta(tmp_path, monkeypatch):
    import divine_studio.fonts as fonts
    monkeypatch.setattr(fonts, "pasta_fontes", lambda: tmp_path / "nao_existe")
    assert "@font-face" not in painel.css_fontes_app()


def test_arquivo_fonte_so_ttf_otf_da_pasta(tmp_path, monkeypatch):
    _pasta_falsa(tmp_path, monkeypatch, ["Poppins-Light.ttf", "segredo.txt"])
    (tmp_path.parent / "fora.ttf").write_bytes(b"x")
    assert painel.arquivo_fonte_app("Poppins-Light.ttf") == (tmp_path / "Poppins-Light.ttf").resolve()
    assert painel.arquivo_fonte_app("Poppins-Light%2Ettf") is not None      # nome com escape de URL
    for ruim in ("segredo.txt", "../fora.ttf", "..%2Ffora.ttf", "%2E%2E%2Ffora.ttf", "sub/x.ttf", "nao_tem.ttf", ""):
        assert painel.arquivo_fonte_app(ruim) is None, ruim


def test_tokens_e_variaveis_antigas_no_root():
    css = (WEB / "estilo.css").read_text(encoding="utf-8")
    raiz = css[css.index(":root"):css.index("}", css.index(":root"))]
    for var in ("--fundo", "--painel", "--painel2", "--linha", "--dourado", "--dourado2", "--texto", "--branco",
                "--apagado", "--erro", "--ok", "--ouro-liquido", "--vidro", "--e4", "--r-g", "--sombra-2",
                "--t-base", "--rapido", "--toque"):
        assert re.search(rf"{var}\s*:", raiz), var
    assert "prefers-reduced-motion" in css and "safe-area-inset-bottom" in css and ":focus-visible" in css
    assert css.count("{") == css.count("}")


def test_head_liga_fontes_e_viewport_cobre_o_notch():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    cabeca = html[:html.index("</head>")]
    assert "viewport-fit=cover" in cabeca
    assert cabeca.index('href="/fontes.css"') < cabeca.index('href="/estilo.css"')
