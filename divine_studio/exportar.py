"""Exportação final: x264 (slow, tune film, aq-mode=3), volume no alvo de LUFS em 2 passes (-14 Reels, -16 TV,
teto -1 dBTP) e teto de tamanho.

Vídeo pronto para o Instagram (H.264 High, yuv420p, 30 fps constantes, cor bt709, +faststart); no Mac usa o
codificador de hardware (h264_videotoolbox) quando existe, com o libx264 como reserva automática; a prévia sai em
resolução menor e preset rápido (config/exportacao.yaml).

Dois caminhos:
  Direto    a final (ou a prévia) é gravada direto dos quadros compostos, numa codificação só (config `direto`).
            É o caminho normal: mais rápido e uma geração a menos. A final que passa do limite de tamanho é
            ajustada em 2 passes, como sempre, só que o 2º passe também sai direto dos quadros (a gravação na
            qualidade cheia já guarda a análise do x264); a prévia leva o teto embutido na taxa (uma passada).
            Com o acelerador, o quadro já vai ao FFmpeg em YUV 4:2:0 bt709 (e no tamanho da prévia), depois de
            uma prova de que a cor sai igual à do caminho de sempre (`yuv_no_app`).
  exportar  master intermediário -> final (com 2 passes quando passa do limite). Fica para a final em HEVC do modo
            alta qualidade e para quem desligar o direto; o progresso real vem do `-progress` do FFmpeg."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import acelera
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


def _audio_args(exp: dict, lufs: float | None = None, master: Path | None = None, guardar: bool = False) -> list:
    """Volume final no alvo de LUFS (-14 Reels, -16 TV) com teto de pico de -1 dBTP: com o master, mede antes e
    aplica o ganho exato (2 passes, config/audio.yaml > exportacao); sem ele, o loudnorm de um passo.
    guardar: a medida fica ao lado do arquivo (a mixagem da versão) e vale enquanto o áudio for o mesmo."""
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
            af = filtro_volume_final(master, alvo, guardar=guardar)
            if chave:
                while len(_VOLUME) >= 16:
                    _VOLUME.pop(next(iter(_VOLUME)), None)
                _VOLUME[chave] = af
    return ["-af", af, "-c:a", a["codec"], "-b:a", a["bitrate"], "-ar", str(a["taxa"])]


_VOLUME: dict = {}


def pode_direto(alta_qualidade: bool = False, rapido: bool = False) -> bool:
    """A regra de quando gravar direto dos quadros (config/exportacao.yaml > direto): sempre, menos na final em
    HEVC do modo alta qualidade (2 passes do x265, que precisam do master)."""
    exp = load("exportacao")
    d = exp.get("direto")
    d = d if isinstance(d, dict) else {"ligado": d is not False}
    if not d.get("ligado", True):
        return False
    if rapido:
        return bool(d.get("previa", True))
    if alta_qualidade and (exp.get("alta_qualidade") or {}).get("final_hevc"):
        return False
    return bool(d.get("final", True))


_PROVA = 2          # muda quando a conta de acelera.para_yuv420 mudar: a prova de cor roda de novo


@lru_cache(maxsize=4)
def _versao_ffmpeg(ffmpeg: str = "ffmpeg") -> str:
    try:
        r = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, timeout=20)
        return (r.stdout.splitlines() or [""])[0].strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _provar_yuv() -> tuple:
    """(ok, motivo). O mesmo quadro de teste (blocos lisos: preto, branco, primárias, dourado e tons de pele) pelos
    dois caminhos: RGB convertido pelo FFmpeg e YUV feito no app. A cor de cada bloco tem de bater (até 2 níveis)
    e o FFmpeg tem de devolver intacto o quadro que já chega em YUV (nada de converter a cor de novo)."""
    from .render import COR_BT709, ENTRADA_BT709
    w, h, lado = 128, 96, 16
    cores = [(0, 0, 0), (255, 255, 255), (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (0, 255, 255),
             (255, 0, 255), (128, 128, 128), (201, 169, 97), (232, 190, 160), (120, 72, 48)]
    rng = np.random.default_rng(7)
    q = np.zeros((h, w, 3), np.uint8)
    k = 0
    for y in range(0, h, lado):
        for x in range(0, w, lado):
            q[y:y + lado, x:x + lado] = cores[k] if k < len(cores) else rng.integers(0, 256, 3)
            k += 1
    meu = acelera.para_yuv420(q)
    if meu is None:
        return False, "sem o acelerador"

    def ffmpeg(entrada: list, dados: bytes, saida: list) -> bytes:
        r = subprocess.run(["ffmpeg", "-v", "error", *entrada, "-i", "-", *saida, "-frames:v", "1", "-f", "rawvideo", "-"],
                           input=dados, capture_output=True, timeout=30)
        if r.returncode != 0:
            raise OSError((r.stderr or b"").decode("utf-8", "replace").strip()[-200:] or "ffmpeg parou com erro")
        return r.stdout
    marcas = ["-pix_fmt", "yuv420p", *COR_BT709[2:]]
    try:
        ref = ffmpeg(["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}"], q.tobytes(), [*COR_BT709[:2], *marcas])
        volta = ffmpeg(["-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w}x{h}", *ENTRADA_BT709], meu.tobytes(), marcas)
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"o FFmpeg não aceitou o teste ({e})"
    if len(ref) != meu.size or len(volta) != meu.size:
        return False, "tamanho do quadro de teste diferente"
    if volta != meu.tobytes():
        return False, "o FFmpeg alterou o quadro que já chegou em YUV"
    ref = np.frombuffer(ref, np.uint8).astype(np.int16)
    dif = np.abs(ref - meu.astype(np.int16))
    n = w * h
    planos = [(dif[:n].reshape(h, w), lado, 4), (dif[n:n + n // 4].reshape(h // 2, w // 2), lado // 2, 2),
              (dif[n + n // 4:].reshape(h // 2, w // 2), lado // 2, 2)]
    pior = 0
    # só o miolo de cada bloco: na borda entra o filtro de croma de cada um (o do FFmpeg é mais largo na vertical),
    # e o que a prova confere é a cor (matriz e faixa), não o filtro
    for plano, passo, borda in planos:
        for y in range(0, plano.shape[0], passo):
            for x in range(0, plano.shape[1], passo):
                pior = max(pior, int(plano[y + borda:y + passo - borda, x + borda:x + passo - borda].max()))
    if pior > 2:
        return False, f"cor diferente da do FFmpeg ({pior} níveis)"
    return True, f"cor igual à do FFmpeg (diferença máxima de {pior} nível(is))"


@lru_cache(maxsize=1)
def yuv_no_app() -> bool:
    """Os quadros podem ir ao FFmpeg já em YUV 4:2:0 bt709, convertidos no app (acelera.para_yuv420)?

    Só com o OpenCV, com a regra ligada (config/exportacao.yaml > direto > yuv) e depois da prova de cor
    (`_provar_yuv`), feita uma vez por versão do FFmpeg e do acelerador e guardada na pasta temporária do sistema.
    Desligar à mão: variável DIVINE_SEM_YUV=1 ou `yuv: nao` na regra."""
    d = load("exportacao").get("direto")
    modo = str((d if isinstance(d, dict) else {}).get("yuv", "auto")).lower()
    if modo in ("nao", "não", "false", "off", "nunca") or os.environ.get("DIVINE_SEM_YUV") == "1":
        return False
    if not acelera.tem_opencv():
        return False
    chave = hashlib.sha1(f"{_versao_ffmpeg()}|{acelera.motor()}|{np.__version__}|{_PROVA}".encode()).hexdigest()[:16]
    arq = Path(tempfile.gettempdir()) / f"divine_studio_prova_yuv_{chave}.json"
    try:
        return bool(json.loads(arq.read_text(encoding="utf-8"))["ok"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        ok, motivo = _provar_yuv()
    except Exception as e:                       # qualquer surpresa na prova: fica o caminho de sempre
        ok, motivo = False, f"{type(e).__name__}: {e}"
    if not ok:
        print(f"  aviso: conversão de cor rápida desligada ({motivo}); o FFmpeg converte, como sempre", flush=True)
    try:
        arq.write_text(json.dumps({"ok": ok, "motivo": motivo, "ffmpeg": _versao_ffmpeg()}, ensure_ascii=False),
                       encoding="utf-8")
    except OSError:
        pass
    return ok


class Direto:
    """A final (ou a prévia) gravada direto dos quadros compostos: uma codificação só, sem master no meio.

    Limite de tamanho (limite_mb), regra `direto > final_no_limite` em config/exportacao.yaml:
      dois_passes  (padrão da final) grava na qualidade da regra (crf), guardando a análise do x264 (o arquivo sai
                   idêntico, no mesmo tempo); só se ele passar do limite, o laço roda de novo e grava o 2º passe no
                   tamanho exato, direto dos quadros. É o 2 passes que o app sempre fez, agora de primeira geração:
                   a melhor imagem que cabe no limite, porque o 2º passe sabe onde o vídeo é mais difícil e guarda
                   mais bits para esses trechos;
      teto         (a prévia, sempre; a final, se a regra pedir) o limite vai embutido na taxa máxima e o vídeo sai
                   numa passada só. Em vídeo de dificuldade uniforme dá a mesma qualidade dos 2 passes; em vídeo com
                   trechos calmos e agitados, os agitados perdem, porque uma passada não sabe o que vem depois.
    No Mac tenta o codificador de hardware; se ele falhar ou passar do limite, o laço roda de novo no libx264.
    tamanho (largura, altura) do quadro composto: com ele (e o acelerador aprovado na prova de cor) o quadro já
    vai ao FFmpeg em YUV 4:2:0, do tamanho da saída."""

    def __init__(self, saida: Path, mix_wav: Path, duracao: float, limite_mb: float | None = None,
                 rapido: bool = False, tv: bool = False, tamanho: tuple | None = None):
        exp = load("exportacao")
        self.tamanho = (int(tamanho[0]), int(tamanho[1])) if tamanho else None
        self.exp, self.v = exp, dict(exp["video"])
        self.previa = dict(exp.get("previa") or {"largura": 720, "preset": "superfast", "crf": 23}) if rapido else None
        self.fps = int(exp.get("fps", 30))
        self.limite = float(limite_mb if limite_mb is not None else exp.get("limite_mb", 0) or 0)
        self.duracao = float(duracao or 0)
        self.final = Path(saida)
        self.final.parent.mkdir(parents=True, exist_ok=True)
        self.tmp = self.final.with_name(f".tmp_{self.final.name}")   # nunca um mp4 cortado com nome de final
        nome = codificador_h264(self.v)
        self.hw = nome if nome != "libx264" else None
        self.audio = _audio_args(exp, exp["audio"].get("lufs_tv", -16) if tv else None, mix_wav, guardar=True)
        d = exp.get("direto") if isinstance(exp.get("direto"), dict) else {}
        # prévia: sempre uma passada (é para assistir); final: a regra (2 passes só quando passa do limite)
        self.teto_embutido = bool(rapido) or str(d.get("final_no_limite", "dois_passes")).lower() == "teto"
        self.janela_s = max(0.5, float(d.get("janela_s", 2.0)))     # folga da taxa (bufsize) em segundos
        self.margem = min(0.99, max(0.8, float(d.get("margem", 0.97))))
        self._audio_kbps = _kbps(exp["audio"].get("bitrate", "192k"))

    def teto_kbps(self) -> int | None:
        """Taxa máxima de vídeo (com a janela do bufsize) que garante o arquivo abaixo do limite: o total de bits
        nunca passa de taxa x (duração + 0,9 x janela), que é o que o controle de taxa do x264 deixa gastar."""
        if not self.limite or not self.duracao:
            return None
        return max(300, int(self.limite * self.margem * 8000 / (self.duracao + 0.9 * self.janela_s)) - self._audio_kbps)

    def media_kbps(self) -> int | None:
        """Taxa média que cabe no limite (codificador de hardware, que mira a média e não um teto)."""
        if not self.limite or not self.duracao:
            return None
        return int(self.limite * 0.94 * 8000 / self.duracao) - self._audio_kbps

    def entrada_yuv(self) -> tuple | None:
        """(largura, altura) do quadro que o app entrega ao FFmpeg já em YUV 4:2:0 bt709 (na prévia, já reduzido),
        ou None: o quadro vai em RGB e o FFmpeg converte."""
        if not self.tamanho or self.v.get("pix_fmt", "yuv420p") != "yuv420p" or not yuv_no_app():
            return None
        w, h = self.tamanho
        if self.previa:
            larg = int(self.previa.get("largura", 720))
            w, h = larg, acelera.altura_par(larg, w, h)
        return (w, h) if w > 0 and h > 0 and w % 2 == 0 and h % 2 == 0 else None

    def args(self, hardware: bool = True, yuv: bool = False, passe: tuple | None = None) -> list:
        """Opções de saída do FFmpeg (depois das entradas: quadros no cano + mixagem em WAV).
        yuv: os quadros já chegam em YUV 4:2:0 bt709 do tamanho da saída (sem filtro de cor nem de tamanho).
        passe (só no libx264): ("1", registro) grava como sempre e guarda a análise do codificador em `registro`
        (o arquivo sai idêntico); ("2", registro, kbps) grava no bitrate exato, distribuindo os bits pela análise."""
        if hardware and self.hw:
            kbps = int((self.previa or self.v).get("kbps_hardware", 6000 if self.previa else 14000))
            if self.media_kbps():
                kbps = max(1500, min(kbps, self.media_kbps()))
            codec, q = _hardware(self.v, self.hw, kbps)
        else:
            codec, q = _x264(self.v, self.previa)
            teto = self.teto_kbps() if self.teto_embutido else None
            if teto:                                   # qualidade da regra, com a taxa máxima que cabe no limite
                q = [*q, "-maxrate", f"{teto}k", "-bufsize", f"{int(teto * self.janela_s)}k"]
            if passe and passe[0] == "1":              # sem o atalho do 1º passe: é a gravação de verdade
                q = [*q, "-pass", "1", "-fastfirstpass", "0", "-passlogfile", str(passe[1])]
            elif passe:
                q = ["-b:v", f"{int(passe[2])}k", "-pass", "2", "-passlogfile", str(passe[1])]
        vf = []
        if not yuv:     # RGB do quadro -> YUV bt709 marcado (e, na prévia, o tamanho menor) numa conta só
            escala = f"scale={int(self.previa.get('largura', 720))}:-2:flags=bilinear:" if self.previa else "scale="
            vf = ["-vf", escala + "out_color_matrix=bt709:out_range=tv,format=" + self.v["pix_fmt"]]
        return [*vf, *codec, *q, "-pix_fmt", self.v["pix_fmt"], "-r", str(self.fps),
                "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
                "-movflags", "+faststart", *self.audio, "-shortest", "-f", "mp4"]

    def gravar(self, render) -> dict:
        """render(opcoes_de_saida, arquivo, entrada_yuv) roda o laço de quadros gravando em `arquivo` e devolve os
        segundos; entrada_yuv é (largura, altura) quando o quadro deve ir já em YUV 4:2:0, ou None (RGB).
        Devolve {arquivo, mb, dois_passes, segundos, codificador}."""
        from .render import FalhaNoCodificador
        seg, usado, mb, ent_usada = 0.0, "libx264", 0.0, None
        yuv = self.entrada_yuv()
        tentativas = ([("hardware", yuv)] if self.hw else []) + [("libx264", yuv)]
        if yuv:                                         # reserva: o caminho de sempre, com a cor pelo FFmpeg
            tentativas.append(("libx264", None))
        # final com limite (regra dois_passes): a gravação na qualidade cheia já guarda a análise do x264; se o
        # arquivo passar do limite, o 2º passe sai direto dos quadros, sem recodificar arquivo nenhum
        com_analise = bool(self.limite) and not self.teto_embutido and self.v.get("codec") == "libx264"
        with tempfile.TemporaryDirectory() as pasta:
            registro = os.path.join(pasta, "passe") if com_analise else None
            for k, (modo, ent) in enumerate(tentativas):
                hw = modo == "hardware"
                passe = ("1", registro) if registro and not hw else None
                try:
                    seg += float(render(self.args(hardware=hw, yuv=bool(ent), passe=passe), self.tmp, ent) or 0)
                except FalhaNoCodificador as e:
                    self.tmp.unlink(missing_ok=True)
                    if k == len(tentativas) - 1:
                        raise
                    print(f"  aviso: o codificador de hardware ({self.hw}) falhou; refazendo no libx264 ({e})" if hw else
                          f"  aviso: a gravação parou; refazendo pelo caminho de reserva ({e})", flush=True)
                    continue
                mb = self.tmp.stat().st_size / 1e6
                usado, ent_usada = (self.hw if hw else "libx264"), ent
                if hw and self.limite and mb > self.limite:
                    print(f"  aviso: pelo hardware o arquivo passou do limite ({mb:.1f} MB > {self.limite:g} MB); "
                          "refazendo no libx264", flush=True)
                    continue
                break
            dois = False
            if self.limite and mb > self.limite:       # final: o ajuste da regra; com o teto embutido, só uma rede
                try:
                    mb, mais = self._caber(mb, render, ent_usada, registro if usado == "libx264" else None)
                except BaseException:                  # o ajuste parou: nada pela metade fica na pasta de saída
                    self.tmp.unlink(missing_ok=True)
                    self.tmp.with_name(f".tmp2_{self.final.name}").unlink(missing_ok=True)
                    raise
                seg += mais
                dois = True
        os.replace(self.tmp, self.final)
        return {"arquivo": str(self.final), "mb": round(mb, 1), "dois_passes": dois, "segundos": seg,
                "codificador": usado}

    def _alvo(self) -> tuple:
        """(kbps de vídeo, MB do arquivo todo, MB do áudio) que cabem no limite com a folga de sempre (6%)."""
        dur = probe(self.tmp)["duracao"] or self.duracao or 1
        alvo_mb = self.limite * 0.94
        return max(300, int(alvo_mb * 8000 / dur) - self._audio_kbps), alvo_mb, self._audio_kbps * dur / 8000

    @staticmethod
    def _corrigir(kbps: int, saiu_mb: float, alvo_mb: float, audio_mb: float) -> int:
        """O 2º passe ainda passou do limite por pouco: a mesma análise, com a taxa na proporção do que passou."""
        return max(300, int(kbps * max(0.05, alvo_mb - audio_mb) / max(0.05, saiu_mb - audio_mb)))

    def _caber(self, mb: float, render, ent, registro) -> tuple:
        """O arquivo saiu acima do limite. Devolve (MB do arquivo ajustado, segundos de laço a mais)."""
        from .render import FalhaNoCodificador
        if registro and os.path.exists(f"{registro}-0.log"):
            try:
                return self._segundo_passe(mb, render, ent, registro)
            except FalhaNoCodificador as e:
                self.tmp.with_name(f".tmp2_{self.final.name}").unlink(missing_ok=True)
                print(f"  aviso: o ajuste direto dos quadros parou ({e}); ajustando a partir do arquivo já gravado",
                      flush=True)
        return self._apertar(mb), 0.0

    def _segundo_passe(self, mb: float, render, ent, registro: str) -> tuple:
        """2º passe direto dos quadros: o laço roda de novo e o x264 grava no bitrate exato, distribuindo os bits
        pela análise que a gravação na qualidade cheia guardou. A imagem ajustada continua de primeira geração.
        Se ainda passar por pouco (vídeo muito curto ou muito difícil), repete com a taxa corrigida."""
        kbps, alvo_mb, audio_mb = self._alvo()
        print(f"  • {mb:.1f} MB na qualidade cheia, acima do limite de {self.limite:g} MB: ajustando o tamanho em "
              f"2 passes ({kbps} kbps), direto dos quadros", flush=True)
        dois, seg = self.tmp.with_name(f".tmp2_{self.final.name}"), 0.0
        for tentativa in range(3):
            seg += float(render(self.args(hardware=False, yuv=bool(ent), passe=("2", registro, kbps)), dois, ent) or 0)
            saiu = dois.stat().st_size / 1e6
            if saiu <= self.limite or kbps <= 300 or tentativa == 2:
                break
            kbps = self._corrigir(kbps, saiu, alvo_mb, audio_mb)
            print(f"  • {saiu:.2f} MB, ainda acima do limite: refazendo o 2º passe em {kbps} kbps", flush=True)
        os.replace(dois, self.tmp)
        return self.tmp.stat().st_size / 1e6, seg

    def _apertar(self, mb: float = 0.0) -> float:
        """Rede para quando não há análise guardada (prévia ou final com o teto embutido que mesmo assim passou do
        limite, ou o 2º passe direto que parou): recodifica o vídeo em 2 passes no bitrate exato a partir do arquivo
        que acabou de ser gravado (áudio copiado, que já está no volume certo). Se ainda passar por pouco, refaz só
        o 2º passe com a taxa corrigida."""
        kbps, alvo_mb, audio_mb = self._alvo()
        codec, _ = _x264(self.v, self.previa)
        comum = ["-pix_fmt", self.v["pix_fmt"], "-r", str(self.fps), "-color_primaries", "bt709", "-color_trc", "bt709",
                 "-colorspace", "bt709", "-color_range", "tv", "-movflags", "+faststart"]
        print(f"  aviso: arquivo acima do limite ({mb:.1f} MB > {self.limite:g} MB); ajustando em 2 passes para "
              f"{kbps} kbps a partir do arquivo gravado", flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "passe")
            _rodar_simples(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(self.tmp), *codec,
                            "-pass", "1", "-passlogfile", log, "-b:v", f"{kbps}k", *comum, "-an", "-f", "mp4", os.devnull])
            dois = self.tmp.with_name(f".tmp2_{self.final.name}")
            for tentativa in range(3):
                _rodar_simples(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(self.tmp), *codec,
                                "-pass", "2", "-passlogfile", log, "-b:v", f"{kbps}k", *comum, "-c:a", "copy",
                                "-f", "mp4", str(dois)])
                saiu = dois.stat().st_size / 1e6
                if saiu <= self.limite or kbps <= 300 or tentativa == 2:
                    break
                kbps = self._corrigir(kbps, saiu, alvo_mb, audio_mb)
                print(f"  • {saiu:.2f} MB, ainda acima do limite: refazendo o 2º passe em {kbps} kbps", flush=True)
            os.replace(dois, self.tmp)
        return self.tmp.stat().st_size / 1e6


def _kbps(taxa) -> int:
    """'192k' -> 192."""
    s = str(taxa).strip().lower()
    try:
        return int(float(s[:-1])) if s.endswith("k") else int(float(s) / 1000)
    except ValueError:
        return 192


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


def _montar_folha(ims: list, saida_jpg: Path) -> Path:
    from PIL import Image
    W = sum(i.width for i in ims) + 6 * (len(ims) - 1)
    folha = Image.new("RGB", (W, max(i.height for i in ims)), (255, 255, 255))
    x = 0
    for im in ims:
        folha.paste(im, (x, 0))
        x += im.width + 6
    folha.save(saida_jpg, quality=80)
    return saida_jpg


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
        _montar_folha([Image.open(a).convert("RGB") for a in arqs], saida_jpg)
    return saida_jpg


class FolhaDoLaco:
    """A mesma folha de contato, feita com os quadros que o laço acabou de compor: não abre o vídeo pronto seis
    vezes com o FFmpeg (na final em preset lento, cada busca decodifica desde o quadro-chave anterior).

    `quadro(i, q)` vai em `renderizar(ao_quadro=...)`; `salvar` só vale com a folha `completa()`."""

    def __init__(self, duracao: float, fps: int, n: int = 6, largura: int = 240):
        total = max(1, int(round(float(duracao) * fps)))
        self.n, self.largura = n, largura
        self._alvos: dict = {}
        for k in range(n):
            self._alvos.setdefault(min(total - 1, int(float(duracao) * (k + 0.5) / n * fps)), []).append(k)
        self._ims: dict = {}

    def quadro(self, i: int, q) -> None:
        ks = self._alvos.get(i)
        if not ks:
            return
        from PIL import Image
        h, w = q.shape[:2]
        alt = max(2, acelera.altura_par(self.largura, w, h))
        im = Image.fromarray(q).resize((self.largura, alt), Image.BILINEAR, reducing_gap=3.0)
        for k in ks:
            self._ims[k] = im

    def completa(self) -> bool:
        return len(self._ims) == self.n

    def salvar(self, saida_jpg: Path) -> Path:
        return _montar_folha([self._ims[k] for k in range(self.n)], saida_jpg)
