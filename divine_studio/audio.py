"""Áudio: trilha lounge original sintetizada (sem direitos), SFX baixos do kit Divine e ducking sob a fala.

Áudio profissional automático (regras em config/audio.yaml): a trilha abaixa sozinha quando a pessoa fala (ataque
rápido, soltura lenta), a mixagem nunca estoura (teto em dBFS) e o volume final sai no alvo de LUFS da exportação em
2 passes (mede com loudnorm print_format=json e aplica o ganho exato), com teto de pico de -1 dBTP."""
from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
import wave
from pathlib import Path

import numpy as np

from .config import ROOT, load

SR = 48000


def cfg_audio() -> dict:
    """config/audio.yaml (sem o arquivo, os padrões do código)."""
    try:
        return load("audio") or {}
    except Exception:
        return {}


def ler_audio(arquivo: Path, duracao: float | None = None) -> np.ndarray:
    """Qualquer arquivo de áudio/vídeo -> float32 estéreo (n, 2) em 48 kHz."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(arquivo), "-vn", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not r.stdout:
        n = int((duracao or 0) * SR)
        return np.zeros((n, 2), np.float32)
    a = np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()
    if duracao is not None:
        n = int(duracao * SR)
        a = a[:n] if len(a) >= n else np.vstack([a, np.zeros((n - len(a), 2), np.float32)])
    return a


def ajustar_take(origem: Path, destino: Path, janela_s: float | None, cfg: dict | None = None) -> dict:
    """Prepara uma gravação de dublagem para caber no trecho: tira o silêncio do começo e do fim e, quando há um
    trecho (janela_s), ajusta a velocidade sem mudar o tom (FFmpeg atempo) até o limite de config/preferencias.yaml
    > dublagem.ajuste_max. Devolve {duracao, tempo, sobra_s}: sobra_s > 0 = passou do trecho; < 0 = ficou curta.
    O arquivo original não é tocado (vai para `destino`)."""
    cfg = cfg if cfg is not None else (load("preferencias").get("dublagem") or {})
    a = ler_audio(origem)
    lim = 10 ** (float(cfg.get("silencio_db", -40)) / 20)
    passo = int(0.01 * SR)
    env = np.array([np.abs(a[k:k + passo]).max() for k in range(0, max(1, len(a) - passo + 1), passo)]) if len(a) else np.zeros(0)
    vivos = np.nonzero(env > lim)[0]
    if len(vivos):
        folga = int(0.05 * SR)
        a = a[max(0, vivos[0] * passo - folga): min(len(a), (vivos[-1] + 1) * passo + folga)]
    dur = len(a) / SR
    tempo = 1.0
    if janela_s and janela_s > 0.2 and dur > 0:
        aj = max(1.0, float(cfg.get("ajuste_max", 1.15)))
        tempo = min(aj, max(1 / aj, dur / janela_s))
    if abs(tempo - 1.0) < 0.01:
        tempo = 1.0
        salvar_wav(a, destino)
    else:
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / "aparado.wav"
            salvar_wav(a, tmp)
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-filter:a", f"atempo={tempo:.4f}",
                                "-ac", "2", "-ar", str(SR), str(destino)], capture_output=True, text=True)
        if r.returncode != 0:
            tempo = 1.0
            salvar_wav(a, destino)
    final = dur / tempo
    return {"duracao": round(final, 2), "tempo": round(tempo, 3),
            "sobra_s": round(final - janela_s, 2) if janela_s else 0.0}


def salvar_wav(a: np.ndarray, arquivo: Path) -> None:
    a = np.clip(a, -0.98, 0.98)
    with wave.open(str(arquivo), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((a * 32767).astype(np.int16).tobytes())


def db(x: float) -> float:
    return 10 ** (x / 20)


def trilha_lounge(duracao: float, bpm: float = 84, semente: int = 7) -> np.ndarray:
    """Pad lounge suave (Fmaj9, Dm9, Bbmaj7, C6) + baixo macio + notas dedilhadas discretas."""
    t = np.arange(int(duracao * SR)) / SR
    out = np.zeros_like(t)
    acordes = [[174.6, 220.0, 261.6, 329.6, 392.0], [146.8, 174.6, 220.0, 261.6, 329.6],
               [116.5, 146.8, 174.6, 220.0, 293.7], [130.8, 164.8, 196.0, 220.0, 329.6]]
    baixos = [87.3, 73.4, 58.3, 65.4]
    compasso = 4 * 60.0 / bpm * 2  # 2 compassos por acorde
    rng = np.random.default_rng(semente)
    for i in range(int(duracao / compasso) + 2):
        c = acordes[i % 4]
        s0 = i * compasso
        idx = (t >= s0 - 0.8) & (t < s0 + compasso + 1.2)
        tt = t[idx] - s0
        env = np.clip((tt + 0.8) / 1.6, 0, 1) * np.clip((compasso + 1.2 - tt) / 1.6, 0, 1)
        sig = 0
        for f in c:
            ph = rng.uniform(0, 6.28)
            sig = sig + np.sin(2 * np.pi * f * tt + ph) * 0.6 + np.sin(2 * np.pi * f * 2.003 * tt + ph) * 0.12
        out[idx] += sig * env / len(c)
        b = baixos[i % 4]
        out[idx] += 0.35 * np.sin(2 * np.pi * b * tt) * env * np.exp(-((tt % (compasso / 2)) * 1.2))
    out *= 0.85 + 0.15 * np.sin(2 * np.pi * 0.25 * t)
    notas = [523.3, 587.3, 659.3, 784.0, 880.0]
    passo = 60.0 / bpm * 2
    for k, s in enumerate(np.arange(1.0, max(1.0, duracao - 2), passo)):
        f = notas[(k * 3) % 5]
        idx = (t >= s) & (t < s + 1.5)
        tt = t[idx] - s
        out[idx] += 0.08 * np.sin(2 * np.pi * f * tt) * np.exp(-tt * 3.0)
    out /= np.abs(out).max() + 1e-9
    return np.stack([out, out], 1).astype(np.float32)


def sfx(nome: str) -> np.ndarray:
    pasta = ROOT / load("sfx")["pasta"]
    arq = pasta / f"{nome}.wav"
    if not arq.exists():
        print(f"  aviso: SFX {nome} não encontrado em {pasta} (rode Biblioteca_SFX/gerar_kit_sfx.py)")
        return np.zeros((1, 2), np.float32)
    return ler_audio(arq)


def colocar(buf: np.ndarray, clip: np.ndarray, em: float, ganho_db: float) -> None:
    i = int(em * SR)
    if i >= len(buf):
        return
    c = clip * db(ganho_db)
    if i < 0:                                   # começa antes do vídeo: entra já no meio
        c, i = c[-i:], 0
    e = min(len(buf), i + len(c))
    c = c[: e - i]
    if e - i < len(clip) and len(c):           # cortado no fim do vídeo: sai com fade curtíssimo, sem estalo
        c = bordas_suaves(c, entrada=False)
    buf[i:e] += c


def bordas_suaves(a: np.ndarray, ms: float | None = None, entrada: bool = True, saida: bool = True) -> np.ndarray:
    """Fade curtíssimo (config/audio.yaml > mix.fade_emenda_ms) nas pontas: emenda sem estalo."""
    if ms is None:
        ms = float((cfg_audio().get("mix") or {}).get("fade_emenda_ms", 12))
    k = min(len(a) // 2, int(ms / 1000 * SR))
    if k < 2:
        return a
    a = np.array(a, dtype=np.float32, copy=True)
    rampa = np.linspace(0.0, 1.0, k, dtype=np.float32)[:, None] if a.ndim == 2 else np.linspace(0.0, 1.0, k, dtype=np.float32)
    if entrada:
        a[:k] *= rampa
    if saida:
        a[-k:] *= rampa[::-1]
    return a


def envelope_fala(voz: np.ndarray, janela_s: float = 0.25, ataque_s: float | None = None,
                  soltura_s: float | None = None) -> np.ndarray:
    """0..1 indicando presença de fala (para o ducking), por amostra.

    Mede em quadros de 20 ms: fala = quadro acima do meio do caminho (em dB) entre o ruído de fundo e a fala do
    próprio vídeo. A trilha começa a abaixar um pouco antes da palavra (o mixer já sabe o que vem: ataque_s) e volta
    devagar na pausa (soltura_s), sem bombear entre as palavras (config/audio.yaml > trilha)."""
    c = cfg_audio().get("trilha") or {}
    ataque_s = float(c.get("ataque_s", 0.08) if ataque_s is None else ataque_s)
    soltura_s = float(c.get("soltura_s", 0.45) if soltura_s is None else soltura_s)
    n = len(voz)
    if not n:
        return np.zeros(0, np.float32)
    mono = voz.mean(1) if voz.ndim == 2 else voz
    hop = int(0.02 * SR)
    nq = max(1, n // hop)
    q = mono[: nq * hop].reshape(nq, hop) if n >= hop else mono.reshape(1, -1)
    rms_db = 20 * np.log10(np.sqrt((q.astype(np.float64) ** 2).mean(1)) + 1e-9)
    # janela_s: suavização curta do nível (como antes), para uma sílaba fraca não abrir buraco
    k = max(1, int(round(janela_s / 0.02 / 2)))
    if k > 1 and nq > k:
        rms_db = 10 * np.log10(np.convolve(10 ** (rms_db / 10), np.ones(k) / k, mode="same") + 1e-12)
    validos = rms_db[rms_db > -100]
    if len(validos) < 2:
        return np.zeros(n, np.float32)
    ruido, fala = np.percentile(validos, 10), np.percentile(validos, 90)
    # fala contínua (sem pausa, o "ruído" medido ainda é fala): o limiar fica 15 dB abaixo da fala, sem bombear
    limiar = max(-50.0, min(ruido + 0.5 * (fala - ruido), fala - 15.0)) if fala - ruido >= 6 else max(-40.0, fala - 15)
    pres = np.clip((rms_db - (limiar - 3)) / 6.0, 0, 1)
    # ataque antecipado: máximo dos próximos quadros (olha à frente)
    ka = max(0, int(round(ataque_s / 0.02)))
    if ka:
        pad = np.concatenate([pres, np.zeros(ka)])
        pres = np.lib.stride_tricks.sliding_window_view(pad, ka + 1).max(1)[:nq]
    # soltura lenta: decai com constante soltura_s (sobe na hora, desce devagar)
    a_dn = 1 - math.exp(-0.02 / max(soltura_s, 0.02))
    out = np.empty(nq)
    g = 0.0
    for i, x in enumerate(pres):
        g = x if x > g else g + (x - g) * a_dn
        out[i] = g
    centros = (np.arange(nq) + 0.5) * hop
    return np.interp(np.arange(n), centros, out).astype(np.float32)


def mixar(duracao: float, voz: np.ndarray | None, eventos: list, usar_trilha: bool = True,
          volume_trilha_db: float | None = None, semente: int = 7, musica: np.ndarray | None = None) -> np.ndarray:
    """voz: áudio original da base (ou None); eventos: [(segundos, nome_sfx, ganho_db)].
    musica: faixa licenciada no lugar da trilha sintetizada (repete em loop se for curta)."""
    pref = load("preferencias")["trilha"]
    n = int(duracao * SR)
    mix = np.zeros((n, 2), np.float32)
    tem_fala = False
    if voz is not None and len(voz):
        v = voz[:n] if len(voz) >= n else np.vstack([voz, np.zeros((n - len(voz), 2), np.float32)])
        pico = np.abs(v).max()
        tem_fala = pico > 0.02
        if tem_fala:
            mix += v
    if usar_trilha:
        if musica is not None and len(musica):
            reps = int(np.ceil(n / len(musica)))
            tr = np.tile(musica, (reps, 1))[:n]
            tr = tr / (np.abs(tr).max() + 1e-9)
        else:
            tr = trilha_lounge(duracao, pref["bpm"], semente)
        vol = db(volume_trilha_db if volume_trilha_db is not None else pref["volume_db"])
        if tem_fala:
            env = envelope_fala(mix)
            g = vol * (1 - env) + db(pref["ducking_db"]) * env
            tr = tr * g[:, None]
        else:
            tr = tr * vol * 1.8
        t = np.arange(n) / SR
        fade_in = np.clip(t / pref["entrada_s"], 0, 1)
        fade_out = np.clip((duracao - t) / 0.8, 0, 1)
        mix += tr * (fade_in * fade_out)[:, None]
    for em, nome, g in eventos:
        colocar(mix, sfx(nome), em, g)
    return bordas_suaves(com_teto(mix))          # começo e fim do vídeo sem estalo


def com_teto(mix: np.ndarray, teto_dbfs: float | None = None) -> np.ndarray:
    """Se a soma de voz, trilha e SFX passar do teto (config/audio.yaml > mix.teto_dbfs), abaixa tudo junto: o
    equilíbrio fica igual e nada distorce ao gravar o WAV (o volume final vem depois, na exportação)."""
    if teto_dbfs is None:
        teto_dbfs = float((cfg_audio().get("mix") or {}).get("teto_dbfs", -1.0))
    if not len(mix):
        return mix
    pico = float(np.abs(mix).max())
    teto = db(teto_dbfs)
    if pico > teto:
        mix = (mix * (teto / pico)).astype(np.float32)
    return mix


def medir_volume(arquivo: Path, alvo: float = -14.0, tp: float = -1.5, lra: float = 11.0) -> dict | None:
    """Volume do arquivo (loudnorm print_format=json): {lufs, pico_dbtp, lra, limiar, offset}. None se não deu
    para medir (sem áudio, silêncio, FFmpeg sem resposta)."""
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", str(arquivo), "-vn", "-sn", "-dn", "-af",
           f"loudnorm=I={alvo}:TP={tp}:LRA={lra}:print_format=json", "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr or "", re.S)
    if r.returncode != 0 or not m:
        return None
    try:
        d = json.loads(m[-1])
        out = {"lufs": float(d["input_i"]), "pico_dbtp": float(d["input_tp"]), "lra": float(d["input_lra"]),
               "limiar": float(d["input_thresh"]), "offset": float(d.get("target_offset", 0.0))}
    except (ValueError, KeyError, TypeError):
        return None
    if not all(math.isfinite(v) for v in out.values()) or out["lufs"] < -70:
        return None
    return out


_MEDIDA = ("lufs", "pico_dbtp", "lra", "limiar", "offset")


def _impressao(arquivo: Path) -> str | None:
    """Impressão digital do conteúdo do arquivo: o mesmo som tem a mesma medida, mesmo regravado."""
    h = hashlib.sha1()
    try:
        with open(arquivo, "rb") as f:
            for parte in iter(lambda: f.read(1 << 20), b""):
                h.update(parte)
    except OSError:
        return None
    return h.hexdigest()


def medir_volume_guardando(arquivo: Path, alvo: float = -14.0, tp: float = -1.5, lra: float = 11.0) -> dict | None:
    """medir_volume com a medida guardada ao lado do arquivo (`<nome>_volume.json`). A prévia e a final de uma
    versão usam a mesma mixagem, byte a byte: a final (e cada prévia refeita só por causa do visual) aproveita a
    medida em vez de medir de novo. A chave é o conteúdo do áudio mais o alvo: som diferente, medida nova."""
    arquivo = Path(arquivo)
    guardado = arquivo.with_name(arquivo.stem + "_volume.json")
    marca = _impressao(arquivo)
    chave = [marca, float(alvo), float(tp), float(lra)]
    if marca:
        try:
            d = json.loads(guardado.read_text(encoding="utf-8"))
            m = d.get("medida") if isinstance(d, dict) and d.get("chave") == chave else None
            if isinstance(m, dict) and all(isinstance(m.get(k), (int, float)) and math.isfinite(m[k]) for k in _MEDIDA):
                return {k: float(m[k]) for k in _MEDIDA}
        except (OSError, ValueError):
            pass
    m = medir_volume(arquivo, alvo, tp, lra)
    if m and marca:
        try:
            from .guardar import gravar_texto
            gravar_texto(guardado, json.dumps({"chave": chave, "medida": m}))
        except OSError:
            pass
    return m


def filtro_volume_final(arquivo: Path | None, alvo: float, guardar: bool = False) -> str:
    """Filtro de volume da exportação: loudnorm no alvo de LUFS com teto de pico (config/audio.yaml > exportacao).
    Com dois_passes, mede o arquivo antes e passa as medidas ao loudnorm (ganho exato, linear quando os picos
    deixam); sem medida, o loudnorm de um passo (o de sempre). guardar: a medida fica ao lado do arquivo e é
    reaproveitada enquanto o áudio for o mesmo (a mixagem da versão, em `trabalho/`)."""
    c = cfg_audio().get("exportacao") or {}
    tp = float(c.get("teto_pico_dbtp", -1.0)) - float(c.get("margem_codec_db", 0.5))
    lra = float(c.get("lra", 11))
    um = f"loudnorm=I={float(alvo):g}:TP={tp:g}:LRA={lra:g}"
    if arquivo is None or not c.get("dois_passes", True):
        return um
    m = (medir_volume_guardando if guardar else medir_volume)(Path(arquivo), alvo, tp, lra)
    if not m:
        return um
    return (f"{um}:measured_I={m['lufs']:.2f}:measured_TP={m['pico_dbtp']:.2f}:measured_LRA={m['lra']:.2f}:"
            f"measured_thresh={m['limiar']:.2f}:offset={m['offset']:.2f}:linear=true")
