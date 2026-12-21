"""Análise da vaga e currículo sob medida, a partir de perfil/experiencias.md (fonte da verdade).

Regra de ouro (a mesma do CLAUDE.md da pasta carreira): nunca inventar. O gerador local só
seleciona, reordena e limpa o que já está no perfil, escolhendo item a item pela descrição da vaga. Com IA configurada, ela reescreve com o
vocabulário da vaga, com a mesma proibição de acrescentar fatos.
"""
from __future__ import annotations

import glob
import hashlib
import html as html_lib
import os
import re
import subprocess
import tempfile
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import markdown as md

from . import config, ia, termos

# ---------------------------------------------------------------- perfil


@dataclass
class No:
    texto: str
    filhos: list["No"] = field(default_factory=list)

    def tudo(self) -> str:
        return " ".join([self.texto, *(f.tudo() for f in self.filhos)])


@dataclass
class Cargo:
    cargo: str
    empresa: str
    periodo: str
    detalhe: str
    itens: list[No]

    def tudo(self) -> str:
        return " ".join([self.cargo, self.empresa, *(i.tudo() for i in self.itens)])


@dataclass
class Perfil:
    bruto: str
    secoes: dict[str, list[str]]
    cargos: list[Cargo]
    idioma: str = "pt"
    original: "Perfil | None" = None  # na versão traduzida, o perfil em português de onde ela saiu


# Textos fixos do currículo em cada idioma.
TEXTOS = {
    "pt": {"resumo": "Resumo profissional", "competencias": "Competências", "principais": "Principais",
           "experiencia": "Experiência profissional", "anteriores": "Experiências anteriores", "projetos": "Projetos",
           "formacao": "Formação", "cursos": "Certificações e cursos", "idiomas": "Idiomas", "stack": "Tecnologias",
           "outro": "Outro projeto no cargo", "outros": "Outros projetos no cargo"},
    "en": {"resumo": "Professional Summary", "competencias": "Skills", "principais": "Key skills",
           "experiencia": "Professional Experience", "anteriores": "Earlier Experience", "projetos": "Projects",
           "formacao": "Education", "cursos": "Certifications and Courses", "idiomas": "Languages", "stack": "Technologies",
           "outro": "Other project in this role", "outros": "Other projects in this role"},
}

# Itens do perfil que são anotações internas, não conteúdo de currículo.
PULAR = re.compile(
    r"^(nota\b|contexto|meu papel|concorrente de refer[êe]ncia|compet[êe]ncias marcadas|ferramentas/metodologia|"
    r"infra/pr[áa]ticas|nenhum|banco de dados \(vale)",
    re.IGNORECASE,
)
ELEVAR = re.compile(r"^(projetos|projetos em que atuei|responsabilidades)\b", re.IGNORECASE)
CABECALHO_CARGO = re.compile(r"^###\s+(.*?)\s+[—–-]\s+(.*?)\s+\((.*?)\)\s*(?:·\s*(.*))?$")


def limpar(texto: str) -> str:
    """Tira marcações de pendência ([?]) e negrito; devolve '' se não sobrar conteúdo."""
    if "[?]" in texto:
        texto = re.split(r"\*{0,2}\s*\[\?\]", texto)[0]
        if texto.replace("*", "").strip().endswith(":"):
            return ""  # só o rótulo sobrou: a informação ainda está pendente
    texto = texto.replace("**", "").strip()
    texto = re.sub(r"\s+", " ", texto)
    texto = texto.rstrip(" ;,:(-—")
    return texto if len(re.sub(r"\W", "", texto)) > 2 else ""


def _arvore(linhas: list[str]) -> list[No]:
    raiz: list[No] = []
    pilha: list[tuple[int, No]] = []
    for linha in linhas:
        if not linha.strip():
            continue
        m = re.match(r"^(\s*)[-*]\s+(.*)$", linha)
        if not m:
            if pilha:  # continuação da linha anterior
                pilha[-1][1].texto += " " + linha.strip()
            continue
        nivel = len(m.group(1).replace("\t", "  ")) // 2
        no = No(m.group(2).strip())
        while pilha and pilha[-1][0] >= nivel:
            pilha.pop()
        (pilha[-1][1].filhos if pilha else raiz).append(no)
        pilha.append((nivel, no))
    return raiz


def carregar_perfil(caminho: Path | None = None) -> Perfil:
    caminho = caminho or config.PERFIL
    if not caminho.exists():
        raise FileNotFoundError(f"Perfil não encontrado em {caminho}. Configure CARREIRA_DIR.")
    bruto = caminho.read_text(encoding="utf-8")
    secoes: dict[str, list[str]] = {}
    cargos: list[Cargo] = []
    secao = ""
    cargo_atual: tuple[re.Match, list[str]] | None = None

    def fechar_cargo():
        nonlocal cargo_atual
        if cargo_atual:
            m, ls = cargo_atual
            cargos.append(Cargo(m.group(1), m.group(2), m.group(3), m.group(4) or "", _arvore(ls)))
            cargo_atual = None

    for linha in bruto.splitlines():
        if linha.startswith("## "):
            fechar_cargo()
            secao = linha[3:].strip()
            secoes[secao] = []
            continue
        if linha.startswith("### "):
            fechar_cargo()
            m = CABECALHO_CARGO.match(linha.strip())
            if m:
                cargo_atual = (m, [])
            continue
        if cargo_atual:
            cargo_atual[1].append(linha)
        elif secao:
            secoes[secao].append(linha)
    fechar_cargo()
    return Perfil(bruto, secoes, cargos)


def assinatura(caminho: Path) -> str:
    """Impressão curta do arquivo: diz se a tradução ainda corresponde ao perfil em português."""
    return hashlib.sha256(caminho.read_bytes()).hexdigest()[:12]


