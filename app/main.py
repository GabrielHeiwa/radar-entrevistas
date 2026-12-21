"""API e páginas do Radar de Entrevistas."""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import (
    busca,
    config,
    curriculo,
    db,
    distancia,
    ia,
    linkedin,
    linkedin_logado,
    mercado,
    navegador,
    perfis,
    pesquisa,
    rede,
    tecnologias,
    trilha,
)

app = FastAPI(title="Radar de Entrevistas")
ESTATICOS = config.RAIZ / "static"


@app.on_event("startup")
def _inicio() -> None:
    db.iniciar()
    linkedin_logado.iniciar()


def _com_sinais(v: dict[str, Any]) -> None:
    """Selos lidos do LinkedIn logado (melhor candidato, rede, salário...), guardados como JSON."""
    try:
        v["sinais"] = json.loads(v["sinais"]) if v.get("sinais") else None
    except (TypeError, ValueError):
        v["sinais"] = None


def _vaga_ou_404(vaga_id: int) -> dict[str, Any]:
    v = db.obter_vaga(vaga_id)
    if not v:
        raise HTTPException(404, "Vaga não encontrada")
    return v


# ---------------- estado ----------------
@app.get("/api/estado")
def estado() -> dict[str, Any]:
    return {
        "ia": ia.disponivel(),
        "perfil": str(config.PERFIL) if config.PERFIL.exists() else None,
        "pasta_vagas": str(config.PASTA_VAGAS),
        "pdf": bool(curriculo._chrome()),
        "estados": db.ESTADOS,
        "casa": distancia.nome_casa(),  # de onde sai a distância das vagas; None até a pessoa dar a localização
        "uf": distancia.uf_casa(),
    }


# ---------------- localização ----------------
# O app só funciona com a localização aproximada: é dela que saem as vagas do seu estado e as distâncias.
# Até a pessoa permitir, nada com dados abre: nem a API nem os currículos (página e PDF) por link direto.
# Ficam livres só a página inicial (que mostra o pedido), os arquivos visuais e o estado/localização.
LIVRES_SEM_LOCAL = {"/", "/favicon.ico", "/api/estado", "/api/localizacao"}
SEM_LOCAL = ("O Radar precisa da sua localização aproximada para buscar vagas perto de você. "
             "Abra o app no navegador e permita a localização.")
PAGINA_SEM_LOCAL = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Radar de Entrevistas: localização necessária</title>
<link rel="stylesheet" href="/static/style.css">
<script>document.documentElement.dataset.tema = (localStorage.getItem("tema") === "escuro" ||
  ((localStorage.getItem("tema") || "auto") === "auto" && matchMedia("(prefers-color-scheme: dark)").matches)) ? "escuro" : "claro";</script>
</head><body class="sem-local">
<main class="portao bloqueio">
  <p class="portao-marca">Radar de Entrevistas</p>
  <section class="portao-cartao" aria-labelledby="t">
    <h1 id="t">Currículo bloqueado sem localização</h1>
    <p id="portao-texto">O Radar só mostra vagas e currículos depois que você permite a localização aproximada.
    Abra o app, permita a localização e volte a este link.</p>
    <a class="btn" id="portao-botao" href="/">Abrir o Radar</a>
  </section>
