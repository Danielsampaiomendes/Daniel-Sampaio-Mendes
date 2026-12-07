"""Velocidade e qualidade da exportação: hardware com reserva, final pronta para o Instagram, prévia menor,
progresso real do FFmpeg e versões em paralelo pelo número de núcleos."""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from divine_studio import exportar as exp_mod
from divine_studio import render


def _master(pasta: Path, w: int, h: int, dur: float = 1.0) -> Path:
    arq = pasta / "master.mov"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={w}x{h}:d={dur}:r=30",
                    "-f", "lavfi", "-i", f"sine=f=440:d={dur}", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-shortest", str(arq)], check=True)
    return arq


def _video(arq: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=codec_name,profile,width,height,pix_fmt,r_frame_rate,avg_frame_rate,color_space,"
                        "color_primaries,color_transfer,color_range", "-of", "json", str(arq)],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)["streams"][0]


def _atomos(arq: Path) -> list:
    """Átomos de topo do MP4 na ordem (moov antes de mdat = +faststart)."""
    dados, pos, out = arq.read_bytes(), 0, []
    while pos + 8 <= len(dados):
        tam = int.from_bytes(dados[pos:pos + 4], "big")
        out.append(dados[pos + 4:pos + 8].decode("latin-1"))
        if tam == 1:
            tam = int.from_bytes(dados[pos + 8:pos + 16], "big")
        if tam < 8:
            break
        pos += tam
    return out


def test_detecta_videotoolbox_pela_lista_de_encoders(monkeypatch):
    lista = (" V....D libx264              libx264 H.264\n"
             " V....D h264_videotoolbox    VideoToolbox H.264 Encoder (codec h264)\n"
             " A....D aac                  AAC (Advanced Audio Coding)\n")

    class R:
        stdout = lista
    monkeypatch.setattr(exp_mod.subprocess, "run", lambda *a, **k: R())
    exp_mod.encoders_ffmpeg.cache_clear()
    try:
        assert "h264_videotoolbox" in exp_mod.encoders_ffmpeg()
        assert exp_mod.codificador_h264({"hardware": "auto"}) == "h264_videotoolbox"
        assert exp_mod.codificador_h264({"hardware": "nao"}) == "libx264"
    finally:
        exp_mod.encoders_ffmpeg.cache_clear()


def test_sem_videotoolbox_aqui_usa_libx264():
    exp_mod.encoders_ffmpeg.cache_clear()
    assert "libx264" in exp_mod.encoders_ffmpeg()          # a lista real deste FFmpeg foi lida
    assert "h264_videotoolbox" not in exp_mod.encoders_ffmpeg()
    assert exp_mod.codificador_h264() == "libx264"


def test_final_pronta_para_instagram_e_reserva_libx264(tmp_path, monkeypatch, capsys):
    """Hardware 'presente' que falha (aqui ele não existe): a final refaz no libx264 sozinha e sai no padrão."""
    master = _master(tmp_path, 160, 284)
    monkeypatch.setattr(exp_mod, "codificador_h264", lambda v=None: "h264_videotoolbox")
    fracs = []
    r = exp_mod.exportar(master, tmp_path / "final.mp4", limite_mb=0, ao_progresso=fracs.append)
    assert Path(r["arquivo"]).exists() and not r["dois_passes"]
    assert "refazendo no libx264" in capsys.readouterr().out
    v = _video(Path(r["arquivo"]))
    assert v["codec_name"] == "h264" and v["profile"] == "High" and v["pix_fmt"] == "yuv420p"
    assert v["r_frame_rate"] == "30/1" and v["avg_frame_rate"] == "30/1"
    assert (v["color_space"], v["color_primaries"], v["color_transfer"], v["color_range"]) == \
        ("bt709", "bt709", "bt709", "tv")
    at = _atomos(Path(r["arquivo"]))
    assert at.index("moov") < at.index("mdat")              # +faststart
    assert fracs and fracs[-1] == 1.0 and fracs == sorted(fracs)   # progresso real do -progress, sempre subindo


