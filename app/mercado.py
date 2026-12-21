"""Raio-X do mercado: quais habilidades as vagas pedem e quais faltam no seu perfil.

Junta duas fontes:
- as vagas salvas no quadro;
- uma amostra de vagas públicas do LinkedIn para os cargos que você busca (coletada quando você pede).

Para cada termo (dicionário em termos.py) conta em quantas vagas aparece, quantas vezes como requisito,
e se o perfil (~/carreira/perfil/experiencias.md) tem evidência dele. Nada é inventado: "tenho" só
quando existe um trecho real do perfil que menciona o termo.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Callable

from . import config, curriculo, db, linkedin, rede

ARQ = config.DADOS / "mercado.json"
CACHE = config.DADOS / "cache_vagas"
CONSULTAS_PADRAO = ["Desenvolvedor Full Stack", "Desenvolvedor Node.js", "Desenvolvedor React", "Analista de Sistemas"]


def _detalhe(jid: str) -> dict[str, Any]:
    CACHE.mkdir(parents=True, exist_ok=True)
    arq = CACHE / f"{jid}.json"
    if arq.exists():
        return json.loads(arq.read_text(encoding="utf-8"))
    d = linkedin.detalhe_vaga(jid)
    arq.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d


def guardado(jid: str | None) -> dict[str, Any] | None:
    """O texto da vaga só se já estiver guardado (não acessa o LinkedIn)."""
    arq = CACHE / f"{jid}.json"
    if not jid or not arq.exists():
        return None
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def coletar(consultas: list[str], por_consulta: int = 15, local: str = "Brasil", nivel: str = "",
            progresso: Callable[[str], None] | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """Busca vagas públicas (sem login) e baixa a descrição de cada uma. Devolve (vagas, erros)."""
    vagas: dict[str, dict[str, Any]] = {}
    erros: list[str] = []
    for q in consultas:
        achadas: list[dict[str, Any]] = []
        pagina = 0
        while len(achadas) < por_consulta and pagina < 4:
            try:
                lote = linkedin.buscar_vagas(q, local=local, nivel=nivel, pagina=pagina)
            except rede.ErroRede as e:
                erros.append(f"busca '{q}': {e}")
                break
            if not lote:
                break
            achadas += [v for v in lote if v["linkedin_id"] not in vagas]
            pagina += 1
        for v in achadas[:por_consulta]:
            if v["linkedin_id"] in vagas:
                continue
            try:
                d = _detalhe(v["linkedin_id"])
            except rede.ErroRede as e:
                erros.append(f"vaga {v['linkedin_id']}: {e}")
                continue
            if not (d.get("descricao") or "").strip():
                continue
            vagas[v["linkedin_id"]] = {**v, **{k: x for k, x in d.items() if x}, "consulta": q}
            if progresso:
                progresso(f"{len(vagas)} vagas lidas")
    return list(vagas.values()), erros


def agregar(vagas: list[dict[str, Any]], perfil: curriculo.Perfil) -> list[dict[str, Any]]:
    """Ranking de termos: em quantas vagas aparece, quantas como requisito e se o perfil comprova."""
    termos: dict[str, dict[str, Any]] = {}
    evid: dict[str, str] = {}
    for v in vagas:
        classes = curriculo.classificar_termos(f"{v.get('titulo', '')}\n{v.get('descricao', '')}")
        for nome, info in classes.items():
            t = termos.setdefault(nome, {"termo": nome, "vagas": 0, "requisito": 0, "exemplos": []})
            t["vagas"] += 1
            t["requisito"] += info["tipo"] == "requisito"
            if len(t["exemplos"]) < 5:
                t["exemplos"].append({"titulo": v.get("titulo"), "empresa": v.get("empresa"), "url": v.get("url")})
            if nome not in evid:
                evid[nome] = curriculo.evidencia(perfil, nome)
    total = len(vagas) or 1
    saida = []
    for nome, t in termos.items():
        saida.append({**t, "pct": round(100 * t["vagas"] / total), "tenho": bool(evid[nome]),
                      "evidencia": evid[nome]})
    saida.sort(key=lambda x: (-x["vagas"], -x["requisito"], x["termo"]))
    return saida


def _resumo_vaga(v: dict[str, Any]) -> dict[str, Any]:
    return {k: v.get(k) for k in ("linkedin_id", "titulo", "empresa", "local", "url", "consulta", "nivel")}


def atualizar(consultas: list[str] | None = None, por_consulta: int = 15, local: str = "Brasil",
              nivel: str = "", progresso: Callable[[str], None] | None = None) -> dict[str, Any]:
    consultas = [c.strip() for c in (consultas or CONSULTAS_PADRAO) if c.strip()]
    vagas, erros = coletar(consultas, por_consulta, local, nivel, progresso)
    dados = {"criado_em": datetime.now().isoformat(timespec="seconds"), "consultas": consultas,
             "local": local, "nivel": nivel, "vagas": [_resumo_vaga(v) for v in vagas], "erros": erros,
             "_descricoes": {v["linkedin_id"]: v.get("descricao", "") for v in vagas}}
    ARQ.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    r = relatorio()
    try:
        salvar_markdown(r)
    except OSError:
        pass
    return r


def markdown(r: dict[str, Any]) -> str:
    a = r["amostra"]
    linhas = [
        f"# Habilidades pedidas pelo mercado ({(a.get('criado_em') or '')[:10]})",
        "",
        f"Amostra: {a['total']} vagas públicas do LinkedIn ({a.get('local') or 'Brasil'}), buscas: "
        + ", ".join(f'"{c}"' for c in a.get("consultas") or []) + ".",
        "\"Tenho\" = existe trecho em perfil/experiencias.md que comprova. Gerado pelo Radar de Entrevistas.",
        "",
        "## O que falta (mais pedido primeiro)",
        "| Habilidade | Vagas | % | Como requisito |",
        "|---|---|---|---|",
    ]
    linhas += [f"| {t['termo']} | {t['vagas']} | {t['pct']}% | {t['requisito']} |"
               for t in a["ranking"] if not t["tenho"] and t["vagas"] >= 2]
    linhas += ["", "## O que você já tem", "| Habilidade | Vagas | % |", "|---|---|---|"]
    linhas += [f"| {t['termo']} | {t['vagas']} | {t['pct']}% |" for t in a["ranking"] if t["tenho"]]
    return "\n".join(linhas) + "\n"


def salvar_markdown(r: dict[str, Any]) -> str:
    pasta = config.CARREIRA / "mercado"
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / f"{(r['amostra'].get('criado_em') or datetime.now().isoformat())[:10]}_habilidades.md"
    arq.write_text(markdown(r), encoding="utf-8")
    return str(arq)


def relatorio() -> dict[str, Any]:
    """Ranking atual (amostra do mercado + vagas do quadro), sempre recalculado com o perfil de hoje."""
    perfil = curriculo.carregar_perfil()
    amostra: list[dict[str, Any]] = []
    info: dict[str, Any] = {}
    if ARQ.exists():
        info = json.loads(ARQ.read_text(encoding="utf-8"))
        desc = info.pop("_descricoes", {})
        amostra = [{**v, "descricao": desc.get(v["linkedin_id"], "")} for v in info.get("vagas", [])]
    quadro = [v for v in db.listar_vagas() if (v.get("descricao") or "").strip()]
    return {
        "amostra": {**{k: info.get(k) for k in ("criado_em", "consultas", "local", "nivel", "erros")},
                    "total": len(amostra), "ranking": agregar(amostra, perfil) if amostra else []},
        "quadro": {"total": len(quadro), "ranking": agregar(quadro, perfil) if quadro else []},
    }
