"""Auto aprendizado pelas edições (06/12/2026): o que o Renato muda à mão no plano da edição automática vira padrão
quando se repete em 2 vídeos, aparece em "O que já aprendi com você" (com Esquecer) e a próxima edição automática
já sai com ele. Uma vez só não vira nada."""
import argparse
import json
import subprocess

import pytest
import yaml

from divine_studio import aprende_edicoes, aprendizado, cli, pedidos, rodizio


FALA = "Você sabia que a pele muda com o tempo. O cuidado certo começa na avaliação. Cada pele tem o seu ritmo."


@pytest.fixture
def casa(tmp_path, monkeypatch):
    """Projetos e padrões numa pasta de teste (nunca na pasta de projetos de verdade)."""
    palavras, t = [], 0.2
    for w in FALA.split():
        palavras.append({"texto": w, "inicio": round(t, 2), "fim": round(t + 0.12, 2)})
        t += 0.16
    (tmp_path / "fala.json").write_text(json.dumps(palavras, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("DIVINE_TRANSCRICAO_TESTE", str(tmp_path / "fala.json"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(aprendizado, "PROJETOS", tmp_path)
    monkeypatch.setattr(rodizio, "_PREFS", {})
    monkeypatch.setattr(cli, "ROOT", tmp_path)               # só para a frase "Projeto montado em ..."
    return tmp_path


def _novo_projeto(casa, nome):
    """Vídeo falado curto (6 s), com a fala de teste no lugar da transcrição (sem baixar modelo)."""
    pasta = casa / nome
    (pasta / "bruto").mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=160x284:r=30:d=6", "-f", "lavfi",
                    "-i", "anoisesrc=d=6:a=0.3", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                    str(pasta / "bruto" / "a.mp4")], check=True)
    (pasta / "projeto.yaml").write_text(yaml.safe_dump({"titulo": "Pele com viço", "template": "divine"},
                                                       allow_unicode=True), encoding="utf-8")
    (pasta / "trabalho" / "transcricoes").mkdir(parents=True)
    (pasta / "trabalho" / "transcricoes" / "marcador.json").write_text("{}", encoding="utf-8")   # liga o transcritor
    return pasta


def _auto(pasta):
    cli.cmd_auto(argparse.Namespace(projeto=str(pasta), template=None, previa=False))
    return yaml.safe_load((pasta / "projeto.yaml").read_text(encoding="utf-8"))


def _editar_a_mao(pasta, efeito="congelar"):
    """O que o Renato faz no Estúdio: legenda mais para baixo, trilha mais baixa, ritmo calmo e um efeito tirado."""
    d = yaml.safe_load((pasta / "projeto.yaml").read_text(encoding="utf-8"))
    assert d.get("legendas"), "vídeo falado sai com legenda"
    leg = d["legendas"] if isinstance(d["legendas"], dict) else {"ativo": True}
    d["legendas"] = {**leg, "posicao": 0.74}
    d["audio"] = {**(d.get("audio") or {}), "volume_trilha_db": -26}
    d["ritmo"] = "calmo"
    d["efeitos"] = [e for e in d.get("efeitos") or [] if e.get("tipo") != efeito]
    (pasta / "projeto.yaml").write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _com_efeito(pasta, efeito="congelar"):
    """O plano automático deste vídeo tem o efeito (como quando o roteiro põe um efeito no ponto da fala)."""
    plano = aprende_edicoes.ler_retrato(pasta)
    plano["efeitos"] = list(plano.get("efeitos") or []) + [{"tipo": efeito, "inicio": 1.5}]
    aprende_edicoes.guardar_retrato(pasta, plano)
    d = yaml.safe_load((pasta / "projeto.yaml").read_text(encoding="utf-8"))
    d["efeitos"] = list(plano["efeitos"])
    (pasta / "projeto.yaml").write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False), encoding="utf-8")


