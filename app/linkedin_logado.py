"""Leitura das vagas do SEU LinkedIn (logado), com os sinais que a busca pública não mostra.

O que a conta logada acrescenta:
- as listas que o próprio LinkedIn monta para você (suas preferências de cargo/cidade/modelo e
  "vagas que combinam com seu perfil");
- selos por vaga: "você seria um dos melhores candidatos", ex-colegas/conexões na empresa, salário,
  "seja uma das primeiras pessoas", candidatura simplificada, e se você já viu, salvou ou se candidatou.

Cuidados com a conta (ler a conta de forma automática vai contra os termos do LinkedIn):
- só lê quando você pede, no máximo uma leitura a cada INTERVALO_MIN minutos;
- poucas páginas (cerca de 12), com pausas de 4 a 8 s, no navegador do próprio app (headless);
- só leitura: não clica em salvar, candidatar, fechar vaga nem manda mensagem.
O texto completo de cada vaga vem da página pública (sem login), com o intervalo normal do app.
"""
from __future__ import annotations

import json
import random
import re
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Callable
from urllib.parse import parse_qs, urlencode, urlsplit

from . import config, curriculo, db, distancia, linkedin, mercado, navegador, perfis, rede, tecnologias

INTERVALO_MIN = 15  # minutos entre leituras da conta
GEO_BRASIL = "106057199"
PAGINAS_PREFERENCIAS = 4
PAGINAS_POR_LISTA = 2
MAX_DETALHES = 120  #textos públicos lidos por leitura (2 s cada; o cache evita repetir)
BASE = "https://www.linkedin.com/jobs/search-results/"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS linkedin_logado (
    jid TEXT PRIMARY KEY,
    dados TEXT NOT NULL,
    fontes TEXT NOT NULL DEFAULT '[]',
    primeira_vez TEXT NOT NULL,
    ultima_vez TEXT NOT NULL,
    ignorada INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS linkedin_logado_leituras (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inicio TEXT NOT NULL,
    fim TEXT,
    resumo TEXT DEFAULT '{}',
    erro TEXT
);
"""

estado: dict[str, Any] = {"rodando": False, "mensagem": "", "erro": None}


# ---------------- banco ----------------
def iniciar() -> None:
    with db.conexao() as con:
        con.executescript(ESQUEMA)


def ultima_leitura() -> dict[str, Any] | None:
    iniciar()
    with db.conexao() as con:
        r = con.execute("SELECT * FROM linkedin_logado_leituras WHERE fim IS NOT NULL AND erro IS NULL "
                        "ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return None
    d = dict(r)
    d["resumo"] = json.loads(d["resumo"] or "{}")
    return d


def _leituras_ok() -> list[str]:
    with db.conexao() as con:
        return [r["inicio"] for r in con.execute(
            "SELECT inicio FROM linkedin_logado_leituras WHERE fim IS NOT NULL AND erro IS NULL ORDER BY id DESC LIMIT 2")]


# ---------------- leitura do cartão ----------------
_LOCAL = re.compile(r"\((Remoto|H[íi]brido|Presencial)\)|,\s*[A-Z]{2}\b|e Regi[ãa]o|^Brasil|Brazil|Am[ée]rica Latina", re.I)
_PUBLICADA = re.compile(r"h[áa]\s+(\d+)\s+(minutos?|horas?|dias?|semanas?|m[êe]s|meses|anos?)", re.I)
_DIAS = {"min": 0, "hor": 0, "dia": 1, "sem": 7, "mês": 30, "mes": 30, "ano": 365}
SINAIS_RX = {
    "melhor_candidato": re.compile(r"melhores candidatos|top applicant", re.I),
    "primeiros": re.compile(r"primeiras pessoas a se candidatar|among the first", re.I),
    "avaliando": re.compile(r"avaliando candidaturas|actively reviewing", re.I),
    "simplificada": re.compile(r"candidatura simplificada|easy apply", re.I),
    "candidatou": re.compile(r"^candidatou-se|candidatura enviada|^applied\b", re.I),
    "visto": re.compile(r"^visto$|^viewed$", re.I),
    "salva": re.compile(r"^salva$|^saved$", re.I),
    "promovida": re.compile(r"^promovida$|^promoted$", re.I),
}
_REDE = re.compile(r"\d+\s+(conex[ãa]o|conex[õo]es|ex-funcion[áa]ri\w*|ex-alun\w*|colega\w*)", re.I)
_SALARIO = re.compile(r"^(R\$|US\$|USD|EUR|€|\d[\d.,]*\s?K?\s?(USD|BRL|EUR))", re.I)


def limpa_salario(x: str | None) -> str:
    """'200 USDpor hora' -> '200 USD por hora'."""
    return re.sub(r"(?<=\S)(por\s)", r" \1", (x or "").strip())


def _dias_publicada(m: re.Match) -> int:
    unidade = m.group(2).lower()
    return int(m.group(1)) * next((v for k, v in _DIAS.items() if unidade.startswith(k)), 30)


def parse_cartao(linhas: list[str]) -> dict[str, Any] | None:
    """Texto de um cartão da lista de vagas do LinkedIn logado -> campos e sinais."""
    limpas: list[str] = []
    for x in linhas:
        x = (x or "").strip()
        if not x or x in ("•", "·") or x.lower().startswith("selecionada,"):
            continue
        if limpas and limpas[-1] == x:
            continue  # título repetido (texto + leitor de tela)
        limpas.append(x)
    if len(limpas) < 2:
        return None
    titulo = re.sub(r"\s*\((vaga verificada|verified job)\)\s*$", "", limpas[0], flags=re.I)
    resto = [x for x in limpas[1:] if x != titulo]
    empresa = resto[0] if resto else ""
    local, sinais, salario, rede_txt = "", [], "", ""
    publicada_dias: int | None = None
    publicada_texto = ""
    for x in resto[1:]:
        m = _PUBLICADA.search(x)
        if m:
            if publicada_dias is None:
                publicada_dias, publicada_texto = _dias_publicada(m), m.group(0)
            continue
        if not local and _LOCAL.search(x) and len(x) < 80:
            local = x
            continue
        if not salario and _SALARIO.match(x):
            salario = limpa_salario(x)
            continue
        if not rede_txt and _REDE.search(x):
            rede_txt = x
            continue
        for nome, rx in SINAIS_RX.items():
            if rx.search(x) and nome not in sinais:
                sinais.append(nome)
    if not empresa or re.match(r"^(visto|salva|promovida)$", empresa, re.I):
        return None
    modelo = ""
    m = re.search(r"\((Remoto|H[íi]brido|Presencial)\)", local, re.I)
    if m:
        modelo = {"remoto": "remoto", "presencial": "presencial"}.get(m.group(1).lower(), "híbrido")
    return {
        "titulo": titulo, "empresa": empresa, "local": local, "modelo_cartao": modelo,
        "sinais": sinais, "rede": rede_txt, "salario": salario,
        "publicada_dias": publicada_dias, "publicada_texto": publicada_texto,
    }


# Cartões na lista nova (componentkey), na antiga (data-occludable-job-id) e na página inicial (links com currentJobId).
JS_CARTOES = r"""() => {
  const out = {};
  const pega = (id, el) => { if (id && !out[id]) out[id] = el.innerText.split('\n'); };
  document.querySelectorAll('[componentkey^="job-card-component-ref-"]').forEach(el => pega(el.getAttribute('componentkey').replace('job-card-component-ref-', ''), el));
  document.querySelectorAll('li[data-occludable-job-id]').forEach(el => pega(el.getAttribute('data-occludable-job-id'), el));
  document.querySelectorAll('a[href*="currentJobId="]').forEach(a => {
    const m = a.href.match(/currentJobId=(\d+)/);
    if (m && a.innerText.split('\n').filter(s => s.trim()).length >= 3) pega(m[1], a);
  });
  return out;
}"""
JS_ROLAR = r"""() => { [...document.querySelectorAll('div,ul,main')].filter(e => e.scrollHeight > e.clientHeight + 200 && /auto|scroll/.test(getComputedStyle(e).overflowY)).forEach(e => e.scrollBy(0, 900)); window.scrollBy(0, 900); }"""
JS_LINKS = r"""() => [...document.querySelectorAll('a[href*="search-results"]')].map(a => a.href).filter(h => /PREFERENCES_LANDING|QUALIFICATION_LANDING/.test(h) && !/currentJobId=/.test(h))"""


def _limpa_url(url: str) -> str:
    q = parse_qs(urlsplit(url).query)
    return BASE + "?" + urlencode({k: v[0] for k, v in q.items() if k in ("keywords", "origin", "geoId", "showHowYouFit")})


def montar_listas(links_inicio: list[str], titulos_perfis: list[str]) -> list[dict[str, Any]]:
    """Listas a ler: as do LinkedIn (preferências, combina com o perfil) + 'você se destaca' por perfil."""
    listas: list[dict[str, Any]] = []
    geo_pref = ""
    for h in links_inicio:
        u = _limpa_url(h)
        if "PREFERENCES_LANDING" in h and not any(x["id"] == "preferencias" for x in listas):
            geo_pref = parse_qs(urlsplit(h).query).get("geoId", [""])[0]
            listas.append({"id": "preferencias", "nome": "Suas preferências", "url": u, "paginas": PAGINAS_PREFERENCIAS})
        elif "QUALIFICATION_LANDING" in h and not any(x["id"] == "combina" for x in listas):
            if "showHowYouFit" not in u:
                u += "&showHowYouFit=HOW_YOU_FIT"
            listas.append({"id": "combina", "nome": "Combina com seu perfil", "url": u, "paginas": PAGINAS_POR_LISTA})
    for t in titulos_perfis:
        base = {"showHowYouFit": "HOW_YOU_FIT", "origin": "QUALIFICATION_LANDING"}
        if geo_pref:
            listas.append({"id": f"melhor:{t}", "nome": f"Você se destaca: {t}",
                           "url": BASE + "?" + urlencode({**base, "keywords": t, "geoId": geo_pref}), "paginas": 1})
        listas.append({"id": f"remoto:{t}", "nome": f"Você se destaca: {t} remoto",
                       "url": BASE + "?" + urlencode({**base, "keywords": f"{t} remoto", "geoId": GEO_BRASIL}), "paginas": 1})
    return listas


def _pausa(a: float = 4.0, b: float = 8.0) -> None:
    time.sleep(random.uniform(a, b))


def _ler_pagina(pg) -> dict[str, list[str]]:
    achados: dict[str, list[str]] = {}
    for _ in range(6):
        pg.evaluate(JS_ROLAR)
        time.sleep(random.uniform(0.8, 1.4))
        for jid, linhas in pg.evaluate(JS_CARTOES).items():
            achados.setdefault(jid, linhas)
    return achados


def _proxima(pg) -> bool:
    for sel in ('button[aria-label*="róxima"]', 'button:has-text("Próxima")', 'button[aria-label*="Next"]'):
        b = pg.locator(sel).first
        try:
            if b.count() and b.is_enabled():
                b.click(timeout=5000)
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def ler_conta(titulos_perfis: list[str], progresso: Callable[[str], None] = lambda _m: None) -> dict[str, dict[str, Any]]:
    """Abre o navegador do app (headless, sessão salva) e lê as listas. Devolve {jid: cartão}."""
    from playwright.sync_api import sync_playwright

    if not navegador.sessao_linkedin():
        raise navegador.ErroNavegador("LinkedIn não conectado no app. Use \"Conectar LinkedIn\" e entre com sua conta.")
    if navegador.janela_aberta() or not navegador._trava.acquire(timeout=60):
        raise navegador.ErroNavegador("O navegador do app está ocupado (login ou pesquisa). Tente de novo em instantes.")
    cartoes: dict[str, dict[str, Any]] = {}

    def guardar(achados: dict[str, list[str]], fonte: str) -> None:
        for jid, linhas in achados.items():
            c = parse_cartao(linhas)
            if not c or not jid.isdigit():
                continue
            if jid in cartoes:
                ant = cartoes[jid]
                ant["sinais"] = sorted(set(ant["sinais"]) | set(c["sinais"]))
                for k in ("rede", "salario", "local", "publicada_texto"):
                    ant[k] = ant[k] or c[k]
                if ant.get("publicada_dias") is None:
                    ant["publicada_dias"] = c["publicada_dias"]
                if fonte not in ant["fontes"]:
                    ant["fontes"].append(fonte)
            else:
                cartoes[jid] = {**c, "linkedin_id": jid, "fontes": [fonte]}

    try:
        with sync_playwright() as p:
            opc: dict[str, Any] = {"headless": True, "channel": "chromium", "locale": "pt-BR",
                                   "viewport": {"width": 1366, "height": 900}, "args": navegador.ARGS}
            if navegador.ARQ_UA.exists():
                opc["user_agent"] = navegador._ua_normal(navegador.ARQ_UA.read_text(encoding="utf-8").strip())
            ctx = p.chromium.launch_persistent_context(str(navegador.PERFIL), **opc)
            try:
                pg = ctx.pages[0] if ctx.pages else ctx.new_page()

                def abrir(url: str) -> None:
                    pg.goto(url, wait_until="domcontentloaded", timeout=45_000)
                    if any(x in pg.url for x in ("/login", "authwall", "/checkpoint", "/uas/")):
                        raise navegador.ErroNavegador("A sessão do LinkedIn expirou. Use \"Conectar LinkedIn\" e entre de novo.")
                    time.sleep(random.uniform(4.0, 6.0))

                progresso("abrindo a página de vagas do seu LinkedIn…")
                abrir("https://www.linkedin.com/jobs/")
                links = list(dict.fromkeys(pg.evaluate(JS_LINKS)))
                guardar(_ler_pagina(pg), "Início de Vagas")
                for lista in montar_listas(links, titulos_perfis):
                    _pausa()
                    progresso(f"lendo \"{lista['nome']}\" ({len(cartoes)} vagas até agora)…")
                    try:
                        abrir(lista["url"])
                    except navegador.ErroNavegador:
                        raise
                    except Exception:  # noqa: BLE001 - uma lista que falha não derruba as outras
                        continue
                    for pagina in range(lista["paginas"]):
                        if pagina:
                            if not _proxima(pg):
                                break
                            _pausa(4.0, 7.0)
                        guardar(_ler_pagina(pg), lista["nome"])
            finally:
                ctx.close()
    finally:
        navegador._trava.release()
    return cartoes


# ---------------- análise e nota ----------------
TERMOS_CONFIAVEIS = 4  # com menos termos técnicos reconhecidos na vaga, a aderência vale menos
CARGO_ALVO = re.compile(
    r"desenvolv|developer|\bdev\b|programad|full[\s-]?stack|front[\s-]?end|back[\s-]?end|software engineer|"
    r"engenheir[oa] de software|engenheir[oa] (de )?(desenvolvimento|sistemas)|analista de sistemas|analista desenvolvedor|"
    r"\bnode|react|typescript|javascript|next\.?js|protheus|advpl|\bmobile\b", re.I)
NIVEL_ACIMA = re.compile(r"s[êe]nior|\bsr\.?\b|\bstaff\b|principal|\blead\b|\blíder\b|\blider\b|tech lead|especialista|head\b|coordenador|gerente", re.I)
_INGLES_AVANCADO = re.compile(
    r"(ingl[êe]s|english)[^.\n]{0,40}(avan[çc]ad|fluen|flu[êe]nc|advanced|fluent|proficien|\bc1\b)|"
    r"(avan[çc]ad|fluen|flu[êe]nc|advanced|fluent|proficien)[^.\n]{0,25}(ingl[êe]s|english)", re.I)


def _num_candidatos(texto: str | None) -> int | None:
    m = re.search(r"(\d[\d.]*)", texto or "")
    return int(m.group(1).replace(".", "")) if m else None


def enriquecer(c: dict[str, Any], perfil: curriculo.Perfil | None) -> None:
    """Completa com o texto público da vaga: modelo de trabalho, dias, aderência, inglês, concorrência."""
    try:
        det = mercado._detalhe(c["linkedin_id"])
    except rede.ErroRede:
        det = {}
    desc = det.get("descricao") or ""
    c["texto_lido"] = bool(desc)
    for k in ("empresa_slug", "empresa_url", "nivel", "tipo", "candidatos", "url"):
        if det.get(k):
            c[k] = det[k]
    c["url"] = c.get("url") or f"https://www.linkedin.com/jobs/view/{c['linkedin_id']}/"
    modelo = c.get("modelo_cartao") or linkedin.modelo_trabalho(c.get("titulo"), desc)
    c["modelo"] = modelo
    c["dias_presencial"] = linkedin.dias_presenciais(desc) if modelo == "híbrido" else None
    c["ingles_avancado"] = bool(desc) and (bool(_INGLES_AVANCADO.search(desc)) or curriculo.idioma(desc) == "en")
    a = curriculo.analisar({**c, "descricao": desc}, perfil) if perfil and desc else None
    c["aderencia"] = a["aderencia"] if a else None
    c["termos_vaga"] = a["total_termos"] if a else 0
    c["regiao"] = linkedin.regiao(c.get("local"))


def reavaliar_do_cache() -> int:
    """Refaz aderência e modelo das vagas já lidas, só com o texto guardado (sem acessar o LinkedIn)."""
    iniciar()
    perfil = curriculo.carregar_perfil() if config.PERFIL.exists() else None
    feitas = 0
    with db.conexao() as con:
        linhas = con.execute("SELECT jid, dados FROM linkedin_logado").fetchall()
    for r in linhas:
        c = json.loads(r["dados"])
        if not (mercado.CACHE /f"{r['jid']}.json").exists():
            continue
        enriquecer(c, perfil)
        with db.conexao() as con:
            con.execute("UPDATE linkedin_logado SET dados = ? WHERE jid = ?", (json.dumps(c, ensure_ascii=False), r["jid"]))
        feitas += 1
    return feitas


def nota(c: dict[str, Any]) -> tuple[int, list[dict[str, Any]]]:
    """Nota de 0 a 100 para ordenar: aderência + sinais do LinkedIn. Devolve também os motivos."""
    motivos: list[dict[str, Any]] = []
    base = c.get("aderencia")
    termos = c.get("termos_vaga")
    if base is None:
        pontos, txt = 45.0, "Sem texto para medir a aderência (conta 45)"
    elif termos is not None and termos < TERMOS_CONFIAVEIS:
        # poucos termos técnicos reconhecidos: 1 de 1 daria 100%, então puxa para o meio
        pontos = 50 + (base - 50) * termos / TERMOS_CONFIAVEIS
        txt = (f"Aderência ao seu perfil: {base}%, mas com só {termos} termo{'s' if termos != 1 else ''} "
               f"técnico{'s' if termos != 1 else ''} na vaga (vale menos)")
    else:
        pontos, txt = float(base), f"Aderência ao seu perfil: {base}%"
    motivos.append({"txt": txt, "pts": round(pontos)})
    s = set(c.get("sinais") or [])

    def soma(pts: int, txt: str) -> None:
        nonlocal pontos
        pontos += pts
        motivos.append({"txt": txt, "pts": pts})

    titulo = c.get("titulo") or ""
    if not CARGO_ALVO.search(titulo):
        soma(-25, "O cargo não parece com os seus perfis (desenvolvimento ou análise de sistemas)")
    elif NIVEL_ACIMA.search(titulo):
        soma(-6, "Cargo sênior ou de liderança (seu nível hoje é pleno)")
    if "melhor_candidato" in s:
        soma(20, "O LinkedIn diz que você está entre os melhores candidatos")
    if c.get("rede"):
        soma(10, c["rede"])
    if "primeiros" in s:
        soma(8, "Poucas candidaturas até agora")
    n = _num_candidatos(c.get("candidatos"))
    if n is not None and n >= 100 and "primeiros" not in s:
        soma(-5, f"Muita concorrência ({c['candidatos']})")
    if c.get("salario"):
        soma(4, f"Salário informado: {c['salario']}")
    if c.get("regiao") == "casa" and c.get("modelo") != "remoto":
        soma(4, f"No seu estado ({distancia.uf_casa()})")
    dias = c.get("publicada_dias")
    if dias is not None and dias <= 7:
        soma(6, "Publicada nesta semana")
    elif dias is not None and dias > 60:
        soma(-10, "Publicada há mais de 2 meses")
    if c.get("ingles_avancado"):
        soma(-15, "Pede inglês avançado ou é em inglês (o seu é intermediário)")
    return max(0, min(100, round(pontos))), motivos


def passa_regiao(c: dict[str, Any]) -> bool:
    """No seu estado, qualquer modelo; de outro estado, só remota (mesma regra da busca)."""
    onde = c.get("regiao") or linkedin.regiao(c.get("local"))
    if onde == "casa":
        return True
    if onde == "fora":
        return c.get("modelo") == "remoto"
    return c.get("modelo") not in ("presencial", "híbrido")


# ---------------- leitura completa ----------------
def sinais_para_quadro(c: dict[str, Any]) -> dict[str, Any]:
    d = {k: c.get(k) for k in ("sinais", "rede", "salario", "publicada_texto") if c.get(k)}
    if d.get("salario"):
        d["salario"] = limpa_salario(d["salario"])
    d["lido_em"] = db.agora()
    return d


def _salvar_cartoes(cartoes: dict[str, dict[str, Any]], inicio: str) -> None:
    with db.conexao() as con:
        for jid, c in cartoes.items():
            dados = json.dumps(c, ensure_ascii=False)
            fontes = json.dumps(c["fontes"], ensure_ascii=False)
            if con.execute("SELECT 1 FROM linkedin_logado WHERE jid = ?", (jid,)).fetchone():
                con.execute("UPDATE linkedin_logado SET dados = ?, fontes = ?, ultima_vez = ? WHERE jid = ?", (dados, fontes, inicio, jid))
            else:
                con.execute("INSERT INTO linkedin_logado (jid, dados, fontes, primeira_vez, ultima_vez) VALUES (?,?,?,?,?)",
                            (jid, dados, fontes, inicio, inicio))
            # vaga que já está no quadro ganha os sinais (sem mexer na data de atualização)
            con.execute("UPDATE vagas SET sinais = ? WHERE linkedin_id = ?",
                        (json.dumps(sinais_para_quadro(c), ensure_ascii=False), jid))


def pode_ler() -> tuple[bool, int]:
    """(pode, minutos que faltam)."""
    iniciar()
    with db.conexao() as con:
        r = con.execute("SELECT inicio FROM linkedin_logado_leituras ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return True, 0
    falta = datetime.fromisoformat(r["inicio"]) + timedelta(minutes=INTERVALO_MIN) - datetime.now()
    return falta.total_seconds() <= 0, max(0, int(falta.total_seconds() // 60) + 1)


def executar(progresso: Callable[[str], None] = lambda _m: None) -> dict[str, Any]:
    iniciar()
    inicio = db.agora()
    with db.conexao() as con:
        leitura_id = con.execute("INSERT INTO linkedin_logado_leituras (inicio) VALUES (?)", (inicio,)).lastrowid
    try:
        titulos = list(dict.fromkeys(p.get("titulo") or p["nome"] for p in db.listar_perfis()))
        cartoes = ler_conta(titulos, progresso)
        if not cartoes:
            raise RuntimeError("O LinkedIn não mostrou nenhuma vaga. A página pode ter mudado; nada foi alterado.")
        perfil = curriculo.carregar_perfil() if config.PERFIL.exists() else None
        no_quadro = {v["linkedin_id"] for v in db.listar_vagas() if v.get("linkedin_id")}
        # texto público: primeiro as que passam na regra de região, com cargo dos seus perfis,
        # fora do quadro e com mais sinais
        def prioridade(c: dict[str, Any]) -> tuple:
            previa = {"modelo": c.get("modelo_cartao"), "regiao": linkedin.regiao(c.get("local")), "local": c.get("local")}
            return (not passa_regiao(previa), not CARGO_ALVO.search(c.get("titulo") or ""),
                    c["linkedin_id"] in no_quadro, -len(c["sinais"]) - bool(c["rede"]))
        fila = sorted(cartoes.values(), key=prioridade)
        total = min(len(fila), MAX_DETALHES)
        for i, c in enumerate(fila):
            if i < MAX_DETALHES:
                progresso(f"lendo o texto das vagas ({i + 1} de {total})…")
                enriquecer(c, perfil)
            else:
                c["modelo"] = c.get("modelo_cartao") or linkedin.modelo_trabalho(c.get("titulo"))
                c["regiao"] = linkedin.regiao(c.get("local"))
                c["aderencia"] = None
        _salvar_cartoes(cartoes, inicio)
        resumo = {"vagas": len(cartoes), "fontes": sorted({f for c in cartoes.values() for f in c["fontes"]}),
                  "melhor_candidato": sum("melhor_candidato" in c["sinais"] for c in cartoes.values()),
                  "rede": sum(bool(c["rede"]) for c in cartoes.values())}
        with db.conexao() as con:
            con.execute("UPDATE linkedin_logado_leituras SET fim = ?, resumo = ? WHERE id = ?",
                        (db.agora(), json.dumps(resumo, ensure_ascii=False), leitura_id))
        return resumo
    except Exception as e:
        with db.conexao() as con:
            con.execute("UPDATE linkedin_logado_leituras SET fim = ?, erro = ? WHERE id = ?",
                        (db.agora(), f"{type(e).__name__}: {e}"[:300], leitura_id))
        raise


def _rodar() -> None:
    def andamento(msg: str) -> None:
        estado["mensagem"] = msg

    try:
        r = executar(andamento)
        estado.update(erro=None, mensagem=f"Pronto: {r['vagas']} vagas lidas.")
    except (navegador.ErroNavegador, RuntimeError) as e:
        estado["erro"] = str(e)[:300]
    except Exception as e:  # noqa: BLE001
        estado["erro"] = f"{type(e).__name__}: {e}"[:300]
    finally:
        estado["rodando"] = False


def comecar() -> dict[str, Any]:
    iniciar()
    if estado["rodando"]:
        return estado
    pode, falta = pode_ler()
    if not pode:
        raise ValueError(f"Para proteger sua conta, o app lê o LinkedIn no máximo a cada {INTERVALO_MIN} minutos. "
                         f"Faltam {falta} min.")
    if not navegador.sessao_linkedin():
        raise ValueError("LinkedIn não conectado no app. Clique em \"Conectar LinkedIn\" e entre com sua conta.")
    estado.update(rodando=True, mensagem="começando…", erro=None)
    threading.Thread(target=_rodar, daemon=True).start()
    return estado


# ---------------- lista para a tela ----------------
_TECNOLOGIAS: dict[str, list[str]] = {}  # jid -> tecnologias (o texto guardado de uma vaga não muda)


def _tecnologias(jid: str, titulo: str | None) -> list[str]:
    """Tecnologias do texto público já guardado; sem texto, só as do título (e tenta de novo depois)."""
    if jid in _TECNOLOGIAS:
        return _TECNOLOGIAS[jid]
    det = mercado.guardado(jid)
    achadas = tecnologias.encontrar(titulo, (det or {}).get("descricao"))
    if det:
        _TECNOLOGIAS[jid] = achadas
    return achadas


def listar() -> dict[str, Any]:
    iniciar()
    leituras = _leituras_ok()
    ultima = leituras[0] if leituras else None
    tem_anterior = len(leituras) > 1
    no_quadro = {v["linkedin_id"]: v for v in db.listar_vagas() if v.get("linkedin_id")}
    with db.conexao() as con:
        linhas = con.execute("SELECT * FROM linkedin_logado WHERE ultima_vez = ?", (ultima,)).fetchall() if ultima else []
    vagas, fora_regiao = [], 0
    for r in linhas:
        c = json.loads(r["dados"])
        q = no_quadro.get(r["jid"])
        c["no_quadro"] = {"id": q["id"], "status": q["status"]} if q else None
        c["ignorada"] = bool(r["ignorada"])
        c["salario"] = limpa_salario(c.get("salario"))
        c["nova"] = tem_anterior and r["primeira_vez"] == ultima
        c["regiao_ok"] = passa_regiao(c)
        fora_regiao += not c["regiao_ok"]
        c["nota"], c["motivos"] = nota(c)
        c.pop("modelo_cartao", None)
        c["tecnologias"] = _tecnologias(r["jid"], c.get("titulo"))
        c["distancia_km"] = distancia.km(c.get("local"))
        vagas.append(c)
    # fora da sua regra de região vão para o fim (a tela esconde por padrão)
    vagas.sort(key=lambda c: (not c["regiao_ok"], c["ignorada"], -c["nota"],c.get("publicada_dias") if c.get("publicada_dias") is not None else 999))
    pode, falta = pode_ler()
    return {"vagas": vagas, "ultima_leitura": ultima, "fora_regiao": fora_regiao, "estado": estado,
            "pode_ler": pode, "falta_min": falta, "conectado": navegador.sessao_linkedin(),
            "intervalo_min": INTERVALO_MIN, "resumo": (ultima_leitura() or {}).get("resumo")}


def obter(jid: str) -> dict[str, Any] | None:
    iniciar()
    with db.conexao() as con:
        r = con.execute("SELECT dados FROM linkedin_logado WHERE jid = ?", (jid,)).fetchone()
    return json.loads(r["dados"]) if r else None


def ignorar(jid: str, valor: bool = True) -> None:
    iniciar()
    with db.conexao() as con:
        con.execute("UPDATE linkedin_logado SET ignorada = ? WHERE jid = ?", (1 if valor else 0, jid))


def adicionar(jid: str, perfil_id: int | None = None) -> dict[str, Any]:
    """Põe a vaga no quadro (coluna Salvas) com o texto público e os sinais do LinkedIn."""
    c = obter(jid)
    if not c:
        raise KeyError(jid)
    try:
        det = mercado._detalhe(jid)
    except rede.ErroRede:
        det = {}
    dados = {k: v for k, v in det.items() if v and k in db.CAMPOS_VAGA}
    for k in ("titulo", "empresa", "local"):
        dados[k] = dados.get(k) or c.get(k)
    dados["linkedin_id"] = jid
    dados["url"] = dados.get("url") or c.get("url") or f"https://www.linkedin.com/jobs/view/{jid}/"
    dados["sinais"] = json.dumps(sinais_para_quadro(c), ensure_ascii=False)
    dados["perfil_id"] = perfil_id or perfis.sugerir(dados.get("titulo"), db.listar_perfis())
    return db.criar_vaga(dados)
