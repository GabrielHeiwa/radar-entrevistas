"""Configuração lida do ambiente (ou do arquivo .env na raiz do projeto)."""
from __future__ import annotations

import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _carregar_env() -> None:
    arq = RAIZ / ".env"
    if not arq.exists():
        return
    for linha in arq.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        os.environ.setdefault(chave.strip(), valor.strip().strip('"').strip("'"))


_carregar_env()

DADOS = Path(os.environ.get("RADAR_DADOS", RAIZ / "data"))
DADOS.mkdir(parents=True, exist_ok=True)
BANCO = DADOS / "radar.db"

# Pasta "carreira" com perfil/experiencias.md (fonte da verdade) e vagas/
CARREIRA = Path(os.environ.get("CARREIRA_DIR", Path.home() / "carreira")).expanduser()
PERFIL = CARREIRA / "perfil" / "experiencias.md"
PASTA_VAGAS = CARREIRA / "vagas"
PASTA_CURRICULOS = CARREIRA / "curriculos"  # currículo base de cada perfil de busca

# IA (opcional). Sem nenhuma, o app usa o gerador local, que só seleciona e reordena o perfil.
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "")
LLM_CLI = os.environ.get("LLM_CLI", "")  # ex.: "claude" para usar o Claude Code já logado

# Intervalo mínimo entre pedidos ao LinkedIn (segundos), para não ser bloqueado.
INTERVALO_LINKEDIN = float(os.environ.get("INTERVALO_LINKEDIN", "2.0"))
