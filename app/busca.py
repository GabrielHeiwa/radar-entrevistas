"""Busca de vagas com a regra de local: no seu estado, qualquer modelo; de outro estado, só remota.

O seu estado é o da localização que o app pediu ao abrir (data/localizacao.json).
O LinkedIn sem login ignora o filtro de modalidade, então uma busca em "Brasil" traz vagas presenciais do
país inteiro. Por isso a busca padrão junta duas consultas (o cargo no seu estado e o cargo + "remoto"
no Brasil) e confere, no título e no texto de cada anúncio de fora, se a vaga é mesmo remota.
Quem escreve outro lugar no campo Local escolheu procurar lá: nesse caso a regra não se aplica.
"""
from __future__ import annotations

import re
from typing import Any

from . import distancia, linkedin, mercado, rede, tecnologias


class SemLocalizacao(RuntimeError):
    """A pessoa ainda não deu a localização: sem ela não há estado para a busca."""


def local_de_casa() -> str:
    """Local da busca no seu estado ("Paraná, Brasil")."""
    uf = distancia.uf_casa()
    if not uf:
        raise SemLocalizacao("Sem localização: abra o app e permita a localização aproximada.")
    return f"{distancia.ESTADOS[uf]}, Brasil"


def _consultar(q: str, local: str, modalidade: str, **filtros: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Devolve (vagas sem repetir, erros). Só levanta erro quando nenhuma consulta respondeu."""
    consultas = [(q, local)]
    if linkedin.regiao(local) == "brasil":
        casa = local_de_casa()
        remota = (q if re.search(r"\bremot", q, re.I) else f"{q} remoto", "Brasil")
        consultas = {"": [(q, casa), remota], "remoto": [remota]}.get(modalidade, [(q, casa)])
    vagas: dict[str, dict[str, Any]] = {}
    erros: list[str] = []
    for palavras, onde in consultas:
        try:
            for v in linkedin.buscar_vagas(palavras, local=onde, modalidade=modalidade, **filtros):
                vagas.setdefault(v["linkedin_id"], v)
        except rede.ErroRede as e:
            erros.append(str(e))
            if len(erros) == len(consultas):
                raise
    return list(vagas.values()), erros


def _com_texto(v: dict[str, Any], desc: str | None) -> None:
    """Modelo de trabalho, dias presenciais e tecnologias a partir do texto do anúncio."""
    v["texto_lido"] = bool(desc)
    v["modelo"] = linkedin.modelo_trabalho(v.get("titulo"), desc)
    if v["modelo"] == "híbrido":
        v["dias_presencial"] = linkedin.dias_presenciais(desc)
    v["tecnologias"] = tecnologias.encontrar(v.get("titulo"), desc)


def _ler_texto(v: dict[str, Any]) -> None:
    """Completa com o texto do anúncio (com cache)."""
    try:
        desc = mercado._detalhe(v["linkedin_id"]).get("descricao")
    except rede.ErroRede:
        return
    _com_texto(v, desc)


def ler_textos(vagas: list[dict[str, Any]], limite: int = 6) -> list[dict[str, Any]]:
    """Lê o texto de algumas vagas da busca. A tela pede aos poucos, para filtrar por tecnologia."""
    saida = []
    for item in vagas[:limite]:
        v = {"linkedin_id": str(item.get("linkedin_id") or ""), "titulo": item.get("titulo") or ""}
        if v["linkedin_id"].isdigit():
            _ler_texto(v)
            saida.append(v)
    return saida


def buscar(q: str, local: str = "Brasil", modalidade: str = "", periodo: str = "", nivel: str = "", pagina: int = 0) -> dict[str, Any]:
    modalidade = modalidade if modalidade in linkedin.MODALIDADES else ""
    alvo = "híbrido" if modalidade == "hibrido" else modalidade
    regra_do_estado = linkedin.regiao(local) == "brasil"
    achadas, erros = _consultar(q, local, modalidade, periodo=periodo, nivel=nivel, pagina=pagina)
    vagas, escondidas, de_fora = [], 0, 0
    for v in achadas:
        v["modelo"] = linkedin.modelo_trabalho(v.get("titulo"))
        v["tecnologias"] = tecnologias.encontrar(v.get("titulo"))
        v["texto_lido"] = False
        v["distancia_km"] = distancia.km(v.get("local"))
        guardado = mercado.guardado(v.get("linkedin_id"))
        if guardado:  # já lido antes: usa o texto sem acessar o LinkedIn
            _com_texto(v, guardado.get("descricao"))
        onde =linkedin.regiao(v.get("local")) if regra_do_estado else ""
        if onde == "fora" and v["modelo"] not in ("", "remoto"):
            de_fora += 1  # o título já diz que é presencial ou híbrida
            continue
        # híbrida com filtro: lê o texto para saber quantos dias são presenciais
        if not v["texto_lido"] and ((not v["modelo"] and (alvo or onde in ("fora", "brasil"))) or (alvo and v["modelo"] == "híbrido")):
            _ler_texto(v)
        if (onde == "fora" and v["modelo"] != "remoto") or (onde == "brasil" and v["modelo"] in ("presencial", "híbrido")):
            de_fora += 1
        elif alvo and v["modelo"] not in (alvo, ""):
            escondidas += 1
        else:
            v["confirmar"] = onde == "brasil" and not v["modelo"]  # sem estado e o anúncio não diz o modelo
            vagas.append(v)
    return {"vagas": vagas, "pagina": pagina, "escondidas": escondidas + de_fora, "escondidas_de_fora": de_fora,
            "aviso": "O LinkedIn respondeu só uma parte da busca. Tente de novo em alguns minutos." if erros else None}
