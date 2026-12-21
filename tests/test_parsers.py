"""Testes dos leitores de página com páginas de exemplo inventadas em tests/fixtures (sem rede)."""
from pathlib import Path

from app import busca_web, curriculo, linkedin, termos

FIX = Path(__file__).parent / "fixtures"


def ler(nome: str) -> str:
    return (FIX / nome).read_text(encoding="utf-8")


def test_busca_de_vagas():
    vagas = linkedin.parse_busca(ler("busca.html"))
    assert len(vagas) >= 5
    v = vagas[0]
    assert v["linkedin_id"].isdigit()
    assert v["titulo"] and v["empresa"]
    assert v["url"].startswith("https://")


def test_detalhe_da_vaga():
    v = linkedin.parse_vaga(ler("vaga.html"), "1000000001")
    assert v["titulo"]
    assert v["empresa"]
    assert len(v["descricao"]) > 200
    assert "\n" in v["descricao"]


def test_pagina_da_empresa():
    e = linkedin.parse_empresa(ler("empresa.html"), "acme-exemplo")
    assert e["nome"]
    assert e["sobre"]
    assert len(e["posts"]) >= 3
    assert e["posts"][0]["texto"]
    assert e["funcionarios"], "deveria achar ao menos uma pessoa na página pública"
    assert "Link externo" not in (e.get("website") or "")


def test_noticias():
    r = busca_web.parse_noticias(ler("noticias.xml"))
    assert len(r) >= 5
    assert all(x["url"].startswith("https://") and x["titulo"] and x["site"] for x in r)
    assert all(not x["titulo"].endswith(" - " + x["site"]) for x in r)
    datas = [x["data"] for x in r]
    assert datas == sorted(datas, reverse=True)


def test_links_prontos():
    links = busca_web.links_pessoas("Acme & Cia", "acme", "Dev Node")
    assert links[0]["url"] == "https://www.linkedin.com/company/acme/people/"
    assert all("Acme" in l["url"] or "acme" in l["url"] for l in links)
    assert all(l["url"].startswith("https://") for l in busca_web.links_avaliacoes("Acme"))


def test_id_da_vaga():
    assert linkedin.id_da_vaga("https://www.linkedin.com/jobs/view/dev-node-at-acme-1000000001?x=1") == "1000000001"
    assert linkedin.id_da_vaga("https://www.linkedin.com/jobs/search/?currentJobId=1000000002") == "1000000002"
    assert linkedin.id_da_vaga("1000000003") == "1000000003"


def test_termos():
    achados = termos.encontrar("Buscamos dev com Node.js, React Native e PostgreSQL. Diferencial: Kubernetes")
    assert achados["Node.js"] == "Node.js"
    assert "React Native" in achados and "React" not in achados
    assert "PostgreSQL" in achados and "Kubernetes" in achados


PERFIL_TESTE = """# Base
## Dados pessoais
- Nome: Fulana de Tal (apelido)
- Localização: Florianópolis, SC
- E-mail / telefone para currículo: **[?]**
## Resumo / posicionamento
- Dev com 5 anos de Node.js e React.
- Gosto de café.
## Experiências profissionais
### Dev Pleno — Acme (jan/2020 – dez/2024) · remoto
- Contexto: interno, não vai para o currículo.
- Projetos:
  - **Portal X**
    - Construí APIs REST em Node.js usadas por 2 mil clientes.
    - Stack: Node.js, PostgreSQL, Docker
    - **[?]** volume de dados
  - **App Y**
    - App em React Native.
## Formação
- Técnica em Informática — IFSC
## Habilidades
- Linguagens: TypeScript, Python
"""