def test_dois_videos_viram_padrao_e_o_terceiro_ja_sai_com_ele(casa):
    # ---- vídeo 1: a edição automática guarda o retrato; ele muda à mão e aprova: anota, mas não vira padrão
    a = _novo_projeto(casa, "2026-12-01_video-a")
    _auto(a)
    assert (a / "trabalho" / "plano_auto.yaml").exists()
    _com_efeito(a)
    _editar_a_mao(a)
    aprendizado.marcar(a, "V1", "saida/a.mp4", status="aprovado")
    assert pedidos.lista_padroes() == []                     # uma vez só não vira nada
    vistas = {o["chave"]: o for o in aprende_edicoes.observadas()}
    assert vistas["campo:legendas.posicao:+"]["faltam"] == 1
    assert "efeito:congelar" in vistas and 'campo:ritmo="calmo"' in vistas

    # ---- aprovar de novo o mesmo vídeo (outra versão) não conta como segundo vídeo
    aprendizado.marcar(a, "V2", "saida/a2.mp4", status="aprovado")
    assert pedidos.lista_padroes() == []

    # ---- vídeo 2: a mesma mudança vira padrão, na lista "O que já aprendi com você"
    b = _novo_projeto(casa, "2026-12-02_video-b")
    _auto(b)
    _com_efeito(b)
    _editar_a_mao(b)
    aprendizado.marcar(b, "V1", "saida/b.mp4", status="aprovado")
    p = pedidos.padroes()
    assert p["campos"]["legendas.posicao"] == 0.74
    assert p["campos"]["audio.volume_trilha_db"] == -26
    assert p["campos"]["ritmo"] == "calmo"
    assert "congelar" in pedidos.efeitos_que_o_renato_tira()
    chaves = {x["chave"] for x in pedidos.lista_padroes()}
    assert {"campo:legendas.posicao", "campo:audio.volume_trilha_db", "campo:ritmo", "efeito:congelar"} <= chaves
    assert all("—" not in x["texto"] and "–" not in x["texto"] for x in pedidos.lista_padroes())

    # ---- vídeo 3: a edição automática já sai com o que ele faz sempre
    c = _novo_projeto(casa, "2026-12-03_video-c")
    d = _auto(c)
    assert d["legendas"]["posicao"] == 0.74
    assert d["audio"]["volume_trilha_db"] == -26
    assert d["ritmo"] == "calmo"
    assert all(e.get("tipo") != "congelar" for e in d.get("efeitos") or [])
    plano = {"efeitos": [{"tipo": "congelar", "inicio": 2.0}, {"tipo": "zoom_batida", "inicio": 4.0}]}
    assert aprende_edicoes.aplicar(plano) and plano["efeitos"] == [{"tipo": "zoom_batida", "inicio": 4.0}]
    # efeito que ele mesmo pôs no projeto antes de refazer a edição automática fica
    posto = {"efeitos": [{"tipo": "congelar", "inicio": 2.0}]}
    plano = {"efeitos": [{"tipo": "congelar", "inicio": 2.0}, {"tipo": "congelar", "inicio": 9.0}]}
    aprende_edicoes.aplicar(plano, posto)
    assert plano["efeitos"] == [{"tipo": "congelar", "inicio": 2.0}]
    # e, como já sai feito, aprovar sem mexer não ensina nada de novo
    aprendizado.marcar(c, "V1", "saida/c.mp4", status="aprovado")
    assert aprende_edicoes.registrar(c)["mudancas"] == []


def test_esquecer_desfaz_e_so_volta_com_mais_dois_videos(casa):
    for nome in ("2026-12-01_a", "2026-12-02_b"):
        pasta = casa / nome
        aprende_edicoes.guardar_retrato(pasta, {"ritmo": "viral", "legendas": True})
        aprende_edicoes.registrar(pasta, {"ritmo": "calmo", "legendas": True})
    assert pedidos.padroes()["campos"]["ritmo"] == "calmo"
    assert pedidos.esquecer("campo:ritmo")
    assert "ritmo" not in pedidos.padroes()["campos"]
    # aprovar de novo um dos vídeos que já ensinaram não traz o padrão de volta
    aprende_edicoes.registrar(casa / "2026-12-02_b", {"ritmo": "calmo", "legendas": True})
    assert "ritmo" not in pedidos.padroes()["campos"]
    pasta = casa / "2026-12-04_c"
    aprende_edicoes.guardar_retrato(pasta, {"ritmo": "viral"})
    aprende_edicoes.registrar(pasta, {"ritmo": "calmo"})
    assert "ritmo" not in pedidos.padroes()["campos"]          # um vídeo novo só: ainda não
    pasta = casa / "2026-12-05_d"
    aprende_edicoes.guardar_retrato(pasta, {"ritmo": "viral"})
    aprende_edicoes.registrar(pasta, {"ritmo": "calmo"})
    assert pedidos.padroes()["campos"]["ritmo"] == "calmo"


