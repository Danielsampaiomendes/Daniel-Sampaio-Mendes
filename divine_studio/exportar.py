"""Exportação final: x264 (slow, tune film, aq-mode=3), volume no alvo de LUFS em 2 passes (-14 Reels, -16 TV,
teto -1 dBTP) e teto de tamanho em 2 passes.

Vídeo pronto para o Instagram (H.264 High, yuv420p, 30 fps constantes, cor bt709, +faststart); no Mac usa o
codificador de hardware (h264_videotoolbox) quando existe, com o libx264 como reserva automática; a prévia sai em
resolução menor e preset rápido; o progresso real vem do `-progress` do FFmpeg (config/exportacao.yaml)."""
from __future__ import annotations

import os
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

from .config import load
from .ingest import com_threads, probe
from .ingest import rodar as _rodar_simples


@lru_cache(maxsize=4)
def encoders_ffmpeg(ffmpeg: str = "ffmpeg") -> frozenset:
    """Nomes dos codificadores deste FFmpeg (lista `-encoders`), lida uma vez."""
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return frozenset()
    nomes = set()
    for ln in r.stdout.splitlines():
        partes = ln.split()
        if len(partes) >= 2 and len(partes[0]) == 6 and partes[0][0] in "VAS" and not partes[1].startswith("="):
            nomes.add(partes[1])
    return frozenset(nomes)


def codificador_h264(cfg_video: dict | None = None) -> str:
    """h264_videotoolbox quando este FFmpeg tem (Mac) e a regra deixa (video.hardware: auto); senão libx264."""
    v = cfg_video if cfg_video is not None else load("exportacao")["video"]
    modo = str(v.get("hardware", "auto")).lower()
    if modo in ("nao", "não", "false", "off", "nunca"):
        return "libx264"
    hw = str(v.get("codec_hardware", "h264_videotoolbox"))
    return hw if hw in encoders_ffmpeg() else "libx264"


def _instagram(v: dict, fps: int, previa: dict | None) -> list:
    """Parte comum do vídeo: yuv420p, fps constante, cor bt709 marcada e moov no início (+faststart)."""
    vf = []
    if previa:                                            # prévia: menor e mais leve (a final não passa aqui)
        vf = ["-vf", f"scale={int(previa.get('largura', 720))}:-2:flags=bilinear"]
    return [*vf, "-pix_fmt", v["pix_fmt"], "-r", str(fps),                # -r de saída: fps constante
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
            "-movflags", "+faststart"]


def _x264(v: dict, previa: dict | None) -> tuple:
    if previa:
        return (["-c:v", "libx264", "-preset", str(previa.get("preset", "superfast")), "-profile:v", "high"],
                ["-crf", str(previa.get("crf", 23))])
    return (["-c:v", v["codec"], "-preset", v["preset"], "-tune", v["tune"], "-profile:v", "high",
             "-x264-params", v["x264_params"]], ["-crf", str(v["crf"])])


def _hardware(v: dict, nome: str, kbps: int) -> tuple:
    return (["-c:v", nome, "-profile:v", "high", "-allow_sw", "1"],
            ["-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.5)}k", "-bufsize", f"{kbps * 2}k"])


def rodar_com_progresso(cmd: list, duracao: float, ao_progresso=None) -> None:
    """Roda o FFmpeg lendo o `-progress` (out_time) e chamando ao_progresso(fração 0..1); erro vira SystemExit."""
    cmd = com_threads(cmd)
    if ao_progresso is None or not duracao:
        _rodar_simples(cmd)
        return
    cmd = [*cmd[:-1], "-progress", "pipe:1", "-nostats", cmd[-1]]
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True)
        ultimo = -1.0
        for ln in proc.stdout:
            chave, _, valor = ln.strip().partition("=")
            if chave in ("out_time_us", "out_time_ms") and valor.strip().lstrip("-").isdigit():
                frac = max(0.0, min(1.0, int(valor) / 1e6 / duracao))   # out_time_ms também vem em microssegundos
                if frac - ultimo >= 0.01:
                    ultimo = frac
                    ao_progresso(frac)
            elif chave == "progress" and valor == "end":
                ao_progresso(1.0)
        proc.wait()
        if proc.returncode != 0:
            err.seek(0)
            raise SystemExit("Erro no FFmpeg:\n" + " ".join(map(str, cmd))[:600] + "\n" + err.read()[-2500:])


def _audio_args(exp: dict, lufs: float | None = None, master: Path | None = None) -> list:
    """Volume final no alvo de LUFS (-14 Reels, -16 TV) com teto de pico de -1 dBTP: com o master, mede antes e
    aplica o ganho exato (2 passes, config/audio.yaml > exportacao); sem ele, o loudnorm de um passo."""
    from .audio import filtro_volume_final
    a = exp["audio"]
    alvo = lufs if lufs is not None else a["lufs_alvo"]
    if master is None:
        af = filtro_volume_final(None, alvo)
    else:                                                # mede uma vez por master (o 2º passe reaproveita)
        try:
            st = Path(master).stat()
            chave = (str(master), st.st_mtime_ns, st.st_size, alvo)
        except OSError:
            chave = None
        af = _VOLUME.get(chave) if chave else None
        if af is None:
            af = filtro_volume_final(master, alvo)
            if chave:
                while len(_VOLUME) >= 16:
                    _VOLUME.pop(next(iter(_VOLUME)), None)
                _VOLUME[chave] = af
    return ["-af", af, "-c:a", a["codec"], "-b:a", a["bitrate"], "-ar", str(a["taxa"])]


