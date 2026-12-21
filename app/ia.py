"""IA opcional. Ordem: ANTHROPIC_API_KEY, OPENAI_API_KEY (+ OPENAI_MODEL), LLM_CLI=claude.

Sem nenhuma configurada, `disponivel()` devolve None e o app usa só os geradores locais.
"""
from __future__ import annotations

import shutil
import subprocess

import httpx

from . import config


class ErroIA(RuntimeError):
    pass


def disponivel() -> str | None:
    if config.ANTHROPIC_API_KEY:
        return f"Anthropic ({config.ANTHROPIC_MODEL})"
    if config.OPENAI_API_KEY and config.OPENAI_MODEL:
        return f"OpenAI ({config.OPENAI_MODEL})"
    if config.LLM_CLI and shutil.which(config.LLM_CLI):
        return f"CLI ({config.LLM_CLI})"
    return None


def gerar(sistema: str, pedido: str, max_tokens: int = 4000) -> str:
    if config.ANTHROPIC_API_KEY:
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": config.ANTHROPIC_API_KEY,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": config.ANTHROPIC_MODEL,
                "max_tokens": max_tokens,
                "system": sistema,
                "messages": [{"role": "user", "content": pedido}],
            },
            timeout=180,
        )
        if r.status_code != 200:
            raise ErroIA(f"Anthropic respondeu {r.status_code}: {r.text[:300]}")
        return "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")

    if config.OPENAI_API_KEY and config.OPENAI_MODEL:
        r = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
            json={
                "model": config.OPENAI_MODEL,
                "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": pedido}],
            },
            timeout=180,
        )
        if r.status_code != 200:
            raise ErroIA(f"OpenAI respondeu {r.status_code}: {r.text[:300]}")
        return r.json()["choices"][0]["message"]["content"]

    if config.LLM_CLI and shutil.which(config.LLM_CLI):
        try:
            p = subprocess.run(
                [config.LLM_CLI, "-p", "--tools", "", "--strict-mcp-config", "--no-session-persistence",
                 "--system-prompt", sistema],
                input=pedido, capture_output=True, text=True, timeout=300,
            )
        except subprocess.TimeoutExpired as e:
            raise ErroIA("A IA demorou demais para responder") from e
        if p.returncode != 0 or not p.stdout.strip():
            raise ErroIA(f"CLI falhou: {(p.stderr or p.stdout)[:300]}")
        return p.stdout

    raise ErroIA("Nenhuma IA configurada")
