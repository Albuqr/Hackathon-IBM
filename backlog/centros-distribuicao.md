# Backlog: centros-distribuicao

Achados adiados desta branch.

**Relatórios e totais da Área sem capacidade nem pessoas de centro**
Capacidade e pessoas de centro nunca entram em soma nenhuma (ADR 0013). A `regional-relatorios` mostra o centro sem essas duas colunas e fora do total, e os totais da Área (fatia 3) somam só abrigos. A lista de "não verificados" da Área e o mapa público também precisam deixar os centros de fora. Usar as funções com "abrigo" no nome, em `middleware/brasil/abrigos.py`, que já os excluem.

**Índice para o que saiu**
`GET /brasil/abrigos/{id}/saidas` procura em `pedidos` por `fonte_abrigo_id`, sem índice. Medir e propor na `indices-db`.

**Gravar vários itens numa transação só**
`pedidos.gravar` (`middleware/brasil/pedidos.py`) abre a própria transação, então duas gravações seguidas não cabem numa só. O "pedir para todos os abrigos" da `ong-abrigos` precisa gravar tudo ou nada: separar a gravação da abertura da transação, lá.

**Criar abrigo fora da rota**
A criação do abrigo mora dentro da rota (`middleware/brasil/abrigos.py`), e a busca de município pelo ponto existe uma vez para o gestor e outra para quem gere centros (`middleware/brasil/centros.py`). A ONG vai precisar das duas: extrair a criação para uma função, como `centros.criar`, e unir as buscas. Unir muda um teste já entregue (`test_outros_perfis_recebem_403_nas_rotas_de_abrigo`, em `middleware/brasil/tests/test_abrigos.py`).

**Regra da chegada pedida pelo nome de quem chama**
`_receber_no_destino` (`middleware/brasil/pedidos.py`) recebe `centro: bool`; o cancelamento de envio vai precisar da mesma regra para a origem. Passar o status com que a quantidade entra, quando a `regional-cancelar-envio` chegar.

**Centro "mais próximo" que troca de Regional ao ser editado**
Num município que ninguém cobre, o centro aparece para o Regional mais próximo. Se ele muda o ponto dentro do mesmo município, outro Regional pode passar a ser o mais próximo: a edição salva, e a resposta é 404 "Centro não encontrado" (`middleware/brasil/centros.py`, `editar_centro`). Raro, e nada se perde. Decidir se quem editou fica com o centro, como na mudança de município, ou se a tela só avisa que ele mudou de mãos.

**Sobra cortada na lista "De onde vem"**
A 390 px, um nome comprido corta o fim da opção, que é justamente a sobra ("Centro: Centro de Distribuição … (sobram 50 peças)"); com abrigos de nome comprido acontece igual. Pôr a quantidade na frente ("50 peças · Centro: …") resolve nos dois (`frontend/brasil/static/regional.js`, `formMandar`).
