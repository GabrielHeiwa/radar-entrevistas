"""Dicionário de termos técnicos e de negócio que o app procura nas vagas e no perfil.

Cada termo tem um nome padrão e os padrões (regex, sem diferenciar maiúsculas) que o encontram.
Para acrescentar um termo, basta incluir uma linha aqui.
"""
from __future__ import annotations

import re

TERMOS: dict[str, list[str]] = {
    "TypeScript": [r"\btypescript\b"],
    "JavaScript": [r"\bjavascript\b", r"\bes6\b"],
    "Node.js": [r"\bnode\.?js\b", r"\bnode\b(?!\s*red)"],
    "React": [r"\breact(?:\.?js)?\b(?![\s-]*native)"],
    "React Native": [r"\breact[\s-]*native\b"],
    "Expo": [r"\bexpo\b"],
    "Next.js": [r"\bnext\.?js\b"],
    "Vue.js": [r"\bvue(?:\.?js)?\b"],
    "Angular": [r"\bangular\b"],
    "NestJS": [r"\bnest\.?js\b"],
    "Express": [r"\bexpress(?:\.?js)?\b"],
    "Python": [r"\bpython\b"],
    "Django": [r"\bdjango\b"],
    "FastAPI": [r"\bfastapi\b"],
    "Flask": [r"\bflask\b"],
    "Java": [r"\bjava\b(?!\s*script)"],
    "Spring": [r"\bspring(?:\s*boot)?\b"],
    "Kotlin": [r"\bkotlin\b"],
    "Swift": [r"\bswift\b"],
    "Flutter": [r"\bflutter\b"],
    "Go": [r"\bgolang\b"],
    "C#": [r"(?<!\w)c#"],
    ".NET": [r"\.net\b", r"\bdotnet\b"],
    "PHP": [r"\bphp\b"],
    "Laravel": [r"\blaravel\b"],
    "Ruby": [r"\bruby\b"],
    "C++": [r"(?<!\w)c\+\+"],
    "Rust": [r"\brust\b"],
    "SQL": [r"\bsql\b(?!\s*server)"],
    "PostgreSQL": [r"\bpostgre(?:s|sql)\b"],
    "MySQL": [r"\bmysql\b"],
    "SQL Server": [r"\bsql\s*server\b", r"\bmssql\b"],
    "Oracle": [r"\boracle\b"],
    "MongoDB": [r"\bmongo(?:db)?\b"],
    "Redis": [r"\bredis\b"],
    "NoSQL": [r"\bnosql\b"],
    "Elasticsearch": [r"\belastic\s*search\b"],
    "Kafka": [r"\bkafka\b"],
    "RabbitMQ": [r"\brabbit\s*mq\b"],
    "Supabase": [r"\bsupabase\b"],
    "Firebase": [r"\bfirebase\b"],
    "Docker": [r"\bdocker\b"],
    "Docker Swarm": [r"\bdocker\s*swarm\b", r"\bswarm\b"],
    "Kubernetes": [r"\bkubernetes\b", r"\bk8s\b"],
    "Jenkins": [r"\bjenkins\b"],
    "GitHub Actions": [r"\bgithub\s*actions\b"],
    "CI/CD": [r"\bci\s*/\s*cd\b", r"integra[çc][ãa]o cont[ií]nua", r"continuous integration"],
    "Terraform": [r"\bterraform\b"],
    "AWS": [r"\baws\b", r"amazon web services"],
    "GCP": [r"\bgcp\b", r"google cloud"],
    "Azure": [r"\bazure\b"],
    "Linux": [r"\blinux\b"],
    "Git": [r"\bgit\b(?!hub|lab)"],
    "Microsserviços": [r"\bmicro-?s?servi[çc]os?\b", r"\bmicro-?services?\b"],
    "APIs REST": [r"\brest(?:ful)?\b", r"\bapis?\b"],
    "GraphQL": [r"\bgraphql\b"],
    "gRPC": [r"\bgrpc\b"],
    "WebSocket": [r"\bweb\s*sockets?\b"],
    "HTML": [r"\bhtml5?\b"],
    "CSS": [r"\bcss3?\b"],
    "Tailwind": [r"\btailwind\b"],
    "Testes automatizados": [r"\btestes?\s+(?:automatizados?|unit[aá]rios?|de\s+unidade|de\s+integra[çc][ãa]o|de\s+ponta\s+a\s+ponta)\b",
                             r"\be2e\b", r"\bend[\s-]to[\s-]end\s+tests?\b",
                             r"\b(?:unit|integration|automated)\s+tests?\b", r"\btesting\b"],
    "Jest": [r"\bjest\b"],
    "Vitest": [r"\bvitest\b"],
    "TDD": [r"\btdd\b"],
    "Cypress": [r"\bcypress\b"],
    "Playwright": [r"\bplaywright\b"],
    "Metodologias ágeis": [r"\b[áa]geis\b", r"\b[áa]gil\b", r"\bagile\b", r"\bscrum\b", r"\bkanban\b"],
    "Jira": [r"\bjira\b"],
    "ERP": [r"\berp\b"],
    "TOTVS Protheus": [r"\btotvs\b", r"\bprotheus\b"],
    "BPM / workflow": [r"\bbpm\b", r"\bworkflows?\b"],
    "Relatórios / PDF": [r"\brelat[óo]rios?\b", r"\breports?\b", r"\bpdf\b"],
    "Power BI": [r"\bpower\s*bi\b"],
    "Inteligência artificial": [r"intelig[êe]ncia artificial", r"\bia\b", r"\bai\b", r"\bllms?\b", r"machine learning"],
    "Figma": [r"\bfigma\b"],
    "Google Analytics": [r"google analytics"],
    "Mobile": [r"\bmobile\b", r"\bandroid\b", r"\bios\b"],
    # "testes de integração" é teste, não integração entre sistemas.
    "Integrações": [r"(?<!teste de )(?<!testes de )(?<!unidade e de )(?<!rios e de )\bintegra[çc](?:ão|ões)\b", r"\bintegrations?\b(?!\s+tests?)"],
    "Levantamento de requisitos": [r"levantamento de requisitos", r"requirements?\s+gathering", r"\brequisitos de neg[óo]cio"],
    "Histórias de usuário": [r"hist[óo]rias? de usu[áa]rio", r"user stor(?:y|ies)"],
    "Inglês": [r"\bingl[êe]s\b", r"\benglish\b"],
}

