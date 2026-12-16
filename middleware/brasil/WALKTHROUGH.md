# Gestão de Abrigos, fatia 1: roteiro

Para explicar do começo ao fim o que entrou na branch `feat/brasil-abrigos`. Decisões técnicas:
[ADR 0005](../../docs/adr/0005-papeis-de-gestor-e-abrigo-nao-verificado.md) (papel e abrigo não verificado),
[ADR 0006](../../docs/adr/0006-dados-de-abrigados-e-escopo-da-busca.md) (abrigados e escopo da busca),
[ADR 0008](../../docs/adr/0008-privacidade-da-busca-entre-abrigos.md) (privacidade da busca entre abrigos, emenda a 0006),
[ADR 0007](../../docs/adr/0007-lista-compartilhada-de-itens-e-agente-de-duplicados.md) (lista de itens e duplicados).

> **Antes de usar dados reais (bloqueio):** o tempo de guarda dos dados de quem saiu do abrigo é decisão do cliente
> (LGPD) e não está implementado. Até essa decisão e a implementação, só dados fictícios da semente; nenhum dado real.
> Pendências da fatia: [BACKLOG.md](BACKLOG.md).

## O que foi construído
- Papel novo `gestor_abrigo`, com cadastro aberto (`/brasil/cadastro`) e dois logins de teste (`gestor`, `gestor2`).
- Abrigos do gestor (um gestor pode ter vários): nome, endereço livre, local por GPS ou lat/lon (município IBGE pela
  malha; fora do Brasil = 422), capacidade, permanente/temporário, ativo, sensível, crises vinculadas. Funciona na hora,
  marcado "Não verificado". Verificação de verdade ainda não existe; há uma verificação só de teste.
- Pessoas abrigadas: chegada em etapas (uma pessoa ou um grupo; 2+ viram família), nome e nome da mãe obrigatórios,
  CPF opcional (só 11 dígitos), necessidades especiais, saída, lotação (presentes x capacidade) e busca por nome.
- Estoque e necessidades: lista de itens compartilhada que cresce, status Urgente/Precisa/OK/Sobrando com quantidade
  aproximada, profissionais e veículos só como pedido, e um agente que só sinaliza prováveis duplicados.
- Semente com abrigos, pessoas e estoque fictícios dos dois gestores de teste.

## Rodar local
```bash
python init_db.py                                 # data/crisis.db com as tabelas, se ainda não existe
export CRISIS_MODO_DEV=1 BRASIL_DEV_LOGIN=1 BRASIL_DB_PATH=data/brasil-e2e.db
python -m middleware.brasil.semear_teste          # crises, ONG/voluntários e os abrigos de gestor e gestor2
uvicorn middleware.main:app --port 8000 &
API_URL=http://127.0.0.1:8000 python frontend/app.py
```
- O `crisis.db` (`DB_PATH`, padrão `data/crisis.db`) precisa existir com as tabelas antes de a API subir; o `init_db.py`
  grava em `data/crisis.db` relativo à pasta de onde é rodado.
- No Windows, `API_URL` com `127.0.0.1` e não `localhost`: `localhost` tenta `::1` primeiro, o uvicorn só escuta em
  `127.0.0.1`, e cada chamada do Flask para a API leva ~2 s.
- A semente recusa rodar sem `BRASIL_DB_PATH` e sem o login de teste (`CRISIS_MODO_DEV=1` e `BRASIL_DEV_LOGIN=1`). Pode rodar quantas vezes quiser: apaga e
  recria os abrigos de `gestor` e `gestor2` (todos os abrigos desses dois). Imprime só contagens, nunca nomes.
