"""Linha do tempo do editor: forma de onda do áudio (picos) e tempos das palavras para o ímã.

Os picos saem do próprio vídeo (FFmpeg decodifica o som em mono, 8 kHz) e ficam em cache em `trabalho/`,
então a forma de onda aparece na hora da segunda vez. Vídeo sem som devolve picos vazios, nunca erro.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np

TAXA = 8000                 # Hz: suficiente para o desenho da onda e rápido de decodificar
POR_SEGUNDO = 50            # picos por segundo de vídeo (a tela junta ou estica conforme o zoom)
MAXIMO = 6000               # teto de picos por arquivo (vídeo longo continua leve)


def picos_de_amostras(amostras, n: int) -> list:
    """n picos entre 0 e 1 (maior amplitude de cada trecho, normalizada pelo maior pico do arquivo)."""
    a = np.abs(np.asarray(amostras, dtype=np.float32))
    n = max(1, int(n))
    if not a.size:
        return [0.0] * n
    bordas = np.linspace(0, a.size, n + 1).astype(int)
    picos = np.array([a[i:j].max() if j > i else 0.0 for i, j in zip(bordas[:-1], bordas[1:])], dtype=np.float32)
    topo = float(picos.max())
    if topo <= 1e-6:
        return [0.0] * n
    return [round(float(x), 3) for x in picos / topo]


def _decodificar(video: Path) -> np.ndarray:
    """Som do vídeo em PCM mono 16 bits (vazio se não houver áudio ou o FFmpeg falhar)."""
    try:
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", str(TAXA),
                            "-f", "s16le", "-"], capture_output=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return np.zeros(0, dtype=np.int16)
    dados = r.stdout[: len(r.stdout) // 2 * 2]
    return np.frombuffer(dados, dtype="<i2")


def picos_audio(video: Path, cache_dir: Path, por_segundo: int = POR_SEGUNDO, maximo: int = MAXIMO) -> dict:
    """{"duracao": s, "por_segundo": k, "picos": [...]} do som do vídeo, em cache em cache_dir/picos_<chave>.json."""
    video = Path(video)
    if not video.exists():
        raise ValueError("vídeo não encontrado para a forma de onda")
    chave = hashlib.sha1(f"{video.resolve()}|{video.stat().st_mtime}|{por_segundo}|{maximo}".encode()).hexdigest()[:12]
    saida = Path(cache_dir) / f"picos_{chave}.json"
    if saida.exists():
        try:
            return json.loads(saida.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass                                            # cache estragado: refaz
    amostras = _decodificar(video)
    duracao = round(amostras.size / TAXA, 3)
    n = max(1, min(int(maximo), round(duracao * por_segundo))) if amostras.size else 0
    dados = {"duracao": duracao, "por_segundo": round(n / duracao, 4) if duracao else 0,
             "picos": picos_de_amostras(amostras, n) if n else []}
    try:
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(json.dumps(dados), encoding="utf-8")
    except OSError:
        pass                                                # sem cache: a tela continua funcionando
    return dados


def palavras_tempo(pasta: Path) -> list:
    """[[início, fim], ...] de cada palavra da fala (trabalho/fala_base.json): o ímã gruda nelas ao arrastar."""
    arq = Path(pasta) / "trabalho" / "fala_base.json"
    if not arq.exists():
        return []
    try:
        pal = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(pal, dict):
        pal = pal.get("palavras") or []
    out = []
    for w in pal if isinstance(pal, list) else []:
        try:
            a, b = float(w["inicio"]), float(w["fim"])
        except (KeyError, TypeError, ValueError):
            continue
        if b >= a >= 0:
            out.append([round(a, 2), round(b, 2)])
    return out
