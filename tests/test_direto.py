"""A final e a prévia gravadas direto dos quadros (exportar.Direto): padrão do Instagram, limite de tamanho (a final
que passa do limite é ajustada em 2 passes; a prévia leva o teto embutido na taxa), reservas quando um codificador
falha, a prova de cor do quadro convertido no app e a folha de contato do laço."""
import io
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from divine_studio import acelera, render
from divine_studio import exportar as exp_mod
from divine_studio.compositor import Camada
from divine_studio.config import load
from divine_studio.templates.divine import Plano

W, H, DUR, LADO = 180, 320, 2.0, 40
CORES = [(0, 0, 0), (255, 255, 255), (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (0, 255, 255),
         (255, 0, 255), (128, 128, 128), (201, 169, 97), (232, 190, 160), (120, 72, 48)]


def _quadro_base() -> np.ndarray:
    """Blocos lisos de cor conhecida (preto, branco, primárias, dourado da marca, tons de pele)."""
    q = np.zeros((H, W, 3), np.uint8)
    k = 0
    for y in range(0, H, LADO):
        for x in range(0, W, LADO):
            q[y:y + LADO, x:x + LADO] = CORES[k % len(CORES)]
            k += 1
    return q


def _base(pasta: Path, ruido: bool = False) -> Path:
    arq = pasta / ("ruido.mov" if ruido else "base.mov")
    cor = list(render.COR_BT709)                                 # a base marcada em bt709, como a do app
    if ruido:
        cor[1] = "noise=alls=40:allf=t," + cor[1]
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "30",
                          "-i", "-", *cor, "-c:v", "libx264", "-g", "1", "-crf", "1", "-pix_fmt", "yuv444p", str(arq)],
                         stdin=subprocess.PIPE)
    p.communicate(_quadro_base().tobytes() * int(DUR * 30))
    assert p.returncode == 0
    return arq


def _wav(pasta: Path) -> Path:
    arq = pasta / "mix.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=440:d={DUR}", "-ac", "2", "-ar", "48000",
                    str(arq)], check=True)
    return arq


def _plano() -> Plano:
    img = Image.new("RGBA", (120, 40), (204, 189, 145, 255))     # cartão parado, alinhado com os blocos da base
    return Plano(camadas=[Camada(img, 40, 80, 0.3, 1.5, entrada=0.2, saida=0.2, deslize=0, nome="msg0_titulo",
                                 texto="Pele com viço")],
                 inicio_fechamento=1.6, duracao_total=DUR, hook_fim=0.3)


OPCOES: list = []            # as opções do FFmpeg de cada volta do laço na última chamada de _gravar


def _passe(opcoes: list) -> str:
    return opcoes[opcoes.index("-pass") + 1] if "-pass" in opcoes else ""


def _gravar(pasta: Path, nome: str, base: Path, wav: Path, rapido: bool = False, limite_mb: float = 0, ao_quadro=None):
    d = exp_mod.Direto(pasta / nome, wav, DUR, limite_mb=limite_mb, rapido=rapido, tamanho=(W, H))
    entradas = []
    OPCOES.clear()

    def laco(opcoes, arquivo, entrada_yuv=None):
        entradas.append(entrada_yuv)
        OPCOES.append(list(opcoes))
        return render.renderizar(base, _plano(), W, H, 30, wav, arquivo, DUR, rapido=rapido, codificador=opcoes,
                                 entrada_yuv=entrada_yuv, ao_quadro=ao_quadro)
    return d.gravar(laco), entradas


def _info(arq: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_type,codec_name,profile,width,height,pix_fmt,r_frame_rate,avg_frame_rate,"
                        "color_space,color_primaries,color_transfer,color_range,sample_rate,nb_frames",
                        "-of", "json", str(arq)], capture_output=True, text=True, check=True)
    return {s["codec_type"]: s for s in json.loads(r.stdout)["streams"]}


def _atomos(arq: Path) -> list:
    dados, pos, out = arq.read_bytes(), 0, []
    while pos + 8 <= len(dados):
        tam = int.from_bytes(dados[pos:pos + 4], "big")
        out.append(dados[pos + 4:pos + 8].decode("latin-1"))
        if tam < 8:
            break
        pos += tam
    return out


def _quadros(arq: Path, w: int, h: int) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(arq), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w, 3).astype(np.int16)


