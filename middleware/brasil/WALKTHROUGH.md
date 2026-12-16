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
[ADR 0012](../../docs/adr/0012-pedidos-do-regional-e-estoque-que-se-move.md) (pedidos e estoque que se move).
Ainda fora: centros de distribuição (próxima branch), a tela da Área (fatia 3), cancelar um envio (issue #22).

## O que foi construído
- Papel `gestor_regional`: cadastro aberto em `/brasil/cadastro/regional`, a conta espera como pendente até o admin
  confirmar. Pendente só vê o próprio status.
- Cobertura: o Regional escolhe os municípios. Todo abrigo desses municípios entra no painel dele, inclusive os novos.
  Município dividido: os dois veem até um assumir. Abrigo em município sem Regional vai para o mais próximo.
- Abrigo sensível só aparece com aprovação do admin para aquele par Regional + abrigo.
- Verificar: o Regional verifica o abrigo, e a busca de pessoas do abrigo passa a valer para todos (ADR 0009).
- Painel: mapa e lista com pessoas x vagas, o que falta, o que sobra e "Não verificado". Só contagens, nunca nomes.
- Pedidos: marcar Urgente ou Precisa com quantidade é o pedido. O Regional manda (de outro abrigo ou de um doador),
  pode mandar menos ou escalar para a Área. O abrigo de destino confirma a chegada. O estoque muda sozinho.

## Rodar local
Os mesmos comandos da fatia 1 (seção "Rodar local" acima). A semente também cria:

| Perfil (botão em `/brasil/entrar`) | O que tem |
|---|---|
| Regional | confirmado; cobre Porto Alegre e Canoas; vê os 4 abrigos de teste, a Casa de Acolhimento (sensível) por aprovação e a Escola de Eldorado do Sul como "mais próximo" |
| Regional 2 | confirmado; cobre Canoas e Esteio; vê só o Ginásio Municipal (dividido com Regional) |
| Regional pendente | pendente; não cobre nada |

Pedidos da semente, um em cada estado:

| Abrigo | Pedido |
|---|---|
| Ginásio da Escola Estadual Fictícia | Água: 200 litros a caminho (Doador Fictício) e 300 abertos; Equipe de saúde: 2 abertos; Cesta básica: fechado |
| Ginásio Municipal de Teste | Cobertores: 50 escalados; Ambulância: 1 aberto |
| Casa de Acolhimento de Teste | Roupas: 30 abertas |
| Escola Fictícia de Eldorado do Sul | Colchões: 10 recebidos (da sobra da Escola) e 5 abertos |

## Roteiro na tela
1. Entre como "Regional pendente". A tela mostra só "Cadastro em análise."
2. Entre como "Admin". Em `/brasil/admin`, na etapa "Confirmar Regionais", confirme o Regional pendente.
3. Volte como "Regional pendente". Em "Escolher municípios", inclua dois municípios e salve.
4. Entre como "Regional". O painel mostra os 4 abrigos, com pessoas x vagas, Falta, Sobra e "Não verificado".
   O Ginásio Municipal diz "Dividido, ninguém assumiu"; Eldorado diz "Mais próximo · … km de …".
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

Semente: `test_semente.py::test_semente_tem_pedidos_em_cada_estado`,
`::test_semente_pedido_aberto_e_o_que_precisa_menos_o_que_esta_a_caminho`. Telas: `frontend/brasil/tests/pedidos.test.mjs`
(`node --test frontend/brasil/tests/pedidos.test.mjs`).