- Banco semeado antes da busca ignorar pontuação e das datas em UTC: rode a semente de novo para regravar `nome_busca` e as datas.
- Em http://localhost:5000/brasil/entrar, "Gestor de Abrigo" e "Gestor de Abrigo 2" entram direto em `/brasil/abrigo`.
  - `gestor`: Ginásio da Escola Estadual Fictícia (Porto Alegre, permanente, 60 vagas, crise `teste-poa-4`), com uma
    família de três (gestante e criança sem CPF), uma idosa com problema de saúde, uma pessoa com deficiência e uma
    que já saiu (5 presentes). Estoque: Água Urgente, Colchões Sobrando, Equipe de saúde Precisa 2, Cesta básica OK.
  - `gestor2`: Ginásio Municipal de Teste (Canoas, temporário) com uma família de dois e um idoso, e a Casa de
    Acolhimento de Teste (sensível, uma pessoa). Estoque: Cobertores Urgente, Ambulância Precisa 1, entre outros.
  - Todos começam "Não verificado". Para ver a busca mudar: em `gestor`, Pessoas > buscar "exemplo" (só os dele); no
    painel, "Marcar como verificado" (só de teste); buscar de novo (aparece também a família de Canoas, só com o nome e "Entre em contato com a coordenação
    regional."; a Casa de Acolhimento, sensível, nunca aparece para `gestor`). Em outros abrigos a busca pede nome e
    sobrenome (2+ palavras de 2+ letras), traz até 10 e vale 30 por hora. Cada busca entre abrigos fica em
    `buscas_abrigados_log`.
- Cadastro: http://localhost:5000/brasil/cadastro cria uma conta `gestor_abrigo` e cai na criação do abrigo em etapas.

## Telas
Todo `acao(...)` do navegador vai para `POST /brasil/acao/<nome>` e passa pela `POLITICA`
(`frontend/brasil/encaminhador.py`); "servidor" = o Flask chama a API com a identidade da sessão (`como_eu`).

### `/brasil/cadastro` (`frontend/brasil/__init__.py:cadastro`)
| POLITICA | API | Tabelas |
|---|---|---|
| nenhuma (formulário no servidor) | `POST /brasil/cadastro` | escreve `users` (sempre `role='gestor_abrigo'`) |

### `/brasil/abrigo` e `/brasil/abrigo/<id>/editar` (`abrigo`, `abrigo_editar`; `static/abrigo.js`)
| POLITICA | API | Tabelas |
|---|---|---|
| servidor | `GET /brasil/abrigos`, `GET /brasil/abrigos/{id}` | lê `abrigos`, `abrigo_crises`, `crises`, contagem de `abrigados` |
| `mapa_abrigo` | `GET /brasil/abrigos/{id}/mapa` | lê `abrigos` (só o dono; outro gestor = 404), `crises` ativas; malha IBGE |
| `municipio_abrigo` | `GET /brasil/abrigos/municipio` | nenhuma (malha IBGE) |
| `crises` | `GET /brasil/crises` | lê `crises` |
| `criar_abrigo`, `editar_abrigo` | `POST /brasil/abrigos`, `PUT /brasil/abrigos/{id}` | escreve `abrigos`, `abrigo_crises` |
| `dev_verificar_abrigo` | `POST /brasil/dev/abrigos/{id}/verificar` | escreve `abrigos.verificado` |

O painel mostra um abrigo por vez (`?abrigo=<id>`; sem o parâmetro, o primeiro). Com 2+ abrigos aparece o seletor.
No desktop, resumo à esquerda e mapa à direita; no celular, o mapa em cima (220px). O mapa (Leaflet, como o mapa
principal, mas sem baixar a malha toda) começa no abrigo com zoom 14 (12 a 16) e não sai da caixa de ~10 km em volta
dele. A API (`abrigos.py`: `mapa_do_abrigo`) devolve só este abrigo (id, nome, lat, lon), as crises ativas dentro da
caixa e os municípios IBGE que a cruzam. Nenhum outro abrigo aparece, nem os outros do mesmo gestor, até existir a
regra do mapa público (E4); pessoas nunca. Abrigo sem coordenadas: aviso com link para editar e nenhum mapa. A linha
"Marcar como verificado" só aparece com o login de teste ligado e não mostra o nome da variável.

### `/brasil/abrigo/<id>/pessoas` (`abrigo_pessoas`; `static/pessoas.js`)
| POLITICA | API | Tabelas |
|---|---|---|
| servidor | `GET /brasil/abrigos` (abrigo e se ele está verificado, o que decide o escopo da busca) | lê `abrigos` |
| `pessoas_abrigo` | `GET /brasil/abrigos/{id}/pessoas` | lê `abrigados` |
| `registrar_chegada` | `POST /brasil/abrigos/{id}/chegadas` | escreve `familias`, `abrigados` |
| `registrar_saida` | `POST /brasil/abrigados/{pid}/saida` | escreve `abrigados.saida_em` |
| `buscar_abrigados` | `POST /brasil/abrigos/{id}/busca` (`{"nome": ...}` no corpo, fora da URL e do log de acesso) | lê `abrigados`, `abrigos`; escreve `buscas_abrigados_log` (só no escopo `todos`) |
| `lotacao_abrigo` (na política, a tela usa a lotação que vem junto) | `GET /brasil/abrigos/{id}/lotacao` | lê `abrigados` |

`entrada_em` e `saida_em` ficam sempre em UTC (`2026-11-18T13:00:00+00:00`); data sem fuso é horário de Brasília (UTC-03:00). Entrada ou saída mais de 10 minutos no futuro (`FOLGA_FUTURO`) é recusada (422), e saída antes da entrada também (422). Sem data, vale a hora do registro. A tela tem o campo "Data e hora da chegada" (na etapa Confirmar) e "Data e hora da saída" (na confirmação da saída), começando em agora e com `max` em agora; se o gestor muda a hora, a tela manda o instante em UTC (`toISOString`, com `Z`), e se não mexe, não manda data. Chegada em abrigo inativo é recusada (409) com a mensagem para reativar o abrigo antes, e a tela troca o botão "Registrar chegada" pelo link para reativar (decisão c).

### `/brasil/abrigo/<id>/estoque` (`abrigo_estoque`; `static/estoque.js`)
| POLITICA | API | Tabelas |
|---|---|---|
| servidor (também `estoque_abrigo`, `grupos_itens` na política) | `GET /brasil/abrigos/{id}`, `GET /brasil/abrigos/{id}/estoque`, `GET /brasil/itens/grupos` | lê `abrigos`, `abrigo_itens`, `itens` |
| `sugerir_itens` | `GET /brasil/itens/sugestoes?q=` | lê `itens` (+ agente de duplicados) |
| `criar_item` | `POST /brasil/itens` | escreve `itens` |
| `atualizar_estoque` | `PUT /brasil/abrigos/{id}/estoque/{item}` | escreve `abrigo_itens` |
| `remover_estoque` | `DELETE /brasil/abrigos/{id}/estoque/{item}` | apaga de `abrigo_itens` |

## Onde estão as regras de acesso
| Regra | Onde |
|---|---|
| Papel por ação no navegador; identidade sempre da sessão | `frontend/brasil/encaminhador.py`: `POLITICA`, `encaminhar`; telas com `exige_login("gestor_abrigo")` em `frontend/brasil/__init__.py` |
| A API confere o papel de novo | `middleware/brasil/acesso.py`: `Acesso.exige` (cada router faz `acesso.exige(PAPEL)`) |
| Só o dono vê o abrigo; outro gestor = 404 | `middleware/brasil/abrigos.py`: `abrigo_do_gestor` (usado por abrigados e estoque) |
| Escopo da busca: a partir de um abrigo do gestor; se ele estiver verificado, todos os abrigos do gestor e os de outros, menos os sensíveis de outros gestores; senão só ele (ADR 0009); de outros abrigos só nome + contato fixo e só quem não saiu; CPF, datas e abrigo só dos próprios; toda busca entre abrigos registrada, sem rota que leia o registro (ADR 0008) | `abrigados.py`: `buscar_abrigados`, `SQL_BUSCA_MEUS`, `SQL_BUSCA_ESTE`, `SQL_BUSCA_OUTROS` (até 50 dos próprios, os primeiros, e 10 de outros; nome e sobrenome; 30 buscas por hora, 429 além disso), `CONTATO_OUTRO_ABRIGO`, `SQL_LOG_BUSCA` |
| Profissionais e veículos só como pedido (Urgente/Precisa e quantidade > 0) | `middleware/brasil/estoque.py`: `_so_necessidade`, `atualizar_estoque` |
| Verificação só de teste; rota só existe com `CRISIS_MODO_DEV=1` e `BRASIL_DEV_LOGIN=1` (senão 404) | `abrigos.py`: `dev_verificar` |
| Privacidade: listas de abrigo só têm a contagem de presentes; nada imprime/loga pessoas; voluntário/ONG/admin recebem 403 nas rotas de pessoas; abrigados não entram no mapa | `abrigos.py`: `completo`; `abrigados.py` (docstring e rotas); `semear_teste.py`: `abrigos_teste` (resumo só com contagens) |

## Tabelas novas e o merge (ADR 0002)
`abrigos`, `abrigo_crises`, `itens`, `abrigo_itens`, `familias`, `abrigados` (todas só do Brasil, em `db.ESQUEMA`;
`itens` já vem com a lista base). Em `merge_brasil.py` entram em `ORDEM` depois das tabelas de que dependem e em
`REFERENCIAS` (gestor → `users`, abrigo → `abrigos`, item → `itens`, família → `familias`), então os IDs são
renumerados. `abrigo_crises` não tem id próprio: a chave é remapeada. `itens` tem `CHAVE_NATURAL = nome_busca`: se o
Crisis já tem o item com o mesmo nome normalizado, a linha é reaproveitada e o estoque aponta para ela.
`buscas_abrigados_log` (ADR 0008: user_id, consulta, buscado_em, resultados) também entra no merge, com `user_id` → `users`.

## Agente de duplicados
`estoque.possiveis_duplicados` chama `orquestracao.executar(cfg, "itens_duplicados", nome, {"itens": ...})`; o provedor
`local` (`orquestracao/local.py`) responde com a regra `estoque.duplicados` (igual sem acento/plural, um contido no outro,
começo, ou difflib ≥ 0,8). Os outros provedores caem para o local. Só sinaliza ("Possível duplicado de: …"); nunca une
nem renomeia. Mesmo nome normalizado reaproveita o item existente.

## "Pronto quando" x testes
| # | Critério | Testes |
|---|---|---|
| 1 | Cadastro + criar abrigo mostra "Não verificado" | `tests/test_abrigos.py::test_cadastro_cria_so_gestor_de_abrigo_e_email_repetido_409`, `::test_cria_abrigo_nao_verificado_com_municipio_e_uf`; `frontend/brasil/tests/test_frontend.py::test_cadastro_de_gestor_entra_e_vai_para_o_abrigo`, `::test_abrigo_com_abrigos_mostra_o_painel_e_marca_nao_verificado` |
| 2 | Família de três (criança sem CPF), uma saída, lotação | `tests/test_abrigados.py::test_familia_de_tres_vira_uma_familia_e_lotacao_3`, `::test_uma_saida_da_familia_de_tres_deixa_2`, `::test_lista_agrupa_por_familia_e_saida_baixa_a_lotacao` |
| 3 | Escopo da busca antes/depois da verificação de teste | `test_abrigados.py::test_busca_de_gestor_nao_verificado_so_nos_proprios_abrigos`, `::test_busca_depois_de_verificar_acha_nos_dois_e_cpf_so_dos_proprios`; `test_abrigos.py::test_verificacao_de_teste_alterna_e_edicao_nao_muda_verificado`, `::test_verificacao_de_teste_responde_404_sem_login_de_teste`; `test_semente.py::test_semente_pela_api_estoque_lotacao_e_busca_sem_verificar`. ADR 0008: `test_abrigados.py::test_abrigo_sensivel_de_outro_gestor_nunca_aparece_na_busca`, `::test_resultado_de_outro_abrigo_tem_so_nome_e_contato`, `::test_quem_saiu_some_da_busca_de_outros_abrigos_e_continua_para_o_dono`, `::test_visao_do_proprio_gestor_continua_completa`, `::test_toda_busca_entre_abrigos_fica_registrada_mesmo_sem_resultado`, `::test_busca_so_nos_proprios_abrigos_nao_e_registrada`, `::test_registro_de_buscas_nao_sai_por_nenhuma_rota`; `test_semente.py::test_semente_casa_de_acolhimento_e_sensivel_e_fica_fora_da_busca_de_outro_gestor`; `test_merge.py::test_registro_de_buscas_entra_no_merge_com_usuario_remapeado`; `test_frontend.py::test_busca_de_outro_abrigo_mostra_so_nome_e_contato`, `::test_registro_de_buscas_nao_tem_acao_nem_pagina` |
| 4 | Voluntário/ONG (e admin) 403 nas rotas de pessoas, sem vazar dados | `test_abrigados.py::test_outros_perfis_recebem_403_em_toda_rota_de_pessoas`, `::test_dados_de_abrigados_nao_aparecem_para_outros_perfis`, `::test_rotas_de_pessoas_nao_imprimem_dados`, `::test_outro_gestor_recebe_404_nas_pessoas_do_abrigo_alheio`; `test_frontend.py::test_politica_de_abrigados_so_para_gestor_de_abrigo`, `::test_pessoas_do_abrigo_so_para_gestor` |
| 5 | Água Urgente, Colchões Sobrando, item novo sugerido ao segundo gestor, "agua" sinalizado | `tests/test_estoque.py::test_agua_urgente_com_quantidade_e_colchoes_sobrando`, `::test_item_novo_aparece_para_outro_gestor_ao_digitar`, `::test_agua_minuscula_e_sinalizada_como_duplicado_sem_bloquear`, `::test_regra_de_duplicados`; na tela, `frontend/brasil/tests/estoque.test.mjs` (`node --test`): "'agua' com 'Água' na lista: sinaliza Água e não oferece criar (a API reaproveita o item)" |
| 6 | Profissionais e veículos só como pedido | `test_estoque.py::test_profissionais_e_veiculos_so_pedido_com_quantidade`, `::test_grupo_profissionais_forca_so_necessidade_e_veiculo_escolhe`, `::test_lista_base_tem_os_quatro_grupos_e_profissionais_e_veiculos_so_pedido` |
| 7 | Suíte verde (menos o teste de data conhecido) | `pytest`: 442 passam, 1 falha conhecida `test_inteligencia.py::test_fr025_descartada_sai_do_mapa_e_nao_verificada_expira_em_7_dias` (relógio real). Merge: `test_merge.py::test_abrigos_entram_no_merge_...`, `::test_itens_e_estoque_entram_no_merge_...`, `::test_familias_e_abrigados_entram_no_merge_...`; semente: `test_semente.py::test_semente_cria_abrigos_pessoas_e_estoque_ficticios_e_e_idempotente` |
| 8 | Este roteiro | `middleware/brasil/WALKTHROUGH.md` |

Caminhos de teste relativos a `middleware/brasil/` quando não indicado.

## Decisões de produto
Tomadas durante a fatia, sem regra no brief; todas já decididas:
- a) Decidido (ADR 0008): abrigo sensível nunca aparece na busca de outros gestores; só o dono acha a própria gente.
- b) Decidido (ADR 0008): de outros abrigos a busca mostra só o nome e "Entre em contato com a coordenação regional.", e quem saiu não aparece; nos próprios abrigos continua tudo, inclusive quem saiu ("Saiu <data>").
- c) Decidido (João, 2026-11-23): chegada em abrigo inativo é recusada (409), com mensagem clara para reativar o
  abrigo antes; a saída continua valendo. Testes: `test_abrigados.py::test_chegada_em_abrigo_inativo_409_e_nada_e_gravado`,
  `::test_abrigo_criado_inativo_tambem_recusa_chegada`, `::test_saida_de_abrigo_inativo_continua_valendo`,
  `::test_abrigo_inativo_de_outro_gestor_continua_404`; `test_frontend.py::test_pessoas_de_abrigo_inativo_pede_para_reativar_em_vez_de_registrar_chegada`.
