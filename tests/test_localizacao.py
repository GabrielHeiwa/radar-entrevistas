"""Localização aproximada do aparelho: permitida, negada (nada chega ao servidor) e sem nada guardado. Sem rede."""
import json

import pytest
from fastapi.testclient import TestClient

from app import busca, config, db, distancia, linkedin, main, perfis


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BANCO", tmp_path / "radar.db")
    monkeypatch.setattr(config, "PERFIL", tmp_path / "nao-existe.md")
    db.iniciar()
    return TestClient(main.app)


# ---------- permitida ----------
def test_permitida_guarda_so_o_municipio_mais_proximo(cliente):
    r = cliente.post("/api/localizacao", json={"lat": -26.9187, "lon": -49.0661})  # ponto inventado em Blumenau
    assert r.status_code == 200 and r.json() == {"nome": "Blumenau", "uf": "SC"}
    guardado = json.loads(distancia.ARQ_LOCAL.read_text(encoding="utf-8"))
    assert set(guardado) == {"nome", "uf", "lat", "lon"}
    assert (guardado["lat"], guardado["lon"]) != (-26.9187, -49.0661)  # guarda a sede do município, não o ponto
    assert distancia.km("Blumenau, SC") == 0
    assert cliente.get("/api/estado").json()["casa"] == "Blumenau, SC"
    assert cliente.get("/api/vagas").status_code == 200


def test_permitida_em_outro_estado_muda_a_regiao(cliente):
    assert cliente.post("/api/localizacao", json={"lat": -25.43, "lon": -49.27}).json() == {"nome": "Curitiba", "uf": "PR"}
    assert busca.local_de_casa() == "Paraná, Brasil"
    assert linkedin.regiao("Curitiba e Região") == "casa"
    assert linkedin.regiao("Itajaí, SC") == "fora"
    assert distancia.cidade("Palmeira", uf_preferida=distancia.uf_casa())[1] == "PR"


def test_fora_do_brasil_nao_guarda(cliente):
    antes = distancia.ARQ_LOCAL.read_text(encoding="utf-8")
    r = cliente.post("/api/localizacao", json={"lat": 38.72, "lon": -9.14})
    assert r.status_code == 422
    assert distancia.ARQ_LOCAL.read_text(encoding="utf-8") == antes


def test_ponto_invalido_e_recusado(cliente):
    assert cliente.post("/api/localizacao", json={"lat": "perto", "lon": -48.5}).status_code == 422


# ---------- negada ou sem localização guardada ----------
# Quando a pessoa nega, o navegador não manda nada: para o servidor é o mesmo que não ter localização.
def test_sem_localizacao_o_app_fica_bloqueado(cliente, sem_localizacao):
    estado = cliente.get("/api/estado")
    assert estado.status_code == 200 and estado.json()["casa"] is None
    assert cliente.get("/api/localizacao").json() == {"nome": None, "uf": None}
    for caminho in ("/api/vagas", "/api/entrevistas", "/api/buscar?q=Dev"):
        r = cliente.get(caminho)
        assert r.status_code == 428, caminho
        assert r.json()["sem_localizacao"] is True
        assert "localização" in r.json()["detail"]


def test_sem_localizacao_nao_ha_cidade_padrao(sem_localizacao):
    assert distancia.casa() is None and distancia.nome_casa() is None
    assert distancia.km("Florianópolis, SC") is None
    assert linkedin.regiao("Florianópolis, SC") == "fora"  # nenhum estado vira "casa" por padrão
    with pytest.raises(busca.SemLocalizacao):
        busca.local_de_casa()


def test_permitir_depois_de_negar_libera(cliente, sem_localizacao):
    assert cliente.get("/api/vagas").status_code == 428
    assert cliente.post("/api/localizacao", json={"lat": -27.6, "lon": -48.55}).status_code == 200
    assert cliente.get("/api/vagas").status_code == 200


def test_arquivo_estragado_conta_como_sem_localizacao(sem_localizacao):
    distancia.ARQ_LOCAL.write_text("{não é json", encoding="utf-8")
    distancia.limpar_cache()
    assert distancia.casa() is None


# ---------- currículos por link direto ----------
CV_VAGA = "# Pessoa Inventada\n\n## Experiência\n\nTexto inventado do currículo da vaga."
CV_PERFIL = "# Pessoa Inventada\n\n## Experiência\n\nTexto inventado do currículo do perfil."
PDF_FALSO = b"%PDF-1.4\n% pdf inventado para teste\n"


