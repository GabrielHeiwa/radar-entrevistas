"""Distância em linha reta da sua cidade até a cidade da vaga.

As coordenadas dos 5.570 municípios vêm de app/dados/municipios.csv (projeto kelvins/municipios-brasileiros,
licença MIT; o aviso da licença está em app/dados/LICENSE-municipios.txt).
A cidade de casa vem da localização aproximada do aparelho, pedida pelo navegador na primeira vez que o app
abre. O app guarda só o município mais próximo (nome, estado e as coordenadas da sede do município) em
data/localizacao.json, neste computador e fora do git. Não há cidade padrão: sem localização, não há distância.
A conta é em linha reta: na estrada costuma dar de 20% a 40% a mais.
"""
from __future__ import annotations

import csv
import json
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from . import config

ARQUIVO = Path(__file__).parent / "dados" / "municipios.csv"
ARQ_LOCAL = config.DADOS / "localizacao.json"  # só o município mais próximo; fora do git (data/)
# Nenhum ponto do Brasil fica tão longe da sede do município mais próximo; acima disso, é fora do país.
LIMITE_KM = 250
CAIXA_BRASIL = (-34.0, 6.0, -74.5, -28.5)  # latitude mín./máx., longitude mín./máx. (com as ilhas)


class ForaDoBrasil(ValueError):
    """A localização não fica perto de nenhum município brasileiro."""

ESTADOS = {
    "AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia", "CE": "Ceará",
    "DF": "Distrito Federal", "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso",
    "MS": "Mato Grosso do Sul", "MG": "Minas Gerais", "PA": "Pará", "PB": "Paraíba", "PR": "Paraná",
    "PE": "Pernambuco", "PI": "Piauí", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte",
    "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima", "SC": "Santa Catarina", "SP": "São Paulo",
    "SE": "Sergipe", "TO": "Tocantins",
}
_PAISES = {"brasil", "brazil", "br"}
# "Florianópolis e Região", "Grande Florianópolis", "Região Metropolitana de Curitiba", "Curitiba Metropolitan Area"
_REGIAO = re.compile(r"^(grande|greater|regiao metropolitana de|regiao de|area metropolitana de)\s+|"
                     r"\s+(e regiao( metropolitana)?|regiao metropolitana|metropolitan area|area)$")


def normalizar(texto: str | None) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", sem_acento.lower())).strip()


_NOME_ESTADO = {normalizar(nome): uf for uf, nome in ESTADOS.items()}


@lru_cache(maxsize=1)
def _cidades() -> dict[str, list[tuple[str, str, float, float]]]:
    """nome normalizado -> [(nome, UF, latitude, longitude)] (há nomes repetidos em estados diferentes)."""
    indice: dict[str, list[tuple[str, str, float, float]]] = {}
    with ARQUIVO.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            indice.setdefault(normalizar(r["nome"]), []).append((r["nome"], r["uf"], float(r["lat"]), float(r["lon"])))
    return indice


def _uf(parte: str) -> str | None:
    p = normalizar(parte)
    if p.upper() in ESTADOS and len(p) == 2:
        return p.upper()
    return _NOME_ESTADO.get(p)


def cidade(local: str | None, uf_preferida: str | None = None) -> tuple[str, str, float, float] | None:
    """Acha a cidade num texto de local ("Itajaí, SC (Presencial)", "Blumenau e Região", "Joinville - SC").

    Sem estado no texto, fica com a cidade de mesmo nome do estado preferido (o de casa); se não houver,
    com a única do Brasil.
    Devolve None quando o texto só diz o estado ou o país, ou quando o nome é ambíguo.
    """
    texto = re.sub(r"\(.*?\)", " ", local or "")
    partes = [p.strip() for p in re.split(r",|\s[-–/]\s|/", texto) if p.strip()]
    partes = [p for p in partes if normalizar(p) not in _PAISES]
    uf = None
    for p in partes[1:]:
        uf = uf or _uf(p)
    if not partes or (_uf(partes[0]) and (len(partes) == 1 or normalizar(partes[0]) not in _cidades())):
        return None  # só o estado ("Santa Catarina, Brasil", "São Paulo, Brasil") ou só o país
    nome = _REGIAO.sub("", normalizar(partes[0])).strip()
    achadas = _cidades().get(nome, [])
    if uf:
        achadas = [c for c in achadas if c[1] == uf]
    elif len(achadas) > 1:
        achadas = [c for c in achadas if c[1] == uf_preferida]
    return achadas[0] if len(achadas) == 1 else None


