# Backlog: regional-pedidos-telas

Achados adiados desta branch.

**Pedidos do abrigo filtrados na API**
A página do abrigo pede `/abrigos/{id}/pedidos` com toda a história (recebidos e fechados) e filtra `a_caminho` no frontend (`_a_caminho` em `frontend/brasil/__init__.py`). Um parâmetro de estado na rota, filtrando em `SQL_LISTA`, deixa a decisão na API e a resposta pequena.

**Chamadas da página do abrigo em sequência**
`abrigo_estoque` faz quatro chamadas à API uma depois da outra antes de desenhar; estoque, grupos e pedidos não dependem entre si e podem correr juntos.

**Pedidos do Regional filtrados em Python**
`GET /regional/pedidos` lê todos os pedidos ativos e filtra pelos abrigos da visão em Python; filtrar com os ids na consulta. Já era assim antes desta branch.

**Mensagem de validação em inglês**
`mensagemDeErro` (`frontend/brasil/static/cliente.js`) mostra o texto do pydantic quando a API recusa um campo pelo tamanho ("String should have at most 200 characters"). A tela do Regional não deixa mandar um nome maior, então só aparece com o corpo alterado; traduzir os erros de validação comuns num lugar só.

**Toast estreito no celular**
A 390 px o `.toast` (`frontend/brasil/static/brasil.css`) fica com cerca de 195 px e cobre a linha de baixo com textos longos; vale para todas as telas, não só os pedidos.

**Rotas de pedidos repetem a conexão**
As rotas de `middleware/brasil/pedidos.py` repetem o bloco `conectar`/`try`/`finally close`, como o resto do repositório (`cobertura.py`); uma dependência do FastAPI que abre e fecha a conexão resolveria em todas.

**Ordenação por nome repetida no estoque**
`frontend/brasil/static/estoque.js` ordena a lista com `localeCompare(..., "pt-BR")` à mão; usar `porNome` de `cliente.js`, que guarda a regra num lugar só. A linha é de antes desta branch.

**Ações e recargas que se cruzam na tela**
Em `frontend/brasil/static/regional.js`, duas recargas seguidas podem chegar fora de ordem (não há o descarte de resposta velha que a busca usa). Em `regional.js` e `frontend/brasil/static/estoque.js`, um redesenho no meio de um Mandar ou de um Chegou em andamento solta o formulário: o erro que chegar depois se perde, e no estoque o botão volta ativo e um segundo toque mostra "já recebido em outra tela". Só acontece com duas ações ao mesmo tempo na mesma tela.

**Bordas de foco e de erro nos pedidos do Regional**
Em `frontend/brasil/static/regional.js`: o erro do Mandar e do Escalar só leva o foco, sem rolar até a mensagem (na sessão de navegador ficou dentro da área visível em todos os casos medidos); sem foco de reserva quando a linha do pedido sumiu depois da recarga; uma falha do `painel_regional` na recarga deixa a sobra velha sem avisar; no 409 com a recarga falhando, fica o erro da recarga e some o texto do 409.

**Mandar aberto junto com a confirmação do Escalar**
Em `frontend/brasil/static/regional.js`, abrir o formulário Mandar com a confirmação do Escalar aberta deixa as duas visíveis (lido no código, não visto no navegador); abrir uma deveria fechar a outra.

**Dicas do formulário Mandar sem anúncio e sem marca visual**
Em `frontend/brasil/static/regional.js`, a dica do Mandar ("O máximo é …", "Informe a quantidade.") não é região viva: o leitor de tela só a lê quando o foco volta ao campo. Os campos inválidos não têm borda nem cor de erro (`frontend/brasil/static/brasil.css` não estiliza `aria-invalid` em nenhum formulário do app); o texto da dica carrega o erro. Uma regra comum para `[aria-invalid]` e `aria-live` na dica resolveriam nas telas todas.

**Frase do 409 do Mandar sem ponto e genérica**
`avisoMudou` (`frontend/brasil/static/pedidos.js`) junta a frase da API sem ponto final, e o 409 "O abrigo de origem não tem essa sobra" aparece como "o pedido mudou", quando o que mudou foi a sobra da origem; mapear as frases da API para frases completas.

**Recarga do painel não traz abrigo novo na visão**
Depois de mandar ou escalar, `recarregar` (`frontend/brasil/static/regional.js`) troca só os cartões que já estavam na página e tira os que saíram da visão; um abrigo que entrou na visão nesse meio-tempo só aparece ao recarregar a página, e a contagem "Abrigos (N)" do título (desenhada pelo servidor) não muda.
