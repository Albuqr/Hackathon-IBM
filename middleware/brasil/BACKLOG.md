# Backlog da gestão de abrigos

Pendências da fatia 1 (`feat/brasil-abrigos`). Contexto em `WALKTHROUGH.md` e nas ADRs 0005 a 0008.

## 1. Tempo de guarda dos dados de quem saiu (bloqueio)
- **O quê:** definir por quanto tempo nome, nome da mãe, CPF e datas de quem saiu do abrigo ficam guardados, e
  implementar a regra (apagar ou anonimizar depois do prazo).
- **Por quê:** são dados pessoais de gente vulnerável (LGPD). Hoje nada é apagado.
- **Quem decide / o que destrava:** o cliente, sob a LGPD. **Bloqueia carregar qualquer dado real**; até lá só os dados
  fictícios da semente (`semear_teste.py`).

## 2. Curadoria de quase-duplicados na lista compartilhada de itens
- **O quê:** um jeito de unir ou renomear itens quase iguais ("agua" e "Água mineral") na lista `itens`, mantendo o
  estoque dos abrigos apontando para o item certo.
- **Por quê:** a lista cresce com itens criados por qualquer gestor; o agente `itens_duplicados` só sinaliza e nunca une
  (ADR 0007), então quase-duplicados podem se acumular e atrapalhar a soma por item.
- **Quem decide / o que destrava:** o João, ao definir quem faz a curadoria (papel novo ou admin) e como unir sem perder
  dados de outro abrigo. Adiado por decisão do João (2026-11-23).

## 3. Ligar o CSRF em modo de bloqueio (bloqueia deploy)
- **O quê:** ligar `CSRF_MODE=enforce`. Antes, todo formulário leva `{% csrf_token %}` (hoje só
  `cadastro_regional.html`; faltam `entrar.html`, `cadastro.html` e os de `frontend/templates/`) e o fetch do
  encaminhador leva o cabeçalho `X-CSRF-Token` (o `csrf.js` e a `<meta name="csrf-token">` da `fix/security-backlog`).
- **Por quê:** `frontend/csrf.py` está instalado em modo `report`: ele só registra no log o POST sem token e deixa
  passar. Até o `enforce`, nenhum formulário está protegido por token; só pelo cookie `SameSite=Lax`.
- **Bloqueio de deploy:** não publicar em produção sem este item (decisão do João, 2026-12-15).

## 4. Link da marca no cabeçalho com altura menor que 44px no celular (feito)
- **Feito (2026-12-08):** os links do cabeçalho (marca, menu, Tema, Sair) têm 44px de altura e largura em qualquer
  largura; medido em 390px e 1280px na tela "Meu abrigo".
- **O quê:** o link da marca no cabeçalho tem cerca de 25px de altura em 390px; as demais áreas de toque já têm 44px.
- **Por quê:** difícil de tocar com o dedo; achado na conferência final (T11).
- **Quem decide / o que destrava:** só ajuste de CSS; não precisa de decisão de produto.

## 5. Botões desabilitados com pouco contraste e legenda do rodapé em 12px
- **O quê:** botões desabilitados ficam com contraste baixo e a legenda de cores do rodapé usa 12px (a linha de status "SISTEMA ONLINE · Última coleta" saiu do rodapé).
- **Por quê:** acessibilidade (legibilidade para quem usa o celular ao ar livre ou tem baixa visão).
- **Quem decide / o que destrava:** ajuste de CSS; confirmar com o design os valores de cor e tamanho.

## 6. Zoom do mapa sobrepõe "Crises visíveis"
- **O quê:** os botões de zoom do mapa ficam por cima do bloco "Crises visíveis".
- **Por quê:** esconde parte da informação e do controle.
- **Quem decide / o que destrava:** ajuste de layout do mapa; não precisa de decisão de produto.

