"""Linha do tempo: picos da forma de onda (com cache em trabalho/) e tempos das palavras para o ímã."""
import json
import subprocess

import numpy as np

from divine_studio import timeline


def test_picos_de_amostras_normaliza_e_acha_o_trecho_alto():
    a = np.zeros(8000, dtype=np.int16)
    a[6000:6100] = 20000                       # pancada no último quarto
    p = timeline.picos_de_amostras(a, 4)
    assert p == [0.0, 0.0, 0.0, 1.0]
    assert timeline.picos_de_amostras(np.zeros(100), 5) == [0.0] * 5      # silêncio não divide por zero
    assert timeline.picos_de_amostras([], 3) == [0.0] * 3


def test_picos_audio_do_video_com_cache(tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=32x32:d=2",
                    "-f", "lavfi", "-i", "sine=f=440:d=2", "-shortest", str(video)], check=True)
    cache = tmp_path / "trabalho"
    d = timeline.picos_audio(video, cache)
    assert 1.5 < d["duracao"] < 2.5
    assert len(d["picos"]) == round(d["duracao"] * timeline.POR_SEGUNDO)
    assert max(d["picos"]) == 1.0 and sorted(d["picos"])[len(d["picos"]) // 2] > 0.8   # seno constante: onda cheia
    arquivos = list(cache.glob("picos_*.json"))
    assert len(arquivos) == 1
    assert timeline.picos_audio(video, cache) == d                          # segunda vez vem do cache


def test_picos_audio_de_video_sem_som_e_limite(tmp_path):
    mudo = tmp_path / "mudo.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=32x32:d=1", str(mudo)], check=True)
    d = timeline.picos_audio(mudo, tmp_path / "trabalho")
    assert d["picos"] == [] and d["duracao"] == 0
    som = tmp_path / "som.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=32x32:d=3",
                    "-f", "lavfi", "-i", "anoisesrc=d=3:a=0.5", "-shortest", str(som)], check=True)
    assert len(timeline.picos_audio(som, tmp_path / "trabalho", maximo=40)["picos"]) == 40


def test_palavras_tempo(tmp_path):
    assert timeline.palavras_tempo(tmp_path) == []
    (tmp_path / "trabalho").mkdir()
    (tmp_path / "trabalho" / "fala_base.json").write_text(json.dumps(
        [{"texto": "oi", "inicio": 0.5, "fim": 0.9}, {"texto": "ruim", "inicio": "x"}, {"texto": "tudo", "inicio": 1.0, "fim": 1.42}]),
        encoding="utf-8")
    assert timeline.palavras_tempo(tmp_path) == [[0.5, 0.9], [1.0, 1.42]]
