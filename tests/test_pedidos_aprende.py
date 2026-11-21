"""Pedidos precisos e auto aprendizado (21/11/2026): o que o Renato dita vira a mudança certa, o que ele gosta vira
padrão dos próximos vídeos, o que o app aprendeu fica à vista e pode ser esquecido, e nada vira regra por engano."""
import copy
import json
import threading
import urllib.error
import urllib.request

import pytest
import yaml

from divine_studio import aprendizado, auto, painel, pedidos, ritmo, rodizio, roteirista

BASE = {"efeitos": [{"tipo": "zoom_batida", "inicio": 10.0}], "mensagens": [{"titulo": "Oi", "inicio": 12.0}],
        "legendas": True, "versoes": [{"nome": "V1"}, {"nome": "V2"}, {"nome": "V3"}]}
AUTOS = [{"tipo": "congelar", "inicio": 10.2}]
CTX = {"versao": "V1", "fontes": {"V1": "P1", "V2": "P2", "V3": "P3"}, "alternativas": ["P1", "P2", "P3", "P4", "A"],
       "duracao_certa": True}


def _pedir(texto, proj=None, autos=AUTOS, dur=30.0, ctx=CTX):
    return pedidos.aplicar(copy.deepcopy(BASE if proj is None else proj), texto, dur, autos, ctx)


@pytest.fixture
def casa(tmp_path, monkeypatch):
    """Padrões aprendidos numa pasta de teste (nunca na pasta de projetos de verdade)."""
    monkeypatch.setattr(aprendizado, "PROJETOS", tmp_path)
    monkeypatch.setattr(rodizio, "_PREFS", {})
    return tmp_path


def _falar(frases):
    out, t = [], 0.0
    for f in frases:
        for w in f.split():
            out.append({"texto": w, "inicio": round(t, 2), "fim": round(t + 0.3, 2)})
            t += 0.35
        t += 0.2
    return out


# ---------------------------------------------------------------- nada vira regra por engano

def test_pedido_com_segundo_nunca_vira_regra_do_video_todo(casa):
    r = _pedir("Aos 10 segundos tira os efeitos")
    assert [a["feito"] for a in r["aplicados"]] == ["Tirei o efeito de 10.0 s"]
    assert "ritmo_fixo" not in r["projeto"] and not r["aprendidos"]       # antes: sem efeitos em TODOS os próximos
    geral = _pedir("tira os efeitos")                                    # sem segundo continua sendo do vídeo todo
    assert geral["projeto"]["ritmo_fixo"] is True and geral["aprendidos"]


def test_tira_os_efeitos_sonoros_nao_tira_os_efeitos_visuais(casa):
    r = _pedir("tira os efeitos sonoros")
    assert r["projeto"].get("sfx_automaticos") is False and "ritmo_fixo" not in r["projeto"]


def test_efeito_ja_tirado_nao_conta_duas_vezes(casa):
    pasta = casa / "2026-11-21_x"
    (pasta / "trabalho").mkdir(parents=True)
    (pasta / "trabalho" / "linha_V1.json").write_text(json.dumps({"efeitos": [{"tipo": "congelar", "inicio": 4.0}]}))
    (pasta / "projeto.yaml").write_text(yaml.safe_dump({"titulo": "X"}), encoding="utf-8")
    r = pedidos.aplicar_no_projeto(pasta, "aos 4 segundos tira o efeito")
    (pasta / "projeto.yaml").write_text(yaml.safe_dump({"titulo": "X", **r["dados"]}), encoding="utf-8")   # o painel grava
    r2 = pedidos.aplicar_no_projeto(pasta, "aos 4 segundos tira o efeito")          # repetiu antes de gerar a prévia
    assert not r2["aplicados"] and "já foi tirado" in r2["avisos"][0]["motivo"]
    assert pedidos.padroes()["efeitos_tirados"] == {"congelar": 1} and not pedidos.efeitos_que_o_renato_tira()


