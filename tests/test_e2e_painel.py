"""Ponta a ponta do painel por HTTP, sem navegador: sobe o servidor de verdade (Painel) numa porta livre, com um
projeto sintético (vídeo lavfi de 8 s com áudio e fala de mentira por DIVINE_TRANSCRICAO_TESTE), percorre as rotas
que as telas usam e derruba o servidor no fim. Nada toca a pasta projetos/ do Renato: tudo fica numa pasta temporária.

Pega o que a tela mostraria como "Load failed", erro 500 ou botão que não responde, antes de chegar ao Mac."""
from __future__ import annotations

import http.client
import json
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

from divine_studio import cli, painel

SEM_FFMPEG = "sem FFmpeg/ffprobe: o percurso do painel precisa deles para o vídeo sintético"

NOME = "2026-12-01_teste-sintetico-painel"
FRASES = [("Você sabia que a pele do rosto muda com o tempo?", 0.0),
          ("O laser de CO2 renova a textura com cuidado.", 3.2),
          ("Agende sua avaliação pelo link da bio.", 5.5)]


def _fala() -> list:
    out = []
    for texto, ini in FRASES:
        t = ini
        for w in texto.split():
            out.append({"texto": w, "inicio": round(t, 2), "fim": round(t + 0.25, 2)})
            t += 0.28
    return out


def _projeto_sintetico(projetos: Path) -> Path:
    pasta = projetos / NOME
    for sub in ("bruto", "trabalho", "saida"):
        (pasta / sub).mkdir(parents=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=360x640:r=30:d=8",
                    "-f", "lavfi", "-i", "sine=frequency=220:d=8", "-shortest", "-c:v", "libx264", "-preset",
                    "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(pasta / "bruto" / "IMG_0001.mp4")],
                   check=True)
    modelo = (Path(painel.__file__).parent / "modelo_projeto.yaml").read_text(encoding="utf-8")
    modelo = modelo.replace("{data}", "2026-12-01").replace('"Tema do vídeo"', '"Teste sintético do painel"')
    (pasta / "projeto.yaml").write_text(modelo, encoding="utf-8")
    return pasta


@pytest.fixture(scope="module")
def servidor(tmp_path_factory):
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip(SEM_FFMPEG)                         # a conferência das rotas das telas roda mesmo sem FFmpeg
    raiz = tmp_path_factory.mktemp("painel_e2e")
    projetos = raiz / "projetos"
    pasta = _projeto_sintetico(projetos)
    fala = raiz / "fala.json"
    fala.write_text(json.dumps(_fala(), ensure_ascii=False), encoding="utf-8")
    mp = pytest.MonkeyPatch()
    mp.setattr(painel, "PROJETOS", projetos)
    mp.setattr(painel, "ERROS", projetos / ".erros_painel.log")
    mp.setattr(cli, "ROOT", raiz)                      # "Novo vídeo" pelo painel cria aqui, não em projetos/ do Renato
    mp.setenv("DIVINE_TRANSCRICAO_TESTE", str(fala))
    mp.delenv("ANTHROPIC_API_KEY", raising=False)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), painel.Painel)
    fio = threading.Thread(target=srv.serve_forever, daemon=True)
    fio.start()
    try:
        yield {"base": f"http://127.0.0.1:{srv.server_port}", "porta": srv.server_port, "pasta": pasta,
               "raiz": raiz, "projetos": projetos}
    finally:
        painel.parar_todas()
        srv.shutdown()
        srv.server_close()
        mp.undo()


def _pedir(base: str, caminho: str, dados=None, metodo: str | None = None, timeout: float = 60):
    corpo = json.dumps(dados).encode() if dados is not None else None
    req = urllib.request.Request(base + caminho, data=corpo, method=metodo or ("POST" if corpo is not None else "GET"))
    if corpo is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read()


def _json(base: str, caminho: str, dados=None):
    st, tipo, corpo = _pedir(base, caminho, dados)
    assert "json" in tipo, f"{caminho}: resposta sem JSON ({st}, {tipo})"
    return st, json.loads(corpo)


def _p() -> str:
    return urllib.parse.quote(NOME)


# ---------------------------------------------------------------- arquivos do visual

