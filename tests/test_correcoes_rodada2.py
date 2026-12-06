"""Correções de lógica da rodada 2 (06/12/2026): revisor de leitura x legenda da fala, zona morta do Reels num
lugar só (config/identidade.yaml), padrões aprendidos por cima da edição automática e transcrição de teste."""
import argparse
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest
import yaml

from divine_studio import aprendizado, cli, compliance, legendas, pedidos, rodizio, transcricao
from divine_studio.compositor import Camada
from divine_studio.config import load

FALA = "Você sabia que a pele muda com o tempo. O cuidado certo começa na avaliação. Cada pele tem o seu ritmo."


def _pal(frase: str, passo: float = 0.16, inicio: float = 0.2) -> list:
    return [{"texto": w, "inicio": round(inicio + i * passo, 3), "fim": round(inicio + i * passo + passo * 0.8, 3)}
            for i, w in enumerate(frase.split())]


# ---------------------------------------------------------------- 1. leitura: legenda da fala não é texto de tela

def _nota_leitura(camadas: list) -> tuple:
    plano = SimpleNamespace(camadas=camadas, duracao_total=30.0, inicio_fechamento=28.0, eventos_sfx=[])
    r = compliance.nota_viral({"template": "divine", "cta_antecipado": True}, plano, [], True)
    return r["notas"]["leitura"], [d for d in r["dicas"] if "leitura" in d]


def test_legenda_palavra_a_palavra_nao_vira_alerta_de_leitura_e_titulo_curto_continua():
    from PIL import Image
    cam, _ = legendas.camadas({"legendas": {"palavra_a_palavra": True}}, _pal(FALA), 1080, 1920, 28.0)
    assert len(cam) > 10 and all(c.nome.startswith("legenda") for c in cam)
    assert any(c.t1 - c.t0 < 0.3 for c in cam)                 # cada palavra acesa fica uma fração de segundo
    nota, dicas = _nota_leitura(cam)
    assert nota == 10 and not dicas                             # a fala na tela não conta como texto de leitura
    # o revisor continua pegando o texto de tela de verdade (título que some antes de dar para ler)
    titulo = Camada(Image.new("RGBA", (10, 10)), 0, 0, 3.0, 3.6, nome="msg0_titulo",
                    texto="Cada pele tem o seu ritmo e o seu tempo")
    nota, dicas = _nota_leitura(cam + [titulo])
    assert nota == 8 and dicas == ["1 texto(s) com pouco tempo de leitura"]


# ---------------------------------------------------------------- 2. zona morta do Reels em config/identidade.yaml

def test_identidade_tem_a_zona_morta_do_reels_coerente_com_o_que_ja_vale():
    z = load("identidade")["reels"]["zona_morta"]
    assert set(z) >= {"topo", "base", "direita"}
    stories = load("identidade")["stories"]["zona_morta"]
    seg = load("marca")["area_segura"]
    assert z["topo"] >= stories["topo"] and z["base"] >= stories["base"] and z["direita"] == seg["direita"]


def test_legenda_le_a_zona_morta_do_reels_e_a_tela_fica_igual(monkeypatch):
    assert legendas.faixa_segura(1080, 1920) == (60, 250, 940, 1540)   # mesmo resultado de antes da correção
    original = legendas.load

    def load_com(nome):
        d = original(nome)
        if nome == "identidade":
            d = {**d, "reels": {**(d.get("reels") or {}), "zona_morta": {"topo": 300, "base": 420, "direita": 200}}}
        return d

    monkeypatch.setattr(legendas, "load", load_com)
    assert legendas.faixa_segura(1080, 1920) == (60, 300, 880, 1500)   # topo, base e botões da direita vêm dali


# ---------------------------------------------------------------- 3. padrões aprendidos x edição automática

def test_padrao_aprendido_vale_mais_que_o_valor_da_edicao_automatica(monkeypatch):
    monkeypatch.setattr(pedidos, "padroes", lambda: {"campos": {"audio.trilha": False, "ritmo": "calmo",
                                                               "legendas.tamanho": 64}})
    novo = {"audio": {"original": True, "trilha": True}, "legendas": True, "ritmo": "viral"}   # como auto.montar
    feitos = pedidos.aplicar_padroes(novo)
    assert len(feitos) == 3 and novo["audio"] == {"original": True, "trilha": False}
    assert novo["ritmo"] == "calmo" and novo["legendas"] == {"ativo": True, "tamanho": 64}
    sem = {"legendas": False, "audio": {"trilha": False}, "ritmo": "calmo"}
    assert pedidos.aplicar_padroes(sem) == [] and sem["legendas"] is False      # não religa o que está desligado
    assert "não define" not in pedidos.aplicar_padroes.__doc__                   # a explicação bate com o código


# ---------------------------------------------------------------- 4. DIVINE_TRANSCRICAO_TESTE liga o transcritor

def test_motor_de_teste_so_quando_a_variavel_aponta_para_um_arquivo(tmp_path, monkeypatch):
    monkeypatch.delenv("DIVINE_TRANSCRICAO_TESTE", raising=False)
    sem = transcricao.motor_disponivel()
    assert sem != "teste"
    monkeypatch.setenv("DIVINE_TRANSCRICAO_TESTE", str(tmp_path / "nao_existe.json"))
    assert transcricao.motor_disponivel() == sem                 # variável sem arquivo: nada muda
    fala = tmp_path / "fala.json"
    fala.write_text(json.dumps(_pal(FALA), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("DIVINE_TRANSCRICAO_TESTE", str(fala))
    assert transcricao.motor_disponivel() == "teste"
    assert transcricao.motor_disponivel("assemblyai") == "assemblyai"   # motor pedido no config continua valendo


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="precisa do FFmpeg")
def test_edicao_automatica_usa_a_fala_de_teste_sem_cache_de_transcricao(tmp_path, monkeypatch):
    fala = tmp_path / "fala.json"
    fala.write_text(json.dumps(_pal(FALA), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("DIVINE_TRANSCRICAO_TESTE", str(fala))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(aprendizado, "PROJETOS", tmp_path)
    monkeypatch.setattr(rodizio, "_PREFS", {})
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    pasta = tmp_path / "2026-12-06_fala-teste"
    (pasta / "bruto").mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=160x284:r=30:d=6", "-f", "lavfi",
                    "-i", "anoisesrc=d=6:a=0.3", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                    str(pasta / "bruto" / "a.mp4")], check=True)
    (pasta / "projeto.yaml").write_text(yaml.safe_dump({"titulo": "Pele com viço", "template": "divine"},
                                                       allow_unicode=True), encoding="utf-8")
    assert not (pasta / "trabalho" / "transcricoes").exists()   # sem o .json marcador de antes
    cli.cmd_auto(argparse.Namespace(projeto=str(pasta), template=None, previa=False))
    d = yaml.safe_load((pasta / "projeto.yaml").read_text(encoding="utf-8"))
    assert d["tem_fala"] is True and d["corte_limpo"] is True and d["legendas"]