def test_previa_menor_e_final_no_tamanho_do_formato(tmp_path):
    master = _master(tmp_path, 1080, 1920, dur=0.5)
    prev = exp_mod.exportar(master, tmp_path / "x_PREVIA.mp4", rapido=True, limite_mb=0)
    vp = _video(Path(prev["arquivo"]))
    assert (vp["width"], vp["height"]) == (720, 1280) and vp["profile"] == "High"
    fin = exp_mod.exportar(master, tmp_path / "x.mp4", limite_mb=0)
    vf = _video(Path(fin["arquivo"]))
    assert (vf["width"], vf["height"]) == (1080, 1920) and vf["r_frame_rate"] == "30/1"


def test_cor_do_master_volta_igual(tmp_path):
    """RGB -> master bt709 marcado -> leitor do render: a cor (o dourado da marca) volta praticamente igual."""
    w, h = 64, 64
    quadro = np.zeros((h, w, 3), np.uint8)
    quadro[:, :32] = (201, 169, 97)        # dourado
    quadro[:, 32:] = (30, 90, 200)
    arq = tmp_path / "m.mov"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                          "-r", "30", "-i", "-", *render.COR_BT709, "-c:v", "libx264", "-preset", "ultrafast",
                          "-crf", "0", "-pix_fmt", "yuv420p", str(arq)], stdin=subprocess.PIPE)
    p.communicate(quadro.tobytes() * 3)
    assert p.returncode == 0
    assert _video(arq)["color_space"] == "bt709"
    assert render.matriz_de_cor(arq) == "bt709"
    leitor = render._Leitor(arq, w, h)
    try:
        q = leitor.ler()
    finally:
        leitor.fechar()
    assert q is not None
    assert np.abs(q[8:56, 8:24].astype(int) - (201, 169, 97)).max() <= 4
    assert np.abs(q[8:56, 40:56].astype(int) - (30, 90, 200)).max() <= 4


def test_progresso_da_versao_e_porcentagem_do_painel(capsys):
    from divine_studio.painel import porcentagem_do_log
    pr = render.Progresso("V1", rapido=True)
    for k in range(11):
        pr.render(k / 10)
    for k in range(11):
        pr.exportar(k / 10)
    linhas = [ln for ln in capsys.readouterr().out.splitlines() if "progresso V1" in ln]
    pcts = [int(ln.rsplit(" ", 1)[1].rstrip("%")) for ln in linhas]
    assert pcts[0] == 0 and pcts[-1] == 100 and pcts == sorted(pcts)
    log = "\n".join(["  progresso V1: 0%", "  progresso V2: 0%", "  progresso V3: 0%",
                     "  [V1] progresso V1: 90%", "  [V2] progresso V2: 30%", "  [V1] progresso V1: 100%"])
    assert porcentagem_do_log(log) == 43
    assert porcentagem_do_log("sem nada") is None


def test_progresso_direto_so_chega_a_100_com_o_arquivo_pronto(capsys):
    """Gravando direto dos quadros, o laço para em 99%: os 100% só saem com o arquivo pronto (a final que passa do
    limite ainda é ajustada em 2 passes depois do laço). E a porcentagem nunca volta, mesmo se o laço recomeçar."""
    def pcts():
        return [int(ln.rsplit(" ", 1)[1].rstrip("%")) for ln in capsys.readouterr().out.splitlines() if "progresso V2" in ln]
    pr = render.Progresso("V2", direto=True)
    for k in range(101):
        pr.render(k / 100)
    vistos = pcts()
    assert vistos[0] == 0 and vistos == sorted(vistos) and 99 - pr.passo <= vistos[-1] <= 99
    for k in range(101):                                         # o laço rodou de novo (codificador de reserva)
        pr.render(k / 100)
    assert all(vistos[-1] < p <= 99 for p in pcts())
    pr.exportar(1.0)
    assert pcts() == [100]
    pr.exportar(1.0)
    assert pcts() == []                                          # e não repete