## 7. Nota no PRODUCT.md sobre a exceção do "Urgente"
- **O quê:** registrar em `PRODUCT.md` que o "Urgente" do estoque é uma exceção deliberada à regra visual dos demais estados.
- **Por quê:** sem a nota, a exceção parece um erro de estilo e pode ser "corrigida" por engano.
- **Quem decide / o que destrava:** o João confirma o texto da nota.

## 8. Node 24 falha quando a pasta de testes inteira roda
- **O quê:** com Node 24, `node --test` apontando para a pasta toda falha; rodar o arquivo `e2e/app.spec.mjs` direto funciona.
- **Por quê:** quem rodar os testes de tela pela pasta vê falha que não é do código.
- **Quem decide / o que destrava:** investigar o comportamento do Node 24 ou fixar o comando no README.

## 9. Segurança adiada (`fix/security-backlog` e achados do SAST)
- **O quê:** fazer o `fix/security-backlog` e limpar os achados que o testkit aponta: CSRF em `cadastro.html` e
  `entrar.html` (item 3), `nan-injection` em `frontend/app.py`, SHA1 em `middleware/brasil/noticias.py`,
  `request-with-http` (`middleware/main.py`, `telegram_bot/bot.py`, `tools/`) e o `osv-scanner` de dependências, que já
  falha em `main`.
- **Por quê:** o job `security` do CI fica vermelho por esses achados, quase todos já vinham de `main`. Adiado porque
  isto é um protótipo com semente fictícia, sem dados reais (2026-11-23).
- **Trava afrouxada até este item fechar (2026-12-09):** no PR, o semgrep só bloqueia achado novo em relação à base;
  na `main`, o scan completo só relata na aba Security. Ao fechar este item, apague a variável `SEMGREP_SO_RELATORIO`
  do job `security` em `.github/workflows/testkit.yml` para a `main` voltar a bloquear.
- **Quem decide / o que destrava:** **tem de estar feito antes de qualquer dado real ou deploy público.**

## 10. Conferir o CPF no celular em 390px
- **O quê:** olhar nas telas, em 390px de largura, que o CPF (000.000.000-00) não quebra no meio na lista, na
  confirmação da chegada e na busca.
- **Por quê:** o `white-space: nowrap` do `.cpf` só foi coberto por teste de código; a conferência visual não foi feita
  (2026-11-23). Em amostra funciona no desktop.
- **Quem decide / o que destrava:** antes de mostrar a usuários reais em celular.

## 11. Quatro testes de tela (e2e) falham por tempo limite de 30s
- **O quê:** em `frontend/brasil/tests/e2e/app.spec.mjs`, estes quatro testes param no tempo limite de 30s:
  - "AC-015.2 sair de uma crise pelo perfil devolve o Inscrever-se ao popup"
  - "AC-006.2 admin vê Confirmar na notícia; ONG vê Criar campanha e não Confirmar · AC-018.1 pré-preenchido"
  - "AC-019.1 campanha: convidar e remover voluntário, editar e encerrar"
  - "AC-015.1 perfil sem localização salva o resto (sem erro de local)"
- **Por quê:** já falhavam em `704d702`, antes do redesenho de Meu abrigo; a causa não é dele. Ainda não foram
  corrigidos e precisam de investigação.
- **Quem decide / o que destrava:** quem investigar a suíte e2e; não precisa de decisão de produto.

## 12. Contornos e nome no modo Pixels do mapa principal
- **O quê:** no modo Pixels do mapa principal (`/brasil/mapa`), mostrar os contornos dos municípios por cima da
  grade (hoje a divisa das UFs fica por baixo dos pixels). Ao passar o mouse ou tocar, mostrar o nome da crise e o
  nome do município; hoje só aparece o `title` nativo, que o Chrome mostra com atraso e não atualiza. O mapa de Meu
  abrigo já faz isso (`frontend/brasil/static/abrigo.js`, com o motor compartilhado em `camadas.js`), então dá para
  reaproveitar.
