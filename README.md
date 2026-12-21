# Radar de Entrevistas

App local para acompanhar vagas e se preparar para entrevistas.

## Como abrir

No terminal do Ubuntu (WSL):

```bash
~/radar-entrevistas/iniciar.sh
```

Depois abra <http://localhost:8788> no navegador. Para usar outra porta: `PORTA=9000 ./iniciar.sh`.

O endereço antigo (<http://localhost:8787>) pode continuar funcionando como atalho que só redireciona para o 8788:
`python3 scripts/redirecionar_porta_antiga.py 8787 8788`.

Tema claro, escuro ou automático (segue o sistema): botão ao lado do nome do app.

### Localização

Na primeira vez, o app pede a localização aproximada do aparelho pelo navegador. Ela é necessária: é dela que saem as vagas da sua região e a distância até cada uma. Se a localização for negada ou o navegador não informar, o app fica bloqueado numa tela que explica o motivo e tem um botão para tentar de novo.

O que acontece com a sua localização, em palavras simples:

- **O ponto exato do aparelho não é salvo.** O navegador informa um ponto aproximado, o app arredonda (cerca de 1 km) e usa só para achar o município mais próximo.
- **Só o município fica guardado**, com o estado e as coordenadas da sede do município, em `data/localizacao.json`. Esse arquivo fica neste computador e fora do git: não vai para o GitHub.
- **O seu estado sai do computador:** ele vai para o LinkedIn como filtro da busca (por exemplo, "Paraná, Brasil"), tanto na busca da tela quanto na coleta automática de todo dia (`scripts/coleta_diaria.py`). O município e as coordenadas não são enviados.
- **Sem localização, nada abre:** nem as vagas, nem os currículos de vaga e de perfil (em página ou PDF) por link direto.
- **Para trocar de cidade ou retirar a permissão,** apague `data/localizacao.json`. O app percebe na hora, descarta a cidade e as distâncias antigas e volta a pedir a localização. Não há cidade padrão no código.

## O que faz

| Aba | Para quê |
|---|---|
| **Quadro** | Kanban com 6 colunas (Salvas, Candidatura enviada, Em entrevistas, Oferta, Encerradas, Excluídas). Arraste os cartões. O × do cartão manda a vaga direto para Excluídas: ela sai dos filtros e do calendário, aparece marcada na busca e pode voltar; "Apagar de vez" fica na ficha da vaga excluída. Cole o link de uma vaga do LinkedIn para adicionar. Cada cartão mostra a aderência ao seu perfil e o modelo de trabalho (na híbrida, também quantos dias por semana são presenciais, lidos do texto ou marcados por você na ficha); filtros: Todas, Perto de você (no seu estado, presencial ou híbrida), Remotas, Modelo não informado. Em Salvas, as de maior aderência ficam no topo. |
| **Calendário** | Mês inteiro com as entrevistas. Clique num dia para marcar. Botão para exportar `.ics` (Google Agenda, Outlook). |
| **Buscar vagas** | Busca nas páginas públicas do LinkedIn (sem login) com filtros de modalidade, data e nível. A modalidade é lida do título e do texto da vaga, porque a busca sem login do LinkedIn ignora esse filtro; vagas que não dizem o modelo aparecem marcadas como "modalidade não informada". Com Brasil no local, aparecem as vagas do seu estado em qualquer modelo e, de outros estados, só as remotas. |
| **Perfis** | Um perfil é um tipo de vaga que você procura (ex.: Desenvolvedor Full-Stack e Analista de Sistemas). Cada um guarda as próprias buscas do LinkedIn e um **currículo base** pronto: o mesmo histórico, com outro título no topo e outra ordem, guiada pelo foco do perfil. As vagas salvas a partir da busca de um perfil entram no quadro marcadas com ele; o quadro filtra por perfil e a ficha da vaga deixa trocar. O currículo de uma vaga usa o título do perfil dela. |
| **Habilidades** | Raio-X do mercado: coleta vagas públicas, conta quantas pedem cada habilidade e separa "o que falta" de "o que você já tem" (só conta como "tem" com trecho no perfil). Abaixo, a **trilha**: etapas que constroem partes novas deste projeto usando as habilidades que faltam, com status e anotações. |

Coleta pelo terminal: `PYTHONPATH=. uv run python scripts/coletar_mercado.py 15` (15 vagas por busca). Gera `data/mercado.json` e o relatório `~/carreira/mercado/AAAA-MM-DD_habilidades.md`.

Perfis de busca:

- As experiências continuam em um lugar só (`~/carreira/perfil/experiencias.md`). O perfil só escolhe o que aparece primeiro; nada fora desse arquivo entra no currículo.
- O currículo base fica em `~/carreira/curriculos/perfil-<id>_<nome>.md` (com `.html` e `.pdf`). É um rascunho: revise antes de enviar. Se `experiencias.md` mudar depois, o cartão do perfil avisa para gerar de novo.
- Termos do foco sem evidência nas experiências ficam de fora e aparecem na tela; termos que o gerador não conhece também são avisados, porque não mudam a ordem.
- A aderência de uma vaga não muda com o perfil: ela compara a vaga com todas as suas experiências.
- Vagas antigas: o botão "Sugerir perfil" da aba Perfis distribui as que estão sem perfil pelo título. Título sem relação com nenhum perfil fica sem perfil.

Ao abrir uma vaga:

- **Currículo:** gera um currículo só com o que está em `~/carreira/perfil/experiencias.md`, escolhido item a item pela descrição da vaga, em até 2 páginas, com análise de o que entrou, o que ficou de fora, de aderência e lista de lacunas. Salva tudo em `~/carreira/vagas/AAAA-MM-DD_empresa_cargo/` (Markdown, HTML e PDF).
- **Empresa:** dados da página do LinkedIn (sobre, tamanho, sede, posts recentes, algumas pessoas), resumo da Wikipédia, notícias recentes (Google Notícias) e atalhos para Glassdoor, Reclame Aqui, Indeed e buscas de pessoas no LinkedIn.
- **Entrevistas:** etapas, datas, entrevistadores, anotações e resultado.
- **Preparação:** bloco de notas com roteiro modelo (método STAR, lacunas, perguntas).

## IA (opcional)

Sem IA o app usa um gerador local que não inventa nada. Para currículos e resumos escritos por IA, crie `~/radar-entrevistas/.env` com **uma** das opções:

```
ANTHROPIC_API_KEY=...        # modelo padrão: claude-sonnet-5-5 (troque com ANTHROPIC_MODEL)
OPENAI_API_KEY=...           # com OPENAI_MODEL=...
LLM_CLI=claude               # usa o Claude Code instalado e logado no WSL
```

## LinkedIn com login (opcional)

Na aba **Empresa**, o botão **Conectar LinkedIn** abre uma janela do navegador do próprio app (Chromium do Playwright, via WSLg). Entre com sua conta uma vez; a janela fecha sozinha e a sessão fica em `data/navegador/` (só neste computador, fora do git). Para desconectar, apague essa pasta.

Com a sessão, cada **Pesquisar empresa** lê também a aba *Pessoas* da empresa, filtrada para o Brasil, em três grupos: mesma área da vaga (palavra tirada do título, ex.: "Node.js"), recrutamento ("talent") e liderança técnica ("tech lead"). São 3 páginas por pesquisa, com pausas, só leitura, só quando você clica.

Aviso: os termos do LinkedIn proíbem automação. O uso aqui é leve e pessoal, mas existe risco de o LinkedIn pedir verificação ou restringir a conta se for usado em excesso.

## Limites

- Sem login, o LinkedIn mostra pouco: a lista de pessoas da empresa é parcial e muitas buscas seguidas podem gerar bloqueio temporário (o app espera e tenta de novo).
- Glassdoor e Indeed bloqueiam robôs com verificação "somente humanos" (Cloudflare). O app não tenta contornar: eles viram atalhos que abrem no seu navegador.
- Vaga em inglês gera currículo em inglês a partir de `perfil/experiencias.en.md` (tradução do perfil, com a mesma estrutura). Se o perfil em português mudar, o app avisa que a tradução ficou para trás.
- Os trabalhos e a formação saem pela data de início, do mais recente para o mais antigo, seja qual for a ordem em `experiencias.md`.

## Para desenvolver

```bash
cd ~/radar-entrevistas
uv run pytest        # testes (sem rede; usam uma localização de teste, Florianópolis, SC)
```

Dados ficam em `data/radar.db` (SQLite) e `data/localizacao.json`, fora do git.

A lista de municípios com as coordenadas (`app/dados/municipios.csv`) vem do projeto [kelvins/municipios-brasileiros](https://github.com/kelvins/municipios-brasileiros), licença MIT. O aviso da licença está em `app/dados/LICENSE-municipios.txt`.
