"""Regra de local da busca: no estado de casa qualquer modelo; de outro estado, só remota. Sem rede.

O estado de casa é o da localização de teste (Florianópolis, SC), guardada pelo tests/conftest.py.
"""
import pytest

from app import busca, linkedin, mercado, rede


def test_regiao():
    r = linkedin.regiao
    assert busca.local_de_casa() == "Santa Catarina, Brasil"
    assert [r(x) for x in ("Itajaí, SC", "Florianópolis e Região", "Santa Catarina, Brasil", "Blumenau")] == ["casa"] * 4
    assert [r(x) for x in ("Brasil", "", None, "Brazil", "Brasil (Remoto)", "América Latina")] == ["brasil"] * 6
    assert [r(x) for x in ("São Paulo, SP", "São Paulo, Brasil", "São José e Região", "Rio de Janeiro e Região")] == ["fora"] * 4


def test_auxilio_home_office_nao_torna_a_vaga_remota():
    assert linkedin.modelo_trabalho("Dev", "Benefícios:\nAuxílio para home office\nCartão Flash") == ""
    assert linkedin.modelo_trabalho("Dev", "Modelo home office. Auxílio home office de R$ 100.") == "remoto"


VAGAS = {
    "1": ("Dev", "Itajaí, SC", "não diz"),
    "2": ("Dev", "São Paulo, SP", "Atuação presencial no escritório."),
    "3": ("Dev", "São Paulo, SP", "Trabalho 100% remoto."),
    "4": ("Dev", "Curitiba e Região", "Requisitos: Node.js."),
    "5": ("Dev - Híbrido", "Belo Horizonte, MG", "Trabalho remoto."),
    "6": ("Dev", "Brasil", "Requisitos: Node.js."),
    "7": ("Dev", "Brasil", "Modelo híbrido em Recife."),
    "8": ("Dev - Remoto", "Manaus, AM", ""),
    "9": ("Dev - Presencial", "Joinville, SC", ""),
}


@pytest.fixture
def falso(monkeypatch):
    feitas, lidas = [], []

    def buscar_vagas(q, local, **_):
        feitas.append((q, local))
        ids = "19" if local == busca.local_de_casa() else "123456789"
        return [{"linkedin_id": i, "titulo": VAGAS[i][0], "local": VAGAS[i][1]} for i in ids]

    def detalhe(jid):
        lidas.append(jid)
        return {"descricao": VAGAS[jid][2]}

    monkeypatch.setattr(linkedin, "buscar_vagas", buscar_vagas)
    monkeypatch.setattr(mercado, "_detalhe", detalhe)
    return feitas, lidas


def _ids(r):
    return "".join(sorted(v["linkedin_id"] for v in r["vagas"]))


def test_de_outro_estado_so_remota(falso):
    feitas, lidas = falso
    r = busca.buscar("Dev")
    assert feitas == [("Dev", busca.local_de_casa()), ("Dev remoto", "Brasil")]
    assert _ids(r) == "13689"
    assert (r["escondidas"], r["escondidas_de_fora"]) == (4, 4)
    assert [v["linkedin_id"] for v in r["vagas"] if v["confirmar"]] == ["6"]  # sem estado e sem modelo: aparece com aviso
    assert sorted(lidas) == ["2", "3", "4", "6", "7"]  # só lê o anúncio quando precisa


def test_filtros_de_modalidade(falso):
    feitas, _ = falso
    assert _ids(busca.buscar("Dev", modalidade="remoto")) == "1368" and feitas == [("Dev remoto", "Brasil")]
    feitas.clear()
    r = busca.buscar("Dev", modalidade="presencial")
    assert _ids(r) == "19" and feitas == [("Dev", busca.local_de_casa())]


def test_outro_lugar_escolhido_nao_tem_regra(falso):
    feitas, _ = falso
    r = busca.buscar("Dev", local="São Paulo")
    assert feitas == [("Dev", "São Paulo")] and len(r["vagas"]) == 9 and r["escondidas"] == 0


def test_sem_conseguir_ler_o_anuncio_nao_mostra_a_de_fora(falso, monkeypatch):
    def falha(_):
        raise rede.ErroRede("bloqueado")
    monkeypatch.setattr(mercado, "_detalhe", falha)
    assert _ids(busca.buscar("Dev")) == "16789"


def test_uma_consulta_falha_e_a_outra_aparece(falso, monkeypatch):
    certa = linkedin.buscar_vagas

    def meia(q, local, **k):
        if local == "Brasil":
            raise rede.ErroRede("fora do ar")
        return certa(q, local, **k)
    monkeypatch.setattr(linkedin, "buscar_vagas", meia)
    r = busca.buscar("Dev")
    assert _ids(r) == "19" and r["aviso"]
    with pytest.raises(rede.ErroRede):
        busca.buscar("Dev", modalidade="remoto")