def test_pagina_inicial_e_todos_os_arquivos_que_ela_pede(servidor):
    """Todo <script src> e <link href> do index.html tem de chegar (arquivo novo de qualquer frente incluído)."""
    st, tipo, corpo = _pedir(servidor["base"], "/")
    assert st == 200 and "text/html" in tipo
    html = corpo.decode("utf-8")
    pedidos = re.findall(r'<(?:script[^>]*\ssrc|link[^>]*\shref)="(/[^"?#]+)', html)
    assert "/app.js" in pedidos and "/estilo.css" in pedidos
    for caminho in pedidos:
        st, tipo, corpo = _pedir(servidor["base"], caminho)
        assert st == 200 and corpo, f"{caminho} pedido pelo index.html respondeu {st}"
        if caminho.endswith(".js"):
            assert "javascript" in tipo, (caminho, tipo)
        if caminho.endswith(".css"):
            assert "css" in tipo, (caminho, tipo)


def test_arquivo_novo_da_pasta_web_e_servido_sem_lista_fixa(servidor, monkeypatch, tmp_path):
    """As frentes ligam CSS/JS novos no index.html (ex.: /design.css); antes, o painel só servia uma lista fixa e
    o arquivo novo voltava 404: o visual novo simplesmente não aparecia no Mac."""
    web = tmp_path / "web"
    shutil.copytree(painel.WEB, web)
    (web / "frente_nova.css").write_text(":root{--x:1}", encoding="utf-8")
    (web / "frente_nova.js").write_text("window.frenteNova = 1;", encoding="utf-8")
    monkeypatch.setattr(painel, "WEB", web)
    st, tipo, corpo = _pedir(servidor["base"], "/frente_nova.css")
    assert st == 200 and "css" in tipo and corpo == b":root{--x:1}"
    st, tipo, corpo = _pedir(servidor["base"], "/frente_nova.js")
    assert st == 200 and "javascript" in tipo
    # só arquivo do visual, direto na pasta web: nada de código, subpasta ou subir de pasta
    for ruim in ("/painel.py", "/../painel.py", "/%2e%2e/painel.py", "/web/app.js", "/nao_existe.js", "/.oculto.js"):
        con = http.client.HTTPConnection("127.0.0.1", servidor["porta"], timeout=10)
        con.request("GET", ruim)
        r = con.getresponse()
        r.read()
        con.close()
        assert r.status == 404, f"{ruim} deveria ser 404, veio {r.status}"


def test_toda_rota_que_as_telas_chamam_existe_no_painel():
    """Botão novo que chama /api/alguma-coisa que o painel não conhece só mostraria 'não encontrado' no Mac."""
    fonte = (Path(painel.__file__)).read_text(encoding="utf-8")
    # telas com módulo próprio (ex.: Editar foto em imagem.py) recebem as rotas pelo rota_get/rota_post dele
    for mod in sorted(Path(painel.__file__).parent.glob("*.py")):
        texto = mod.read_text(encoding="utf-8")
        if mod.name != "painel.py" and re.search(r"^def rota_(get|post)\(", texto, re.M):
            fonte += "\n" + texto
    conhecidas = set(re.findall(r'"(/api/[a-z_/]+)"', fonte))
    falta = []
    for js in sorted(painel.WEB.glob("*.js")) + sorted(painel.WEB.glob("*.html")):
        for rota in set(re.findall(r'["\'`](/api/[a-z_/]+)', js.read_text(encoding="utf-8"))):
            if not rota.endswith("/") and rota not in conhecidas:     # rota montada na hora (ex.: /api/x/${acao})
                falta.append(f"{js.name}: {rota}")
    assert not falta, "rotas chamadas pela tela e ausentes no painel:\n" + "\n".join(sorted(falta))


# ---------------------------------------------------------------- telas (o que cada uma pede ao abrir)

TELAS = ["/api/versao", "/api/projetos", "/api/videos", "/api/galeria", "/api/diagnostico", "/api/erros",
         "/api/celular", "/api/fontes", "/api/efeitos", "/api/sons", "/api/hooks", "/api/estudio",
         "/api/padroes", "/api/automacoes", "/api/crescimento", "/api/integracoes",
         "/api/programacao", "/api/tv", "/api/fala", "/api/fontes_legenda", "/api/carrossel/config",
         "/api/ia/estado", "/api/referencias", "/api/lab", "/api/biblioteca"]