# Ter um termo da direita comprova o da esquerda (ex.: quem usa PostgreSQL usa SQL).
# Só relações certas; nada de "parecido" (Express não comprova NestJS, por exemplo).
IMPLICA: dict[str, list[str]] = {
    "SQL": ["PostgreSQL", "MySQL", "SQL Server", "Oracle"],
    "CI/CD": ["Jenkins", "GitHub Actions"],
    "JavaScript": ["TypeScript"],
    "NoSQL": ["MongoDB", "Redis", "Firebase"],
    "Docker": ["Docker Swarm"],
}

_COMPILADOS = {nome: [re.compile(p, re.IGNORECASE) for p in pads] for nome, pads in TERMOS.items()}


def encontrar(texto: str) -> dict[str, str]:
    """Devolve {termo padrão: grafia encontrada no texto} para cada termo presente."""
    achados: dict[str, str] = {}
    for nome, pads in _COMPILADOS.items():
        for p in pads:
            m = p.search(texto)
            if m:
                achados[nome] = m.group(0)
                break
    # Termos mais específicos escondem os genéricos que só apareceram por causa deles.
    if "React Native" in achados and "React" in achados and not re.search(
        r"\breact\b(?![\s-]*native)", texto, re.IGNORECASE
    ):
        achados.pop("React")
    return achados


def contar(texto: str, termos: set[str]) -> int:
    return sum(1 for nome in termos if any(p.search(texto) for p in _COMPILADOS.get(nome, [])))


def padroes(nome: str) -> list[re.Pattern]:
    return _COMPILADOS.get(nome, [])
