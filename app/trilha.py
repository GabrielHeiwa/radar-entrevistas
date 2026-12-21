"""Trilha de estudo: cada etapa é uma parte nova do próprio Radar que exercita habilidades que o mercado pede.

A ordem não é fixa: fica na frente a etapa que cobre mais vagas que você ainda não atende
(calculado com o ranking de mercado.py). Só depois de fazer de verdade é que a habilidade
deve entrar em perfil/experiencias.md (regra "nunca inventar").
"""
from __future__ import annotations

from typing import Any

from . import db

ETAPAS: list[dict[str, Any]] = [
    {
        "id": "testes",
        "titulo": "Serviço de análise em Node.js com testes (TDD)",
        "cobre": ["Testes automatizados", "Jest", "TDD", "Express", "NestJS", "Microsserviços"],
        "passos": [
            "Criar `servicos/analise/` em Node.js + TypeScript (Express ou NestJS): recebe o texto de uma vaga e devolve os termos encontrados, a mesma regra do `app/termos.py`.",
            "Escrever com TDD: primeiro o teste no Jest falhando, depois o código, depois refatorar; um commit por ciclo.",
            "Testar a rota HTTP com supertest e medir cobertura (`jest --coverage`, meta 80%).",
            "Fazer o Radar (Python) chamar esse serviço, com o dicionário antigo de reserva se ele estiver fora do ar.",
        ],
        "prova": "Repositório com o histórico de commits do TDD e o relatório de cobertura.",
    },
    {
        "id": "ia",
        "titulo": "IA de verdade no Radar",
        "cobre": ["Inteligência artificial"],
        "passos": [
            "Ligar um modelo de linguagem (LLM) no encaixe que o `app/ia.py` já tem, com chave no `.env`.",
            "Extrair os requisitos da vaga com IA em JSON estruturado (obrigatório, diferencial, nível, idioma).",
            "Comparar em 20 vagas: quantos termos a IA acerta e quantos o dicionário acerta; anotar custo por vaga.",
            "Gerar perguntas de entrevista sob medida para a vaga e a empresa.",
        ],
        "prova": "Tabela da comparação IA × dicionário (acertos e custo) no README.",
    },
    {
        "id": "ci",
        "titulo": "CI/CD com GitHub Actions",
        "cobre": ["CI/CD", "GitHub Actions"],
        "passos": [
            "Workflow que roda pytest e Jest em todo push e pull request.",
            "Montar a imagem Docker e publicar no GitHub Container Registry quando a main mudar.",
            "Selo de status dos testes no README.",
        ],
        "prova": "Link do workflow passando no GitHub.",
    },
    {
        "id": "aws",
        "titulo": "Publicar o serviço de análise na AWS",
        "cobre": ["AWS", "Terraform", "Linux"],
        "passos": [
            "Conta AWS no nível gratuito, com alerta de custo (AWS Budgets) antes de tudo.",
            "Publicar o serviço de análise em AWS Lambda + API Gateway. Ele só recebe texto de vaga, sem dados pessoais.",
            "Descrever a infraestrutura em Terraform (criar e destruir com um comando).",
            "Ver logs e métricas no CloudWatch.",
        ],
        "prova": "Código Terraform no repositório e o endpoint respondendo.",
    },
    {
        "id": "k8s",
        "titulo": "Containers e Kubernetes",
        "cobre": ["Kubernetes", "Docker", "Linux"],
        "passos": [
            "Dockerfile para o Radar e para o serviço de análise, mais um docker compose com os dois.",
            "Subir num cluster local (k3d ou kind) com Deployment, Service, ConfigMap e Secret.",
            "Health checks (liveness/readiness) e atualização sem parar o serviço (rolling update).",
        ],
        "prova": "Pasta `k8s/` com os manifestos e um passo a passo no README.",
    },
    {
        "id": "e2e",
        "titulo": "Testes de ponta a ponta da tela",
        "cobre": ["Playwright", "Cypress", "Testes automatizados"],
        "passos": [
            "Com o Playwright (já instalado): adicionar vaga, mover no quadro, marcar entrevista e baixar o .ics.",
            "Rodar esses testes no CI junto com os outros.",
        ],
        "prova": "Testes E2E passando no CI.",
    },
    {
        "id": "front",
        "titulo": "Tela nova em Next.js + Tailwind",
        "cobre": ["Next.js", "Tailwind"],
        "passos": [
            "Refazer o quadro e o calendário em Next.js com Tailwind, usando a mesma API.",
            "Componentes com testes (Jest + Testing Library).",
        ],
        "prova": "Tela nova funcionando com a API atual.",
    },
    {
        "id": "fila",
        "titulo": "Fila de tarefas",
        "cobre": ["RabbitMQ", "Kafka"],
        "passos": [
            "Pesquisa da empresa e coleta do mercado viram tarefas numa fila RabbitMQ, com um worker separado.",
            "A tela mostra o andamento sem travar.",
        ],
        "prova": "Worker e fila rodando no docker compose.",
    },
]


def montar(ranking: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Etapas com as lacunas que cobrem, ordenadas pelo quanto ajudam nas vagas da amostra."""
    por_termo = {t["termo"]: t for t in ranking}
    progresso = db.progresso_trilha()
    saida = []
    for e in ETAPAS:
        lacunas = [por_termo[t] for t in e["cobre"] if t in por_termo and not por_termo[t]["tenho"]]
        peso = max((t["pct"] for t in lacunas), default=0)
        p = progresso.get(e["id"], {})
        saida.append({
            **e,
            "lacunas": [{"termo": t["termo"], "pct": t["pct"], "requisito": t["requisito"]} for t in lacunas],
            "peso": peso,
            "status": p.get("status", "a_fazer"),
            "notas": p.get("notas", ""),
        })
    saida.sort(key=lambda x: (x["status"] == "feito", -x["peso"]))
    return saida