</main></body></html>"""


def _livre_sem_local(caminho: str) -> bool:
    return caminho in LIVRES_SEM_LOCAL or caminho.startswith("/static/")


@app.middleware("http")
async def _exige_localizacao(request, chamar):
    caminho = request.url.path
    if not _livre_sem_local(caminho) and not distancia.casa():
        if caminho.startswith("/api/"):
            return JSONResponse({"detail": SEM_LOCAL, "sem_localizacao": True}, status_code=428)
        return HTMLResponse(PAGINA_SEM_LOCAL, status_code=428)  # currículo em página ou PDF aberto por link
    return await chamar(request)


class Ponto(BaseModel):
    lat: float
    lon: float


@app.get("/api/localizacao")
def localizacao() -> dict[str, Any]:
    c = distancia.casa()
    return {"nome": c[0], "uf": c[1]} if c else {"nome": None, "uf": None}


@app.post("/api/localizacao")
def salvar_localizacao(p: Ponto) -> dict[str, Any]:
    """Recebe o ponto aproximado do navegador e guarda só o município mais próximo (data/localizacao.json)."""
    try:
        return distancia.salvar_localizacao(p.lat, p.lon)
    except distancia.ForaDoBrasil as e:
        raise HTTPException(422, "A localização fica fora do Brasil, e o Radar busca vagas brasileiras perto de você.") from e


# ---------------- busca no LinkedIn ----------------
@app.get("/api/buscar")
def buscar(q: str, local: str = "Brasil", modalidade: str = "", periodo: str = "", nivel: str = "", pagina: int = 0):
    try:
        r = busca.buscar(q, local=local, modalidade=modalidade, periodo=periodo, nivel=nivel, pagina=pagina)
    except rede.ErroRede as e:
        raise HTTPException(502, f"O LinkedIn não respondeu agora ({e}). Tente de novo em alguns minutos.") from e
    salvas = {v["linkedin_id"]: v for v in db.listar_vagas() if v.get("linkedin_id")}
    for v in r["vagas"]:
        salva = salvas.get(v["linkedin_id"]) or {}
        v["salva_id"] = salva.get("id")
        v["excluida"] = salva.get("status") == "excluida"
    return r


class LerTextos(BaseModel):
    vagas: list[dict[str, Any]]


@app.post("/api/buscar/textos")
def buscar_textos(pedido: LerTextos):
    """Lê o texto de até 6 vagas da busca: modelo de trabalho e tecnologias para os filtros da tela."""
    return busca.ler_textos(pedido.vagas, limite=6)


@app.get("/api/linkedin/vaga/{jid}")
def previa_vaga(jid: str):
    try:
        return linkedin.detalhe_vaga(jid)
    except rede.ErroRede as e:
        raise HTTPException(502, str(e)) from e


# ---------------- vagas ----------------
class NovaVaga(BaseModel):
    linkedin_id: str | None = None
    url: str | None = None
    titulo: str | None = None
    empresa: str | None = None
    local: str | None = None
    descricao: str | None = None
    status: str | None = None
    perfil_id: int | None = None  # perfil de busca; sem ele, o app sugere um pelo título


_ADERENCIA: dict[tuple[int, str, float], int | None] = {}  # (id, atualizado_em, versão do perfil) -> aderência


def _com_modelo(v: dict[str, Any], desc: str) -> None:
    """Modelo marcado à mão vale mais; senão, o que o título e o texto da vaga dizem."""
    # O local às vezes diz o modelo ("Itajaí, SC (presencial)") quando o texto não diz.
    v["modelo_texto"] = linkedin.modelo_trabalho(v.get("titulo"), desc) or linkedin.modelo_trabalho(v.get("local"))
    v["modelo_manual"] = bool(v.get("modelo"))
    v["modelo"] = v.get("modelo") or v["modelo_texto"]
    # Dias presenciais por semana: só fazem sentido na híbrida.
    v["dias_texto"] = linkedin.dias_presenciais(desc)
    v["dias_manual"] = v.get("dias_presencial")
    v["dias_presencial"] = (v["dias_manual"] or v["dias_texto"]) if v["modelo"] == "híbrido" else None
    # Para os filtros: tecnologias citadas, distância em linha reta de casa e se a vaga é do seu estado.
    v["tecnologias"] = tecnologias.encontrar(v.get("titulo"), desc)
    v["distancia_km"] = distancia.km(v.get("local"))
    v["regiao"] = linkedin.regiao(v.get("local"))


@app.get("/api/vagas")
def vagas():
    """Vagas do quadro, com o modelo de trabalho (lido do texto) e a aderência ao perfil."""
    lista = db.listar_vagas(com_descricao=True)
    perfil, versao = None, 0.0
    if config.PERFIL.exists():
        versao = config.PERFIL.stat().st_mtime  # perfil mudou: recalcula
        try:
            perfil = curriculo.carregar_perfil()
        except Exception:  # perfil malformado não pode derrubar o quadro
            perfil = None
    for v in lista:
        desc = v.pop("descricao", None) or ""
        _com_modelo(v, desc)
        _com_sinais(v)
        chave = (v["id"], v["atualizado_em"], versao)
        if chave not in _ADERENCIA:
            _ADERENCIA[chave] = curriculo.analisar({**v, "descricao": desc}, perfil)["aderencia"] if perfil and desc else None
        v["aderencia"] = _ADERENCIA[chave]
    return lista


@app.post("/api/vagas")
def criar_vaga(nova: NovaVaga):
    dados: dict[str, Any] = {k: v for k, v in nova.model_dump().items() if v}
    jid = nova.linkedin_id or (linkedin.id_da_vaga(nova.url) if nova.url else None)
    if jid:
        try:
            det = linkedin.detalhe_vaga(jid)
            dados = {**{k: v for k, v in det.items() if v and k in db.CAMPOS_VAGA}, **dados}
            dados["linkedin_id"] = jid
        except rede.ErroRede as e:
            if not dados.get("titulo"):
                raise HTTPException(502, f"Não consegui abrir a vaga no LinkedIn: {e}") from e
    if not dados.get("titulo"):
        raise HTTPException(400, "Informe o link da vaga do LinkedIn ou ao menos o título.")
    if not dados.get("perfil_id"):  # veio sem perfil (link colado, por exemplo): sugere pelo título
        dados["perfil_id"] = perfis.sugerir(dados.get("titulo"), db.listar_perfis())
    try:
        return db.criar_vaga(dados)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/vagas/{vaga_id}")
def vaga(vaga_id: int):
    v = _vaga_ou_404(vaga_id)
    _com_modelo(v, v.get("descricao") or "")
    _com_sinais(v)
    v["entrevistas"] = db.listar_entrevistas(vaga_id)
    v["curriculo"] = _com_html_cv(db.ultimo_curriculo(vaga_id))
    v["pesquisa"] = _com_html_pesquisa(db.ultima_pesquisa(vaga_id))
    return v


def _com_html_cv(cv: dict[str, Any] | None) -> dict[str, Any] | None:
    if cv:
        cv["analise_html"] = curriculo.renderizar(cv["analise"])
    return cv


def _com_html_pesquisa(p: dict[str, Any] | None) -> dict[str, Any] | None:
    if p:
        p["resumo_html"] = curriculo.renderizar(p["resumo"])
    return p


@app.patch("/api/vagas/{vaga_id}")
def editar_vaga(vaga_id: int, dados: dict[str, Any]):
    _vaga_ou_404(vaga_id)
    try:
        v = db.atualizar_vaga(vaga_id, dados)
        if v:
            _com_modelo(v, v.get("descricao") or "")
        return v
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/vagas/{vaga_id}/atualizar-linkedin")
def recarregar_vaga(vaga_id: int):
    v = _vaga_ou_404(vaga_id)
    if not v.get("linkedin_id"):
        raise HTTPException(400, "Esta vaga não veio do LinkedIn.")
    try:
        det = linkedin.detalhe_vaga(v["linkedin_id"])
    except rede.ErroRede as e:
        raise HTTPException(502, str(e)) from e
    return db.atualizar_vaga(vaga_id, {k: val for k, val in det.items() if val and k in db.CAMPOS_VAGA})


@app.delete("/api/vagas/{vaga_id}")
def apagar_vaga(vaga_id: int):
    db.apagar_vaga(vaga_id)
    return {"ok": True}


# ---------------- currículo ----------------
@app.post("/api/vagas/{vaga_id}/curriculo")
def gerar_curriculo(vaga_id: int, usar_ia: bool = True):
    v = _vaga_ou_404(vaga_id)
    if not (v.get("descricao") or "").strip():
        raise HTTPException(400, "A vaga não tem descrição. Recarregue do LinkedIn ou cole o texto.")
    p = db.obter_perfil(v["perfil_id"]) if v.get("perfil_id") else None
    if p and (p.get("titulo") or p.get("nome")):  # o título no topo do currículo é o do perfil de busca da vaga
        v = {**v, "titulo_cv": p.get("titulo") or p["nome"]}
    try:
        r = curriculo.gerar(v, usar_ia=usar_ia)
    except FileNotFoundError as e:
        raise HTTPException(400, str(e)) from e
    arquivos = curriculo.salvar_arquivos(v, r["markdown"], r["analise"])
    db.atualizar_vaga(vaga_id, {"pasta": arquivos["pasta"]})
    salvo = db.salvar_curriculo(vaga_id, r["markdown"], r["analise"], r["gerado_por"], r["idioma"])
    return {**_com_html_cv(salvo), **arquivos, "aderencia": r["aderencia"], "aviso": r["aviso"],
            "lacunas": r["lacunas"]}


class TextoCV(BaseModel):
    markdown: str


@app.put("/api/vagas/{vaga_id}/curriculo")
def editar_curriculo(vaga_id: int, corpo: TextoCV):
    v = _vaga_ou_404(vaga_id)
    cv = db.ultimo_curriculo(vaga_id)
    if not cv:
        raise HTTPException(404, "Gere o currículo primeiro.")
    db.atualizar_curriculo(cv["id"], corpo.markdown)
    arquivos = curriculo.salvar_arquivos(v, corpo.markdown, cv["analise"])
    return {"ok": True, **arquivos}


@app.get("/vagas/{vaga_id}/curriculo", response_class=HTMLResponse)
def ver_curriculo(vaga_id: int):
    v = _vaga_ou_404(vaga_id)
    cv = db.ultimo_curriculo(vaga_id)
    if not cv:
        raise HTTPException(404, "Currículo ainda não gerado")
    return curriculo.html_curriculo(cv["markdown"], f"Currículo — {v.get('empresa')}")


@app.get("/vagas/{vaga_id}/curriculo.pdf")
def pdf_curriculo(vaga_id: int):
    v = _vaga_ou_404(vaga_id)
    pasta = v.get("pasta")
    arq = Path(pasta) / "curriculo.pdf" if pasta else None
    if not arq or not arq.exists():
        raise HTTPException(404, "PDF não disponível. Abra o currículo e use Imprimir > Salvar como PDF.")
    nome = f"curriculo_{curriculo.slug(v.get('empresa') or 'vaga')}.pdf"
    return FileResponse(arq, media_type="application/pdf", filename=nome)


# ---------------- perfis de busca ----------------
def _perfil_ou_404(perfil_id: int) -> dict[str, Any]:
    p = db.obter_perfil(perfil_id)
    if not p:
        raise HTTPException(404, "Perfil não encontrado")
    return p


def _sem_perfil() -> list[dict[str, Any]]:
    return [v for v in db.listar_vagas() if not v.get("perfil_id") and v["status"] != "excluida"]


@app.get("/api/perfis")
def listar_perfis():
    return {"perfis": [perfis.para_tela(p) for p in db.listar_perfis()], "sem_perfil": len(_sem_perfil())}


class DadosPerfil(BaseModel):
    nome: str | None = None
    titulo: str | None = None
    foco: str | None = None
    buscas: list[Any] | None = None


def _dados_perfil(d: DadosPerfil) -> dict[str, Any]:
    dados = {k: v for k, v in d.model_dump().items() if v is not None}
    if "buscas" in dados:
        dados["buscas"] = perfis.limpar_buscas(dados["buscas"])
    return dados


@app.post("/api/perfis")
def criar_perfil(d: DadosPerfil):
    try:
        return perfis.para_tela(db.criar_perfil(_dados_perfil(d)))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.patch("/api/perfis/{perfil_id}")
def editar_perfil(perfil_id: int, d: DadosPerfil):
    _perfil_ou_404(perfil_id)
    try:
        return perfis.para_tela(db.atualizar_perfil(perfil_id, _dados_perfil(d)))  # type: ignore[arg-type]
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.delete("/api/perfis/{perfil_id}")
def apagar_perfil(perfil_id: int):
    """Apaga o perfil; as vagas dele ficam no quadro sem perfil e os arquivos do currículo continuam na pasta."""
    _perfil_ou_404(perfil_id)
    db.apagar_perfil(perfil_id)
    return {"ok": True}


@app.post("/api/perfis/distribuir")
def distribuir_vagas():
    """Sugere um perfil para cada vaga que está sem perfil, pelo título. Quem já tem perfil não muda."""
    todos = db.listar_perfis()
    pares = {}
    for v in _sem_perfil():
        pid = perfis.sugerir(v.get("titulo"), todos)
        if pid:
            pares[v["id"]] = pid
    db.definir_perfil_das_vagas(pares)
    return {"distribuidas": len(pares), "sem_perfil": len(_sem_perfil())}


@app.post("/api/perfis/{perfil_id}/curriculo")
def gerar_curriculo_perfil(perfil_id: int):
    p = _perfil_ou_404(perfil_id)
    try:
        r = perfis.gerar_base(p)
    except FileNotFoundError as e:
        raise HTTPException(400, str(e)) from e
    arqs = perfis.salvar_arquivos(p, r["markdown"])
    salvo = db.salvar_curriculo_perfil(perfil_id, r["markdown"], r["analise"])
    return {**perfis.para_tela(salvo), **arqs, "lacunas": r["lacunas"], "ignorados": r["ignorados"]}  # type: ignore[arg-type]


@app.get("/api/perfis/{perfil_id}/curriculo")
def texto_curriculo_perfil(perfil_id: int):
    p = _perfil_ou_404(perfil_id)
    if not (p.get("curriculo") or "").strip():
        raise HTTPException(404, "Gere o currículo base primeiro.")
    return {"markdown": p["curriculo"], "analise_html": curriculo.renderizar(p.get("curriculo_analise") or "")}


@app.put("/api/perfis/{perfil_id}/curriculo")
def editar_curriculo_perfil(perfil_id: int, corpo: TextoCV):
    p = _perfil_ou_404(perfil_id)
    if not (p.get("curriculo") or "").strip():
        raise HTTPException(404, "Gere o currículo base primeiro.")
    db.salvar_curriculo_perfil(perfil_id, corpo.markdown)
    return {"ok": True, **perfis.salvar_arquivos(p, corpo.markdown)}


@app.get("/perfis/{perfil_id}/curriculo", response_class=HTMLResponse)
def ver_curriculo_perfil(perfil_id: int):
    p = _perfil_ou_404(perfil_id)
    if not (p.get("curriculo") or "").strip():
        raise HTTPException(404, "Currículo base ainda não gerado")
    return curriculo.html_curriculo(p["curriculo"], f"Currículo — {p.get('nome')}")


@app.get("/perfis/{perfil_id}/curriculo.pdf")
def pdf_curriculo_perfil(perfil_id: int):
    p = _perfil_ou_404(perfil_id)
    arq = perfis.arquivos(p)["pdf"]
    if not arq.exists():
        raise HTTPException(404, "PDF não disponível. Abra o currículo e use Imprimir > Salvar como PDF.")
    return FileResponse(arq, media_type="application/pdf", filename=f"curriculo_{curriculo.slug(p.get('nome') or 'perfil')}.pdf")


# ---------------- habilidades: raio-X do mercado e trilha ----------------
_coleta: dict[str, Any] = {"rodando": False, "mensagem": "", "erro": None}


def _rodar_coleta(consultas: list[str], por_consulta: int, local: str, nivel: str) -> None:
    def andamento(msg: str) -> None:
        _coleta["mensagem"] = msg

    try:
        mercado.atualizar(consultas, por_consulta, local, nivel, progresso=andamento)
        _coleta["erro"] = None
    except Exception as e:  # noqa: BLE001
        _coleta["erro"] = f"{type(e).__name__}: {e}"[:300]
    finally:
        _coleta["rodando"] = False


@app.get("/api/habilidades")
def habilidades():
    try:
        r = mercado.relatorio()
    except FileNotFoundError as e:
        raise HTTPException(400, str(e)) from e
    base = r["amostra"]["ranking"] or r["quadro"]["ranking"]
    return {**r, "trilha": trilha.montar(base), "coleta": _coleta, "consultas_padrao": mercado.CONSULTAS_PADRAO}


class PedidoColeta(BaseModel):
    consultas: list[str] = []
    por_consulta: int = 15
    local: str = "Brasil"
    nivel: str = ""


@app.post("/api/habilidades/coletar")
def coletar_mercado(p: PedidoColeta):
    if _coleta["rodando"]:
        return _coleta
    por = max(5, min(p.por_consulta, 30))
    _coleta.update(rodando=True, mensagem="começando…", erro=None)
    threading.Thread(target=_rodar_coleta, args=(p.consultas, por, p.local, p.nivel), daemon=True).start()
    return _coleta


@app.patch("/api/trilha/{etapa}")
def editar_trilha(etapa: str, dados: dict[str, Any]):
    if etapa not in {e["id"] for e in trilha.ETAPAS}:
        raise HTTPException(404, "Etapa não encontrada")
    try:
        return db.salvar_trilha(etapa, dados.get("status"), dados.get("notas"))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


# ---------------- navegador do app (contas com login) ----------------
@app.get("/api/navegador/status")
def navegador_status():
    return navegador.status()


@app.post("/api/navegador/login")
def navegador_login():
    try:
        return navegador.abrir_login()
    except navegador.ErroNavegador as e:
        raise HTTPException(409, str(e)) from e


# ---------------- vagas lidas do LinkedIn logado (só leitura, devagar) ----------------
class AdicionarLogado(BaseModel):
    perfil_id: int | None = None


class IgnorarLogado(BaseModel):
    valor: bool = True


class AdicionarMelhores(BaseModel):
    quantidade: int = 10
    nota_minima: int = 60


@app.get("/api/linkedin-logado")
def linkedin_logado_lista():
    return linkedin_logado.listar()


@app.post("/api/linkedin-logado/ler")
def linkedin_logado_ler():
    try:
        return linkedin_logado.comecar()
    except ValueError as e:
        raise HTTPException(429 if "minutos" in str(e) else 409, str(e)) from e


@app.post("/api/linkedin-logado/{jid}/adicionar")
def linkedin_logado_adicionar(jid: str, dados: AdicionarLogado | None = None):
    try:
        return linkedin_logado.adicionar(jid, (dados.perfil_id if dados else None))
    except KeyError as e:
        raise HTTPException(404, "Vaga não encontrada na última leitura do LinkedIn") from e


@app.post("/api/linkedin-logado/{jid}/ignorar")
def linkedin_logado_ignorar(jid: str, dados: IgnorarLogado | None = None):
    linkedin_logado.ignorar(jid, dados.valor if dados else True)
    return {"ok": True}


@app.post("/api/linkedin-logado/adicionar-melhores")
def linkedin_logado_adicionar_melhores(dados: AdicionarMelhores | None = None):
    """Põe no quadro as melhores da última leitura: na sua região, não ignoradas e ainda fora do quadro."""
    d = dados or AdicionarMelhores()
    lista = linkedin_logado.listar()["vagas"]
    escolhidas = [c for c in lista if c["regiao_ok"] and not c["ignorada"] and not c["no_quadro"]
                  and c["nota"] >= d.nota_minima][: max(1, min(d.quantidade, 30))]
    novas = [linkedin_logado.adicionar(c["linkedin_id"]) for c in escolhidas]
    return {"adicionadas": len(novas), "ids": [v["id"] for v in novas]}


# ---------------- pesquisa da empresa ----------------
@app.post("/api/vagas/{vaga_id}/pesquisa")
def pesquisar_empresa(vaga_id: int):
    v = _vaga_ou_404(vaga_id)
    if not v.get("empresa"):
        raise HTTPException(400, "A vaga não tem empresa.")
    dados = pesquisa.pesquisar(v["empresa"], v.get("empresa_slug"), v.get("titulo"))
    perfil_txt = config.PERFIL.read_text(encoding="utf-8") if config.PERFIL.exists() else ""
    texto, origem = pesquisa.resumo(dados, v, perfil_txt)
    dados["resumo_origem"] = origem
    salvo = db.salvar_pesquisa(vaga_id, v["empresa"], dados, texto)
    if v.get("pasta"):
        try:
            (Path(v["pasta"]) / "empresa.md").write_text(texto, encoding="utf-8")
        except OSError:
            pass
    return _com_html_pesquisa(salvo)


# ---------------- entrevistas ----------------
class NovaEntrevista(BaseModel):
    vaga_id: int
    etapa: str
    inicio: str  # "2026-12-20T14:00"
    duracao_min: int = 60
    local: str = ""
    entrevistadores: str = ""
    notas: str = ""


@app.get("/api/entrevistas")
def entrevistas(vaga_id: int | None = None):
    return db.listar_entrevistas(vaga_id)


@app.post("/api/entrevistas")
def criar_entrevista(nova: NovaEntrevista):
    _vaga_ou_404(nova.vaga_id)
    try:
        datetime.fromisoformat(nova.inicio)
    except ValueError as e:
        raise HTTPException(400, "Data/hora inválida") from e
    return db.criar_entrevista(nova.model_dump())


@app.patch("/api/entrevistas/{ent_id}")
def editar_entrevista(ent_id: int, dados: dict[str, Any]):
    r = db.atualizar_entrevista(ent_id, dados)
    if not r:
        raise HTTPException(404, "Entrevista não encontrada")
    return r


@app.delete("/api/entrevistas/{ent_id}")
def apagar_entrevista(ent_id: int):
    db.apagar_entrevista(ent_id)
    return {"ok": True}


def _ics_texto(t: str) -> str:
    return (t or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


@app.get("/api/entrevistas.ics")
def calendario_ics():
    linhas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Radar de Entrevistas//PT-BR", "CALSCALE:GREGORIAN"]
    carimbo = datetime.now().strftime("%Y%m%dT%H%M%S")
    for e in db.listar_entrevistas():
        ini = datetime.fromisoformat(e["inicio"])
        fim = ini + timedelta(minutes=e.get("duracao_min") or 60)
        linhas += [
            "BEGIN:VEVENT",
            f"UID:radar-entrevista-{e['id']}@local",
            f"DTSTAMP:{carimbo}",
            f"DTSTART:{ini.strftime('%Y%m%dT%H%M%S')}",
            f"DTEND:{fim.strftime('%Y%m%dT%H%M%S')}",
            f"SUMMARY:{_ics_texto(e['etapa'] + ' — ' + (e.get('vaga_empresa') or ''))}",
            f"LOCATION:{_ics_texto(e.get('local') or '')}",
            f"DESCRIPTION:{_ics_texto((e.get('vaga_titulo') or '') + chr(10) + (e.get('notas') or ''))}",
            "END:VEVENT",
        ]
    linhas.append("END:VCALENDAR")
    return Response("\r\n".join(linhas) + "\r\n", media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="entrevistas.ics"'})


# ---------------- página ----------------
@app.get("/", response_class=HTMLResponse)
def inicio():
    return (ESTATICOS / "index.html").read_text(encoding="utf-8")


@app.middleware("http")
async def _sem_cache_velho(request, call_next):
    """O navegador confere a versão a cada carga, assim uma atualização do app aparece sem Ctrl+F5."""
    resposta = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        resposta.headers["Cache-Control"] = "no-cache"
    return resposta


app.mount("/static", StaticFiles(directory=ESTATICOS), name="static")
