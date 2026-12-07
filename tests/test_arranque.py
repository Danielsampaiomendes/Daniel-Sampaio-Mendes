"""O que cada versão faz antes do 1º quadro e a mistura das camadas: as mesmas imagens e medidas, com menos contas."""
import json
import os
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import pytest
import yaml
from PIL import Image, ImageDraw, ImageFilter

from divine_studio import acelera, atencao, audio, compositor, config, ingest, render, text
from divine_studio.anim import envelope


@pytest.fixture(params=["opencv", "numpy"])
def motor(request, monkeypatch):
    """Cada teste roda com o OpenCV e só com numpy e Pillow (o do OpenCV é pulado onde ele não está instalado)."""
    if request.param == "opencv":
        pytest.importorskip("cv2")
        monkeypatch.delenv("DIVINE_SEM_OPENCV", raising=False)
    else:
        monkeypatch.setenv("DIVINE_SEM_OPENCV", "1")
    acelera._reiniciar()
    assert acelera.tem_opencv() == (request.param == "opencv")
    yield request.param
    monkeypatch.undo()
    acelera._reiniciar()


# ---------------------------------------------------------------- camadas

def _exato(frame: np.ndarray, c: compositor.Camada, t: float) -> np.ndarray:
    """A conta da camada sem atalho nenhum: quadro x (1 - alfa x opacidade) + cor x alfa x opacidade."""
    op, pin = envelope(t, c.t0, c.t1, c.entrada, c.saida)
    out = frame.astype(np.float64)
    if op <= 0.003:
        return out
    oy = c.y + int(round(c.deslize * (1 - pin)))
    H, W = frame.shape[:2]
    y0, x0, y1, x1 = max(0, oy), max(0, c.x), min(H, oy + c.h), min(W, c.x + c.w)
    if y0 >= y1 or x0 >= x1:
        return out
    a = c.alpha[y0 - oy:y1 - oy, x0 - c.x:x1 - c.x].astype(np.float64) * op
    cor = c.rgb_p[y0 - oy:y1 - oy, x0 - c.x:x1 - c.x].astype(np.float64) * op
    out[y0:y1, x0:x1] = out[y0:y1, x0:x1] * (1 - a) + cor
    return out


def _texto_rgba(rng) -> Image.Image:
    """Camada parecida com um bloco de texto: transparente em volta, bordas suaves, cores e alfas variados."""
    arr = np.zeros((120, 300, 4), np.uint8)
    arr[30:95, 40:260] = rng.integers(0, 256, (65, 220, 4), dtype=np.uint8)
    arr[50:70, 60:200] = (201, 169, 97, 255)
    return Image.fromarray(arr, "RGBA").filter(ImageFilter.GaussianBlur(1.2))


def test_camada_cheia_entrando_e_saindo_bate_com_a_conta_exata(motor):
    rng = np.random.default_rng(11)
    c = compositor.Camada(_texto_rgba(rng), 700, -30, 1.0, 5.0)           # sai pela direita e pelo topo do quadro
    assert c._PONTO_FIXO
    for t in (0.5, 1.02, 1.2, 1.6, 2.5, 4.55, 4.8, 4.97, 5.5):            # fora, entrando, cheia, saindo, fora
        frame = rng.integers(0, 256, (200, 860, 3), dtype=np.uint8)
        esperado = _exato(frame, c, t)
        antes = frame.copy()
        c.pintar(frame, t)
        assert frame.dtype == np.uint8
        assert float(np.abs(frame - esperado).max()) <= 2.0, t            # 1 de arredondar, 1 de cada tabela
        fora = np.ones(frame.shape[:2], bool)
        fora[0:125, 700:860] = False                                      # a camada (com o deslize da entrada)
        assert np.array_equal(frame[fora], antes[fora])                   # nada fora da camada muda