- **Por quê:** consistência entre os dois mapas. Hoje o modo Pixels do mapa principal não diz o que está sob o ponteiro.
- **Quem decide / o que destrava:** adiado pelo João (2026-12-08); o cliente vai testar as telas do abrigo, não o mapa
  principal. Não precisa de decisão de produto para fazer.

## 13. Identidade do usuário sem assinatura (`X-Brasil-Usuario`) (feito)
- **Feito (2026-12-09):** o frontend assina a identidade com a `BRASIL_IDENTIDADE_KEY` (só na API e no frontend),
  válida por 60 s; a API recusa com 401 id trocado, assinatura adulterada, expirada ou ausente. A sessão do Flask usa
  uma chave derivada da mesma chave, com rótulo próprio. Detalhes no ADR 0004, atualização 2026-12-09.
- **O quê:** a identidade do usuário do Brasil viaja da API como um id inteiro puro no cabeçalho `X-Brasil-Usuario`
  (enviado por `frontend/brasil/api_cliente.py`, lido em `middleware/brasil/acesso.py` por `Acesso.identidade` e
  `Acesso.exige`). Quem tiver o token da API (`X-Crisis-Token`) age como qualquer usuário, inclusive o admin, só
  trocando o número. Direção possível (não decidida): assinar a identidade (HMAC com `SECRET_KEY` sobre id + validade)
  ou derivá-la do token de sessão.
- **Por quê:** o buraco existe mesmo com um `SECRET_KEY` válido: o papel vem do `brasil.db`, mas nada prova que o id é
  de quem está logado. Decisão do João (2026-12-08): corrigir numa branch separada.
- **Quem decide / o que destrava:** o João. **Bloqueia carregar qualquer dado real**; não precisa de decisão de produto
  para começar.

## 14. Ingestão de crises sem identidade (`POST /brasil/eventos`) (feito)
- **Feito (2026-12-09):** a rota exige o token próprio `BRASIL_INGESTAO_TOKEN` (cabeçalho `X-Brasil-Ingestao`), valida
  o corpo com `EventoExterno` (422 se algum item for inválido), decide a verificação (notícia sempre não verificada) e
  só grava e atualiza. Detalhes no ADR 0004, atualização 2026-12-09.
- **O quê:** a rota `POST /brasil/eventos` (`salvar_eventos` em `middleware/brasil/inteligencia.py`) aceita crises de
  qualquer chamador com o token da API, sem checar papel. Direção possível (não decidida): exigir admin, como
  `POST /brasil/ingestao` já faz, ou um token próprio de ingestão.
- **Por quê:** quem tiver o token grava crises falsas no banco do Dash Brasil. O buraco também existe mesmo com um
  `SECRET_KEY` válido. Decisão do João (2026-12-08): corrigir numa branch separada.
- **Quem decide / o que destrava:** o João. **Bloqueia carregar qualquer dado real**; não precisa de decisão de produto
  para começar.

## 15. Gravação de crise não confere a fonte nem protege crise confirmada (feito)
- **Feito (2026-12-09):** a gravação recusa evento de outra fonte (só conta) e congela notícia confirmada ou
  descartada; a confirmada sai do mapa 7 dias depois da última visita da fonte. Detalhes no ADR 0004, atualização
  2026-12-09. Fica pendente: dar validade às notícias confirmadas antes desta mudança (UPDATE em massa, precisa de
  autorização do tech lead).
- **O quê:** o `ON CONFLICT(id)` de `_gravar` (`middleware/brasil/ingestao.py`) atualiza a crise sem conferir a
  fonte gravada. Um evento com o id de uma crise de outra fonte sobrescreve título, local, link e severidade dela;
  uma notícia ainda não verificada pode chegar a severidade 5 assim. Uma notícia já confirmada pelo admin mantém
  severidade e validade, mas título, local e link ainda são sobrescritos sem nova verificação. Achado na revisão de
  segurança do item 14 (2026-12-09). Vale para a ingestão interna e para a externa; pela externa, só com o
  `BRASIL_INGESTAO_TOKEN`.