def test_curriculo_local_nao_inventa(tmp_path):
    arq = tmp_path / "experiencias.md"
    arq.write_text(PERFIL_TESTE, encoding="utf-8")
    perfil = curriculo.carregar_perfil(arq)
    vaga = {"titulo": "Dev Node", "empresa": "Beta",
            "descricao": "Requisitos:\n- Node.js\n- PostgreSQL\n- Kubernetes\nDiferenciais:\n- Docker"}
    a = curriculo.analisar(vaga, perfil)
    assert {x["termo"] for x in a["faltam"]} == {"Kubernetes"}
    assert a["termos"]["Docker"]["tipo"] == "diferencial"
    cv = curriculo.curriculo_local(vaga, perfil, a)
    assert cv.startswith("# Fulana de Tal")
    assert "Kubernetes" not in cv          # lacuna não entra no currículo
    assert "[?]" not in cv and "Contexto" not in cv
    assert cv.index("Portal X") < cv.index("App Y")  # projeto mais aderente primeiro
    md_analise = curriculo.analise_markdown(vaga, a)
    assert "Kubernetes" in md_analise and "Lacunas" in md_analise


def test_curriculo_com_projetos_e_testes(tmp_path):
    arq = tmp_path / "experiencias.md"
    arq.write_text(PERFIL_TESTE + """## Projetos (pessoais, freelas)
- **Site Z** (desde jan/2025)
  - Desenvolvi em Next.js a página inicial.
  - Cuidei dos testes de unidade.
  - Melhorei o carregamento.
  - Criei o formulário de contato.
  - Stack: Next.js, Tailwind CSS
  - **[?]** visitas por mês
- Os demais projetos ficam de fora.
""", encoding="utf-8")
    perfil = curriculo.carregar_perfil(arq)
    vaga = {"titulo": "Dev Next.js", "empresa": "Beta",
            "descricao": "Requisitos:\n- Next.js\n- Testes E2E\n- Jest"}
    a = curriculo.analisar(vaga, perfil)
    assert {x["termo"] for x in a["faltam"]} == {"Jest"}  # ter testes não comprova Jest
    assert all(x["evidencia"].startswith("Projeto Site Z") for x in a["tenho"])
    cv = curriculo.curriculo_local(vaga, perfil, a)
    assert "## Projetos" in cv and "- **Site Z (desde jan/2025)**" in cv
    assert "Tecnologias: Next.js, Tailwind CSS" in cv  # a linha de tecnologias nunca é cortada
    assert "ficam de fora" not in cv and "visitas" not in cv


PERFIL_LONGO = """# Base
## Dados pessoais
- Nome: Fulana de Tal
- Cargos buscados: Desenvolvedora Full-Stack ou Analista de Sistemas
## Resumo / posicionamento
- Dev com 5 anos de experiência.
## Experiências profissionais
### Analista de Sistemas — Gama (jan/2025 – atual)
- Levantamento de requisitos para módulos de ERP.
- Escrevi histórias de usuário com as áreas de negócio.
- Nota: saí por causa do horário.
### Dev Pleno — Acme (jan/2022 – dez/2024) · remoto
- Projetos:
  - **App Mobile**
    - Aplicativo para 10 mil pessoas.
    - Desenvolvi as telas em React Native.
    - Nota, como foi o desafio: feito em dupla.
    - Stack: React Native, Node.js
  - **Portal do ERP**
    - Portal de compras ligado ao ERP.
    - Desenvolvi a integração com o TOTVS Protheus.
    - Stack: Node.js, TOTVS Protheus
### Estagiária de Redes — Beta (jan/2015 – dez/2015)
- Configurei redes LAN e WAN.
## Habilidades
- Linguagens: TypeScript, Python
- Redes: LAN/WAN
"""


def _cv(tmp_path, titulo, descricao, perfil_md=PERFIL_LONGO):
    arq = tmp_path / "experiencias.md"
    arq.write_text(perfil_md, encoding="utf-8")
    perfil = curriculo.carregar_perfil(arq)
    vaga = {"titulo": titulo, "empresa": "X", "descricao": descricao}
    a = curriculo.analisar(vaga, perfil)
    return (*curriculo.montar(vaga, perfil, a), vaga, a)


