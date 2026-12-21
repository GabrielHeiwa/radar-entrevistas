"""Abertura do currículo pelo cargo e currículo em inglês para vaga em inglês."""
import pytest

from app import config, curriculo

PT = """# Base
## Dados pessoais
- Nome: Fulana de Tal
- E-mail / telefone para currículo: fulana@example.com
- Cargos buscados: Desenvolvedora Full-Stack ou Analista de Sistemas
- Idiomas: Português (nativo)
## Resumo / posicionamento
- Desenvolvedora Full Stack com 5 anos de experiência.
- Stack principal: Node.js e React.
- Experiência recente como Analista de Sistemas de ERP.
## Experiências profissionais
### Dev Pleno — Acme (jan/2020 – atual) · remoto
- Desenvolvi APIs REST em Node.js.
- Stack: Node.js, React
### Estagiária — Beta (jan/2015 – dez/2015)
- Configurei redes.
## Formação
- Técnica em Informática — IFSC
## Habilidades
- Linguagens: TypeScript, Python
"""
EN = """# Base em inglês (versão {})
## Dados pessoais
- Cargos buscados: Full Stack Developer ou Systems Analyst
- Idiomas: Portuguese (native)
## Resumo / posicionamento
- Full Stack Developer with 5 years of experience.
- Recent experience as a Systems Analyst.
## Experiências profissionais
### Mid-level Developer — Acme (Jan 2020 – Present) · remote
- Developed REST APIs in Node.js.
- Stack: Node.js, React
### Intern — Beta (Jan 2015 – Dec 2015)
- Configured office equipment.
## Formação
- Technical course — IFSC
## Habilidades
- Languages: TypeScript, Python
"""
VAGA_EN = {"titulo": "Node Developer", "empresa": "X", "titulo_cv": "Desenvolvedora Full-Stack",
           "descricao": "You will work with the team and build APIs.\nRequirements:\n- Experience with Node.js and React\n- Fluent English"}


@pytest.fixture
def perfil(tmp_path, monkeypatch):
    arq = tmp_path / "experiencias.md"
    arq.write_text(PT, encoding="utf-8")
    monkeypatch.setattr(config, "PERFIL", arq)
    monkeypatch.setattr(curriculo, "gerar_pdf", lambda html, destino: False)
    return arq


def _resumo(cv):
    return [x for x in cv.split("## Resumo profissional")[1].split("##")[0].splitlines() if x.startswith("- ")]


def test_resumo_abre_com_o_cargo_do_topo(perfil):
    vaga = {"titulo": "Analista", "empresa": "X", "descricao": "Requisitos:\n- ERP para a empresa", "titulo_cv": "Analista de Sistemas"}
    linhas = _resumo(curriculo.gerar(vaga, usar_ia=False)["markdown"])
    assert "Analista de Sistemas" in linhas[0] and "Desenvolvedora Full Stack" in linhas[1] and len(linhas) == 3
    vaga["titulo_cv"] = "Desenvolvedora Full-Stack"
    assert "Desenvolvedora Full Stack" in _resumo(curriculo.gerar(vaga, usar_ia=False)["markdown"])[0]


def test_vaga_em_ingles_gera_curriculo_em_ingles(perfil):
    perfil.with_name("experiencias.en.md").write_text(EN.format(curriculo.assinatura(perfil)), encoding="utf-8")
    r = curriculo.gerar(VAGA_EN, usar_ia=False)
    cv = r["markdown"]
    assert r["idioma"] == "en" and r["aviso"] is None
    assert cv.startswith("# Fulana de Tal") and "fulana@example.com" in cv  # contato vem do perfil em português
    assert "**Full Stack Developer**" in cv
    for trecho in ("## Professional Summary", "## Skills", "## Professional Experience", "Technologies: ", "### Earlier Experience",
                   "## Education", "## Languages"):
        assert trecho in cv
    for portugues in ("Resumo", "Experiência", "Tecnologias", "Desenvolv", "Formação", "Idiomas"):
        assert portugues not in cv
    assert '<html lang="en">' in curriculo.html_curriculo(cv)
    r = curriculo.gerar({**VAGA_EN, "titulo_cv": "Analista de Sistemas"}, usar_ia=False)
    assert "**Systems Analyst**" in r["markdown"]


def test_avisa_quando_a_traducao_ficou_para_tras_ou_falta(perfil):
    r = curriculo.gerar(VAGA_EN, usar_ia=False)
    assert "falta a versão em inglês" in r["aviso"] and "## Resumo profissional" in r["markdown"] and r["idioma"] == "pt"
    perfil.with_name("experiencias.en.md").write_text(EN.format("antiga"), encoding="utf-8")
    assert "mudou depois da tradução" in curriculo.gerar(VAGA_EN, usar_ia=False)["aviso"]