- **Direção possível (não decidida):** atualizar só quando `crises.source = excluded.source`; e, numa notícia
  confirmada, não mexer no conteúdo ou devolvê-la para "não verificada".
- **Quem decide / o que destrava:** o João. Muda a regra de gravação da ingestão interna também.

## 16. Cadastro revela se o e-mail já tem conta (bloqueia deploy)
- **O quê:** `POST /brasil/cadastro` e `POST /brasil/cadastro/regional` respondem 409 "Já existe uma conta com este
  e-mail" (`rotas.py`), e nada limita as tentativas. Dá para testar e-mails e encher a fila do admin com Regionais
  falsos. Correção proposta (ainda não decidida): mensagem genérica e limite de tentativas por IP.
- **Bloqueio de deploy:** não publicar em produção sem este item; branch própria (decisão do João, 2026-12-15).

## 17. Senhas com SHA-256 sem sal (bloqueia deploy)
- **O quê:** `rotas._hash` guarda a senha com SHA-256 sem sal. Trocar por `generate_password_hash` do Werkzeug (já
  instalado, sem dependência nova); o hash antigo é trocado pelo novo no próximo login certo. O formato entra no
  merge (ADR 0002): combinar antes.
- **Bloqueio de deploy:** não publicar em produção sem este item; branch própria, com o desenho aprovado pelo João
  antes do código (decisão do João, 2026-12-15).

<!-- Acrescentado em 2026-12-29: achados dos testes de 23 e 29/12 que as correções deixaram para decisão. Os ids são os do relatório de testes (RESULTADOS-TESTES.md, fora do repositório). -->