def perfil_no_idioma(lingua: str) -> tuple[Perfil, str | None]:
    """O perfil no idioma da vaga e um aviso, se houver. A tradução fica em perfil/experiencias.en.md, com a mesma
    estrutura do original; contatos e o que ela não repetir vêm do perfil em português."""
    perfil = carregar_perfil()
    if lingua != "en":
        return perfil, None
    arq = config.PERFIL.with_name("experiencias.en.md")
    if not arq.exists():
        return perfil, "A vaga está em inglês, mas o currículo saiu em português: falta a versão em inglês do seu perfil."
    traduzido = carregar_perfil(arq)
    traduzido.idioma, traduzido.original = "en", perfil
    if assinatura(config.PERFIL) not in traduzido.bruto:
        return traduzido, "Seu perfil em português mudou depois da tradução: o currículo em inglês pode estar sem as novidades."
    return traduzido, None


def _secao(perfil: Perfil, inicio: str) -> list[No]:
    for nome, linhas in perfil.secoes.items():
        if nome.lower().startswith(inicio.lower()):
            return _arvore(linhas)
    return []


def projetos(perfil: Perfil) -> list[No]:
    """Projetos da seção "Projetos": só os que têm detalhes; linhas soltas ali são anotações."""
    return [n for n in _secao(perfil, "Projetos") if n.filhos and limpar(n.texto)]


def dados_pessoais(perfil: Perfil) -> dict[str, str]:
    dados = dados_pessoais(perfil.original) if perfil.original else {}
    for no in _secao(perfil, "Dados pessoais"):
        if ":" not in no.texto:
            continue
        chave, valor = no.texto.split(":", 1)
        valor = limpar(valor)
        if valor:
            dados[chave.strip().lower()] = valor
    if "nome" in dados:
        dados["nome"] = re.sub(r"\s*\(.*$", "", dados["nome"]).strip()
    return dados


# ---------------------------------------------------------------- vaga


def idioma(texto: str) -> str:
    t = f" {texto.lower()} "
    pt = sum(t.count(w) for w in [" de ", " para ", " com ", " você ", " experiência ", " que ", " e "])
    en = sum(t.count(w) for w in [" the ", " and ", " with ", " you ", " experience ", " to ", " of "])
    return "en" if en > pt else "pt"


SECAO_DIFERENCIAL = re.compile(
    r"(diferencia|desej[áa]v|ser[áa] um plus|nice to have|bonus|preferred|plus|pontos? extras?)", re.IGNORECASE
)


def classificar_termos(descricao: str) -> dict[str, dict[str, str]]:
    """Para cada termo da vaga: grafia usada e se aparece como requisito ou diferencial."""
    resultado: dict[str, dict[str, str]] = {}
    trecho = "requisito"
    for linha in descricao.splitlines():
        curta = linha.strip()
        if curta and len(curta) < 80 and SECAO_DIFERENCIAL.search(curta):
            trecho = "diferencial"
        elif curta and len(curta) < 60 and curta.endswith(":") and not SECAO_DIFERENCIAL.search(curta):
            trecho = "requisito"
        for nome, grafia in termos.encontrar(linha).items():
            resultado.setdefault(nome, {"grafia": grafia, "tipo": trecho})
    return resultado


def evidencia(perfil: Perfil, nome: str) -> str:
    direta = _evidencia_direta(perfil, nome)
    if direta:
        return direta
    for outro in termos.IMPLICA.get(nome, []):
        ev = _evidencia_direta(perfil, outro)
        if ev:
            return f"(via {outro}) {ev}"
    return ""


def _evidencia_direta(perfil: Perfil, nome: str) -> str:
    pads = termos.padroes(nome)
    # Primeiro procura em conteúdo de verdade; anotações internas (Contexto, etc.) só se não houver outro.
    for aceitar_anotacoes in (False, True):
        for c in perfil.cargos:
            for no in _achatar(c.itens):
                t = limpar(no.texto)
                if not t or (PULAR.search(t) and not aceitar_anotacoes):
                    continue
                if any(p.search(t) for p in pads):
                    return f"{c.empresa}: {t[:140]}{'…' if len(t) > 140 else ''}"
        for p_ in projetos(perfil):
            for no in _achatar([p_]):
                t = limpar(no.texto)
                if not t or (PULAR.search(t) and not aceitar_anotacoes):
                    continue
                if any(p.search(t) for p in pads):
                    return f"Projeto {limpar(p_.texto)[:60]}: {t[:140]}{'…' if len(t) > 140 else ''}"
    for no in _secao(perfil, "Habilidades"):
        t = limpar(no.texto)
        if t and any(p.search(t) for p in pads):
            return f"Habilidades: {t[:140]}"
    idiomas = dados_pessoais(perfil).get("idiomas") or ""
    if idiomas and any(p.search(idiomas) for p in pads):
        return f"Idiomas: {idiomas[:140]}"
    return ""


def _achatar(nos: list[No]) -> list[No]:
    saida = []
    for n in nos:
        saida.append(n)
        saida.extend(_achatar(n.filhos))
    return saida


def analisar(vaga: dict[str, Any], perfil: Perfil) -> dict[str, Any]:
    desc = vaga.get("descricao") or ""
    classes = classificar_termos(f"{vaga.get('titulo', '')}\n{desc}")
    tenho, faltam = [], []
    for nome, info in classes.items():
        ev = evidencia(perfil, nome)
        item = {"termo": nome, **info, "evidencia": ev}
        (tenho if ev else faltam).append(item)
    total = len(classes) or 1
    peso = lambda xs: sum(2 if x["tipo"] == "requisito" else 1 for x in xs)  # noqa: E731
    aderencia = round(100 * peso(tenho) / max(peso(tenho) + peso(faltam), 1))
    return {
        "idioma": idioma(desc),
        "termos": classes,
        "tenho": tenho,
        "faltam": faltam,
        "aderencia": aderencia if classes else None,
        "total_termos": total if classes else 0,
    }


