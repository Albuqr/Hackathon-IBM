# Backlog: mandar-confirmacao

Achados adiados desta branch.

**Telas que usam a caixa de confirmação sem teste automático**
`comConfirmacao` (`frontend/brasil/static/cliente.js`) tem teste próprio em `cliente.test.mjs`, mas o E2E não abre o Mandar, o Escalar, o Verificar nem as confirmações do admin: nessas telas, o fluxo só foi visto nas sessões de navegador. Um passo no E2E com a semente cobriria a trava do formulário do Mandar.

**Quantidade com mais de duas casas decimais**
A confirmação do Mandar mostra a quantidade com até 2 casas (`comUnidade`, `frontend/brasil/static/cliente.js`), mas o campo aceita qualquer decimal e a tela manda o número digitado: 0,004 aparece como "Mandar 0 litros". Falta decidir quantas casas a quantidade aceita e aplicar a mesma regra no campo e na API.

**Envio aceito com resposta ilegível deixa a caixa presa**
Se a API aceita a ação mas a resposta chega cortada ou sem JSON, `acao` (`frontend/brasil/static/cliente.js`) devolve `ok` com `dados: null`, a tela falha ao montar o aviso e a caixa fica em "Mandando…" até recarregar a página. Destravar sem avisar convidaria a mandar de novo algo que já foi aceito; falta uma mensagem que peça para recarregar e conferir.

**Erro do envio some ao destravar o formulário**
Quando o Mandar volta com erro (ex.: "A quantidade passa do que falta."), a mensagem aparece na caixa com os campos travados. Para corrigir, a pessoa toca em "Cancelar", e a mensagem some junto com a caixa. É raro, porque a tela valida antes de abrir a caixa e o pedido que mudou volta como 409, que recarrega a lista. Mostrar o erro no formulário destravado, com o foco no campo, resolveria.

**Foco e anúncio durante o envio**
Durante o "Mandando…", os dois botões da caixa ficam desligados e o foco cai no corpo da página; o leitor de tela não anuncia o andamento. Vale também para Verificar, Escalar e o admin (`comConfirmacao`, `frontend/brasil/static/cliente.js`), e os outros botões do app que se desligam ao enviar fazem igual. `aria-disabled` no lugar de `disabled` e o andamento num `role="status"` resolveriam em todos.

**Ganchos da caixa de confirmação usados de dois jeitos**
Em `frontend/brasil/static/regional.js` (Escalar) e `frontend/brasil/templates/brasil/admin.html`, quem chama `comConfirmacao` ainda limpa o aviso antigo com um `click` a mais no botão, quando a opção `aoAbrir` já existe para isso. No Mandar, `aoAbrir` guarda o envio que `aviso` e `fazer` leem; como os campos ficam travados, uma função que lê os campos na hora daria o mesmo valor sem guardar nada.