## 18. Mapa principal: correções de bug esperando liberação
- **Achados:** `M1-1` (alta): No celular (e no desktop da ONG), o popup de crise abre cortado: título, severidade, selo de verificação e X ficam fora da vista, e arrastar o mapa não os traz de volta; `M1-2` (baixa): No celular, o botão 'Filtros' fica por cima do popup inteiro (esconde o selo de severidade e a 1ª letra do título) e da faixa do modo escolher da ONG; `M1-3` (media): Duas crises na mesma coordenada (Pelotas): a menos grave não abre por clique nem por toque em nenhum zoom, e nada mostra que ela existe; `M1-4` (media): No celular, rolar a gaveta de filtros com o dedo começando no controle 'Severidade mínima' muda o filtro, e com a gaveta fechada nada avisa que crises sumiram; `M1-5` (media): Modo Pixels: a notícia não verificada acende igual a uma crise oficial (princípio 3), e a legenda não explica o anel tracejado do modo Municípios; `M1-6` (media): ONG: se a distribuição falha ao abrir o mapa, 'Onde falta gente' fica 0 para sempre e o filtro mostra o mapa vazio, sem aviso e sem nova tentativa; `M1-8` (baixa): Celular: se a carga das crises falha com a gaveta aberta (ela reabre sozinha), o aviso e o 'Tentar de novo' ficam escondidos atrás da gaveta; `O1-12` (baixa): Nova campanha não avisa que a ONG já tem campanha ativa na mesma crise (o mapa avisa).
- **Por que ficou:** Os sete mexem na tela do Mapa (mapa.js, camadas.js no modo Pixels, visao.js, mapa.html e o CSS do mapa), que o PRODUCT.md deixa ‘como está nesta rodada’. São defeitos, não mudança de desenho; o M1-1 é alto: no celular, o popup das crises do Norte e do Nordeste abre cortado, sem título nem X, e arrastar não resolve (mapa.js:106 e :119). O O1-12 também: a outra metade (a linha ‘sua campanha’ no modo escolher do Mapa, static/mapa.js:239 e :315) mexe no Mapa, que o PRODUCT.md:24 deixa ‘como está nesta rodada’.
- **Já corrigido nesta rodada:** G5: aviso na etapa Plano da nova campanha, com link para a campanha ativa da ONG na mesma crise. (O1-12)
- **Correção já desenhada (verificador de 29/12):**
  - `M1-1`: frontend/brasil/static/mapa.js:126-127: no popupopen, chamar mapa.setMaxBounds(null); no popupclose, chamar mapa.setMaxBounds(camadaMun.getBounds().pad(0.35)) (o limite de mapa.js:117-119). Nos pontos em que o conteúdo do popup muda depois de aberto, chamar o update() do popup aberto (mapa._popup?.update(), Leaflet 1.9.4, que refaz o layout e o autoPan): mapa.js:248-260 (plano), :333 e :349 (avisar do erro) e :337-340 (contadores). Opcional: abrir o celular com zoom acima do minZoom.
  - `M1-2`: frontend/brasil/static/mapa.js:280: no celular, autoPanPaddingTopLeft [24, 140] (por exemplo, matchMedia('(max-width: 860px)').matches ? 140 : 70). Ou esconder o botão enquanto há popup aberto: em mapa.js:126-127, document.body.classList.toggle('popup-aberto', ...), e em brasil.css, no bloco do celular, body.popup-aberto .alternar-lateral { visibility: hidden }. Faixa: brasil.css:615, pôr .faixa-escolha abaixo do botão (top: 136px) ou dar a ela padding-left de cerca de 96px.
  - `M1-3`: frontend/brasil/static/mapa.js:206-215 (desenharMarcadores): agrupar as VISIVEIS pela mesma lat/lon (ou a poucos px no zoom atual) e afastar os marcadores do grupo em círculo. Outra saída: no click do marcador (mapa.js:213), se houver mais de uma crise no ponto, abrir um popup com a lista ('2 crises aqui'), em que cada item chama abrirCrise. No Pixels, clicarPixel (mapa.js:231-234) pode listar as crises que alcançam a célula, e não só a dominante (visao.js:122).
  - `M1-4`: frontend/brasil/static/mapa.js:170: no celular, guardar o scrollTop de .lateral-rolagem e o valor no touchstart de #f-sev. No 'change' (e não no 'input'), se a gaveta rolou, devolver e.target.value = estado.sev e não aplicar. Mais simples: no celular, trocar o range de mapa.html:26-27 por um segmentado de 1 a 5. Indicar o filtro ativo: em sincronizarControles (mapa.js:152-160), pôr no #alternar-lateral data-n = filtrosAtivos(estado) (visao.js:34) e um aria-label com o número. Em brasil.css:150: body.recolhida .alternar-lateral[data-n]:not([data-n="0"])::after { content: "Filtros · " attr(data-n) }.
  - `M1-5`: frontend/brasil/static/camadas.js:140: incluir nv: c.verificacao === 'nao_verificada' no foco. No pintar (perto de camadas.js:272), as células de foco nv ficam só com contorno (strokeRect com --acento) ou com a cor --acento, nunca com o preenchimento do tipo. frontend/brasil/templates/brasil/_legenda.html: acrescentar uma entrada 'contorno tracejado = notícia não verificada', que vale para os dois modos, e ajustar o aria-label da linha 1.
  - `M1-6`: frontend/brasil/static/mapa.js:37-42: na falha, não preencher LACUNAS: if (!r.ok) { $('m-falta').textContent = '–'; return false; } e devolver true no sucesso. mapa.js:179: if (b.dataset.falta === '1' && !(await carregarLacunas())) { toast('Não deu para carregar onde falta gente. Tente de novo.'); return; }, sem chamar mudar(). Assim o toque seguinte busca de novo e o filtro não zera o mapa.
  - `M1-8`: frontend/brasil/static/mapa.js:90-95 (falhar): no celular (matchMedia('(max-width: 860px)').matches), recolher a gaveta como o botão faz (document.body.classList.add('recolhida'), sem gravar br-lateral) e pôr o foco em #tentar. Outra saída: repetir o texto e um 'Tentar de novo' no bloco 'Crises visíveis' de mapa.html:7-15.
