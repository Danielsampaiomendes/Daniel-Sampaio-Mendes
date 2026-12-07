"""Atenção prevista ao longo do vídeo: onde a pessoa tende a sair, por quê, e como resolver.

Para cada meio segundo, o app olha três coisas: algo novo na tela (texto, corte, efeito), movimento na imagem e fala.
Trecho longo sem nada novo, imagem parada e silêncio = risco de queda. Cada risco vem com uma proposta que dá para
aplicar com um toque (efeito no ponto certo). Depois de postar, o tempo médio assistido do Instagram confirma ou não.
"""
from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path

import numpy as np

PASSO = 0.5


def _medir_movimento(video: Path) -> np.ndarray | None:
    """Diferença média entre quadros (2 por segundo, em miniatura): 0 = parado, 1 = muito movimento."""
    w, h = 48, 86
    try:
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={1 / PASSO},scale={w}:{h},format=gray",
                            "-f", "rawvideo", "-"], capture_output=True, timeout=120)
        q = np.frombuffer(r.stdout, np.uint8)
        n = len(q) // (w * h)
        if n < 2:
            return None
        q = q[: n * w * h].reshape(n, h, w).astype(np.float32)
        d = np.concatenate([[0.0], np.abs(np.diff(q, axis=0)).mean(axis=(1, 2))])
        return np.clip(d / 12.0, 0, 1)
    except (subprocess.SubprocessError, OSError):
        return None


def _movimento(video: Path, dur: float) -> np.ndarray:
    """O movimento da imagem ao longo do vídeo. É da base, igual para todas as versões e para a final: medido uma
    vez (lê o vídeo inteiro) e guardado ao lado dela; vale enquanto o arquivo for o mesmo."""
    video = Path(video)
    arq = video.with_name(f"{video.stem}_movimento.json")
    andando = _MEDINDO.get(str(video))
    if andando is not None and andando is not threading.current_thread():
        andando.join(timeout=150)               # já está sendo medido (adiantar_movimento): espera em vez de medir de novo
    chave = None
    try:
        st = video.stat()
        chave = [st.st_size, st.st_mtime_ns]
        d = json.loads(arq.read_text(encoding="utf-8"))
        if d.get("chave") == chave:
            return np.asarray(d["movimento"], dtype=float)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    mov = _medir_movimento(video)
    if mov is None:
        return np.zeros(int(dur / PASSO) + 1)
    mov = np.round(mov.astype(float), 4)        # o mesmo número na 1ª vez e nas vezes em que vem do arquivo
    if chave is not None:
        try:
            from .guardar import gravar_texto
            gravar_texto(arq, json.dumps({"chave": chave, "movimento": [float(x) for x in mov]}))
        except OSError:
            pass
    return mov


_MEDINDO: dict = {}


def adiantar_movimento(video: Path) -> None:
    """Mede o movimento da base numa thread, enquanto o resto da edição anda (as versões encontram pronto)."""
    t = threading.Thread(target=lambda: _movimento(video, 0.0), daemon=True)
    _MEDINDO[str(Path(video))] = t
    t.start()


def analisar(plano, projeto: dict, voz: np.ndarray | None, base_video: Path, sr: int = 48000) -> dict:
    fim = float(plano.inicio_fechamento)
    n = max(1, int(fim / PASSO))
    eventos = sorted({round(c.t0, 2) for c in plano.camadas if c.t0 < fim
                      and not c.nome.startswith(("grad", "moldura", "legenda", "barra"))}
                     | {round(float(c.get("inicio_base", 0)), 2) for c in (projeto.get("_base_meta") or {}).get("clipes", [])}
                     | {round(float(e.get("inicio", 0)), 2) for e in (projeto.get("efeitos") or []) + (getattr(plano, "efeitos_auto", None) or [])})
    mov = _movimento(base_video, fim)
    fala = np.zeros(n)
    voz_db = []                       # nível da voz (dBFS) a cada passo: alertas.py acha a frase baixa para dublar
    if voz is not None and len(voz):
        mono = np.abs(voz).mean(axis=1) if voz.ndim == 2 else np.abs(voz)
        for k in range(n):
            a, b = int(k * PASSO * sr), int((k + 1) * PASSO * sr)
            fala[k] = float(mono[a:b].mean()) if b <= len(mono) else 0.0
            voz_db.append(round(20 * float(np.log10(np.sqrt(np.mean(np.square(mono[a:b]))) + 1e-6)), 1)
                          if b <= len(mono) else None)
        fala = np.clip(fala / (np.percentile(fala, 90) + 1e-6), 0, 1)
    curva, motivo = [], []
    for k in range(n):
        t = k * PASSO
        desde = min([t - e for e in eventos if e <= t + 0.01] or [t + 3])
        novidade = float(np.exp(-max(0.0, desde) / 1.6))
        m = float(mov[k]) if k < len(mov) else 0.0
        f = float(fala[k])
        curva.append(round(0.5 * novidade + 0.25 * m + 0.25 * f, 3))
        motivo.append((desde, m, f))
    zonas, k = [], 1
    while k < n:
        if curva[k] < 0.32:
            j = k
            while j < n and curva[j] < 0.32:
                j += 1
            ini, fim_z = k * PASSO, j * PASSO
            if fim_z - ini >= 2.0:
                trecho = motivo[k:j]
                sem_novidade = max(x[0] for x in trecho)
                parado = np.mean([x[1] for x in trecho]) < 0.15
                silencio = np.mean([x[2] for x in trecho]) < 0.15 and voz is not None
                causas = []
                if sem_novidade >= 2.5:
                    causas.append(f"{sem_novidade:.0f} s sem nada novo na tela")
                if parado:
                    causas.append("imagem quase parada")
                if silencio:
                    causas.append("pausa na fala")
                meio = round(ini + min(1.2, (fim_z - ini) / 2), 1)
                if silencio:
                    proposta = "cortar a pausa (ligue o corte limpo) ou cobrir com uma frase na tela"
                    acao = {"tipo": "zoom_batida", "inicio": meio}
                elif parado:
                    proposta = f"um zoom na batida em {meio:.1f} s (ou um corte para outro take)"
                    acao = {"tipo": "zoom_batida", "inicio": meio}
                else:
                    proposta = f"uma luz dourada ou um texto curto em {meio:.1f} s"
                    acao = {"tipo": "luz_dourada", "inicio": meio}
                zonas.append({"ini": ini, "fim": fim_z, "causa": ", ".join(causas) or "pouca coisa acontecendo",
                              "proposta": proposta, "acao": acao})
            k = j
        k += 1
    inicio_fraco = not any(e <= 1.0 for e in eventos)
    return {"passo": PASSO, "curva": curva, "zonas": zonas, "inicio_fraco": inicio_fraco,
            "media": round(float(np.mean(curva)), 2), "voz_db": voz_db}


def salvar(trabalho: Path, versao: str, dados: dict) -> None:
    (trabalho / f"atencao_{versao}.json").write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")


def ler(pasta: Path, versao: str) -> dict:
    try:
        return json.loads((pasta / "trabalho" / f"atencao_{versao}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