def test_tira_o_efeito_nunca_apaga_um_texto(casa):
    proj = {"mensagens": [{"titulo": "Pele *boa*", "inicio": 10.5}]}
    r = _pedir("aos 10 segundos tira o efeito", proj, autos=[])
    assert not r["aplicados"] and r["projeto"]["mensagens"] == proj["mensagens"]
    assert "textos em 10.5 s" in r["avisos"][0]["motivo"]
    assert _pedir("aos 10 segundos tira isso", proj, autos=[])["aplicados"][0]["feito"] == "Tirei o texto de 10.5 s"
    perto = _pedir("aos 12 segundos tira isso")                          # texto em 12.0, efeitos em 10.0 e 10.2
    assert perto["aplicados"][0]["feito"] == "Tirei o texto de 12.0 s"


# ---------------------------------------------------------------- o que ele dita vira a mudança certa

def test_varios_pedidos_ditados_de_uma_vez(casa):
    r = _pedir("aos 10 segundos tira o efeito e aos 12 tira o texto")
    assert [a["feito"] for a in r["aplicados"]] == ["Tirei o efeito de 10.0 s", "Tirei o texto de 12.0 s"]
    r = _pedir("aos 10 segundos tira o efeito aos 12 segundos troca o texto por pele firme e macia")   # sem pontuação
    assert r["projeto"]["mensagens"][0]["titulo"] == "pele firme e macia" and len(r["aplicados"]) == 2
    r = _pedir("coloca um zoom aos 8 segundos e tira o efeito aos 10 segundos")
    assert {"tipo": "zoom_batida", "inicio": 8.0} in r["projeto"]["efeitos"] and len(r["projeto"]["efeitos"]) == 1
    r = _pedir("legenda maior e mais para baixo")
    assert r["projeto"]["legendas"] == {"ativo": True, "posicao": 0.7, "tamanho": 64.0}
    r = _pedir('aos 5 segundos coloca o texto "Pele sem pressa, no seu tempo"')         # aspas nunca são cortadas
    assert r["projeto"]["mensagens"][-1] == {"titulo": "Pele sem pressa, no seu tempo", "inicio": 5.0}


def test_numero_por_extenso_do_ditado(casa):
    assert pedidos._tempo("tira o efeito aos dez segundos", 30) == 10.0
    assert pedidos._tempo("aos vinte e cinco segundos coloca um zoom", 30) == 25.0
    assert pedidos._tempo("coloca um zoom aos 8 segundos", 30) == 8.0                    # "um zoom" não é o segundo 1
    assert _pedir("tira o efeito aos dez segundos")["aplicados"][0]["feito"] == "Tirei o efeito de 10.0 s"


def test_mude_troque_melhore_troca_por_outro_efeito(casa):
    """A frase do Renato: "aos 10 segundos teve algum elemento, mude, troque, melhore"."""
    r = _pedir("Aos 10 segundos teve algum elemento, mude, troque, melhore")
    assert len(r["aplicados"]) == 1 and r["projeto"]["efeitos"] == [{"tipo": "foco_lente", "inicio": 10.0}]
    p, vistos = copy.deepcopy(BASE), []
    for _ in range(5):                                # pedir de novo no mesmo ponto: outro efeito, nunca um já recusado
        r = pedidos.aplicar(p, "aos 10,2 segundos melhora o efeito", 30.0, AUTOS, CTX)
        p = r["projeto"]
        if r["aplicados"]:
            vistos.append(next(e["tipo"] for e in p["efeitos"] if e["inicio"] == 10.2))
    assert vistos == ["foco_lente", "luz_dourada", "revelar_foco", "holofote"]
    assert "Já testei" in r["avisos"][0]["motivo"]
    assert {"tipo": "congelar", "inicio": 10.2} in p["efeitos_evitar"]                 # o automático recusado não volta
    so_texto = _pedir("aos 12 segundos melhora")                                      # o mais perto é um texto
    assert not so_texto["aplicados"] and "entre aspas" in so_texto["avisos"][0]["motivo"]