def _haversine(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


# "São José e Região" no LinkedIn costuma ser São José dos Campos (SP), não São José (SC).
_AMBIGUAS = {"sao jose"}


def estado_do_local(local: str | None) -> str | None:
    """UF que o texto do local diz: a sigla ou o nome do estado, ou uma cidade de nome único no Brasil."""
    texto = re.sub(r"\(.*?\)", " ", local or "")
    partes = [p.strip() for p in re.split(r",|\s[-–/]\s|/", texto) if p.strip()]
    partes = [p for p in partes if normalizar(p) not in _PAISES]
    if not partes:
        return None
    for p in partes[1:]:
        if _uf(p):
            return _uf(p)
    if _uf(partes[0]) and (len(partes) == 1 or normalizar(partes[0]) not in _cidades()):
        return _uf(partes[0])  # só o estado: "Santa Catarina", "São Paulo, Brasil"
    nome = _REGIAO.sub("", normalizar(partes[0])).strip()
    achadas = _cidades().get(nome, [])
    return achadas[0][1] if len(achadas) == 1 and nome not in _AMBIGUAS else None


def mais_proxima(lat: float, lon: float) -> tuple[tuple[str, str, float, float], float]:
    """Município cuja sede fica mais perto do ponto, e a distância até ela em km."""
    return min(((c, _haversine((lat, lon), c[2:])) for lista in _cidades().values() for c in lista), key=lambda x: x[1])


def salvar_localizacao(lat: float, lon: float) -> dict[str, str]:
    """Guarda o município mais próximo do ponto. O ponto em si não é guardado."""
    lat, lon = round(float(lat), 2), round(float(lon), 2)  # cerca de 1 km: basta para achar o município
    lat_min, lat_max, lon_min, lon_max = CAIXA_BRASIL
    if not (lat_min <= lat <= lat_max and lon_min <= lon <= lon_max):
        raise ForaDoBrasil("A localização fica fora do Brasil.")
    (nome, uf, c_lat, c_lon), dist = mais_proxima(lat, lon)
    if dist > LIMITE_KM:
        raise ForaDoBrasil("A localização fica fora do Brasil.")
    ARQ_LOCAL.parent.mkdir(parents=True, exist_ok=True)
    ARQ_LOCAL.write_text(json.dumps({"nome": nome, "uf": uf, "lat": c_lat, "lon": c_lon}, ensure_ascii=False),
                         encoding="utf-8")
    limpar_cache()
    return {"nome": nome, "uf": uf}


def casa() -> tuple[str, str, float, float] | None:
    """Município de casa guardado, ou None quando a pessoa ainda não deu a localização.

    Confere o arquivo a cada chamada: se ele for apagado ou trocado com o app aberto, a cidade antiga e as
    distâncias calculadas com ela são descartadas, e o app volta a pedir a localização.
    """
    global _ULTIMA_CASA
    try:
        info = ARQ_LOCAL.stat()
        atual = _ler_casa(str(ARQ_LOCAL), info.st_mtime_ns, info.st_size)
    except OSError:
        atual = None
    if atual != _ULTIMA_CASA:
        _km.cache_clear()  # distâncias da cidade anterior não valem mais
        _ULTIMA_CASA = atual
    return atual


_ULTIMA_CASA: tuple[str, str, float, float] | None = None


@lru_cache(maxsize=1)
def _ler_casa(caminho: str, _mudou_em: int, _tamanho: int) -> tuple[str, str, float, float] | None:
    try:
        d = json.loads(Path(caminho).read_text(encoding="utf-8"))
        return (str(d["nome"]), str(d["uf"]), float(d["lat"]), float(d["lon"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def limpar_cache() -> None:
    _ler_casa.cache_clear()
    _km.cache_clear()


def nome_casa() -> str | None:
    c = casa()
    return f"{c[0]}, {c[1]}" if c else None


def uf_casa() -> str | None:
    c = casa()
    return c[1] if c else None


def km(local: str | None) -> int | None:
    """Quilômetros em linha reta de casa até a cidade da vaga; None sem casa ou quando o local não diz a cidade."""
    lar = casa()
    return _km(local, lar) if lar else None


@lru_cache(maxsize=4096)
def _km(local: str | None, lar: tuple[str, str, float, float]) -> int | None:
    c = cidade(local, uf_preferida=lar[1])
    if not c:
        return None
    return round(_haversine(lar[2:], c[2:]))
