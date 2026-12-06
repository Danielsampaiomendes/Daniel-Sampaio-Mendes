"""Áudio profissional automático (config/audio.yaml): voz limpa calibrada pelo ruído do próprio vídeo, trilha que
abaixa sozinha na fala, mixagem sem estouro e volume final no alvo de LUFS com teto de -1 dBTP.

Tudo medido em sinais de teste: voz simulada (senoides com sílabas), ruído de fundo e a trilha do app."""
import subprocess
from pathlib import Path

import numpy as np
import pytest

from divine_studio import audio, ingest, voz
from divine_studio.audio import SR

FALAS = [(0.5, 2.0), (3.5, 5.0)]          # trechos com fala; pausas longas no meio e no fim


def _voz_simulada(dur=6.5, nivel=0.3, ruido_db=-50.0, semente=1):
    """Voz simulada: fundamental de 160 Hz com harmônicos e sílabas a 4 Hz, nos trechos de FALAS, mais ruído."""
    t = np.arange(int(dur * SR)) / SR
    tom = sum(np.sin(2 * np.pi * 160 * k * t) / k for k in range(1, 7))
    silabas = 0.55 + 0.45 * np.sin(2 * np.pi * 4 * t) ** 2
    porta = np.zeros_like(t)
    for a, b in FALAS:
        porta[(t >= a) & (t < b)] = 1.0
    v = tom * silabas * porta
    v = v / np.abs(v).max() * nivel
    rng = np.random.default_rng(semente)
    v = v + rng.standard_normal(len(t)) * 10 ** (ruido_db / 20)
    return np.stack([v, v], 1).astype(np.float32)


def _rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.asarray(x, np.float64) ** 2)) + 1e-12)


def _janela(a, ini, fim):
    return a[int(ini * SR):int(fim * SR)]


# 1. Trilha que abaixa sozinha quando a pessoa fala e volta nas pausas

def test_trilha_abaixa_na_fala_e_volta_na_pausa():
    v = _voz_simulada()
    mix = audio.mixar(6.5, v, [], usar_trilha=True)
    trilha = mix - v                                   # sem SFX: o que sobra é a trilha
    na_fala = np.mean([_rms_db(_janela(trilha, a + 0.4, b - 0.2)) for a, b in FALAS])
    na_pausa = _rms_db(_janela(trilha, 2.8, 3.3))
    assert na_pausa - na_fala >= 8, (na_pausa, na_fala)   # config: -22 dB na pausa, -34 dB na fala
    # e a voz fica bem acima da trilha enquanto fala
    assert _rms_db(_janela(v, 0.9, 1.8)) - _rms_db(_janela(trilha, 0.9, 1.8)) >= 15


def test_envelope_ataque_rapido_e_soltura_lenta():
    v = _voz_simulada(ruido_db=-70)
    env = audio.envelope_fala(v)
    assert env[int(0.45 * SR)] > 0.5                   # já abaixando um pouco antes da primeira palavra (0,5 s)
    assert env[int(1.2 * SR)] > 0.95                   # no meio da fala, trilha toda embaixo
    assert 0.1 < env[int(2.2 * SR)] < 0.9              # logo depois da fala: ainda voltando (soltura)
    assert env[int(3.2 * SR)] < 0.1                    # na pausa longa: trilha de volta


def test_fala_continua_nao_bombeia_a_trilha():
    """Quem fala sem pausa (sílabas fortes e fracas): a trilha fica embaixo o tempo todo, sem sobe e desce."""
    t = np.arange(int(6.0 * SR)) / SR
    tom = sum(np.sin(2 * np.pi * 150 * k * t) / k for k in range(1, 6))
    v = tom * (0.1 + 0.9 * np.sin(2 * np.pi * 3 * t) ** 2) * 0.3        # 20 dB entre sílaba fraca e forte
    env = audio.envelope_fala(np.stack([v, v], 1).astype(np.float32))
    assert env[int(0.3 * SR):int(5.7 * SR)].min() > 0.9


# 2. Equilíbrio: mixagem sem estouro e emendas sem estalo

def test_mix_nunca_passa_do_teto():
    v = _voz_simulada(nivel=1.6)                       # fala gravada estourando
    mix = audio.mixar(6.5, v, [], usar_trilha=True)
    assert np.abs(mix).max() <= 10 ** (-1.0 / 20) + 1e-4


def test_comeco_e_fim_do_video_sem_estalo():
    v = _voz_simulada(dur=2.0, ruido_db=-70)
    v[:] = 0.4                                         # áudio que começaria e terminaria num degrau
    mix = audio.mixar(2.0, v, [], usar_trilha=False)
    assert abs(mix[0, 0]) < 0.01 and abs(mix[-1, 0]) < 0.01