def test_camada_preta_so_escurece(motor):
    """Degradê de leitura e véu escuro: a camada não soma cor nenhuma, basta multiplicar o quadro."""
    rng = np.random.default_rng(12)
    grad = compositor.Camada(compositor.gradiente_vertical(320, 200, 0, 200, 0.6), 0, 40, 0.0, 4.0, entrada=0.5,
                             saida=0.5, deslize=0)
    for t in (0.1, 0.3, 2.0, 3.8):
        frame = rng.integers(0, 256, (260, 320, 3), dtype=np.uint8)
        esperado = _exato(frame, grad, t)
        antes = frame.copy()
        grad.pintar(frame, t)
        assert float(np.abs(frame - esperado).max()) <= 2.0, t
        assert (frame <= antes).all()                                     # nunca clareia
    assert grad._tabelas(grad._caixa, motor == "opencv")[2] is True
    colorida = compositor.Camada(Image.new("RGBA", (20, 20), (3, 0, 0, 255)), 0, 0, 0.0, 1.0)
    assert colorida._tabelas(colorida._caixa, motor == "opencv")[2] is False


def test_fade_sem_estouro_nos_extremos(motor):
    """Quadro todo branco ou todo preto, camada opaca clara ou escura, em toda opacidade: nunca dá a volta em 255."""
    for cor_camada in ((255, 255, 255, 255), (0, 0, 0, 255), (255, 255, 255, 128), (10, 250, 128, 200)):
        c = compositor.Camada(Image.new("RGBA", (64, 48), cor_camada), 8, 8, 0.0, 2.0, entrada=1.0, saida=1.0, deslize=0)
        for base in (0, 255, 128):
            for t in np.linspace(0.01, 1.99, 41):
                frame = np.full((64, 80, 3), base, np.uint8)
                esperado = _exato(frame, c, float(t))
                c.pintar(frame, float(t))
                assert float(np.abs(frame - esperado).max()) <= 2.0, (cor_camada, base, t)


def test_pintar_camadas_so_chama_as_que_estao_no_ar_e_solta_as_tabelas(motor):
    rng = np.random.default_rng(13)
    img = _texto_rgba(rng)
    camadas = [compositor.Camada(img, 10, 10 + 40 * k, float(k), float(k) + 1.0, entrada=0.2, saida=0.2, deslize=0)
               for k in range(3)]
    chamadas = []
    for k, c in enumerate(camadas):
        def pintar(frame, t, c=c, k=k, real=c.pintar):
            chamadas.append(k)
            return real(frame, t)
        c.pintar = pintar
    for t, no_ar in ((0.5, [0]), (1.5, [1]), (2.5, [2]), (1.0, [0, 1]), (3.5, []), (-1.0, [])):
        chamadas.clear()
        a = rng.integers(0, 256, (260, 340, 3), dtype=np.uint8)
        b = a.copy()
        compositor.pintar_camadas(camadas, a, t)
        assert chamadas == no_ar, t
        for c in camadas:                                   # o mesmo quadro de pintar todas, uma por uma
            compositor.Camada.pintar(c, b, t)
        assert np.array_equal(a, b), t
    f = np.zeros((260, 340, 3), np.uint8)
    compositor.pintar_camadas(camadas, f, 0.5)
    assert camadas[0]._fixo is not None                     # tabelas prontas enquanto a camada está no ar
    compositor.pintar_camadas(camadas, f, 1.5)
    assert camadas[0]._fixo is None and camadas[1]._fixo is not None      # passou: a memória é solta


