"""Localização de teste explícita: nenhum teste depende de uma cidade fixa no código nem do arquivo de quem usa."""
import pytest

from app import distancia

# Ponto inventado no centro de Florianópolis, SC. O app guarda só o município mais próximo.
LOCAL_DE_TESTE = (-27.6, -48.55)


@pytest.fixture(autouse=True)
def localizacao_de_teste(tmp_path, monkeypatch):
    """Cada teste começa com a localização de teste guardada num arquivo temporário."""
    monkeypatch.setattr(distancia, "ARQ_LOCAL", tmp_path / "localizacao.json")
    distancia.limpar_cache()
    distancia.salvar_localizacao(*LOCAL_DE_TESTE)
    yield
    distancia.limpar_cache()


@pytest.fixture
def sem_localizacao():
    """Como na primeira abertura, ou depois que a pessoa negou: nada guardado."""
    distancia.ARQ_LOCAL.unlink(missing_ok=True)
    distancia.limpar_cache()