def test_sfx_cortado_no_fim_sai_sem_estalo():
    buf = np.zeros((SR, 2), np.float32)
    clip = np.full((SR, 2), 0.5, np.float32)           # som que passaria do fim do vídeo
    audio.colocar(buf, clip, 0.5, 0.0)
    assert abs(buf[-1, 0]) < 0.01                      # termina em zero (fade), não num degrau
    assert abs(buf[int(0.75 * SR), 0] - 0.5) < 1e-6    # o meio fica intacto


# 3. Cadeia de voz calibrada pelo ruído medido no próprio vídeo

def test_reducao_de_ruido_usa_o_piso_medido():
    f = voz._filtros("leve", {"ruido_db": -52.3, "fala_db": -20, "snr_db": 31.7})
    assert "afftdn=nr=12:nf=-52," in f and f.startswith("highpass=")
    assert "volume=2.0dB" in f                                       # fala levada ao nível de trabalho
    assert "deesser" in f and "acompressor" in f and "equalizer=f=3500" in f
    assert "nf=-25" in voz._filtros("forte", {"ruido_db": -12.0})   # ruído altíssimo: limite do afftdn
    assert "nf=-30:tn=1" in voz._filtros("leve")                     # sem medida: o valor de antes


def test_voz_limpa_tira_ruido_e_nivela_a_fala():
    v = _voz_simulada(nivel=0.05, ruido_db=-48)        # gravação baixa e com chiado
    limpo, modo, medida = voz.limpar(v, "leve")
    assert modo == "leve" and len(limpo) == len(v)
    pausa_antes, pausa_depois = _rms_db(_janela(v, 2.6, 3.2)), _rms_db(_janela(limpo, 2.6, 3.2))
    fala = voz.medir_ruido(limpo)["fala_db"]
    assert abs(fala - (-18)) <= 2.5, fala              # fala no nível de referência (config/audio.yaml)
    # o ruído da pausa cai em relação à fala (a fala subiu ~14 dB, o ruído sobe bem menos)
    assert (fala - pausa_depois) - (voz.medir_ruido(v)["fala_db"] - pausa_antes) >= 6
    assert medida["ruido_db"] < -45                    # o piso medido no próprio vídeo (o que calibra o afftdn)


def test_voz_limpa_sem_filtros_no_ffmpeg_do_mac(monkeypatch):
    """FFmpeg sem afftdn e sem deesser: a limpeza segue com o que tem (ingest.filtros_seguros)."""
    monkeypatch.setitem(ingest._FILTROS, "afftdn", False)
    monkeypatch.setitem(ingest._FILTROS, "deesser", False)
    v = _voz_simulada(dur=3.0, ruido_db=-45)
    limpo, modo, _ = voz.limpar(v, "leve")
    assert modo == "leve" and len(limpo) == len(v) and np.abs(limpo).max() > 0.01


# 4. Volume final: alvo de LUFS da exportação (-14 Reels, -16 TV) a ±1 e pico até -1 dBTP

@pytest.fixture(scope="module")
def master(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("audio_pro")
    v = _voz_simulada(nivel=0.08, ruido_db=-50)
    limpo, _, _ = voz.limpar(v, "auto")
    mix = audio.mixar(6.5, limpo, [], usar_trilha=True)
    tt = np.arange(int(0.6 * SR)) / SR                 # SFX de impacto forte (o kit de WAV fica só no Mac)
    boom = (np.sin(2 * np.pi * 55 * tt) * np.exp(-tt * 6))[:, None].repeat(2, 1).astype(np.float32)
    audio.colocar(mix, boom, 0.05, 0.0)
    audio.colocar(mix, boom, 3.0, -3.0)
    mix = audio.com_teto(mix)
    wav = pasta / "mix.wav"
    audio.salvar_wav(mix, wav)
    mov = pasta / "V1_master.mov"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=180x320:r=30:d=6.5",
                    "-i", str(wav), "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "pcm_s16le",
                    "-shortest", str(mov)], check=True)
    return mov


@pytest.mark.parametrize("tv,alvo", [(False, -14.0), (True, -16.0)])
def test_exportacao_no_alvo_de_lufs_com_teto_de_pico(master, tv, alvo):
    from divine_studio.exportar import exportar
    saida = master.parent / f"final_{'tv' if tv else 'reels'}.mp4"
    exportar(master, saida, tv=tv, rapido=True)
    m = audio.medir_volume(saida, alvo)
    assert m is not None
    assert abs(m["lufs"] - alvo) <= 1.0, m
    assert m["pico_dbtp"] <= -1.0, m


def test_filtro_volume_final_mede_e_passa_as_medidas(master):
    f = audio.filtro_volume_final(master, -14)
    assert f.startswith("loudnorm=I=-14:TP=-1.5") and "measured_I=" in f and "linear=true" in f
    assert audio.filtro_volume_final(None, -16) == "loudnorm=I=-16:TP=-1.5:LRA=11"
    assert audio.medir_volume(Path("/nao/existe.mov")) is None
