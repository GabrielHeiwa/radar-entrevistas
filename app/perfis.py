"""Perfis de busca: o mesmo profissional procurando tipos de vaga diferentes.

Cada perfil (ex.: "Desenvolvedor Full-Stack", "Analista de Sistemas") tem as próprias buscas e um currículo
base. A experiência continua uma só, em perfil/experiencias.md: o foco do perfil só escolhe o que entra e em
que ordem. Nada que não esteja lá aparece no currículo.
"""
from __future__ import annotations

import re
import subprocess
import unicodedata
from datetime import date, datetime
from typing import Any

from . import config, curriculo, linkedin, termos

CAMPOS_BUSCA = ("q", "local", "modalidade", "periodo", "nivel")


# ---------------------------------------------------------------- buscas salvas
def limpar_buscas(buscas: Any) -> list[dict[str, str]]:
    """Aceita textos soltos ou dicionários; devolve buscas válidas, sem repetir."""
    saida: list[dict[str, str]] = []
    vistos: set[tuple[str, ...]] = set()
    for b in buscas if isinstance(buscas, list) else []:
        if isinstance(b, str):
            b = {"q": b}
        if not isinstance(b, dict):
            continue
        q = re.sub(r"\s+", " ", str(b.get("q") or "")).strip()[:120]
        if not q:
            continue
        nova = {"q": q}
        local = re.sub(r"\s+", " ", str(b.get("local") or "")).strip()[:80]
        if local and local.casefold() != "brasil":
            nova["local"] = local
        for campo, validos in (("modalidade", linkedin.MODALIDADES), ("periodo", linkedin.PERIODOS), ("nivel", linkedin.NIVEIS)):
            if b.get(campo) in validos:
                nova[campo] = b[campo]
        chave = tuple(nova.get(c, "").casefold() for c in CAMPOS_BUSCA)
        if chave not in vistos:
            vistos.add(chave)
            saida.append(nova)
    return saida


# ---------------------------------------------------------------- qual perfil combina com uma vaga
_SINONIMOS = [
    (r"\bfull[\s-]*stack\b", "full stack"),
    (r"\bdes\w*volvedor(?:a|es)?\b|\bdevelopers?\b|\bprogramador(?:a|es)?\b|\bengenheir[oa] de software\b|\bsoftware engineers?\b|\bdev\b", "desenvolvedor"),
    (r"\banalysts?\b", "analista"),
    (r"\bsystems?\b", "sistemas"),
    (r"\bnode\.?js\b", "node"),
    (r"\breact\.?js\b", "react"),
]
_VAZIAS = {"para", "com", "sem", "por", "the", "and", "pleno", "senior", "junior", "vaga", "remote", "work", "remoto"}


def _palavras(texto: str) -> set[str]:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    for padrao, troca in _SINONIMOS:
        t = re.sub(padrao, troca, t)
    return {p[:8] for p in re.findall(r"[a-z]{3,}", t) if p not in _VAZIAS}


def _palavras_do_perfil(p: dict[str, Any]) -> set[str]:
    return _palavras(" ".join([p.get("nome") or "", p.get("titulo") or "", *(b.get("q", "") for b in p.get("buscas") or [])]))


def sugerir(titulo: str | None, perfis: list[dict[str, Any]]) -> int | None:
    """O perfil cujo nome e buscas mais parecem com o título da vaga. Empate ou nada em comum: nenhum."""
    alvo = _palavras(titulo or "")
    notas = sorted(((len(alvo & _palavras_do_perfil(p)), p["id"]) for p in perfis), reverse=True)
    if not notas or notas[0][0] == 0 or (len(notas) > 1 and notas[0][0] == notas[1][0]):
        return None
    return notas[0][1]


# ---------------------------------------------------------------- currículo base do perfil
def vaga_do_perfil(p: dict[str, Any]) -> dict[str, Any]:
    """O perfil visto como uma "vaga" para o gerador: o título e o foco dizem o que priorizar."""
    titulo = (p.get("titulo") or p.get("nome") or "").strip()
    return {"titulo": titulo, "titulo_cv": titulo, "descricao": p.get("foco") or "", "empresa": p.get("nome"), "base": True}


def nao_reconhecidos(foco: str | None) -> list[str]:
    """Pedaços do foco que o gerador não conhece: não mudam a ordem do currículo, e a tela avisa."""
    pedacos = [x.strip() for x in re.split(r"[,;\n]+", foco or "") if x.strip()]
    return [x for x in pedacos if not termos.encontrar(x)]


