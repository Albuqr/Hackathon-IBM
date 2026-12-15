# Backlog: cobertura-aprovacao

**Merge não pula linha sem mapa**
Uma aprovação cujo Regional ou abrigo não foi mapeado no merge fica com o id antigo, como nas outras tabelas (`middleware/brasil/merge_brasil.py`); pular a linha valeria para todas as tabelas, não só para esta.

**Toda tabela com origem no ORDEM**
Falta um teste que confira que toda tabela de `db.ESQUEMA` com a coluna `origem` está no `ORDEM` do merge.

**Índices das aprovações**
`abrigo_aprovacoes` não tem índice por `abrigo_id`, e o registro não tem por (regional_id, abrigo_id); as buscas varrem a tabela. Pequeno hoje; é mudança de esquema aditiva, precisa do OK do João.

**Regional que deixa de ser confirmado**
Não há rota que desconfirme um Regional; quando houver, ela deve revogar as aprovações dele.

**Admin aprova enquanto o abrigo muda de município**
O admin aprova o par com o município do abrigo no momento do clique; se o gestor mudou o abrigo de município entre a lista e o clique, a aprovação vale para o município novo (só se o Regional o cobre). Mandar o município junto e responder 409 se mudou.

**Classe do toque duplo**
`comConfirmacao` em `frontend/brasil/static/cliente.js` usa a classe `regional-confirmar`, que agora também serve ao admin; trocar por um nome neutro.

**Corpo de etapa repetido no admin**
As etapas de notícias, Regionais e abrigos de proteção em `admin.html` repetem o mesmo corpo (lista, continuar, decidir depois); um ajudante comum evitaria que divirjam.

**Uma consulta por abrigo na lista do admin**
`sensiveis_para_aprovar` lê as necessidades de cada abrigo sensível com uma consulta própria; com muitos abrigos, uma consulta só.

**Mudança de endereço de sensível ainda pendente**
O registro "endereço alterado" é por Regional aprovado; um abrigo sensível ainda sem aprovação não registra a mudança (o admin vê o abrigo como pendente de qualquer jeito).

**Botão de confirmar desabilitado durante o envio**
Em `comConfirmacao` (`frontend/brasil/static/cliente.js`), "Aprovando…" troca o texto de um botão desabilitado: o leitor de tela não ouve a mudança, e desabilitar o botão focado pode derrubar o foco no Firefox e no Safari. Usar `aria-disabled` ou uma região `role=status` na caixa.

**Continuar desabilitado sem motivo**
O "Continuar" das etapas do admin (notícias, Regionais, abrigos de proteção) fica desabilitado sem dizer por quê; uma linha "Decida os itens acima para continuar" resolveria nas três.

**Rotas de revogar e conferir repetidas**
`revogar_sensivel` e `conferir_sensivel` em `middleware/brasil/cobertura.py` têm o mesmo corpo (trava, 404 quando a função devolve falso, commit, lista nova); um ajudante pequeno se aparecer uma quarta rota.
