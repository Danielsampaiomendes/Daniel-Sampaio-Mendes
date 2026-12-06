"""Legenda da fala nível CapCut: limpeza, dicionário da marca, 2 linhas equilibradas, leitura sem piscar,
palavra-chave dourada e posição fora das zonas mortas (regras em config/legenda.yaml > fala)."""
import numpy as np
import pytest

from divine_studio import legendas
from divine_studio.config import load

NBSP = legendas.NBSP


def _pal(frase: str, passo: float = 0.32, inicio: float = 0.0) -> list:
    return [{"texto": w, "inicio": round(inicio + i * passo, 3), "fim": round(inicio + i * passo + passo * 0.85, 3)}
            for i, w in enumerate(frase.split())]


def _txt(pal: list) -> list:
    return [w["texto"].replace(NBSP, " ") for w in pal]


# 3. limpeza da fala

def test_tira_ne_ahn_ee_e_tipo_de_enrolacao():
    t = _txt(legendas.preparar(_pal("então né, ahn, o doutor daniel vai explicar o endo laser né?")))
    assert t == ["Então", "o", "Dr. Daniel", "vai", "explicar", "o", "Endolaser."]
    t = _txt(legendas.preparar(_pal("tipo, éé o laser de co 2 trabalha por dentro da pele")))
    assert t[:3] == ["O", "laser de CO2", "trabalha"]
    assert "tipo" not in " ".join(t).lower()


def test_tipo_de_verdade_fica():
    t = _txt(legendas.preparar(_pal("qual o tipo de pele que pode fazer o hi pro?")))
    assert t == ["Qual", "o", "tipo", "de", "pele", "que", "pode", "fazer", "o", "HIPRO?"]


def test_gagueira_sai_e_enfase_fica():
    t = _txt(legendas.preparar(_pal("eu eu vou falar do o o laser hoje. muito muito importante")))
    assert t[:5] == ["Eu", "vou", "falar", "do", "o"] and t.count("o") == 1 and "laser" in t and "hoje." in t
    assert t[-3:] == ["Muito", "muito", "importante"]          # "muito muito" é ênfase, não gagueira
    t = _txt(legendas.preparar(_pal("eu vou eu vou explicar o trat- tratamento")))
    assert t == ["Eu", "vou", "explicar", "o", "tratamento"]


def test_limpeza_preserva_o_tempo_da_fala():
    pal = _pal("o o laser")
    limpo = legendas.limpar_fala(pal)
    assert [w["texto"] for w in limpo] == ["o", "laser"]
    assert limpo[0]["inicio"] == pal[0]["inicio"]              # a palavra que fica começa quando a fala começou
    pal = _pal("então né o laser")
    limpo = legendas.limpar_fala(pal)
    assert limpo[0]["fim"] == pal[1]["fim"]                    # o buraco da muleta não vira pausa


def test_pontuacao_e_maiusculas():
    t = _txt(legendas.preparar(_pal("a pele precisa de cuidado.. depois vem o resultado... sabe? com certeza")))
    assert t[0] == "A" and "cuidado." in t and "Depois" in t
    assert "resultado…" in t and "sabe?" in t                  # depois de reticências a frase continua
    assert "Com" in t                                          # depois da pergunta, maiúscula


# 4. dicionário da marca

@pytest.mark.parametrize("falado,certo", [
    ("hi pro", "HIPRO"), ("cm slim", "CMSlim"), ("cê eme slim", "CMSlim"), ("bum bum up", "Bumbum Up"),
    ("divaine", "Divine"), ("divine medical spa", "Divine Medical Spa"), ("doutor daniel mendes", "Dr. Daniel Mendes"),
    ("endo lazer", "Endolaser"), ("co 2", "CO2"), ("avenida paulista", "Av. Paulista"), ("micro agulhamento", "Microagulhamento"),
])
def test_dicionario_da_marca(falado, certo):
    t = _txt(legendas.preparar(_pal(f"hoje eu falo de {falado} aqui")))
    assert certo in t


def test_dicionario_vem_da_config(monkeypatch):
    r = dict(legendas.regras())
    r["dicionario"] = {"tecnologias": {"Ultraformer MPT": ["ultra former mpt"]}}
    monkeypatch.setattr(legendas, "regras", lambda: r)
    pal = legendas.preparar(_pal("o ultra former mpt chegou"))
    assert _txt(pal) == ["O", "Ultraformer MPT", "chegou"] and pal[1]["tecnologia"]
    cfg = load("legenda")["fala"]["dicionario"]
    assert {"Divine", "Endolaser", "CO2", "HIPRO", "CMSlim", "Bumbum Up", "Dr. Daniel Mendes"} <= \
        set(cfg["marcas"]) | set(cfg["tecnologias"])