- d) Decidido (João, 2026-11-23): saída com data antes da entrada continua recusada (422), já implementado e testado
  (`test_abrigados.py::test_saida_antes_da_entrada_422`).
- e) Decidido (João, 2026-11-23): por quanto tempo guardar os dados de quem saiu é decisão do cliente (LGPD) e não está
  implementado. **Bloqueia carregar dados reais**; até lá só dados fictícios da semente (ver o aviso no topo).
- f) Decidido (João, 2026-11-23): o status Urgente mantém a cor de alerta laranja que já existe (`--acento`), além do
  texto e do "!". Exceção aceita à regra do PRODUCT.md de verde como única cor de destaque.
- g) Decidido (João, 2026-11-23): a curadoria de quase-duplicados da lista compartilhada de itens fica para o backlog;
  hoje o agente só avisa (ADR 0007).

# Fatia 2a: Gestor Regional

Para explicar do começo ao fim o que entrou para o Gestor Regional. Decisões técnicas:
[ADR 0010](../../docs/adr/0010-gestor-regional-pendente-e-quem-confirma.md) (cadastro pendente e quem confirma),
[ADR 0011](../../docs/adr/0011-cobertura-do-regional-e-regional-mais-proximo.md) (cobertura, mais próximo, abrigo
sensível só com aprovação),
[ADR 0012](../../docs/adr/0012-pedidos-do-regional-e-estoque-que-se-move.md) (pedidos e estoque que se move),
[ADR 0013](../../docs/adr/0013-centros-de-distribuicao-como-linha-de-abrigos.md) (centros de distribuição),
[ADR 0014](../../docs/adr/0014-cancelar-um-envio-a-caminho.md) (cancelar um envio),
[ADR 0015](../../docs/adr/0015-painel-do-regional-se-atualiza-a-cada-minuto.md) (painel que se atualiza),
[ADR 0016](../../docs/adr/0016-indices-medidos-do-banco-brasil.md) (índices),
[ADR 0017](../../docs/adr/0017-busca-por-nome-do-regional.md) (busca de pessoas pelo Regional),
[ADR 0018](../../docs/adr/0018-ong-e-seus-abrigos.md) (a ONG e seus abrigos; o pedido dela chega ao Regional).
O Gestor Regional fecha quando o cenário final passa: `middleware/brasil/tests/test_cenario_final_regional.py`.
Ainda fora: a tela da Área (fatia 3).

## O que foi construído
- Papel `gestor_regional`: cadastro aberto em `/brasil/cadastro/regional`, a conta espera como pendente até o admin
  confirmar. Pendente só vê o próprio status.
- Cobertura: o Regional escolhe os municípios. Todo abrigo desses municípios entra no painel dele, inclusive os novos.
  Município dividido: os dois veem até um assumir. Abrigo em município sem Regional vai para o mais próximo.
- Abrigo sensível só aparece com aprovação do admin para aquele par Regional + abrigo.
- Verificar: o Regional verifica o abrigo, e a busca de pessoas do abrigo passa a valer para todos (ADR 0009).
- Painel: mapa e lista com pessoas x vagas, o que falta, o que sobra e "Não verificado". Só contagens, nunca nomes.
- Pedidos: marcar Urgente ou Precisa com quantidade é o pedido. O Regional manda (de outro abrigo ou de um doador),
  pode mandar menos, escalar para a Área ou cancelar um envio a caminho. O abrigo de destino confirma a chegada. O estoque
  muda sozinho.
