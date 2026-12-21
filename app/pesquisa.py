"""Pesquisa da empresa: LinkedIn (sobre, posts, funcionários) + Wikipédia + Google Notícias + links prontos."""
from __future__ import annotations

import re
from typing import Any

from . import busca_web, ia, linkedin, navegador, rede


def _tentar(func, *args, erros: list[str], rotulo: str, **kw):
    try:
        return func(*args, **kw)
    except (rede.ErroRede, navegador.ErroNavegador) as e:
        erros.append(f"{rotulo}: {e}")
    except Exception as e:  # noqa: BLE001 - uma fonte falhar não derruba a pesquisa inteira
        erros.append(f"{rotulo}: {type(e).__name__}: {e}")
    return None


def pesquisar(empresa: str, slug: str | None = None, cargo: str | None = None) -> dict[str, Any]:
    erros: list[str] = []
    dados: dict[str, Any] = {"empresa": empresa, "slug": slug}

    li = _tentar(linkedin.empresa, slug, erros=erros, rotulo="LinkedIn (página da empresa)") if slug else None
    dados["linkedin"] = li or {}

    nome = (dados["linkedin"].get("nome") or empresa).strip()
    dados["wikipedia"] = _tentar(busca_web.wikipedia, nome, erros=erros, rotulo="Wikipédia")
    dados["noticias"] = _tentar(busca_web.noticias, f'"{nome}"', erros=erros, rotulo="Notícias") or []
    dados["avaliacoes_noticias"] = (
        _tentar(busca_web.noticias, f'"{nome}" (glassdoor OR "reclame aqui" OR "great place to work" OR demissões OR layoffs)',
                8, erros=erros, rotulo="Notícias sobre ambiente") or []
    )
    vistas = {n["url"] for n in dados["noticias"]}
    dados["avaliacoes_noticias"] = [n for n in dados["avaliacoes_noticias"] if n["url"] not in vistas]
    dados["links_avaliacoes"] = busca_web.links_avaliacoes(nome)
    dados["links_pessoas"] = busca_web.links_pessoas(nome, slug, cargo)
    # Com o LinkedIn conectado no navegador do app: pessoas da empresa no Brasil, por grupo.
    dados["linkedin_logado"] = bool(slug) and navegador.sessao_linkedin()
    logados = []
    if dados["linkedin_logado"]:
        logados = _tentar(navegador.linkedin_pessoas, slug, navegador.grupos_padrao(cargo),
                          erros=erros, rotulo="LinkedIn (pessoas, logado)") or []
    vistos = set()
    funcionarios = []
    for p in logados + (dados["linkedin"].get("funcionarios") or []):
        if p["perfil"] in vistos:
            continue
        vistos.add(p["perfil"])
        funcionarios.append(p)
    dados["funcionarios"] = funcionarios
    dados["erros"] = erros
    return dados


SISTEMA_RESUMO = """Você prepara um candidato para uma entrevista de emprego. Use só os dados fornecidos
(não invente números, nomes ou fatos; se algo não estiver nos dados, diga que não encontrou).
Responda em português, em Markdown, com as seções:
## Em uma frase
## O que a empresa faz e momento atual
## Assuntos recentes (posts e notícias)
## Cultura e ambiente (o que as avaliações sugerem)
## Como conectar a minha experiência à empresa
## Perguntas inteligentes para fazer ao entrevistador
## Perguntas que provavelmente vão me fazer"""


def resumo_local(dados: dict[str, Any], vaga: dict[str, Any] | None = None) -> str:
    li = dados.get("linkedin") or {}
    linhas = [f"## {li.get('nome') or dados['empresa']}"]
    if li.get("slogan"):
        linhas.append(f"_{li['slogan']}_")
    fatos = [
        ("Setor", li.get("industry")), ("Tamanho", li.get("size")), ("Sede", li.get("headquarters")),
        ("Fundação", li.get("founded")), ("Site", li.get("website")), ("Tipo", li.get("organization-type")),
        ("No LinkedIn", f"{li['funcionarios_no_linkedin']} pessoas" if li.get("funcionarios_no_linkedin") else None),
    ]
    linhas += [f"- **{k}:** {v}" for k, v in fatos if v]
    if li.get("sobre"):
        linhas += ["", li["sobre"][:900] + ("…" if len(li["sobre"]) > 900 else "")]
    wiki = dados.get("wikipedia")
    if wiki:
        linhas += ["", f"**Na Wikipédia:** {wiki['texto'][:700]}" + ("…" if len(wiki["texto"]) > 700 else "")]
    posts = li.get("posts") or []
    if posts:
        linhas += ["", "### Assuntos dos posts recentes"]
        for p in posts[:5]:
            primeira = re.split(r"(?<=[.!?])\s|\n", p["texto"].strip(), maxsplit=1)[0][:180]
            linhas.append(f"- {(p.get('data') or '')[:10]}: {primeira}")
    noticias = dados.get("noticias") or []
    if noticias:
        linhas += ["", "### Manchetes recentes"]
        linhas += [f"- {n['data']}: {n['titulo']} ({n['site']})" for n in noticias[:5]]
    linhas += [
        "",
        "### Perguntas para levar à entrevista (modelo)",
        "- Como o time que vou integrar está organizado e como mede sucesso nos primeiros 90 dias?",
        "- Qual o maior desafio técnico do time hoje?",
        "- Como é o processo de deploy, revisão de código e plantão?",
    ]
    if posts or noticias:
        linhas.append("- (Cite um post ou manchete acima e pergunte como aquilo afeta o dia a dia do time.)")
    return "\n".join(linhas) + "\n"


def resumo(dados: dict[str, Any], vaga: dict[str, Any] | None = None, perfil_txt: str = "") -> tuple[str, str]:
    """Devolve (texto, origem). Usa IA se houver; senão monta um resumo local."""
    if ia.disponivel():
        li = dados.get("linkedin") or {}
        partes = [
            f"EMPRESA: {dados['empresa']}",
            f"VAGA: {vaga.get('titulo') if vaga else ''}\n{(vaga or {}).get('descricao', '')[:4000]}",
            "LINKEDIN (sobre): " + str({k: v for k, v in li.items() if k not in ('posts', 'funcionarios')})[:3000],
            "POSTS RECENTES:\n" + "\n---\n".join(f"{p.get('data')}: {p['texto'][:600]}" for p in (li.get("posts") or [])[:8]),
            "WIKIPÉDIA: " + ((dados.get("wikipedia") or {}).get("texto") or "não encontrado"),
            "NOTÍCIAS (data, fonte, título):\n" + "\n".join(
                f"- {r['data']} {r['site']}: {r['titulo']}" for r in dados.get("noticias", [])[:12]),
            "NOTÍCIAS SOBRE AMBIENTE DE TRABALHO:\n" + "\n".join(
                f"- {r['data']} {r['site']}: {r['titulo']}" for r in dados.get("avaliacoes_noticias", [])[:8]),
            "MEU PERFIL:\n" + perfil_txt[:6000],
        ]
        try:
            return ia.gerar(SISTEMA_RESUMO, "\n\n".join(partes), max_tokens=3000), ia.disponivel() or "ia"
        except ia.ErroIA:
            pass
    return resumo_local(dados, vaga), "local"