def test_texto_fora_do_compliance_nao_entra(casa):
    r = _pedir('aos 5 segundos coloca o texto "Resultado garantido, e sem dor"')
    assert not r["aplicados"] and "CFM" in r["avisos"][0]["motivo"] and len(r["projeto"]["mensagens"]) == 1
    r = _pedir('aos 12 segundos troca o texto por "Pele 100% nova em 7 dias"')
    assert not r["aplicados"] and r["projeto"]["mensagens"][0]["titulo"] == "Oi"


def test_segundo_depois_do_fim_do_video(casa):
    r = _pedir("aos 40 segundos coloca um zoom")
    assert not r["aplicados"] and "não existe o segundo 40" in r["avisos"][0]["motivo"]
    sem_medida = pedidos.aplicar(copy.deepcopy(BASE), "aos 40 segundos coloca um zoom", 30.0)   # duração desconhecida
    assert sem_medida["aplicados"]
    assert "Faltou dizer o segundo" in _pedir("tira o zoom")["avisos"][0]["motivo"]
    assert _pedir("faz um café")["nao_entendi"] == ["faz um café"] and not _pedir("faz um café")["avisos"]


# ---------------------------------------------------------------- fontes: gostei, padroniza

def _projeto_com_fontes(casa, nome="2026-11-21_fontes"):
    pasta = casa / nome
    (pasta / "trabalho").mkdir(parents=True)
    (pasta / "projeto.yaml").write_text(yaml.safe_dump({"titulo": "X", "versoes": [{"nome": "V1"}, {"nome": "V2"},
                                                                                    {"nome": "V3"}]}), encoding="utf-8")
    (pasta / "trabalho" / "rodizio_escolhido.json").write_text(json.dumps(
        {"V1": {"fontes": "P1"}, "V2": {"fontes": "P2"}, "V3": {"fontes": "P3"}}))
    return pasta


def test_gostei_das_fontes_vira_padrao_dos_proximos(casa):
    pasta = _projeto_com_fontes(casa)
    r = pedidos.aplicar_no_projeto(pasta, "Gostei das fontes da versão 2, padroniza")
    assert "viraram o padrão" in r["aplicados"][0]["feito"] and r["aprendi"] and not r["dados"]
    assert pedidos.fontes_padrao() == "P2"
    assert pedidos.aplicar_no_projeto(pasta, "padroniza essa fonte", "V3")["aplicados"]     # sem dizer: a versão aberta
    assert pedidos.fontes_padrao() == "P3"
    assert any(x["chave"] == "fontes_padrao" for x in pedidos.lista_padroes())
    sem_previa = casa / "2026-11-21_novo"
    sem_previa.mkdir()
    (sem_previa / "projeto.yaml").write_text("titulo: Y\n", encoding="utf-8")
    r = pedidos.aplicar_no_projeto(sem_previa, "gostei das fontes")
    assert not r["aplicados"] and "gere a prévia" in r["avisos"][0]["motivo"]
    assert pedidos.aplicar(dict(BASE), "testa outras fontes")["projeto"]["fontes_livres"] is True   # continua valendo


def test_nao_gostei_das_fontes_troca_nesta_e_evita_nas_proximas(casa):
    pasta = _projeto_com_fontes(casa)
    pedidos.aplicar_no_projeto(pasta, "gostei das fontes da versão 3")
    r = pedidos.aplicar_no_projeto(pasta, "não gostei das fontes da versão 3")
    v3 = next(v for v in r["dados"]["versoes"] if v["nome"] == "V3")
    assert v3["fontes"] not in ("P1", "P2", "P3") and pedidos.fontes_evitadas() == {"P3"}
    assert pedidos.fontes_padrao() is None                               # a que era padrão deixou de ser
    for _ in range(3):
        assert "P3" not in rodizio.escolher_fontes(3)


def test_esquecer_desfaz_o_padrao_e_guarda_o_historico(casa):
    pasta = _projeto_com_fontes(casa)
    pedidos.aplicar_no_projeto(pasta, "legenda maior\ngostei das fontes da versão 1")
    chaves = {x["chave"] for x in pedidos.lista_padroes()}
    assert chaves == {"fontes_padrao", "campo:legendas.tamanho"}
    assert pedidos.esquecer("campo:legendas.tamanho") and not pedidos.esquecer("campo:legendas.tamanho")
    novo = {"titulo": "Outro", "legendas": True}
    assert not pedidos.aplicar_padroes(novo) and novo["legendas"] is True
    d = pedidos.padroes()
    assert d["fontes_padrao"] == "P1" and d["esquecidos"][0]["chave"] == "campo:legendas.tamanho"   # nada some


