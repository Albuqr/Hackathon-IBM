# ADR 0018: ONG acima dos seus abrigos

Status: aceita · 2026-12-16

## Context
Uma ONG pode manter vários abrigos, e hoje cada abrigo só existe para o gestor dele. O cliente quer a ONG um nível acima: ela cria abrigos e diz quem gere cada um, traz abrigos que já existem, vê quantas pessoas há em cada um e pede um item para todos de uma vez. Ela não pode chegar aos nomes de quem está abrigado. João aprovou o desenho em 16 de dezembro de 2026, com as respostas Q39 a Q46; os documentos do cliente ficam fora do Git, então as decisões estão repetidas aqui.

Três fatos do código pesam. A verificação de um abrigo libera ao gestor a busca em todos os abrigos (ADR 0009): trocar o gestor de um abrigo verificado daria essa busca a alguém que nenhum Regional conferiu. O cadastro não confirma o e-mail, então qualquer um pode se cadastrar com o e-mail de outra pessoa. E o `brasil.db` só recebe tabela nova, não coluna nova em tabela existente (ADR 0013).

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Quatro tabelas novas; abrigo sem gestor tem `gestor_id` igual à conta da ONG | aditiva; nenhuma regra de estoque, pedido ou visão muda; "sem gestor" é calculado e sobrevive ao merge | `gestor_id` passa a ter um segundo sentido, e quem lê precisa saber | atende (escolhida) |
| Criar o abrigo só quando o gestor aceita o convite | `gestor_id` é sempre um gestor | "sem gestor" existiria de qualquer forma quando um gestor sai | pior |
| `gestor_id` vazio enquanto não há gestor | diz o que é | a coluna é obrigatória: muda tabela existente | pior |
| ONG com o papel de gestor nos abrigos dela | nada novo | a ONG veria nomes, nomes das mães e CPF | recusada |

## Decision
**Dados**
- `ong_abrigos (abrigo_id, ong_id, desde)`: o vínculo de hoje. A chave é o abrigo, então ele fica em no máximo uma ONG; sair apaga a linha. Centro de distribuição nunca entra.
- `ong_convites (id, ong_id, tipo, email, abrigo_id, codigo_hash, estado, criado_em, expira_em, respondido_por, respondido_em)`. No cancelado, `respondido_por` é quem cancelou.
- `ong_abrigos_log (id, ong_id, abrigo_id, acao, por, em)`: `criou`, `entrou`, `saiu`, `gestor_entrou`, `gestor_saiu`. Só se acrescenta. `por` é a conta que fez a mudança acontecer: na troca de gestor, quem aceitou assina a saída do antigo e a própria entrada. A última linha `criou` ou `entrou` também diz se a ONG criou o abrigo ou quem o trouxe, e duas regras abaixo dependem disso.
- `ong_pedidos (id, ong_id, abrigo_id, item_id, status, quantidade, em)`: o que a ONG pediu, para o gestor ver quem mexeu no item.
- As quatro entram no merge (ADR 0002) depois de `abrigos` e `itens`. "Sem gestor" é `gestor_id = ong_id`, e os dois ids passam pelo mesmo mapa.
- As rotas do gestor exigem o papel antes do dono, então a conta da ONG continua com 403 em pessoas, busca, estoque e pedidos, mesmo sendo a dona da linha.

**As respostas de João (2026-12-16)**
| | Decidido | Recusado |
|---|---|---|
| Q39, de onde vem a conta de ONG | nesta fatia, só o perfil de teste; o cadastro vem em branch própria, pendente até o admin confirmar | fazer o cadastro já aqui; cadastro aberto sem confirmação, porque a ONG já vê nome e e-mail de voluntários |
| Q40, a verificação na troca de gestor | cai quando o novo gestor aceita (não quando o antigo sai), e o Regional verifica de novo; abrigo sem gestor não se verifica (409) | continuar verificado |
| Q41, trocar o gestor sem o aceite dele | sim nos abrigos que a ONG criou; nos que um gestor trouxe, só depois que o gestor sair | nunca, porque a ONG precisa afastar alguém da própria equipe; sempre, porque ela tomaria o abrigo de quem só aceitou participar |
| Q42, abrigo sensível da ONG | nome, município e contagens, sem endereço nem ponto (vale para todos os abrigos dela) | ver tudo; ver só que existe |
| Q43, editar e ver estoque | não edita; vê a situação do item que está pedindo e os pedidos que fez | editar o cadastro; ver o estoque inteiro |
| Q44, contagens pequenas | de 1 a 4 aparece "menos de 5", também no total | número exato |
| Q45, o abrigo já pede N e a ONG pede Q | fica o maior | somar, que dobraria num clique repetido; trocar por Q, que diminuiria o pedido do gestor |
| Q46, deixar a gestão com pessoas no abrigo | na hora, com aviso; a ONG vê "sem gestor" primeiro | só quando o substituto aceitar, porque quem quer sair para de usar de qualquer jeito |

