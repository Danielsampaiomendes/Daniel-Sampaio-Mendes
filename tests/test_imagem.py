"""Editor de imagens (divine_studio/imagem.py, config/imagem.yaml): tamanho final, recorte com ponto de foco,
✦ Auto sem mudar a cor natural, prévia igual ao final, compliance e antes e depois bloqueados."""
import io

import numpy as np
import pytest
from PIL import Image

from divine_studio import imagem


@pytest.fixture()
def raiz(tmp_path, monkeypatch):
    """Tudo o que o editor grava (projetos/.imagens e entregas) vai para uma pasta temporária."""
    monkeypatch.setattr(imagem, "ROOT", tmp_path)
    return tmp_path


def _foto(w=1600, h=1200, cor=(150, 120, 100)):
    yy, xx = np.mgrid[0:h, 0:w]
    arr = np.zeros((h, w, 3), np.float64)
    for k in range(3):
        arr[..., k] = cor[k] * (0.75 + 0.5 * xx / w) * (0.85 + 0.3 * yy / h)
    return Image.fromarray(arr.clip(0, 255).astype(np.uint8), "RGB")


def _enviar(nome, img):
    b = io.BytesIO()
    img.save(b, "JPEG", quality=92)
    dados = b.getvalue()
    return imagem.receber(nome, io.BytesIO(dados), len(dados))


def test_tamanho_final_de_cada_formato():
    foto = _foto()
    ed = {"texto": {"frase": "Sua pele merece cuidado", "chave": "Leveza", "fecho": "Agende sua avaliação."}}
    for fmt, f in imagem.formatos().items():
        assert imagem.compor(foto, ed, fmt).size == (f["largura"], f["altura"]), fmt
    assert set(imagem.formatos()) >= {"feed45", "stories", "quadrado", "capa_reels"}


def test_recorte_segue_o_ponto_de_foco_e_nao_sai_da_foto():
    foto = Image.new("RGB", (3000, 1000), (20, 20, 20))
    foto.paste((255, 0, 0), (2500, 400, 2700, 600))          # o "rosto" fica bem à direita
    centro = imagem.recortar(foto, "stories", foco=(2600 / 3000, 0.5))
    assert centro.size == (1080, 1920)
    px = np.asarray(centro)
    assert tuple(px[960, 540]) == (255, 0, 0)               # o ponto de foco está no meio da peça
    padrao = np.asarray(imagem.recortar(foto, "stories"))    # sem foco: meio da foto, sem o vermelho
    assert padrao[..., 0].max() < 60
    for fmt, f in imagem.formatos().items():                 # proporção certa e sempre dentro da foto
        for foco in ((0, 0), (1, 1), (0.5, 0.2)):
            for zoom in (1, 2.5):
                x0, y0, x1, y1 = imagem.caixa_recorte(foto.size, (f["largura"], f["altura"]), foco, zoom)
                assert x0 >= -1e-6 and y0 >= -1e-6 and x1 <= 3000 + 1e-6 and y1 <= 1000 + 1e-6
                assert abs((x1 - x0) / (y1 - y0) - f["largura"] / f["altura"]) < 1e-6
    # arraste salvo de um formato vale só para ele; os outros seguem o ponto de foco geral
    ed = {"foco": {"x": 0.2, "y": 0.5}, "recortes": {"stories": {"x": 0.9, "y": 0.5, "zoom": 2}}}
    assert imagem.recorte_do_formato(ed, "stories") == ((0.9, 0.5), 2.0)
    assert imagem.recorte_do_formato(ed, "feed45") == ((0.2, 0.5), 1.0)


@pytest.mark.parametrize("cor,w,h", [((90, 60, 45), 900, 700),      # pele quente e escura
                                     ((140, 150, 175), 800, 800),    # luz fria, contraste baixo
                                     ((210, 190, 170), 700, 900)])   # clara demais
def test_auto_melhora_sem_deslocar_a_cor_media(cor, w, h):
    foto = _foto(w, h, cor)
    aj = imagem.auto(foto)
    assert aj["temperatura"] == 0
    depois = imagem.aplicar_cor(foto, aj)
    assert imagem.desvio_cor(foto, depois) <= imagem.cfg()["auto"]["max_desvio_cor"]
    luz = lambda im: float(np.asarray(im.convert("L"), float).mean()) / 255
    alvo = imagem.cfg()["auto"]["alvo_luz"]
    assert abs(luz(depois) - alvo) <= abs(luz(foto) - alvo) + 0.01   # a luz chega mais perto do alvo, nunca piora


