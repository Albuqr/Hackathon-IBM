# 0004 — Segredo da API, identidade encaminhada e encaminhador do Brasil
status: accepted · date: 2026-10-19 · atualizado em 2026-11-23 (transição do `/save_events` encerrada), em 2026-12-08 (falha fechada) e em 2026-12-09 (nada secreto no navegador; identidade assinada)

## Context
A porta da API está publicada (docker-compose `8001:8000`; as tools do watsonx gravam pelo IP público). A API do Crisis e a do Brasil aceitavam qualquer `user_id` no corpo, então quem alcançasse a porta agia como qualquer usuário, inclusive admin. No frontend do Brasil, ~17 rotas JSON rasas repetiam "pôr o usuário da sessão e checar papel" e discordavam da API sobre quem pode o quê (relatório de arquitetura, candidato 2). O dono pediu para corrigir no Brasil e no Crisis original, sem criar variável nova ("a chave já existe no .env").

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Token derivado do `SECRET_KEY` (HMAC) exigido pela API; identidade em cabeçalho; papel lido do banco | sem variável nova; o valor bruto do `SECRET_KEY` nunca trafega; protege Crisis e Brasil de uma vez | quem chama precisa mandar o cabeçalho (frontend, bot, tools) | atende o pedido |
| Só fechar a porta no Easypanel | zero código | depende de config; não resolve a identidade no corpo; as tools do watsonx param | parcial |
| JWT por usuário | identidade assinada ponta a ponta | biblioteca e chave novas; mais código que o problema pede | excesso |

## Decision
- `middleware/seguranca.py`: com `SECRET_KEY` definido e diferente do padrão de dev, toda rota exige `X-Crisis-Token` = HMAC-SHA256(`SECRET_KEY`, "crisis-api-v1"). As exceções são `GET /` e `GET /brasil/saude`, e também `POST /save_events`, mas só na transição até as tools do watsonx serem republicadas; nessa rota, chamada sem token gera aviso no log. Sem `SECRET_KEY`, a API fica aberta e avisa na subida.
- API do Brasil: identidade em `X-Brasil-Usuario`, papel vindo do `brasil.db` e dono conferido na API (`middleware/brasil/acesso.py`). `user_id`/`org_id` do corpo não valem mais.
- Frontend do Brasil: o navegador só fala com `POST /brasil/acao/<nome>`. A tabela `POLITICA` (`frontend/brasil/encaminhador.py`) diz método, caminho e papéis de cada ação. O adapter da API vem de `app.config["BRASIL_API"]`.
- `python -m middleware.seguranca` imprime o token, para a conexão das tools no watsonx (variável `CRISIS_API_TOKEN`).

## Atualização 2026-11-23: fim da transição do `/save_events`
A exceção temporária (`TRANSICAO`) foi removida de `middleware/seguranca.py`: com `SECRET_KEY` válido, `POST /save_events` passa a exigir `X-Crisis-Token` como as demais rotas (sem token ou token errado: 401; token válido: grava). As únicas isenções agora são `GET /` e `GET /brasil/saude`. O texto de "Decision" acima descreve o estado de 2026-10-19 e foi mantido como histórico. Quem ainda chamar a rota sem o token (a tool `save_classification` publicada no watsonx sem `CRISIS_API_TOKEN`, por exemplo) recebe 401.

## Atualização 2026-12-08: falha fechada e modo de desenvolvimento
- **Chave válida:** `SECRET_KEY` com 32+ caracteres e diferente de `hktn26-dev-secret`. Gere com
  `python -c "import secrets; print(secrets.token_hex(32))"` e use a mesma nos 3 serviços.
- **Falha fechada:** sem chave válida, a API, o frontend e o bot não sobem; encerram com a mesma mensagem, que diz
  como gerar a chave. Se a chave ficar inválida com a API no ar (ela é relida a cada pedido), a API responde 503 em
  tudo, menos nas isenções (`GET /`, `GET /brasil/saude`, `OPTIONS`). O fallback `hktn26-dev-secret` do Flask saiu.
- **`CRISIS_MODO_DEV=1`** (só o valor exato `1`) é a única saída para o desenvolvimento local: sem chave válida, a API
  fica aberta como antes; com chave válida, o token continua exigido. Os 3 serviços avisam no log ao subir, e toda
  página mostra a faixa "Modo de desenvolvimento".
- **Documentação da API:** `/docs`, `/redoc` e `/openapi.json` só existem no modo de desenvolvimento (fora dele, 404).
- **Login de teste:** `BRASIL_DEV_LOGIN=1` só vale com `CRISIS_MODO_DEV=1`. Fora dele as rotas `/brasil/dev/...` da API
  nem são registradas (404), a API sobe normalmente, e o frontend esconde os botões de teste e responde 404 em
  `/brasil/dev-login/...` e nas ações `dev_*` do encaminhador.
