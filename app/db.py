"""Banco SQLite simples (um arquivo em data/radar.db)."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

from . import config

ESTADOS = ["salva", "aplicada", "entrevista", "oferta", "encerrada", "excluida"]

ESQUEMA = """
CREATE TABLE IF NOT EXISTS vagas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    linkedin_id TEXT UNIQUE,
    titulo TEXT NOT NULL,
    empresa TEXT,
    empresa_slug TEXT,
    empresa_url TEXT,
    local TEXT,
    url TEXT,
    publicada_em TEXT,
    nivel TEXT,
    tipo TEXT,
    candidatos TEXT,
    descricao TEXT,
    status TEXT NOT NULL DEFAULT 'salva',
    notas TEXT DEFAULT '',
    preparacao TEXT DEFAULT '',
    pasta TEXT,
    ordem INTEGER DEFAULT 0,
    criado_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entrevistas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vaga_id INTEGER NOT NULL REFERENCES vagas(id) ON DELETE CASCADE,
    etapa TEXT NOT NULL,
    inicio TEXT NOT NULL,
    duracao_min INTEGER DEFAULT 60,
    local TEXT DEFAULT '',
    entrevistadores TEXT DEFAULT '',
    notas TEXT DEFAULT '',
    resultado TEXT DEFAULT '',
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS curriculos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vaga_id INTEGER NOT NULL REFERENCES vagas(id) ON DELETE CASCADE,
    markdown TEXT NOT NULL,
    analise TEXT NOT NULL,
    gerado_por TEXT NOT NULL,
    idioma TEXT,
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pesquisas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vaga_id INTEGER REFERENCES vagas(id) ON DELETE CASCADE,
    empresa TEXT NOT NULL,
    dados TEXT NOT NULL,
    resumo TEXT DEFAULT '',
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trilha (
    etapa TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'a_fazer',
    notas TEXT DEFAULT '',
    atualizado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS perfis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    titulo TEXT DEFAULT '',
    foco TEXT DEFAULT '',
    buscas TEXT NOT NULL DEFAULT '[]',
    curriculo TEXT DEFAULT '',
    curriculo_analise TEXT DEFAULT '',
    curriculo_em TEXT,
    criado_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);