def test_desvio_de_cor_pega_puxada_de_tom():
    foto = _foto()
    quente = imagem.aplicar_cor(foto, {"temperatura": 100})
    assert imagem.desvio_cor(foto, quente) > imagem.cfg()["auto"]["max_desvio_cor"]
    assert imagem.desvio_cor(foto, imagem.aplicar_cor(foto, {"exposicao": 20})) < 1.0


def test_matriz_igual_a_do_painel_e_limites():
    m = imagem.matriz({})
    assert np.allclose(m, np.hstack([np.eye(3), np.zeros((3, 1))]))
    q = imagem.matriz({"temperatura": 50})
    assert q[0, 0] > 1 and q[2, 2] < 1                      # quente: vermelho sobe, azul desce
    assert imagem.ajustes_limpos({"exposicao": 999, "nitidez": -5}) == {
        "exposicao": 100.0, "contraste": 0.0, "saturacao": 0.0, "temperatura": 0.0, "nitidez": 0.0, "vinheta": 0.0}
    cinza = Image.new("RGB", (40, 40), (128, 128, 128))      # saturação não tinge o cinza
    assert np.asarray(imagem.aplicar_cor(cinza, {"saturacao": 80}))[0, 0].tolist() == [128, 128, 128]
    v = np.asarray(imagem.vinheta(Image.new("RGB", (200, 300), (200, 200, 200)), 80))
    assert v[150, 100, 0] == 200 and v[0, 0, 0] < 120        # o centro fica, a borda escurece


def test_exporta_todos_os_formatos_com_texto_e_logo(raiz):
    ed = _enviar("retrato.jpg", _foto())
    assert ed["antes_depois"] is False
    imagem.salvar(ed["id"], {"texto": {"frase": "Cuidar de você é rotina", "chave": "Autoestima",
                                      "fecho": "Com acompanhamento médico."}, "ajustes": {"exposicao": 10}})
    r = imagem.exportar(ed["id"])
    assert [a["formato"] for a in r["arquivos"]] == list(imagem.formatos())
    for a in r["arquivos"]:
        f = imagem.formatos()[a["formato"]]
        with Image.open(imagem.arquivo_exportado(ed["id"], a["arquivo"])) as im:
            assert im.size == (f["largura"], f["altura"])
        assert (raiz / a["entrega"]).is_file()
    camada = Image.open(io.BytesIO(imagem.camada_png(ed["id"], "stories", 540)))
    assert camada.mode == "RGBA" and camada.size == (540, 960)
    alfa = np.asarray(camada.getchannel("A"))
    assert alfa[480, 4] == 0 and alfa.max() == 255           # transparente fora do cartão, opaco no vidro


def test_antes_e_depois_nao_sai_para_postar(raiz):
    ed = _enviar("paciente antes e depois.jpg", _foto(600, 600))
    assert ed["antes_depois"] is True                        # o nome já denuncia
    with pytest.raises(ValueError, match="antes e depois"):
        imagem.exportar(ed["id"])
    outra = _enviar("perfil.jpg", _foto(600, 600))
    imagem.salvar(outra["id"], {"antes_depois": True})       # marcada na tela
    with pytest.raises(ValueError, match="não sai para postar"):
        imagem.exportar(outra["id"])
    assert not list((raiz / "entregas").rglob("*.jpg")) if (raiz / "entregas").exists() else True


def test_texto_passa_pelo_compliance(raiz):
    ed = _enviar("perfil.jpg", _foto(600, 600))
    imagem.salvar(ed["id"], {"texto": {"frase": "Resultado garantido em 7 dias", "chave": "100%"}})
    rev = imagem.checar_texto(imagem.ler(ed["id"]))
    assert rev["erros"]
    with pytest.raises(ValueError, match="compliance"):
        imagem.exportar(ed["id"])
    assert imagem.checar_texto({"frase": "Cuidado que respeita o seu tempo"})["erros"] == []
    assert imagem.checar_texto({"frase": "pele boa — sempre"})["avisos"]          # travessão e minúscula


def test_envio_recusa_o_que_nao_e_foto_e_caminho_estranho(raiz):
    with pytest.raises(ValueError):
        imagem.receber("video.mov", io.BytesIO(b"x"), 1)
    with pytest.raises(ValueError):
        imagem.receber("falsa.jpg", io.BytesIO(b"nao sou foto"), 12)
    with pytest.raises(ValueError):
        imagem.pasta_da("../../etc")
    assert imagem.recentes() == []
