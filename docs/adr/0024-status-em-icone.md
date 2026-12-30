# 0024 — Status em ícone, com o texto ao passar o mouse ou tocar
status: accepted · date: 2026-12-30

## Context
O status aparecia numa pill colorida com o nome escrito. No teste manual, João pediu para tirar todas as pills do sistema e usar ícones coloridos, com o texto só quando a pessoa passa o mouse ou toca.

## Decision
- **Os pedidos por João:** octógono vermelho com "!" (Urgente, Sem gestor), triângulo amarelo com "!" (Precisa), check verde (OK, Verificado, Aceito, ativa) e relógio cinza (o que está pendente: Sem status, Não verificado, Aguardando saída, convite sem resposta).
- **Os que faltavam:** mais azul (Sobrando), seta azul (Escalado para a Área), caminhão cinza (A caminho), escudo cinza (Sensível, Proteção) e X cinza (Inativo, Recusado, encerrada).
- Os ícones são **só contorno**, com traço fino e a cor no traço. A primeira versão, preenchida, chamava atenção demais (João). No cartão colorido do grupo, o traço é branco.
- Cada ícone tem forma própria, então a cor nunca é a única diferença. O texto está sempre no `aria-label`, e a etiqueta o mostra com o mouse, no toque e no foco do teclado.
- No toque, o ícone mostra o texto em vez de abrir o cartão em volta. A área de toque tem 44 px.
- "Criado pela ONG" e "Entrou na ONG" não são status: viraram texto na linha do município.
- Continuam como estavam os botões, os filtros, os números de contagem e a nota de severidade da crise (1 a 5).

## Consequences
Positivo: a tela fica mais limpa e o status não disputa atenção com a tarefa. Negativo: quem não conhece o ícone precisa tocar nele para ler, e o papel impresso leva só o desenho.

## Sources
- Pedido de João de 30 de dezembro de 2026; ADRs 0019, 0021 e 0023 do próprio repositório; WCAG 2.2, critérios 1.4.1, 1.4.11 e 1.4.13.
