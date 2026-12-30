# 0028 — O admin monitora, pausa e acrescenta fontes de dados
status: accepted · date: 2026-12-30

## Context
A lista de fontes morava só no código, e uma fonte nova pedia um PR. A Rotina mostrava uma tabela com o erro técnico em inglês. João pediu uma tela para monitorar, adicionar e remover fontes.

## Decision
- A seção "Fontes de dados" tem duas abas. **Monitorar:** situação, última coleta, crises no mapa e "Testar agora", que não grava nada. **Gerenciar:** pausar, reativar, acrescentar e remover.
- As 15 fontes do sistema só pausam. As acrescentadas são **RSS** (as regras de `noticias.py`; só links do próprio site) ou **GeoJSON** (cada ponto no Brasil, com título, vira uma crise do tipo escolhido). Outros formatos continuam pedindo código.
- Crise de fonte acrescentada entra **não verificada, com severidade até 3**, e a decisão do admin sobre ela não é desfeita pela coleta.
- **Pausar ou remover esconde na hora e não apaga.** O mapa, as recomendações e a fila de notícias leem `vista_crises`; campanha e inscrição já feitas continuam mostrando a crise delas. Ao reativar, crise sem data de fim e não vista há um dia só volta se a coleta a trouxer. A fonte removida fica no banco como `removida`, com quem mudou por último e quando.
- O servidor abre um endereço digitado por uma pessoa. Por isso: só https na porta 443, nenhum IP interno, conexão no IP já conferido (também nos redirecionamentos), 5 MB, 20 segundos e até 20 fontes.
- Tabela nova `fontes_config`; nada que existe muda.

## Consequences
Positivo: uma fonte fora do ar se vê e se pausa sem deploy. Negativo: a regra de que todo site de notícia passa por PR deixa de valer para o que o admin acrescentar; o que protege é a prévia e a marca "não verificada". Ponto de GeoJSON sem `id` é reconhecido por título e lugar: se o título muda, vira crise nova. Site que só responde em IPv6 não funciona. A coleta automática continua sem as notícias do sistema, como antes: elas vêm quando o admin toca em "Atualizar agora".

## Sources
- Decisão de João de 30 de dezembro de 2026; CFG-008 e ADR 0004 do próprio repositório.
