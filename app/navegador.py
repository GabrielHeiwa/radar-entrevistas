"""Navegador próprio do app (Playwright) com perfil persistente, para o que exige login.

Fluxo:
1. O usuário clica em "Conectar LinkedIn": abre uma janela visível do Chromium na tela de login.
2. O usuário entra com a própria conta. A sessão fica salva em data/navegador (fora do git).
3. A janela fecha sozinha quando o login é detectado (ou quando o usuário fecha).
4. A pesquisa da empresa usa a mesma sessão, em segundo plano, para ler a aba "Pessoas"
   da página da empresa (só leitura, poucas páginas, com pausas, só quando o usuário pede).

Glassdoor e Indeed bloqueiam robôs com verificação "somente humanos"; o app não tenta contornar.
"""
from __future__ import annotations

import os
import random
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

from . import config

PERFIL = config.DADOS / "navegador"
ARQ_UA = PERFIL / "user-agent.txt"
GEO_BRASIL = "106057199"
SELETOR_CARTAO = ".org-people-profile-card__profile-card-spacing"
ARGS = ["--password-store=basic", "--disable-blink-features=AutomationControlled"]

_trava = threading.Lock()  # o perfil do Chromium só pode ser usado por um processo por vez
_janela: threading.Thread | None = None
_ultimo_erro: str | None = None


class ErroNavegador(Exception):
    pass


# ---------------- estado da sessão ----------------
def sessao_linkedin() -> bool:
    """Há cookie de sessão (li_at) válido no perfil? Lê o banco de cookies direto, sem abrir o navegador."""
    for arq in (PERFIL / "Default" / "Cookies", PERFIL / "Default" / "Network" / "Cookies"):
        if not arq.exists():
            continue
        try:
            con = sqlite3.connect(f"file:{arq}?mode=ro&immutable=1", uri=True)
            try:
                linha = con.execute(
                    "SELECT expires_utc FROM cookies WHERE name='li_at' AND host_key LIKE '%linkedin.com'"
                ).fetchone()
            finally:
                con.close()
        except sqlite3.Error:
            continue
        if linha:
            # expires_utc: microssegundos desde 1601-01-01; 0 = cookie de sessão
            expira = linha[0] / 1_000_000 - 11_644_473_600 if linha[0] else None
            return expira is None or expira > time.time()
    return False


def janela_aberta() -> bool:
    return bool(_janela and _janela.is_alive())


def status() -> dict[str, Any]:
    return {"linkedin": sessao_linkedin(), "janela": janela_aberta(), "erro": _ultimo_erro}


def _ambiente_grafico() -> None:
    # No WSL com WSLg a tela é :0 / wayland-0; o servidor pode ter sido iniciado sem essas variáveis.
    os.environ.setdefault("DISPLAY", ":0")
    if Path("/mnt/wslg/runtime-dir/wayland-0").exists():
        os.environ.setdefault("WAYLAND_DISPLAY", "wayland-0")
        os.environ.setdefault("XDG_RUNTIME_DIR", "/mnt/wslg/runtime-dir")


# ---------------- janela de login ----------------
def _logado(ctx) -> bool:
    return any(c["name"] == "li_at" for c in ctx.cookies("https://www.linkedin.com"))


