# Backlog: regional-cobertura

**Cobertura escolhida sem limite mostra abrigos sensíveis de qualquer lugar**
Um Regional confirmado escolhe até 200 municípios sem aprovação, troca e repete; o painel mostra endereço e coordenadas dos abrigos sensíveis deles (ADR 0011, decisão de 9/12). O log `regional_municipios_log` registra, mas não tem rota de leitura nem alerta. Decidido por João em 15/12 (ADR 0011): endereço e coordenadas do sensível só depois que o nível acima aprova aquela cobertura. Branch própria em cima da `regional-cobertura`, desenho antes do código.

**Termos novos fora do GLOSSARY**
Gestor Regional, cobertura, município dividido, Regional mais próximo e dono não estão no `GLOSSARY.md`; `visao` em `cobertura.py` usa uma palavra que o glossário já dá a outra coisa ("Visão do mapa").

**Colunas de abrigos repetidas**
`cobertura.SQL_TODOS` repete a lista de colunas de `abrigos.SQL_ABRIGO`; a mesma consulta de `regional_municipios` aparece duas vezes em `cobertura.py`.

**Dois formatos de item**
`cobertura._item` e `estoque._item` têm o mesmo nome e devolvem formatos diferentes; os status de `cobertura.resumo` estão escritos à mão em vez de vir de `estoque.STATUS`.

**Visão como dicionário solto**
`cobertura.visao` devolve um dicionário com chaves em texto; um tipo pequeno evitaria chave errada. O método `Acesso.regional_confirmado` tem o mesmo nome da função do módulo que ele chama.

**Desfazer um abrigo assumido**
Só o próprio Regional assume um abrigo, e uma escolha errada só se desfaz se ele deixar de cobrir o município (ADR 0011, futuro).
