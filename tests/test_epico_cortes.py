"""Vídeo Épico: transição com whoosh só na troca de tomada, nunca no corte de muleta ou gaguejo no meio da frase."""
import json

from divine_studio import efeitos, ritmo


def _base(tmp_path, clipes):
    (tmp_path / "trabalho").mkdir()
    (tmp_path / "trabalho" / "base.json").write_text(json.dumps({"clipes": clipes}), encoding="utf-8")
    return {"_pasta": tmp_path}


def test_salto_de_cada_corte_vem_do_bruto(tmp_path):
    proj = _base(tmp_path, [
        {"arquivo": "a.mov", "inicio": 0.0, "duracao": 4.0, "velocidade": 1.0, "inicio_base": 0.0},
        {"arquivo": "a.mov", "inicio": 4.4, "duracao": 3.0, "velocidade": 1.0, "inicio_base": 4.0},   # tirou um "ahn"
        {"arquivo": "a.mov", "inicio": 12.0, "duracao": 3.0, "velocidade": 1.0, "inicio_base": 7.0},  # frase refeita
        {"arquivo": "b.mov", "inicio": 0.0, "duracao": 3.0, "velocidade": 1.0, "inicio_base": 10.0},  # outro bruto
    ])
    saltos = efeitos._cortes_com_salto(proj)
    assert [t for t, _ in saltos] == [4.0, 7.0, 10.0]
    assert abs(saltos[0][1] - 0.4) < 1e-6 and abs(saltos[1][1] - 4.6) < 1e-6 and saltos[2][1] == float("inf")


def test_epico_so_poe_transicao_na_troca_de_tomada():
    def transicoes(cortes):
        tipos = {"chicote", "zoom_blur", "flash", "giro", "glitch_rgb"}
        return sorted(round(e["inicio"] + float(e.get("duracao", 0.4)) / 2, 1)
                      for e in ritmo.planejar({"ritmo": "epico"}, {"nome": "V1"}, 30.0, cortes)
                      if e["tipo"] in tipos and abs(e["inicio"] + float(e.get("duracao", 0.4)) / 2
                                                    - round(e["inicio"] + float(e.get("duracao", 0.4)) / 2)) < 0.05)
    com_salto = [(8.0, 0.3), (14.0, 6.0), (21.0, float("inf"))]       # muleta, frase refeita, outro bruto
    marcas = transicoes(com_salto)
    assert 8.0 not in marcas                       # o corte da muleta ficou seco
    assert 14.0 in marcas and 21.0 in marcas
    # lista antiga (só instantes) continua valendo: cada corte conta como troca de tomada
    assert 8.0 in transicoes([8.0, 14.0, 21.0])
