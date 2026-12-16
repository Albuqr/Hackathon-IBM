# Dash Brasil

Crises brasileiras por município, dentro do Crisis Monitor, em `/brasil/` (frontend) e `/brasil/...` (API).
Decisões: `docs/adr/0001` a `0007`. Roteiro da gestão de abrigos: `WALKTHROUGH.md`; pendências: `BACKLOG.md`. Requisitos: spec da feature `brasil-dash`.

## O que tem
| Parte | Onde |
|---|---|
| Rotas da API, banco `brasil.db`, ingestão, malha IBGE | `middleware/brasil/` |
| Páginas, mapa de pixels + coroplético, login de teste | `frontend/brasil/` |
| Fontes brasileiras (INPE, CEMADEN, INMET) | `tools/br_*.py` |

No código existente do Crisis mudou só 1 linha em `frontend/app.py` e 1 em `middleware/main.py` (registro dos módulos),
mais o segredo da API (ADR 0004): os helpers `api_*` do frontend, o bot e as tools mandam o cabeçalho `X-Crisis-Token`.

O frontend é um app de tela cheia no wireframe do Crisis: cabeçalho, barra lateral (filtros e números), um mapa com dois modos
(Municípios: malha neutra; Pixels: cada crise acende os pixels em volta) e barra de status. Cada crise é um marcador com popup.
O navegador só fala com `POST /brasil/acao/<nome>` (tabela `POLITICA` em `frontend/brasil/encaminhador.py`).

Fora do mapa, cada página é uma lista de etapas com uma etapa aberta por vez (`frontend/brasil/static/etapas.js`):
Começar (voluntário), Nova campanha e acompanhamento da campanha (ONG) e Rotina (admin).

### Campanha guiada (regras, sem IA)
| Rota | O que devolve |
|---|---|
| `GET /brasil/crises/{id}/plano` | plano do assistente (habilidades, pessoas, urgência, descrição) e as campanhas na crise |
| `GET /brasil/crises/{id}/matching?habilidades=` | voluntários ranqueados com os motivos (habilidades em comum, km, histórico, aviso recente) |
| `GET /brasil/campanhas/{cid}/situacao` | funil, quem cobre cada habilidade (sem meta por habilidade), recomendados e um próximo passo |
| `POST /brasil/campanhas/{cid}/convites` | convida ou lembra (`reenviar`) e manda a mensagem da campanha (fila ou Telegram) |
| `POST /brasil/convites/previa` | o texto exato do convite, para revisar antes de publicar |

Próximo passo, nesta ordem: crise saiu do mapa › agravou (sugere a meta da nova severidade) › faltam pessoas › convites
sem resposta há 24 h › equipe completa. Regras em `middleware/brasil/assistentes.py` (`proximo_passo`, `situacao_campanha`).

### Gestor de abrigo (ADR 0005)
Cadastro aberto em `/brasil/cadastro` (cria só `gestor_abrigo`). Em `/brasil/abrigo` o gestor cadastra o abrigo em etapas
(nome e tipo, local por GPS ou lat/lon, capacidade, situação, crises) e vê um painel por abrigo. O abrigo funciona na hora,
marcado "Não verificado". API em `middleware/brasil/abrigos.py` (`/brasil/abrigos...`); abrigo de outro gestor responde 404.

### Pessoas do abrigo (ADR 0006)
Em `/brasil/abrigo/<id>/pessoas` o gestor vê a lotação (presentes x capacidade), registra a chegada em etapas (uma pessoa
ou um grupo, que vira família; nome e nome da mãe obrigatórios, CPF opcional com 11 dígitos, necessidades especiais),
registra a saída e busca por nome sem acento. A busca parte do abrigo: se ele estiver verificado, vale para todos os
abrigos; senão só para ele (ADR 0009); CPF só de gente dos próprios abrigos. Voluntário, ONG e admin nunca veem pessoas (403).
API em `middleware/brasil/abrigados.py` (`/brasil/abrigos/{id}/chegadas|pessoas|lotacao|busca`, `/brasil/abrigados...`).

