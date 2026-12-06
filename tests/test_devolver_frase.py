"""↩ Devolver: a lista do que o corte tirou com fala, a frase guardada uma vez só e o trecho de volta no corte refeito."""
import json
import shutil
import subprocess

import pytest
import yaml

from divine_studio import corte, devolver

# "ahn O laser de CO2 ele | O laser de CO2 trabalha por dentro. | Eu eu acho lindo."
FALA = [
    {"texto": "ahn", "inicio": 0.30, "fim": 0.60},
    {"texto": "O", "inicio": 0.80, "fim": 0.90}, {"texto": "laser", "inicio": 0.92, "fim": 1.30},
    {"texto": "de", "inicio": 1.32, "fim": 1.40}, {"texto": "CO2", "inicio": 1.42, "fim": 1.80},
    {"texto": "ele", "inicio": 1.82, "fim": 2.00},
    {"texto": "O", "inicio": 2.60, "fim": 2.70}, {"texto": "laser", "inicio": 2.72, "fim": 3.10},
    {"texto": "de", "inicio": 3.12, "fim": 3.20}, {"texto": "CO2", "inicio": 3.22, "fim": 3.60},
    {"texto": "trabalha", "inicio": 3.62, "fim": 4.00}, {"texto": "por", "inicio": 4.02, "fim": 4.15},
    {"texto": "dentro.", "inicio": 4.17, "fim": 4.60},
    {"texto": "Eu", "inicio": 6.00, "fim": 6.10}, {"texto": "eu", "inicio": 6.15, "fim": 6.25},
    {"texto": "acho", "inicio": 6.27, "fim": 6.50}, {"texto": "lindo.", "inicio": 6.52, "fim": 7.00},
]
TOMADA = "O laser de CO2 ele"


def test_lista_sai_com_o_texto_certo_e_sem_muleta_nem_gaguejo_solto():
    fora = corte.marcar_remocoes(FALA)
    lista = corte.trechos_com_fala(FALA, fora, 0, 8, "bruto/fala.mp4")
    assert [(t["texto"], t["motivo"]) for t in lista] == [(TOMADA, "tomada repetida")]
    assert lista[0]["inicio"] == 0.8 and lista[0]["fim"] == 2.0 and lista[0]["arquivo"] == "bruto/fala.mp4"
    # a frase da lista, em manter_trechos, devolve exatamente essas palavras (e só elas)
    de_volta = corte.marcar_remocoes(FALA, manter_trechos=[lista[0]["texto"]])
    assert set(fora) - set(de_volta) == {1, 2, 3, 4, 5}
    assert corte.trechos_com_fala(FALA, de_volta, 0, 8) == []


def test_frase_tirada_por_voce_nao_aparece_para_devolver():
    fora = corte.marcar_remocoes(FALA, remover_trechos=["acho lindo"])
    assert all("acho" not in t["texto"] for t in corte.trechos_com_fala(FALA, fora, 0, 8))


def _projeto(pasta, extra=""):
    (pasta / "projeto.yaml").write_text(
        "# Projeto de teste (comentário que tem de ficar)\ntitulo: Teste devolver\ncorte_limpo: true\n"
        "clipes:\n  - arquivo: bruto/fala.mp4\n" + extra, encoding="utf-8")


def test_devolver_guarda_a_frase_uma_vez_so_e_preserva_o_resto(tmp_path):
    _projeto(tmp_path, "manter_trechos:\n  - Frase antiga boa\nlegendas: true  # fica\n")
    r1 = devolver.devolver_trecho(tmp_path, TOMADA)
    r2 = devolver.devolver_trecho(tmp_path, "o laser de co2, ele")       # a mesma frase escrita diferente
    assert r1["ja_estava"] is False and r2["ja_estava"] is True
    texto = (tmp_path / "projeto.yaml").read_text(encoding="utf-8")
    d = yaml.safe_load(texto)
    assert d["manter_trechos"] == ["Frase antiga boa", TOMADA]
    assert d["legendas"] is True and d["clipes"] == [{"arquivo": "bruto/fala.mp4"}]
    assert "comentário que tem de ficar" in texto and "# fica" in texto
    assert (tmp_path / "trabalho" / "historico").is_dir()            # gravado por guardar.gravar_projeto
    with pytest.raises(ValueError):
        devolver.devolver_trecho(tmp_path, "  ")