@pytest.mark.parametrize("nucleos,versoes,esperado", [(8, 3, 3), (4, 3, 3), (4, 4, 4), (2, 3, 2), (1, 3, 1),
                                                      (16, 4, 4), (16, 6, 4), (8, 1, 1)])
def test_versoes_em_paralelo_pelo_numero_de_nucleos(monkeypatch, nucleos, versoes, esperado):
    """Juntas rendem mais que em fila: até 4 de uma vez, uma por núcleo (com memória de sobra)."""
    import os
    monkeypatch.setattr(os, "cpu_count", lambda: nucleos)
    monkeypatch.setattr(render, "memoria_gb", lambda: 32.0)
    assert render.versoes_em_paralelo(versoes) == esperado


@pytest.mark.parametrize("memoria,esperado", [(32.0, 4), (16.0, 4), (8.0, 3), (7.7, 3), (4.0, 1), (2.0, 1), (None, 4)])
def test_versoes_em_paralelo_respeita_a_memoria(monkeypatch, memoria, esperado):
    """Cada versão pede perto de 1,6 GB no pico: com pouca memória, menos versões de cada vez (nunca zero)."""
    import os
    monkeypatch.setattr(os, "cpu_count", lambda: 8)
    monkeypatch.setattr(render, "memoria_gb", lambda: memoria)
    assert render.versoes_em_paralelo(4) == esperado


def test_camada_mistura_so_a_parte_visivel_igual_pixel_a_pixel():
    """A mistura pula a área transparente da camada: o quadro sai idêntico ao da conta no retângulo inteiro."""
    from PIL import Image

    from divine_studio import compositor
    rng = np.random.default_rng(3)
    img = Image.new("RGBA", (300, 120), (0, 0, 0, 0))
    img.paste(Image.fromarray(rng.integers(0, 256, (40, 90, 4), dtype=np.uint8), "RGBA"), (120, 50))
    c = compositor.Camada(img, 700, -30, 0.0, 5.0)        # sai pela direita e pelo topo do quadro
    assert c._caixa == (50, 90, 120, 210)
    for t in (0.05, 0.3, 0.7, 2.0, 4.7):
        f1 = rng.integers(0, 256, (200, 860, 3), dtype=np.uint8)
        f2 = f1.copy()
        c.pintar(f1, t)
        caixa, c._caixa = c._caixa, None                  # sem a caixa: a conta antiga, no retângulo inteiro
        c.pintar(f2, t)
        c._caixa = caixa
        assert np.array_equal(f1, f2)

    def gerador(tl):
        im = Image.new("RGBA", (200, 80), (0, 0, 0, 0))
        im.paste((201, 169, 97, 200), (int(10 + tl * 100), 20, int(40 + tl * 100), 50))
        return im
    an = compositor.CamadaAnimada(gerador, 200, 80, 50, 60, 0.0, 1.0, fps=30)
    for t in (0.1, 0.5, 0.9):
        f1 = rng.integers(0, 256, (240, 320, 3), dtype=np.uint8)
        f2 = f1.copy()
        an.pintar(f1, t)
        caixas, an._caixas = an._caixas, []
        an.pintar(f2, t)
        an._caixas = caixas
        assert np.array_equal(f1, f2)


def test_previa_pelo_hardware_que_falha_sai_no_libx264(tmp_path, monkeypatch, capsys):
    master = _master(tmp_path, 1080, 1920, dur=0.3)
    monkeypatch.setattr(exp_mod, "codificador_h264", lambda v=None: "h264_videotoolbox")
    r = exp_mod.exportar(master, tmp_path / "p_PREVIA.mp4", rapido=True, limite_mb=0)
    assert "refazendo no libx264" in capsys.readouterr().out
    v = _video(Path(r["arquivo"]))
    assert (v["width"], v["height"]) == (720, 1280) and v["color_space"] == "bt709"
