"""A tela mostra o que o app ainda está aprendendo pelas edições à mão (06/12/2026): o que foi visto em 1 vídeo vem
no campo `aprendendo` da rota /api/padroes ("Aprendendo: ... (falta mais 1 vídeo)"), embaixo dos padrões."""
import json

from divine_studio import aprende_edicoes, painel


def _observacoes(tmp_path, monkeypatch, conteudo):
    arq = tmp_path / ".edicoes_observadas.json"
    arq.write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(aprende_edicoes, "_arq", lambda: arq)
    monkeypatch.setattr(aprende_edicoes, "_vira_padrao_em", lambda: 2)


def test_uma_mudanca_em_1_video_aparece_como_aprendendo(tmp_path, monkeypatch):
    _observacoes(tmp_path, monkeypatch, {"projetos": {"2026-12-06_pele": {"mudancas": [
        {"chave": "campo:zoom", "texto": "Zoom mais suave", "tipo": "campo", "campo": "zoom", "valor": 1.1}]}}})
    assert painel._aprendendo_tela() == [{"texto": "Zoom mais suave", "falta": 1}]


def test_o_que_ja_virou_padrao_nao_aparece(tmp_path, monkeypatch):
    mud = {"chave": "fontes", "texto": "Fontes P1", "tipo": "fontes", "valor": "P1"}
    _observacoes(tmp_path, monkeypatch, {
        "projetos": {"a": {"mudancas": [mud]}, "b": {"mudancas": [mud]}},
        "promovidos": {"fontes": {"padrao": "Fontes padrão da versão 1: P1", "projetos": ["a", "b"]}}})
    assert painel._aprendendo_tela() == []


def test_erro_nunca_derruba_a_rota(monkeypatch):
    def quebra():
        raise RuntimeError("arquivo estragado")
    monkeypatch.setattr(aprende_edicoes, "observadas", quebra)
    assert painel._aprendendo_tela() == []
