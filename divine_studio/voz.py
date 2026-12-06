"""Limpeza de voz: highpass, redução de ruído calibrada pelo ruído medido no próprio vídeo, de-esser, compressor
suave e presença; depois a fala é nivelada (config/audio.yaml > voz). O volume final (LUFS) fica na exportação.

Modos (projeto.yaml, audio.limpeza; padrão em config/preferencias.yaml, voz.modo):
  auto        mede o ruído de fundo e escolhe sozinho
  minima      só highpass (gravação limpa, lapela)
  leve        highpass + redução de ruído FFT + compressor suave
  forte       RNNoise (modelo .rnnn em config) ou, sem modelo, redução FFT mais forte
  elevenlabs  ElevenLabs Voice Isolator (precisa de ELEVENLABS_API_KEY); para ruído pesado (rua, ar-condicionado)
  nenhuma     áudio original intocado
"""
from __future__ import annotations

import os
import tempfile
import urllib.request
import uuid
from pathlib import Path

import numpy as np

from .config import ROOT, load
from .ingest import rodar

SR = 48000


def _cfg() -> dict:
    return load("preferencias").get("voz", {})


def medir_ruido(audio: np.ndarray) -> dict:
    """Piso de ruído e nível de fala (dBFS) em janelas de 50 ms; snr = distância entre os dois."""
    mono = audio.mean(1) if audio.ndim == 2 else audio
    n = int(0.05 * SR)
    if len(mono) < n * 4:
        return {"ruido_db": -90.0, "fala_db": -90.0, "snr_db": 0.0}
    janelas = mono[: len(mono) // n * n].reshape(-1, n)
    rms = np.sqrt((janelas ** 2).mean(1)) + 1e-9
    dbs = 20 * np.log10(rms)
    dbs = dbs[dbs > -100]          # silêncio digital (trecho mudo, b-roll) não é ruído de fundo
    if len(dbs) < 4:
        return {"ruido_db": -90.0, "fala_db": -90.0, "snr_db": 0.0}
    ruido, fala = float(np.percentile(dbs, 10)), float(np.percentile(dbs, 90))
    return {"ruido_db": round(ruido, 1), "fala_db": round(fala, 1), "snr_db": round(fala - ruido, 1)}


def escolher_modo(medida: dict) -> str:
    cfg = _cfg()
    if medida["fala_db"] < -60:
        return "nenhuma"                       # sem fala: não mexe
    if medida["snr_db"] < float(cfg.get("snr_ruido_pesado_db", 18)):
        return "elevenlabs" if os.environ.get("ELEVENLABS_API_KEY") else "forte"
    if medida["snr_db"] < float(cfg.get("snr_ruido_leve_db", 32)):
        return "leve"
    return "minima"


def _cfg_pro() -> dict:
    """config/audio.yaml > voz (áudio profissional automático)."""
    from .audio import cfg_audio
    return cfg_audio().get("voz") or {}


def _afftdn(forca: str, medida: dict | None = None) -> str:
    """Redução de ruído calibrada pelo ruído medido nas pausas do próprio vídeo (nf = piso medido, dentro dos
    limites do afftdn); sem medida, os valores fixos de antes."""
    c = _cfg_pro()
    nr = float((c.get("reducao_db") or {}).get(forca, 12 if forca == "leve" else 20))
    if not (medida and c.get("ruido_pelo_video", True) and float(medida.get("ruido_db", -90)) > -90):
        return f"afftdn=nr={nr:g}:nf={-30 if forca == 'leve' else -36}:tn=1"
    # medido: piso fixo no ruído real (o rastreio tn=1 quase não reduzia nada nos testes: 2 dB contra 9 dB)
    nf = min(max(float(medida["ruido_db"]), float(c.get("piso_min_db", -80))), float(c.get("piso_max_db", -25)))
    return f"afftdn=nr={nr:g}:nf={nf:.0f}"


def _pre_ganho(medida: dict | None) -> str:
    """Fala no nível de trabalho antes do compressor: o compressor suave age igual em gravação baixa ou alta."""
    c = _cfg_pro()
    if not medida or not c.get("nivelar_fala", True) or float(medida.get("fala_db", -90)) < -60:
        return ""
    g = min(float(c.get("fala_alvo_dbfs", -18)) - float(medida["fala_db"]), float(c.get("ganho_max_db", 18)))
    g = max(-24.0, g)
    return f"volume={g:.1f}dB," if abs(g) >= 0.5 else ""


def _filtros(modo: str, medida: dict | None = None) -> str:
    cfg = _cfg()
    hp = f"highpass=f={cfg.get('highpass_hz', 80)},lowpass=f=14000"
    # cadeia de voz da skill divine-video-pro: corpo, presença, sem chiado de "s", compressão e limitador
    eq = "equalizer=f=200:t=q:w=1:g=-2,equalizer=f=3500:t=q:w=1.2:g=2.5"
    fim = "deesser=i=0.4,acompressor=threshold=-20dB:ratio=3:attack=8:release=120:makeup=3,alimiter=limit=0.95"
    g = _pre_ganho(medida)
    if modo == "minima":
        return f"{hp},{g}{eq},{fim}"
    if modo == "leve":
        return f"{hp},{_afftdn('leve', medida)},{g}{eq},{fim}"
    if modo == "forte":
        modelo = ROOT / cfg.get("modelo_rnnoise", "config/rnnoise/sh.rnnn")
        if modelo.exists():
            return f"{hp},arnndn=m='{modelo}':mix=0.85,{g}{eq},{fim}"
        return f"{hp},{_afftdn('forte', medida)},{g}{eq},{fim}"
    raise ValueError(modo)


def nivelar(audio: np.ndarray) -> tuple:
    """Fala no nível de referência antes da mixagem (config/audio.yaml > voz.fala_alvo_dbfs): grave baixo ou alto,
    a trilha e os SFX ficam sempre abaixo da voz. Nunca sobe mais que ganho_max_db nem passa de pico_max_dbfs.
    -> (áudio, ganho em dB)."""
    c = _cfg_pro()
    if not c.get("nivelar_fala", True) or not len(audio):
        return audio, 0.0
    m = medir_ruido(audio)
    if m["fala_db"] < -60:
        return audio, 0.0
    ganho = float(c.get("fala_alvo_dbfs", -18)) - m["fala_db"]
    ganho = min(ganho, float(c.get("ganho_max_db", 18)))
    pico_db = 20 * np.log10(float(np.abs(audio).max()) + 1e-9)
    ganho = max(-24.0, min(ganho, float(c.get("pico_max_dbfs", -1)) - pico_db))
    if abs(ganho) < 0.1:
        return audio, 0.0
    return (audio * np.float32(10 ** (ganho / 20))).astype(np.float32), round(float(ganho), 1)


def _elevenlabs(entrada: Path, saida: Path) -> None:
    chave = os.environ.get("ELEVENLABS_API_KEY")
    if not chave:
        raise SystemExit("Defina ELEVENLABS_API_KEY para usar o Voice Isolator.")
    limite = uuid.uuid4().hex
    corpo = (f"--{limite}\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"voz.wav\"\r\n"
             f"Content-Type: audio/wav\r\n\r\n").encode() + entrada.read_bytes() + f"\r\n--{limite}--\r\n".encode()
    req = urllib.request.Request("https://api.elevenlabs.io/v1/audio-isolation", data=corpo, method="POST",
                                 headers={"xi-api-key": chave,
                                          "content-type": f"multipart/form-data; boundary={limite}"})
    with urllib.request.urlopen(req, timeout=600) as r:
        isolado = r.read()
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
        tmp.write(isolado)
    try:
        rodar(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", tmp.name, "-af",
               f"highpass=f={_cfg().get('highpass_hz', 80)}", "-ac", "2", "-ar", str(SR), str(saida)])
    finally:
        os.unlink(tmp.name)


def limpar(audio: np.ndarray, modo: str = "auto") -> tuple:
    """audio float32 (n, 2) 48 kHz -> (audio limpo, modo usado, medida)."""
    medida = medir_ruido(audio)
    if modo == "auto":
        modo = escolher_modo(medida)
    if modo == "nenhuma" or not len(audio):
        return audio, modo, medida
    with tempfile.TemporaryDirectory() as tmp:
        ent, sai = Path(tmp) / "ent.wav", Path(tmp) / "sai.wav"
        from .audio import ler_audio, salvar_wav
        salvar_wav(audio, ent)
        if modo == "elevenlabs":
            _elevenlabs(ent, sai)
        else:
            rodar(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(ent), "-af",
                   _filtros(modo, medida), "-ac", "2", "-ar", str(SR), "-c:a", "pcm_s16le", str(sai)])
        limpo = ler_audio(sai, len(audio) / SR)
    limpo, ganho = nivelar(limpo)
    if ganho:
        medida = {**medida, "ganho_fala_db": ganho}
    return limpo, modo, medida

