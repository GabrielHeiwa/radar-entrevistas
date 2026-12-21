"""Filtros da tela: distância até a cidade da vaga e tecnologias citadas.

As distâncias partem da localização de teste (Florianópolis, SC), guardada pelo tests/conftest.py.
"""
from __future__ import annotations

import pytest

from app import distancia, tecnologias


@pytest.mark.parametrize("local, esperado", [
    ("Itajaí, SC", 77),
    ("Itajai, SC (presencial)", 77),
    ("Blumenau, SC (Híbrido)", 92),
    ("Florianópolis e Região", 0),
    ("Grande Florianópolis", 0),
    ("Lages, Santa Catarina, Brasil", 177),
    ("Joinville - SC", 147),
    ("Guarulhos, SP", 503),
    ("São José", 9),
])
def test_km_ate_a_cidade(local, esperado):
    assert distancia.nome_casa() == "Florianópolis, SC"
    assert distancia.km(local) == esperado


@pytest.mark.parametrize("local", ["Brasil", "Brasil (Remoto)", "Santa Catarina, Brasil (Remoto)", "São Paulo, Brasil", "", None,
                                   "Cidade Que Não Existe, SC"])
def test_sem_cidade_nao_inventa_distancia(local):
    assert distancia.km(local) is None


def test_nome_repetido_sem_estado_prefere_o_estado_de_casa():
    # Há Palmeira em SC e no PR; sem estado no texto, fica com a do estado de casa.
    assert distancia.cidade("Palmeira", uf_preferida="SC")[1] == "SC"
    assert distancia.cidade("Palmeira", uf_preferida="PR")[1] == "PR"
    assert distancia.cidade("Palmeira") is None  # sem estado preferido, o nome é ambíguo
    assert distancia.cidade("Palmeira, PR")[1] == "PR"


def test_tecnologias_so_de_tecnologia():
    achadas = tecnologias.encontrar("Analista de Sistemas", "Suporte ao TOTVS Protheus em AdvPL, SQL Server, inglês e Scrum.")
    assert {"TOTVS Protheus", "AdvPL", "SQL Server"} <= set(achadas)
    assert "Inglês" not in achadas and "Metodologias ágeis" not in achadas


def test_tecnologias_react_native_nao_conta_react_web():
    assert tecnologias.encontrar("Dev Mobile", "Apps em React Native e TypeScript") == ["TypeScript", "React Native"]


def test_ia_so_em_maiusculas():
    assert "IA / LLM" in tecnologias.encontrar("Dev", "Produtos com IA generativa")
    assert "IA / LLM" not in tecnologias.encontrar("Dev", "a pessoa ia ao escritório")


def test_aviso_de_rh_sobre_ia_nao_conta():
    texto = "Vaga de Java. We may use artificial intelligence (AI) tools to support parts of the hiring process."
    assert tecnologias.encontrar("Dev", texto) == ["Java"]


def test_texto_vazio():
    assert tecnologias.encontrar(None, "") == []
