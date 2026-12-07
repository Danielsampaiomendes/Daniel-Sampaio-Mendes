"""Acelerador de imagem (divine_studio/acelera.py): com o OpenCV ou só com Pillow e numpy, o quadro sai o mesmo."""
import subprocess

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from divine_studio import acelera

W, H = 180, 320


def _quadro(semente: int = 3) -> np.ndarray:
    """Quadro parecido com vídeo: degradês, textura, um pouco de ruído, blocos de borda dura e texto."""
    rng = np.random.default_rng(semente)
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    r = 128 + 100 * np.sin(x / 23.0) * np.cos(y / 31.0)
    g = 255 * x / W * 0.6 + 60 * np.sin(y / 9.0) + 40
    b = 255 * y / H
    q = np.clip(np.stack([r, g, b], 2) + rng.normal(0, 6, (H, W, 3)), 0, 255).astype(np.uint8)
    im = Image.fromarray(q)
    d = ImageDraw.Draw(im)
    d.rectangle((20, 40, 90, 70), fill=(255, 255, 255))
    d.rectangle((100, 200, 170, 230), fill=(0, 0, 0))
    d.text((24, 120), "Divine 1636", fill=(201, 169, 97))
    return np.asarray(im).copy()


Q, Q2 = _quadro(), _quadro(9)[::-1].copy()
RAMPA_X = np.clip(np.mgrid[0:H, 0:W][1] / W, 0, 1).astype(np.float32)
RAMPA_Y = np.clip(np.mgrid[0:H, 0:W][0] / H, 0, 1).astype(np.float32)
TAB = (np.arange(256) ** 0.9 * 255 / 255 ** 0.9).astype(np.uint8)
TAB3 = np.stack([np.arange(256)[::-1], np.arange(256), np.arange(256) // 2], 1).astype(np.uint8)

# nome: (conta, maior diferença aceita entre os caminhos, % máxima de pontos com mais de 2 níveis de diferença)
CONTAS = {
    "perspectiva": (lambda: acelera.perspectiva(Q, (0.93, 0.05, 6.0, -0.04, 0.95, 9.0, 2e-4, 1e-4)), 5, 0.5),
    "recorte zoom leve": (lambda: acelera.recorte(Q, (6.3, 11.2, W - 7.1, H - 12.4)), 4, 0.5),
    "recorte zoom forte": (lambda: acelera.recorte(Q, (30.5, 60.25, W - 37.0, H - 59.75)), 4, 0.5),
    "recorte bicúbico": (lambda: acelera.recorte(Q, (20.3, 40.2, W - 24.1, H - 38.4), cubico=True), 14, 2.0),
    "borrado do fechamento": (lambda: acelera.borrado(Q, 4, 6, cubico=True), 3, 0.5),
    "borrado bilinear": (lambda: acelera.borrado(Q, 2, 3), 3, 0.5),
    "borrado sem reduzir": (lambda: acelera.borrado(Q, 1, 2.5), 3, 0.5),
    "borrado que não divide": (lambda: acelera.borrado(Q, 3, 0), 3, 0.5),
    "borrado que não divide, com desfoque": (lambda: acelera.borrado(Q, 7, 5, cubico=True), 3, 0.5),
    # pouco desfoque + ampliação bicúbica: os dois núcleos bicúbicos (Pillow e OpenCV) diferem um pouco nas bordas duras
    "borrado leve bicúbico": (lambda: acelera.borrado(Q, 4, 1, cubico=True), 10, 4.0),
    "misturar": (lambda: acelera.misturar(Q, Q2, 0.37), 1, 0.0),
    "tabela": (lambda: acelera.tabela(Q, TAB), 0, 0.0),
    "tabela por canal": (lambda: acelera.tabela(Q, TAB3), 0, 0.0),
    "para_cor": (lambda: acelera.para_cor(Q, (255, 240, 200), 0.4), 0, 0.0),
    "ganho escurece": (lambda: acelera.ganho(Q, 0.45), 0, 0.0),
    "ganho clareia": (lambda: acelera.ganho(Q, 1.3), 0, 0.0),
    "máscara": (lambda: acelera.misturar_com_mascara(Q, Q2, RAMPA_X), 1, 0.0),
    "máscara com força": (lambda: acelera.misturar_com_mascara(Q, Q2, acelera.Mascara(RAMPA_Y), 0.6), 1, 0.0),
    "luz": (lambda: acelera.luz(Q, RAMPA_X, (255, 214, 150)), 2, 0.0),
    "luz de mapa pequeno": (lambda: acelera.luz(Q, RAMPA_Y[::4, ::4], (255, 214, 150)), 2, 0.0),
    "cinza": (lambda: acelera.cinza(Q), 1, 0.0),
    "dessaturar": (lambda: acelera.dessaturar(Q, 0.5), 1, 0.0),
    "preto e branco": (lambda: acelera.dessaturar(Q, 1.0), 1, 0.0),
    "dessaturar pela média": (lambda: acelera.dessaturar(Q, 0.7, media=True), 1, 0.0),
}


@pytest.fixture
def dois(monkeypatch):
    """Roda a mesma conta pelos dois caminhos e devolve (com o OpenCV, sem o OpenCV)."""
    pytest.importorskip("cv2")

    def rodar(f):
        monkeypatch.delenv("DIVINE_SEM_OPENCV", raising=False)
        acelera._reiniciar()
        assert acelera.tem_opencv() and acelera.motor().startswith("OpenCV")
        com = f()
        monkeypatch.setenv("DIVINE_SEM_OPENCV", "1")
        acelera._reiniciar()
        assert not acelera.tem_opencv() and acelera.motor() == "Pillow e numpy"
        return com, f()
    yield rodar
    monkeypatch.undo()
    acelera._reiniciar()


@pytest.fixture(params=["opencv", "pillow"])
def motor(request, monkeypatch):
    """Cada teste roda nos dois caminhos (o do OpenCV é pulado onde ele não está instalado)."""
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


@pytest.fixture
def com_opencv(monkeypatch):
    """Liga o caminho do OpenCV mesmo que a suíte esteja rodando com DIVINE_SEM_OPENCV=1."""
    cv = pytest.importorskip("cv2")
    monkeypatch.delenv("DIVINE_SEM_OPENCV", raising=False)
    acelera._reiniciar()
    assert acelera.tem_opencv()
    yield cv
    monkeypatch.undo()
    acelera._reiniciar()


def _dif(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.abs(a.astype(np.int16) - b.astype(np.int16))


@pytest.mark.parametrize("nome", list(CONTAS))
def test_os_dois_caminhos_dao_o_mesmo_quadro(dois, nome):
    conta, maior, acima = CONTAS[nome]
    com, sem = dois(conta)
    assert com.shape == sem.shape and com.dtype == sem.dtype == np.uint8
    d = _dif(com, sem)
    assert int(d.max()) <= maior, f"{nome}: {int(d.max())} níveis de diferença"
    assert float((d > 2).mean() * 100) <= acima, f"{nome}: {(d > 2).mean() * 100:.2f}% dos pontos acima de 2 níveis"


@pytest.mark.parametrize("nome", list(CONTAS))
def test_devolve_quadro_novo_sem_mexer_no_de_entrada(motor, nome):
    antes, antes2 = Q.copy(), Q2.copy()
    out = CONTAS[nome][0]()
    assert out.dtype == np.uint8 and out.shape[:2] == (H, W)
    assert np.array_equal(Q, antes) and np.array_equal(Q2, antes2)
    assert not np.shares_memory(out, Q)


def test_perspectiva_que_sai_do_quadro_pinta_de_preto_como_sempre(motor):
    """Fora da fonte o app sempre mostrou preto (Pillow): o caminho rápido só entra quando nada cai fora."""
    coefs = (1.01, 0.004, -1.3, -0.003, 1.012, -2.1, 1.5e-5, -1e-5)
    esperado = np.asarray(Image.fromarray(Q).transform((W, H), Image.PERSPECTIVE, coefs, Image.BILINEAR))
    assert np.array_equal(acelera.perspectiva(Q, coefs), esperado)
    assert (esperado[:40, 0] == 0).all() and (esperado[0, :] == 0).all()        # o que caiu fora ficou preto


def test_perspectiva_identidade_e_recorte_inteiro_nao_mudam_o_quadro(motor):
    assert int(_dif(acelera.perspectiva(Q, (1, 0, 0, 0, 1, 0, 0, 0)), Q).max()) <= 1
    assert int(_dif(acelera.recorte(Q, (0, 0, W, H)), Q).max()) <= 1
    assert int(_dif(acelera.recorte(Q, (0, 0, W, H), cubico=True), Q).max()) <= 1


@pytest.mark.parametrize("raio", [0.3, 0.8, 1.0, 2.5, 4, 6, 9.7, 18, 40])
def test_desfoque_do_caminho_rapido_igual_ao_do_pillow(raio):
    """As 3 passadas de caixa do Pillow refeitas no OpenCV: mesmo desfoque, inclusive nas bordas."""
    cv = pytest.importorskip("cv2")
    p = np.ascontiguousarray(Q[::4, ::4])
    esperado = np.asarray(Image.fromarray(p).filter(ImageFilter.GaussianBlur(raio)))
    assert int(_dif(acelera._desfoque(cv, p, raio), esperado).max()) <= 3


def test_nucleo_do_desfoque_soma_um_e_tem_a_largura_pedida():
    for raio in (0.06, 0.5, 1, 2.5, 6, 20):
        k = acelera._nucleo_caixa(raio).astype(np.float64)
        assert abs(k.sum() - 1.0) < 1e-5 and (k >= 0).all() and len(k) % 2 == 1
        x = np.arange(len(k)) - len(k) // 2
        assert abs(3 * float((k * x * x).sum()) - raio * raio) < 0.02 * max(1.0, raio * raio)   # 3 passadas


def test_misturas_batem_com_a_conta_exata(motor):
    a, b = Q.astype(np.float32), Q2.astype(np.float32)
    assert int(_dif(acelera.misturar(Q, Q2, 0.37), np.rint(a * 0.63 + b * 0.37)).max()) <= 1
    assert np.array_equal(acelera.misturar(Q, Q2, 0.0), Q) and np.array_equal(acelera.misturar(Q, Q2, 1.0), Q2)
    assert np.array_equal(acelera.misturar(Q, Q2, -1), Q) and np.array_equal(acelera.misturar(Q, Q2, 7), Q2)
    m = RAMPA_X[..., None]
    assert int(_dif(acelera.misturar_com_mascara(Q, Q2, RAMPA_X), np.rint(a * (1 - m) + b * m)).max()) <= 1
    assert int(_dif(acelera.misturar_com_mascara(Q, Q2, RAMPA_X[..., None], 0.6),
                    np.rint(a * (1 - m * 0.6) + b * m * 0.6)).max()) <= 2
    assert np.array_equal(acelera.misturar_com_mascara(Q, Q2, RAMPA_X, 0.0), Q)
    with pytest.raises(ValueError):
        acelera.misturar_com_mascara(Q, Q2, RAMPA_X[:10])


def test_tabelas_cor_e_ganho_exatos(motor):
    assert np.array_equal(acelera.tabela(Q, TAB), TAB[Q])
    assert np.array_equal(acelera.tabela(Q, TAB3), np.stack([TAB3[:, c][Q[..., c]] for c in range(3)], 2))
    niveis = np.arange(256, dtype=np.float32)
    assert np.array_equal(acelera.ganho(Q, 0.45), (niveis * 0.45).astype(np.uint8)[Q])
    assert np.array_equal(acelera.ganho(Q, 3.0), np.clip(niveis * 3.0, 0, 255).astype(np.uint8)[Q])
    assert np.array_equal(acelera.ganho(Q, 1.0), Q) and int(acelera.ganho(Q, -2).max()) == 0
    cor = (255, 240, 200)
    esperado = np.stack([(niveis * 0.6 + np.float32(c) * 0.4).astype(np.uint8)[Q[..., i]] for i, c in enumerate(cor)], 2)
    assert np.array_equal(acelera.para_cor(Q, cor, 0.4), esperado)
    assert np.array_equal(acelera.para_cor(Q, cor, 0.0), Q)
    assert (acelera.para_cor(Q, cor, 5.0) == np.array(cor, np.uint8)).all()


def test_luz_e_cinza_batem_com_a_conta_exata(motor):
    q = Q.astype(np.float32)
    cor = np.array((255, 214, 150), np.float32)
    tela = q + (255 - q) * RAMPA_X[..., None] * (cor / 255)
    assert int(_dif(acelera.luz(Q, RAMPA_X, tuple(int(c) for c in cor)), np.rint(tela)).max()) <= 2
    assert np.array_equal(acelera.luz(Q, np.zeros((H, W), np.float32), (255, 214, 150)), Q)      # sem luz, nada muda
    lum = q @ np.array([0.299, 0.587, 0.114], np.float32)
    assert acelera.cinza(Q).shape == (H, W)
    assert int(_dif(acelera.cinza(Q), np.rint(lum)).max()) <= 1
    pb = acelera.dessaturar(Q, 1.0)
    assert (pb[..., 0] == pb[..., 1]).all() and (pb[..., 1] == pb[..., 2]).all()
    assert int(_dif(acelera.dessaturar(Q, 0.5), np.rint(q * 0.5 + lum[..., None] * 0.5)).max()) <= 2
    media = q.mean(axis=2, keepdims=True)
    assert int(_dif(acelera.dessaturar(Q, 0.7, media=True), np.rint(q * 0.3 + media * 0.7)).max()) <= 2
    assert np.array_equal(acelera.dessaturar(Q, 0.0), Q)


def test_desligar_pelo_config_e_pelos_nucleos(monkeypatch):
    cv = pytest.importorskip("cv2")
    from divine_studio import config
    real = config.load
    monkeypatch.delenv("DIVINE_SEM_OPENCV", raising=False)
    monkeypatch.setattr(config, "load", lambda nome: {"acelerar": "nao"} if nome == "exportacao" else real(nome))
    acelera._reiniciar()
    assert not acelera.tem_opencv() and acelera.opencv() is None
    monkeypatch.setattr(config, "load", real)
    fios = cv.getNumThreads()
    try:
        monkeypatch.setenv("DIVINE_NUCLEOS", "1")                     # versões em paralelo: uma fatia para cada
        acelera._reiniciar()
        assert acelera.opencv() is cv and cv.getNumThreads() == 1
    finally:
        cv.setNumThreads(fios)
        monkeypatch.undo()
        acelera._reiniciar()


# ---------------------------------------------------------------- formato do vídeo (YUV 4:2:0)

def _yuv709(rgb: tuple) -> tuple:
    r, g, b = (float(v) for v in rgb)
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return (16 + 219 * y / 255, 128 + 224 * (b - y) / 1.8556 / 255, 128 + 224 * (r - y) / 1.5748 / 255)


@pytest.mark.parametrize("cor", [(0, 0, 0), (255, 255, 255), (255, 0, 0), (0, 255, 0), (0, 0, 255), (128, 128, 128),
                                 (201, 169, 97), (232, 190, 172), (93, 64, 55)])
def test_yuv_de_cor_lisa_no_padrao_do_video(com_opencv, cor):
    w, h = 32, 24
    yuv = acelera.para_yuv420(np.full((h, w, 3), cor, np.uint8))
    assert yuv.dtype == np.uint8 and yuv.shape == (w * h * 3 // 2,)
    n = w * h
    for plano, alvo in zip((yuv[:n], yuv[n:n + n // 4], yuv[n + n // 4:]), _yuv709(cor)):
        assert abs(float(plano.mean()) - alvo) <= 1.0 and int(plano.max()) - int(plano.min()) <= 1
    assert 16 <= int(yuv[:n].min()) and int(yuv[:n].max()) <= 235 and 16 <= int(yuv[n:].min()) and int(yuv[n:].max()) <= 240


def test_yuv_reduz_para_a_previa_reaproveita_a_memoria_e_recusa_tamanho_impar(com_opencv):
    rasc = {}
    a = acelera.para_yuv420(Q, 90, 160, rasc)
    assert a.shape == (90 * 160 * 3 // 2,)
    lum = Q.astype(np.float32) @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    assert abs(float(a[:90 * 160].mean()) - (16 + 219 * float(lum.mean()) / 255)) < 1.0      # mesma imagem, menor
    primeiro = a.copy()
    b = acelera.para_yuv420(Q2, 90, 160, rasc)
    assert b is a and not np.array_equal(b, primeiro)                  # o vetor vale até a chamada seguinte
    assert np.array_equal(acelera.para_yuv420(Q, 90, 160), primeiro)   # e a conta é a mesma, com ou sem rascunho
    assert np.array_equal(Q, _quadro())                                # o quadro de entrada não muda
    with pytest.raises(ValueError):
        acelera.para_yuv420(Q[:, :179])
    with pytest.raises(ValueError):
        acelera.para_yuv420(Q, 91, 160)


def test_yuv_sem_opencv_devolve_none(monkeypatch):
    monkeypatch.setenv("DIVINE_SEM_OPENCV", "1")
    acelera._reiniciar()
    try:
        assert acelera.para_yuv420(Q) is None
    finally:
        monkeypatch.undo()
        acelera._reiniciar()


@pytest.mark.parametrize("largura,w,h", [(720, 1080, 1920), (720, 1920, 1080), (720, 1080, 1350), (540, 1080, 1080),
                                         (406, 1080, 1920), (720, 1000, 1777), (720, 1001, 1779), (300, 1080, 1921)])
def test_altura_par_e_a_mesma_do_ffmpeg(tmp_path, largura, w, h):
    """A prévia reduzida no app tem de ter o tamanho que o FFmpeg daria com scale=largura:-2."""
    fonte, arq = tmp_path / "fonte.png", tmp_path / "t.png"
    Image.new("RGB", (w, h), (90, 90, 90)).save(fonte)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(fonte), "-frames:v", "1", "-vf", f"scale={largura}:-2",
                    str(arq)], check=True)
    with Image.open(arq) as im:
        assert im.size == (largura, acelera.altura_par(largura, w, h))
    assert acelera.altura_par(largura, w, h) % 2 == 0


# ---------------------------------------------------------------- prova do acelerador (volta sozinha ao Pillow)

def test_prova_do_acelerador_passa_e_nao_deixa_rastro(com_opencv):
    assert acelera._provar(com_opencv) == ""
    assert not hasattr(acelera._NESTA_THREAD, "motor")               # o motor forçado valeu só durante a prova
    assert acelera.tem_opencv() and acelera.reprovado() == ""


def _reprovar(monkeypatch, capsys, nome, falso) -> str:
    """Troca uma função do OpenCV por uma com defeito e devolve o aviso que o app imprime ao decidir o motor."""
    cv = pytest.importorskip("cv2")
    monkeypatch.delenv("DIVINE_SEM_OPENCV", raising=False)
    if falso is None:
        monkeypatch.delattr(cv, nome)
    else:
        monkeypatch.setattr(cv, nome, falso(getattr(cv, nome)))
    acelera._reiniciar()
    capsys.readouterr()
    try:
        assert not acelera.tem_opencv() and acelera.opencv() is None      # o OpenCV ficou de fora
        assert acelera.motor() == "Pillow e numpy"
        motivo = acelera.reprovado()
        assert motivo
        saida = capsys.readouterr().out
        assert saida.count("aviso: acelerador desligado") == 1 and motivo in saida
        acelera.tem_opencv()
        assert capsys.readouterr().out == ""                             # avisa uma vez só
        # e a edição segue: as contas saem pelo Pillow, iguais às de sempre
        esperado = np.asarray(Image.fromarray(Q).resize((W, H), Image.BILINEAR, box=(6.3, 11.2, W - 7.1, H - 12.4)))
        assert np.array_equal(acelera.recorte(Q, (6.3, 11.2, W - 7.1, H - 12.4)), esperado)
        assert acelera.para_yuv420(Q) is None                            # sem o OpenCV o FFmpeg converte a cor
        return motivo
    finally:
        monkeypatch.undo()
        acelera._reiniciar()


@pytest.mark.parametrize("nome,falso,trecho", [
    ("LUT", lambda real: (lambda q, tab, *a, **k: 255 - real(q, tab, *a, **k)), "tabela saiu"),
    ("warpAffine", lambda real: (lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sem SIMD"))), "RuntimeError"),
    ("warpPerspective", lambda real: (lambda q, *a, **k: real(q, *a, **k)[:, :, ::-1]), "perspectiva saiu"),
    ("blendLinear", None, "AttributeError"),
    ("sepFilter2D", lambda real: (lambda p, *a, **k: p), "desfoque"),
    ("resize", lambda real: (lambda q, tam, *a, **k: real(q, (tam[0] + 2, tam[1]))), "outro formato"),
    # escrita na área do quadro que não acontece (o OpenCV devolve outro vetor): a camada não apareceria
    ("add", lambda real: (lambda a, b, dst=None, **k: real(a, b)), "camadas"),
    ("addWeighted", lambda real: (lambda a, ka, b, kb, g, dst=None, **k: real(a, ka, b, kb, g)), "fade"),
])
def test_opencv_com_defeito_fica_de_fora_e_a_edicao_segue(monkeypatch, capsys, nome, falso, trecho):
    motivo = _reprovar(monkeypatch, capsys, nome, falso)
    assert trecho in motivo, motivo


def test_depois_de_reprovado_o_opencv_bom_volta_a_valer(monkeypatch, capsys, com_opencv):
    assert acelera.tem_opencv()
    monkeypatch.setattr(com_opencv, "LUT", lambda q, tab, *a, **k: np.zeros_like(q))
    acelera._reiniciar()
    assert not acelera.tem_opencv() and "tabela" in acelera.reprovado()
    monkeypatch.undo()
    monkeypatch.delenv("DIVINE_SEM_OPENCV", raising=False)
    acelera._reiniciar()
    assert acelera.tem_opencv() and acelera.reprovado() == ""


def test_desligado_ou_ligado_nao_ha_reprovacao(monkeypatch):
    monkeypatch.setenv("DIVINE_SEM_OPENCV", "1")
    acelera._reiniciar()
    try:
        assert not acelera.tem_opencv() and acelera.reprovado() == ""
    finally:
        monkeypatch.undo()
        acelera._reiniciar()


def test_motor_decidido_uma_vez_mesmo_com_varias_threads(com_opencv, monkeypatch):
    """O laço e a thread que grava pedem o motor quase juntos: a prova roda uma vez e todos recebem a mesma resposta."""
    import threading
    chamadas = []
    real = acelera._provar
    monkeypatch.setattr(acelera, "_provar", lambda cv: (chamadas.append(1), real(cv))[1])
    acelera._reiniciar()
    vistos = []
    fios = [threading.Thread(target=lambda: vistos.append(acelera.opencv())) for _ in range(8)]
    for f in fios:
        f.start()
    for f in fios:
        f.join()
    assert len(chamadas) == 1 and len(vistos) == 8 and all(v is com_opencv for v in vistos)