def _miolos(q: np.ndarray, lado: int, margem: int) -> np.ndarray:
    """Só o miolo de cada bloco liso (na borda entram o filtro de croma e o de tamanho, que não são a cor)."""
    h, w = q.shape[-3:-1]
    m = np.zeros((h, w), bool)
    for y in range(0, h, lado):
        for x in range(0, w, lado):
            m[y + margem:y + lado - margem, x + margem:x + lado - margem] = True
    return q[..., m, :]


@pytest.fixture
def prova_isolada(tmp_path, monkeypatch):
    """A prova de cor guardada vai para uma pasta do teste (nunca para a pasta temporária de verdade)."""
    pasta = tmp_path / "temporaria"
    pasta.mkdir()
    monkeypatch.setattr(exp_mod.tempfile, "gettempdir", lambda: str(pasta))
    monkeypatch.delenv("DIVINE_SEM_YUV", raising=False)
    exp_mod.yuv_no_app.cache_clear()
    yield pasta
    monkeypatch.undo()
    exp_mod.yuv_no_app.cache_clear()
    acelera._reiniciar()


@pytest.fixture
def com_opencv(prova_isolada, monkeypatch):
    pytest.importorskip("cv2")
    monkeypatch.delenv("DIVINE_SEM_OPENCV", raising=False)
    acelera._reiniciar()
    assert acelera.tem_opencv()
    return prova_isolada


# ---------------------------------------------------------------- a prova de cor

def test_prova_de_cor_passa_e_fica_guardada(com_opencv, monkeypatch, capsys):
    ok, motivo = exp_mod._provar_yuv()
    assert ok and "cor igual" in motivo
    assert exp_mod.yuv_no_app() is True
    guardadas = list(com_opencv.glob("divine_studio_prova_yuv_*.json"))
    assert len(guardadas) == 1 and json.loads(guardadas[0].read_text(encoding="utf-8"))["ok"] is True

    def nao_devia(*a):
        raise AssertionError("a prova guardada vale: não era para provar de novo")
    monkeypatch.setattr(exp_mod, "_provar_yuv", nao_devia)
    exp_mod.yuv_no_app.cache_clear()
    assert exp_mod.yuv_no_app() is True
    assert "aviso" not in capsys.readouterr().out


def test_prova_que_falha_desliga_com_um_aviso_so(com_opencv, monkeypatch, capsys):
    monkeypatch.setattr(exp_mod, "_provar_yuv", lambda: (False, "cor diferente da do FFmpeg (9 níveis)"))
    assert exp_mod.yuv_no_app() is False
    saida = capsys.readouterr().out
    assert saida.count("conversão de cor rápida desligada") == 1 and "9 níveis" in saida
    exp_mod.yuv_no_app.cache_clear()
    assert exp_mod.yuv_no_app() is False                       # vem do arquivo guardado: sem aviso repetido
    assert capsys.readouterr().out == ""
    d = exp_mod.Direto(com_opencv / "x.mp4", None, DUR, limite_mb=0, tamanho=(W, H))
    assert d.entrada_yuv() is None and "-vf" in d.args(hardware=False, yuv=False)


def test_prova_que_da_erro_fica_no_caminho_de_sempre(com_opencv, monkeypatch, capsys):
    def explode():
        raise RuntimeError("biblioteca com defeito")
    monkeypatch.setattr(exp_mod, "_provar_yuv", explode)
    assert exp_mod.yuv_no_app() is False
    assert "biblioteca com defeito" in capsys.readouterr().out


@pytest.mark.parametrize("kr,kb,faixa", [(0.299, 0.114, True), (0.2126, 0.0722, False)])
def test_prova_pega_matriz_ou_faixa_de_cor_errada(com_opencv, monkeypatch, kr, kb, faixa):
    """Conta de cor errada no app (bt601 no lugar de bt709, ou faixa cheia) não passa: aí o FFmpeg converte."""
    kg = 1.0 - kr - kb
    m = np.array([[kr, kg, kb], [-kr / (2 * (1 - kb)), -kg / (2 * (1 - kb)), 0.5],
                  [0.5, -kg / (2 * (1 - kr)), -kb / (2 * (1 - kr))]], np.float64)
    if faixa:
        m[0] *= 219.0 / 255.0
        m[1:] *= 224.0 / 255.0
    errada = np.hstack([m, np.array([[16.0 if faixa else 0.0], [128.0], [128.0]])]).astype(np.float32)
    monkeypatch.setattr(acelera, "_YUV709", errada)
    ok, motivo = exp_mod._provar_yuv()
    assert not ok and "cor diferente" in motivo


