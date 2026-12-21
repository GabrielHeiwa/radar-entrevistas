"""Leitura das páginas públicas do LinkedIn (sem login).

Usa só o que o LinkedIn mostra para visitantes: busca de vagas, detalhe da vaga e página da
empresa (sobre, posts recentes e alguns funcionários). Não usa conta nem cookies, assim
nenhuma conta corre risco de bloqueio.
"""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from . import distancia, rede

BASE = "https://www.linkedin.com"

# geoId do LinkedIn para locais comuns (o nome solto às vezes cai em outro país).
GEO_IDS = {
    "brasil": "106057199",
    "brazil": "106057199",
}
PERIODOS = {"24h": "r86400", "semana": "r604800", "mes": "r2592000"}
MODALIDADES = {"presencial": "1", "remoto": "2", "hibrido": "3"}
NIVEIS = {"estagio": "1", "junior": "2", "assistente": "2", "pleno": "4", "senior": "4", "gerente": "5", "diretor": "6"}


def _texto(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def slug_empresa(url: str | None) -> str | None:
    if not url:
        return None
    m = re.search(r"/company/([^/?#]+)", url)
    return m.group(1) if m else None


def id_da_vaga(texto: str) -> str | None:
    """Aceita o ID puro, a URL da vaga ou um link com currentJobId."""
    texto = texto.strip()
    if texto.isdigit():
        return texto
    m = re.search(r"currentJobId=(\d+)", texto) or re.search(r"/jobs/view/(?:[^/?]*-)?(\d{6,})", texto)
    return m.group(1) if m else None


# ---------------- busca ----------------
def parametros_busca(
    palavras: str, local: str = "Brasil", modalidade: str = "", periodo: str = "", nivel: str = "", pagina: int = 0
) -> dict[str, str]:
    p: dict[str, str] = {"keywords": palavras, "start": str(max(pagina, 0) * 10)}
    if local:
        geo = GEO_IDS.get(local.strip().lower())
        if geo:
            p["geoId"] = geo
        p["location"] = local
    if modalidade in MODALIDADES:
        p["f_WT"] = MODALIDADES[modalidade]
    if periodo in PERIODOS:
        p["f_TPR"] = PERIODOS[periodo]
    if nivel in NIVEIS:
        p["f_E"] = NIVEIS[nivel]
    return p


def parse_busca(html: str) -> list[dict[str, Any]]:
    sopa = BeautifulSoup(html, "lxml")
    vagas = []
    for card in sopa.select("div.base-search-card, div.job-search-card"):
        urn = card.get("data-entity-urn", "")
        m = re.search(r"(\d+)$", urn)
        link = card.select_one("a.base-card__full-link")
        url = link["href"].split("?")[0] if link and link.get("href") else None
        jid = m.group(1) if m else (id_da_vaga(url) if url else None)
        if not jid:
            continue
        emp = card.select_one("h4.base-search-card__subtitle a") or card.select_one("h4.base-search-card__subtitle")
        emp_url = emp.get("href", "").split("?")[0] if emp and emp.name == "a" else None
        data = card.select_one("time")
        logo = card.select_one("img")
        vagas.append(
            {
                "linkedin_id": jid,
                "titulo": _texto(card.select_one("h3.base-search-card__title")),
                "empresa": _texto(emp),
                "empresa_url": emp_url,
                "empresa_slug": slug_empresa(emp_url),
                "local": _texto(card.select_one(".job-search-card__location")),
                "url": url or f"{BASE}/jobs/view/{jid}",
                "publicada_em": data.get("datetime") if data else None,
                "publicada_texto": _texto(data),
                "beneficio": _texto(card.select_one(".job-posting-benefits__text")),
                "logo": (logo.get("data-delayed-url") or logo.get("src")) if logo else None,
            }
        )
    return vagas


def buscar_vagas(palavras: str, **filtros) -> list[dict[str, Any]]:
    html = rede.baixar(
        f"{BASE}/jobs-guest/jobs/api/seeMoreJobPostings/search", params=parametros_busca(palavras, **filtros)
    )
    return parse_busca(html)


# ---------------- região da vaga ----------------
# A região é o estado da sua localização (data/localizacao.json). "Florianópolis e Região" vem sem a sigla do
# estado: a cidade de nome único no Brasil diz o estado (distancia.estado_do_local).
_SEM_ESTADO = re.compile(r"\s*(brasil|brazil|am[ée]rica latina|latin america)?\s*(\(.*\))?\s*", re.I)


def regiao(local: str | None) -> str:
    """'casa' (no seu estado), 'brasil' (o anúncio não diz o estado) ou 'fora' (outro estado ou país)."""
    uf = distancia.uf_casa()
    if uf and distancia.estado_do_local(local) == uf:
        return "casa"
    return "brasil" if _SEM_ESTADO.fullmatch(local or "") else "fora"


# ---------------- modelo de trabalho ----------------
# A busca pública (sem login) ignora o filtro f_WT: o LinkedIn devolve as mesmas vagas para presencial,
# remoto e híbrido (testado em 2026-12-15). Então o modelo é lido do título e do texto da vaga.
_MODELO = {
    "remoto": re.compile(r"100\s?% ?remot|totalmente remot|trabalho remoto|modelo remoto|modalidade remota|atua[çc][ãa]o remot|"
                         r"\bremot[oa]\b|home ?office|\bremote\b|work from home|from anywhere", re.I),
    "híbrido": re.compile(r"h[íi]brid|hybrid", re.I),
    "presencial": re.compile(r"presencial|on-?site|in-office|\bin office\b", re.I),
}
_SEM_MODELO = re.compile(
    r"encontros? presencia|eventos? presencia|reuni[õo]es presencia|presencialmente quando|"
    r"(aux[íi]lio|ajuda de custo|benef[íi]cio|subs[íi]dio|kit|verba)[^.\n]{0,25}home ?-?office|home ?-?office (allowance|stipend)|"
    r"(acesso|suporte|atendimento) remoto|presencial(mente)? (e|ou) (remotamente|on-?line|a dist[âa]ncia)|remotamente|"
    r"(arquitetura|ambiente|nuvem|cloud|infraestrutura|solu[çc][ãa]o|solu[çc][õo]es)s?[^.\n]{0,60}h[íi]brid", re.I)  # não é modelo de trabalho


def modelo_trabalho(titulo: str | None, descricao: str | None = "") -> str:
    """'presencial', 'híbrido', 'remoto' ou '' (o texto não diz). Título manda; depois o texto."""
    for nome, rx in (("híbrido", _MODELO["híbrido"]), ("presencial", _MODELO["presencial"]), ("remoto", _MODELO["remoto"])):
        if rx.search(titulo or ""):
            return nome
    texto = _SEM_MODELO.sub(" ", descricao or "")
    tem = {nome for nome, rx in _MODELO.items() if rx.search(texto)}
    if "híbrido" in tem:
        return "híbrido"
    if tem == {"remoto"}:
        return "remoto"
    if tem == {"presencial"}:
        return "presencial"
    if tem == {"remoto", "presencial"}:
        return "híbrido"  # cita os dois: na prática, parte presencial
    return ""


# ---------------- dias presenciais da vaga híbrida ----------------
_NUM = {"1": 1, "2": 2, "3": 3, "4": 4, "um": 1, "uma": 1, "dois": 2, "duas": 2, "três": 3, "tres": 3, "quatro": 4,
        "one": 1, "two": 2, "three": 3, "four": 4}
_QTD = re.compile(r"(?<![\w,.])(" + "|".join(_NUM) + r")\s*(?:\([^)]{1,8}\)\s*)?(?:x\b|vez(?:es)?\b|dias?\b|days?\b|times?\b)", re.I)
_REMOTO = r"remot|home[ -]?office|\bem casa\b|from home"
_LOCAL = r"presen[cç]i|escrit[óo]rio|on-?site|in-office|\boffice\b|in loco|\bna sede\b"
_ONDE = re.compile(f"(?P<remoto>{_REMOTO})|(?P<local>{_LOCAL}|h[íi]brid|hybrid)", re.I)
_SEMANA = re.compile(r"\W*(?:(?:por|na|a|per|da)\s+)?(?:semana|week)", re.I)
_OUTRO_PERIODO = re.compile(r"\bm[êe]s\b|mensa|quinzen|bimest|trimest|\bano\b|month|year", re.I)


def dias_presenciais(descricao: str | None) -> int | None:
    """Quantos dias por semana (1 a 4) a vaga híbrida pede no local, se o texto disser. None = não diz.

    Entende "3x presencial", "2 dias no escritório", "híbrido (2x na semana)" e também o inverso:
    "home office até 2 vezes por semana" = 3 dias presenciais.
    """
    texto = descricao or ""
    qtds = list(_QTD.finditer(texto))
    do_remoto = None
    for i, m in enumerate(qtds):
        n = _NUM[m.group(1).lower()]
        fim = min(m.end() + 45, qtds[i + 1].start() if i + 1 < len(qtds) else len(texto))
        depois = re.split(r"[\n;.]", texto[m.end():fim])[0]
        ini = max(m.start() - 60, qtds[i - 1].end() if i else 0)
        antes = re.split(r"[\n;.]", texto[ini:m.start()])[-1]
        if _OUTRO_PERIODO.search(depois):
            continue
        onde = _ONDE.search(depois)
        if not onde and (_SEMANA.match(depois) or re.search(r"\($", antes.strip())):
            achados = list(_ONDE.finditer(antes))  # "modelo híbrido: 3x na semana"
            onde = achados[-1] if achados else None
        if not onde:
            continue
        if onde.group("local"):
            return n
        do_remoto = do_remoto or 5 - n
    return do_remoto


# ---------------- detalhe da vaga ----------------
def _html_para_texto(el) -> str:
    """Converte a descrição (HTML) em texto com quebras de linha e marcadores."""
    if not el:
        return ""
    for br in el.find_all("br"):
        br.replace_with("\n")
    for li in el.find_all("li"):
        li.insert_before("\n- ")
    for bloco in el.find_all(["p", "ul", "ol", "h1", "h2", "h3", "h4", "div"]):
        bloco.insert_after("\n")
    texto = el.get_text()
    texto = re.sub(r"[ \t\xa0]+", " ", texto)
    texto = re.sub(r" *\n *", "\n", texto)
    # botões "ver mais / ver menos" que vêm grudados no fim da descrição
    texto = re.sub(r"\s*(Show more|Show less|Exibir mais|Exibir menos|Mostrar mais|Mostrar menos)\s*$", "", texto.strip())
    texto = re.sub(r"\s*(Show more|Exibir mais|Mostrar mais)\s*$", "", texto)
    return re.sub(r"\n{3,}", "\n\n", texto).strip()


def parse_vaga(html: str, jid: str | None = None) -> dict[str, Any]:
    sopa = BeautifulSoup(html, "lxml")
    emp = sopa.select_one("a.topcard__org-name-link") or sopa.select_one(".topcard__flavor")
    emp_url = emp.get("href", "").split("?")[0] if emp and emp.name == "a" else None
    criterios = {}
    for item in sopa.select("li.description__job-criteria-item"):
        criterios[_texto(item.select_one("h3"))] = _texto(item.select_one("span"))
    titulo_link = sopa.select_one("a.topcard__link")
    url = titulo_link["href"].split("?")[0] if titulo_link and titulo_link.get("href") else None
    if not jid and url:
        jid = id_da_vaga(url)
    return {
        "linkedin_id": jid,
        "titulo": _texto(sopa.select_one(".top-card-layout__title, .topcard__title")),
        "empresa": _texto(emp),
        "empresa_url": emp_url,
        "empresa_slug": slug_empresa(emp_url),
        "local": _texto(sopa.select_one(".topcard__flavor--bullet")),
        "url": url or (f"{BASE}/jobs/view/{jid}" if jid else None),
        "publicada_texto": _texto(sopa.select_one(".posted-time-ago__text")),
        "candidatos": _texto(sopa.select_one(".num-applicants__caption")),
        "nivel": criterios.get("Seniority level") or criterios.get("Nível de experiência"),
        "tipo": criterios.get("Employment type") or criterios.get("Tipo de emprego"),
        "criterios": criterios,
        "descricao": _html_para_texto(sopa.select_one(".show-more-less-html__markup, .description__text")),
    }


def detalhe_vaga(jid: str) -> dict[str, Any]:
    html = rede.baixar(f"{BASE}/jobs-guest/jobs/api/jobPosting/{jid}")
    return parse_vaga(html, jid)


# ---------------- empresa ----------------
def parse_empresa(html: str, slug: str | None = None) -> dict[str, Any]:
    sopa = BeautifulSoup(html, "lxml")
    info: dict[str, Any] = {"slug": slug, "url": f"{BASE}/company/{slug}" if slug else None}
    info["nome"] = _texto(sopa.select_one("h1"))
    info["slogan"] = _texto(sopa.select_one("h4.top-card-layout__second-subline, .top-card-layout__headline"))
    info["sobre"] = _texto(sopa.select_one('[data-test-id="about-us__description"]'))
    for el in sopa.select('[data-test-id^="about-us__"]'):
        chave = el["data-test-id"].replace("about-us__", "")
        if chave == "description":
            continue
        dd = el.select_one("dd")
        info[chave] = _texto(dd) if dd else _texto(el)
    if info.get("website"):
        # o texto do link vem com "Link externo para <empresa>" grudado
        info["website"] = re.sub(r"\s*Link externo para.*$|\s*External link for.*$", "", info["website"]).strip()
    if info.get("slogan") and info["slogan"] == info.get("industry"):
        info["slogan"] = None

    posts: list[dict[str, Any]] = []
    org: dict[str, Any] = {}
    for script in sopa.select('script[type="application/ld+json"]'):
        try:
            dados = json.loads(script.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        grafo = dados.get("@graph", [dados]) if isinstance(dados, dict) else dados
        for item in grafo:
            if not isinstance(item, dict):
                continue
            if item.get("@type") == "SocialMediaPosting":
                curtidas = comentarios = None
                stats = item.get("interactionStatistic") or []
                if isinstance(stats, dict):
                    stats = [stats]
                for s in stats:
                    tipo = str(s.get("interactionType", ""))
                    if "Like" in tipo:
                        curtidas = s.get("userInteractionCount")
                    elif "Comment" in tipo:
                        comentarios = s.get("userInteractionCount")
                posts.append(
                    {
                        "data": item.get("datePublished"),
                        "texto": (item.get("text") or "").strip(),
                        "url": item.get("mainEntityOfPage") or item.get("url"),
                        "curtidas": curtidas,
                        "comentarios": comentarios,
                    }
                )
            elif item.get("@type") == "Organization":
                org = item
    if org:
        info["nome"] = info.get("nome") or org.get("name")
        info["sobre"] = info.get("sobre") or org.get("description")
        n = org.get("numberOfEmployees")
        if isinstance(n, dict):
            info["funcionarios_no_linkedin"] = n.get("value")
        end = org.get("address") or {}
        if isinstance(end, dict) and not info.get("headquarters"):
            info["headquarters"] = ", ".join(
                x for x in [end.get("addressLocality"), end.get("addressRegion"), end.get("addressCountry")] if x
            )
        logo = org.get("logo")
        if isinstance(logo, dict):
            info["logo"] = logo.get("contentUrl")
    posts.sort(key=lambda p: p.get("data") or "", reverse=True)
    info["posts"] = posts

    pessoas: dict[str, dict[str, Any]] = {}
    for a in sopa.select('a[href*="trk=org-employees"]'):
        href = a.get("href", "")
        if "/in/" not in href:
            continue
        perfil = href.split("?")[0]
        nome = _texto(a.select_one("h3"))
        if not nome or perfil in pessoas:
            continue
        pessoas[perfil] = {"nome": nome, "cargo": _texto(a.select_one("h4")), "perfil": perfil, "fonte": "LinkedIn"}
    info["funcionarios"] = list(pessoas.values())

    semelhantes = []
    for a in sopa.select('a[href*="trk=similar-pages"]'):
        nome = _texto(a.select_one("h3"))
        if nome:
            semelhantes.append({"nome": nome, "url": a.get("href", "").split("?")[0]})
    info["semelhantes"] = semelhantes[:8]
    return info


def empresa(slug: str) -> dict[str, Any]:
    html = rede.baixar(f"{BASE}/company/{slug}")
    return parse_empresa(html, slug)


def eh_linkedin(url: str) -> bool:
    return "linkedin.com" in (urlparse(url).hostname or "")