# 1. quebra de linha profissional

def test_nunca_separa_nome_numero_e_unidade():
    fala = ("aqui na divine medical spa o doutor daniel mendes faz a sessão de 30 minutos com o laser de co 2 "
            "e o bumbum up leva 2 sessões por mês com 10 por cento de desconto no hi pro")
    blocos = legendas.blocos_da_fala({"legendas": True}, _pal(fala, passo=0.28))
    linhas = [ln for b in blocos for ln in b["linhas"]]
    junto = " | ".join(linhas)
    for nome in ("Divine Medical Spa", "Dr. Daniel Mendes", "30 minutos", "laser de CO2", "Bumbum Up", "2 sessões",
                 "10 por cento", "HIPRO"):
        assert nome in junto, nome
        assert any(nome in ln for ln in linhas), nome          # nunca dividido entre linhas ou blocos


def test_duas_linhas_equilibradas_sem_conectivo_no_fim():
    tokens = "o laser trabalha por dentro da pele".split()
    linhas = legendas.quebrar_linhas(tokens, 22)
    assert len(linhas) == 2
    a, b = (" ".join(x) for x in linhas)
    assert abs(len(a) - len(b)) <= 8 and max(len(a), len(b)) <= 22
    assert linhas[0][-1] not in legendas.CONECTIVOS
    # cabe numa linha: não quebra
    assert legendas.quebrar_linhas(["Dr. Daniel", "explica"], 22) == [["Dr. Daniel", "explica"]]
    # prefere quebrar na pontuação
    assert legendas.quebrar_linhas("Oi gente. Hoje eu falo".split(), 14)[0] == ["Oi", "gente."]


def test_no_maximo_duas_linhas_e_limite_pela_largura():
    fala = ("o colágeno é uma proteína que sustenta a pele e com o passar do tempo a produção diminui bastante "
            "por isso a avaliação individual com o médico é o primeiro passo do tratamento")
    blocos = legendas.blocos_da_fala({"legendas": {"max_palavras": 8, "max_caracteres": 60}}, _pal(fala))
    assert blocos and all(1 <= len(b["linhas"]) <= 2 for b in blocos)
    assert any(len(b["linhas"]) == 2 for b in blocos)
    maior = max(len(ln) for b in blocos for ln in b["linhas"])
    assert maior <= load("legenda")["fala"]["caracteres_linha_max"]
    # letra maior (caixa alta de impacto) cabe menos letras por linha
    grandes = legendas.blocos_da_fala({"legendas": {"max_palavras": 8, "max_caracteres": 60, "tamanho": 92,
                                                    "caixa_alta": True}}, _pal(fala))
    assert max(len(ln) for b in grandes for ln in b["linhas"]) < maior


# 2. tempo de leitura e sem piscar

def test_blocos_sem_buraco_pequeno_e_com_tempo_de_leitura():
    fala = ("a pele muda com o tempo. o colágeno diminui. a avaliação mostra a causa. "
            "e o tratamento certo vem depois")
    pal = _pal(fala, passo=0.3)
    blocos = legendas.blocos_da_fala({"legendas": True}, pal, ate=60)
    minimo = load("legenda")["fala"]["minimo_s"]
    for a, b in zip(blocos, blocos[1:]):
        buraco = b["inicio"] - a["fim"]
        assert buraco == pytest.approx(0, abs=1e-3) or buraco >= 0.15 - 1e-6, (a, b)
        assert a["fim"] - a["inicio"] >= min(minimo, b["inicio"] - a["inicio"]) - 1e-6
    assert blocos[-1]["fim"] - blocos[-1]["inicio"] >= minimo


def test_bloco_curto_demais_junta_com_o_seguinte():
    pal = _pal("olha.", passo=0.3) + _pal("isso muda tudo na pele", passo=0.3, inicio=0.38)
    blocos = legendas.blocos_da_fala({"legendas": True}, pal)
    assert blocos[0]["texto"].startswith("Olha. Isso muda")      # o ponto fica no meio do bloco