### Estoque do abrigo (ADR 0007)
Em `/brasil/abrigo/<id>/estoque` o gestor vê o que precisa agora, procura o item ("Que item?", sugestões ao digitar) e marca
Urgente/Precisa/OK/Sobrando com a quantidade aproximada. Se o item não existe, cria com grupo e unidade, e ele passa a valer para
todos os abrigos. Profissionais e veículos são só pedidos (Urgente/Precisa com quantos precisa). Nome parecido com um item que
existe aparece como "Possível duplicado de: …" (agente `itens_duplicados`, regra no provedor `local`); nada é unido sozinho.
API em `middleware/brasil/estoque.py` (`/brasil/itens...`, `/brasil/abrigos/{id}/estoque...`).

## Rodar local
```bash
python init_db.py                                   # banco do Crisis com as tabelas (cria data/crisis.db na pasta atual)
export CRISIS_MODO_DEV=1 BRASIL_DEV_LOGIN=1         # modo de desenvolvimento e logins de teste
uvicorn middleware.main:app --port 8000 &
API_URL=http://127.0.0.1:8000 python frontend/app.py
```
- O `crisis.db` (`DB_PATH`, padrão `data/crisis.db`) precisa existir **com as tabelas** antes de subir a API: rode
  `init_db.py` da pasta onde o banco deve ficar (ele grava em `data/crisis.db` relativo à pasta atual).
- No Windows use `API_URL=http://127.0.0.1:8000`, não `localhost`: o `localhost` tenta primeiro o IPv6 (`::1`), o
  uvicorn só escuta em `127.0.0.1`, e cada chamada do Flask para a API passa a levar ~2 s.
Abra http://localhost:5000/brasil/ e entre por um dos links de teste (Voluntário, ONG, Admin, Gestor de Abrigo e
Gestor de Abrigo 2, perfis `gestor` e `gestor2`). Abrigos, pessoas e estoque fictícios desses dois gestores (e as crises
de teste): `BRASIL_DB_PATH=... CRISIS_MODO_DEV=1 BRASIL_DEV_LOGIN=1 python -m middleware.brasil.semear_teste` (pode
repetir; recria).
No Admin, "Atualizar dados" faz a primeira ingestão (≈ 15 s).

## Rodar a demo fechada
1. No servidor, use um banco novo. O `brasil.db` existente nunca é aberto:
   `export BRASIL_DB_PATH=/app/data/brasil-demo.db BRASIL_CADASTRO=fechado`
2. Defina a senha das contas, com 12+ caracteres, sem gravar em arquivo: `read -s BRASIL_DEMO_SENHA; export BRASIL_DEMO_SENHA`
3. Crie as contas: `python -m middleware.brasil.contas_demo`
   Você deve ver a lista de e-mails (todos `@teste.brasil`). A senha não aparece.
4. Suba a API com as mesmas variáveis `BRASIL_DB_PATH` e `BRASIL_CADASTRO=fechado`.

Rodar de novo refaz a demo e troca a senha. Se uma fonte de dados estiver fora do ar, o comando segue.

Se algo der errado:
- "já tem usuários que não são @teste.brasil": o banco tem conta real. O comando recusa. Use outro caminho em `BRASIL_DB_PATH`.
- "defina BRASIL_CADASTRO=fechado" ou "defina BRASIL_DEMO_SENHA": falta a variável do passo 1 ou 2.

