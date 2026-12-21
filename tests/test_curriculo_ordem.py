"""Os trabalhos saem pela data de início, do mais recente para o mais antigo."""
import pytest

from app import config, curriculo

PERFIL = """# Base
## Dados pessoais
- Nome: Fulana de Tal
- Cargos buscados: Desenvolvedora Full-Stack
## Resumo / posicionamento
- Desenvolvedora Full Stack.
## Experiências profissionais
### Estagiária — Gama (nov/2010 – abr/2011)
- Configurei redes.
### Freelancer — Alfa (ago/2024 – atual) · em paralelo
- Desenvolvi APIs em Node.js.
### Instrutora — Delta (mai/2011 – fev/2012)
- Dei aulas de violão.
### Analista — Beta (jun/2025 – ago/2025)
- Levantei requisitos.
### Dev Pleno — Zeta (jan/2022 – abr/2026)
- Desenvolvi telas em React.
## Formação
- Técnica em Informática — IFSC, 2005–2008
- Bacharelado em Sistemas — IFSC, mar/2008 – conclusão prevista em 2012
"""


@pytest.fixture(autouse=True)
def perfil(tmp_path, monkeypatch):
    arq = tmp_path / "experiencias.md"
    arq.write_text(PERFIL, encoding="utf-8")
    monkeypatch.setattr(config, "PERFIL", arq)
    monkeypatch.setattr(curriculo, "gerar_pdf", lambda html, destino: False)


def _cv(descricao):
    vaga = {"titulo": "Dev", "empresa": "X", "descricao": descricao}
    return curriculo.gerar(vaga, usar_ia=False)["markdown"]


def _em_ordem(cv, *trechos):
    posicoes = [cv.index(t) for t in trechos]
    return posicoes == sorted(posicoes)


@pytest.mark.parametrize("periodo, inicio", [
    ("ago/2024 – atual", (2024, 8)), ("Feb 2023 – Present", (2023, 2)), ("março de 2022 – 2023", (2022, 3)),
    ("05/2021 – 02/2022", (2021, 5)), ("2017–2020", (2017, 0)), ("December 2019 – Jan 2020", (2019, 12)), ("a combinar", (0, 0)),
])
def test_le_a_data_de_inicio(periodo, inicio):
    assert curriculo._inicio(periodo) == inicio


def test_trabalhos_e_formacao_do_mais_recente_para_o_mais_antigo():
    cv = _cv("Requisitos:\n- Node.js\n- React")
    assert _em_ordem(cv, "— Beta", "— Alfa", "— Zeta", "### Experiências anteriores", "— Delta", "— Gama")
    assert _em_ordem(cv, "Bacharelado", "Técnica em Informática")


def test_cargo_antigo_em_detalhe_nao_passa_na_frente_de_um_mais_novo():
    cv = _cv("Requisitos:\n- Redes LAN e WAN\n- Configurar redes de computadores\n- Infraestrutura de redes e monitoramento")
    assert "### Estagiária — Gama" in cv  # a vaga pede redes: o estágio abre em detalhe
    assert _em_ordem(cv, "— Beta", "— Alfa", "— Zeta", "— Delta", "— Gama")