def _rodar_janela(url: str, limite_s: int) -> None:
    global _ultimo_erro
    from playwright.sync_api import sync_playwright

    try:
        with _trava, sync_playwright() as p:
            PERFIL.mkdir(parents=True, exist_ok=True)
            ctx = p.chromium.launch_persistent_context(
                str(PERFIL), headless=False, locale="pt-BR", viewport=None, args=ARGS,
            )
            fechou = threading.Event()
            ctx.on("close", lambda *_: fechou.set())
            pagina = ctx.pages[0] if ctx.pages else ctx.new_page()
            pagina.goto(url)
            try:
                ARQ_UA.write_text(pagina.evaluate("navigator.userAgent"), encoding="utf-8")
            except Exception:  # noqa: BLE001
                pass
            fim = time.time() + limite_s
            ja_logado = _logado(ctx)
            while not fechou.is_set() and time.time() < fim:
                time.sleep(2)
                if fechou.is_set():
                    break
                try:
                    pronto = _logado(ctx) and not any(
                        x in pg.url for pg in ctx.pages for x in ("/login", "/checkpoint", "/uas/")
                    )
                except Exception:  # noqa: BLE001 - janela fechada no meio da checagem
                    break
                if pronto and not ja_logado:
                    time.sleep(4)  # deixa o LinkedIn terminar de gravar a sessão
                    break
            if not fechou.is_set():
                ctx.close()
        _ultimo_erro = None
    except Exception as e:  # noqa: BLE001
        _ultimo_erro = f"{type(e).__name__}: {e}"[:300]


def abrir_login(url: str = "https://www.linkedin.com/login/pt", limite_s: int = 900) -> dict[str, Any]:
    """Abre a janela visível (em segundo plano no servidor) e devolve na hora."""
    global _janela, _ultimo_erro
    if janela_aberta():
        return status()
    if _trava.locked():
        raise ErroNavegador("Uma pesquisa está usando o navegador agora. Tente de novo em alguns segundos.")
    _ambiente_grafico()
    _ultimo_erro = None
    _janela = threading.Thread(target=_rodar_janela, args=(url, limite_s), daemon=True)
    _janela.start()
    time.sleep(1.5)
    return status()


# ---------------- leitura de pessoas ----------------
JS_CARTOES = """(sel) => [...document.querySelectorAll(sel)].map(c => ({
  linhas: c.innerText.split('\\n'),
  links: [...c.querySelectorAll('a[href*="/in/"]')].map(a => ({href: a.href, texto: a.innerText.trim()})),
}))"""

_RUIDO = re.compile(
    r"^(·\s*)?\d+º?$|^·\s*\d|conexão de \d|conexões? em comum|é uma conexão|^conectar$|^seguir$|^mensagem$|"
    r"seguidores?$|^membro do linkedin$|^linkedin member$|degree connection|mutual connection|^connect$|^follow$",
    re.I,
)


def _url_perfil(href: str) -> str:
    partes = urlsplit(href)
    return urlunsplit((partes.scheme or "https", partes.netloc or "www.linkedin.com", partes.path.rstrip("/"), "", ""))


def parse_cartao(linhas: list[str], links: list[dict[str, str]]) -> dict[str, Any] | None:
    """Transforma o texto de um cartão da aba Pessoas em {nome, cargo, perfil, grau}."""
    limpas = [x.strip() for x in linhas if x and x.strip()]
    link = next((a for a in links if a.get("texto")), links[0] if links else None)
    if not limpas or not link:
        return None
    nome = (link.get("texto") or limpas[0]).split("\n")[0].strip()
    if not nome or re.match(r"^(membro do linkedin|linkedin member)$", nome, re.I):
        return None  # perfil fora da rede: o LinkedIn esconde o nome
    grau = None
    m = re.search(r"(\d)º", " ".join(limpas[:4]))
    if m:
        grau = int(m.group(1))
    cargo = next((x for x in limpas if x != nome and not _RUIDO.search(x)), "")
    return {"nome": nome, "cargo": cargo, "perfil": _url_perfil(link["href"]), "grau": grau}


def palavra_da_area(cargo: str | None) -> str | None:
    """Palavra-chave para achar quem trabalha na mesma área da vaga (ex.: 'Node.js')."""
    from . import termos

    achados = list(termos.encontrar(cargo or ""))
    if achados:
        return achados[0]
    palavras = [p for p in re.findall(r"[\wÀ-ÿ+#.]+", cargo or "") if len(p) > 2 and not re.match(
        r"(?i)^(pessoa|desenvolvedor[a]?|engenheir[oa]|analista|júnior|junior|pleno|sênior|senior|jr|sr|pl|vaga|para|com)$", p)]
    return palavras[0] if palavras else None