- **Quem decide / o que destrava:** cliente (dono do produto). Liberar correções de bug na tela do Mapa nesta rodada (sem mudar o desenho). Liberar mudança no Mapa nesta rodada.

## 19. Pedido e chegada repetidos quando a resposta se perde (chave de idempotência, D5)
- **Achados:** `R3-1` (alta): Se a rede cai na volta do Mandar parcial, a tela pede 'Tente de novo' e o segundo toque duplica o envio; `G2-3` (media): Chegada já gravada, mas a tela diz 'Tente de novo': repetir duplica a família.
- **Por que ficou:** A correção de verdade é a chave de idempotência no pedido_enviar (proposta 1.13): campo novo na API e tabela nova aditiva, que o próprio plano sem internet põe no Nível 1B, com ADR novo (D5). Mesma causa do R3-1 no registrar_chegada: só a chave de idempotência (proposta 1.13, ADR novo, D5) evita a família em dobro quando a resposta se perde.
- **Já corrigido nesta rodada:** G1: aposFalhaDoMandar(r) (pura, em regional.js, testada com o acao() de verdade): com r.talvezGravado (status 0 ou ≥ 500, vindo do acao() de cliente.js) a caixa do Mandar não reabre; a lista recarrega e a tela diz “Não deu para saber se o envio saiu. Confira a lista antes de mandar de novo.”. (R3-1) G4: aposFalhaDaChegada(r) (pura, em pessoas.js, testada com o acao() de verdade): com r.talvezGravado (status 0 ou ≥ 500, vindo do acao() de cliente.js) o Confirmar não reabre; a lista recarrega e a tela diz “Não recebemos resposta. Confira na lista se a chegada já entrou antes de tentar de novo.”. (G2-3)
- **Quem decide / o que destrava:** engenheiro do projeto (ADR), com o cliente ciente. Aprovar o ADR da chave de idempotência (D5): formato da chave, tabela nova aditiva (ADR 0002 e 0013, entra no merge) e por quanto tempo guardá-la. A mesma do R3-1 (D5), aplicada também à chegada.

## 20. Sair que invalida a sessão no servidor e prazo da sessão (D4)
- **Achado:** `P1-2` (media): Sair não invalida a sessão: um cookie copiado antes continua entrando por até 31 dias.
- **Por que ficou:** Invalidar a sessão no Sair pede estado no servidor (versão de sessão por conta ou sessão no servidor) e um prazo de sessão: é o item 1.14 da proposta (D4), com ADR novo. Hoje a sessão vive só no cookie assinado, com o prazo padrão de 31 dias.
- **Já corrigido nesta rodada:** F0: Sair que esvazia a tela no clique e manda Clear-Site-Data cache, telas com no-store, recarga no pageshow e o bloco do Sair na página sem conexão, que não promete que a saída terminou. (P1-2)
- **Quem decide / o que destrava:** engenheiro do projeto e cliente (o prazo pesa para quem usa o app em campo). Escolher entre versão de sessão por conta (tabela nova) e sessão no servidor, e o prazo (por exemplo 12 h) e se haverá ‘sair de todos os aparelhos’ (D4).

