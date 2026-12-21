"""Coleta diária: busca vagas novas nas buscas salvas de cada perfil e põe as melhores no quadro.

Usa só a busca pública do LinkedIn (sem login). Respeita a regra de região da busca:
no seu estado (o da localização que o app pediu ao abrir), qualquer modelo; fora dele, só remoto.
Sem localização guardada, não busca nada e avisa na saída.

Uso: .venv/bin/python scripts/coleta_diaria.py [limite=10] [periodo=24h]
Saída: uma linha JSON com o resumo (para a rotina do OpenBot ler).
"""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import re  # noqa: E402

from app import busca, curriculo, db, distancia, linkedin, perfis, rede  # noqa: E402

LIMITE = int(sys.argv[1]) if len(sys.argv) > 1 else 10
PERIODO = sys.argv[2] if len(sys.argv) > 2 else "24h"
MAX_LEITURAS = 30  # textos lidos no LinkedIn por rodada, no máximo
MIN_TERMOS = 3  # termos técnicos reconhecidos no texto; abaixo disso a aderência não diz nada
# Palavras de cargo que sozinhas não dizem a área ("Analista de Departamento Pessoal" não é de sistemas)
GENERICAS = {"analista", "consulto", "assisten", "especial", "coordena", "lider", "gerente"}
CARGO_TECNICO = re.compile(r"engineer|developer|desenvolv|programador|software|full.?stack|back.?end|front.?end", re.I)


def titulo_serve(titulo: str, todos: list[dict]) -> bool:
    """O título é da área de algum perfil: palavra específica das buscas salvas ou cargo técnico."""
    alvo = set().union(*(perfis._palavras_do_perfil(p) for p in todos)) - GENERICAS
    return bool(perfis._palavras(titulo) & alvo) or bool(CARGO_TECNICO.search(titulo or ""))


def consultas(b: dict) -> list[tuple[str, str]]:
    """(local, modalidade) de uma busca salva: o seu estado como pedida e, se couber, o Brasil remoto."""
    mod = b.get("modalidade") or ""
    pares = [(busca.local_de_casa(), mod)]
    if mod in ("", "remoto"):
        pares.append(("Brasil", "remoto"))
    return pares


def main() -> None:
    db.iniciar()
    if not distancia.casa():
        print(json.dumps({"erro": "Sem localização: abra o app no navegador e permita a localização aproximada."},
                         ensure_ascii=False))
        return
    ja_tem = {v["linkedin_id"] for v in db.listar_vagas() if v.get("linkedin_id")}
    perfis_busca = db.listar_perfis()
    candidatas: dict[str, dict] = {}
    erros: list[str] = []
    fora_da_area = 0
    for p in perfis_busca:
        for b in p.get("buscas") or []:
            q = (b.get("q") if isinstance(b, dict) else b) or ""
            if not q.strip():
                continue
            b = b if isinstance(b, dict) else {"q": q}
            for local, mod in consultas(b):
                try:
                    r = busca.buscar(q, local=local, modalidade=mod, periodo=PERIODO, nivel=b.get("nivel") or "")
                except rede.ErroRede as e:
                    erros.append(f"{q} ({local}): {e}")
                    continue
                if r.get("aviso"):
                    erros.append(f"{q} ({local}): resposta parcial")
                for v in r["vagas"]:
                    jid = v.get("linkedin_id")
                    if not jid or jid in ja_tem or jid in candidatas:
                        continue
                    if not titulo_serve(v.get("titulo") or "", perfis_busca):
                        fora_da_area += 1
                        continue
                    candidatas[jid] = {**v, "perfil_id": perfis.sugerir(v.get("titulo"), perfis_busca) or p["id"]}

    perfil_cv = curriculo.carregar_perfil()
    lidas = []
    poucos_termos = 0
    for jid, v in list(candidatas.items())[:MAX_LEITURAS]:
        try:
            det = linkedin.detalhe_vaga(jid)
        except rede.ErroRede as e:
            erros.append(f"vaga {jid}: {e}")
            continue
        dados = {k: x for k, x in det.items() if x and k in db.CAMPOS_VAGA}
        dados.setdefault("titulo", v.get("titulo"))
        dados.setdefault("empresa", v.get("empresa"))
        dados.setdefault("local", v.get("local"))
        dados["linkedin_id"] = jid
        dados["perfil_id"] = v["perfil_id"]
        if v.get("modelo") and not dados.get("modelo"):
            dados["modelo"] = v["modelo"]
        a = curriculo.analisar(dados, perfil_cv) if dados.get("descricao") else None
        if not a or len(a["termos"]) < MIN_TERMOS:
            poucos_termos += 1
            continue
        # aderência primeiro; no empate, a vaga com mais termos em comum com o perfil
        lidas.append(((a["aderencia"], len(a["tenho"])), a["aderencia"], dados))

    lidas.sort(key=lambda x: x[0], reverse=True)
    hoje = datetime.now().strftime("%d/%m")
    adicionadas = []
    for _, nota, dados in lidas[:LIMITE]:
        dados["notas"] = f"Coleta automática {hoje} (aderência {nota}%)"
        try:
            nova = db.criar_vaga(dados)
        except ValueError as e:
            erros.append(f"vaga {dados['linkedin_id']}: {e}")
            continue
        adicionadas.append({"id": nova["id"], "titulo": nova.get("titulo"), "empresa": nova.get("empresa"),
                            "local": nova.get("local"), "aderencia": nota})

    print(json.dumps({"novas_na_area": len(candidatas), "fora_da_area": fora_da_area,
                      "poucos_termos": poucos_termos, "adicionadas": adicionadas, "erros": erros},
                     ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