- Buscar pessoa (ADR 0017): em `/brasil/regional/busca`, por nome e sobrenome, só nos abrigos que ele vê. Sem lista de nomes
  no painel. Cada busca fica registrada; 30 por hora.
- Relatório e CSV: uma linha por abrigo e centro, só contagens, com período para os pedidos recebidos.
- Painel vivo: recarrega a cada minuto e tem o botão "Atualizar" (ADR 0015).
- Pedido da ONG (ADR 0018): a ONG pede um item a vários abrigos; cada parte vira o pedido normal do abrigo, e o
  Regional o atende como qualquer outro. Os abrigos criados pela ONG aparecem no painel dele.
- Centro de distribuição: estoque sem pessoas. Quem gere é o Regional que o vê e o admin. O centro criado por um
  Regional já nasce assumido por ele. Ele é origem no "Mandar". O que chega nele vira Sobrando, depois de cobrir o que
  falta. Quem gere uma origem, abrigo ou centro, vê "O que saiu". Inativo, ele não manda e não pede. Para mudá-lo de
  município, o Regional precisa cobrir o novo. Se outro Regional também vê o centro, é preciso assumi-lo antes de mudá-lo
  de município ou de desativá-lo. O admin não precisa.

## Rodar local
Os mesmos comandos da fatia 1 (seção "Rodar local" acima). A semente também cria:

| Perfil (botão em `/brasil/entrar`) | O que tem |
|---|---|
| Regional | confirmado; cobre Porto Alegre e Canoas; vê os 4 abrigos de teste, a Casa de Acolhimento (sensível) por aprovação, a Escola de Eldorado do Sul como "mais próximo" e o centro de teste |
| Regional 2 | confirmado; cobre Canoas e Esteio; vê só o Ginásio Municipal (dividido com Regional); não vê o centro |
| Regional pendente | pendente; não cobre nada |

Centro da semente: "Centro de Distribuição de Teste", em Canoas, criado por Regional e já assumido por ele.

| Item | Estoque do centro |
|---|---|
| Água | Sobrando 800 |
| Roupas | Sobrando 50 (eram 60; 10 estão a caminho da Casa de Acolhimento) |
| Cesta básica | Precisa 40 (abre um pedido do centro) |

Pedidos da semente, um em cada estado:

| Abrigo | Pedido |
|---|---|
| Ginásio da Escola Estadual Fictícia | Água: 200 litros a caminho (Doador Fictício) e 300 abertos; Equipe de saúde: 2 abertos; Cesta básica: fechado |
| Ginásio Municipal de Teste | Cobertores: 50 escalados; Ambulância: 1 aberto |
| Casa de Acolhimento de Teste | Roupas: 20 abertas e 10 a caminho, do centro |
| Escola Fictícia de Eldorado do Sul | Colchões: 10 recebidos (da sobra da Escola) e 5 abertos |
| Centro de Distribuição de Teste | Cesta básica: 40 abertos |

## Roteiro na tela
1. Entre como "Regional pendente". A tela mostra só "Cadastro em análise."
2. Entre como "Admin". Em `/brasil/admin`, na etapa "Confirmar Regionais", confirme o Regional pendente.
3. Volte como "Regional pendente". Em "Escolher municípios", inclua dois municípios e salve.
4. Entre como "Regional". O painel mostra os 4 abrigos, com pessoas x vagas, Falta, Sobra e "Não verificado".
   O Ginásio Municipal diz "Dividido, ninguém assumiu"; Eldorado diz "Mais próximo · … km de …". O centro aparece à
   parte, em "Centros de distribuição (1)".
5. No Ginásio Municipal, toque em "Assumir este abrigo". Entre como "Regional 2": o abrigo sumiu do painel dele.
6. Como "Regional", toque em "Verificar" na Escola e confirme. Entre como "Gestor de Abrigo" e busque um nome em
   Pessoas: a busca agora vale para os outros abrigos.
7. Como "Regional", na seção "Pedidos", em Eldorado, Colchões (5 abertos): toque em "Mandar", escolha
   "Ginásio da Escola Estadual Fictícia (sobram 10 unidades)", deixe 5, toque em "Mandar" e depois em "Confirmar
   envio". O pedido fica "A caminho" e a sobra da Escola cai para 5 no painel.
8. Entre como "Gestor de Abrigo 2", abra o estoque de Eldorado. Em "A caminho", toque em "Chegou". Colchões vira OK.
9. Como "Gestor de Abrigo", no estoque da Escola, toque em "Chegou" nos 200 litros de Água. A Água passa a "precisa
   de 300". Marque Água como OK: o resto do pedido fecha.
10. Como "Regional", na Ambulância do Ginásio Municipal, toque em "Mandar", escolha "Doador ou órgão", digite
    "SAMU Fictício", deixe 1, toque em "Mandar" e depois em "Confirmar envio". Nenhum estoque muda. Como "Gestor de
    Abrigo 2", toque em "Chegou": a Ambulância sai da lista.
11. Como "Regional", na Equipe de saúde da Escola, toque em "Escalar" e confirme. O selo vira "Escalado para a Área".
12. Como "Regional", em "Centros de distribuição (1)", toque em "Abrir estoque" no Centro de Distribuição de Teste.
    Aparecem Água Sobrando 800, Roupas Sobrando 50 e Cesta básica Precisa 40. Em "O que saiu" está a Roupas
    (10), sem dizer para onde: o destino é sempre "Outro abrigo da região".
13. Volte pelo link "‹ Minha região". Em "Pedidos", na Casa de Acolhimento, Roupas (20 abertas), toque em "Mandar".
    Escolha "Centro: Centro de Distribuição de Teste", troque a quantidade para 5, toque em "Mandar" e
    depois em "Confirmar envio". Cinco ficam "A caminho" e 15 continuam abertas. Abra o estoque do centro: Roupas Sobrando 45.
14. Ainda em "Pedidos", no centro, Cesta básica (40 abertos), toque em "Mandar", escolha "Doador ou órgão", digite
    "Doação Fictícia", deixe 40, toque em "Mandar" e depois em "Confirmar envio". Abra o estoque do centro, e em "A
    caminho" toque em "Chegou". A Cesta básica passa a OK e o pedido fecha.
15. Entre como "Gestor de Abrigo" e abra o estoque da Escola. Em "O que saiu" está o envio de Colchões para
    Eldorado, sem o nome do abrigo de destino.
16. Como "Regional", em "Centros de distribuição", toque em "Novo centro". Escreva o nome, toque em "Continuar", digite
    latitude -29.92 e longitude -51.17 (Canoas), confirme o local, toque em "Continuar" na Situação e em "Criar centro".
    O painel volta com "Centro criado. Só você e o admin o veem."
17. Repita o passo 16 com latitude -30.08 e longitude -51.38 (Eldorado do Sul, que o Regional não cobre). Em "Criar
    centro" aparece "O centro precisa ficar num município que você cobre", com o que fazer, e nenhum centro novo é criado.
18. Entre como "Admin". Em `/brasil/admin`, abra "Centros de distribuição" e toque em "Novo centro". Crie um em Canoas
    (latitude -29.93, longitude -51.18). A tela volta com "Centro criado." e o centro aparece na lista, com
    "Abrir estoque" e "Editar".
19. Entre como "Regional". O centro do admin está no painel com "Dividido, ninguém assumiu". Toque em "Assumir este
    centro". Aparece "Centro assumido. Os outros Regionais não o veem mais." Entre como "Regional 2": o centro não está mais no painel.
    Se o Regional tentar mudar o centro para Porto Alegre, ou desativá-lo, antes de assumir, a tela pede para assumir
    primeiro.