**Convites**
- Não há envio de e-mail: quem tem conta de gestor vê o convite em "Meu abrigo", e a ONG manda o código por conta própria.
- O convite para gerir um abrigo pede o mesmo e-mail **e** um código de 10 caracteres, sem os que se confundem (0, O, 1, I, L). O código aparece uma vez, vai no corpo e nunca na URL, e o banco guarda só o SHA-256. São 31^10 combinações em 7 dias, então não há limite de tentativas. O convite para trazer abrigos não tem código: quem não gere um abrigo não tem o que entregar.
- Vale 7 dias. "Expirado" é calculado na leitura. Um pendente por abrigo: a regra fica no código, com a transação aberta antes da leitura, porque um índice único se perderia no merge.
- Dois aceites ao mesmo tempo: vale o primeiro.

**Sair**
- A ONG tira o abrigo dela, ou o gestor que o trouxe. Gestor, estoque, pedidos, verificação e pessoas ficam; os convites pendentes do abrigo são cancelados. Sem gestor, o abrigo não sai (409), porque não sobraria responsável.
- A ONG só desativa abrigo sem gestor. Reativar é do gestor que vier.

**Pedir para vários abrigos**
- Um item por vez, até 100 abrigos, tudo ou nada. A tela manda o que a pessoa viu em cada abrigo; se algo mudou, 409 e nada é gravado.
  | Item no abrigo | Depois de pedir Q |
  |---|---|
  | fora da lista ou OK, com ou sem quantidade | Precisa Q (ou Urgente Q); a contagem do OK se perde, como quando o gestor marca |
  | Urgente ou Precisa N, ou sem quantidade | o maior entre N e Q; a prioridade só sobe |
  | Sobrando | 409: quem decide é o gestor |
- O que nasce é um pedido comum, pela conta única da ADR 0012, que desconta o que já está a caminho. Abrigo inativo ou sem gestor fica de fora, porque ninguém confirmaria a chegada.

**O que cada mensagem revela**
- À ONG que convida: "Convite criado", sempre igual. O e-mail não é procurado em `users`, então nem a resposta nem o tempo dizem se a conta existe. Uma resposta, aceite ou recusa, revela que existe.
- Ao convidado sem o código: o nome da ONG e o prazo. Nome e município do abrigo só com o código certo.
- Abrigo ou convite de outra ONG, ou convite de outro e-mail: o mesmo 404 do que não existe. O convite que terminou já não tem e-mail, então responde 409 a qualquer gestor, o que só revela que aquele número existiu.

## Consequences
Positivo: a ONG acompanha e pede sem chegar a nomes, e nenhuma tabela existente muda.

**LGPD.**
- Necessidade especial é dado de saúde, e "1 gestante" num abrigo de 4 pessoas identifica. Por isso a contagem pequena não sai, e o total é feito das parcelas já escondidas ("pelo menos N"), para não entregá-las por diferença. Presentes e capacidade são exatos.
- O e-mail do convite é de quem talvez nem tenha conta: é apagado ao aceitar, recusar ou cancelar, e o do expirado, na próxima gravação da ONG. Se ela não gravar mais nada, ele fica.
- **A ONG pode convidar a si mesma.** Com outro e-mail, ela vira gestora e vê os nomes daquele abrigo, porque a separação é por conta, não por pessoa. A queda da verificação fecha a busca nos outros abrigos até um Regional conferir, e o registro mostra quem entrou. Isso não impede: o item 19 do `middleware/brasil/BACKLOG.md` bloqueia a publicação com dados reais.

Negativo: sem gestor, ninguém registra chegada, saída nem recebimento. O gestor trocado não recebe aviso. Uma ONG falsa não vê nomes, mas pode abrir pedidos nos abrigos que aceitarem entrar; o gestor pode sair sozinho.

**Muda o que já foi entregue:** verificar um abrigo sem gestor responde 409 ao Regional, o que só atinge abrigo de ONG.

**Reverter o código:** nada se perde, e as quatro tabelas ficam sem uso. Os abrigos sem gestor ficam sem quem os abra, e o Regional volta a poder verificá-los, sem efeito: ninguém busca a partir deles, e a verificação cai no próximo aceite. Os outros seguem com o gestor que têm.

## Sources
- `docs-cliente/desenho ong-abrigos.md` e `docs-cliente/sprint regional-lote-1.md`, Contrato F (fora do Git); respostas de João de 2026-12-16 (Q39 a Q46), repetidas aqui.