def test_curriculo_muda_com_a_vaga(tmp_path):
    mobile, *_ = _cv(tmp_path, "Desenvolvedora Mobile", "Requisitos:\n- React Native\n- Node.js")
    erp, *_ = _cv(tmp_path, "Analista de Sistemas", "Requisitos:\n- ERP TOTVS Protheus\n- Levantamento de requisitos")
    assert "**Desenvolvedora Full-Stack**" in mobile and "**Analista de Sistemas**" in erp
    assert mobile.index("App Mobile") < mobile.index("Portal do ERP")
    assert erp.index("Portal do ERP") < erp.index("App Mobile")
    for cv in (mobile, erp):
        assert "Nota" not in cv and "horário" not in cv and "dupla" not in cv  # notas de entrevista
        assert all(e in cv for e in ["Gama", "Acme", "Beta"])  # nenhum cargo some da cronologia
        assert "### Experiências anteriores" in cv and "Configurei redes" not in cv


def test_cargo_antigo_volta_quando_a_vaga_pede(tmp_path):
    cv, montagem, *_ = _cv(tmp_path, "Analista de Redes", "Configurar redes LAN e WAN, redes de filiais e monitoramento de redes 24h.")
    assert "Configurei redes LAN e WAN" in cv and not montagem["resumidos"]


def test_curriculo_respeita_o_limite(tmp_path):
    itens = "".join(f"- Desenvolvi a rotina {i} em Node.js com PostgreSQL para o cliente {i}, do início ao fim da entrega.\n" for i in range(5))
    cargos = "".join(f"### Dev — Empresa {n} (jan/2024 – atual)\n{itens.replace('rotina', f'rotina {n}-')}" for n in range(30))
    perfil_md = "# Base\n## Dados pessoais\n- Nome: Fulana\n## Experiências profissionais\n" + cargos
    _, montagem, vaga, a = _cv(tmp_path, "Dev", "Requisitos:\n- Node.js\n- PostgreSQL", perfil_md)
    entrou, total = map(int, montagem["itens"])
    assert total == 150 and 30 <= entrou < 40  # todo cargo aparece; o resto só entra se couber
    assert f"Entraram {entrou} dos {total} itens" in curriculo.analise_markdown(vaga, a, montagem)


def test_teste_de_integracao_nao_conta_como_integracoes():
    assert "Integrações" not in termos.encontrar("testes de unidade e de integração com Vitest")
    assert "Integrações" in termos.encontrar("integração com ERP")


def test_termos_de_teste():
    for texto in ["testes de unidade", "teste unitário", "testes de ponta a ponta", "Testes E2E", "unit tests"]:
        assert "Testes automatizados" in termos.encontrar(texto), texto


def test_cartao_de_pessoa_logado():
    from app import navegador

    linhas = ["Fulana de Tal", " ", "Conexão de 2º grau", "· 2º", "Talent Acquisition Manager - Empresa X",
              "Beltrano é uma conexão em comum", "Conectar"]
    links = [{"href": "https://www.linkedin.com/in/fulana-de-tal?miniProfileUrn=abc", "texto": ""},
             {"href": "https://www.linkedin.com/in/fulana-de-tal?miniProfileUrn=abc", "texto": "Fulana de Tal"}]
    p = navegador.parse_cartao(linhas, links)
    assert p == {"nome": "Fulana de Tal", "cargo": "Talent Acquisition Manager - Empresa X",
                 "perfil": "https://www.linkedin.com/in/fulana-de-tal", "grau": 2}
    assert navegador.parse_cartao(["Membro do LinkedIn", "Dev"], [{"href": "https://www.linkedin.com/in/x", "texto": "Membro do LinkedIn"}]) is None


def test_grupos_de_pessoas():
    from app import navegador

    assert navegador.palavra_da_area("Desenvolvedor/Desenvolvedora NodeJS") == "Node.js"
    grupos = dict(navegador.grupos_padrao("Pessoa Desenvolvedora React Sênior"))
    assert grupos["Mesma área da vaga"] == "React"
    assert "Recrutamento" in grupos and "Liderança técnica" in grupos