## Configuração
| Variável | Padrão | Valores |
|---|---|---|
| `BRASIL_DB_PATH` | `brasil.db` ao lado de `DB_PATH` | caminho; não pode ser igual a `DB_PATH` |
| `BRASIL_DEV_LOGIN` | desligado | `1` liga `/brasil/dev-login/<voluntario/ong/admin/gestor/gestor2>` e a verificação de teste do abrigo, só junto com `CRISIS_MODO_DEV=1`. Sem o modo de desenvolvimento, as rotas de teste nem existem (404). |
| `BRASIL_CADASTRO` | `aberto` | `aberto` ou `fechado` (demo: só entra quem já tem conta). Outro valor: a API não sobe. |
| `BRASIL_DEMO_SENHA` | — | só para `contas_demo` (abaixo): 12+ caracteres. Nunca é impressa. Não ponha em arquivo do repositório. |
| `BRASIL_ORQUESTRADOR` | `local` | `local`, `watsonx`, `claude` |
| `BRASIL_INGESTAO_AUTO_MIN` | `0` (só manual) | `0` ou `15`–`1440` |
| `BRASIL_NOTIFICACOES` | `fila` | `fila` (nada sai; fila visível ao admin), `enviar` |
| `BRASIL_CLAUDE_MODELO` | `claude-sonnet-5-5` | id de modelo Claude |
| `SECRET_KEY` | — (obrigatória) | segredo com 32+ caracteres; deriva o segredo da API (ADR 0004). Precisa ser **o mesmo** no frontend, no middleware e no bot. Sem ela nenhum dos três sobe. Gere com `python -c "import secrets; print(secrets.token_hex(32))"`. |
| `BRASIL_IDENTIDADE_KEY` | — (obrigatória) | segredo com 32+ caracteres, diferente do `SECRET_KEY`. Assina a identidade do usuário (`X-Brasil-Usuario`, válida por 60 s) e deriva a chave da sessão do Flask (ADR 0004). A mesma **só** na API e no frontend; nunca no bot. Sem ela a API e o frontend não sobem. |
| `CRISIS_MODO_DEV` | desligado | `1` só no desenvolvimento local: sobe sem `SECRET_KEY` (API aberta), abre `/docs`, permite o login de teste e mostra a faixa "Modo de desenvolvimento". Nunca em produção. |
| `CRISIS_API_TOKEN` | — | só nas conexões das tools do watsonx: o valor de `python -m middleware.seguranca` |
| `ANTHROPIC_API_KEY` | — | segredo; só para `BRASIL_ORQUESTRADOR=claude` |
| `BRASIL_ORCHESTRATOR_AGENT_ID`, `BRASIL_PREDICTION_AGENT_ID` | — | IDs dos agentes `brasil_orchestrator` e `prediction_agent` publicados no watsonx (provedor `watsonx`) |
| `BRASIL_INGESTAO_TOKEN` | — (vazio: ingestão externa desligada, 503) | token próprio da ingestão externa (`POST /brasil/eventos`, cabeçalho `X-Brasil-Ingestao`), para qualquer orquestrador externo, não só o watsonx. Na API e na conexão do orquestrador; nunca no frontend nem no bot. 32+ caracteres, diferente das outras chaves (ADR 0004). |
| `BRASIL_API_URL` | `http://localhost:8000` | URL da API que o `br_salvar_eventos` usa (provedor `watsonx`) |

Sem a credencial do provedor escolhido, tudo roda no `local` (regras, sem IA generativa) e o motivo aparece no log
e na resposta. O provedor `claude` precisa do pacote `anthropic` (`pip install anthropic`), que ainda não está em
`middleware/requirements.txt`.

## Orquestração e agentes
- `middleware/brasil/orquestracao/`: interface `Provedor` com `local`, `watsonx` e `claude`. Provedor novo = uma classe
  com `disponivel()` e `executar()`, registrada em `PROVEDORES` e em `config.ORQUESTRADORES`.
- Agentes novos: `agents/brasil_orchestrator.yaml` e `agents/brasil_news_agent.yaml` (os existentes não mudaram).
- Notícias: só os feeds e domínios de `fontes_noticias.yaml`. Crise de notícia entra como "não verificada", com
  severidade máxima 3, e sai em 7 dias se o admin não confirmar.

Valor inválido impede a API de subir, com mensagem que nomeia a variável.

## Testes
```bash
pip install pytest httpx                            # só para desenvolvimento
pytest                                              # unitários e de API, sem rede
# E2E no navegador (precisa de rede para Leaflet/fontes):
BRASIL_DB_PATH=data/brasil-e2e.db CRISIS_MODO_DEV=1 BRASIL_DEV_LOGIN=1 python -m middleware.brasil.semear_teste
# suba API e frontend com o mesmo BRASIL_DB_PATH, CRISIS_MODO_DEV=1 e BRASIL_DEV_LOGIN=1, depois:
BASE_URL=http://localhost:5000 node --test --test-concurrency=1 frontend/brasil/tests/e2e/app.spec.mjs
node --test frontend/brasil/tests/visao.test.mjs          # regras do mapa, sem navegador
node --test frontend/brasil/tests/estoque.test.mjs        # aviso de possível duplicado no estoque
```

## Malha
`dados/malha.json` = 5.570 municípios + 27 UFs (IBGE, malha "mínima") com população, área e densidade do Censo 2022,
gerado por `temp/mapa-brasil/scripts/build_mun.py`.
