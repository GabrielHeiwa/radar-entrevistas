"""Perfis de busca: buscas e currículo base por tipo de vaga (banco e pastas temporários, sem rede)."""
import sqlite3

import pytest

from app import config, curriculo, db, main, perfis
from tests.test_parsers import PERFIL_LONGO


@pytest.fixture
def radar(tmp_path, monkeypatch):
    """App com banco vazio, perfil de exemplo e sem abrir navegador para o PDF."""
    arq = tmp_path / "experiencias.md"
    arq.write_text(PERFIL_LONGO, encoding="utf-8")
    monkeypatch.setattr(config, "BANCO", tmp_path / "radar.db")
    monkeypatch.setattr(config, "PERFIL", arq)
    monkeypatch.setattr(config, "PASTA_VAGAS", tmp_path / "vagas")
    monkeypatch.setattr(config, "PASTA_CURRICULOS", tmp_path / "curriculos")
    monkeypatch.setattr(curriculo, "gerar_pdf", lambda html, destino: False)
    db.iniciar()
    return tmp_path


def _ids():
    return {p["nome"]: p["id"] for p in db.listar_perfis()}


def test_comeca_com_dois_perfis_e_nao_recria(radar):
    assert list(_ids()) == ["Desenvolvedor Full-Stack", "Analista de Sistemas"]
    assert all(p["buscas"] and p["foco"] for p in db.listar_perfis())
    for pid in _ids().values():
        db.apagar_perfil(pid)
    db.iniciar()  # apagou todos: não voltam sozinhos
    assert db.listar_perfis() == []


