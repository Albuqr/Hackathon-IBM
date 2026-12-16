# Backlog: regional-cobertura

**Cobertura escolhida sem limite mostra abrigos sensíveis de qualquer lugar** (resolvido)
Resolvido na branch `cobertura-aprovacao`: abrigo sensível só entra na visão do Regional com aprovação do par Regional + abrigo (ADR 0011).

**Termos novos fora do GLOSSARY**
Gestor Regional, cobertura, município dividido, Regional mais próximo e dono não estão no `GLOSSARY.md`; `visao` em `cobertura.py` usa uma palavra que o glossário já dá a outra coisa ("Visão do mapa").

**Colunas de abrigos repetidas**
`vista_lugares` (`db.py`) repete a lista de colunas de `abrigos.SQL_ABRIGO`; a mesma consulta de `regional_municipios` aparece duas vezes em `cobertura.py`.

**Dois formatos de item**
`cobertura._item` e `estoque._item` têm o mesmo nome e devolvem formatos diferentes; os status de `cobertura.resumo` estão escritos à mão em vez de vir de `estoque.STATUS`.

**Visão como dicionário solto**
`cobertura.visao` devolve um dicionário com chaves em texto; um tipo pequeno evitaria chave errada. O método `Acesso.regional_confirmado` tem o mesmo nome da função do módulo que ele chama.

**Desfazer um abrigo assumido**
Só o próprio Regional assume um abrigo, e uma escolha errada só se desfaz se ele deixar de cobrir o município (ADR 0011, futuro).