20. Como "Regional", no Centro de Distribuição de Teste, toque em "Editar", abra "Situação", desligue "Ativo" e salve. O
    centro fica "Inativo", some de "De onde vem" e o pedido aberto dele fecha. Ligue de novo: o que ainda falta volta a
    ser pedido.
21. Como "Regional", em "Pedidos", na Casa de Acolhimento, Roupas tem 20 abertas e 10 a caminho. Toque em "Cancelar
    envio", escreva um motivo (3 a 500 caracteres) e toque em "Confirmar cancelamento". Aparece "Envio cancelado". As
    Roupas abertas passam de 20 para 30. No estoque do centro, Roupas Sobrando passa de 50 para 60. O motivo fica só no
    registro: nenhum gestor de abrigo o vê, e "O que saiu" não mostra o envio cancelado.
22. No painel, toque em "Relatório". Aparece uma linha por abrigo e centro, e a linha "Total" (pessoas e vagas só dos
    abrigos). Mude "De" e "Até" e toque em "Mostrar": só os pedidos recebidos mudam, o resto é de agora. Toque em
    "Baixar CSV": o arquivo `relatorio-regional-<de>-<ate>.csv` traz as mesmas linhas.
23. Volte a "Minha região". Acima do mapa está "Atualizado agora", e o painel se recarrega a cada minuto com a aba
    visível. Deixe um "Mandar" aberto por três minutos, e o texto vira "Atualizado há 3 min".
    Toque em "Atualizar" para recarregar na hora.
    Com um formulário ou uma confirmação aberta, nada recarrega, e "Atualizar" pede para terminar ou cancelar antes.
    Se a API sair do ar, os dados ficam na tela e o texto diz "Não deu para atualizar; tentamos de novo em 1 min".
    Se a sessão acabar, aparece "O painel parou de atualizar. É preciso entrar de novo."
24. Buscar pessoa (ADR 0017). Entre como "Regional". No painel, toque em "Buscar pessoa" (`/brasil/regional/busca`).
    Digite `reis joana` e toque em "Buscar". Aparece "Joana Fictícia Reis", com "Casa de Acolhimento de Teste · Porto
    Alegre · RS", o selo "Sensível" e o aviso "Abrigo de proteção: não informe o local a quem procura." Nunca aparecem mãe,
    CPF nem endereço. Digite `ma si`: "Ninguém com esse nome nos abrigos que você vê." (só vale palavra inteira.) Digite só
    `joana`: pede nome e sobrenome (422). Como "Regional 2", a mesma busca não acha ninguém: ele não vê esse abrigo. Quem já
    saiu do abrigo não aparece. Depois de 30 buscas na hora, "Você fez muitas buscas. Tente de novo em até uma hora."
