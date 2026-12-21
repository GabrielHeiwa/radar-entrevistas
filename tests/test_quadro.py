"""O quadro mostra o modelo de trabalho e a aderência de cada vaga (banco temporário, sem rede)."""
from app import config, db, main


def test_quadro_traz_modelo_e_aderencia(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BANCO", tmp_path / "radar.db")
    perfil = tmp_path / "experiencias.md"
    perfil.write_text("# Perfil\n\n## Habilidades\n- Node.js, TypeScript, React\n", encoding="utf-8")
    monkeypatch.setattr(config, "PERFIL", perfil)
    db.iniciar()
    db.criar_vaga({"titulo": "Desenvolvedor Full Stack", "empresa": "X", "local": "Itajaí, SC",
                   "descricao": "Requisitos: Node.js, TypeScript e React. Modelo de trabalho híbrido em Itajaí."})
    db.criar_vaga({"titulo": "Dev - Remote Work", "empresa": "Y", "descricao": ""})
    vagas = {v["empresa"]: v for v in main.vagas()}
    assert vagas["X"]["modelo"] == "híbrido"
    assert isinstance(vagas["X"]["aderencia"], int)
    assert vagas["Y"]["modelo"] == "remoto"
    assert vagas["Y"]["aderencia"] is None
    assert "descricao" not in vagas["X"]


def test_modelo_marcado_a_mao_vale_mais(tmp_path, monkeypatch):
    import pytest
    monkeypatch.setattr(config, "BANCO", tmp_path / "radar.db")
    monkeypatch.setattr(config, "PERFIL", tmp_path / "nao-existe.md")
    db.iniciar()
    v = db.criar_vaga({"titulo": "Analista", "empresa": "Z", "descricao": "Requisitos: SQL."})
    assert main.vaga(v["id"])["modelo"] == ""
    editada = main.editar_vaga(v["id"], {"modelo": "híbrido"})
    assert editada["modelo"] == "híbrido" and editada["modelo_manual"] is True
    assert [x["modelo"] for x in main.vagas()] == ["híbrido"]
    main.editar_vaga(v["id"], {"modelo": ""})  # volta para o automático
    assert main.vaga(v["id"])["modelo_manual"] is False
    with pytest.raises(main.HTTPException):
        main.editar_vaga(v["id"], {"modelo": "talvez"})


def test_dias_presenciais_lidos_do_texto():
    from app.linkedin import dias_presenciais as dias
    casos = {
        "Híbrido, 3 vezes por semana presencial e 2 dias em home office": 3,
        "Modelo de trabalho híbrido: 2 dias Home Office e 3 dias presenciais;": 3,
        "Modelo híbrido: 3x na semana": 3,
        "Contratação híbrida (3x presenciais) em Blumenau/SC.": 3,
        "Híbrido, com atuação presencial 1 vez por semana no escritório": 1,
        "Nosso modelo é híbrido, com três dias presenciais": 3,
        "Hybrid work model (3 days on-site and 2 days remote).": 3,
        "Local: Home-Office ou Híbrido, se residente em Florianópolis (2x semana)": 2,
        "Modelo híbrido de trabalho, com a possibilidade de atuar remotamente até dois dias por semana.": 3,
        "Modelo híbrido: 4 dias presenciais e 1 dia home office.": 4,
        # não são dias presenciais por semana
        "Modelo híbrido. Aulas de inglês 1x por semana.": None,
        "Trabalho híbrido, 1 dia presencial por mês": None,
        "Híbrido. Flex Férias: 24 dias úteis, em até 6 vezes. Auxílio home office - 1 dia de folga no aniversário": None,
        "Modelo de trabalho híbrido.": None,
        "": None,
    }
    assert {t: dias(t) for t in casos} == casos


def test_dias_marcados_a_mao_valem_mais_e_so_na_hibrida(tmp_path, monkeypatch):
    import pytest
    monkeypatch.setattr(config, "BANCO", tmp_path / "radar.db")
    monkeypatch.setattr(config, "PERFIL", tmp_path / "nao-existe.md")
    db.iniciar()
    v = db.criar_vaga({"titulo": "Dev", "empresa": "H", "descricao": "Modelo híbrido: 3x na semana."})
    assert main.vaga(v["id"])["dias_presencial"] == 3
    assert main.editar_vaga(v["id"], {"dias_presencial": "2"})["dias_presencial"] == 2
    assert main.vagas()[0]["dias_manual"] == 2
    assert main.editar_vaga(v["id"], {"dias_presencial": ""})["dias_presencial"] == 3
    assert main.editar_vaga(v["id"], {"modelo": "remoto"})["dias_presencial"] is None
    with pytest.raises(main.HTTPException):
        main.editar_vaga(v["id"], {"dias_presencial": 9})


def test_vaga_excluida_sai_do_calendario_e_pode_voltar(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BANCO", tmp_path / "radar.db")
    monkeypatch.setattr(config, "PERFIL", tmp_path / "nao-existe.md")
    db.iniciar()
    v = db.criar_vaga({"linkedin_id": "123", "titulo": "Dev", "empresa": "E", "descricao": "x"})
    db.criar_entrevista({"vaga_id": v["id"], "etapa": "RH", "inicio": "2030-01-10T10:00"})
    main.editar_vaga(v["id"], {"status": "excluida"})
    assert db.listar_entrevistas() == [] and len(db.listar_entrevistas(v["id"])) == 1
    # salvar a mesma vaga de novo não duplica nem tira de Excluídas
    assert db.criar_vaga({"linkedin_id": "123", "titulo": "Dev"})["status"] == "excluida"
    main.editar_vaga(v["id"], {"status": "salva"})
    assert len(db.listar_entrevistas()) == 1