"""

# Perfis de busca criados na primeira vez (os dois cargos que o perfil diz buscar). Dá para editar e apagar no app.
# O foco só escolhe o que entra no currículo base; nada que não esteja em perfil/experiencias.md aparece.
PERFIS_INICIAIS = [
    {
        "nome": "Desenvolvedor Full-Stack",
        "titulo": "Desenvolvedor Full-Stack",
        "foco": "TypeScript, JavaScript, Node.js, React, Next.js, React Native, PostgreSQL, APIs REST, "
                "testes automatizados, Docker, microsserviços, mobile",
        "buscas": [{"q": "Desenvolvedor Full Stack"}, {"q": "Desenvolvedor Node.js"}, {"q": "Desenvolvedor React"}],
    },
    {
        "nome": "Analista de Sistemas",
        "titulo": "Analista de Sistemas",
        "foco": "Levantamento de requisitos, histórias de usuário, ERP, TOTVS Protheus, integrações, SQL, "
                "metodologias ágeis",
        "buscas": [{"q": "Analista de Sistemas"}, {"q": "Analista de Sistemas ERP"}, {"q": "Analista Protheus"}],
    },
]


def agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def conexao() -> Iterator[sqlite3.Connection]:
    con = sqlite3.connect(config.BANCO)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def iniciar() -> None:
    with conexao() as con:
        tinha_perfis = con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'perfis'").fetchone()
        con.executescript(ESQUEMA)
        colunas = {r["name"] for r in con.execute("PRAGMA table_info(vagas)").fetchall()}
        if "modelo" not in colunas:  # modelo de trabalho marcado à mão ('' = usar o que o texto diz)
            con.execute("ALTER TABLE vagas ADD COLUMN modelo TEXT DEFAULT ''")
        if "dias_presencial" not in colunas:  # híbrida: dias presenciais por semana marcados à mão (NULL = o que o texto diz)
            con.execute("ALTER TABLE vagas ADD COLUMN dias_presencial INTEGER")
        if "perfil_id" not in colunas:  # perfil de busca da vaga (NULL = sem perfil); perfil apagado solta as vagas
            con.execute("ALTER TABLE vagas ADD COLUMN perfil_id INTEGER REFERENCES perfis(id) ON DELETE SET NULL")
        if "sinais" not in colunas:  # sinais do LinkedIn logado (JSON: melhor candidato, rede, salário…)
            con.execute("ALTER TABLE vagas ADD COLUMN sinais TEXT DEFAULT ''")
        if not tinha_perfis:  # só na primeira vez: se a pessoa apagar todos, não voltam sozinhos
            for p in PERFIS_INICIAIS:
                con.execute(
                    "INSERT INTO perfis (nome, titulo, foco, buscas, criado_em, atualizado_em) VALUES (?,?,?,?,?,?)",
                    (p["nome"], p["titulo"], p["foco"], json.dumps(p["buscas"], ensure_ascii=False), agora(), agora()),
                )


def linha(r: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(r) if r else None


def linhas(rs: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rs]


# ---------- vagas ----------
CAMPOS_VAGA = [
    "linkedin_id", "titulo", "empresa", "empresa_slug", "empresa_url", "local", "url",
    "publicada_em", "nivel", "tipo", "candidatos", "descricao", "status", "notas",
    "preparacao", "pasta", "ordem", "modelo", "dias_presencial", "perfil_id", "sinais",
]
MODELOS = ("", "presencial", "híbrido", "remoto")


def _perfil_valido(valor: Any) -> int | None:
    """'' ou None = sem perfil; senão, o número de um perfil que existe."""
    if valor in ("", None):
        return None
    try:
        pid = int(valor)
    except (TypeError, ValueError) as e:
        raise ValueError("perfil inválido") from e
    if not obter_perfil(pid):
        raise ValueError("perfil não encontrado")
    return pid


def criar_vaga(dados: dict[str, Any]) -> dict[str, Any]:
    campos = {k: dados.get(k) for k in CAMPOS_VAGA if dados.get(k) is not None}
    if "perfil_id" in campos:
        campos["perfil_id"] = _perfil_valido(campos["perfil_id"])
    campos.setdefault("status", "salva")
    campos["criado_em"] = campos["atualizado_em"] = agora()
    with conexao() as con:
        if campos.get("linkedin_id"):
            existente = con.execute(
                "SELECT id FROM vagas WHERE linkedin_id = ?", (campos["linkedin_id"],)
            ).fetchone()
            if existente:
                return obter_vaga(existente["id"])  # type: ignore[return-value]
        cols = ", ".join(campos)
        marcas = ", ".join("?" for _ in campos)
        cur = con.execute(f"INSERT INTO vagas ({cols}) VALUES ({marcas})", list(campos.values()))
        novo = cur.lastrowid
    return obter_vaga(novo)  # type: ignore[return-value]


def obter_vaga(vaga_id: int) -> dict[str, Any] | None:
    with conexao() as con:
        return linha(con.execute("SELECT * FROM vagas WHERE id = ?", (vaga_id,)).fetchone())


def listar_vagas(com_descricao: bool = False) -> list[dict[str, Any]]:
    with conexao() as con:
        vagas = linhas(con.execute("SELECT * FROM vagas ORDER BY ordem, atualizado_em DESC").fetchall())
        prox = {
            r["vaga_id"]: r["inicio"]
            for r in con.execute(
                "SELECT vaga_id, MIN(inicio) AS inicio FROM entrevistas WHERE inicio >= ? GROUP BY vaga_id",
                (agora()[:16],),
            ).fetchall()
        }
        com_cv = {r["vaga_id"] for r in con.execute("SELECT DISTINCT vaga_id FROM curriculos").fetchall()}
        com_pesq = {r["vaga_id"] for r in con.execute("SELECT DISTINCT vaga_id FROM pesquisas").fetchall()}
    for v in vagas:
        v["proxima_entrevista"] = prox.get(v["id"])
        v["tem_curriculo"] = v["id"] in com_cv
        v["tem_pesquisa"] = v["id"] in com_pesq
        if not com_descricao:
            v.pop("descricao", None)
    return vagas


def atualizar_vaga(vaga_id: int, dados: dict[str, Any]) -> dict[str, Any] | None:
    campos = {k: v for k, v in dados.items() if k in CAMPOS_VAGA}
    if "status" in campos and campos["status"] not in ESTADOS:
        raise ValueError(f"status inválido: {campos['status']}")
    if "modelo" in campos and campos["modelo"] not in MODELOS:
        raise ValueError(f"modelo inválido: {campos['modelo']}")
    if "dias_presencial" in campos:
        dias = str(campos["dias_presencial"] or "")
        if dias not in ("", "1", "2", "3", "4"):
            raise ValueError("dias presenciais: use de 1 a 4 por semana")
        campos["dias_presencial"] = int(dias) if dias else None
    if "perfil_id" in campos:
        campos["perfil_id"] = _perfil_valido(campos["perfil_id"])
    if not campos:
        return obter_vaga(vaga_id)
    campos["atualizado_em"] = agora()
    sets = ", ".join(f"{k} = ?" for k in campos)
    with conexao() as con:
        con.execute(f"UPDATE vagas SET {sets} WHERE id = ?", [*campos.values(), vaga_id])
    return obter_vaga(vaga_id)


def apagar_vaga(vaga_id: int) -> None:
    with conexao() as con:
        con.execute("DELETE FROM vagas WHERE id = ?", (vaga_id,))


# ---------- perfis de busca ----------
# Um perfil = um tipo de vaga que a pessoa procura (ex.: desenvolvedor, analista de sistemas), com as buscas
# dele e um currículo base. A experiência continua uma só, em perfil/experiencias.md.
CAMPOS_PERFIL = ["nome", "titulo", "foco", "buscas"]
MAX_BUSCAS = 12


def _perfil(r: sqlite3.Row | None) -> dict[str, Any] | None:
    if not r:
        return None
    p = dict(r)
    try:
        p["buscas"] = json.loads(p.get("buscas") or "[]")
    except json.JSONDecodeError:
        p["buscas"] = []
    return p


def listar_perfis() -> list[dict[str, Any]]:
    with conexao() as con:
        perfis = [_perfil(r) for r in con.execute("SELECT * FROM perfis ORDER BY id").fetchall()]
        conta = {
            r["perfil_id"]: r["n"]
            for r in con.execute(
                "SELECT perfil_id, COUNT(*) AS n FROM vagas WHERE status != 'excluida' GROUP BY perfil_id"
            ).fetchall()
        }
    for p in perfis:
        p["vagas"] = conta.get(p["id"], 0)  # type: ignore[index]
    return perfis  # type: ignore[return-value]


def obter_perfil(perfil_id: int) -> dict[str, Any] | None:
    with conexao() as con:
        return _perfil(con.execute("SELECT * FROM perfis WHERE id = ?", (perfil_id,)).fetchone())


def _campos_perfil(dados: dict[str, Any], perfil_id: int | None = None) -> dict[str, Any]:
    campos = {k: v for k, v in dados.items() if k in CAMPOS_PERFIL and v is not None}
    for k in ("nome", "titulo", "foco"):
        if k in campos:
            campos[k] = re.sub(r"\s+", " ", str(campos[k])).strip()
    if "nome" in campos:
        if not campos["nome"]:
            raise ValueError("Dê um nome ao perfil.")
        iguais = [p for p in listar_perfis() if p["nome"].casefold() == campos["nome"].casefold() and p["id"] != perfil_id]
        if iguais:
            raise ValueError(f"Já existe um perfil chamado {iguais[0]['nome']}.")
    if "buscas" in campos:
        if not isinstance(campos["buscas"], list) or len(campos["buscas"]) > MAX_BUSCAS:
            raise ValueError(f"Um perfil guarda até {MAX_BUSCAS} buscas.")
        campos["buscas"] = json.dumps(campos["buscas"], ensure_ascii=False)
    return campos


def criar_perfil(dados: dict[str, Any]) -> dict[str, Any]:
    campos = _campos_perfil({"nome": "", **dados})
    campos["criado_em"] = campos["atualizado_em"] = agora()
    with conexao() as con:
        cur = con.execute(
            f"INSERT INTO perfis ({', '.join(campos)}) VALUES ({', '.join('?' for _ in campos)})", list(campos.values())
        )
        novo = cur.lastrowid
    return obter_perfil(novo)  # type: ignore[return-value]


def atualizar_perfil(perfil_id: int, dados: dict[str, Any]) -> dict[str, Any] | None:
    campos = _campos_perfil(dados, perfil_id)
    if campos:
        campos["atualizado_em"] = agora()
        sets = ", ".join(f"{k} = ?" for k in campos)
        with conexao() as con:
            con.execute(f"UPDATE perfis SET {sets} WHERE id = ?", [*campos.values(), perfil_id])
    return obter_perfil(perfil_id)


def apagar_perfil(perfil_id: int) -> None:
    """As vagas do perfil continuam no quadro, sem perfil."""
    with conexao() as con:
        con.execute("UPDATE vagas SET perfil_id = NULL WHERE perfil_id = ?", (perfil_id,))
        con.execute("DELETE FROM perfis WHERE id = ?", (perfil_id,))


def salvar_curriculo_perfil(perfil_id: int, markdown: str, analise: str | None = None) -> dict[str, Any] | None:
    with conexao() as con:
        if analise is None:  # só o texto foi editado à mão
            con.execute("UPDATE perfis SET curriculo = ? WHERE id = ?", (markdown, perfil_id))
        else:
            con.execute(
                "UPDATE perfis SET curriculo = ?, curriculo_analise = ?, curriculo_em = ? WHERE id = ?",
                (markdown, analise, agora(), perfil_id),
            )
    return obter_perfil(perfil_id)


def definir_perfil_das_vagas(pares: dict[int, int]) -> None:
    """Liga vagas a perfis sem mexer na data de atualização (a ordem do quadro não muda)."""
    with conexao() as con:
        con.executemany("UPDATE vagas SET perfil_id = ? WHERE id = ?", [(p, v) for v, p in pares.items()])


# ---------- entrevistas ----------
CAMPOS_ENTREVISTA = ["vaga_id", "etapa", "inicio", "duracao_min", "local", "entrevistadores", "notas", "resultado"]


def listar_entrevistas(vaga_id: int | None = None) -> list[dict[str, Any]]:
    sql = (
        "SELECT e.*, v.titulo AS vaga_titulo, v.empresa AS vaga_empresa, v.status AS vaga_status "
        "FROM entrevistas e JOIN vagas v ON v.id = e.vaga_id"
    )
    args: list[Any] = []
    if vaga_id is not None:
        sql += " WHERE e.vaga_id = ?"
        args.append(vaga_id)
    else:  # calendário: vaga excluída não aparece (as entrevistas continuam guardadas na ficha dela)
        sql += " WHERE v.status != 'excluida'"
    sql += " ORDER BY e.inicio"
    with conexao() as con:
        return linhas(con.execute(sql, args).fetchall())


def criar_entrevista(dados: dict[str, Any]) -> dict[str, Any]:
    campos = {k: dados.get(k) for k in CAMPOS_ENTREVISTA if dados.get(k) is not None}
    campos["criado_em"] = agora()
    with conexao() as con:
        cols = ", ".join(campos)
        cur = con.execute(
            f"INSERT INTO entrevistas ({cols}) VALUES ({', '.join('?' for _ in campos)})",
            list(campos.values()),
        )
        novo = cur.lastrowid
        # Marcar entrevista move a vaga para a coluna "Em entrevistas" (se ainda estava antes dela).
        con.execute(
            "UPDATE vagas SET status = 'entrevista', atualizado_em = ? WHERE id = ? AND status IN ('salva','aplicada','excluida')",
            (agora(), campos["vaga_id"]),
        )
        return linha(con.execute("SELECT * FROM entrevistas WHERE id = ?", (novo,)).fetchone())  # type: ignore[return-value]


def atualizar_entrevista(ent_id: int, dados: dict[str, Any]) -> dict[str, Any] | None:
    campos = {k: v for k, v in dados.items() if k in CAMPOS_ENTREVISTA and k != "vaga_id"}
    with conexao() as con:
        if campos:
            sets = ", ".join(f"{k} = ?" for k in campos)
            con.execute(f"UPDATE entrevistas SET {sets} WHERE id = ?", [*campos.values(), ent_id])
        return linha(con.execute("SELECT * FROM entrevistas WHERE id = ?", (ent_id,)).fetchone())


def apagar_entrevista(ent_id: int) -> None:
    with conexao() as con:
        con.execute("DELETE FROM entrevistas WHERE id = ?", (ent_id,))


# ---------- currículos e pesquisas ----------
def salvar_curriculo(vaga_id: int, markdown: str, analise: str, gerado_por: str, idioma: str) -> dict[str, Any]:
    with conexao() as con:
        cur = con.execute(
            "INSERT INTO curriculos (vaga_id, markdown, analise, gerado_por, idioma, criado_em) VALUES (?,?,?,?,?,?)",
            (vaga_id, markdown, analise, gerado_por, idioma, agora()),
        )
        return linha(con.execute("SELECT * FROM curriculos WHERE id = ?", (cur.lastrowid,)).fetchone())  # type: ignore[return-value]


def ultimo_curriculo(vaga_id: int) -> dict[str, Any] | None:
    with conexao() as con:
        return linha(
            con.execute(
                "SELECT * FROM curriculos WHERE vaga_id = ? ORDER BY id DESC LIMIT 1", (vaga_id,)
            ).fetchone()
        )


def atualizar_curriculo(cv_id: int, markdown: str) -> None:
    with conexao() as con:
        con.execute("UPDATE curriculos SET markdown = ? WHERE id = ?", (markdown, cv_id))


def salvar_pesquisa(vaga_id: int | None, empresa: str, dados: dict[str, Any], resumo: str) -> dict[str, Any]:
    with conexao() as con:
        cur = con.execute(
            "INSERT INTO pesquisas (vaga_id, empresa, dados, resumo, criado_em) VALUES (?,?,?,?,?)",
            (vaga_id, empresa, json.dumps(dados, ensure_ascii=False), resumo, agora()),
        )
        r = linha(con.execute("SELECT * FROM pesquisas WHERE id = ?", (cur.lastrowid,)).fetchone())
    r["dados"] = json.loads(r["dados"])  # type: ignore[index]
    return r  # type: ignore[return-value]


def ultima_pesquisa(vaga_id: int) -> dict[str, Any] | None:
    with conexao() as con:
        r = linha(
            con.execute("SELECT * FROM pesquisas WHERE vaga_id = ? ORDER BY id DESC LIMIT 1", (vaga_id,)).fetchone()
        )
    if r:
        r["dados"] = json.loads(r["dados"])
    return r


# ---------------- trilha de habilidades ----------------
STATUS_TRILHA = ["a_fazer", "fazendo", "feito"]


def progresso_trilha() -> dict[str, dict[str, Any]]:
    with conexao() as con:
        return {r["etapa"]: dict(r) for r in con.execute("SELECT * FROM trilha").fetchall()}


def salvar_trilha(etapa: str, status: str | None = None, notas: str | None = None) -> dict[str, Any]:
    atual = progresso_trilha().get(etapa, {"status": "a_fazer", "notas": ""})
    novo = {"status": status or atual["status"], "notas": atual["notas"] if notas is None else notas}
    if novo["status"] not in STATUS_TRILHA:
        raise ValueError("status inválido")
    with conexao() as con:
        con.execute(
            "INSERT INTO trilha (etapa, status, notas, atualizado_em) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(etapa) DO UPDATE SET status = excluded.status, notas = excluded.notas, "
            "atualizado_em = excluded.atualizado_em",
            (etapa, novo["status"], novo["notas"], agora()),
        )
    return progresso_trilha()[etapa]
