# Backlog: regional-tempo-real

**O servidor avisa o painel quando algo muda**
Hoje o painel recarrega a cada 60 s (ADR 0015). O pedido do cliente é a tela mudar na hora. Retomar depois do teste com o cliente, com desenho antes do código:
- O aviso passa pelo encaminhador do Flask, com a mesma identidade e as mesmas regras de visão das rotas. Server-sent events é o caminho provável.
- O aviso só diz que algo mudou e onde; os dados vêm pelas rotas normais, para nada sair fora do que elas conferem.
- Dizer como reconecta, e o que acontece quando a conexão cai: a recarga de 60 s e o botão "Atualizar" continuam.
- Medir quantas conexões abertas o servidor aguenta.
