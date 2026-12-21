"""Linguagens e tecnologias citadas numa vaga, para o filtro da tela.

Reaproveita os padrões de app/termos.py (os mesmos da aderência), mas só os que são tecnologia de fato:
"Metodologias ágeis", "Inglês" ou "Relatórios" não entram no filtro. Os termos extras daqui servem só
para filtrar e não mexem na nota de aderência.
"""
from __future__ import annotations

import re

from . import termos

DO_DICIONARIO = [
    "TypeScript", "JavaScript", "Node.js", "React", "React Native", "Expo", "Next.js", "Vue.js", "Angular",
    "NestJS", "Express", "Python", "Django", "FastAPI", "Flask", "Java", "Spring", "Kotlin", "Swift", "Flutter",
    "Go", "C#", ".NET", "PHP", "Laravel", "Ruby", "C++", "Rust", "SQL", "PostgreSQL", "MySQL", "SQL Server",
    "Oracle", "MongoDB", "Redis", "Elasticsearch", "Kafka", "RabbitMQ", "Supabase", "Firebase", "Docker",
    "Kubernetes", "Jenkins", "GitHub Actions", "CI/CD", "Terraform", "AWS", "GCP", "Azure", "Linux", "GraphQL",
    "gRPC", "HTML", "CSS", "Tailwind", "Jest", "Cypress", "Playwright", "TOTVS Protheus", "ERP", "Power BI",
    "Figma",
]

EXTRAS: dict[str, list[str]] = {
    "AdvPL": [r"\badvpl\b", r"\btlpp\b"],
    "Delphi": [r"\bdelphi\b"],
    "SAP": [r"\bsap\b"],
    "Salesforce": [r"\bsalesforce\b"],
    "COBOL": [r"\bcobol\b"],
    "VB / VBA": [r"\bvb\.?net\b", r"\bvba\b", r"\bvisual basic\b"],
    "Dart": [r"\bdart\b"],
    "Scala": [r"\bscala\b"],
    "Elixir": [r"\belixir\b"],
    "jQuery": [r"\bjquery\b"],
    "WordPress": [r"\bwordpress\b"],
    "Android": [r"\bandroid\b"],
    "iOS": [r"(?-i:\biOS\b)"],
    "Excel": [r"\bexcel\b"],
    "IA / LLM": [r"intelig[êe]ncia artificial", r"\bllms?\b", r"machine learning", r"(?-i:\bIA\b)", r"(?-i:\bAI\b)"],
}

_PADROES = [(nome, termos.padroes(nome)) for nome in DO_DICIONARIO] + [
    (nome, [re.compile(p, re.IGNORECASE) for p in pads]) for nome, pads in EXTRAS.items()]


_FRASE_RH = re.compile(r"[^.\n]*(hiring|recruit|recrutamento|processo seletivo|sele[çc][ãa]o de candidat)[^.\n]*", re.I)


def encontrar(*textos: str | None) -> list[str]:
    """Tecnologias citadas no título e no texto da vaga, na ordem do dicionário."""
    texto = "\n".join(t for t in textos if t)
    if not texto:
        return []
    # Aviso padrão de RH ("we may use AI tools in the hiring process") não quer dizer vaga com IA.
    sem_rh = _FRASE_RH.sub(" ", texto)
    achadas = [nome for nome, pads in _PADROES if any(p.search(sem_rh if nome == "IA / LLM" else texto) for p in pads)]
    # "React Native" sozinho não quer dizer React web (mesma regra de termos.encontrar).
    if "React Native" in achadas and "React" in achadas and not re.search(r"\breact\b(?![\s-]*native)", texto, re.I):
        achadas.remove("React")
    return achadas
