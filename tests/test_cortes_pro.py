"""Corte automático profissional: pausas com respiro, muletas, gaguejos, tomada repetida, hook sem respiro e relatório."""
import json
import shutil
import subprocess

import pytest

from divine_studio import corte
from divine_studio.config import load


def _pal(frase, inicio=0.0, passo=0.3, dur=0.25):
    return [{"texto": w, "inicio": round(inicio + k * passo, 3), "fim": round(inicio + k * passo + dur, 3)}
            for k, w in enumerate(frase.split())]


def _saiu(pal, fora):
    return [pal[i]["texto"] for i in sorted(fora)]


def _nenhuma_palavra_cortada_no_meio(pal, fora, segs):
    """Toda palavra que fica cabe inteira num trecho; nenhuma que saiu vaza dentro de um trecho."""
    for i, w in enumerate(pal):
        if i in fora:
            assert not any(a < w["fim"] - 0.001 and w["inicio"] + 0.001 < b for a, b in segs), w
        else:
            assert any(a <= w["inicio"] and w["fim"] <= b for a, b in segs), w


# ---------------------------------------------------------------- regras no YAML

def test_regras_do_corte_pro_estao_no_yaml():
    c = load("edicao")["corte"]
    assert c["respiro_antes_s"] > 0 and c["respiro_depois_s"] > 0
    assert c["gancho"]["janela_s"] == 3.0 and c["muletas_padroes"]
    cfg = corte._cfg()                     # as de preferencias.yaml continuam valendo junto
    assert "muletas" in cfg and "respiro_antes_s" in cfg


# ---------------------------------------------------------------- pausas com respiro

def test_pausa_longa_fica_com_respiro_dos_dois_lados():
    cfg = corte._cfg()
    pal = _pal("Primeira frase.") + _pal("Segunda frase.", inicio=4.0)
    segs = corte.segmentos(pal, {}, 0, 10)
    assert len(segs) == 2
    assert segs[0][1] - pal[1]["fim"] == pytest.approx(cfg["respiro_depois_s"], abs=0.01)
    assert pal[2]["inicio"] - segs[1][0] == pytest.approx(cfg["respiro_antes_s"], abs=0.01)
    _nenhuma_palavra_cortada_no_meio(pal, {}, segs)


def test_respiro_nao_come_a_palavra_que_saiu_nem_a_que_fica():
    # "ahn" colado no fim da frase: o respiro para antes dele, e a palavra seguinte entra inteira
    pal = [{"texto": "Pele", "inicio": 0.0, "fim": 0.3}, {"texto": "firme.", "inicio": 0.32, "fim": 0.7},
           {"texto": "ahn", "inicio": 0.75, "fim": 1.1}, {"texto": "O", "inicio": 2.6, "fim": 2.7},
           {"texto": "laser", "inicio": 2.72, "fim": 3.1}]
    fora = corte.marcar_remocoes(pal)
    assert _saiu(pal, fora) == ["ahn"]
    segs = corte.segmentos(pal, fora, 0, 5)
    assert len(segs) == 2 and segs[0][1] <= 0.75 - 0.02 + 1e-6
    _nenhuma_palavra_cortada_no_meio(pal, fora, segs)


def test_pausa_curta_dentro_da_frase_fica():
    assert len(corte.segmentos(_pal("uma frase sem pausa longa", passo=0.5), {}, 0, 10)) == 1


# ---------------------------------------------------------------- muletas e gaguejos

def test_muletas_esticadas_saem_e_palavras_de_verdade_ficam():
    pal = _pal("ééé O laser hummm é um tratamento ahnn e ãã cuida uhum da pele")
    assert _saiu(pal, corte.marcar_remocoes(pal)) == ["ééé", "hummm", "ahnn", "ãã"]


def test_gaguejo_sai_e_repeticao_de_enfase_fica():
    pal = _pal("eu eu acho que o o laser é muito muito bom já já")
    fora = corte.marcar_remocoes(pal)
    assert [(pal[i]["texto"], m) for i, m in sorted(fora.items())] == [("eu", "gaguejo"), ("o", "gaguejo")]
    assert sorted(fora) == [0, 4]                      # fica sempre a última das repetidas


def test_palavra_largada_no_meio_sai():
    pal = _pal("estimula o co- colágeno da pele")
    assert _saiu(pal, corte.marcar_remocoes(pal)) == ["co-"]


def test_fim_de_frase_nao_e_gaguejo():
    pal = _pal("O resultado é. É natural")
    assert not corte.marcar_remocoes(pal)