def analise_markdown(vaga: dict[str, Any], a: dict[str, Any], montagem: dict[str, list[str]] | None = None) -> str:
    def tabela(itens, tipo):
        linhas = [x for x in itens if x["tipo"] == tipo]
        if not linhas:
            return "_Nenhum termo identificado._\n"
        out = ["| Requisito | Tenho? | Evidência (experiência/projeto) |", "|---|---|---|"]
        for x in linhas:
            out.append(f"| {x['grafia']} | {'Sim' if x['evidencia'] else 'Não'} | {x['evidencia'] or '—'} |")
        return "\n".join(out) + "\n"

    todos = a["tenho"] + a["faltam"]
    partes = [
        f"# Análise — {vaga.get('empresa') or 'Empresa'} / {vaga.get('titulo') or 'Cargo'}",
        "",
        f"- Link: {vaga.get('url') or '—'}",
        f"- Data: {date.today().isoformat()}",
        f"- Status: {vaga.get('status') or 'salva'}",
        f"- Idioma da vaga: {'inglês' if a['idioma'] == 'en' else 'português'}",
        f"- Aderência estimada (termos da vaga presentes no perfil): {a['aderencia']}%"
        if a["aderencia"] is not None
        else "- Aderência estimada: sem termos reconhecidos na descrição",
        "",
        "## Requisitos obrigatórios",
        tabela(todos, "requisito"),
        "## Diferenciais",
        tabela(todos, "diferencial"),
        "## Palavras-chave da vaga",
        *(f"- {x['grafia']}" for x in todos),
        "",
        "## Lacunas / perguntas para você",
    ]
    if a["faltam"]:
        partes += [
            f"- **{x['grafia']}** ({x['tipo']}): você tem experiência? Se tiver, registre em "
            "`perfil/experiencias.md` antes de gerar de novo; se não, prepare como vai falar disso na entrevista."
            for x in a["faltam"]
        ]
    else:
        partes.append("- Nenhuma lacuna entre os termos reconhecidos.")
    partes += ["", "## Estratégia do currículo"]
    if montagem:
        entrou, total = montagem["itens"]
        partes.append(f"- Entraram {entrou} dos {total} itens do seu perfil, escolhidos pela descrição desta vaga. "
                      "O perfil continua completo; nada foi apagado.")
        for rotulo, chave in [("Projetos em destaque", "destaques"), ("Projetos só citados ou fora desta versão", "projetos_fora"),
                              ("Cargos antigos resumidos em uma linha", "resumidos")]:
            if montagem[chave]:
                partes.append(f"- {rotulo}: {'; '.join(montagem[chave])}.")
    partes.append("- Palavras-chave escritas como aparecem na vaga.")
    if a["idioma"] == "en":
        partes.append("- A vaga está em inglês: " + (
            "o currículo saiu em inglês, da versão traduzida do seu perfil (`perfil/experiencias.en.md`). Releia antes de enviar."
            if a.get("idioma_cv") == "en" else "o currículo ficou em português, porque falta `perfil/experiencias.en.md`."))
    return "\n".join(partes) + "\n"


# ---------------------------------------------------------------- currículo local
#
# O perfil guarda tudo; o currículo leva só o que esta vaga pede, em até PAGINAS_MAX páginas.
# 1. Cada item do perfil ganha nota pelos termos, assunto e palavras da descrição da vaga.
# 2. Entra um item por vez, o de maior nota por linha ocupada. Termo já mostrado vale menos,
#    então o currículo cobre mais requisitos em vez de repetir o mesmo.
# 3. Todo cargo continua na cronologia; os antigos que não ajudam nesta vaga viram uma linha.

PAGINAS_MAX = 2
LINHAS_MAX = 101  # estimativa do que cabe em duas páginas A4 com o CSS_CV; gerar() confere no PDF
COLUNAS = 112
MAX_POR_GRUPO = 5
MAX_PROJETOS = 3  # por cargo, em detalhe; os outros são citados em uma linha
NOTA_MINIMA = 0.9
ANOS_ANTIGO = 4

TEMAS: dict[str, re.Pattern] = {
    "analise": re.compile(
        r"requisitos|hist[óo]rias? de usu[áa]rio|especifica[çc]|desenho t[ée]cnico|\berp\b|protheus|regras? de neg[óo]cio|"
        r"requirements|user stor|specification|technical design|business (?:rules|needs)|accounting|analyst|"
        r"processos|fiscal|cont[áa]bil|analista|\badvpl\b|necessidades de neg[óo]cio", re.IGNORECASE),
    "integracao": re.compile(r"integra[çc]|\bapis?\b|webhook|sincroniza|\bfilas?\b|integrat|\bsync|\bqueues?\b|pub/sub|mensageria", re.IGNORECASE),
    "frontend": re.compile(
        r"front[\s-]?end|\breact\b|next\.?js|\bui\b|\bux\b|interface|telas?\b|\bscreens?\b|components|landing|\bcss\b|componentes", re.IGNORECASE),
    "backend": re.compile(
        r"back[\s-]?end|node\.?js|microsservi|microservi|banco de dados|\bsql\b|escal[áa]ve|desempenho|performance|motor|databases?|scalab|\bengine\b",
        re.IGNORECASE),
    "mobile": re.compile(r"\bmobile\b|react native|\bapp\b|aplicativo|celular|\bexpo\b", re.IGNORECASE),
    "ia_dados": re.compile(
        r"\bia\b|\bai\b|intelig[êe]ncia artificial|\bllms?\b|gemini|bigquery|machine learning|dashboards?|pain[ée]is|"
        r"relat[óo]rios?|artificial intelligence|\breports?\b|reporting", re.IGNORECASE),
    "qualidade": re.compile(r"\btestes?\b|\bqa\b|qualidade de software|\btdd\b|playwright|vitest|seguran[çc]a|\btests?\b|\btesting\b|security|\b2fa\b", re.IGNORECASE),
    "infra": re.compile(r"\bredes?\b(?! socia)|\blan\b|\bwan\b|monitoramento|infraestrutura|\bnetworks?\b|monitoring|infrastructure|devops|docker|jenkins|ci/cd", re.IGNORECASE),
}