# ---------------------------------------------------------------- o que ele tira sempre não volta em ponto nenhum

def test_efeito_que_ele_tira_sempre_sai_de_todos_os_pontos_automaticos(casa):
    proj = {"titulo": "Laser", "ritmo": "viral", "versoes": [{"nome": "V1"}]}
    antes = [e["tipo"] for e in ritmo.planejar(proj, {"nome": "V1"}, 24.0)]
    assert "congelar" in antes                                           # a pausa antes do CTA
    pedidos.aprender([{"efeito_tirado": "congelar"}, {"efeito_tirado": "congelar"}])
    depois = [e["tipo"] for e in ritmo.planejar(proj, {"nome": "V1"}, 24.0)]
    assert "congelar" not in depois and depois
    efs = [{"tipo": "zoom_batida", "inicio": 3.0}, {"tipo": "zoom_digital", "inicio": 12.0}]
    eq = {"max_zoom_por_video": 1, "troca_do_zoom": ["foco_lente", "luz_dourada"]}
    assert [e["tipo"] for e in ritmo._um_zoom(efs, eq, "V2", {"foco_lente"})] == ["zoom_batida", "luz_dourada"]


# ---------------------------------------------------------------- edição automática: hooks diferentes e a ideia

FALA = ["Você sabia que o colágeno cai depois dos 25?", "Você sabia que o colágeno cai depois dos 25 anos?",
        "O laser estimula a pele de dentro para fora.", "Nunca esfregue a pele depois do procedimento.",
        "A recuperação pede protetor solar todos os dias.", "Cada pele responde no seu tempo.", "Agende sua avaliação."]


def test_tentativa_repetida_nao_ocupa_dois_hooks():
    ganchos = [g[0]["titulo"] for g in roteirista.ganchos_da_fala(_falar(FALA), 3)]
    assert len(ganchos) == 3 and sum("sabia" in g for g in ganchos) == 1
    plano = {"fonte": "ia", "versoes": [{"hook": [{"titulo": "Sua pele *avisa*"}]}, {"hook": [{"titulo": "Sua pele avisa!"}]},
                                        {"hook": [{"titulo": "O colágeno *cai*"}]}]}
    proj = {"titulo": "x", "versoes": [{"nome": f"V{k}", "hook": "auto"} for k in (1, 2, 3)]}
    vs = roteirista.aplicar(proj, plano)["versoes"]
    assert vs[1]["hook"] == "auto" and isinstance(vs[0]["hook"], list) and isinstance(vs[2]["hook"], list)


def test_a_ideia_escrita_puxa_as_frases_da_fala():
    fala = _falar(FALA)
    ideia = "quero falar da recuperação e do protetor solar"
    assert not any("protetor" in m["titulo"] for m in auto.mensagens_da_fala(fala, "co2", 2))
    assert any("protetor" in m["titulo"] for m in auto.mensagens_da_fala(fala, "co2", 2, ideia))
    assert any("protetor" in g[0]["titulo"] for g in roteirista.ganchos_da_fala(fala, 3, ideia))
    assert roteirista.pontos_da_ideia("A recuperação pede protetor solar", "") == 0.0
    plano = roteirista.planejar_regras({"titulo": "Vídeo", "ideia": ideia}, fala)
    assert any("protetor" in m["titulo"] for m in plano["mensagens"])


# ---------------------------------------------------------------- painel