def analise_base(p: dict[str, Any], a: dict[str, Any], montagem: dict[str, list[str]]) -> str:
    entrou, total = montagem["itens"]
    partes = [
        f"# Currículo base — {p.get('nome')}",
        "",
        f"- Data: {date.today().isoformat()}",
        f"- Título no topo: {p.get('titulo') or p.get('nome')}",
        f"- Foco do perfil: {p.get('foco') or '(vazio: o currículo sai sem prioridade)'}",
        "",
        "## Termos do foco com evidência no seu perfil",
        *([f"- **{x['grafia']}**: {x['evidencia']}" for x in a["tenho"]] or ["- Nenhum termo reconhecido no foco."]),
        "",
        "## Termos do foco sem evidência",
        *([f"- **{x['grafia']}**: ficou de fora. Se você tem experiência, registre em `perfil/experiencias.md` e gere de novo."
           for x in a["faltam"]] or ["- Nenhum."]),
        "",
        "## Termos do foco que o Radar não reconhece",
        *([f"- **{x}**: não mudou a ordem do currículo (o gerador só prioriza habilidades que ele conhece)."
           for x in nao_reconhecidos(p.get("foco"))] or ["- Nenhum."]),
        "",
        "## O que entrou",
        f"- Entraram {entrou} dos {total} itens do seu perfil, escolhidos pelo foco. O perfil continua completo; nada foi apagado.",
    ]
    for rotulo, chave in [("Projetos em destaque", "destaques"), ("Projetos só citados ou fora desta versão", "projetos_fora"),
                          ("Cargos antigos resumidos em uma linha", "resumidos")]:
        if montagem[chave]:
            partes.append(f"- {rotulo}: {'; '.join(montagem[chave])}.")
    partes.append("- Para uma vaga específica, gere o currículo na ficha da vaga: ele usa a descrição dela.")
    return "\n".join(partes) + "\n"


def gerar_base(p: dict[str, Any]) -> dict[str, Any]:
    """Currículo base do perfil, só com o gerador local (seleciona e ordena; não escreve nada novo)."""
    perfil = curriculo.carregar_perfil()
    vaga = vaga_do_perfil(p)
    a = curriculo.analisar(vaga, perfil)
    texto, montagem = curriculo.montar_ate_caber(vaga, perfil, a)
    return {"markdown": texto, "analise": analise_base(p, a, montagem), "lacunas": [x["grafia"] for x in a["faltam"]],
            "ignorados": nao_reconhecidos(p.get("foco"))}


def arquivos(p: dict[str, Any]) -> dict[str, Any]:
    base = config.PASTA_CURRICULOS / f"perfil-{p['id']}_{curriculo.slug(p.get('nome') or 'perfil')}"
    return {"md": base.with_suffix(".md"), "html": base.with_suffix(".html"), "pdf": base.with_suffix(".pdf")}


def salvar_arquivos(p: dict[str, Any], cv_md: str) -> dict[str, Any]:
    arqs = arquivos(p)
    config.PASTA_CURRICULOS.mkdir(parents=True, exist_ok=True)
    arqs["md"].write_text(cv_md, encoding="utf-8")
    html = curriculo.html_curriculo(cv_md, f"Currículo — {p.get('nome')}")
    arqs["html"].write_text(html, encoding="utf-8")
    pdf_ok = False
    try:
        pdf_ok = curriculo.gerar_pdf(html, arqs["pdf"])
    except (OSError, subprocess.SubprocessError):
        pdf_ok = False
    return {"arquivo": str(arqs["md"]), "pdf": str(arqs["pdf"]) if pdf_ok else None}


def para_tela(p: dict[str, Any]) -> dict[str, Any]:
    """O que a tela precisa saber do perfil (sem o texto inteiro do currículo)."""
    p = dict(p)
    cv = p.pop("curriculo", "") or ""
    p.pop("curriculo_analise", None)
    p["tem_curriculo"] = bool(cv.strip())
    p["tem_pdf"] = p["tem_curriculo"] and arquivos(p)["pdf"].exists()
    # A base de experiências mudou depois do currículo: vale gerar de novo.
    p["desatualizado"] = False
    if p["tem_curriculo"] and p.get("curriculo_em") and config.PERFIL.exists():
        mudou_em = datetime.fromtimestamp(config.PERFIL.stat().st_mtime).replace(microsecond=0)  # a data salva não tem frações de segundo
        p["desatualizado"] = mudou_em > datetime.fromisoformat(p["curriculo_em"])
    return p
