"""Fontes públicas da web sem chave de API: Google Notícias (RSS), Wikipédia e links de busca prontos.

Buscadores comuns (Bing, DuckDuckGo) bloqueiam ou devolvem resultados genéricos para programas,
então para avaliações e funcionários o app monta links que você abre no seu navegador.
"""
from __future__ import annotations

import json
import re
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote, quote_plus, urlparse

from bs4 import BeautifulSoup

from . import rede

UA_WIKI = {"User-Agent": "radar-entrevistas/1.0 (uso pessoal; app local)"}


def parse_noticias(xml: str) -> list[dict[str, Any]]:
    sopa = BeautifulSoup(xml, "xml")
    itens = []
    for item in sopa.find_all("item"):
        titulo = (item.title.get_text(strip=True) if item.title else "").strip()
        fonte = item.source.get_text(strip=True) if item.source else ""
        while fonte and titulo.endswith(f" - {fonte}"):
            titulo = titulo[: -len(fonte) - 3].strip()
        data = ""
        if item.pubDate:
            try:
                data = parsedate_to_datetime(item.pubDate.get_text(strip=True)).date().isoformat()
            except (TypeError, ValueError):
                data = ""
        link = item.link.get_text(strip=True) if item.link else ""
        if not titulo or not link:
            continue
        itens.append({"titulo": titulo, "url": link, "site": fonte, "data": data, "trecho": ""})
    itens.sort(key=lambda i: i["data"], reverse=True)
    return itens


def noticias(consulta: str, quantidade: int = 12) -> list[dict[str, Any]]:
    xml = rede.baixar(
        "https://news.google.com/rss/search",
        params={"q": consulta, "hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"},
        intervalo=1.0,
    )
    return parse_noticias(xml)[:quantidade]


def _normalizar(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", t.lower())


def wikipedia(empresa: str) -> dict[str, Any] | None:
    """Resumo do verbete da empresa (português, senão inglês). Só aceita título que contenha o nome."""
    alvo = _normalizar(empresa)
    if not alvo:
        return None
    for lang in ("pt", "en"):
        base = f"https://{lang}.wikipedia.org"
        busca = rede.baixar(
            f"{base}/w/api.php",
            params={"action": "query", "list": "search", "srsearch": empresa, "format": "json", "srlimit": "5"},
            cabecalhos=UA_WIKI,
            intervalo=0.5,
        )
        titulos = [r["title"] for r in json.loads(busca).get("query", {}).get("search", [])]
        titulo = next((t for t in titulos if _normalizar(t).startswith(alvo)), None)
        if not titulo:
            continue
        resumo = json.loads(
            rede.baixar(f"{base}/api/rest_v1/page/summary/{quote(titulo.replace(' ', '_'), safe='')}",
                        cabecalhos=UA_WIKI, intervalo=0.5)
        )
        texto = (resumo.get("extract") or "").strip()
        if not texto or resumo.get("type") == "disambiguation":
            continue
        return {
            "titulo": resumo.get("title") or titulo,
            "texto": texto,
            "url": (resumo.get("content_urls") or {}).get("desktop", {}).get("page") or f"{base}/wiki/{titulo}",
            "idioma": lang,
        }
    return None


def links_avaliacoes(empresa: str) -> list[dict[str, str]]:
    q = quote_plus(empresa)
    return [
        {"titulo": "Glassdoor: avaliações de funcionários", "url": f"https://www.glassdoor.com.br/Reviews/index.htm?keyword={q}"},
        {"titulo": "Reclame Aqui: reputação com clientes", "url": f"https://www.reclameaqui.com.br/busca/?q={q}"},
        {"titulo": "Indeed: avaliações e salários", "url": f"https://br.indeed.com/companies/search?q={q}"},
        {"titulo": "Google: entrevistas relatadas no Glassdoor",
         "url": "https://www.google.com/search?q=" + quote_plus(f'"{empresa}" entrevista site:glassdoor.com.br')},
    ]


def links_pessoas(empresa: str, slug: str | None, cargo: str | None) -> list[dict[str, str]]:
    links = []
    if slug:
        links.append({"titulo": "LinkedIn: pessoas da empresa (precisa estar logado)",
                      "url": f"https://www.linkedin.com/company/{quote_plus(slug)}/people/"})
    termos = f'site:linkedin.com/in "{empresa}"'
    if cargo:
        links.append({"titulo": f"Google: perfis com cargo parecido ({cargo})",
                      "url": "https://www.google.com/search?q=" + quote_plus(f'{termos} "{cargo}"')})
    links += [
        {"titulo": "Google: recrutadores da empresa",
         "url": "https://www.google.com/search?q=" + quote_plus(f"{termos} (recrutador OR recruiter OR \"talent acquisition\")")},
        {"titulo": "Google: líderes de tecnologia",
         "url": "https://www.google.com/search?q=" + quote_plus(f"{termos} (\"tech lead\" OR gerente OR head OR manager)")},
    ]
    return links


def site(url: str | None) -> str:
    return (urlparse(url or "").hostname or "").removeprefix("www.")