PALAVRAS_COMUNS = set(
    "para como com que uma dos das por mais entre sobre seus suas pela pelo nas nos aos quando onde cada todo todos todas "
    "sistema sistemas empresa empresas desenvolvimento desenvolvedor desenvolvedora desenvolver desenvolvi projeto projetos "
    "experiencia experiencias trabalho trabalhar time times equipe equipes pessoa pessoas area areas conhecimento "
    "conhecimentos solucao solucoes tecnologia tecnologias ferramenta ferramentas vaga vagas atuar atuacao participar "
    "participei nosso nossa nossos nossas voce requisitos responsabilidades beneficios vale plano meses anos novo novas "
    "novos nova partir ainda alem outros outras mesmo forma ser ter sao esta este essa esse "
    "with that this from have will your their they them work working team teams experience strong ability using including "
    "skills years build building builds built developer develop developed development software engineer engineering system "
    "systems project projects company companies across into over about more other what when where which while able role".split()
)
NUMERO = re.compile(r"\d")
ANO = re.compile(r"\b(?:19|20)\d\d\b|\b2fa\b|\be2e\b|\bg2\b", re.IGNORECASE)
EH_STACK = re.compile(r"^\**stack\s*:", re.IGNORECASE)


def _palavras(texto: str) -> set[str]:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return {p[:7] for p in re.findall(r"[a-z]{4,}", t) if p not in PALAVRAS_COMUNS}


@dataclass
class Item:
    texto: str
    ordem: int
    termos: set[str]
    base: float = 0.0
    entra: bool = False


@dataclass
class Grupo:
    """Um projeto (com título) ou os itens soltos de um cargo (título vazio)."""

    titulo: str
    itens: list[Item]
    stack: list[str]
    ordem: int = 0

    @property
    def aberto(self) -> bool:
        return any(i.entra for i in self.itens)


class Alvo:
    """O que a vaga pede: termos com peso, assuntos e palavras da descrição."""

    def __init__(self, vaga: dict[str, Any], a: dict[str, Any]):
        self.pesos = {k: 2.0 if v["tipo"] == "requisito" else 1.0 for k, v in a["termos"].items()}
        titulo, desc = vaga.get("titulo") or "", vaga.get("descricao") or ""
        for nome in termos.encontrar(titulo):
            self.pesos[nome] = 3.0  # está no título: é o centro da vaga
        conta = {t: 5 * len(r.findall(titulo)) + min(len(r.findall(desc)), 8) for t, r in TEMAS.items()}
        maior = max(conta.values(), default=0) or 1
        self.temas = {t: c / maior for t, c in conta.items()}
        self.palavras = _palavras(f"{titulo}\n{desc}")

    def termos_em(self, texto: str) -> set[str]:
        achados = set()
        for nome in self.pesos:
            if any(p.search(texto) for x in (nome, *termos.IMPLICA.get(nome, [])) for p in termos.padroes(x)):
                achados.add(nome)
        return achados

    def base(self, texto: str) -> float:
        """Parte da nota que não depende do que já entrou."""
        temas = sorted((self.temas[t] for t, r in TEMAS.items() if r.search(texto)), reverse=True)
        nota = 1.2 * sum(temas[:2])
        nota += min(0.25 * len(_palavras(texto) & self.palavras), 1.0)
        if NUMERO.search(ANO.sub("", texto)):
            nota += 0.8  # resultado com número
        return nota

    def novos(self, achados: set[str], vistos: dict[str, int]) -> float:
        return sum(self.pesos[t] * (1.0, 0.35, 0.12)[min(vistos.get(t, 0), 2)] for t in achados)


def _stack(texto: str) -> list[str]:
    return [i.strip() for i in limpar(texto).split(":", 1)[1].split(",") if i.strip()]


def _grupo(titulo: str, nos: list[No], alvo: Alvo, ordem: int = 0) -> Grupo:
    g = Grupo(titulo, [], [], ordem)

    def visitar(lista: list[No]):
        for no in lista:
            t = limpar(no.texto)
            if not t or PULAR.search(t) or re.search(r"detalhes no cargo", t, re.IGNORECASE):
                continue
            if EH_STACK.match(no.texto):
                g.stack = _stack(no.texto)
                continue
            g.itens.append(Item(t, len(g.itens), alvo.termos_em(t), alvo.base(t)))
            visitar(no.filhos)

    visitar(nos)
    if g.itens:
        g.itens[0].base += 0.8  # o primeiro item explica o que é o projeto (ou o cargo)
    return g


def _grupos(nos: list[No], alvo: Alvo) -> list[Grupo]:
    soltos: list[No] = []
    grupos: list[Grupo] = []

    def visitar(lista: list[No]):
        for no in lista:
            t = limpar(no.texto)
            if not t or PULAR.search(t):
                continue
            if no.filhos and ELEVAR.search(t):
                visitar(no.filhos)
            elif no.filhos:
                grupos.append(_grupo(t, no.filhos, alvo, len(grupos) + 1))
            else:
                soltos.append(no)

    visitar(nos)
    return [g for g in [_grupo("", soltos, alvo), *grupos] if g.itens]