25. Pedido da ONG, visto pelo Regional. Entre como "ONG", abra `/brasil/ong/pedido` ("Pedir para todos" em "Meus
    abrigos"), escolha o item Cobertores, marque só o "Abrigo da ONG Sem Gestor de Teste" com 30, toque em "Pedir para os
    abrigos" e depois em "Confirmar pedido". Entre como "Regional": em "Pedidos" há Cobertores, 30 abertos, nesse abrigo,
    igual a qualquer pedido de gestor. "Mandar", "Escalar" e "Cancelar envio" funcionam como nos passos 7 a 11 e 21. O
    Regional não vê quem pediu: para ele o pedido da ONG e o do gestor são iguais. Se o abrigo já tem o item como OK ou
    Sobrando, o pedido da ONG inteiro é barrado (409, com a lista de abrigos) e nada chega ao Regional. Abrigo sem gestor
    não tem quem confirme a chegada (BACKLOG, item 27).
26. Índices (ADR 0016): sete índices novos no banco, criados ao abrir a API. Nada muda na tela; na semente a diferença
    de tempo não aparece.

## Telas
### `/brasil/regional` (`regional`; `static/regional.js`, `static/pedidos.js`)
| POLITICA | API | Tabelas |
|---|---|---|
| servidor | `GET /brasil/regional/eu`, `GET /brasil/regional/painel` | lê `regionais`, `regional_municipios`, `abrigo_regional`, `abrigo_aprovacoes`, `abrigos`, `abrigo_itens`, contagem de `abrigados` |
| `mapa_regional` | `GET /brasil/regional/mapa` | lê as mesmas; malha IBGE |
| `assumir_abrigo` | `POST /brasil/regional/abrigos/{id}/assumir` | escreve `abrigo_regional` |
| `verificar_abrigo` | `POST /brasil/regional/abrigos/{id}/verificar` | escreve `abrigos.verificado`, `abrigo_verificacoes` |
| `pedidos_regional`, `painel_regional` | `GET /brasil/regional/pedidos`, `GET /brasil/regional/painel` (de novo depois de mandar ou escalar, para a sobra ficar certa) | lê `pedidos` e as do painel |
| `pedido_enviar` | `POST /brasil/regional/pedidos/{id}/enviar` | escreve `pedidos`, `abrigo_itens` da origem |
| `pedido_escalar` | `POST /brasil/regional/pedidos/{id}/escalar` | escreve `pedidos` |
| `pedido_cancelar` | `POST /brasil/regional/pedidos/{id}/cancelar` (corpo: `motivo`) | escreve `pedidos`, `pedido_cancelamentos` e o `abrigo_itens` da origem |
| servidor (página) | `GET /brasil/regional/relatorio?de=&ate=` (Flask), que chama `GET /regional/relatorio` | lê `abrigos`, `abrigo_itens`, `pedidos`, contagem de `abrigados` |
| servidor (arquivo) | `GET /brasil/regional/relatorio.csv?de=&ate=` | lê as mesmas |
| `pedidos_regional`, `painel_regional` | as mesmas rotas, de minuto em minuto e no botão "Atualizar" (`static/atualizacao.js`) | as mesmas |

### `/brasil/regional/busca` (`regional_busca`; `static/busca_regional.js`, ADR 0017)
| POLITICA | API | Tabelas |
|---|---|---|
| servidor (a página só tem o formulário) | nenhuma | nenhuma |
| `buscar_pessoas_regional` | `POST /brasil/regional/busca` (o nome vai no corpo, nunca na URL; o campo não tem `name`) | lê `abrigados` e a visão do painel; escreve `buscas_abrigados_log` e `buscas_abrigados_resultados` na mesma transação |

Regional pendente volta para `/brasil/regional`; outros perfis, 403. Resposta de campos fechados: nome, abrigo (nome,
município, UF), sensível e o aviso do abrigo de proteção. Até 10 resultados; centro nunca entra.

### `/brasil/regional/relatorio` (`regional_relatorio`; `regional_relatorio.html`)
| POLITICA | API | Tabelas |
|---|---|---|
| servidor | `GET /brasil/regional/relatorio?de=&ate=` (Flask), que chama `GET /regional/relatorio` | lê `abrigos`, `abrigo_itens`, `pedidos`, contagem de `abrigados` |
| servidor (arquivo) | `GET /brasil/regional/relatorio.csv?de=&ate=` | as mesmas |

Regional pendente volta para `/brasil/regional`. Os links "Relatório" e "Baixar CSV" estão no painel e na página.

### `/brasil/regional/municipios` (`regional_municipios`; `static/regional.js`)
| POLITICA | API | Tabelas |
|---|---|---|
| servidor | `GET /brasil/regional/municipios` | lê `regional_municipios` |
| `buscar_municipios` | `GET /brasil/municipios?q=` | nenhuma (malha IBGE) |
| `salvar_municipios` | `PUT /brasil/regional/municipios` | escreve `regional_municipios`, `regional_municipios_log`; tirar um município revoga as aprovações dali (`abrigo_aprovacoes_log`) |

### `/brasil/admin` (`admin`; etapas no próprio template)
| POLITICA | API | Tabelas |
|---|---|---|
| `regionais_pendentes`, `confirmar_regional` | `GET /brasil/admin/regionais`, `POST /brasil/admin/regionais/{uid}/confirmar` | lê e escreve `regionais` |
| `sensiveis_pendentes`, `aprovar_sensivel`, `revogar_sensivel`, `conferir_sensivel` | `GET /brasil/admin/sensiveis`, `POST /brasil/admin/sensiveis/{rid}/{aid}/aprovar` (e `revogar`, `conferir`) | lê e escreve `abrigo_aprovacoes`, `abrigo_aprovacoes_log` |

### `/brasil/abrigo/<id>/estoque`: o que mudou (`static/estoque.js`)
| POLITICA | API | Tabelas |
|---|---|---|
| servidor (os a caminho vêm na página, junto com o estoque) | `GET /brasil/abrigos/{id}/pedidos` | lê `pedidos` |
| `pedido_receber` | `POST /brasil/abrigos/{id}/pedidos/{pid}/receber` (devolve o pedido e o item como ficou) | escreve `pedidos`, `abrigo_itens` do destino |
| `estoque_abrigo` | `GET /brasil/abrigos/{id}/estoque`, só quando o item recebido tinha saído da lista | lê `abrigo_itens`, `itens` |

O gestor vê a fonte só em texto: "Doador: …" ou "Outro abrigo da região", nunca o nome do abrigo de origem.
Se a chegada deixa o item Urgente ou Precisa sem quantidade, a tela abre o item com "Chegaram … Ainda precisa?".

### Centros de distribuição: o que entrou (ADR 0013)
| POLITICA | API | Tabelas |
|---|---|---|
| servidor (o painel traz `centros`) | `GET /brasil/regional/painel` | lê `centros` junto com `abrigos` |
| `centros` (só admin) | `GET /brasil/centros` | lê `centros`, `abrigos` |
| `municipio_centro` | `GET /brasil/centros/municipio` | nenhuma (malha IBGE) |
| `criar_centro` | `POST /brasil/centros` | escreve `abrigos` e `centros` na mesma transação; Regional nasce dono em `abrigo_regional` |
| `editar_centro` | `PUT /brasil/centros/{centro_id}` | escreve `abrigos`; ao mudar de município, `abrigo_regional`; ao ativar ou desativar, `pedidos` |
| `assumir_abrigo` (vale para centro) | `POST /brasil/regional/abrigos/{id}/assumir` | escreve `abrigo_regional` |
| servidor (a página embute `saidas`) | `GET /brasil/abrigos/{id}/saidas` | lê `pedidos` |
| `estoque_abrigo`, `atualizar_estoque`, `remover_estoque`, `pedido_receber` | as mesmas rotas, agora também para Regional e admin, só em centro (id de abrigo: 404) | as do estoque |
| `sugerir_itens`, `grupos_itens`, `criar_item` | a lista de itens, uma só para todos, agora também para Regional e admin | `itens` |
| `pedido_enviar` com `{"tipo": "centro", "centro_id"}` | `POST /brasil/regional/pedidos/{id}/enviar` | escreve `pedidos`, `abrigo_itens` do centro |

Páginas (Regional confirmado e admin; Regional pendente volta para `/brasil/regional`; outros perfis, 403):
`/brasil/centros/novo`, `/brasil/centros/<id>/editar`, `/brasil/centros/<id>/estoque`. O estoque do centro usa a mesma tela do
abrigo. `verificar_abrigo` num centro dá 404. Pessoas, busca e abrigos de proteção nunca incluem centro.

## "Pronto quando" x testes
| # | Critério | Testes |
|---|---|---|
| 1 | Cadastro pendente, admin confirma, Regional escolhe municípios | `test_regionais.py::test_cadastro_de_regional_cria_conta_pendente`, `::test_admin_lista_pendentes_e_confirma`; `test_cobertura.py::test_regional_escolhe_os_municipios_que_cobre`; `frontend/brasil/tests/test_regional.py::test_cadastro_de_regional_envia_o_orgao_entra_e_vai_para_a_tela_do_regional` |
| 2 | Painel com pessoas x vagas, falta, sobra, não verificado; sensível com aprovação | `test_cobertura.py::test_painel_mostra_os_abrigos_da_cobertura_com_contagens_necessidades_e_sobras`; `test_sensiveis.py::test_sensivel_aprovado_aparece_no_painel_com_endereco_e_ponto`, `::test_sensivel_sem_aprovacao_nao_aparece_no_painel_do_regional` |
| 3 | Município dividido e mais próximo | `test_cobertura.py::test_municipio_dividido_os_dois_veem_ate_um_assumir`, `::test_abrigo_sem_regional_aparece_para_o_mais_proximo` |
| 4 | Verificar libera a busca do abrigo | `test_cobertura.py::test_regional_verifica_e_a_busca_do_abrigo_passa_a_todos` |
| 5 | 200 de 300 da sobra de outro abrigo; o resto fica aberto; OK fecha | `test_pedidos.py::test_envio_parcial_da_um_a_caminho_de_200_deixa_100_aberto_e_a_origem_com_300`, `::test_receber_o_parcial_deixa_o_destino_precisando_de_100_e_ok_fecha_o_resto` |
| 6 | Doador muda só o destino; ambulância sem estoque | `test_pedidos.py::test_doador_nao_mexe_em_nenhum_estoque_ao_enviar_e_o_destino_so_muda_ao_receber`, `::test_ambulancia_de_doador_nao_mexe_em_estoque_ao_enviar_e_a_necessidade_cai_ao_receber` |
| 7 | Escalar fica registrado | `test_pedidos.py::test_escalar_grava_quem_e_quando_sem_mostrar_ao_gestor_e_escalar_de_novo_409` |
| 8 | Fora da cobertura = 404; nenhum nome de abrigado ao Regional | `test_cobertura.py::test_abrigo_fora_da_cobertura_responde_404_igual_ao_inexistente`, `::test_nenhuma_resposta_ao_regional_tem_nome_de_abrigado`; `test_pedidos.py::test_regional_fora_da_visao_recebe_404_igual_ao_de_pedido_inexistente`, `::test_nenhuma_resposta_de_pedidos_ao_regional_tem_nome_de_abrigado` |
| 9 | Nada secreto no navegador cobre as telas novas | `frontend/brasil/tests/test_nada_secreto_no_navegador.py::test_a_varredura_viu_o_painel_e_os_municipios_do_regional_confirmado`, `::test_a_varredura_viu_os_pedidos_nas_duas_telas` |

Centros de distribuição (testes em `tests/test_centros.py`, salvo onde indicado):
| # | Critério | Testes |
|---|---|---|
| 10 | Regional cria em município que cobre; admin em qualquer um | `test_regional_cria_centro_no_municipio_que_cobre_e_le_com_os_campos_combinados`, `::test_admin_cria_centro_em_qualquer_municipio_e_o_ve_sem_visao` |
| 11 | Fora da cobertura = 422 e nada gravado; ponto fora do Brasil = 422 | `::test_regional_nao_cria_centro_em_municipio_que_nao_cobre_422_e_nada_e_gravado`, `::test_centro_com_ponto_fora_do_brasil_422`, `::test_se_a_linha_do_centro_falha_nao_sobra_linha_de_abrigo` |
| 12 | Editar nome, endereço, ponto e ativo | `::test_editar_centro_troca_nome_endereco_ponto_e_ativo`, `::test_editar_sem_mudar_de_municipio_nao_exige_cobertura` |
| 13 | Nasce assumido pelo Regional que criou; o do admin segue a regra normal | `::test_centro_criado_por_regional_nasce_assumido_e_o_outro_do_municipio_dividido_nao_o_ve`, `::test_centro_do_admin_segue_a_regra_normal_e_o_regional_pode_assumir`, `::test_se_quem_criou_deixa_de_cobrir_o_centro_volta_a_quem_cobre` |
| 14 | Painel traz os centros à parte; verificar centro = 404 | `::test_painel_do_regional_traz_centros_separados_dos_abrigos_com_a_lista_fechada`, `::test_verificar_centro_404_e_nada_e_registrado` |
| 15 | Estoque, pedidos e recebimento do centro para Regional e admin; o resto 404 ou 403 | `::test_regional_e_admin_usam_o_estoque_os_pedidos_e_o_recebimento_do_centro`, `::test_estoque_pedidos_recebimento_e_saidas_so_para_quem_gere_o_lugar`, `::test_so_regional_confirmado_e_admin_usam_as_rotas_de_centro` |
| 16 | Mandar a partir do centro desconta da sobra; sem sobra = 409 | `::test_envio_do_pedido_inteiro_a_partir_do_centro_desconta_da_sobra`, `::test_envio_parcial_a_partir_do_centro_da_um_a_caminho_de_200_deixa_100_aberto_e_o_centro_com_300`, `::test_centro_sem_sobra_suficiente_409_e_nada_muda`, `::test_destino_e_regional_veem_o_envio_do_centro_como_centro_de_distribuicao_com_o_nome` |
| 17 | O que chega no centro vira Sobrando; no abrigo, a regra de sempre | `::test_o_que_chega_no_centro_segue_a_regra_do_centro`, `::test_o_que_chega_num_abrigo_segue_a_regra_de_sempre` |
| 18 | O centro também pede | `::test_centro_que_marca_urgente_ou_precisa_com_quantidade_abre_pedido_que_o_regional_ve_e_atende` |
| 19 | "O que saiu" sem nome de destino, as 50 mais recentes | `::test_saidas_traz_so_a_caminho_e_recebido_com_campos_fechados_e_destino_generico`, `::test_saidas_traz_as_50_mais_recentes_primeiro`, `::test_saidas_de_envio_a_destino_sensivel_mostra_so_outro_abrigo_da_regiao` |
| 20 | Centro nunca vira abrigo (pessoas, busca, proteção, verificação), nunca sensível, sem capacidade nem pessoas | `::test_toda_rota_get_e_post_da_api_esta_classificada_quanto_a_centros`, `::test_centro_nunca_aparece_em_pessoas_busca_abrigos_de_protecao_nem_verificacao`, `::test_sensivel_capacidade_e_tipo_no_corpo_nao_tem_efeito_e_o_centro_nunca_e_sensivel`, `::test_nenhuma_resposta_sobre_o_centro_traz_capacidade_tipo_ou_pessoas` |
| 21 | Telas: política, páginas e estoque do centro | `frontend/brasil/tests/test_frontend.py::test_politica_dos_centros_e_do_recebimento_para_regional_e_admin`, `::test_paginas_do_centro_abrem_para_regional_confirmado_e_admin`, `::test_estoque_do_centro_traz_embutidos_o_estoque_os_a_caminho_e_as_saidas`; `test_regional.py::test_paginas_do_centro_do_regional_pendente_voltam_ao_status_sem_chamar_mais_nada`; `pedidos.test.mjs` (origem de centro, "texto da saída") |
| 22 | Nada secreto no navegador cobre as telas novas | `frontend/brasil/tests/test_nada_secreto_no_navegador.py::test_a_varredura_viu_as_tres_paginas_do_centro_e_as_saidas`, `::test_a_varredura_viu_as_saidas_no_estoque_do_gestor_do_abrigo` |
| 23 | Merge e semente | `test_merge.py::test_centros_entram_no_merge_com_id_colidindo_e_o_pedido_que_sai_do_centro_aponta_para_o_id_novo`; `test_semente.py::test_semente_traz_o_centro_de_canoas_criado_e_assumido_pelo_regional`, `::test_semente_deixa_o_estoque_do_centro_com_agua_roupas_e_cesta_basica`, `::test_semente_tem_envio_a_caminho_de_10_roupas_do_centro_para_a_casa_de_acolhimento`, `::test_semente_repetida_nao_duplica_o_centro_nem_o_que_sai_dele` |
| 24 | Mudar o município: só para um que o Regional cobre, e assumindo antes se outro também vê; fica com quem mudou | `::test_regional_que_muda_o_centro_compartilhado_para_fora_da_sua_cobertura_422_nada_muda_e_nao_o_assume`, `::test_regional_nao_muda_o_municipio_do_centro_que_outro_regional_tambem_ve_sem_assumir_409_e_nada_muda`, `::test_regional_que_muda_o_municipio_leva_o_centro_mesmo_com_atribuicao_antiga_de_outro_regional_valida_no_destino` |
| 25 | Centro inativo não manda e não abre pedido; os abertos fecham; o que está a caminho chega; abrigo não muda | `::test_centro_inativo_nao_manda_409_e_nem_o_estoque_nem_o_pedido_mudam`, `::test_regional_nao_desativa_o_centro_que_outro_regional_tambem_ve_sem_assumir_409_e_nada_muda`, `::test_desativar_o_centro_fecha_os_pedidos_abertos_e_escalados_e_deixa_o_estoque_como_esta`, `::test_o_que_ja_estava_a_caminho_do_centro_inativo_chega_pela_regra_da_chegada_sem_abrir_pedido`, `::test_abrigo_inativo_continua_pedindo_e_desativar_nao_fecha_o_pedido_aberto` |
| 26 | Cancelar: a quantidade volta à origem e o destino volta a pedir; doador não mexe em estoque | `test_cancelar_envio.py::test_cancelar_envio_inteiro_de_abrigo_devolve_a_sobra_a_origem_e_o_destino_volta_a_pedir`, `::test_cancelar_envio_do_doador_nao_mexe_em_estoque_nenhum`; `test_semente.py::test_semente_roda_de_novo_depois_de_cancelar_um_envio_e_nao_deixa_registro_de_cancelamento` |
| 27 | Só o que está a caminho cancela; motivo de 3 a 500 caracteres; fora da visão = 404 | `test_cancelar_envio.py::test_cancelar_pedido_que_nao_esta_a_caminho_da_409_e_nada_muda`, `::test_motivo_fora_de_3_a_500_caracteres_da_422_e_nada_muda`, `::test_regional_fora_da_visao_recebe_o_mesmo_404_do_pedido_inexistente_e_nada_muda` |
| 28 | O motivo não chega ao gestor de abrigo; cancelar e receber juntos: vale um só | `test_cancelar_envio.py::test_motivo_nao_aparece_em_resposta_nenhuma_ao_gestor_de_abrigo_mas_o_destino_ve_o_pedido_cancelado`, `::test_cancelar_e_receber_ao_mesmo_tempo_so_um_vale_e_o_estoque_fica_de_um_lado_so`; `pedidos.test.mjs` ("motivo de 3 a 500 caracteres…", "motivo vazio…") |
| 29 | Relatório: uma linha por lugar, total só de pessoas dos abrigos, sem nomes | `test_relatorios.py::test_totais_somam_pessoas_e_capacidade_so_dos_abrigos_e_itens_e_pedidos_de_todos_os_lugares`, `::test_nenhum_nome_de_abrigado_nem_da_mae_nem_cpf_sai_no_json_nem_no_csv` |
| 30 | Período só para os recebidos (sete dias por padrão; até 366; 422 se inválido) | `test_relatorios.py::test_abertos_e_a_caminho_sao_de_agora_e_nao_mudam_com_o_periodo`, `::test_sem_datas_o_periodo_sao_os_ultimos_7_dias_com_hoje_e_os_dois_extremos_contam`, `::test_periodo_invertido_data_invalida_ou_acima_de_366_dias_da_422` |
| 31 | "Baixar CSV": anexo em UTF-8, com o período no nome; só Regional confirmado | `test_relatorios.py::test_csv_vem_como_anexo_em_utf8_com_o_periodo_no_nome_do_arquivo`, `::test_so_regional_confirmado_le_o_relatorio`; `frontend/brasil/tests/test_relatorio.py::test_link_do_csv_aponta_para_a_rota_do_flask_e_nao_para_a_api`, `::test_painel_do_regional_confirmado_tem_o_link_do_relatorio` |
| 32 | Recarrega a cada minuto com a aba visível; não com formulário aberto; "Atualizar" na hora | `atualizacao.test.mjs` ("só recarrega quando passou um minuto…", "com a aba escondida não recarrega…", "com formulário ou confirmação aberta não recarrega sozinho…", "o botão Atualizar recarrega na hora…"); `test_regional.py::test_painel_tem_o_botao_atualizar` |
| 33 | "Atualizado há X min"; falha mantém os dados e avisa; 401 ou 403 para | `atualizacao.test.mjs` ("o texto do tempo…", "falhou: guarda a hora do último sucesso…", "sair (401 ou 403)…"); `test_regional.py::test_painel_mostra_ha_quanto_tempo_atualizou_sem_anunciar_a_cada_minuto`, `::test_painel_anuncia_quando_nao_deu_para_atualizar` |
| 34 | Sete índices existem, também no banco que já existia; a consulta usa o índice | `test_indices.py::test_indice_existe_no_banco_novo_na_tabela_e_nas_colunas_combinadas`, `::test_indice_chega_ao_banco_que_ja_existia_quando_a_api_o_abre`, `::test_consulta_do_modulo_usa_o_indice_feito_para_ela` |

Busca por nome, ONG e cenário final (lotes 1 e 2). Testes em `middleware/brasil/tests/`, salvo onde indicado:
| # | Critério | Testes |
|---|---|---|
| 35 | Busca do Regional: só Regional confirmado, nome no corpo, sem GET | `test_busca_regional.py::test_regional_confirmado_200_e_get_nao_existe`, `::test_regional_pendente_403_e_nada_gravado`, `::test_outros_papeis_403_e_nada_gravado`, `::test_sem_identidade_ou_adulterada_401` |
| 36 | Palavras inteiras em qualquer ordem ("reis joana" acha; prefixo e curinga não); mínimo de duas palavras | `test_busca_regional.py::test_palavras_em_qualquer_ordem`, `::test_prefixo_nao_vale_e_a_busca_conta_e_grava`, `::test_curingas_nao_funcionam`, `::test_termo_invalido_422_nao_conta_nem_grava` |
| 37 | Só a visão do painel; sensível só com aprovação e com aviso; centro e quem saiu nunca | `test_busca_regional.py::test_fora_da_visao_e_igual_a_ninguem`, `::test_sensivel_so_com_aprovacao_aviso_e_revogar`, `::test_centro_de_distribuicao_nunca_aparece`, `::test_quem_saiu_nao_aparece_e_o_homonimo_presente_sim` |
| 38 | Campos fechados (sem mãe, CPF, endereço nem total); até 10 resultados; painel e relatório sem nomes | `test_busca_regional.py::test_campos_da_resposta_sao_so_os_da_lista_fechada`, `::test_dez_resultados_em_ordem_sem_total`, `::test_painel_e_relatorio_nao_trazem_nomes` |
| 39 | 30 buscas por hora (a 31ª dá 429); cada busca fica registrada | `test_busca_regional.py::test_trinta_por_hora_a_31a_da_429_e_nao_grava_e_a_janela_e_movel`, `::test_registro_grava_termo_normalizado_inteiro_e_abrigos_distintos`, `::test_falha_na_gravacao_do_resultado_desfaz_o_log` |
| 40 | Tela da busca: política, página, campo sem `name`, botão no painel | `frontend/brasil/tests/test_regional.py::test_busca_de_pessoas_so_para_o_regional_e_o_nome_vai_no_corpo`, `::test_pagina_de_busca_do_regional_confirmado_com_campo_sem_name`, `::test_pagina_de_busca_do_regional_pendente_volta_ao_status`, `::test_painel_tem_o_botao_buscar_pessoa`; `busca_regional.test.mjs` |
| 41 | O abrigo que a ONG cria entra na visão do Regional; o "trazido" segue com o gestor | `test_ong_convites.py::test_ong_cria_abrigo_sem_gestor_e_funcional`, `::test_entrada_traz_o_abrigo_sem_mudar_gestor_nem_verificacao`, `::test_q40_toda_troca_de_gestor_zera_a_verificacao` |
| 42 | O que a ONG vê: lista fechada, "menos de 5", nada de pessoa | `test_ong_visao.py::test_contagem_de_presentes_esconde_de_1_a_4`, `::test_nenhum_dado_de_pessoa_e_so_as_chaves_da_lista_fechada`, `::test_sensivel_proprio_aparece_sem_endereco_lat_lon_e_o_alheio_nao` |
| 43 | O pedido da ONG vira pedido normal: o Regional manda e o gestor recebe | `test_ong_pedidos.py::test_por_abrigo_grava_precisa_regional_manda_e_gestor_recebe`, `::test_o_gestor_ve_o_pedido_da_ong_e_pode_tirar_ou_corrigir`, `::test_com_40_a_caminho_pedir_250_deixa_o_aberto_em_210` |
| 44 | Pedido da ONG: tudo ou nada; OK ou Sobrando barra o pedido inteiro | `test_ong_pedidos.py::test_ok_ou_sobrando_barra_o_pedido_inteiro_e_so_lista_o_afetado`, `::test_falha_no_terceiro_abrigo_desfaz_os_dois_primeiros`, `::test_abrigo_fora_do_escopo_da_ong_da_o_mesmo_404_e_nada_grava` |
| 45 | Cenário final do Regional, de ponta a ponta | `test_cenario_final_regional.py` |

O Gestor Regional fecha quando `test_cenario_final_regional.py` passa.

Semente: `test_semente.py::test_semente_tem_pedidos_em_cada_estado`,
`::test_semente_pedido_aberto_e_o_que_precisa_menos_o_que_esta_a_caminho`. Telas: `frontend/brasil/tests/pedidos.test.mjs`
(`node --test frontend/brasil/tests/pedidos.test.mjs`).

## ONG e seus abrigos (ADR 0018)
A semente cria duas ONGs de teste (botões "ONG" e "ONG 2" em `/brasil/entrar`):

| Conta | Abrigos |
|---|---|
| `ong` (ong@teste.brasil) | "Abrigo da ONG Sem Gestor de Teste" (Porto Alegre, criado por ela, sem gestor, 3 pessoas presentes: aparece "menos de 5") e "Ginásio Municipal de Teste" (de `gestor2`, trazido; o gestor continua o gestor) |
| `ong2` (ong2@teste.brasil) | "Abrigo da Segunda ONG de Teste" (Porto Alegre, criado por ela, sem gestor); não vê nada da `ong` |

Convite de gestão pendente da `ong` para o abrigo sem gestor, para o e-mail `gestor@teste.brasil`, com o código fixo de teste
`7KQM-2WXP-4DNF` (só para teste; no banco fica o SHA-256, nunca o código). Entre como "Gestor", informe o código e aceite: o
abrigo passa a ser dele e deixa de ser "sem gestor". Repetir a semente refaz tudo. Os abrigos novos aparecem também no painel do
Regional (Porto Alegre).
