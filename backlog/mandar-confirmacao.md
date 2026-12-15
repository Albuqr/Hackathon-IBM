# Backlog: mandar-confirmacao

Achados adiados desta branch.

**Caixa de confirmação sem teste direto**
`comConfirmacao` (`frontend/brasil/static/cliente.js`) não tem teste próprio (`cliente.test.mjs` só testa `comUnidade`) e o E2E não abre o Mandar; o fluxo da confirmação só foi visto nas sessões de navegador. Um teste com DOM leve (ou um passo no E2E com a semente) cobriria Verificar, Escalar, Mandar e o admin.