def _altura(texto: str, colunas: int = COLUNAS) -> int:
    return -(-len(texto) // colunas) or 1


def _linha_stack(g: Grupo, alvo: Alvo, rotulo: str = "Tecnologias") -> str:
    itens = sorted(g.stack, key=lambda i: 0 if alvo.termos_em(i) else 1)  # o que a vaga pede vem primeiro
    return f"{rotulo}: " + ", ".join(itens[: max(8, sum(1 for i in itens if alvo.termos_em(i)))])


def _custo_abrir(g: Grupo, alvo: Alvo) -> int:
    return (_altura(g.titulo) if g.titulo else 0) + (_altura(_linha_stack(g, alvo)) if g.stack else 0)


def _fim(periodo: str) -> int:
    if re.search(r"atual|present|hoje", periodo, re.IGNORECASE):
        return date.today().year
    anos = re.findall(r"(?:19|20)\d\d", periodo)
    return int(anos[-1]) if anos else date.today().year


MESES = {m: i for i, par in enumerate(
    ("jan", "fev feb", "mar", "abr apr", "mai may", "jun", "jul", "ago aug", "set sep", "out oct", "nov", "dez dec"), 1) for m in par.split()}
DATA = re.compile(r"(?:\b([a-zç]{3,9})\.?\s*(?:/|\bde\b|\s)\s*|\b(\d{1,2})/)?\b((?:19|20)\d\d)\b", re.IGNORECASE)


def _inicio(periodo: str) -> tuple[int, int]:
    """(ano, mês) em que o período começa: a primeira data escrita nele. Sem data, (0, 0)."""
    m = DATA.search(periodo)
    if not m:
        return (0, 0)
    mes = MESES.get((m.group(1) or "")[:3].lower(), 0) or int(m.group(2) or 0)
    return (int(m.group(3)), mes)


def _cargos_buscados(dp: dict[str, str]) -> list[str]:
    return [c.strip() for c in re.split(r"\s+(?:ou|or)\s+|,|/", dp.get("cargos buscados", "")) if c.strip()]


def _titulo_alvo(dp: dict[str, str], vaga: dict[str, Any], original: dict[str, str] | None = None) -> str:
    """O título do perfil de busca da vaga; sem ele, entre os cargos que a pessoa busca, o mais parecido com a vaga."""
    cargos = _cargos_buscados(dp)
    pedido = (vaga.get("titulo_cv") or "").strip()
    if pedido and original is None:
        return pedido
    if pedido:  # currículo traduzido: os cargos buscados estão na mesma ordem nos dois perfis
        for pt, traduzido in zip(_cargos_buscados(original), cargos):
            if _palavras(pt) == _palavras(pedido):
                return traduzido
    titulo = _palavras((vaga.get("titulo") or "").replace("Desenvolv", "Programad"))
    return max(cargos, key=lambda c: len(_palavras(c.replace("Desenvolv", "Programad")) & titulo), default="")


def _competencias(perfil: Perfil, alvo: Alvo, a: dict[str, Any], rotulo: str = "Principais") -> list[str]:
    linhas = []
    alinhadas = [x["grafia"] for tipo in ("requisito", "diferencial") for x in a["tenho"] if x["tipo"] == tipo]
    if alinhadas:
        linhas.append(f"- **{rotulo}:** " + ", ".join(dict.fromkeys(g if len(g) <= 3 else g[0].upper() + g[1:] for g in alinhadas)))
    outras = []
    for i, n in enumerate(_secao(perfil, "Habilidades")):
        t = limpar(n.texto)
        chave, _, valor = t.partition(":")
        if not valor.strip():
            continue
        partes = [p.strip() for p in re.split(r",\s*(?![^()]*\))", valor) if p.strip()]
        partes.sort(key=lambda p: -sum(alvo.pesos[x] for x in alvo.termos_em(p)))
        nota = sum(alvo.pesos[x] for x in alvo.termos_em(t)) + alvo.base(t)
        uteis = sum(1 for p in partes if alvo.termos_em(p))
        outras.append((nota, uteis, i, f"- **{chave.strip()}:** " + ", ".join(partes[: max(6, uteis)])))
    outras.sort(key=lambda o: (-o[0], o[2]))
    corte = 0.45 * outras[0][0] if outras else 0
    escolhidas = [o for o in outras if o[1] and o[0] >= corte][:5]
    if not any(o[2] == 0 for o in escolhidas):  # a primeira linha do perfil (linguagens) aparece sempre
        escolhidas = escolhidas[:4] + [o for o in outras if o[2] == 0]
    return linhas + [o[3] for o in escolhidas]


def montar(vaga: dict[str, Any], perfil: Perfil, a: dict[str, Any], linhas_max: int = LINHAS_MAX) -> tuple[str, dict[str, list[str]]]:
    """Escolhe o que entra para esta vaga. Devolve o currículo e o resumo do que entrou e do que ficou de fora."""
    alvo = Alvo(vaga, a)
    dp = dados_pessoais(perfil)

    topo = [f"# {dp.get('nome', 'Seu nome')}", ""]
    T = TEXTOS[perfil.idioma]
    titulo = _titulo_alvo(dp, vaga, dados_pessoais(perfil.original) if perfil.original else None)
    contato = [dp.get(k) for k in ["localização", "e-mail / telefone para currículo", "linkedin", "github / portfólio"]]
    topo += [f"**{titulo}**", ""] if titulo else []
    topo += [" · ".join(c for c in contato if c), ""]

    # Resumo: abre com a frase que fala do cargo no topo, mantém a apresentação e completa com o que mais fala com a vaga.
    nos_resumo = [t for t in (limpar(n.tudo()) for n in _secao(perfil, "Resumo")) if t]
    if nos_resumo:
        do_titulo = _palavras(titulo)
        abertura = max(nos_resumo, key=lambda t: len(_palavras(t) & do_titulo))  # empate: a primeira do perfil
        inicio = list(dict.fromkeys([abertura, nos_resumo[0]]))
        outras = sorted((t for t in nos_resumo if t not in inicio), key=lambda t: -(alvo.novos(alvo.termos_em(t), {}) + alvo.base(t)) / _altura(t) ** 0.5)
        topo += [f"## {T['resumo']}", "", *(f"- {r}" for r in (inicio + outras)[:3]), ""]
    topo += [f"## {T['competencias']}", "", *_competencias(perfil, alvo, a, T["principais"]), ""]

    fim: list[str] = []
    formacao = sorted((limpar(n.texto) for n in _secao(perfil, "Formação")), key=_inicio, reverse=True)
    if any(formacao):
        fim += [f"## {T['formacao']}", "", *(f"- {f}" for f in formacao if f), ""]
    cursos = [limpar(n.texto) for n in _secao(perfil, "Certificações")]
    cursos = [c for c in cursos if c and not PULAR.search(c)]
    if cursos:
        fim += [f"## {T['cursos']}", "", *(f"- {c}" for c in cursos), ""]
    if dp.get("idiomas"):
        fim += [f"## {T['idiomas']}", "", f"- {dp['idiomas']}", ""]

    # Ordem cronológica pelo início do trabalho, do mais recente para o mais antigo, seja qual for a ordem no perfil.
    cargos = [(c, _grupos(c.itens, alvo)) for c in sorted(perfil.cargos, key=lambda c: _inicio(c.periodo), reverse=True)]
    pessoais = [_grupo(limpar(p.texto), p.filhos, alvo, i) for i, p in enumerate(projetos(perfil))]
    # Projeto pessoal só entra quando mostra algum termo da vaga.
    fora = [g for g in pessoais if not alvo.termos_em(" ".join([*g.stack, *(i.texto for i in g.itens)]))]
    pessoais = [g for g in pessoais if g.itens and not any(g is f for f in fora)]

    vistos: dict[str, int] = {}
    textos: set[str] = set()  # a mesma frase em dois projetos só aparece uma vez

    def incluir(g: Grupo, item: Item):
        achados = item.termos | (alvo.termos_em(" ".join(g.stack)) if not g.aberto else set())
        item.entra = True
        textos.add(item.texto)
        for t in achados:
            vistos[t] = vistos.get(t, 0) + 1

    def nota(g: Grupo, itens: list[Item]) -> tuple[float, int]:
        achados = set().union(*(i.termos for i in itens))
        valor = alvo.novos(achados, vistos) + sum(i.base for i in itens)
        custo = sum(_altura(i.texto) for i in itens)
        if not g.aberto:
            valor += 0.5 * alvo.novos(alvo.termos_em(" ".join(g.stack)) - achados, vistos)
            custo += _custo_abrir(g, alvo)
            if g.titulo and len(g.itens) == 1:
                valor *= 0.5  # projeto de um item só rende mais citado do que detalhado
        return valor, custo

    def blocos(g: Grupo) -> list[list[Item]]:
        """O que pode entrar a seguir: um item, ou a apresentação do projeto com o melhor item dele."""
        faltam = [i for i in g.itens if not i.entra and i.texto not in textos]
        if g.titulo and not g.aberto and len(faltam) > 1:
            return [[faltam[0], max(faltam[1:], key=lambda i: nota(g, [i])[0])]]
        return [[i] for i in faltam]

    # Cargo antigo só abre em detalhe quando mostra algo da vaga que os cargos recentes não mostram.
    antigo = lambda c: date.today().year - _fim(c.periodo) >= ANOS_ANTIGO  # noqa: E731
    recentes = [g for c, gs in cargos if not antigo(c) for g in gs] + pessoais
    cobertos = set().union(*(alvo.termos_em(" ".join(g.stack)) for g in recentes), *(i.termos for g in recentes for i in g.itens))
    # A lista resumida fica no fim, então só pega os últimos da cronologia: um cargo antigo aberto mantém abertos os mais novos que ele.
    antigos: list[Cargo] = []
    for c, gs in reversed(cargos):
        if not antigo(c) or any(i.termos - cobertos or i.base >= 2.5 for g in gs for i in g.itens):
            break
        antigos.insert(0, c)
    abertos = [(c, gs) for c, gs in cargos if not any(c is x for x in antigos)]
    usado = sum(_altura(l) if l.startswith("- ") else 2 if l.startswith("## ") else 1 if l and l[0] not in "#" else 0
                for l in topo + fim) + 2
    usado += 2 + sum(3 for _ in abertos) + (2 + len(antigos) if antigos else 0)

    # Todo cargo aberto mostra ao menos o melhor bloco.
    for _, gs in abertos:
        opcoes = [(nota(g, b), g, b) for g in gs for b in blocos(g)]
        if opcoes:
            (_, custo), g, b = max(opcoes, key=lambda o: o[0][0] / len(o[2]))
            for i in b:
                incluir(g, i)
            usado += custo

    def encher(minimo: float, so: list[Grupo] | None = None):
        """Põe o bloco de maior nota por linha, um por vez, até encher as páginas."""
        nonlocal usado
        while True:
            opcoes = []
            for gs in [gs for _, gs in abertos] + [pessoais]:
                cheio = sum(1 for g in gs if g.titulo and g.aberto) >= MAX_PROJETOS
                extra = 2 if gs is pessoais and not any(g.aberto for g in gs) else 0
                for g in gs:
                    if so is not None and not any(g is s for s in so):
                        continue
                    if sum(i.entra for i in g.itens) >= MAX_POR_GRUPO or (cheio and g.titulo and not g.aberto):
                        continue
                    for b in blocos(g):
                        valor, custo = nota(g, b)
                        if valor / len(b) >= minimo and usado + custo + extra <= linhas_max:
                            opcoes.append((valor / (custo + extra + 1) ** 0.6, g, b, custo + extra))
            if not opcoes:
                return
            _, g, b, custo = max(opcoes, key=lambda o: o[0])
            for i in b:
                incluir(g, i)
            usado += custo

    def forca(g: Grupo) -> float:
        achados = set().union(alvo.termos_em(" ".join(g.stack)), *(i.termos for i in g.itens if i.entra))
        return alvo.novos(achados, {}) + sum(i.base for i in g.itens if i.entra) / 2

    encher(NOTA_MINIMA)
    # Sobrou espaço: completa os dois projetos que mais falam com a vaga.
    principais = sorted((g for _, gs in abertos for g in gs if g.aberto and g.titulo), key=lambda g: -forca(g))[:2]
    encher(0.0, principais)

    def escrever(gs: list[Grupo]) -> list[str]:
        saida: list[str] = []
        for g in sorted((g for g in gs if g.aberto), key=lambda g: (bool(g.titulo), -forca(g), g.ordem)):
            recuo = "    " if g.titulo else ""  # 4 espaços: é o que o Markdown exige para listas aninhadas
            saida += [f"- **{g.titulo}**"] if g.titulo else []
            saida += [f"{recuo}- {i.texto}" for i in g.itens if i.entra]
            saida += [f"{recuo}- {_linha_stack(g, alvo, T['stack'])}"] if g.stack else []
        citados = [re.sub(r":\s.*$", "", g.titulo) for g in gs if g.titulo and not g.aberto]
        if citados and gs is not pessoais:
            saida.append(f"- {T['outros' if len(citados) > 1 else 'outro']}: {'; '.join(citados)}.")
        return saida

    meio = [f"## {T['experiencia']}", ""]
    for c, gs in abertos:
        detalhe = limpar(c.detalhe)
        meio += [f"### {limpar(c.cargo)} — {limpar(c.empresa)}", f"{c.periodo}{' · ' + detalhe if detalhe else ''}", ""]
        meio += [*(escrever(gs) or ["- (detalhes a completar em perfil/experiencias.md)"]), ""]
    if antigos:
        meio += [f"### {T['anteriores']}", ""]
        meio += [*(f"- {limpar(c.cargo)} — {limpar(c.empresa)} ({c.periodo})" for c in antigos), ""]
    if any(g.aberto for g in pessoais):
        meio += [f"## {T['projetos']}", "", *escrever(pessoais), ""]

    curto = lambda g: re.split(r":\s|\s\(", g.titulo)[0]  # noqa: E731
    grupos = [g for _, gs in abertos for g in gs] + pessoais
    total = sum(len(g.itens) for _, gs in cargos for g in gs) + sum(len(g.itens) for g in pessoais + fora)
    montagem = {
        "destaques": [curto(g) for g in sorted((g for g in grupos if g.aberto and g.titulo), key=lambda g: -forca(g))],
        "projetos_fora": [curto(g) for g in grupos + fora if not g.aberto and g.titulo],
        "resumidos": [f"{limpar(c.cargo)} ({limpar(c.empresa)})" for c in antigos],
        "itens": [str(sum(i.entra for g in grupos for i in g.itens)), str(total)],
    }
    return "\n".join(topo + meio + fim).strip() + "\n", montagem


def curriculo_local(vaga: dict[str, Any], perfil: Perfil, a: dict[str, Any]) -> str:
    return montar(vaga, perfil, a)[0]


def montar_ate_caber(vaga: dict[str, Any], perfil: Perfil, a: dict[str, Any]) -> tuple[str, dict[str, list[str]]]:
    """Confere o número de páginas no PDF de verdade e tira os itens mais fracos até caber."""
    linhas = LINHAS_MAX
    while True:
        texto, montagem = montar(vaga, perfil, a, linhas)
        paginas = contar_paginas(html_curriculo(texto))
        if paginas is None or paginas <= PAGINAS_MAX or linhas <= 60:
            return texto, montagem
        linhas -= 2


# ---------------------------------------------------------------- currículo com IA

SISTEMA_IA = """Você escreve currículos sob medida para uma vaga, em Markdown, otimizados para ATS.
Regras obrigatórias:
1. Nunca invente. Nada de tecnologia, cargo, número, empresa ou resultado que não esteja no PERFIL.
2. Selecione, reordene e reescreva com o vocabulário da vaga; não acrescente fatos.
3. Bullets no formato ação + contexto + resultado, com números quando o perfil tiver.
4. Escreva no idioma da vaga ({idioma}).
5. Títulos de seção padrão, sem tabelas nem colunas; palavras-chave da vaga escritas exatamente como nela.
6. Ignore itens marcados com [?] (são pendências, não fatos confirmados).
7. No máximo 2 páginas (cerca de 900 palavras): escolha só o que esta vaga pede. Mantenha todos os cargos na
   cronologia, pela data de início, do mais recente para o mais antigo; os antigos sem relação com a vaga ficam
   em uma linha cada, no fim, em "Experiências anteriores".
8. Itens que começam com "Nota" são só para entrevista: não use.
9. Responda só com o currículo em Markdown, começando por "# Nome".
{regras_extra}"""


def curriculo_ia(vaga: dict[str, Any], perfil: Perfil, a: dict[str, Any]) -> str:
    regras = ""
    claude_md = config.CARREIRA / "CLAUDE.md"
    if claude_md.exists():
        regras = "\nRegras do dono do perfil (CLAUDE.md):\n" + claude_md.read_text(encoding="utf-8")[:4000]
    sistema = SISTEMA_IA.format(idioma="inglês" if a["idioma"] == "en" else "português", regras_extra=regras)
    pedido = (
        f"PERFIL (fonte da verdade):\n<<<\n{perfil.bruto}\n>>>\n\n"
        f"VAGA: {vaga.get('titulo')} — {vaga.get('empresa')} ({vaga.get('local') or ''})\n<<<\n"
        f"{vaga.get('descricao') or ''}\n>>>\n\n"
        "Termos da vaga que o perfil comprova: " + ", ".join(x["grafia"] for x in a["tenho"]) + "\n"
        "Termos da vaga sem evidência no perfil (NÃO coloque no currículo): "
        + ", ".join(x["grafia"] for x in a["faltam"])
        + "\n\nEscreva o currículo."
    )
    texto = ia.gerar(sistema, pedido).strip()
    texto = re.sub(r"^```(?:markdown|md)?\s*|\s*```$", "", texto).strip()
    return texto + "\n"


# ---------------------------------------------------------------- arquivos


def slug(texto: str, limite: int = 40) -> str:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:limite].strip("-") or "sem-nome"