def test_yuv_desligado_pela_variavel_pela_regra_e_sem_opencv(prova_isolada, monkeypatch):
    def nao_devia():
        raise AssertionError("desligado: nem prova")
    monkeypatch.setattr(exp_mod, "_provar_yuv", nao_devia)
    monkeypatch.setenv("DIVINE_SEM_YUV", "1")
    assert exp_mod.yuv_no_app() is False
    monkeypatch.delenv("DIVINE_SEM_YUV")
    exp_mod.yuv_no_app.cache_clear()
    monkeypatch.setitem(load("exportacao")["direto"], "yuv", "nao")
    assert exp_mod.yuv_no_app() is False
    monkeypatch.setitem(load("exportacao")["direto"], "yuv", "auto")
    exp_mod.yuv_no_app.cache_clear()
    monkeypatch.setenv("DIVINE_SEM_OPENCV", "1")
    acelera._reiniciar()
    assert exp_mod.yuv_no_app() is False
    assert not list(prova_isolada.glob("*.json"))


# ---------------------------------------------------------------- a gravação

def test_final_direta_no_padrao_do_instagram_com_a_mesma_cor_nos_dois_modos(com_opencv, tmp_path, monkeypatch):
    base, wav = _base(tmp_path), _wav(tmp_path)
    r, entradas = _gravar(tmp_path, "final.mp4", base, wav)
    assert entradas == [(W, H)] and r["codificador"] == "libx264" and not r["dois_passes"]   # já foi em YUV, de 1ª
    arq = Path(r["arquivo"])
    assert arq == tmp_path / "final.mp4" and not (tmp_path / ".tmp_final.mp4").exists()
    s = _info(arq)
    v, a = s["video"], s["audio"]
    assert (v["codec_name"], v["profile"], v["pix_fmt"], v["width"], v["height"]) == ("h264", "High", "yuv420p", W, H)
    assert v["r_frame_rate"] == "30/1" and v["avg_frame_rate"] == "30/1" and int(v["nb_frames"]) == 60
    assert (v["color_space"], v["color_primaries"], v["color_transfer"], v["color_range"]) == \
        ("bt709", "bt709", "bt709", "tv")
    assert a["codec_name"] == "aac" and a["sample_rate"] == "48000"
    at = _atomos(arq)
    assert at.index("moov") < at.index("mdat")                   # +faststart: começa a tocar antes de baixar tudo

    monkeypatch.setenv("DIVINE_SEM_YUV", "1")                    # o caminho de sempre: RGB, o FFmpeg converte
    exp_mod.yuv_no_app.cache_clear()
    r2, entradas2 = _gravar(tmp_path, "final_rgb.mp4", base, wav)
    assert entradas2 == [None]
    A, B = _quadros(arq, W, H), _quadros(Path(r2["arquivo"]), W, H)
    assert A.shape == B.shape == (60, H, W, 3)
    dif = np.abs(A - B)
    assert float(dif.mean()) < 2.0                               # o quadro inteiro (bordas de croma incluídas)
    for i in (5, 25, 40):        # sem texto, com o cartão cheio e com ele saindo: a cor de cada área lisa é a mesma
        assert int(_miolos(dif[i], LADO, 8).max()) <= 5, i
    original = _quadro_base().astype(np.int16)                   # e fiel ao quadro que entrou (antes de qualquer texto)
    assert int(_miolos(np.abs(A[5] - original), LADO, 8).max()) <= 5
    assert int(_miolos(np.abs(B[5] - original), LADO, 8).max()) <= 5
    cartao = np.abs(A[25][88:112, 48:152] - (204, 189, 145))     # o cartão do texto, na cor em que foi desenhado
    assert int(cartao.max()) <= 5