def _foto(w: int = 360, h: int = 640) -> np.ndarray:
    rng = np.random.default_rng(21)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    q = np.stack([128 + 100 * np.sin(x / 41.0) * np.cos(y / 57.0), 60 + 150 * x / w + 30 * np.sin(y / 13.0),
                  255 * y / h], 2) + rng.normal(0, 5, (h, w, 3))
    im = Image.fromarray(np.clip(q, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    d.ellipse((90, 160, 270, 420), fill=(232, 190, 160))
    d.rectangle((40, 500, 320, 560), fill=(250, 250, 250))
    return np.asarray(im).copy()


def test_fundo_do_fechamento_igual_ao_de_antes(motor):
    """O fundo desfocado e escurecido do fechamento, contra a conta que o app fazia (Pillow puro, em float)."""
    q = _foto()
    h, w = q.shape[:2]
    im = Image.fromarray(q).resize((w // 4, h // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(6))
    antigo = (np.asarray(im.resize((w, h), Image.BICUBIC), np.float32) * 0.45).astype(np.uint8)
    antes = q.copy()
    novo = compositor.desfocado_escuro(q)
    assert np.array_equal(q, antes) and novo.dtype == np.uint8 and novo.shape == q.shape
    dif = np.abs(novo.astype(np.int16) - antigo.astype(np.int16))
    assert int(dif.max()) <= 5 and float(dif.mean()) <= 0.8
    escuro = compositor.desfocado_escuro(q, escurecer=0.2, raio=3)
    assert float(escuro.mean()) < float(novo.mean()) * 0.6


# ---------------------------------------------------------------- volume: a medida guardada

@pytest.fixture
def mix(tmp_path) -> Path:
    arq = tmp_path / "trabalho" / "V1_mix.wav"
    arq.parent.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=330:d=3", "-af", "volume=0.25",
                    "-ac", "2", "-ar", "48000", str(arq)], check=True)
    return arq


@pytest.fixture
def medicoes(monkeypatch) -> list:
    """Conta quantas vezes o FFmpeg foi chamado para medir o volume."""
    feitas, real = [], audio.medir_volume

    def medir(arquivo, *a, **k):
        feitas.append(Path(arquivo).name)
        return real(arquivo, *a, **k)
    monkeypatch.setattr(audio, "medir_volume", medir)
    return feitas


def test_medida_de_volume_fica_guardada_enquanto_o_audio_for_o_mesmo(mix, medicoes):
    m1 = audio.medir_volume_guardando(mix, -14.0, -1.5, 11.0)
    guardado = mix.with_name("V1_mix_volume.json")
    assert m1 and set(m1) == {"lufs", "pico_dbtp", "lra", "limiar", "offset"} and guardado.exists()
    assert len(medicoes) == 1
    assert audio.medir_volume_guardando(mix, -14.0, -1.5, 11.0) == m1 and len(medicoes) == 1
    dados = mix.read_bytes()
    mix.write_bytes(dados)                                       # regravado igual (a final refaz a mixagem da prévia)
    os.utime(mix, (time.time() + 50, time.time() + 50))
    assert audio.medir_volume_guardando(mix, -14.0, -1.5, 11.0) == m1 and len(medicoes) == 1
    assert audio.medir_volume_guardando(mix, -16.0, -1.5, 11.0) and len(medicoes) == 2       # outro alvo (TV): mede
    assert audio.medir_volume_guardando(mix, -16.0, -1.5, 11.0) and len(medicoes) == 2
    assert not list(mix.parent.glob("*.gravando")) and not list(mix.parent.glob("*.tmp"))


def test_audio_diferente_mede_de_novo(mix, medicoes):
    m1 = audio.medir_volume_guardando(mix)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=330:d=3", "-af", "volume=0.9",
                    "-ac", "2", "-ar", "48000", str(mix)], check=True)
    m2 = audio.medir_volume_guardando(mix)
    assert len(medicoes) == 2 and m2["lufs"] > m1["lufs"] + 6              # bem mais alto: medida nova
    assert json.loads(mix.with_name("V1_mix_volume.json").read_text(encoding="utf-8"))["medida"] == m2


@pytest.mark.parametrize("lixo", ["", "{não é json", '{"chave": 1}', '{"chave": [], "medida": {"lufs": "alto"}}',
                                  '[1, 2, 3]'])
def test_medida_guardada_estragada_nao_atrapalha(mix, medicoes, lixo):
    certo = audio.medir_volume_guardando(mix)
    guardado = mix.with_name("V1_mix_volume.json")
    chave = json.loads(guardado.read_text(encoding="utf-8"))["chave"]
    guardado.write_text(lixo.replace('"chave": []', f'"chave": {json.dumps(chave)}'), encoding="utf-8")
    assert audio.medir_volume_guardando(mix) == certo and len(medicoes) == 2
    assert json.loads(guardado.read_text(encoding="utf-8"))["medida"] == certo                # consertado


def test_sem_arquivo_ou_sem_medida_nada_fica_guardado(tmp_path, medicoes):
    assert audio.medir_volume_guardando(tmp_path / "nao_existe.wav") is None
    assert not list(tmp_path.glob("*_volume.json"))
    mudo = tmp_path / "mudo.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "1",
                    str(mudo)], check=True)
    assert audio.medir_volume_guardando(mudo) is None                      # silêncio: sem medida, nada guardado
    assert not list(tmp_path.glob("*_volume.json"))