## 21. Litoral e fronteira na coleta de crises
- **Achado:** `G1-V1` (alta): A malha simplificada também recusa a localização da voluntária e da ONG e o centro do Regional no centro de cidades do litoral (e, pelo código, a coleta descarta eventos globais ali).
- **Por que ficou:** A parte “a coleta mantém os eventos nesses pontos” não tem correção segura sem malha detalhada: medido na malha da cópia, 14 cidades estrangeiras de fronteira ficam a menos de 5 km do contorno (Ciudad del Este (PY) a 1,0 km e Puerto Iguazú (AR) a 1,0 km de Foz do Iguaçu; Leticia (CO) a 0,8 km de Tabatinga; Cobija (BO) a 1,6 km de Brasiléia; Guayaramerín (BO) a 2,2 km de Guajará-Mirim; Salto del Guairá (PY) a 1,1 km de Mundo Novo; Artigas (UY) a 1,1 km de Quaraí; Río Branco (UY) a 1,2 km de Jaguarão; Santo Tomé (AR) a 2,6 km de São Borja; Bella Unión (UY) a 3,1 km de Barra do Quaraí; Paso de los Libres (AR) a 1,9 km de Uruguaiana; Rivera (UY) a 1,8 km de Sant'Ana do Livramento; Pedro Juan Caballero (PY) a 0,7 km de Ponta Porã; Chuy (UY) a 0,4 km do Chuí). Com a tolerância de 5 km na coleta (ingestao._municipio, ingestao.py:94), eventos de fonte global nelas virariam crises brasileiras falsas (FR-020); é só esse filtro que separa o evento estrangeiro (ingestao.py:202-205).
- **Já corrigido nesta rodada:** F0: municipio_em(lat, lon, tolerancia_km) e no_brasil tolerante (perfil da voluntária e da ONG, e o local da voluntária no matching); G3: abrigo, centro e /centros/municipio (com o G1-1); G7: a mensagem do perfil e o município na tela. A coleta e os sismos continuam estritos. (G1-V1)
- **Quem decide / o que destrava:** engenheiro do projeto. Para a coleta: malha detalhada só no servidor para a busca de ponto (a correção principal do catálogo, com o peso e a fonte da malha) ou tolerância com lista de exclusão das cidades de fronteira (e quem mantém a lista).

## 22. Convite de ONG fora do raio da voluntária
- **Achado:** `V1-4` (media): Etapa 3 promete convites só dentro do raio, mas a ONG convida de fora.
- **Por que ficou:** Quem pode convidar a voluntária é decisão de produto: só dentro do raio dela, ou também de fora, com aviso à ONG. Também é o triplo do raio no matching das crises graves (assistentes.py:148). Nenhum ADR nem item do BACKLOG decide isso.
- **Já corrigido nesta rodada:** G7: a ajuda da etapa 3 (perfil.html:109) deixa de prometer 'só dentro desse raio' e diz o que acontece hoje: “Usamos esse raio para sugerir crises perto de você e para os convites automáticos. Em crises graves o alcance pode ser maior, e ONGs podem convidar você de mais longe.”. (V1-4)
- **Quem decide / o que destrava:** cliente (dono do produto). Se a busca e o convite da ONG (campanhas.py:308-326 e :134-160, raio_km 5000 em ong_campanha.html:215 e ong_nova.html:199) respeitam o raio da voluntária: pular quem está fora ou marcar 'fora do raio dela' para a ONG ver. E se o matching mantém o x3 em severidade 5.

## 23. Mensagem para quem sai de uma campanha
- **Achado:** `O1-6` (media): 'Remover' tira na hora, sem confirmação, até quem já confirmou, e a voluntária não é avisada.
- **Por que ficou:** Avisar por mensagem quem sai de uma campanha é mensagem nova para a pessoa (texto, canal e para quem): decisão de produto. Vale para a voluntária removida pela ONG e para quem estava só convidado quando a campanha encerra (O1-2, que foi corrigido sem mensagem nova).
- **Já corrigido nesta rodada:** G5: o Remover passa a pedir confirmação com comConfirmacao, com texto diferente para confirmada e para convidada. (O1-6)
- **Quem decide / o que destrava:** cliente (dono do produto). Quem recebe mensagem quando sai de uma campanha (removida pela ONG; convidada quando a campanha encerra), por qual canal (Telegram ou fila do admin) e com que texto.

## 24. Lembrar a etapa 'Onde ajudar' pulada no Começar
- **Achado:** `V1-11` (baixa): Fim do Começar mostra 'Comece por aqui.' com 5 de 5, e quem pulou a inscrição volta a 4 de 5.
- **Por que ficou:** Lembrar que a voluntária pulou a etapa 4 (“Onde ajudar”) depois de recarregar pede guardar a escolha: no servidor é coluna nova (ADR 0002 e 0013); no aparelho é dado de uso da conta, que o ADR 0017 não deixa guardar (o localStorage só tem preferências, br-tema e br-lateral). Contar a etapa como feita sem guardar nada (regra inventada no v1b) faria o Começar deixar de puxar a inscrição, que é o objetivo da etapa.
- **Já corrigido nesta rodada:** G7: o título com o getter e tituloComecar (“Tudo pronto, Maria.” só com 5 de 5), e o resumo da etapa 4 do V1-5 (“Nenhuma inscrição ainda · N crises no seu raio”). (V1-11)
- **Quem decide / o que destrava:** cliente (dono do produto), com o engenheiro do projeto (coluna nova). Guardar no servidor que a etapa foi pulada (coluna nova) ou não lembrar (a etapa volta como pendente a cada visita, como hoje).

## 25. Compressão das respostas grandes (D11)
- **Achado:** `R2-2` (media): Um abrigo distante faz o mapa do Regional baixar 1,26 MB e travar o celular (vizinhos sem teto, sem compressão).
- **Por que ficou:** Falta a compressão das respostas grandes que o catálogo também pede (flask-compress ou gzip à mão no encaminhador). É a decisão D11 da proposta sem internet: não se sabe se o deploy em uso comprime no Traefik, e uma dependência nova é decisão do engenheiro.
- **Já corrigido nesta rodada:** G1: vizinhos e UFs por grupos de pontos próximos (cobertura.py:319-343, com o R4-5), que é o que tira o 1,26 MB do caso do abrigo distante. (R2-2)
- **Quem decide / o que destrava:** engenheiro do projeto. Se a compressão fica no proxy (Traefik) ou no Flask; no Flask, se entra a dependência flask-compress ou gzip à mão, e em que rotas (encaminhador /brasil/acao/, malha.js).

## 26. Posse do abrigo de proteção depois da revogação (ADR 0011)
- **Achado:** `X2-3` (baixa): A posse antiga do regional2 volta depois de remarcar 'Sensível': aprovar o segundo Regional tira a Casa do primeiro, e a lista do admin diz que os dois veem.
- **Por que ficou:** A correção mostra ao admin quem de fato vê cada abrigo de proteção (o dono de abrigo_regional volta a valer quando ele está entre os candidatos, cobertura.py:132-134) e pede registrar na ADR 0011 que a posse sobrevive à revogação, à remarcação de 'Sensível' e à saída da cobertura (aprovacoes.py:95-105 não limpa abrigo_regional). Se a posse deve sobreviver ou cair é regra da ADR.
- **Correção já desenhada (verificador de 29/12):**
  - `X2-3`: middleware/brasil/cobertura.py:259-264 (sensiveis_para_aprovar): em cada par aprovado, devolver `ve` (rid in visao(conn, {**dict(a), 'sensivel': 1, 'lat': None, 'lon': None}, por_municipio, aprovadas)['regionais']), e, no abrigo, `assumido_por` (o nome do dono válido, só para o admin). frontend/brasil/templates/brasil/admin.html:192-196: na linha aprovada que não vê, mostrar 'Aprovado; não vê agora: <outro> assumiu o abrigo'. Em :164, quando o abrigo tem dono e quem vai ser aprovado é ele, o aviso diz '<X> já tinha assumido este abrigo: ao aprovar, só <X> o vê e <outros> deixam de vê-lo.'. Em :12, trocar 'Quem vê' por 'Quem tem aprovação para cada abrigo de proteção'. Registrar na ADR 0011 que a posse sobrevive a revogação, remarcação e saída da cobertura.
- **Quem decide / o que destrava:** engenheiro do projeto (ADR 0011). Na ADR 0011: a posse do abrigo (abrigo_regional) cai junto com a aprovação, ou sobrevive e a lista do admin passa a dizer quem vê de fato e quem perde a vista ao aprovar outro Regional.