def test_emenda_nao_pisca_e_entrada_sutil(monkeypatch):
    pal = _pal("a pele muda com o tempo e o colágeno diminui bastante", passo=0.3)
    cs, _ = legendas.camadas({"legendas": True}, pal, 1080, 1920, 60)
    por_bloco = {}
    for c in cs:
        por_bloco.setdefault(c.nome.split("_")[0], []).append(c)
    nomes = sorted(por_bloco, key=lambda n: int(n[7:]))
    assert len(nomes) >= 2
    primeiro = por_bloco[nomes[0]]
    assert primeiro[0].entrada > 0 and primeiro[0].deslize > 0          # entra com fade e sobe de leve
    for n1, n2 in zip(nomes, nomes[1:]):
        fim, ini = por_bloco[n1][-1], por_bloco[n2][0]
        if abs(fim.t1 - ini.t0) < 1e-3:                                     # emenda: sem fade, a placa não pisca
            assert fim.saida == 0 and ini.entrada == 0 and ini.deslize == 0
    # entrada configurável
    r = dict(legendas.regras())
    r["entrada"] = {"tipo": "fade", "duracao_s": 0.2}
    monkeypatch.setattr(legendas, "regras", lambda: r)
    cs, _ = legendas.camadas({"legendas": True}, pal, 1080, 1920, 60)
    assert cs[0].entrada == pytest.approx(0.12) and cs[0].deslize == 0      # entrada_s do estilo vence; fade sem deslize
    r["entrada"] = {"tipo": "nenhuma"}
    cs, _ = legendas.camadas({"legendas": True}, pal, 1080, 1920, 60)
    assert cs[0].entrada == 0 and cs[0].deslize == 0


# 5. palavra falada acesa e palavra-chave dourada (Glass Glow)

def _dourado(c) -> int:
    alfa = c.alpha[..., 0]
    rgb = c.rgb_p / np.clip(c.alpha, 1e-6, 1)
    m = (alfa > 0.8) & (rgb[..., 0] - rgb[..., 2] > 50) & (rgb[..., 0] > 150)
    return int(m.sum())


def test_palavra_chave_dourada_e_falada_acesa():
    from divine_studio import estilos
    proj, _ = estilos.aplicar({"titulo": "x", "legendas": True}, {}, 10)
    cs, textos = legendas.camadas(proj, _pal("o colágeno sustenta a pele"), 1080, 1920, 60)
    assert textos and "colágeno" in textos[0]
    assert all(_dourado(c) > 50 for c in cs if c.nome.startswith("legenda0_"))   # palavra-chave sempre dourada
    estados = [c for c in cs if c.nome.startswith("legenda0_")]
    assert len(estados) >= 2 and not np.array_equal(estados[0].alpha, estados[-1].alpha)  # a falada acende


def test_tecnologia_vira_palavra_chave():
    cs, _ = legendas.camadas({"legendas": {"caixa": "fundo"}}, _pal("eu faço Endolaser aqui"), 1080, 1920, 60)
    assert cs and _dourado(cs[0]) > 50


def test_glass_glow_palavra_chave_poppins_bold_caixa_alta_sem_tremer():
    from divine_studio import estilos
    proj, _ = estilos.aplicar({"titulo": "x", "legendas": True}, {}, 10)
    c = legendas._cfg(proj)
    assert c["fonte_chave"] == "Poppins-Bold.ttf" and c["caixa_alta_chave"] and c["escala_falada"] == 1.0
    cs, _ = legendas.camadas(proj, _pal("a avaliação mostra a causa"), 1080, 1920, 60)
    estados = [x for x in cs if x.nome.startswith("legenda0_")]
    assert len({(x.x, x.y, x.w, x.h) for x in estados}) == 1     # a palavra acende sem o bloco mudar de lugar


def test_faixa_legendas_do_editor_igual_ao_video(tmp_path):
    import json
    from divine_studio import painel
    (tmp_path / "trabalho").mkdir()
    (tmp_path / "trabalho" / "fala_base.json").write_text(
        json.dumps(_pal("então né, o doutor daniel explica o endo laser")), encoding="utf-8")
    faixa = painel._blocos_legenda(tmp_path, {"legendas": True})
    assert faixa and "né" not in " ".join(b["texto"] for b in faixa)
    assert any("Dr. Daniel" in b["texto"] for b in faixa) and any("Endolaser" in b["texto"] for b in faixa)


# 6. posição fora das zonas mortas

@pytest.mark.parametrize("posicao", [0.02, 0.5, 0.99])
def test_legenda_fora_das_zonas_mortas(posicao):
    W, H = 1080, 1920
    esq, topo, dir_, base = legendas.faixa_segura(W, H)
    assert topo >= 250 and H - base >= 340
    cs, _ = legendas.camadas({"legendas": {"posicao": posicao, "caixa": "fundo", "glow": "dourado"}},
                             _pal("a avaliação com o Dr. Daniel Mendes é o primeiro passo"), W, H, 60)
    assert cs
    for c in cs:
        assert topo <= c.y and c.y + c.h <= base
        assert esq <= c.x and c.x + c.w <= dir_