def test_devolver_sem_campo_ainda_acrescenta(tmp_path):
    _projeto(tmp_path)
    devolver.devolver_trecho(tmp_path, TOMADA)
    assert yaml.safe_load((tmp_path / "projeto.yaml").read_text(encoding="utf-8"))["manter_trechos"] == [TOMADA]


def test_lista_do_painel_marca_o_que_ja_vai_voltar_e_some_com_corte_desligado(tmp_path):
    _projeto(tmp_path)
    (tmp_path / "trabalho").mkdir()
    (tmp_path / "trabalho" / "cortes.json").write_text(json.dumps(
        [{"texto": TOMADA, "motivo": "tomada repetida", "inicio": 0.8, "fim": 2.0, "arquivo": "bruto/fala.mp4"}]))
    r = devolver.trechos_tirados(tmp_path)
    assert r["n"] == 1 and r["trechos"][0]["devolvido"] is False
    devolver.devolver_trecho(tmp_path, TOMADA)
    assert devolver.trechos_tirados(tmp_path)["trechos"][0]["devolvido"] is True
    (tmp_path / "projeto.yaml").write_text("titulo: Sem corte\nclipes:\n  - arquivo: bruto/fala.mp4\n", encoding="utf-8")
    assert devolver.trechos_tirados(tmp_path)["n"] == 0


def test_painel_tem_as_rotas_do_cartao():
    from pathlib import Path
    fonte = (Path(corte.__file__).parent / "painel.py").read_text(encoding="utf-8")
    js = (Path(corte.__file__).parent / "web" / "devolver.js").read_text(encoding="utf-8")
    html = (Path(corte.__file__).parent / "web" / "index.html").read_text(encoding="utf-8")
    for rota in ("/api/cortes/tirados", "/api/cortes/devolver"):
        assert f'"{rota}"' in fonte and rota in js
    assert '<script src="/devolver.js"></script>' in html and 'href="/devolver.css"' in html
    assert "\u2014" not in js and "\u2013" not in js           # sem travessão nem meia-risca no texto de tela


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="precisa do ffmpeg")
def test_corte_grava_a_lista_e_o_corte_refeito_mantem_o_trecho(tmp_path, monkeypatch):
    bruto = tmp_path / "bruto"
    bruto.mkdir()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=180x320:r=30:d=8",
                    "-f", "lavfi", "-i", "sine=f=220:d=8", "-shortest", "-pix_fmt", "yuv420p",
                    str(bruto / "fala.mp4")], check=True)
    fala = tmp_path / "fala.json"
    fala.write_text(json.dumps(FALA), encoding="utf-8")
    monkeypatch.setenv("DIVINE_TRANSCRICAO_TESTE", str(fala))
    from divine_studio.transcricao import transcrever
    _projeto(tmp_path)

    def transcrever_fn(arq):
        return transcrever(arq, tmp_path / "trabalho" / "transcricoes")

    projeto = {"_pasta": tmp_path, "titulo": "Teste devolver", "corte_limpo": True,
               "clipes": [{"arquivo": "bruto/fala.mp4"}]}
    clipes, md = corte.expandir_clipes(projeto, transcrever_fn)
    lista = json.loads((tmp_path / "trabalho" / "cortes.json").read_text(encoding="utf-8"))
    assert [t["texto"] for t in lista] == [TOMADA] and lista[0]["motivo"] == "tomada repetida"
    assert "take repetido" in md                                        # o relatório de sempre continua igual
    segs = [(c["inicio"], c["fim"]) for c in clipes]
    assert not any(a < 1.30 < b for a, b in segs)                       # "laser" da 1ª tomada saiu

    devolver.devolver_trecho(tmp_path, lista[0]["texto"])
    projeto["manter_trechos"] = yaml.safe_load((tmp_path / "projeto.yaml").read_text(encoding="utf-8"))["manter_trechos"]
    clipes2, _ = corte.expandir_clipes(projeto, transcrever_fn)
    segs2 = [(c["inicio"], c["fim"]) for c in clipes2]
    for w in FALA[1:6]:                                                  # a tomada devolvida volta inteira
        assert any(a <= w["inicio"] and w["fim"] <= b for a, b in segs2), w
    assert json.loads((tmp_path / "trabalho" / "cortes.json").read_text(encoding="utf-8")) == []
