# Backlog: regional-pedidos

**Lista do Regional lê todos os pedidos abertos**
`GET /brasil/regional/pedidos` busca os pedidos abertos, escalados e a caminho de todos os abrigos e filtra no Python os que o Regional vê (`middleware/brasil/pedidos.py`, `pedidos_do_regional`). Com muitos abrigos, filtrar no SQL (`WHERE p.abrigo_id IN (...)`).

**Regra do abrigo sensível repetida**
Como um abrigo sensível aparece ao gestor de outro abrigo é decidido em `abrigados.py` (filtro `a.sensivel = 0` no SQL da busca) e em `pedidos._fonte_para_gestor` (rótulo "Outro abrigo da região"). Um ajudante em `abrigos.py` evitaria que o próximo leitor entre abrigos decida de novo.

**Listas de status escritas dentro do SQL**
Os status (`'urgente','precisa'`, `'aberto','escalado'`) aparecem como texto dentro do SQL em `cobertura.py` e `pedidos.py`, além das constantes `PRECISA` e `ABERTOS`. Mudar um status pede mexer nos dois.

**Gestor da origem não fica sabendo do envio**
Quando o Regional manda a sobra de um abrigo, o Sobrando dele cai (ou vira OK sem quantidade) sem aviso ao gestor desse abrigo. A regra do Q2 aprova o movimento; mostrar isso na tela fica para `regional-pedidos-telas`.

**Fonte em duas formas**
O Regional recebe a fonte em colunas (`fonte_tipo`, `fonte_abrigo_id`, `fonte_nome`) e o gestor do destino recebe só o texto `fonte`. Se a tela do gestor precisar do tipo (ícone, por exemplo), decidir na `regional-pedidos-telas` se entra um campo de tipo ao lado do texto.