def test_banco_antigo_ganha_a_coluna_do_perfil(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BANCO", tmp_path / "radar.db")
    con = sqlite3.connect(config.BANCO)
    con.execute("CREATE TABLE vagas (id INTEGER PRIMARY KEY AUTOINCREMENT, linkedin_id TEXT UNIQUE, titulo TEXT NOT NULL, "
                "empresa TEXT, empresa_slug TEXT, empresa_url TEXT, local TEXT, url TEXT, publicada_em TEXT, nivel TEXT, "
                "tipo TEXT, candidatos TEXT, descricao TEXT, status TEXT NOT NULL DEFAULT 'salva', notas TEXT DEFAULT '', "
                "preparacao TEXT DEFAULT '', pasta TEXT, ordem INTEGER DEFAULT 0, criado_em TEXT NOT NULL, atualizado_em TEXT NOT NULL)")
    con.execute("INSERT INTO vagas (titulo, criado_em, atualizado_em) VALUES ('Vaga antiga', '2026-01-01', '2026-01-01')")
    con.commit()
    con.close()
    db.iniciar()
    db.iniciar()  # rodar de novo não quebra nem duplica
    (v,) = db.listar_vagas()
    assert v["titulo"] == "Vaga antiga" and v["perfil_id"] is None
    assert len(db.listar_perfis()) == 2


def test_sugere_o_perfil_pelo_titulo(radar):
    ids = _ids()
    dev, analista = ids["Desenvolvedor Full-Stack"], ids["Analista de Sistemas"]
    todos = db.listar_perfis()
    casos = {
        "Desenvolvedor/Desenvolvedora Nodejs": dev,
        "Node Fullstack Developer - Remote Work | REF#305589": dev,
        "Desevolvedor(a) Full Stack Sênior": dev,  # erro de digitação do anúncio
        "Programador | MODERNA PLENO": dev,
        "Engenheiro de Software - Qprof": dev,
        "ANALISTA DE SISTEMAS – ERP PROTHEUS (TOTVS)": analista,
        "Analista de Sistemas Pleno": analista,
        "ESPECIALISTA DE SISTEMAS TOTVS PROTHEUS": analista,
        "Gerente Comercial": None,  # nada em comum: fica sem perfil
        "": None,
    }
    for titulo, esperado in casos.items():
        assert perfis.sugerir(titulo, todos) == esperado, titulo
    assert perfis.sugerir("Desenvolvedor", []) is None


def test_vaga_guarda_o_perfil_escolhido_ou_sugerido(radar):
    ids = _ids()
    sugerida = main.criar_vaga(main.NovaVaga(titulo="Analista de Sistemas Pleno", empresa="A"))
    assert sugerida["perfil_id"] == ids["Analista de Sistemas"]
    # Salva a partir da busca de um perfil: vale o perfil da busca, mesmo com outro título.
    escolhida = main.criar_vaga(main.NovaVaga(titulo="Analista de Sistemas Pleno", empresa="B", perfil_id=ids["Desenvolvedor Full-Stack"]))
    assert escolhida["perfil_id"] == ids["Desenvolvedor Full-Stack"]
    assert main.criar_vaga(main.NovaVaga(titulo="Gerente Comercial", empresa="C"))["perfil_id"] is None
    with pytest.raises(main.HTTPException):
        main.criar_vaga(main.NovaVaga(titulo="X", empresa="D", perfil_id=999))
    # Troca na ficha da vaga; "" volta para sem perfil.
    assert main.editar_vaga(sugerida["id"], {"perfil_id": str(ids["Desenvolvedor Full-Stack"])})["perfil_id"] == ids["Desenvolvedor Full-Stack"]
    assert main.editar_vaga(sugerida["id"], {"perfil_id": ""})["perfil_id"] is None
    with pytest.raises(main.HTTPException):
        main.editar_vaga(sugerida["id"], {"perfil_id": 999})
    contagem = {p["nome"]: p["vagas"] for p in main.listar_perfis()["perfis"]}
    assert contagem == {"Desenvolvedor Full-Stack": 1, "Analista de Sistemas": 0}
    assert main.listar_perfis()["sem_perfil"] == 2


def test_distribuir_so_mexe_em_quem_esta_sem_perfil(radar):
    ids = _ids()
    a = db.criar_vaga({"titulo": "Desenvolvedor React", "empresa": "A"})
    b = db.criar_vaga({"titulo": "Analista de Sistemas ERP", "empresa": "B", "perfil_id": ids["Desenvolvedor Full-Stack"]})
    c = db.criar_vaga({"titulo": "Gerente Comercial", "empresa": "C"})
    d = db.criar_vaga({"titulo": "Desenvolvedor Node.js", "empresa": "D", "status": "excluida"})
    r = main.distribuir_vagas()
    assert r == {"distribuidas": 1, "sem_perfil": 1}
    depois = {v["empresa"]: v for v in db.listar_vagas()}
    assert depois["A"]["perfil_id"] == ids["Desenvolvedor Full-Stack"]
    assert depois["A"]["atualizado_em"] == a["atualizado_em"]  # a ordem do quadro não muda
    assert depois["B"]["perfil_id"] == b["perfil_id"]  # escolha feita à mão fica
    assert depois["C"]["perfil_id"] is None and c["perfil_id"] is None
    assert depois["D"]["perfil_id"] is None and d["status"] == "excluida"  # vaga excluída fica como está


def test_criar_editar_e_apagar_perfil(radar):
    novo = main.criar_perfil(main.DadosPerfil(nome="  Comercial  ", foco="vendas, CRM", buscas=["Executivo de vendas", "executivo de vendas", {"q": ""}]))
    assert novo["nome"] == "Comercial" and novo["buscas"] == [{"q": "Executivo de vendas"}]
    assert novo["tem_curriculo"] is False and novo["vagas"] == 0 if "vagas" in novo else True
    with pytest.raises(main.HTTPException):
        main.criar_perfil(main.DadosPerfil(nome="comercial"))  # nome repetido
    with pytest.raises(main.HTTPException):
        main.criar_perfil(main.DadosPerfil(nome="   "))
    with pytest.raises(main.HTTPException):
        main.editar_perfil(novo["id"], main.DadosPerfil(buscas=[f"busca {i}" for i in range(13)]))
    editado = main.editar_perfil(novo["id"], main.DadosPerfil(titulo="Executivo Comercial"))
    assert editado["titulo"] == "Executivo Comercial" and editado["buscas"] == [{"q": "Executivo de vendas"}]
    v = db.criar_vaga({"titulo": "Vendedor", "empresa": "V", "perfil_id": novo["id"]})
    main.apagar_perfil(novo["id"])
    assert db.obter_vaga(v["id"])["perfil_id"] is None  # a vaga continua no quadro, sem perfil
    with pytest.raises(main.HTTPException):
        main.apagar_perfil(novo["id"])


def test_buscas_salvas_guardam_so_filtros_validos():
    buscas = perfis.limpar_buscas([
        {"q": "  Analista   de Sistemas ", "local": "Brasil", "modalidade": "", "periodo": "semana", "nivel": "xyz"},
        {"q": "Analista de Sistemas", "local": "Itajaí, SC", "modalidade": "hibrido"},
        {"q": "analista de sistemas", "periodo": "semana"},  # repetida
        "Analista Protheus", 42, {"local": "SC"},
    ])
    assert buscas == [
        {"q": "Analista de Sistemas", "periodo": "semana"},
        {"q": "Analista de Sistemas", "local": "Itajaí, SC", "modalidade": "hibrido"},
        {"q": "Analista Protheus"},
    ]
    assert perfis.limpar_buscas("texto") == []


def test_curriculo_base_muda_com_o_perfil_e_nao_inventa(radar):
    ids = _ids()
    db.atualizar_perfil(ids["Desenvolvedor Full-Stack"], {"foco": "React Native, Node.js, mobile, Kubernetes, vendas consultivas"})
    db.atualizar_perfil(ids["Analista de Sistemas"], {"foco": "ERP, TOTVS Protheus, levantamento de requisitos, histórias de usuário"})
    with pytest.raises(main.HTTPException):
        main.ver_curriculo_perfil(ids["Analista de Sistemas"])  # ainda não gerado
    dev = main.gerar_curriculo_perfil(ids["Desenvolvedor Full-Stack"])
    ana = main.gerar_curriculo_perfil(ids["Analista de Sistemas"])
    cv_dev = db.obter_perfil(dev["id"])["curriculo"]
    cv_ana = db.obter_perfil(ana["id"])["curriculo"]
    assert "**Desenvolvedor Full-Stack**" in cv_dev and "**Analista de Sistemas**" in cv_ana  # título do perfil no topo
    assert "**Principais:**" in cv_dev and "Alinhadas à vaga" not in cv_dev
    assert cv_dev.index("App Mobile") < cv_dev.index("Portal do ERP")
    assert cv_ana.index("Portal do ERP") < cv_ana.index("App Mobile")
    # O foco pede Kubernetes, que não está nas experiências: vira lacuna e não entra no currículo.
    assert dev["lacunas"] == ["Kubernetes"] and "Kubernetes" not in cv_dev
    # Um termo que o gerador não conhece não muda nada, e a tela fica sabendo.
    assert dev["ignorados"] == ["vendas consultivas"] and "vendas consultivas" not in cv_dev
    assert ana["lacunas"] == [] and ana["ignorados"] == []
    for cv in (cv_dev, cv_ana):
        assert all(e in cv for e in ["Gama", "Acme", "Beta"]) and "Nota" not in cv
    assert dev["tem_curriculo"] and dev["desatualizado"] is False and dev["pdf"] is None
    arq = radar / "curriculos" / f"perfil-{dev['id']}_desenvolvedor-full-stack.md"
    assert dev["arquivo"] == str(arq) and arq.read_text(encoding="utf-8") == cv_dev
    assert arq.with_suffix(".html").exists()
    assert "Fulana de Tal" in main.ver_curriculo_perfil(dev["id"])
    assert "Kubernetes" in main.texto_curriculo_perfil(dev["id"])["analise_html"]
    with pytest.raises(main.HTTPException):
        main.pdf_curriculo_perfil(dev["id"])  # sem navegador nos testes, não há PDF
    # Texto editado à mão vale para a tela e para o arquivo.
    main.editar_curriculo_perfil(dev["id"], main.TextoCV(markdown="# Fulana\n\nTexto meu\n"))
    assert "Texto meu" in main.ver_curriculo_perfil(dev["id"]) and "Texto meu" in arq.read_text(encoding="utf-8")


def test_curriculo_da_vaga_usa_o_titulo_do_perfil_dela(radar):
    ids = _ids()
    db.atualizar_perfil(ids["Analista de Sistemas"], {"titulo": "Analista de Sistemas ERP"})
    desc = "Requisitos:\n- React Native\n- Node.js"
    com = db.criar_vaga({"titulo": "Pessoa Desenvolvedora Mobile", "empresa": "Com", "descricao": desc, "perfil_id": ids["Analista de Sistemas"]})
    sem = db.criar_vaga({"titulo": "Pessoa Desenvolvedora Mobile", "empresa": "Sem", "descricao": desc})
    assert "**Analista de Sistemas ERP**" in main.gerar_curriculo(com["id"], usar_ia=False)["markdown"]
    # Sem perfil, continua como antes: o cargo buscado mais parecido com o título da vaga.
    assert "**Desenvolvedora Full-Stack**" in main.gerar_curriculo(sem["id"], usar_ia=False)["markdown"]