PERFIL_MERCADO = """# Perfil
## Dados pessoais
- Nome: Pessoa Teste
- Idiomas: Português (nativo)
## Experiências
### Dev — Empresa X (2020 – 2024)
- Criei APIs em Node.js com PostgreSQL e Jenkins.
- Arquitetura de microsserviços.
## Habilidades
- Linguagens: TypeScript
"""


def test_mercado_agrega_e_implica(tmp_path):
    from app import mercado

    arq = tmp_path / "experiencias.md"
    arq.write_text(PERFIL_MERCADO, encoding="utf-8")
    perfil = curriculo.carregar_perfil(arq)
    vagas = [
        {"titulo": "Dev Node", "descricao": "Requisitos:\\n- Node.js e SQL\\n- Testes unitários com Jest\\n- CI/CD"},
        {"titulo": "Dev Full Stack", "descricao": "Requisitos:\\n- React, AWS e microsserviços\\nDiferenciais:\\n- Jest"},
    ]
    r = {t["termo"]: t for t in mercado.agregar(vagas, perfil)}
    assert r["Jest"]["vagas"] == 2 and r["Jest"]["requisito"] == 1 and r["Jest"]["pct"] == 100
    assert not r["Jest"]["tenho"] and not r["AWS"]["tenho"]
    assert r["SQL"]["tenho"] and "via PostgreSQL" in r["SQL"]["evidencia"]
    assert r["CI/CD"]["tenho"] and r["Microsserviços"]["tenho"]
    md = mercado.markdown({"amostra": {"total": 2, "consultas": ["x"], "ranking": list(r.values())}})
    assert "| Jest | 2 | 100% | 1 |" in md


def test_trilha_ordena_pelo_mercado(monkeypatch):
    from app import trilha

    monkeypatch.setattr(trilha.db, "progresso_trilha", lambda: {"testes": {"status": "feito", "notas": ""}})
    ranking = [
        {"termo": "AWS", "pct": 30, "requisito": 10, "tenho": False},
        {"termo": "Jest", "pct": 50, "requisito": 10, "tenho": False},
        {"termo": "Docker", "pct": 40, "requisito": 10, "tenho": True},
    ]
    etapas = trilha.montar(ranking)
    assert etapas[0]["id"] == "aws"            # maior lacuna entre as não feitas
    assert etapas[-1]["id"] == "testes"        # feita vai para o fim
    k8s = next(e for e in etapas if e["id"] == "k8s")
    assert [l["termo"] for l in k8s["lacunas"]] == []  # Docker já comprovado não conta como lacuna


def test_modelo_de_trabalho_pelo_texto():
    m = linkedin.modelo_trabalho
    assert m("Desenvolvedor Java Pleno - Híbrido - Blumenau") == "híbrido"
    assert m("Node Developer - Remote Work") == "remoto"
    assert m("Dev", "Modelo de trabalho: 100% remoto. Benefícios: plano de saúde.") == "remoto"
    assert m("Dev", "Atuação presencial em Itajaí/SC.") == "presencial"
    assert m("Dev", "Trabalho remoto com encontros presenciais a cada trimestre.") == "remoto"
    assert m("Dev", "3 dias presencial e 2 em home office.") == "híbrido"
    assert m("Dev", "Requisitos: Node.js e React.") == ""
    # palavras parecidas que não falam do modelo de trabalho
    assert m("Dev", "Experiência com arquiteturas single-tenant, multi-tenant e híbridas.") == ""
    assert m("Implantador", "Atender chamados por acesso remoto. Trabalho presencial em Itajaí/SC.") == "presencial"
    assert m("Analista", "Atividades presencial ou remotamente, conforme o cliente.") == ""


def test_vitest_nao_conta_como_jest():
    achados = termos.encontrar("Testes de unidade e de integração com Vitest")
    assert "Vitest" in achados and "Testes automatizados" in achados
    assert "Jest" not in achados
