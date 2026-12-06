"""Editor de imagens: post, capa e Stories com acabamento de app profissional (tela "Editar foto" do painel).

Uma foto, todos os formatos de uma vez (config/imagem.yaml):
  - formatos prontos: Feed 4:5, Stories 9:16, Quadrado e Capa do Reels (com a área que a grade do perfil mostra)
  - recorte arrastando, com ponto de foco (o mesmo ponto centraliza todos os formatos)
  - ajustes (exposição, contraste, saturação, temperatura, nitidez, vinheta): a MESMA matriz de cor vai para o
    navegador (feColorMatrix, prévia ao vivo) e para o Pillow (arquivo final), então a prévia é igual ao que sai
  - "✦ Auto": luz e contraste melhores sem mudar a cor natural (a cor média anda no máximo auto.max_desvio_cor %)
  - texto Liquid Glass (frase, PALAVRA-CHAVE dourada e fecho) no cartão de vidro do stories_glass, e logo discreto
  - texto escrito passa pelo compliance; foto marcada como antes e depois de paciente não sai para postar

Cada foto vive em projetos/.imagens/<id>/ (original, edicao.json e saida/); o exportado ganha cópia em
entregas/AAAA-MM/Fotos.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .config import ROOT, load, slug

EXT = (".jpg", ".jpeg", ".png", ".webp")
AJUSTES = ("exposicao", "contraste", "saturacao", "temperatura", "nitidez", "vinheta")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}$")
_TRAVA = threading.Lock()


def cfg() -> dict:
    return load("imagem")


def formatos() -> dict:
    return cfg()["formatos"]


def pasta_trabalho() -> Path:
    return ROOT / str(cfg().get("pasta_trabalho", "projetos/.imagens"))


# ---------------------------------------------------------------- ajustes de cor (iguais no navegador)

def ajustes_limpos(a: dict | None) -> dict:
    lim = cfg()["ajustes"]
    out = {}
    for k in AJUSTES:
        try:
            v = float((a or {}).get(k) or 0)
        except (TypeError, ValueError):
            v = 0.0
        out[k] = max(float(lim[k]["min"]), min(float(lim[k]["max"]), v))
    return out


def matriz(a: dict | None) -> np.ndarray:
    """Matriz 3x4 (RGB de 0 a 1 mais deslocamento): exposição, contraste, saturação e temperatura, nesta ordem.
    O painel monta a mesma conta em imagem.js (matriz) e aplica num feColorMatrix em sRGB."""
    c = cfg()["ajustes"]
    a = ajustes_limpos(a)
    b = 1 + a["exposicao"] * float(c["exposicao"]["fator"])
    k = 1 + a["contraste"] * float(c["contraste"]["fator"])
    s = 1 + a["saturacao"] * float(c["saturacao"]["fator"])
    t = a["temperatura"] * float(c["temperatura"]["fator"])
    S = np.array([[0.213 + 0.787 * s, 0.715 - 0.715 * s, 0.072 - 0.072 * s],
                  [0.213 - 0.213 * s, 0.715 + 0.285 * s, 0.072 - 0.072 * s],
                  [0.213 - 0.213 * s, 0.715 - 0.715 * s, 0.072 + 0.928 * s]])
    T = np.diag([1 + t, 1.0, 1 - t])
    linear = T @ S @ (np.eye(3) * (k * b))
    desloca = T @ S @ np.full(3, 0.5 * (1 - k))
    return np.hstack([linear, desloca[:, None]])


def aplicar_cor(img: Image.Image, a: dict | None) -> Image.Image:
    m = matriz(a)
    if np.allclose(m, np.hstack([np.eye(3), np.zeros((3, 1))])):
        return img.convert("RGB")
    arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    out = arr @ m[:, :3].T.astype(np.float32) + m[:, 3].astype(np.float32)
    return Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB")


def vinheta(img: Image.Image, valor: float) -> Image.Image:
    """Escurece as bordas como o radial-gradient do painel (elipse até o canto, começando em `inicio` do raio)."""
    c = cfg()["ajustes"]["vinheta"]
    forca = float(valor) * float(c["fator"])
    if forca <= 0:
        return img
    w, h = img.size
    ini = float(c.get("inicio", 0.45))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt(((xx + 0.5 - w / 2) / (w / 2)) ** 2 + ((yy + 0.5 - h / 2) / (h / 2)) ** 2) / np.sqrt(2)
    alfa = np.clip((r - ini) / (1 - ini), 0, 1) * min(1.0, forca)
    arr = np.asarray(img.convert("RGB"), dtype=np.float32) * (1 - alfa)[..., None]
    return Image.fromarray((arr + 0.5).clip(0, 255).astype(np.uint8), "RGB")


def nitidez(img: Image.Image, valor: float) -> Image.Image:
    pct = int(float(valor) * float(cfg()["ajustes"]["nitidez"]["fator"]))
    if pct <= 0:
        return img
    return img.filter(ImageFilter.UnsharpMask(radius=1.4, percent=pct, threshold=2))


def ajustar(img: Image.Image, a: dict | None) -> Image.Image:
    a = ajustes_limpos(a)
    return vinheta(nitidez(aplicar_cor(img, a), a["nitidez"]), a["vinheta"])


# ---------------------------------------------------------------- ✦ Auto (sem mudar a cor natural)

def cor_media(img: Image.Image) -> np.ndarray:
    pequena = img.convert("RGB").copy()
    pequena.thumbnail((256, 256))
    return np.asarray(pequena, dtype=np.float64).reshape(-1, 3).mean(axis=0)


def desvio_cor(antes: Image.Image, depois: Image.Image) -> float:
    """Quanto a cor média andou, em %: compara a cromaticidade (cada canal dividido pela média dos três), então
    clarear ou escurecer por igual não conta; esquentar, esfriar ou puxar para um tom conta."""
    a, b = cor_media(antes), cor_media(depois)
    ca, cb = a / max(a.mean(), 1e-6), b / max(b.mean(), 1e-6)
    return float(np.abs(ca - cb).max() * 100)


def auto(img: Image.Image) -> dict:
    """Ajustes do botão ✦ Auto: luz média no alvo, contraste aberto sem estourar, um pouco de nitidez.
    Temperatura fica em 0 e, se a cor média andar mais que o limite, tudo é suavizado até caber."""
    c = cfg()["auto"]
    lim = cfg()["ajustes"]
    pequena = img.convert("RGB").copy()
    pequena.thumbnail((512, 512))
    arr = np.asarray(pequena, dtype=np.float64) / 255.0
    luz = arr @ np.array([0.2126, 0.7152, 0.0722])
    media = float(luz.mean()) or 1e-3
    b = float(np.clip(float(c.get("alvo_luz", 0.5)) / media, 0.75, 1.3))
    exposicao = float(np.clip((b - 1) / float(lim["exposicao"]["fator"]), -c["exposicao_max"], c["exposicao_max"]))
    p2, p98 = np.percentile(luz * b, [2, 98])
    faixa = max(float(p98 - p2), 1e-3)
    k = float(np.clip(float(c.get("estica_ate", 0.86)) / faixa, 1.0, 1.3))
    contraste = float(np.clip((k - 1) / float(lim["contraste"]["fator"]), 0, c["contraste_max"]))
    sat_media = float((arr.max(axis=2) - arr.min(axis=2)).mean())
    saturacao = float(c.get("saturacao_se_apagada", 0)) if sat_media < 0.12 else 0.0
    proposta = {"exposicao": round(exposicao), "contraste": round(contraste), "saturacao": saturacao,
                "temperatura": float(c.get("temperatura", 0)), "nitidez": float(c.get("nitidez", 0)), "vinheta": 0}
    limite = float(c.get("max_desvio_cor", 3.0))
    for _ in range(8):                       # cor natural: se andou demais, suaviza e mede de novo
        if desvio_cor(pequena, aplicar_cor(pequena, proposta)) <= limite:
            break
        proposta = {k2: (v * 0.6 if k2 in ("exposicao", "contraste", "saturacao") else v) for k2, v in proposta.items()}
    else:
        proposta.update(exposicao=0, contraste=0, saturacao=0)
    return {k2: round(float(v), 1) for k2, v in proposta.items()}


# ---------------------------------------------------------------- recorte com ponto de foco

def caixa_recorte(tam: tuple, alvo: tuple, foco: tuple = (0.5, 0.5), zoom: float = 1.0) -> tuple:
    """Maior retângulo na proporção do formato que cabe na foto, dividido pelo zoom e centrado no ponto de foco
    (preso nas bordas: nunca sobra faixa vazia)."""
    w, h = tam
    W, H = alvo
    zoom = max(1.0, min(float(zoom or 1), 6.0))
    if w / h > W / H:
        ch, cw = h, h * W / H
    else:
        cw, ch = w, w * H / W
    cw, ch = cw / zoom, ch / zoom
    fx = min(max(float(foco[0]), 0.0), 1.0) * w
    fy = min(max(float(foco[1]), 0.0), 1.0) * h
    cx = min(max(fx, cw / 2), w - cw / 2)
    cy = min(max(fy, ch / 2), h - ch / 2)
    return (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)


def recorte_do_formato(ed: dict, fmt: str) -> tuple:
    """(foco, zoom) do formato: o arraste daquele formato, ou o ponto de foco geral."""
    r = (ed.get("recortes") or {}).get(fmt) or {}
    foco = ed.get("foco") or {"x": 0.5, "y": 0.5}
    return ((float(r.get("x", foco.get("x", 0.5))), float(r.get("y", foco.get("y", 0.5)))),
            float(r.get("zoom", 1.0) or 1.0))


def recortar(img: Image.Image, fmt: str, foco=(0.5, 0.5), zoom: float = 1.0) -> Image.Image:
    f = formatos()[fmt]
    W, H = int(f["largura"]), int(f["altura"])
    caixa = caixa_recorte(img.size, (W, H), foco, zoom)
    return img.resize((W, H), Image.LANCZOS, box=caixa)


# ---------------------------------------------------------------- texto Liquid Glass e logo

def textos(ed: dict) -> list:
    t = ed.get("texto") or {}
    return [str(t[k]).strip() for k in ("frase", "chave", "fecho") if str(t.get(k) or "").strip()]


def checar_texto(ed_ou_texto: dict) -> dict:
    """Compliance (CFM e Anvisa, config/compliance.yaml) e regras de texto da identidade (travessão, maiúscula)."""
    from .compliance import revisar
    from .identidade import problemas_de_texto
    t = ed_ou_texto.get("texto") if "texto" in ed_ou_texto else ed_ou_texto
    lista = textos({"texto": t or {}})
    erros, avisos = [], []
    if lista:
        for a in revisar({"conteudo_medico": True, "autorizacao_imagem": "nao_aparece", "tipo": "imagem"}, lista):
            (erros if a.nivel == "erro" else avisos).append(f"{a.trecho}: {a.motivo}")
        for x in lista:
            avisos += problemas_de_texto(x)
    return {"erros": erros, "avisos": avisos}


def _miolo(t: dict, c: dict, larg: int, e: float) -> Image.Image:
    from . import stories_glass as sg
    partes = []
    if str(t.get("frase") or "").strip():
        partes.append(sg._txt(str(t["frase"]).strip(), sg._voz("frase", c["frase"], e), larg, entrelinha=1.22))
    if str(t.get("chave") or "").strip():
        partes.append(sg.palavra_chave(str(t["chave"]).strip(), c, larg, e))
    corpo = sg._empilha(partes, int(8 * e), larg) if partes else None
    fim = None
    if str(t.get("fecho") or "").strip():
        fim = sg._txt(str(t["fecho"]).strip(), sg._voz("fecho", c["fecho"], e), larg, entrelinha=1.25)
    return sg._empilha([corpo, fim], int(26 * e), larg)


def _faixa_livre(fmt: str, H: int) -> tuple:
    """(topo, base) onde texto e logo podem ficar: fora das zonas mortas; na capa, dentro da área do feed."""
    f = formatos()[fmt]
    z = f.get("zona_morta") or {}
    topo, base = int(z.get("topo", 0)), H - int(z.get("base", 0))
    af = f.get("area_feed")
    if af:
        meio = (H - int(af["altura"])) // 2
        topo, base = max(topo, meio), min(base, meio + int(af["altura"]))
    return topo, base


def cartao(base: Image.Image, foto: Image.Image, t: dict, fmt: str) -> None:
    """Cartão de vidro líquido com as três vozes, desenhado em `base` (RGBA) refratando a `foto` ajustada."""
    from . import stories_glass as sg
    if not any(str(t.get(k) or "").strip() for k in ("frase", "chave", "fecho")):
        return
    k = cfg()["texto"]
    versao = t.get("versao") or k.get("versao", "escura")
    versao = versao if versao in ("escura", "clara") else "escura"
    c = sg.cores(versao)
    W, H = foto.size
    m = int(W * float(k.get("margem", 0.078)))
    pad = int(k.get("respiro", 52))
    larg = W - 2 * m - 2 * pad
    e = float((k.get("escala") or {}).get(fmt, 1.0))
    topo_livre, base_livre = _faixa_livre(fmt, H)
    max_alt = min(int(H * float(k.get("max_altura", 0.46))), base_livre - topo_livre - 2 * 40)
    while True:                              # pouco texto: se não couber, a letra diminui um pouco
        miolo = _miolo(t, c, larg, e)
        alt = miolo.height + 2 * pad
        if alt <= max_alt or e < 0.5:
            break
        e *= 0.93
    pos = t.get("posicao") or k.get("posicao", "baixo")
    folga = int(H * 0.05)
    if pos == "topo":
        y = topo_livre + folga + (90 if (cfg().get("logo") or {}).get("posicao", "topo") == "topo" else 0)
    elif pos == "centro":
        y = (topo_livre + base_livre - alt) // 2
    else:
        y = base_livre - folga - alt
    y = int(min(max(y, topo_livre + 20), max(topo_livre + 20, base_livre - alt - 20)))
    caixa = (m, y, W - m, y + alt)
    sombra = Image.new("RGBA", (W - 2 * m + 160, alt + 160), (0, 0, 0, 0))
    ImageDraw.Draw(sombra).rounded_rectangle((80, 100, W - 2 * m + 80, alt + 100), 54,
                                             fill=(0, 0, 0, 140) if versao == "escura" else (70, 50, 20, 60))
    base.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(34)), (m - 80, y - 80))
    base.alpha_composite(sg.vidro(foto.convert("RGBA"), caixa, c, versao), (m, y))
    sg._especular(base, m + 34, y + 10, 9, True)
    sg._especular(base, W - m - 30, y + alt - 10, 8, versao == "escura")
    base.alpha_composite(miolo, (m + pad, y + pad))


def logo(base: Image.Image, fmt: str, ligado=None) -> None:
    from . import brand
    lg = cfg().get("logo") or {}
    if not (lg.get("ligado", True) if ligado is None else ligado):
        return
    W, H = base.size
    try:
        marca = brand.horizontal(int(lg.get("altura", 40) * W / 1080))
    except Exception:                        # sem as fontes da marca: segue sem logo em vez de falhar
        return
    a = marca.getchannel("A").point(lambda v: int(v * float(lg.get("opacidade", 0.85))))
    marca.putalpha(a)
    topo, base_livre = _faixa_livre(fmt, H)
    mg = int(lg.get("margem", 56))
    y = topo + mg if lg.get("posicao", "topo") == "topo" else base_livre - mg - marca.height
    sombra = Image.new("RGBA", (marca.width + 60, marca.height + 60), (0, 0, 0, 0))
    sombra.paste((0, 0, 0, 90), (30, 30), marca.getchannel("A"))
    base.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(12)), ((W - marca.width) // 2 - 30, y - 30))
    base.alpha_composite(marca, ((W - marca.width) // 2, y))


# ---------------------------------------------------------------- composição

def compor(foto_original: Image.Image, ed: dict, fmt: str, so_camada: bool = False) -> Image.Image:
    """Peça final do formato. so_camada=True devolve só cartão e logo sobre transparente (a prévia do painel põe
    essa camada sobre a foto ao vivo; o vidro já refrata a foto com o recorte e os ajustes atuais)."""
    foco, zoom = recorte_do_formato(ed, fmt)
    foto = ajustar(recortar(foto_original, fmt, foco, zoom), ed.get("ajustes"))
    base = Image.new("RGBA", foto.size, (0, 0, 0, 0)) if so_camada else foto.convert("RGBA")
    cartao(base, foto, ed.get("texto") or {}, fmt)
    logo(base, fmt, ed.get("logo"))
    return base if so_camada else base.convert("RGB")


# ---------------------------------------------------------------- fotos guardadas (projetos/.imagens/<id>)

def pasta_da(id_: str) -> Path:
    if not _ID.match(str(id_ or "")):
        raise ValueError("foto inválida")
    p = pasta_trabalho() / id_
    if not p.is_dir():
        raise ValueError("Essa foto não está mais no editor. Abra de novo.")
    return p


def original(id_: str) -> Path:
    p = pasta_da(id_)
    for f in sorted(p.glob("original.*")):
        return f
    raise ValueError("A foto original sumiu da pasta do editor.")


def abrir_original(id_: str) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(original(id_))).convert("RGB")


def parece_antes_depois(nome: str) -> bool:
    n = str(nome).lower()
    return any(p in n for p in (cfg().get("antes_depois") or {}).get("palavras_no_nome") or [])


def ler(id_: str) -> dict:
    p = pasta_da(id_)
    arq = p / "edicao.json"
    ed = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}
    ed["id"] = id_
    return ed


def salvar(id_: str, mudancas: dict) -> dict:
    """Guarda a edição (troca atômica, um pedido de cada vez: o painel atende vários ao mesmo tempo).
    Só os campos conhecidos entram."""
    with _TRAVA:
        ed = ler(id_)
        for k in ("foco", "recortes", "ajustes", "texto", "logo", "antes_depois", "formato"):
            if k in mudancas:
                ed[k] = mudancas[k]
        if "ajustes" in ed:
            ed["ajustes"] = ajustes_limpos(ed["ajustes"])
        p = pasta_da(id_)
        tmp = p / f".edicao.{os.getpid()}.{threading.get_ident()}.tmp"
        tmp.write_text(json.dumps({k: v for k, v in ed.items() if k != "id"}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, p / "edicao.json")
    return ed


def _nova_pasta(nome: str) -> tuple:
    id_ = f"{time.strftime('%Y-%m-%d_%H%M%S')}_{slug(Path(nome).stem, 30)}"
    p = pasta_trabalho() / id_
    n = 2
    while p.exists():
        p = pasta_trabalho() / f"{id_}-{n}"
        n += 1
    p.mkdir(parents=True)
    return p.name, p


def _preparar(p: Path, origem: Path, nome: str) -> dict:
    """Confere que é foto mesmo, reduz se for enorme e grava a edição inicial."""
    try:
        with Image.open(origem) as im:
            im.verify()
        im = ImageOps.exif_transpose(Image.open(origem))
    except Exception:
        for f in p.iterdir():
            f.unlink()
        p.rmdir()
        raise ValueError("Não consegui abrir essa foto. Envie JPG, PNG ou WEBP (no iPhone, o Safari já converte).")
    maior = int(cfg().get("maior_lado_envio", 6000))
    if max(im.size) > maior:
        im.thumbnail((maior, maior), Image.LANCZOS)
        destino = p / "original.jpg"
        im.convert("RGB").save(destino, quality=95)
        if origem != destino:
            origem.unlink(missing_ok=True)
    ed = {"nome": Path(nome).name, "foco": {"x": 0.5, "y": 0.5}, "recortes": {}, "ajustes": ajustes_limpos({}),
          "texto": {}, "logo": bool((cfg().get("logo") or {}).get("ligado", True)),
          "antes_depois": parece_antes_depois(nome), "formato": next(iter(formatos()))}
    (p / "edicao.json").write_text(json.dumps(ed, ensure_ascii=False, indent=1), encoding="utf-8")
    ed["id"] = p.name
    return ed


def receber(nome: str, leitor, tamanho: int) -> dict:
    """Foto enviada pelo painel (Mac ou iPhone), gravada aos poucos."""
    ext = Path(nome).suffix.lower()
    if ext in (".heic", ".heif"):
        raise ValueError("Foto HEIC: envie pelo Safari do iPhone (ele converte para JPG) ou exporte como JPG.")
    if ext not in EXT:
        raise ValueError("Só fotos: JPG, PNG ou WEBP.")
    id_, p = _nova_pasta(nome)
    destino = p / f"original{'.jpg' if ext == '.jpeg' else ext}"
    falta = int(tamanho)
    with open(destino, "wb") as fh:
        while falta > 0:
            bloco = leitor.read(min(1 << 20, falta))
            if not bloco:
                break
            fh.write(bloco)
            falta -= len(bloco)
    if falta:
        shutil.rmtree(p, ignore_errors=True)
        raise ValueError("O envio foi interrompido. Mande a foto de novo.")
    return _preparar(p, destino, nome)


def do_acervo(rel: str) -> dict:
    """Abre no editor uma cópia de uma imagem do acervo (a original fica onde está)."""
    from . import acervo
    if rel not in (acervo.ler().get("imagens") or {}):
        raise ValueError("Essa imagem não está no acervo.")
    origem = ROOT / rel
    ext = origem.suffix.lower()
    if ext not in EXT:
        raise ValueError("Formato de imagem que o editor não abre.")
    id_, p = _nova_pasta(origem.name)
    destino = p / f"original{'.jpg' if ext == '.jpeg' else ext}"
    shutil.copy2(origem, destino)
    return _preparar(p, destino, origem.name)


def recentes(n: int = 12) -> list:
    base = pasta_trabalho()
    if not base.is_dir():
        return []
    out = []
    for p in sorted((x for x in base.iterdir() if x.is_dir() and _ID.match(x.name)), reverse=True)[:n]:
        try:
            ed = json.loads((p / "edicao.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        out.append({"id": p.name, "nome": ed.get("nome", p.name), "antes_depois": bool(ed.get("antes_depois")),
                    "exportados": len(list((p / "saida").glob("*.jpg"))) if (p / "saida").is_dir() else 0})
    return out


# ---------------------------------------------------------------- prévias e exportação

def _jpg(img: Image.Image, largura: int | None = None, qualidade: int = 86) -> bytes:
    if largura and img.width > largura:
        img = img.resize((largura, round(img.height * largura / img.width)), Image.LANCZOS)
    b = io.BytesIO()
    img.convert("RGB").save(b, "JPEG", quality=qualidade)
    return b.getvalue()


def foto_previa(id_: str, largura: int = 1400) -> bytes:
    """A foto original reduzida, sem ajustes (o navegador aplica os ajustes ao vivo por cima)."""
    im = abrir_original(id_)
    im.thumbnail((largura, largura), Image.LANCZOS)
    return _jpg(im, qualidade=88)


def camada_png(id_: str, fmt: str, largura: int = 540) -> bytes:
    img = compor(abrir_original(id_), ler(id_), fmt, so_camada=True)
    if largura and img.width > largura:
        img = img.resize((largura, round(img.height * largura / img.width)), Image.LANCZOS)
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def render_jpg(id_: str, fmt: str, largura: int = 720) -> bytes:
    return _jpg(compor(abrir_original(id_), ler(id_), fmt), largura)


def exportar(id_: str, formatos_pedidos: list | None = None) -> dict:
    """Todos os formatos de uma vez: JPG em saida/ e cópia em entregas/AAAA-MM/Fotos.
    Bloqueia antes e depois de paciente e texto que o compliance reprova."""
    ed = ler(id_)
    if ed.get("antes_depois"):
        raise ValueError((cfg().get("antes_depois") or {}).get("mensagem", "Antes e depois não sai para postar."))
    rev = checar_texto(ed)
    if rev["erros"]:
        raise ValueError("O revisor de compliance bloqueou o texto: " + " | ".join(rev["erros"]))
    foto = abrir_original(id_)
    p = pasta_da(id_)
    saida = p / "saida"
    saida.mkdir(exist_ok=True)
    mes = time.strftime("%Y-%m")
    entrega = ROOT / str(cfg().get("pasta_entrega", "entregas/{mes}/Fotos")).format(mes=mes)
    entrega.mkdir(parents=True, exist_ok=True)
    base = f"{time.strftime('%Y-%m-%d')}_foto_{slug(Path(ed.get('nome') or id_).stem, 30)}"
    feitos = []
    for fmt in formatos_pedidos or list(formatos()):
        if fmt not in formatos():
            continue
        arq = saida / f"{base}_{fmt}.jpg"
        compor(foto, ed, fmt).save(arq, "JPEG", quality=int(cfg().get("qualidade_jpg", 93)), optimize=True,
                                   progressive=True)
        shutil.copy2(arq, entrega / arq.name)
        feitos.append({"formato": fmt, "nome": formatos()[fmt]["nome"], "arquivo": arq.name,
                       "entrega": str((entrega / arq.name).relative_to(ROOT))})
    return {"arquivos": feitos, "avisos": rev["avisos"], "pasta": str(entrega.relative_to(ROOT))}


def arquivo_exportado(id_: str, nome: str) -> Path:
    f = pasta_da(id_) / "saida" / Path(nome).name
    if not f.is_file():
        raise ValueError("arquivo não encontrado")
    return f


def estado(id_: str) -> dict:
    """Tudo o que a tela precisa para abrir a foto."""
    ed = ler(id_)
    with Image.open(original(id_)) as im:
        w, h = ImageOps.exif_transpose(im).size
    return {"edicao": ed, "largura": w, "altura": h, "revisao": checar_texto(ed)}


def config_tela() -> dict:
    c = cfg()
    return {"formatos": c["formatos"], "ajustes": c["ajustes"], "texto": c.get("texto") or {},
            "logo": c.get("logo") or {}, "antes_depois": (c.get("antes_depois") or {}).get("mensagem", "")}


# ---------------------------------------------------------------- rotas do painel (painel.py chama estas duas)

WEB = Path(__file__).resolve().parent / "web"


def _fmt(fmt) -> str:
    return fmt if fmt in formatos() else next(iter(formatos()))


def rota_get(h, caminho: str, q: dict):
    """GET da tela Editar foto. `h` é o pedido do painel (usa _json, _bytes e _arquivo dele)."""
    if caminho in ("/imagem.js", "/imagem.css"):
        return h._arquivo(WEB / caminho.lstrip("/"))
    if caminho == "/api/imagem/config":
        return h._json({**config_tela(), "recentes": recentes()})
    if caminho == "/api/imagem/estado":
        return h._json(estado(q["id"]))
    if caminho == "/imagem/foto.jpg":
        return h._bytes(foto_previa(q["id"], min(int(q.get("w", 1400)), 2400)), "image/jpeg")
    if caminho == "/imagem/camada.png":
        return h._bytes(camada_png(q["id"], _fmt(q.get("fmt")), min(int(q.get("w", 540)), 1080)), "image/png")
    if caminho == "/imagem/render.jpg":
        return h._bytes(render_jpg(q["id"], _fmt(q.get("fmt")), min(int(q.get("w", 720)), 1080)), "image/jpeg")
    if caminho == "/imagem/arquivo":
        return h._arquivo(arquivo_exportado(q["id"], q["f"]))
    return h._erro("não encontrado", 404)


def rota_post(h, caminho: str, q: dict):
    if caminho == "/api/imagem/enviar":                  # corpo = a foto (do Mac ou do iPhone)
        from urllib.parse import unquote
        return h._json(receber(unquote(q.get("nome", "foto.jpg")), h.rfile, int(h.headers.get("Content-Length") or 0)))
    dados = json.loads(h._corpo() or b"{}")
    if caminho == "/api/imagem/acervo":
        return h._json(do_acervo(str(dados.get("f") or "")))
    if caminho == "/api/imagem/salvar":
        ed = salvar(dados["id"], dados)
        return h._json({"edicao": ed, "revisao": checar_texto(ed)})
    if caminho == "/api/imagem/auto":                   # ✦ Auto no recorte do formato que está na tela
        ed = ler(dados["id"])
        fmt = _fmt(dados.get("fmt"))
        foco, zoom = recorte_do_formato(ed, fmt)
        aj = auto(recortar(abrir_original(dados["id"]), fmt, foco, zoom))
        return h._json({"edicao": salvar(dados["id"], {"ajustes": aj}), "ajustes": aj})
    if caminho == "/api/imagem/exportar":
        return h._json(exportar(dados["id"], dados.get("formatos") or None))
    return h._erro("não encontrado", 404)