_VOLUME: dict = {}


def exportar(master: Path, saida: Path, alta_qualidade: bool = False, limite_mb: float | None = None,
             rapido: bool = False, tv: bool = False, ao_progresso=None) -> dict:
    """rapido=True: prévia (resolução menor e preset rápido, config `previa`); a final não muda com isso.
    ao_progresso(fração 0..1): progresso real lido do FFmpeg (-progress), para o painel mostrar a porcentagem."""
    exp = load("exportacao")
    v = dict(exp["video"])
    previa = dict(exp.get("previa") or {"largura": 720, "preset": "superfast", "crf": 23}) if rapido else None
    fps = int(exp.get("fps", 30))
    limite = float(limite_mb if limite_mb is not None else exp.get("limite_mb", 0) or 0)
    saida.parent.mkdir(parents=True, exist_ok=True)
    final, saida = saida, saida.with_name(f".tmp_{saida.name}")   # nunca deixa um mp4 cortado com nome de final
    dur_master = float(probe(master).get("duracao") or 0)

    codec_x264, q_x264 = _x264(v, previa)
    hw = None
    if alta_qualidade and exp["alta_qualidade"].get("final_hevc") and not previa:
        preset_hevc = exp["alta_qualidade"].get("preset_hevc", "medium")
        codec = ["-c:v", "libx265", "-tag:v", "hvc1", "-preset", preset_hevc, "-x265-params", "log-level=error"]
        q = ["-crf", "20"]
    else:
        codec, q = codec_x264, q_x264
        nome_hw = codificador_h264(v)
        if nome_hw != "libx264":                  # Mac: hardware, no bitrate de qualidade (e abaixo do limite)
            kbps = int((previa or v).get("kbps_hardware", 6000 if previa else 14000))
            if limite and dur_master:
                kbps = max(1500, min(kbps, int((limite * 0.94 * 8000) / dur_master - 192)))
            codec, q = _hardware(v, nome_hw, kbps)
            hw = nome_hw
    comum = _instagram(v, fps, previa)

    def rodar(cmd):                     # o FFmpeg com progresso real; hardware que falha refaz no libx264 sozinho
        try:
            rodar_com_progresso(cmd, dur_master, ao_progresso)
        except SystemExit as e:
            if not hw or hw not in cmd:
                raise
            print(f"  aviso: o codificador de hardware ({hw}) falhou; refazendo no libx264 ({str(e).splitlines()[-1][:160]})",
                  flush=True)
            k = cmd.index(hw) - 1
            n = len(codec) + len(q)
            rodar_com_progresso([*cmd[:k], *codec_x264, *q_x264, *cmd[k + n:]], dur_master, ao_progresso)

    rodar(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(master), *codec, *q, *comum,
           *_audio_args(exp, exp['audio'].get('lufs_tv', -16) if tv else None, master), str(saida)])
    if hw:                               # o 2 passes (teto de tamanho) é sempre no libx264
        codec, q, hw = codec_x264, q_x264, None

    mb = saida.stat().st_size / 1e6
    dois_passes = False
    if limite and mb > limite:
        dur = probe(saida)["duracao"] or 1
        kbps = int((limite * 0.94 * 8000) / dur - 192)
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "passe")
            if "libx265" in codec:
                p1 = [*codec[:-2], "-x265-params", f"pass=1:stats={log}.log:log-level=error"]
                p2 = [*codec[:-2], "-x265-params", f"pass=2:stats={log}.log:log-level=error"]
            else:
                p1 = [*codec, "-pass", "1", "-passlogfile", log]
                p2 = [*codec, "-pass", "2", "-passlogfile", log]
            rodar(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(master), *p1, "-b:v", f"{kbps}k",
                   *comum, "-an", "-f", "mp4", os.devnull])
            dois = saida.with_name(f".tmp2_{final.name}")
            rodar(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(master), *p2, "-b:v", f"{kbps}k",
                   *comum, *_audio_args(exp, exp['audio'].get('lufs_tv', -16) if tv else None, master), str(dois)])
            os.replace(dois, saida)
        mb = saida.stat().st_size / 1e6
        dois_passes = True
    os.replace(saida, final)
    return {"arquivo": str(final), "mb": round(mb, 1), "dois_passes": dois_passes}


def quadros(video: Path, saida_jpg: Path, n: int = 6, largura: int = 240) -> Path:
    """Folha de contato com n quadros espaçados (para conferir rápido)."""
    d = probe(video)["duracao"] or 1
    tempos = [d * (k + 0.5) / n for k in range(n)]
    with tempfile.TemporaryDirectory() as tmp:
        arqs = []
        for k, t in enumerate(tempos):
            a = Path(tmp) / f"q{k}.png"
            subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                            "-vf", f"scale={largura}:-2", str(a)], check=True)
            arqs.append(a)
        from PIL import Image
        ims = [Image.open(a).convert("RGB") for a in arqs]
        W = sum(i.width for i in ims) + 6 * (len(ims) - 1)
        folha = Image.new("RGB", (W, max(i.height for i in ims)), (255, 255, 255))
        x = 0
        for im in ims:
            folha.paste(im, (x, 0))
            x += im.width + 6
        folha.save(saida_jpg, quality=80)
    return saida_jpg