@pytest.fixture
def servidor(casa, monkeypatch):
    monkeypatch.setattr(painel, "PROJETOS", casa)
    srv = painel.ThreadingHTTPServer(("127.0.0.1", 0), painel.Painel)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def _http(url, corpo=None):
    req = urllib.request.Request(url, data=None if corpo is None else json.dumps(corpo).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def test_painel_mostra_o_motivo_e_o_que_aprendeu(casa, servidor):
    pasta = _projeto_com_fontes(casa)
    (pasta / "trabalho" / "base.json").write_text(json.dumps({"duracao": 20}))
    st, r = _http(servidor + "/api/pedido", {"p": pasta.name, "versao": "V1", "texto":
                  "aos 40 segundos coloca um zoom\nnão gostei das fontes da versão 2\nlegenda maior"})
    assert st == 200 and r["mudou"] and "não existe o segundo 40" in r["avisos"][0]["motivo"]
    gravado = yaml.safe_load((pasta / "projeto.yaml").read_text(encoding="utf-8"))
    assert gravado["legendas"]["tamanho"] == 64 and gravado["versoes"][1]["fontes"] not in ("P1", "P2", "P3")
    st, r = _http(servidor + "/api/padroes")
    assert st == 200 and {x["chave"] for x in r["padroes"]} == {"fontes_evitar:P2", "campo:legendas.tamanho"}
    st, r = _http(servidor + "/api/padroes/esquecer", {"chave": "fontes_evitar:P2"})
    assert st == 200 and [x["chave"] for x in r["padroes"]] == ["campo:legendas.tamanho"]
    st, r = _http(servidor + "/api/padroes/esquecer", {"chave": "fontes_evitar:P2"})
    assert st == 400 and "já não estava" in r["erro"]
    html = (painel.WEB / "index.html").read_text(encoding="utf-8")
    js = (painel.WEB / "app.js").read_text(encoding="utf-8")
    assert 'id="ip-padroes"' in html and "/api/padroes/esquecer" in js and "ip-motivo" in js


# ---------------------------------------------------------------- revisão de 21/11/2026 (casos que ainda erravam)

def test_gostei_mas_testa_outras_padroniza_e_liga_o_teste(casa):
    """As palavras do Renato: "gostei de uma combinação de fontes. A gente padroniza. Se eu pedir outras variedades
    de fontes para checar se tem melhor, aí beleza, a gente testa"."""
    r = _pedir("Gostei das fontes, mas testa outras pra ver se tem melhor")
    assert r["projeto"]["fontes_livres"] is True                          # V2 e V3 testam
    assert [a["aprende"] for a in r["aprendidos"]] == [{"fontes_padrao": "P1"}]      # e a V1 fica na que ele gostou


def test_parar_de_testar_e_tamanho_da_letra_nao_viram_fonte_evitada(casa):
    r = _pedir("Não quero mais testar outras fontes")
    assert r["projeto"]["fontes_livres"] is False and not r["aprendidos"] and "versoes" not in _mudou(r)
    for frase in ("Não gostei do tamanho da letra", "não gostei da cor da letra", "gostei da combinação de efeitos"):
        r = _pedir(frase)
        assert not r["aplicados"] and not r["aprendidos"], frase
    assert pedidos.padroes()["fontes_evitar"] == [] and pedidos.padroes()["fontes_padrao"] is None


def _mudou(r):
    return {k for k in r["projeto"] if r["projeto"][k] != BASE.get(k)}


def test_versao_das_fontes_dita_de_outros_jeitos(casa):
    assert _pedir("gostei da combinação de fontes da 2")["aprendidos"][0]["aprende"] == {"fontes_padrao": "P2"}
    assert _pedir("essa combinação ficou ótima, padroniza")["aprendidos"][0]["aprende"] == {"fontes_padrao": "P1"}
    r = _pedir("gostei da versão 2, padroniza")                # sem dizer o quê: não chuta, explica
    assert not r["aplicados"] and "gostei das fontes da versão 2" in r["avisos"][0]["motivo"]


def test_melhore_nao_conta_como_efeito_tirado(casa):
    """"Melhore este ponto" não é "nunca mais use este efeito": pedido em dois vídeos, nada é banido."""
    for nome in ("a", "b"):
        pasta = casa / nome
        (pasta / "trabalho").mkdir(parents=True)
        (pasta / "trabalho" / "linha_V1.json").write_text(json.dumps({"efeitos": [{"tipo": "congelar", "inicio": 10.2}]}))
        (pasta / "projeto.yaml").write_text(yaml.safe_dump({"titulo": nome}), encoding="utf-8")
        r = pedidos.aplicar_no_projeto(pasta, "aos 10 segundos melhora")
        assert r["aplicados"] and not r["aprendi"]
        assert r["dados"]["efeitos_evitar"] == [{"tipo": "congelar", "inicio": 10.2}]     # sai só deste ponto
    assert pedidos.padroes()["efeitos_tirados"] == {} and ritmo._banidos() == set()


def test_o_que_ele_manda_manter_nao_e_apagado(casa):
    r = _pedir("aos 10 segundos tira os efeitos e deixa só o texto")
    assert [a["feito"] for a in r["aplicados"]] == ["Tirei o efeito de 10.0 s"]
    assert r["projeto"]["mensagens"] == BASE["mensagens"]
    r = _pedir("aos 12 segundos tira o texto mas mantém o efeito")
    assert [a["feito"] for a in r["aplicados"]] == ["Tirei o texto de 12.0 s"] and r["projeto"]["efeitos"] == BASE["efeitos"]


def test_texto_entre_aspas_chega_inteiro_e_passa_pelo_revisor(casa):
    r = _pedir('Aos 12 segundos troca o texto por "Cuide hoje e depois agradeça"')
    assert r["projeto"]["mensagens"] == [{"titulo": "Cuide hoje e depois agradeça", "inicio": 12.0}] and not r["nao_entendi"]
    r = _pedir('Aos 12 segundos troca o texto por "Antes e depois da paciente"')
    assert not r["aplicados"] and r["projeto"]["mensagens"] == BASE["mensagens"]
    assert "Antes e depois" in r["avisos"][0]["motivo"]
    r = _pedir("Aos 12 segundos troca o texto por Cuide hoje e depois agradeça")           # sem aspas também
    assert r["projeto"]["mensagens"][0]["titulo"] == "Cuide hoje e depois agradeça"
    r = _pedir("Aos 12 troca o texto por Pele firme e sem manchas")                        # o "sem" é do texto
    assert r["projeto"]["mensagens"][0]["titulo"] == "Pele firme e sem manchas"
    r = _pedir('aos 10 segundos tira o efeito e depois aos 12 troca o texto por "Pele firme"')
    assert len(r["aplicados"]) == 2


def test_segundo_pedido_sem_tempo_vale_para_o_mesmo_segundo(casa):
    r = _pedir("aos 10 tira o efeito e coloca um zoom", {"efeitos": [{"tipo": "luz_dourada", "inicio": 10.0}]}, autos=[])
    assert [a["feito"] for a in r["aplicados"]] == ["Tirei o efeito de 10.0 s", "Pus zoom_batida em 10.0 s"]
    assert r["projeto"]["efeitos"] == [{"tipo": "zoom_batida", "inicio": 10.0}] and not r["nao_entendi"]
    r = _pedir("aos 10 tira o efeito e coloca um zoom e aos 12 tira o texto")
    assert len(r["aplicados"]) == 3 and r["projeto"]["mensagens"] == []


def test_pedido_com_qualquer_tempo_nunca_vira_padrao(casa):
    for frase in ("no começo tira os efeitos", "tira os efeitos do começo", "no final tira os efeitos",
                  "menos efeitos aos 10 segundos", "tira a música no final", "mais dinâmico no começo"):
        r = _pedir(frase)
        assert not r["aprendidos"] and "ritmo" not in r["projeto"] and "ritmo_fixo" not in r["projeto"], frase
        assert "audio" not in r["projeto"], frase
        if not r["aplicados"]:
            assert "só naquele ponto" in r["avisos"][0]["motivo"], frase
    assert _pedir("menos efeitos")["aprendidos"] and _pedir("tira a música")["aprendidos"]     # sem tempo: do vídeo todo


def test_texto_de_tela_com_quantidade_ou_prazo_e_recusado(casa):
    for texto in ("Emagreça 10 kg em 30 dias", "Menos 5 cm de cintura", "Resultado em 3 sessões", "Perca até 8 quilos"):
        r = _pedir(f'Aos 5 segundos coloca o texto "{texto}"')
        assert not r["aplicados"] and "CFM" in r["avisos"][0]["motivo"], texto
    for texto in ("Agende sua avaliação", "3 cuidados depois do laser", "Colágeno cai depois dos 25"):
        assert _pedir(f'Aos 5 segundos coloca o texto "{texto}"')["aplicados"], texto


# ---------------------------------------------------------------- "cliquei para gerar a prévia e nada acontece"

def test_segunda_tarefa_da_sessao_do_painel_nao_trava(tmp_path, monkeypatch):
    """Em b5f22e3 `iniciar` segurava a trava e chamava `_concluir`, que pedia a mesma trava: a partir da segunda
    tarefa o painel parava de responder (a prévia não começava e nenhum projeto abria mais)."""
    monkeypatch.setattr(painel, "PROJETOS", tmp_path)
    monkeypatch.setattr(painel, "JOBS", {})

    class Falso:
        pid, returncode = 0, 0

        def __init__(self, *a, **k):
            self.vivo = True

        def poll(self):
            return None if self.vivo else 0
    monkeypatch.setattr(painel.subprocess, "Popen", Falso)
    for n in ("a", "b"):
        (tmp_path / n).mkdir()
        (tmp_path / n / "projeto.yaml").write_text("titulo: x\n", encoding="utf-8")
    feito = {}

    def duas():
        feito["um"] = painel.iniciar("a", "previa", ["V1"])
        with pytest.raises(ValueError):                       # mesma pasta, tarefa ainda rodando: recusa com frase
            painel.iniciar("a", "previa", ["V1"])
        feito["dois"] = painel.iniciar("b", "previa", ["V1"])
        painel.JOBS[feito["um"]]["proc"].vivo = False         # a primeira terminou
        feito["tres"] = painel.iniciar("a", "previa", ["V1"])
        feito["detalhe"] = painel._job_do_projeto("a")
    t = threading.Thread(target=duas, daemon=True)
    t.start()
    t.join(20)
    assert not t.is_alive(), "o painel travou ao começar a segunda tarefa"
    assert len({feito["um"], feito["dois"], feito["tres"]}) == 3 and feito["detalhe"] == feito["tres"]
    for j in painel.JOBS.values():
        j["fh"].close()


def test_nenhum_toque_fica_mudo_na_tela():
    js = (painel.WEB / "app.js").read_text(encoding="utf-8")
    assert "unhandledrejection" in js and "O projeto ainda está abrindo" in js and "ipPendente" in js


def test_os_testes_nao_tocam_no_que_o_app_aprendeu_de_verdade():
    assert pedidos._arq_padroes().parent != aprendizado.PROJETOS


# ---------------------------------------------------------------- edição automática de vídeo sem fala

def test_video_sem_fala_tambem_tem_um_zoom_so_e_menos_efeitos(monkeypatch):
    """Em b5f22e3 um vídeo de 35 s sem fala saía com 12 efeitos automáticos e 5 ou 6 zooms, contra a regra
    "um zoom por vídeo" (config/viral.yaml > equilibrio.max_zoom_por_video)."""
    for nome in ("V1", "V2", "V3"):
        ef = ritmo.planejar({"ritmo": "viral"}, {"nome": nome}, 35.0)
        assert sum(1 for e in ef if e["tipo"] in ritmo.ZOOMS) <= 1, nome
        assert 3 <= len(ef) <= 10, nome
        assert max(sum(1 for x in ef if 0 <= x["inicio"] - e["inicio"] < 10) for e in ef) <= 3, nome
    cfg = copy.deepcopy(ritmo._cfg())
    cfg["equilibrio"]["vale_sem_fala"] = False                    # a regra mora no YAML: desligada, volta ao que era
    monkeypatch.setattr(ritmo, "_cfg", lambda: cfg)
    antigo = ritmo.planejar({"ritmo": "viral"}, {"nome": "V1"}, 35.0)
    assert sum(1 for e in antigo if e["tipo"] in ritmo.ZOOMS) > 1