def test_gaguejo_com_pausa_longa_nao_e_gaguejo():
    pal = _pal("e o laser") + _pal("laser também", inicio=3.0)
    assert not corte.marcar_remocoes(pal)


# ---------------------------------------------------------------- tomada repetida

def test_tomada_repetida_fica_a_ultima():
    pal = _pal("O laser de CO2 ele O laser de CO2 trabalha por dentro.")
    fora = corte.marcar_remocoes(pal)
    assert _saiu(pal, fora) == ["O", "laser", "de", "CO2", "ele"]
    assert set(fora.values()) == {"take repetido"}


def test_tomada_nova_largada_no_meio_fica_a_anterior_que_estava_boa():
    pal = _pal("O laser de CO2 trabalha por dentro da pele") + _pal("O laser de", inicio=3.5) + \
        _pal("Agende sua avaliação.", inicio=6.0)
    fora = corte.marcar_remocoes(pal)
    assert _saiu(pal, fora) == ["O", "laser", "de"] and min(fora) == 9


def test_frase_dita_de_novo_com_outras_palavras_fica_a_ultima():
    pal = _pal("O laser elimina gordura.") + _pal("O laser de CO2 elimina a gordura localizada.", inicio=2.0)
    fora = corte.marcar_remocoes(pal)
    assert sorted(fora) == [0, 1, 2, 3]


def test_frases_parecidas_de_verdade_nao_sao_tomada_repetida():
    # estrutura paralela (recurso de fala) e o mesmo assunto em frases diferentes ficam
    pal = _pal("O laser estimula colágeno. O laser estimula elastina.")
    assert not corte.marcar_remocoes(pal)
    pal = _pal("O laser de CO2 renova a pele por dentro com segurança. Depois de cada sessão a pele fica "
               "sensível alguns dias. O laser de CO2 também ajuda nas cicatrizes.")
    assert not corte.marcar_remocoes(pal)


def test_manter_trechos_devolve_o_que_o_automatico_tirou():
    pal = _pal("eu eu acho lindo")
    assert corte.marcar_remocoes(pal)
    assert not corte.marcar_remocoes(pal, manter_trechos=["eu eu acho"])


# ---------------------------------------------------------------- os 3 primeiros segundos

def test_hook_entra_direto_sem_respiro():
    g = corte._cfg()["gancho"]
    pal = _pal("Você sabia disso", inicio=1.5) + _pal("Pouca gente sabe.", inicio=2.85)   # pausa de 0,6 s
    sem = corte.segmentos(pal, {}, 0, 6)
    com = corte.segmentos(pal, {}, 0, 6, gancho=True)
    assert len(sem) == 1                             # fora do começo, 0,6 s é pausa natural
    assert com[0][0] == pytest.approx(1.5 - g["respiro_inicio_s"], abs=0.005)
    assert len(com) == 2 and sum(b - a for a, b in com) < sum(b - a for a, b in sem) - 0.3
    _nenhuma_palavra_cortada_no_meio(pal, {}, com)


def test_depois_dos_3_segundos_volta_o_respiro_normal():
    pal = _pal("um dois tres quatro cinco seis sete oito nove dez onze doze") + \
        _pal("treze catorze", inicio=4.2)            # pausa de 0,85 s depois dos 3 s: fica
    assert len(corte.segmentos(pal, {}, 0, 6, gancho=True)) == 1