def test_filtro_de_volume_igual_com_e_sem_guardar(mix, medicoes):
    direto = audio.filtro_volume_final(mix, -14)
    assert not mix.with_name("V1_mix_volume.json").exists()                # sem pedir, nada ao lado do arquivo
    guardando = audio.filtro_volume_final(mix, -14, guardar=True)
    de_novo = audio.filtro_volume_final(mix, -14, guardar=True)
    assert direto == guardando == de_novo and "measured_I=" in direto and "linear=true" in direto
    assert len(medicoes) == 2                                              # a 3ª veio do arquivo guardado


# ---------------------------------------------------------------- textos e regras

def _sombra_de_antes(img: Image.Image, raio: int, opacidade: float = 0.55, dy: int = 3) -> Image.Image:
    m = raio * 3
    base = Image.new("RGBA", (img.width + 2 * m, img.height + 2 * m), (0, 0, 0, 0))
    a = img.getchannel("A").point(lambda v: int(v * opacidade))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 255))
    sh.putalpha(a)
    base.alpha_composite(sh, (m, m + dy * text.SS))
    base = base.filter(ImageFilter.GaussianBlur(raio))
    base.alpha_composite(img, (m, m))
    return base


@pytest.mark.parametrize("w,h,raio,dy,opacidade", [(900, 160, 5, 3, 0.55), (1400, 300, 8, 3, 0.55), (600, 120, 2, 3, 0.55),
                                                    (300, 90, 2, 1, 0.55), (120, 40, 12, 6, 1.0), (7, 5, 3, 0, 0.3),
                                                    (1, 1, 2, 3, 0.55)])
def test_sombra_do_texto_identica_a_de_antes(w, h, raio, dy, opacidade):
    """Borrar só a transparência da sombra (ela é toda preta) dá exatamente a mesma imagem."""
    rng = np.random.default_rng(w * 31 + h)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for _ in range(5):
        x, y = int(rng.integers(-10, w)), int(rng.integers(-10, h))
        d.text((x, y), "Divine ÁÇÃ 1636", fill=tuple(int(v) for v in rng.integers(0, 256, 3)) + (int(rng.choice([255, 217, 90])),))
        d.ellipse((x, y, x + 60, y + 24), fill=(201, 169, 97, int(rng.integers(1, 256))))
    novo, antigo = text.com_sombra(im, raio, opacidade, dy), _sombra_de_antes(im, raio, opacidade, dy)
    assert novo.mode == "RGBA" and novo.size == antigo.size == (w + 6 * raio, h + 6 * raio)
    assert np.array_equal(np.asarray(novo), np.asarray(antigo))


def test_regras_lidas_pelo_leitor_rapido_com_o_mesmo_resultado(tmp_path, monkeypatch):
    if getattr(yaml, "__with_libyaml__", False):
        assert config._LEITOR is yaml.CSafeLoader                         # o leitor em C, quando o PyYAML tem
    arquivos = sorted(Path(config.CONFIG).glob("*.yaml"))
    assert len(arquivos) >= 30
    for arq in arquivos:
        texto = arq.read_text(encoding="utf-8")
        assert yaml.load(texto, Loader=config._LEITOR) == yaml.safe_load(texto), arq.name
    assert config.load("exportacao")["direto"]["yuv"] == "auto"
    assert config.load("exportacao")["paralelo"]["max_versoes"] == 4
    with pytest.raises(yaml.YAMLError):                                   # nada de executar objetos do YAML
        yaml.load("x: !!python/object/apply:os.system ['true']", Loader=config._LEITOR)


# ---------------------------------------------------------------- movimento da base e base leve

def _video(arq: Path, dur: float = 3.0) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s=96x172:r=30:d={dur}",
                    "-f", "lavfi", "-i", f"sine=f=300:d={dur}", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", str(arq)], check=True)
    return arq