def test_previa_direta_ja_vai_no_tamanho_menor(com_opencv, tmp_path, monkeypatch):
    monkeypatch.setitem(load("exportacao")["previa"], "largura", 90)
    monkeypatch.setitem(load("exportacao")["previa"], "crf", 4)          # pouca compressão: o teste é da cor
    base, wav = _base(tmp_path), _wav(tmp_path)
    r, entradas = _gravar(tmp_path, "x_PREVIA.mp4", base, wav, rapido=True)
    assert entradas == [(90, 160)]                               # o app já entrega o quadro reduzido
    v = _info(Path(r["arquivo"]))["video"]
    assert (v["width"], v["height"], v["pix_fmt"], v["color_space"], v["color_range"]) == (90, 160, "yuv420p", "bt709", "tv")
    monkeypatch.setenv("DIVINE_SEM_YUV", "1")
    exp_mod.yuv_no_app.cache_clear()
    r2, entradas2 = _gravar(tmp_path, "y_PREVIA.mp4", base, wav, rapido=True)
    assert entradas2 == [None]
    A, B = _quadros(Path(r["arquivo"]), 90, 160), _quadros(Path(r2["arquivo"]), 90, 160)
    for i in (5, 25, 40):
        assert int(_miolos(np.abs(A[i] - B[i]), LADO // 2, 6).max()) <= 6, i
    pequeno = _quadro_base().astype(np.int16)[::2, ::2]
    assert int(_miolos(np.abs(A[5] - pequeno), LADO // 2, 6).max()) <= 6


def test_tamanho_da_previa_e_da_final(com_opencv):
    d = exp_mod.Direto(com_opencv / "a.mp4", None, 30.0, limite_mb=0, tamanho=(1080, 1920))
    assert d.entrada_yuv() == (1080, 1920)
    p = exp_mod.Direto(com_opencv / "a_PREVIA.mp4", None, 30.0, limite_mb=0, rapido=True, tamanho=(1080, 1920))
    assert p.entrada_yuv() == (720, 1280)
    tv = exp_mod.Direto(com_opencv / "tv_PREVIA.mp4", None, 30.0, limite_mb=0, rapido=True, tv=True, tamanho=(1920, 1080))
    assert tv.entrada_yuv() == (720, 406)
    assert exp_mod.Direto(com_opencv / "b.mp4", None, 30.0, limite_mb=0).entrada_yuv() is None      # sem o tamanho
    assert exp_mod.Direto(com_opencv / "c.mp4", None, 30.0, limite_mb=0, tamanho=(1081, 1920)).entrada_yuv() is None


def test_opcoes_do_ffmpeg_com_e_sem_a_cor_feita_no_app(prova_isolada):
    d = exp_mod.Direto(prova_isolada / "a.mp4", None, 34.1, limite_mb=30, tamanho=(1080, 1920))
    com, sem = d.args(hardware=False, yuv=True), d.args(hardware=False, yuv=False)
    assert "-vf" not in com
    assert "out_color_matrix=bt709:out_range=tv" in sem[sem.index("-vf") + 1]
    for op in (com, sem):
        assert op[op.index("-color_range") + 1] == "tv" and op[op.index("-colorspace") + 1] == "bt709"
        assert op[op.index("-movflags") + 1] == "+faststart" and op[-2:] == ["-f", "mp4"]
        assert op[op.index("-crf") + 1] == str(load("exportacao")["video"]["crf"])
        assert "-maxrate" not in op and "-b:v" not in op          # a final sai na qualidade cheia da regra
        assert "-pass" not in op
    um = d.args(hardware=False, yuv=True, passe=("1", "/x/passe"))            # a mesma gravação, guardando a análise
    assert [o for o in um if o not in ("-pass", "1", "-fastfirstpass", "0", "-passlogfile", "/x/passe")] == com
    k = um.index("-pass")
    assert um[k:k + 6] == ["-pass", "1", "-fastfirstpass", "0", "-passlogfile", "/x/passe"]
    dois = d.args(hardware=False, yuv=True, passe=("2", "/x/passe", 6423))    # o 2º passe: bitrate exato, sem crf
    k = dois.index("-b:v")
    assert dois[k:k + 6] == ["-b:v", "6423k", "-pass", "2", "-passlogfile", "/x/passe"]
    assert "-crf" not in dois and "-maxrate" not in dois and "-fastfirstpass" not in dois
    assert dois[:k] == com[:com.index("-crf")] and dois[k + 6:] == com[com.index("-crf") + 2:]
    p = exp_mod.Direto(prova_isolada / "p_PREVIA.mp4", None, 34.1, limite_mb=0, rapido=True, tamanho=(1080, 1920))
    assert p.args(hardware=False)[1].startswith("scale=720:-2:flags=bilinear:out_color_matrix=bt709")
    assert "-vf" not in p.args(hardware=False, yuv=True)


def test_teto_de_taxa_so_na_previa_ou_quando_a_regra_pede(prova_isolada, monkeypatch):
    regra = load("exportacao")["direto"]
    assert regra["final_no_limite"] == "dois_passes"             # o padrão: a regra de qualidade de sempre
    final = exp_mod.Direto(prova_isolada / "a.mp4", None, 34.1, limite_mb=30, tamanho=(1080, 1920))
    teto = final.teto_kbps()
    assert teto == int(30 * 0.97 * 8000 / (34.1 + 0.9 * 2.0)) - 192
    assert (teto + 192) * (34.1 + 0.9 * 2.0) / 8000 <= 30 * 0.97          # o pior caso da taxa cabe no limite
    assert not final.teto_embutido and "-maxrate" not in final.args(hardware=False)
    previa = exp_mod.Direto(prova_isolada / "p_PREVIA.mp4", None, 34.1, limite_mb=30, rapido=True, tamanho=(1080, 1920))
    op = previa.args(hardware=False)                             # a prévia é para assistir: sempre numa passada
    assert previa.teto_embutido
    assert op[op.index("-maxrate") + 1] == f"{teto}k" and op[op.index("-bufsize") + 1] == f"{teto * 2}k"
    for valor, embutido in (("teto", True), ("Teto", True), ("dois_passes", False), ("qualquer coisa", False)):
        monkeypatch.setitem(regra, "final_no_limite", valor)
        d = exp_mod.Direto(prova_isolada / "b.mp4", None, 34.1, limite_mb=30, tamanho=(1080, 1920))
        op = d.args(hardware=False)
        assert d.teto_embutido is embutido and ("-maxrate" in op) is embutido, valor
        if embutido:
            assert op[op.index("-maxrate") + 1] == f"{teto}k" and op[op.index("-crf") + 1] == str(d.v["crf"])
    monkeypatch.delitem(regra, "final_no_limite")                # regra antiga, sem a chave: 2 passes, como sempre
    assert not exp_mod.Direto(prova_isolada / "c.mp4", None, 34.1, limite_mb=30, tamanho=(1080, 1920)).teto_embutido
    monkeypatch.setitem(regra, "final_no_limite", "teto")
    livre = exp_mod.Direto(prova_isolada / "d.mp4", None, 34.1, limite_mb=0, tamanho=(1080, 1920))
    assert livre.teto_kbps() is None and "-maxrate" not in livre.args(hardware=False)       # sem limite, sem teto


def test_final_acima_do_limite_e_ajustada_em_2_passes_e_segue_no_padrao(prova_isolada, tmp_path, capsys):
    """O padrão: grava na qualidade cheia da regra, guardando a análise; só se o arquivo passar do limite, o laço
    roda de novo e o 2º passe sai direto dos quadros, no tamanho exato (nenhum arquivo é recodificado)."""
    base, wav = _base(tmp_path, ruido=True), _wav(tmp_path)
    livre, _ = _gravar(tmp_path, "livre.mp4", base, wav)
    cheio = Path(livre["arquivo"]).stat().st_size
    assert cheio > 600_000 and not livre["dois_passes"]          # sem limite, este vídeo cheio de ruído passa muito
    assert [_passe(o) for o in OPCOES] == [""]                   # sem limite não há o que guardar
    folgado, entradas = _gravar(tmp_path, "folgado.mp4", base, wav, limite_mb=5)
    assert not folgado["dois_passes"] and len(entradas) == 1     # coube: fica a qualidade cheia, nada é refeito
    assert [_passe(o) for o in OPCOES] == ["1"] and "-crf" in OPCOES[0] and "-b:v" not in OPCOES[0]
    assert _quadros(Path(folgado["arquivo"]), W, H).tobytes() == _quadros(Path(livre["arquivo"]), W, H).tobytes()
    assert abs(Path(folgado["arquivo"]).stat().st_size - cheio) <= 2048      # guardar a análise não muda o arquivo
    assert "ajustando" not in capsys.readouterr().out

    r, entradas = _gravar(tmp_path, "justo.mp4", base, wav, limite_mb=0.3)
    saida = capsys.readouterr().out
    passes = [_passe(o) for o in OPCOES]
    assert r["dois_passes"] and passes[0] == "1" and passes[1:] and set(passes[1:]) == {"2"}
    assert len(entradas) == len(passes) and len(set(entradas)) == 1          # o ajuste sai do laço, do mesmo jeito
    assert all("-b:v" in o and "-crf" not in o for o in OPCOES[1:])
    assert "acima do limite de 0.3 MB: ajustando o tamanho em 2 passes" in saida and "direto dos quadros" in saida
    assert "aviso" not in saida and "a partir do arquivo" not in saida
    arq = Path(r["arquivo"])
    assert arq.stat().st_size <= 300_000 and r["mb"] <= 0.3
    assert arq.stat().st_size >= 200_000                         # e usa o espaço que tem: não encolhe além da conta
    s, s0 = _info(arq), _info(Path(livre["arquivo"]))
    v, a = s["video"], s["audio"]
    assert (v["codec_name"], v["profile"], v["pix_fmt"], v["width"], v["height"]) == ("h264", "High", "yuv420p", W, H)
    assert v["r_frame_rate"] == "30/1" and v["avg_frame_rate"] == "30/1" and int(v["nb_frames"]) == 60
    assert (v["color_space"], v["color_primaries"], v["color_transfer"], v["color_range"]) == \
        ("bt709", "bt709", "bt709", "tv")
    assert a["codec_name"] == "aac" and a["sample_rate"] == "48000"
    assert a["nb_frames"] == s0["audio"]["nb_frames"]            # o áudio é copiado (já estava no volume certo)
    at = _atomos(arq)
    assert at.index("moov") < at.index("mdat")
    assert not [f.name for f in tmp_path.iterdir() if f.name.startswith(".tmp")]             # nada pela metade
    # a imagem ajustada é a mesma cena (só mais comprimida): a cor média de cada bloco não sai do lugar
    A, B = _quadros(arq, W, H), _quadros(Path(livre["arquivo"]), W, H)
    assert A.shape == B.shape == (60, H, W, 3)
    col = W // LADO * LADO                                       # só os blocos inteiros
    for i in (5, 25, 40):
        blocos = np.abs(A[i][:, :col].reshape(H // LADO, LADO, col // LADO, LADO, 3).mean(axis=(1, 3))
                        - B[i][:, :col].reshape(H // LADO, LADO, col // LADO, LADO, 3).mean(axis=(1, 3)))
        assert float(blocos.max()) <= 6, i


def test_segundo_passe_que_para_ajusta_a_partir_do_arquivo_gravado(prova_isolada, tmp_path, capsys):
    base, wav = _base(tmp_path, ruido=True), _wav(tmp_path)
    d = exp_mod.Direto(tmp_path / "v.mp4", wav, DUR, limite_mb=0.3, tamanho=(W, H))
    passes = []

    def laco(opcoes, arquivo, entrada_yuv=None):
        passes.append(_passe(opcoes))
        if passes[-1] == "2":
            Path(arquivo).write_bytes(b"pela metade")
            raise render.FalhaNoCodificador("parou no meio")
        return render.renderizar(base, _plano(), W, H, 30, wav, arquivo, DUR, codificador=opcoes, entrada_yuv=entrada_yuv)
    r = d.gravar(laco)
    saida = capsys.readouterr().out
    assert passes == ["1", "2"] and r["dois_passes"]
    assert "o ajuste direto dos quadros parou (parou no meio)" in saida and "a partir do arquivo gravado" in saida
    arq = Path(r["arquivo"])
    assert arq.stat().st_size <= 300_000
    s = _info(arq)
    assert s["video"]["color_space"] == "bt709" and s["video"]["pix_fmt"] == "yuv420p" and int(s["video"]["nb_frames"]) == 60
    assert s["audio"]["codec_name"] == "aac"
    assert not [f.name for f in tmp_path.iterdir() if f.name.startswith(".tmp")]


def test_ajuste_de_tamanho_que_para_nao_deixa_nada_pela_metade(prova_isolada, tmp_path, monkeypatch):
    d = exp_mod.Direto(tmp_path / "v.mp4", None, DUR, limite_mb=1, tamanho=(W, H))
    passos = []

    def laco(opcoes, arquivo, entrada_yuv=None):                 # um arquivo acima do limite
        Path(arquivo).write_bytes(b"0" * 2_000_000)
        return 0.1

    def ffmpeg_que_para(cmd):
        passos.append("2" if "2" in cmd[cmd.index("-pass") + 1] else "1")
        if passos[-1] == "2":
            Path(cmd[-1]).write_bytes(b"pela metade")
            raise SystemExit("Erro no FFmpeg: disco cheio")
    monkeypatch.setattr(exp_mod, "probe", lambda arq: {"duracao": DUR})
    monkeypatch.setattr(exp_mod, "_rodar_simples", ffmpeg_que_para)
    with pytest.raises(SystemExit):
        d.gravar(laco)
    assert passos == ["1", "2"]
    assert not [f.name for f in tmp_path.iterdir() if f.suffix == ".mp4"]                    # nem final, nem resto


def test_teto_embutido_numa_passada_so_na_previa_e_na_final_que_pede(prova_isolada, tmp_path, monkeypatch, capsys):
    base, wav = _base(tmp_path, ruido=True), _wav(tmp_path)
    monkeypatch.setitem(load("exportacao")["previa"], "largura", W)
    monkeypatch.setitem(load("exportacao")["previa"], "crf", 4)          # pouca compressão: sem teto, passa do limite
    solta, _ = _gravar(tmp_path, "solta_PREVIA.mp4", base, wav, rapido=True)
    assert Path(solta["arquivo"]).stat().st_size > 600_000
    previa, entradas = _gravar(tmp_path, "x_PREVIA.mp4", base, wav, rapido=True, limite_mb=0.3)
    assert Path(previa["arquivo"]).stat().st_size <= 300_000 and not previa["dois_passes"] and len(entradas) == 1
    assert "-maxrate" in OPCOES[0] and "-pass" not in OPCOES[0]
    monkeypatch.setitem(load("exportacao")["direto"], "final_no_limite", "teto")
    final, entradas = _gravar(tmp_path, "teto.mp4", base, wav, limite_mb=0.3)
    assert Path(final["arquivo"]).stat().st_size <= 300_000 and not final["dois_passes"] and len(entradas) == 1
    assert "-maxrate" in OPCOES[0] and "-pass" not in OPCOES[0]
    assert _info(Path(final["arquivo"]))["video"]["pix_fmt"] == "yuv420p"
    assert "ajustando" not in capsys.readouterr().out            # nenhuma das duas foi codificada de novo


def test_gravacao_em_yuv_que_para_refaz_pelo_caminho_de_reserva(com_opencv, tmp_path, capsys):
    base, wav = _base(tmp_path), _wav(tmp_path)
    d = exp_mod.Direto(tmp_path / "v.mp4", wav, DUR, limite_mb=0, tamanho=(W, H))
    entradas = []

    def laco(opcoes, arquivo, entrada_yuv=None):
        entradas.append(entrada_yuv)
        if entrada_yuv:
            Path(arquivo).write_bytes(b"pela metade")
            raise render.FalhaNoCodificador("parou")
        return render.renderizar(base, _plano(), W, H, 30, wav, arquivo, DUR, codificador=opcoes)
    r = d.gravar(laco)
    assert entradas == [(W, H), None] and "caminho de reserva" in capsys.readouterr().out
    assert _info(Path(r["arquivo"]))["video"]["color_space"] == "bt709"

    def sempre_falha(opcoes, arquivo, entrada_yuv=None):
        Path(arquivo).write_bytes(b"pela metade")
        raise render.FalhaNoCodificador("parou de vez")
    d2 = exp_mod.Direto(tmp_path / "w.mp4", wav, DUR, limite_mb=0, tamanho=(W, H))
    with pytest.raises(render.FalhaNoCodificador):
        d2.gravar(sempre_falha)
    assert not (tmp_path / "w.mp4").exists() and not (tmp_path / ".tmp_w.mp4").exists()      # nada pela metade


def test_hardware_que_falha_ou_passa_do_limite_refaz_no_libx264(com_opencv, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(exp_mod, "codificador_h264", lambda v=None: "h264_videotoolbox")     # aqui ele não existe
    base, wav = _base(tmp_path), _wav(tmp_path)
    r, entradas = _gravar(tmp_path, "h.mp4", base, wav)
    assert "refazendo no libx264" in capsys.readouterr().out
    assert r["codificador"] == "libx264" and entradas == [(W, H), (W, H)]
    assert _info(Path(r["arquivo"]))["video"]["profile"] == "High"

    d = exp_mod.Direto(tmp_path / "g.mp4", wav, DUR, limite_mb=1, tamanho=(W, H))
    usados = []

    def laco(opcoes, arquivo, entrada_yuv=None):                 # o "hardware" grava um arquivo acima do limite
        hw = "h264_videotoolbox" in opcoes
        assert _passe(opcoes) == ("" if hw else "1")             # a análise do x264 só existe no libx264
        usados.append("hardware" if hw else "libx264")
        Path(arquivo).write_bytes(b"0" * (2_000_000 if hw else 200_000))
        return 0.1
    r = d.gravar(laco)
    assert usados == ["hardware", "libx264"] and r["codificador"] == "libx264" and r["mb"] == 0.2
    assert "passou do limite" in capsys.readouterr().out


def test_quando_gravar_direto(monkeypatch):
    exp = load("exportacao")
    assert exp_mod.pode_direto(rapido=True) and exp_mod.pode_direto()
    assert exp_mod.pode_direto(alta_qualidade=True, rapido=True)             # a prévia vai direto sempre
    assert not exp_mod.pode_direto(alta_qualidade=True)                      # final em HEVC: 2 passes, pelo master
    monkeypatch.setitem(exp["alta_qualidade"], "final_hevc", False)
    assert exp_mod.pode_direto(alta_qualidade=True)
    monkeypatch.setitem(exp["direto"], "previa", False)
    assert not exp_mod.pode_direto(rapido=True) and exp_mod.pode_direto()
    monkeypatch.setitem(exp["direto"], "ligado", False)
    assert not exp_mod.pode_direto() and not exp_mod.pode_direto(rapido=True)
    monkeypatch.setitem(exp, "direto", False)
    assert not exp_mod.pode_direto()
    monkeypatch.delitem(exp, "direto")
    assert exp_mod.pode_direto() and exp_mod.pode_direto(rapido=True)        # sem a regra: ligado


# ---------------------------------------------------------------- folha de contato e gravador

def test_folha_de_contato_feita_no_laco_igual_a_do_video_pronto(com_opencv, tmp_path):
    base, wav = _base(tmp_path), _wav(tmp_path)
    folha = exp_mod.FolhaDoLaco(DUR, 30)
    assert not folha.completa()
    r, _ = _gravar(tmp_path, "f.mp4", base, wav, ao_quadro=folha.quadro)
    assert folha.completa()
    do_laco = folha.salvar(tmp_path / "laco.jpg")
    do_video = exp_mod.quadros(Path(r["arquivo"]), tmp_path / "video.jpg")
    with Image.open(do_laco) as a, Image.open(do_video) as b:
        assert a.size == b.size == (6 * 240 + 5 * 6, acelera.altura_par(240, W, H))
        dif = np.abs(np.asarray(a.convert("RGB"), np.int16) - np.asarray(b.convert("RGB"), np.int16))
    assert float(dif.mean()) < 6.0                               # os mesmos 6 momentos do vídeo


def test_folha_de_contato_de_video_curto_e_incompleta():
    q = np.full((H, W, 3), 90, np.uint8)
    curta = exp_mod.FolhaDoLaco(0.1, 30)                         # 3 quadros para 6 lugares: repete
    for i in range(3):
        curta.quadro(i, q)
    assert curta.completa()
    faltando = exp_mod.FolhaDoLaco(2.0, 30)
    faltando.quadro(0, q)
    faltando.quadro(5, q)                                        # só o 1º dos 6 momentos (5, 15, 25, ...)
    assert not faltando.completa()
    antes = q.copy()
    exp_mod.FolhaDoLaco(2.0, 30).quadro(5, q)
    assert np.array_equal(q, antes)                              # só olha o quadro


class _Cano:
    def __init__(self, quebrar_em: int | None = None):
        self.stdin, self.n, self.quebrar_em = io.BytesIO(), 0, quebrar_em
        escrever = self.stdin.write

        def write(b):
            self.n += 1
            if self.quebrar_em is not None and self.n > self.quebrar_em:
                raise BrokenPipeError("o codificador fechou")
            return escrever(bytes(b))
        self.stdin.write = write
        self.dados = b""
        fechar = self.stdin.close

        def close():
            self.dados = self.stdin.getvalue()
            fechar()
        self.stdin.close = close

    def wait(self):
        return 0

    def kill(self):
        pass


@pytest.mark.parametrize("folga", [0, 3])
def test_gravador_converte_na_ordem_e_avisa_quando_o_codificador_para(folga):
    quadros = [np.full((4, 6, 3), k, np.uint8) for k in range(1, 9)]
    cano = _Cano()
    g = render._Gravador(cano, folga, converter=lambda q: (q[:, :3] * 2).reshape(-1))        # menor e outro valor
    for q in quadros:
        g.gravar(q)
    assert g.fechar() == 0 and g.erro is None
    assert cano.dados == b"".join(bytes([2 * k]) * 36 for k in range(1, 9))
    assert all(int(q[0, 0, 0]) == k for k, q in enumerate(quadros, 1))       # o quadro composto não muda

    cano = _Cano()
    g = render._Gravador(cano, folga)                                         # sem conversão: o quadro como veio
    g.gravar(quadros[0][:, ::2])                                              # fatia não contígua também vai inteira
    g.fechar()
    assert cano.dados == bytes([1]) * 36

    quebrado = render._Gravador(_Cano(quebrar_em=2), folga)
    with pytest.raises(render.FalhaNoCodificador):
        for q in quadros * 4:
            quebrado.gravar(q)
    quebrado.abortar()
    assert isinstance(quebrado.erro, BrokenPipeError)

    def conversao_ruim(q):
        raise ValueError("tamanho ímpar")
    ruim = render._Gravador(_Cano(), folga, converter=conversao_ruim)
    with pytest.raises(render.FalhaNoCodificador):
        for q in quadros * 4:
            ruim.gravar(q)
    ruim.abortar()
    assert isinstance(ruim.erro, ValueError)
