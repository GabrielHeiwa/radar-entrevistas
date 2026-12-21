"""Coleta a amostra de vagas do mercado pela linha de comando: uv run python scripts/coletar_mercado.py [por_consulta]"""
import sys

from app import db, mercado

db.iniciar()
r = mercado.atualizar(por_consulta=int(sys.argv[1]) if len(sys.argv) > 1 else 15)
print("OK", r["amostra"]["total"], "vagas; erros:", r["amostra"]["erros"], flush=True)