def grupos_padrao(cargo: str | None) -> list[tuple[str, str]]:
    area = palavra_da_area(cargo)
    grupos = []
    if area:
        grupos.append(("Mesma área da vaga", area))
    grupos += [("Recrutamento", "talent"), ("Liderança técnica", "tech lead")]
    return grupos


def _ua_normal(ua: str) -> str:
    return ua.replace("HeadlessChrome", "Chrome")


def linkedin_pessoas(slug: str, grupos: list[tuple[str, str]], por_grupo: int = 8) -> list[dict[str, Any]]:
    """Lê a aba Pessoas da empresa (filtro: Brasil) para cada (grupo, palavra-chave). Exige sessão."""
    from playwright.sync_api import TimeoutError as TempoEsgotado
    from playwright.sync_api import sync_playwright

    if not sessao_linkedin():
        raise ErroNavegador("LinkedIn não conectado. Clique em \"Conectar LinkedIn\" e entre com sua conta.")
    if janela_aberta() or not _trava.acquire(timeout=60):
        raise ErroNavegador("A janela de login do LinkedIn ainda está aberta. Termine o login (ou feche a janela) e tente de novo.")
    pessoas: list[dict[str, Any]] = []
    vistos: set[str] = set()
    try:
        with sync_playwright() as p:
            opcoes: dict[str, Any] = {"headless": True, "channel": "chromium", "locale": "pt-BR",
                                      "viewport": {"width": 1366, "height": 900}, "args": ARGS}
            if ARQ_UA.exists():
                opcoes["user_agent"] = _ua_normal(ARQ_UA.read_text(encoding="utf-8").strip())
            ctx = p.chromium.launch_persistent_context(str(PERFIL), **opcoes)
            try:
                if "user_agent" not in opcoes:  # primeira vez: descobre a versão e remove o "Headless"
                    ua = ctx.pages[0].evaluate("navigator.userAgent") if ctx.pages else ""
                    if ua:
                        ctx.set_extra_http_headers({"User-Agent": _ua_normal(ua)})
                pagina = ctx.pages[0] if ctx.pages else ctx.new_page()
                for i, (grupo, chave) in enumerate(grupos):
                    if i:
                        time.sleep(random.uniform(2.5, 5.0))
                    url = (f"https://www.linkedin.com/company/{quote(slug)}/people/"
                           f"?facetGeoRegion={GEO_BRASIL}&keywords={quote(chave)}")
                    pagina.goto(url, wait_until="domcontentloaded", timeout=45_000)
                    if any(x in pagina.url for x in ("/login", "authwall", "/checkpoint", "/uas/")):
                        raise ErroNavegador("A sessão do LinkedIn expirou. Clique em \"Conectar LinkedIn\" e entre de novo.")
                    try:
                        pagina.wait_for_selector(SELETOR_CARTAO, timeout=15_000)
                    except TempoEsgotado:
                        continue  # nenhuma pessoa para essa palavra-chave
                    pagina.mouse.wheel(0, 1600)
                    time.sleep(random.uniform(1.0, 2.0))
                    novos = 0
                    for bruto in pagina.evaluate(JS_CARTOES, SELETOR_CARTAO):
                        pessoa = parse_cartao(bruto["linhas"], bruto["links"])
                        if not pessoa or pessoa["perfil"] in vistos:
                            continue
                        vistos.add(pessoa["perfil"])
                        pessoas.append({**pessoa, "grupo": grupo, "busca": chave,
                                        "fonte": "LinkedIn (logado)", "confirmado_na_empresa": True})
                        novos += 1
                        if novos >= por_grupo:
                            break
            finally:
                ctx.close()
    finally:
        _trava.release()
    return pessoas
