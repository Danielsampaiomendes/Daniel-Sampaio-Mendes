"""Os testes nunca leem nem gravam o que o app aprendeu de verdade (projetos/.padroes_aprendidos.json, só no Mac):
um efeito que o Renato já tirou duas vezes mudaria o resultado de testes de ritmo, e um teste poderia gravar padrão
falso na pasta dele. Teste que aponta `aprendizado.PROJETOS` para uma pasta própria continua usando a dele."""
from pathlib import Path

import pytest

from divine_studio import aprendizado, pedidos

_REAL = Path(aprendizado.PROJETOS)
_ORIGINAL = pedidos._arq_padroes


@pytest.fixture(autouse=True)
def _padroes_isolados(tmp_path_factory, monkeypatch):
    isolado = tmp_path_factory.mktemp("padroes") / ".padroes_aprendidos.json"

    def arq():
        p = _ORIGINAL()
        return isolado if p.parent == _REAL else p
    monkeypatch.setattr(pedidos, "_arq_padroes", arq)
