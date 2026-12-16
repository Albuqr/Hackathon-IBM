# Backlog: indices-db

O que a medição da ADR 0016 mostrou lento e um índice não resolve. Tempos na base fictícia de 5 mil abrigos e 100 mil pedidos.

**Filtro opcional que impede o índice na lista de pedidos**
`SQL_LISTA` (`middleware/brasil/pedidos.py`) usa `(:abrigo IS NULL OR p.abrigo_id = :abrigo)`, e o SQLite não usa índice nessa forma: ler os pedidos de um abrigo leva 5,3 ms, e um pedido só, depois de cada envio, 4,0 ms. Com só o filtro necessário, 0,2 e 0,1 ms. A do Regional leva 34 ms: junta todos os pedidos ativos e filtra em Python.

**Uma consulta por abrigo na visão**
`lugares_visiveis` (`middleware/brasil/cobertura.py`) procura o dono de cada abrigo separadamente: 5 mil consultas, cerca de 32 ms, em cada painel, lista de pedidos, mapa e relatório.

**Índice das campanhas da ONG**
`campaigns (org_id)` levaria o painel da ONG de 15 para 0,2 ms, mas muda a ordem das linhas, e habilidades empatadas poderiam trocar de lugar na resposta. Pôr um `ORDER BY` antes.