def test_movimento_da_base_medido_uma_vez_e_guardado(tmp_path, monkeypatch):
    base = _video(tmp_path / "base.mov")
    feitas, real = [], atencao._medir_movimento

    def medir(video):
        feitas.append(1)
        return real(video)
    monkeypatch.setattr(atencao, "_medir_movimento", medir)
    m1 = atencao._movimento(base, 3.0)
    guardado = tmp_path / "base_movimento.json"
    assert len(feitas) == 1 and guardado.exists() and len(m1) >= 5 and float(m1.max()) > 0
    m2 = atencao._movimento(base, 3.0)
    assert len(feitas) == 1 and np.array_equal(m1, m2)                    # igual na 1ª vez e vindo do arquivo
    _video(base, 2.0)                                                      # base refeita: mede de novo
    m3 = atencao._movimento(base, 2.0)
    assert len(feitas) == 2 and len(m3) < len(m1)
    guardado.write_text("{quebrado", encoding="utf-8")
    assert np.array_equal(atencao._movimento(base, 2.0), m3) and len(feitas) == 3


def test_movimento_adiantado_numa_thread_e_esperado_por_quem_precisa(tmp_path, monkeypatch):
    base = _video(tmp_path / "base.mov")
    feitas, real, solto = [], atencao._medir_movimento, threading.Event()

    def medir(video):
        feitas.append(threading.current_thread().name)
        solto.wait(10)                                                     # a medição "demora"
        return real(video)
    monkeypatch.setattr(atencao, "_medir_movimento", medir)
    atencao.adiantar_movimento(base)
    try:
        assert isinstance(atencao._MEDINDO[str(base)], threading.Thread)
        threading.Timer(0.3, solto.set).start()
        m = atencao._movimento(base, 3.0)                                  # espera a thread em vez de medir de novo
        assert len(feitas) == 1 and len(m) >= 5
    finally:
        solto.set()
        atencao._MEDINDO.pop(str(base), None)


def test_sem_medida_de_movimento_devolve_zeros_e_nao_guarda(tmp_path, monkeypatch):
    monkeypatch.setattr(atencao, "_medir_movimento", lambda video: None)
    base = tmp_path / "base.mov"
    base.write_bytes(b"nao e video")
    m = atencao._movimento(base, 4.0)
    assert len(m) == int(4.0 / atencao.PASSO) + 1 and not m.any()
    assert not (tmp_path / "base_movimento.json").exists()


def test_base_gravada_no_preset_leve_da_regra(tmp_path, monkeypatch):
    _video(tmp_path / "a.mp4")
    comandos, real = [], ingest.rodar

    def rodar(cmd, *a, **k):
        comandos.append([str(c) for c in cmd])
        return real(cmd, *a, **k)
    monkeypatch.setattr(ingest, "rodar", rodar)
    proj = {"_pasta": tmp_path, "dissolve": 0, "zoom_respiro": 0, "clipes": [{"arquivo": "a.mp4"}]}
    meta = ingest.construir_base(proj, 96, 172, tmp_path / "base.mov", forcar_hq=False)
    cmd = next(c for c in comandos if c[-1].endswith("base.mov"))
    assert cmd[cmd.index("-preset") + 1] == "ultrafast" and cmd[cmd.index("-crf") + 1] == "14"
    assert cmd[cmd.index("-pix_fmt") + 1] == "yuv420p" and cmd[cmd.index("-c:a") + 1] == "pcm_s16le"
    assert meta["duracao"] == pytest.approx(3.0, abs=0.15) and (tmp_path / "base.mov").stat().st_size > 10_000
    comandos.clear()
    monkeypatch.setitem(config.load("exportacao"), "base", {"preset": "veryfast", "crf": 11})   # a regra manda
    ingest.construir_base(proj, 96, 172, tmp_path / "base2.mov", forcar_hq=False)
    cmd = next(c for c in comandos if c[-1].endswith("base2.mov"))
    assert cmd[cmd.index("-preset") + 1] == "veryfast" and cmd[cmd.index("-crf") + 1] == "11"
    comandos.clear()                                         # bruto de baixa resolução: o crf do modo alta qualidade
    ingest.construir_base(proj, 96, 172, tmp_path / "base3.mov", forcar_hq=True)
    cmd = next(c for c in comandos if c[-1].endswith("base3.mov"))
    assert cmd[cmd.index("-crf") + 1] == str(config.load("exportacao")["alta_qualidade"]["crf_intermediario"])


def test_memoria_do_computador():
    gb = render.memoria_gb()
    assert gb is None or 0.2 < gb < 4096