def pasta_da_vaga(vaga: dict[str, Any]) -> Path:
    if vaga.get("pasta"):
        return Path(vaga["pasta"])
    nome = f"{date.today().isoformat()}_{slug(vaga.get('empresa') or 'empresa', 30)}_{slug(vaga.get('titulo') or 'cargo')}"
    return config.PASTA_VAGAS / nome


def vaga_markdown(vaga: dict[str, Any]) -> str:
    return (
        f"# {vaga.get('titulo')} — {vaga.get('empresa')}\n\n"
        f"- Link: {vaga.get('url') or '—'}\n- Local: {vaga.get('local') or '—'}\n"
        f"- Nível: {vaga.get('nivel') or '—'} · Tipo: {vaga.get('tipo') or '—'}\n"
        f"- Status: {vaga.get('status')}\n- Salva em: {vaga.get('criado_em', '')[:10]}\n\n"
        f"## Descrição (cópia da vaga)\n\n{vaga.get('descricao') or ''}\n"
    )


CSS_CV = """
@page { size: A4; margin: 14mm 15mm; }
body { font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif; color: #1c1f24; font-size: 10pt; line-height: 1.36; max-width: 780px; margin: 24px auto; padding: 0 16px; }
h1 { font-size: 21pt; margin: 0 0 2px; letter-spacing: -0.3px; }
h1 + p { color: #4a5160; margin: 0 0 4px; }
h2 { font-size: 11pt; text-transform: uppercase; letter-spacing: 1.2px; color: #1f4f8a; border-bottom: 1.5px solid #1f4f8a; padding-bottom: 2px; margin: 16px 0 6px; }
h3 { font-size: 11pt; margin: 10px 0 0; }
h3 + p { color: #5a6170; margin: 0 0 4px; font-size: 9.5pt; }
ul { margin: 2px 0 6px; padding-left: 18px; } li { margin: 1px 0; } ul ul { margin: 1px 0 3px; }
@media print { body { margin: 0; padding: 0; } }
"""