@pytest.fixture
def curriculos(cliente, tmp_path, monkeypatch):
    """Um currículo de vaga e um de perfil já gerados, com página e PDF no disco (tudo inventado)."""
    pasta = tmp_path / "vagas" / "2026-01-01_empresa-ficticia_dev"
    pasta.mkdir(parents=True)
    (pasta / "curriculo.pdf").write_bytes(PDF_FALSO)
    vaga = db.criar_vaga({"titulo": "Dev Inventado", "empresa": "Empresa Fictícia", "pasta": str(pasta)})
    db.salvar_curriculo(vaga["id"], CV_VAGA, "análise inventada", "local", "pt")
    monkeypatch.setattr(config, "PASTA_CURRICULOS", tmp_path / "curriculos")
    perfil = db.criar_perfil({"nome": "Perfil Fictício"})
    db.salvar_curriculo_perfil(perfil["id"], CV_PERFIL, "análise inventada")
    pdf_perfil = perfis.arquivos(db.obter_perfil(perfil["id"]))["pdf"]
    pdf_perfil.parent.mkdir(parents=True, exist_ok=True)
    pdf_perfil.write_bytes(PDF_FALSO)
    v, p = vaga["id"], perfil["id"]
    return [f"/vagas/{v}/curriculo", f"/vagas/{v}/curriculo.pdf", f"/perfis/{p}/curriculo", f"/perfis/{p}/curriculo.pdf"]


def test_curriculos_abrem_com_localizacao(cliente, curriculos):
    for caminho in curriculos:
        assert cliente.get(caminho).status_code == 200, caminho


def test_sem_localizacao_os_curriculos_nao_abrem_por_link(cliente, curriculos, sem_localizacao):
    for caminho in curriculos:
        r = cliente.get(caminho)
        assert r.status_code == 428, caminho
        assert r.headers["content-type"].startswith("text/html")
        assert "localização" in r.text and "Texto inventado" not in r.text and "%PDF" not in r.text
    assert cliente.post("/api/localizacao", json={"lat": -27.6, "lon": -48.55}).status_code == 200
    respostas = [cliente.get(c) for c in curriculos]
    assert [r.status_code for r in respostas] == [200, 200, 200, 200]
    assert "Texto inventado do currículo da vaga" in respostas[0].text
    assert respostas[1].content == PDF_FALSO
    assert "Texto inventado do currículo do perfil" in respostas[2].text
    assert respostas[3].content == PDF_FALSO


def test_sem_localizacao_so_abre_a_tela_de_pedido(cliente, sem_localizacao):
    assert cliente.get("/").status_code == 200
    assert cliente.get("/static/style.css").status_code == 200
    assert cliente.get("/api/estado").status_code == 200
    for caminho in ("/api/perfis", "/api/entrevistas.ics", "/docs", "/openapi.json", "/qualquer-coisa"):
        assert cliente.get(caminho).status_code == 428, caminho


# ---------- arquivo apagado com o app aberto ----------
def test_apagar_o_arquivo_volta_a_pedir_e_descarta_a_cidade(cliente, curriculos):
    assert cliente.get("/api/estado").json()["casa"] == "Florianópolis, SC"
    assert distancia.km("Blumenau, SC") > 0  # distância calculada e guardada na memória
    assert cliente.get("/api/vagas").status_code == 200

    distancia.ARQ_LOCAL.unlink()  # a pessoa apaga data/localizacao.json; o servidor segue rodando

    estado = cliente.get("/api/estado").json()
    assert estado["casa"] is None and estado["uf"] is None
    assert cliente.get("/api/localizacao").json() == {"nome": None, "uf": None}
    assert cliente.get("/api/vagas").status_code == 428
    assert all(cliente.get(c).status_code == 428 for c in curriculos)
    assert distancia.km("Blumenau, SC") is None
    assert distancia._km.cache_info().currsize == 0  # as distâncias antigas foram descartadas
    with pytest.raises(busca.SemLocalizacao):
        busca.local_de_casa()

    # permitiu de novo, agora em outra cidade: nada da cidade anterior sobra
    assert cliente.post("/api/localizacao", json={"lat": -26.92, "lon": -49.07}).json() == {"nome": "Blumenau", "uf": "SC"}
    assert distancia.km("Blumenau, SC") == 0
    assert cliente.get("/api/vagas").status_code == 200


def test_trocar_o_arquivo_com_o_app_aberto_troca_a_cidade(cliente):
    assert distancia.uf_casa() == "SC"
    distancia.ARQ_LOCAL.write_text(json.dumps({"nome": "Curitiba", "uf": "PR", "lat": -25.43, "lon": -49.27}),
                                   encoding="utf-8")
    assert distancia.nome_casa() == "Curitiba, PR"
    assert busca.local_de_casa() == "Paraná, Brasil"