def test_compara_o_que_ele_mudou_a_mao():
    plano = {"legendas": True, "ritmo": "viral", "audio": {"trilha": True},
             "efeitos": [{"tipo": "zoom_batida", "inicio": 4.0}, {"tipo": "congelar", "inicio": 8.0},
                         {"tipo": "luz_dourada", "inicio": 12.0}],
             "versoes": [{"nome": "V1", "hook_id": "A-H18"}, {"nome": "V2"}]}
    final = {"legendas": {"ativo": True, "posicao": 0.6, "tamanho": 66}, "ritmo": "viral",
             "audio": {"trilha": True, "volume_trilha_db": -12},
             "efeitos": [{"tipo": "zoom_batida", "inicio": 4.5}, {"tipo": "foco_lente", "inicio": 8.2}],
             "efeitos_evitar": [{"tipo": "vidro", "inicio": 6.0}],
             "versoes": [{"nome": "V1", "hook_id": "A-H18", "fontes": "P2"}, {"nome": "V2"}]}
    m = {x["chave"]: x for x in aprende_edicoes.comparar(plano, final, fontes_do_plano="P1")}
    assert set(m) == {"campo:legendas.posicao:-", "campo:legendas.tamanho:+", "campo:audio.volume_trilha_db:+",
                      "efeito:congelar", "efeito:luz_dourada", "efeito:vidro", "fontes:P2"}
    assert m["efeito:congelar"]["por"] == "foco_lente"          # trocado por outro no mesmo ponto
    assert "por" not in m["efeito:luz_dourada"]                 # tirado
    assert all("—" not in x["texto"] and "–" not in x["texto"] for x in m.values())
    # o zoom mudou de segundo, mas continua no vídeo: não é efeito tirado; fontes iguais às do rodízio não contam
    final["versoes"][0]["fontes"] = "P1"
    assert "fontes:P1" not in {x["chave"] for x in aprende_edicoes.comparar(plano, final, fontes_do_plano="P1")}


def test_hook_trocado_pelo_tipo_vira_padrao_da_versao_1(casa):
    from divine_studio.hooks import por_id, sortear
    hooks = sortear(9, tema="pele", semente=3)
    por_tipo = {}
    for h in hooks:
        por_tipo.setdefault(h["tipo"], []).append(h["id"])
    tipo = next(t for t, ids in por_tipo.items() if len(ids) >= 2)
    outro = next(h["id"] for h in hooks if h["tipo"] != tipo)
    for i, nome in enumerate(("2026-12-01_h1", "2026-12-02_h2")):
        pasta = casa / nome
        aprende_edicoes.guardar_retrato(pasta, {"versoes": [{"nome": "V1", "hook_id": outro}]})
        r = aprende_edicoes.registrar(pasta, {"versoes": [{"nome": "V1", "hook_id": por_tipo[tipo][i]}]})
        assert r["mudancas"][0]["chave"] == f"hook_tipo:{tipo}"
    assert pedidos.padroes()["campos"]["hook_tipo"] == tipo
    novo = {"titulo": "pele", "versoes": [{"nome": "V1", "hook_id": outro, "hook": None}, {"nome": "V2"}]}
    assert aprende_edicoes.aplicar(novo)
    assert por_id(novo["versoes"][0]["hook_id"])["tipo"] == tipo


def test_sem_retrato_nada_e_comparado_e_aprovar_nunca_quebra(casa):
    pasta = casa / "2026-12-01_manual"
    (pasta / "trabalho").mkdir(parents=True)
    (pasta / "projeto.yaml").write_text("titulo: x\nritmo: calmo\n", encoding="utf-8")
    assert aprende_edicoes.registrar(pasta) == {"mudancas": [], "novos_padroes": []}
    aprendizado.marcar(pasta, "V1", "saida/x.mp4", status="aprovado")
    assert pedidos.lista_padroes() == []


def test_os_testes_nao_tocam_no_que_o_app_observou_de_verdade():
    assert aprende_edicoes._arq().parent != aprendizado.PROJETOS


def test_sugestoes_mostram_o_que_esta_aprendendo_e_o_que_aprendeu(casa):
    from divine_studio import sugestoes
    for nome in ("2026-12-01_s1", "2026-12-02_s2"):
        pasta = casa / nome
        aprende_edicoes.guardar_retrato(pasta, {"legendas": {"ativo": True, "posicao": 0.66}})
        aprende_edicoes.registrar(pasta, {"legendas": {"ativo": True, "posicao": 0.6}})
        s = {x["titulo"]: x["texto"] for x in sugestoes.das_edicoes(nome)}
        if nome.endswith("s1"):
            assert "mais 1 vídeo" in s["Estou aprendendo com o que você mudou"]
        else:
            assert "0.6" in s["Aprendi com as suas mudanças à mão"]
        assert all("—" not in t and "–" not in t for t in s.values())
    assert pedidos.padroes()["campos"]["legendas.posicao"] == 0.6


def test_hook_sorteado_pelo_app_nao_conta_como_troca(casa):
    pasta = casa / "2026-12-01_sorteio"
    aprende_edicoes.guardar_retrato(pasta, {"versoes": [{"nome": "V1", "hook": "auto"}]})
    (pasta / "trabalho" / "hooks_sorteados.json").write_text(json.dumps({"V1": "A-H18"}), encoding="utf-8")
    assert aprende_edicoes.registrar(pasta, {"versoes": [{"nome": "V1", "hook_id": "A-H18"}]})["mudancas"] == []
    m = aprende_edicoes.registrar(pasta, {"versoes": [{"nome": "V1", "hook_id": "A-H17"}]})["mudancas"]
    assert [x["tipo"] for x in m] == ["hook"]