def renderizar(texto: str) -> str:
    """Markdown para HTML. O texto pode ter trechos de páginas de terceiros, então HTML cru é escapado."""
    return md.markdown(html_lib.escape(texto or "", quote=False), extensions=["sane_lists", "tables"])


def html_curriculo(markdown_cv: str, titulo: str = "Currículo") -> str:
    corpo = renderizar(markdown_cv)
    lingua = "en" if f"\n## {TEXTOS['en']['experiencia']}" in (markdown_cv or "") else "pt-BR"
    return (
        f'<!doctype html><html lang="{lingua}"><head><meta charset="utf-8"><title>{titulo}</title>'
        f"<style>{CSS_CV}</style></head><body>{corpo}</body></html>"
    )


def _chrome() -> str | None:
    if os.environ.get("CHROME_BIN"):
        return os.environ["CHROME_BIN"]
    candidatos = sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome")))
    return candidatos[-1] if candidatos else None


def gerar_pdf(html: str, destino: Path) -> bool:
    chrome = _chrome()
    if not chrome:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        entrada = Path(tmp) / "cv.html"
        entrada.write_text(html, encoding="utf-8")
        p = subprocess.run(
            [chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
             f"--print-to-pdf={destino}", entrada.as_uri()],
            capture_output=True, text=True, timeout=90,
        )
    return p.returncode == 0 and destino.exists()