- A regra está em `middleware/seguranca.py` e na cópia `frontend/token_api.py` (o frontend e o bot não levam o pacote
  `middleware`); um teste garante que as duas concordam.

## Atualização 2026-12-09: nenhuma chave ou token chega ao navegador
- **Regra:** nenhuma chave ou token chega ao navegador, nunca. Vale para o HTML, o JS e o JSON de toda resposta, para
  o `br-config` embutido na página e para os cabeçalhos.
- **Teste:** `frontend/brasil/tests/test_nada_secreto_no_navegador.py` abre todas as páginas GET do Crisis e do Brasil
  em todos os perfis, os arquivos estáticos e todas as ações do encaminhador. Confere que nenhuma resposta traz o
  valor do `SECRET_KEY`, do `ANTHROPIC_API_KEY` ou do `X-Crisis-Token`, nem o texto `api_key=`.
- **Mapa do Crisis:** a `STADIA_API_KEY` ia na URL das imagens do mapa, visível para qualquer visitante. Saiu do código.
  O mapa usa a autenticação por domínio da Stadia: o domínio de produção precisa estar cadastrado no painel dela. Em
  `localhost` funciona sem chave. A ordem de deploy (cadastrar, publicar, conferir, revogar a chave antiga) está no
  README, em "Mapa do Crisis".

## Atualização 2026-12-09: identidade do Brasil assinada (item 13 do BACKLOG)
- **Problema:** `X-Brasil-Usuario` era um id puro. Quem tinha o token da API agia como qualquer usuário, inclusive o
  admin, só trocando o número.
- **Chave nova, `BRASIL_IDENTIDADE_KEY`:** 32+ caracteres, diferente do padrão de dev e do `SECRET_KEY`. Fica só na
  API e no frontend; o bot não tem. Fora do modo dev, sem ela válida, a API e o frontend não sobem; com a API no ar e a
  chave inválida, as rotas do Brasil que pedem identidade respondem 503. No modo dev vale a chave fixa
  `hktn26-dev-identidade`.
- **Formato:** `X-Brasil-Usuario: <id>.<expira>.<hmac>`. O `hmac` é HMAC-SHA256 sobre `<id>|<expira>`, com uma subchave
  HMAC(`BRASIL_IDENTIDADE_KEY`, "brasil-identidade-v1"). Só o frontend assina (`frontend/token_api.py`), a cada
  chamada, com validade de 60 s. A API confere com `compare_digest` (`middleware/seguranca.py`, `Acesso.identidade`).
- **Recusa com 401:** cabeçalho ausente, formato inválido, id trocado, assinatura adulterada ou de outra chave,
  identidade expirada ou com validade mais de 120 s no futuro.
- **Sessão do Flask:** a chave passou a ser HMAC(`BRASIL_IDENTIDADE_KEY`, "flask-session-v1"), não mais o `SECRET_KEY`.
  Assim quem tem só o `SECRET_KEY` (o bot) não forja um cookie de sessão. Cada uso tem a sua subchave. Ao publicar,
  todo mundo precisa entrar de novo uma vez. Trocar a `BRASIL_IDENTIDADE_KEY` também desloga todo mundo.
- **Cookie de sessão:** `HttpOnly` e `SameSite=Lax` sempre; `Secure` fora do modo dev (no modo dev, sem `Secure`,
  para funcionar em `http://localhost`).
- **Log:** o valor de `X-Brasil-Usuario` nunca vai para o log; as mensagens de erro não o repetem.
- **O que é preciso para agir como outro usuário:** o token da API e a `BRASIL_IDENTIDADE_KEY`, ou a sessão logada da
  própria pessoa. Uma identidade capturada vale por até 60 s.
- **Teste:** `middleware/brasil/tests/test_identidade_assinada.py`; o teste do navegador também confere que nenhuma
  resposta traz a `BRASIL_IDENTIDADE_KEY`, a chave da sessão ou um `X-Brasil-Usuario` assinado.

## Consequences
Positivo: a porta publicada deixa de dar acesso; a política de acesso do Brasil fica numa tabela com um teste por linha. Negativo: frontend, middleware e bot precisam do mesmo `SECRET_KEY`; as tools do watsonx precisam ser republicadas com o token antes de tirar a exceção do `/save_events`. Trocar o `SECRET_KEY` também desloga as sessões do Flask, porque é a mesma chave.

## Sources
- [Python — hmac](https://docs.python.org/3/library/hmac.html) · tier A · 2026-10-19
- [FastAPI — Middleware](https://fastapi.tiangolo.com/tutorial/middleware/) · tier A · 2026-10-19