def test_telas_respondem_sem_erro_de_servidor(servidor):
    falhas = []
    for caminho in TELAS:
        st, tipo, corpo = _pedir(servidor["base"], caminho)
        if st >= 500 or (st >= 400 and st != 404):
            falhas.append(f"{caminho}: {st} {corpo[:160]!r}")
        elif st == 404:
            falhas.append(f"{caminho}: rota sumiu (404)")
    assert not falhas, "\n".join(falhas)
    st, lista = _json(servidor["base"], "/api/projetos")
    assert any(x["nome"] == NOME and x["brutos"] == 1 for x in lista)


def test_abrir_projeto_e_as_abas_dele(servidor):
    base, p = servidor["base"], _p()
    st, d = _json(base, f"/api/projeto?p={p}")
    assert st == 200, d
    st, dados = _json(base, f"/api/dados?p={p}")
    assert st == 200, dados
    falhas = []
    for caminho in (f"/api/historico?p={p}", f"/api/storyboard?p={p}", f"/api/sugestoes?p={p}",
                    f"/api/alertas?p={p}", f"/api/previsao?p={p}", f"/api/copy?p={p}", f"/api/ia/conversa?p={p}",
                    f"/api/fala_final?p={p}&v=V1", f"/api/opiniao?p={p}&v=V1", f"/api/identidade?p={p}&v=V1"):
        st, tipo, corpo = _pedir(base, caminho)
        if st >= 500 or st == 404:
            falhas.append(f"{caminho}: {st} {corpo[:200]!r}")
    assert not falhas, "\n".join(falhas)
    # o bruto toca no player (com Range, como o Safari pede)
    rel = urllib.parse.quote("bruto/IMG_0001.mp4")
    req = urllib.request.Request(f"{base}/arquivo?p={p}&f={rel}", headers={"Range": "bytes=0-99"})
    with urllib.request.urlopen(req, timeout=30) as r:
        assert r.status == 206 and len(r.read()) == 100
    st, tipo, corpo = _pedir(base, f"/api/tira?p={p}&f={rel}&n=4")
    assert st == 200 and (corpo[:2] == b"\xff\xd8" or corpo[:4] == b"\x89PNG"), (st, tipo)


def test_projeto_inexistente_responde_frase_clara(servidor):
    for caminho in ("/api/projeto?p=nao-existe", "/api/dados?p=nao-existe", "/api/storyboard?p=nao-existe"):
        st, d = _json(servidor["base"], caminho)
        assert 400 <= st < 500 and d.get("erro"), (caminho, st, d)


def test_salvar_campo_grava_pelo_caminho_seguro(servidor):
    base = servidor["base"]
    st, d = _json(base, f"/api/dados?p={_p()}")
    assert st == 200
    st, r = _json(base, "/api/dados", {"p": NOME, "dados": {"titulo": "Teste sintético renomeado"}})
    assert st == 200, r
    salvo = yaml.safe_load((servidor["pasta"] / "projeto.yaml").read_text(encoding="utf-8"))
    assert salvo["titulo"] == "Teste sintético renomeado"


def test_novo_video_pelo_painel_cria_projeto_na_pasta_certa(servidor):
    st, r = _json(servidor["base"], "/api/novo", {"nome": "Teste painel novo"})
    assert st == 200, r
    criados = [y.parent.name for y in servidor["projetos"].glob("*/projeto.yaml")]
    assert any(n.endswith("_teste-painel-novo") for n in criados), criados


