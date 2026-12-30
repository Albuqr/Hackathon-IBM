# ADR 0021: necessidades do Regional e origens sugeridas

Status: aceita · 2026-12-30 · substitui, na ADR 0012, a escolha da origem sem ajuda e o envio de um por vez

## Context
O Regional via os pedidos por abrigo e procurava sozinho quem tinha sobra. Com muitos abrigos, a falta mais grave ficava escondida, e juntar duas origens pedia dois envios separados. João aprovou o desenho em 28 de dezembro de 2026.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Sugerir ao abrir a lista, sem reservar | simples, sempre com o estoque de agora | duas faltas podem receber a mesma sugestão até uma ser mandada | atende (escolhida) |
| Repartir o estoque entre todas as faltas | nenhuma sugestão repetida | a sugestão muda por causa de outro pedido, e fica difícil de explicar | pior |
| Mandar sozinho, sem o Regional | mais rápido | tira a decisão de quem responde por ela | não atende |

## Decision
- **Lista** em `GET /regional/necessidades`: os pedidos abertos e escalados do que o Regional vê. A ordem é status, depois o que não saiu da origem, depois mais pessoas afetadas, depois a espera mais longa.
- **Falta sem pedido** (João, 30 de dezembro de 2026): à parte, os lugares ativos com item Urgente ou Precisa que ninguém pediu. Vão o item e o status, sem quantidade, e o Regional não manda por ali: quem pede é o gestor.
- **Pessoas afetadas:** as presentes no abrigo; no item por pessoa (colchão, cobertor), só as que estão sem ele.
- **Origens:** só lugares que o Regional vê, menos o destino. O centro ativo cede tudo; o abrigo, só o que passa da própria reserva (ADR 0019), sem o que já aguarda saída (ADR 0020). Abrigo sem contagem há mais de 2 dias não é sugerido.
- **Quantas:** a mais perto que cobre tudo sozinha. Se nenhuma cobre, até três, da mais perto para a mais longe, em linha reta. O resto aparece em aberto, para doador ou para escalar.
- **Quem não confirmou:** a origem que deixou o prazo vencer, ou avisou "Não vai sair", fica 24 horas fora da sugestão daquele item. A falta sobe dentro do seu status, com o nome da origem que não mandou.
- **Vários envios de uma vez:** `POST /regional/pedidos/{id}/enviar` recebe `envios`, de 1 a 10, e grava todos ou nenhum. Se o estoque ou o pedido mudou, responde 409.
- **Sem contagem:** os abrigos ativos com contagem vencida, e todos os que ainda não têm gestor. Só nesses casos o Regional conta, e a contagem fica no nome dele. Abrigo inativo não entra.
- **Pedir pelo abrigo:** o Regional pede onde não há gestor, ou o item que um Regional contou por último. Quando o gestor conta de novo ou marca "Não usamos", isso volta a ser só dele.
- **Página do abrigo** em `GET /regional/abrigos/{id}`, só leitura: o status de cada item, o que foi pedido, a contagem e quanto cobre. Na água, onde o consumo muda com a saúde das pessoas, vão só dias inteiros, até "mais de 7 dias", e o estoque não vai. Nos outros itens vão o número exato e o estoque.
- **Mapa e relatório.** No mapa, a cor e a letra do abrigo são do pior item dele, e a linha de um envio só aparece quando o Regional vê as duas pontas. No relatório e no CSV vai o pior item de cada grupo, com a mesma regra de escrita da página do abrigo. A linha da região é o pior item e quantos abrigos ativos têm item Urgente: uma média esconderia o abrigo sem água.

## Consequences
- O corpo de `enviar` mudou: antes era um envio, agora é uma lista. A tela e a API sobem juntas.
- A lista mostra o total de pessoas de cada abrigo, nunca quantas têm problema de saúde ou são gestantes. O consumo por dia e a sugestão de pedido também ficam de fora, porque com eles e o total dá para calcular esse número. Ao pedir pelo abrigo, o Regional digita a quantidade.
- A quantidade que o gestor pede e a sobra que o abrigo cede continuam visíveis, porque sem elas não há envio. Num abrigo pequeno, elas ainda dão uma pista desse número.
- O nome da origem que não mandou só aparece se o Regional a vê; senão, "Outro abrigo da região".
- **Velocidade**, na base fictícia da ADR 0016 (5 mil abrigos, 100 mil pessoas, 100 mil pedidos): 1,3 s para um Regional com 959 lugares e 3.830 faltas. Mais da metade é a visão, que o painel já calcula hoje. No extremo de um só Regional com os 5 mil abrigos e 20 mil faltas, 6 s.
- A distância é em linha reta: uma estrada fechada não aparece aqui.

## Sources
- Desenho do redesenho do estoque, aprovado por João em 2026-12-28 (fora do Git).
