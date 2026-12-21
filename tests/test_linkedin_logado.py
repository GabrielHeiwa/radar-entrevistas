"""Leitura do LinkedIn logado: cartões, nota, regra de região e entrada no quadro (sem rede)."""
import json

from app import config, db, linkedin_logado as ll, main, mercado


def test_cartao_com_sinais():
    c = ll.parse_cartao([
        "Selecionada, Desenvolvedor Full Stack Pleno (vaga verificada)",
        "Desenvolvedor(a) Full Stack Pleno", "Desenvolvedor(a) Full Stack Pleno", "Lince Tech", " • ",
        "Gaspar, SC (Presencial)", "Você seria um dos melhores candidatos", "Anunciada há 1 semana", "há 1 semana",
        "1 ex-funcionário da empresa trabalha aqui", "Visto",
    ])
    assert c["empresa"] == "Lince Tech"
    assert c["local"] == "Gaspar, SC (Presencial)" and c["modelo_cartao"] == "presencial"
    assert set(c["sinais"]) == {"melhor_candidato", "visto"}
    assert c["rede"].startswith("1 ex-funcionário")
    assert c["publicada_dias"] == 7


def test_cartao_salario_e_remoto():
    c = ll.parse_cartao(["Desenvolvedor Junior", "Androclinic", "Brasil (Remoto)",
                         "R$ 5.001por mês a R$ 6.000por mês", "Seja uma das primeiras pessoas a se candidatar",
                         "Candidatura simplificada"])
    assert c["modelo_cartao"] == "remoto"
    assert c["salario"].startswith("R$ 5.001 por mês")
    assert set(c["sinais"]) == {"primeiros", "simplificada"}


def test_cartao_invalido():
    assert ll.parse_cartao(["Só uma linha"]) is None


def test_nota_soma_sinais_e_desconta_ingles():
    boa = {"titulo": "Desenvolvedor Full Stack", "aderencia": 70, "sinais": ["melhor_candidato"],
           "rede": "2 ex-funcionários trabalham aqui", "regiao": "casa", "modelo": "presencial", "publicada_dias": 3}
    n, motivos = ll.nota(boa)
    assert n == 100 and any("melhores candidatos" in m["txt"] for m in motivos)
    ruim = {"titulo": "Desenvolvedor Node.js", "aderencia": 70, "sinais": [], "ingles_avancado": True,
            "publicada_dias": 90, "regiao": "fora", "modelo": "remoto"}
    assert ll.nota(ruim)[0] == 45


def test_nota_cargo_fora_do_perfil_e_poucos_termos():
    # 100% com 1 termo só não vale 100; cargo que não é de dev/análise de sistemas perde 25
    fora = {"titulo": "Especialista de Projetos Key User", "aderencia": 100, "termos_vaga": 1, "sinais": []}
    n, motivos = ll.nota(fora)
    assert n == 38  # 50 + 50 * 1/4 = 62,5; menos 25
    assert any("não parece" in m["txt"] for m in motivos)
    dev = {"titulo": "Desenvolvedor Full Stack Pleno", "aderencia": 90, "termos_vaga": 8, "sinais": []}
    assert ll.nota(dev)[0] == 90
    assert ll.nota({**dev, "titulo": "Desenvolvedor Full Stack Sênior"})[0] == 84


def test_salario_com_espaco():
    assert ll.limpa_salario("200 USDpor hora") == "200 USD por hora"
    assert ll.limpa_salario("R$ 5.001por mês") == "R$ 5.001 por mês"


def test_regra_da_regiao():
    assert ll.passa_regiao({"local": "Itajaí, SC (Presencial)", "modelo": "presencial"})
    assert not ll.passa_regiao({"local": "São Paulo, SP (Híbrido)", "modelo": "híbrido"})
    assert ll.passa_regiao({"local": "São Paulo, SP (Remoto)", "modelo": "remoto"})


def test_lista_e_adicionar_ao_quadro(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BANCO", tmp_path / "radar.db")
    monkeypatch.setattr(config, "PERFIL", tmp_path / "nao-existe.md")
    monkeypatch.setattr(mercado, "_detalhe", lambda jid: {"titulo": "Dev Full Stack", "empresa": "ACME",
                                                         "local": "Itajaí, SC", "descricao": "Node.js e React."})
    db.iniciar()
    cartoes = {
        "111": {"linkedin_id": "111", "titulo": "Dev Full Stack", "empresa": "ACME", "local": "Itajaí, SC (Presencial)",
                "sinais": ["melhor_candidato"], "rede": "", "salario": "", "fontes": ["Suas preferências"],
                "modelo": "presencial", "regiao": "casa", "aderencia": 60, "publicada_dias": 2, "publicada_texto": "há 2 dias"},
        "222": {"linkedin_id": "222", "titulo": "Dev", "empresa": "Longe", "local": "São Paulo, SP (Presencial)",
                "sinais": [], "rede": "", "salario": "", "fontes": ["Suas preferências"], "modelo": "presencial",
                "regiao": "fora", "aderencia": 90, "publicada_dias": 2},
    }
    ll.iniciar()
    with db.conexao() as con:
        con.execute("INSERT INTO linkedin_logado_leituras (inicio, fim, resumo) VALUES ('2026-12-20T10:00:00', '2026-12-20T10:05:00', '{}')")
    ll._salvar_cartoes(cartoes, "2026-12-20T10:00:00")
    r = ll.listar()
    assert [v["linkedin_id"] for v in r["vagas"]][0] == "111"
    assert r["fora_regiao"] == 1
    v = ll.adicionar("111")
    assert v["linkedin_id"] == "111" and v["status"] == "salva"
    assert json.loads(v["sinais"])["sinais"] == ["melhor_candidato"]
    assert ll.listar()["vagas"][0]["no_quadro"]["id"] == v["id"]
    quadro = main.vagas()
    assert quadro[0]["sinais"]["sinais"] == ["melhor_candidato"]