def test_nova_edicao_e_soltar_o_bruto(servidor):
    """O caminho do Renato: "Novo vídeo" com o tema, soltar o bruto (envio em partes) e ver o vídeo no projeto."""
    base = servidor["base"]
    st, r = _json(base, "/api/nova_edicao", {"tipo": "video", "titulo": "Teste soltar bruto"})
    assert st == 200, r
    nome = r["nome"]
    video = (servidor["pasta"] / "bruto" / "IMG_0001.mp4").read_bytes()
    req = urllib.request.Request(f"{base}/api/upload?p={urllib.parse.quote(nome)}&nome=IMG_0002.mp4", data=video,
                                 method="POST", headers={"Content-Type": "application/octet-stream"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        assert resp.status == 200 and json.loads(resp.read())["arquivo"] == "bruto/IMG_0002.mp4"
    assert (servidor["projetos"] / nome / "bruto" / "IMG_0002.mp4").read_bytes() == video
    assert not list((servidor["projetos"] / nome / "bruto").glob(".*parcial"))
    st, lista = _json(base, "/api/projetos")
    assert any(x["nome"] == nome and x["brutos"] == 1 for x in lista)
    st, r = _json(base, "/api/nova_edicao", {"tipo": "video", "titulo": "   "})
    assert st == 400 and r.get("erro")                      # sem tema: frase clara, nada criado
    # arquivo que não é vídeo nem foto é recusado com frase clara
    req = urllib.request.Request(f"{base}/api/upload?p={urllib.parse.quote(nome)}&nome=nota.txt", data=b"x",
                                 method="POST")
    try:
        urllib.request.urlopen(req, timeout=30)
        raise AssertionError("aceitou .txt como bruto")
    except urllib.error.HTTPError as e:
        assert e.code == 400 and json.loads(e.read())["erro"]


def test_aprovar_storyboard_que_nao_existe_nao_marca_aprovado(servidor):
    """Percurso pela linha de comando: o storyboard não saiu (fonte faltando), "aprovado" mesmo assim gravava o
    storyboard como aprovado e mandava exportar a final; o painel mostrava "Storyboard aprovado" sem vídeo final."""
    st, r = _json(servidor["base"], "/api/storyboard", {"p": NOME, "resposta": "aprovado"})
    assert st == 400 and "storyboard" in r["erro"], r
    assert not (servidor["pasta"] / "trabalho" / "storyboard_aprovado.json").exists()
    st, d = _json(servidor["base"], f"/api/projeto?p={_p()}")
    assert st == 200 and not d["storyboard_aprovado"] and not d.get("job")


def test_criar_projeto_pela_sugestao_da_ia(servidor):
    """Botão "Criar projeto" de uma sugestão em Ideias e IA (ia.js): também caía no UnboundLocalError (erro 500)."""
    st, r = _json(servidor["base"], "/api/ia/criar_projeto",
                  {"sugestao": {"ideia_projeto": {"titulo": "Ideia sintética da IA"}}})
    assert st == 200, r
    assert r["nome"].endswith("_ideia-sintetica-da-ia")
    assert (servidor["projetos"] / r["nome"] / "projeto.yaml").is_file()


def _esperar_fim(base: str, jid: str, segundos: float = 120) -> dict:
    fim = time.time() + segundos
    while True:
        st, j = _json(base, f"/api/job?id={jid}")
        assert st == 200, j
        if j.get("estado") != "rodando" or time.time() > fim:
            return j
        time.sleep(0.5)


def test_tarefa_em_segundo_plano_termina_e_o_parar_encerra(servidor):
    """Botão de ação dispara uma tarefa que o painel acompanha; a edição automática parada no meio não deixa nada
    rodando e libera o projeto para a próxima."""
    base = servidor["base"]
    st, r = _json(base, "/api/acao", {"p": NOME, "acao": "revisar"})
    assert st == 200 and r.get("job"), r
    j = _esperar_fim(base, r["job"])
    assert j["estado"] in ("ok", "erro") and j["log"], j
    st, r = _json(base, "/api/acao", {"p": NOME, "acao": "auto"})
    assert st == 200 and r.get("job"), r
    st, dupla = _json(base, "/api/acao", {"p": NOME, "acao": "previa"})
    assert st == 400 and "tarefa" in dupla["erro"]            # uma tarefa por projeto: a segunda espera
    st, j = _json(base, "/api/job/parar", {"id": r["job"]})
    assert st == 200 and j["estado"] == "parado", j
    proc = painel.JOBS[r["job"]]["proc"]
    assert proc.poll() is not None                            # o processo da edição acabou de verdade
    assert "parada por você" in _json(base, f"/api/job?id={r['job']}")[1]["log"]
    st, r2 = _json(base, "/api/acao", {"p": NOME, "acao": "revisar"})
    assert st == 200 and r2.get("job"), r2                     # projeto livre de novo
    _esperar_fim(base, r2["job"])
