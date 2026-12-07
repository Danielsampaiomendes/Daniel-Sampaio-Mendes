"""Render: decodifica a base, compõe as camadas quadro a quadro e grava o vídeo.

O laço não espera o disco nem o FFmpeg: uma thread adianta a leitura dos quadros da base e outra entrega os quadros
prontos ao codificador, enquanto o laço compõe o quadro seguinte. O codificador pode ser o master intermediário
(caminho antigo, usado na final em HEVC) ou a própria final/prévia (exportar.Direto: uma codificação só)."""
from __future__ import annotations

import queue
import subprocess
import threading
import time
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import acelera
from .anim import clamp, ease_in_out
from .compositor import desfocado_escuro, pintar_camadas
from .config import cor, load


def matriz_de_cor(arquivo: Path) -> str:
    """Matriz YUV do vídeo: bt601 só quando ele diz que é (SD antigo); sem marca, bt709 (padrão do vídeo HD)."""
    try:
        st = Path(arquivo).stat()
        return _matriz(str(arquivo), st.st_mtime_ns, st.st_size)
    except OSError:
        return "bt709"


@lru_cache(maxsize=64)
def _matriz(arquivo: str, _mtime: int, _tam: int) -> str:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_space",
                            "-of", "default=nw=1:nk=1", arquivo], capture_output=True, text=True, timeout=30)
        cs = r.stdout.strip().lower()
    except (OSError, subprocess.SubprocessError):
        cs = ""
    return "bt601" if cs in ("bt470bg", "smpte170m", "bt601") else "bt709"


# RGB do quadro composto -> YUV bt709 marcado (o Instagram e os players leem a cor certa, inclusive o dourado da marca)
COR_BT709 = ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-color_primaries", "bt709",
             "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv"]