# ---------------------------------------------------------------- ponta a ponta com vídeo sintético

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


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="precisa do ffmpeg")
def test_ponta_a_ponta_duracao_final_e_relatorio(tmp_path, monkeypatch):
    from divine_studio import ingest
    bruto = tmp_path / "bruto"
    bruto.mkdir()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=180x320:r=30:d=8",
                    "-f", "lavfi", "-i", "sine=f=220:d=8", "-shortest", "-pix_fmt", "yuv420p",
                    str(bruto / "fala.mp4")], check=True)
    fala = tmp_path / "fala.json"
    fala.write_text(json.dumps(FALA), encoding="utf-8")
    monkeypatch.setenv("DIVINE_TRANSCRICAO_TESTE", str(fala))
    from divine_studio.transcricao import transcrever
    projeto = {"_pasta": tmp_path, "titulo": "Teste corte", "corte_limpo": True,
               "clipes": [{"arquivo": "bruto/fala.mp4"}]}
    clipes, md = corte.expandir_clipes(projeto, lambda arq: transcrever(arq, tmp_path / "trabalho" / "transcricoes"))
    segs = [(c["inicio"], c["fim"]) for c in clipes]
    fora = corte.marcar_remocoes(FALA)
    assert _saiu(FALA, fora) == ["ahn", "O", "laser", "de", "CO2", "ele", "Eu"]
    _nenhuma_palavra_cortada_no_meio(FALA, fora, segs)
    assert segs[0][0] == pytest.approx(2.60 - corte._cfg()["gancho"]["respiro_inicio_s"], abs=0.005)
    assert [bool(c.get("_corte_seco")) for c in clipes] == [False] + [True] * (len(clipes) - 1)
    esperado = sum(b - a for a, b in segs)
    assert 2.8 < esperado < 4.0                       # 8 s de bruto viram ~3,3 s de fala limpa

    # relatório curto para conferir
    assert md.startswith("## Resumo")
    for trecho in ("Hook: a primeira palavra entra em 0.05s", "Muletas", "Gaguejos", "Tomadas repetidas",
                   "manter_trechos"):
        assert trecho in md, trecho

    # render real da base: a duração final bate com a soma dos trechos
    meta = ingest.construir_base({**projeto, "clipes": clipes, "dissolve": 0}, 180, 320, tmp_path / "base.mov",
                                 forcar_hq=False)
    assert float(meta["duracao"]) == pytest.approx(esperado, abs=0.12)
    dur_arquivo = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                        "csv=p=0", str(tmp_path / "base.mov")], capture_output=True, text=True,
                                       check=True).stdout.strip())
    assert dur_arquivo == pytest.approx(esperado, abs=0.15)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="precisa do ffmpeg")
def test_hook_nao_come_o_comeco_da_palavra_marcada_tarde(tmp_path):
    """A voz começa em 1,0 s, mas a transcrição marcou a 1ª palavra em 1,12 s: o corte segue o som."""
    (tmp_path / "bruto").mkdir()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=64x64:d=4", "-f", "lavfi",
                    "-i", "sine=f=300:d=4", "-af", "volume=enable='lt(t,1.0)':volume=0", "-shortest",
                    str(tmp_path / "bruto" / "oi.mp4")], check=True)
    fala = [{"texto": "Olá", "inicio": 1.12, "fim": 1.5}, {"texto": "gente.", "inicio": 1.55, "fim": 2.0}]
    clipes, md = corte.expandir_clipes({"_pasta": tmp_path, "corte_limpo": True,
                                        "clipes": [{"arquivo": "bruto/oi.mp4"}]}, lambda arq: fala)
    resp = corte._cfg()["gancho"]["respiro_inicio_s"]
    assert clipes[0]["inicio"] == pytest.approx(1.0 - resp, abs=0.02)
    assert corte.inicio_pelo_som(tmp_path / "bruto" / "oi.mp4", 2.5) is None      # voz contínua: não mexe


def test_gaguejo_de_duas_palavras_sai():
    pal = _pal("o laser o laser de CO2 trabalha por dentro")
    fora = corte.marcar_remocoes(pal)
    assert sorted(fora) == [0, 1] and set(fora.values()) == {"gaguejo"}


def test_pausa_no_meio_da_tomada_nova_nao_a_faz_parecer_largada():
    pal = _pal("O laser de CO2 ele") + _pal("O laser", inicio=2.0) + \
        _pal("de CO2 trabalha por dentro.", inicio=3.4)            # pausa de 0,85 s no meio da tomada nova
    fora = corte.marcar_remocoes(pal)
    assert sorted(fora) == [0, 1, 2, 3, 4]


def test_hook_de_uma_palavra_nao_volta_a_pausa():
    pal = _pal("Atenção!", inicio=0.5) + _pal("Pouca gente sabe disso.", inicio=1.25)   # pausa de 0,5 s
    segs = corte.segmentos(pal, {}, 0, 4, gancho=True)
    assert len(segs) == 2
    _nenhuma_palavra_cortada_no_meio(pal, {}, segs)


def test_recomeco_de_duas_palavras_largado_depois_da_frase_boa_sai():
    pal = _pal("A pele fica mais firme e bonita.") + _pal("A pele...", inicio=3.0) + _pal("Agende sua avaliação.", inicio=5.0)
    fora = corte.marcar_remocoes(pal)
    assert _saiu(pal, fora) == ["A", "pele..."]
    pal = _pal("A pele fica mais firme e bonita.") + _pal("A pele agradece.", inicio=3.0)   # frase curta de verdade
    assert not corte.marcar_remocoes(pal)