def contar_paginas(html: str) -> int | None:
    """Páginas que o currículo ocupa no PDF; None quando não há navegador para conferir."""
    with tempfile.TemporaryDirectory() as tmp:
        destino = Path(tmp) / "cv.pdf"
        try:
            if not gerar_pdf(html, destino):
                return None
        except (OSError, subprocess.SubprocessError):
            return None
        return len(re.findall(rb"/Type\s*/Page\b", destino.read_bytes())) or None


def gerar(vaga: dict[str, Any], usar_ia: bool = True) -> dict[str, Any]:
    perfil = carregar_perfil()
    a = analisar(vaga, perfil)
    montagem = None
    gerado_por = "local"
    aviso = None
    texto = None
    if usar_ia and ia.disponivel():
        try:
            texto = curriculo_ia(vaga, perfil, a)
            gerado_por = ia.disponivel() or "ia"
        except ia.ErroIA as e:
            aviso = f"A IA falhou ({e}); usei o gerador local."
    if texto is None:
        perfil, aviso_idioma = perfil_no_idioma(a["idioma"])
        aviso = " ".join(x for x in (aviso, aviso_idioma) if x) or None
        if perfil.idioma != "pt":  # as evidências da análise saem do mesmo texto que foi para o currículo
            a = analisar(vaga, perfil)
        a["idioma_cv"] = perfil.idioma
        texto, montagem = montar_ate_caber(vaga, perfil, a)
    return {"markdown": texto, "analise": analise_markdown(vaga, a, montagem), "gerado_por": gerado_por, "idioma": a.get("idioma_cv", a["idioma"]),
            "aderencia": a["aderencia"], "aviso": aviso, "lacunas": [x["grafia"] for x in a["faltam"]]}


def salvar_arquivos(vaga: dict[str, Any], cv_md: str, analise: str) -> dict[str, Any]:
    pasta = pasta_da_vaga(vaga)
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "vaga.md").write_text(vaga_markdown(vaga), encoding="utf-8")
    (pasta / "analise.md").write_text(analise, encoding="utf-8")
    (pasta / "curriculo.md").write_text(cv_md, encoding="utf-8")
    html = html_curriculo(cv_md, f"Currículo — {vaga.get('empresa')}")
    (pasta / "curriculo.html").write_text(html, encoding="utf-8")
    pdf_ok = False
    try:
        pdf_ok = gerar_pdf(html, pasta / "curriculo.pdf")
    except (OSError, subprocess.SubprocessError):
        pdf_ok = False
    return {"pasta": str(pasta), "pdf": str(pasta / "curriculo.pdf") if pdf_ok else None}