# quadro que já chega em YUV bt709 de faixa limitada: marcado na entrada, o FFmpeg não mexe na cor
ENTRADA_BT709 = ["-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]


class FalhaNoCodificador(SystemExit):
    """O FFmpeg que grava o vídeo parou no meio (codificador de hardware indisponível, disco cheio...)."""


class _Leitor:
    """Decodifica um vídeo quadro a quadro (segura o último quadro quando acaba). fps: reamostra (storyboard).
    A conversão para RGB usa a mesma matriz (bt709) com que o vídeo é gravado: a cor volta igual.
    adiantar: quantos quadros uma thread lê na frente do laço (0 = lê na hora, sem thread)."""

    def __init__(self, arquivo: Path, w: int, h: int, fps: float | None = None, adiantar: int = 0):
        self.w, self.h = w, h
        filtro = ["-vf", (f"fps={fps}," if fps else "") + f"scale=in_color_matrix={matriz_de_cor(arquivo)},format=rgb24"]
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(arquivo), *filtro, "-f", "rawvideo",
                                   "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.ultimo = None                      # o último quadro ENTREGUE ao laço (não o último lido na frente)
        self._fila = self._thread = None
        self._parar = self._acabou = False
        if adiantar > 0:
            self._fila = queue.Queue(maxsize=int(adiantar))
            self._thread = threading.Thread(target=self._adiantar, daemon=True)
            self._thread.start()

    def _um(self):
        """Um quadro lido direto para a memória dele (sem cópia no meio). Cada quadro é uma matriz nova: um efeito
        pode guardar o quadro (congelar) sem que o seguinte passe por cima."""
        p = self.p
        if not p:
            return None
        q = np.empty((self.h, self.w, 3), np.uint8)
        destino = memoryview(q.reshape(-1))
        lido, total = 0, destino.nbytes
        try:
            while lido < total:
                n = p.stdout.readinto(destino[lido:])
                if not n:
                    return None
                lido += n
        except (OSError, ValueError):           # leitor fechado no meio (fim do render)
            return None
        return q

    def _adiantar(self):
        while not self._parar:
            q = self._um()
            while not self._parar:
                try:
                    self._fila.put(q, timeout=0.2)
                    break
                except queue.Full:
                    pass
            if q is None:
                return

    def ler(self):
        if self._fila is None:
            q = self._um()
        elif self._acabou:
            q = None
        else:
            q = self._fila.get()
            self._acabou = q is None
        if q is not None:
            self.ultimo = q
        return q

    def fechar(self):
        self._parar = True
        if self.p:
            self.p.kill()
            if self._thread is not None:
                self._thread.join(timeout=5)
            self.p.stdout.close()
            self.p.wait()
            self.p = None


class _Gravador:
    """Entrega os quadros prontos ao codificador numa thread: o laço já compõe o seguinte enquanto o FFmpeg lê.
    Um quadro entregue não pode mais ser alterado (o laço cria um quadro novo a cada volta).
    folga: quantos quadros prontos podem esperar na fila (0 = sem thread, grava na hora).
    converter: quadro RGB -> bytes que o FFmpeg espera (YUV 4:2:0 feito no app); roda nesta mesma thread."""

    def __init__(self, proc, folga: int = 3, converter=None):
        self.p = proc
        self.erro = None
        self._converter = converter
        self._fila = self._thread = None
        if int(folga) > 0:
            self._fila = queue.Queue(maxsize=int(folga))
            self._thread = threading.Thread(target=self._rodar, daemon=True)
            self._thread.start()

    def _escrever(self, q) -> None:
        if self._converter is not None:
            q = self._converter(q)
        self.p.stdin.write(q if q.flags.c_contiguous else np.ascontiguousarray(q))

    def _rodar(self):
        try:
            while True:
                q = self._fila.get()
                if q is None:
                    return
                self._escrever(q)
        except Exception as e:                  # cano quebrado (o codificador parou) ou conversão com problema
            self.erro = e
            while self._fila.get() is not None:  # esvazia para o laço não ficar preso
                pass

    def gravar(self, quadro) -> None:
        if self._fila is None:
            try:
                self._escrever(quadro)
            except Exception as e:
                self.erro = e
        if self.erro is not None:
            raise FalhaNoCodificador(f"O codificador parou no meio do vídeo ({type(self.erro).__name__})")
        if self._fila is not None:
            self._fila.put(quadro)

    def fechar(self) -> int:
        """Espera o que falta ser gravado, fecha o cano e devolve o código de saída do FFmpeg."""
        if self._fila is not None:
            self._fila.put(None)
            self._thread.join()
        try:
            self.p.stdin.close()
        except OSError:
            pass
        return self.p.wait()

    def abortar(self) -> None:
        """O laço parou com erro: derruba o FFmpeg (a escrita presa solta na hora) e encerra a thread."""
        try:
            self.p.kill()
        except OSError:
            pass
        if self._fila is not None:
            self._fila.put(None)
            self._thread.join(timeout=5)
        try:
            self.p.stdin.close()
        except (OSError, ValueError):
            pass
        self.p.wait()


def memoria_gb() -> float | None:
    """Memória RAM do computador, em GB (None quando o sistema não informa)."""
    import os
    try:
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2 ** 30
    except (ValueError, OSError, AttributeError):
        return None


def versoes_em_paralelo(n_versoes: int) -> int:
    """Quantas versões renderizam juntas (config/exportacao.yaml > paralelo): limite pelos núcleos e pela memória.
    Cada versão ocupa mais de um núcleo (laço, leitura e gravação), então juntas elas rendem mais que em fila:
    4 prévias num computador de 4 núcleos saíram em 49 s juntas, contra 60 s de duas em duas."""
    import os
    cfg = load("exportacao").get("paralelo") or {}
    por_versao = max(1, int(cfg.get("nucleos_por_versao", 1)))
    n = min(int(n_versoes), int(cfg.get("max_versoes", 4)), (os.cpu_count() or 2) // por_versao)
    mem, por_gb = memoria_gb(), float(cfg.get("memoria_por_versao_gb", 1.6) or 0)
    if mem and por_gb > 0:                       # sem memória para todas, o computador trava no disco: menos de cada vez
        # + 0,15: o sistema informa um pouco menos que a memória de fábrica (8 GB aparecem como 7,7)
        n = min(n, int(mem * float(cfg.get("fracao_da_memoria", 0.6)) / por_gb + 0.15))
    return max(1, n)


class Progresso:
    """Porcentagem real de uma versão (quadros do render + `-progress` do FFmpeg na exportação), impressa como
    "  progresso V1: 42%": o painel lê essas linhas e mostra a porcentagem da tarefa (campo `porcentagem`)."""

    def __init__(self, nome: str, rapido: bool = False, direto: bool = False):
        cfg = load("exportacao").get("progresso") or {}
        self.nome = nome
        # direto: o render já grava a final (ou a prévia); não há exportação depois, a porcentagem é só dos quadros.
        # Ela para em 99% até o arquivo ficar pronto: a final que passa do limite ainda é ajustada em 2 passes
        self.peso = 1.0 if direto else \
            float(cfg.get("peso_render_previa" if rapido else "peso_render_final", 0.9 if rapido else 0.7))
        self.teto_render = 0.99 if direto else 1.0
        self.passo = max(1, int(cfg.get("passo", 2)))
        self.ultimo = -1

    def render(self, frac: float) -> None:
        self._mostrar(min(frac * self.peso, self.teto_render))

    def exportar(self, frac: float) -> None:
        self._mostrar(self.peso + frac * (1 - self.peso))

    def _mostrar(self, frac: float) -> None:
        pct = int(max(0, min(100, frac * 100)))
        if pct >= self.ultimo + self.passo or (pct == 100 and self.ultimo < 100) or self.ultimo < 0:
            self.ultimo = pct
            print(f"  progresso {self.nome}: {pct}%", flush=True)


def _efeitos(plano, quadro, t):
    """Efeitos de quadro na ordem; um efeito com problema sai do plano e o vídeo segue.
    Devolve sempre um quadro novo, que pode receber as camadas por cima: o quadro que entrou (o do leitor) fica
    limpo, do jeito que veio do vídeo, para ser segurado quando a base acaba."""
    entrada = quadro
    for k, ef in enumerate(plano.efeitos_quadro):
        if ef is None:
            continue
        try:
            r = ef(quadro, t)
            if r is None or r.shape != quadro.shape:
                raise ValueError(f"quadro de tamanho {None if r is None else r.shape}")
            quadro = r
        except Exception as e:                  # um efeito com problema não derruba a prévia inteira
            nome = getattr(ef, "__qualname__", "efeito").split(".")[0]
            print(f"  aviso: efeito {nome} falhou em {t:.1f}s ({type(e).__name__}: {e}); seguindo sem ele", flush=True)
            plano.efeitos_quadro[k] = None
    if quadro is entrada or not quadro.flags.writeable or np.may_share_memory(quadro, entrada):
        return quadro.copy()
    return quadro


def _compor(quadro, ext, plano, t, W, fps, fundo_de):
    """Do quadro com efeitos ao quadro final: moldura, fundo do fechamento, camadas, barra e escurecer do fim.
    fundo_de(quadro) devolve o fundo desfocado do fechamento. É a mesma conta no render e no storyboard."""
    pref = load("preferencias")
    total = plano.duracao_total
    ini_f = plano.inicio_fechamento
    if plano.moldura is not None:
        quadro = plano.moldura(quadro, ext, t)
    if t >= ini_f:
        a = ease_in_out(clamp((t - ini_f) / 0.6))
        quadro = acelera.misturar(quadro, fundo_de(quadro), a)       # quadro novo: o fundo guardado fica intacto
    pintar_camadas(plano.camadas, quadro, t)
    if t >= ini_f:
        pintar_camadas(plano.camadas_fechamento, quadro, t)
    if plano.barra_progresso:
        larg = int(W * min(1.0, (t + 1 / fps) / total))
        quadro[0:int(pref["progresso"]["altura_px"]), 0:larg] = np.array(cor(pref["progresso"]["cor"]), dtype=np.uint8)
    escurecer = float(pref["fechamento"]["escurecer_final_s"])
    if t > total - escurecer:
        k = 1 - ease_in_out(clamp((t - (total - escurecer)) / escurecer))
        quadro = acelera.ganho(quadro, k)
    return quadro


def renderizar(base: Path, plano, W: int, H: int, fps: int, mix_wav: Path, saida: Path,
               duracao_base: float, base_tamanho: tuple | None = None, extras: list | None = None,
               rapido: bool = False, ao_progresso=None, codificador: list | None = None,
               ao_quadro=None, entrada_yuv: tuple | None = None) -> float:
    """extras: [(arquivo, w, h)] decodificados junto (React); a moldura do plano compõe o quadro final.
    rapido: master da prévia em preset mais leve (config `previa.preset_master`); ao_progresso(fração 0..1).
    codificador: opções de saída do FFmpeg para gravar direto a final ou a prévia (exportar.Direto); sem isso,
    grava o master intermediário (x264 crf 12 + áudio PCM). ao_quadro(i, quadro): olha o quadro pronto (sem mudar).
    entrada_yuv (largura, altura): o quadro vai ao FFmpeg já em YUV 4:2:0 bt709 desse tamanho, convertido aqui
    (acelera.para_yuv420); o `codificador` então não leva o filtro de cor. Sem isso, vai em RGB."""
    total = plano.duracao_total
    n = int(round(total * fps))
    nbase = int(duracao_base * fps)
    bw, bh = base_tamanho or (W, H)
    from .ingest import com_threads
    exp = load("exportacao")
    lac = exp.get("laco") or {}
    adiantar, folga = int(lac.get("quadros_adiantados", 3)), int(lac.get("quadros_na_fila", 3))
    if codificador is None:
        preset = str((exp.get("previa") or {}).get("preset_master", "ultrafast")) if rapido else \
            str(exp.get("master", {}).get("preset", "veryfast"))
        codificador = [*COR_BT709, "-c:v", "libx264", "-preset", preset, "-crf", "12", "-pix_fmt", "yuv420p",
                       "-c:a", "pcm_s16le", "-shortest"]
    converter = None
    entrada = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps)]
    if entrada_yuv:
        ew, eh = int(entrada_yuv[0]), int(entrada_yuv[1])
        entrada = ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{ew}x{eh}", "-r", str(fps), *ENTRADA_BT709]

        def converter(q, ew=ew, eh=eh, rasc={}):     # rasc: a memória da conversão, reaproveitada a cada quadro
            return acelera.para_yuv420(q, ew, eh, rasc)
    dec = _Leitor(base, bw, bh, adiantar=adiantar)
    outros = [_Leitor(a, w, h, adiantar=adiantar) for a, w, h in (extras or [])]
    enc = subprocess.Popen(com_threads(["ffmpeg", "-y", "-v", "error", *entrada, "-i", "-", "-i", str(mix_wav),
                                        "-map", "0:v", "-map", "1:a", *codificador, str(saida)]),
                           stdin=subprocess.PIPE)
    grav = _Gravador(enc, folga, converter)
    fech = {"fundo": None}
    t_ini = time.time()
    passo_prog = max(1, n // 100)
    ok = False
    try:
        for i in range(n):
            if ao_progresso is not None and i % passo_prog == 0:
                ao_progresso(i / max(1, n))
            t = i / fps
            quadro = _ler(dec, bw, bh) if i < nbase else None
            if quadro is None:
                quadro = dec.ultimo if dec.ultimo is not None else np.zeros((bh, bw, 3), np.uint8)
            ext = [_ler(o, o.w, o.h, segurar=True) for o in outros]
            quadro = _efeitos(plano, quadro, t)

            def fundo_de(q, i=i):                    # depois da base, o fundo fica parado no último quadro
                if i < nbase or fech["fundo"] is None:
                    f = desfocado_escuro(q)
                    if i >= nbase - 1:
                        fech["fundo"] = f
                    return f
                return fech["fundo"]
            quadro = _compor(quadro, ext, plano, t, W, fps, fundo_de)
            if ao_quadro is not None:
                ao_quadro(i, quadro)
            grav.gravar(quadro)
            if i and i % (fps * 5) == 0:
                print(f"    {t:5.1f}s / {total:.1f}s", flush=True)
        ok = True
    finally:
        codigo = grav.fechar() if ok else grav.abortar()
        for d in [dec] + outros:
            d.fechar()
    if codigo != 0 or grav.erro is not None:
        raise FalhaNoCodificador("Falha ao gravar o vídeo (o FFmpeg parou com erro; veja a mensagem dele acima)")
    if ao_progresso is not None:
        ao_progresso(1.0)
    return time.time() - t_ini


def _ler(leitor, w, h, segurar=False):
    q = leitor.ler()
    if q is None and segurar:
        return leitor.ultimo if leitor.ultimo is not None else np.zeros((h, w, 3), np.uint8)
    return q


def quadros_em(base: Path, plano, tempos: list, W: int, H: int, duracao_base: float,
               base_tamanho: tuple | None = None, extras: list | None = None, amostra: float = 10.0,
               fps: int | None = None) -> dict:
    """A edição final em alguns instantes, sem renderizar o vídeo (storyboard).

    Lê a base no fps do vídeo e passa pelos efeitos de quadro na ordem, a `amostra` quadros por segundo (efeitos
    que guardam estado, como o congelar, veem a mesma sequência do render); compõe as camadas só nos quadros
    pedidos, com a mesma função do render. Devolve {t pedido: quadro RGB}."""
    fps = int(fps or load("exportacao")["fps"])
    alvos = {}
    for t in tempos:
        alvos.setdefault(int(round(float(t) * fps)), []).append(round(float(t), 3))
    if not alvos:
        return {}
    ultimo = max(alvos)
    passo = max(1, int(round(fps / float(amostra))))
    bw, bh = base_tamanho or (W, H)
    dec = _Leitor(base, bw, bh)
    outros = [_Leitor(a, w, h) for a, w, h in (extras or [])]
    nbase = int(duracao_base * fps)
    out = {}
    fundo = {"fim": None}
    try:
        for i in range(ultimo + 1):
            t = i / fps
            quadro = _ler(dec, bw, bh) if i < nbase else None
            if quadro is None:
                quadro = dec.ultimo if dec.ultimo is not None else np.zeros((bh, bw, 3), np.uint8)
            ext = [_ler(o, o.w, o.h, segurar=True) for o in outros]
            if i not in alvos:
                if i % passo == 0:                         # mantém os efeitos com estado na mesma sequência
                    _efeitos(plano, quadro, t)
                continue
            q = _efeitos(plano, quadro, t)

            def fundo_de(x, i=i):
                if i < nbase or fundo["fim"] is None:
                    f = desfocado_escuro(x)
                    if i >= nbase - 1:
                        fundo["fim"] = f
                    return f
                return fundo["fim"]
            final = _compor(q, [e.copy() for e in ext], plano, t, W, fps, fundo_de)
            for tk in alvos[i]:
                out[tk] = final
    finally:
        for d in [dec] + outros:
            d.fechar()
    return out
