# Backlog: regional-papel

**Cadastro revela se o e-mail já tem conta**
`POST /brasil/cadastro/regional` (e o `/cadastro` antigo) responde 409 "Já existe uma conta com este e-mail" (`middleware/brasil/rotas.py`), e nada limita as tentativas. Dá para testar e-mails e encher a fila do admin com Regionais falsos. Bloqueio de deploy, branch própria: item 16 de `middleware/brasil/BACKLOG.md` (decisão do João, 2026-12-15).

**Senhas com SHA-256 sem sal**
`rotas._hash` guarda a senha com SHA-256 sem sal. Já era assim antes desta branch e o formato faz parte do merge (ADR 0002). Trocar por `generate_password_hash` do Werkzeug, com o hash antigo trocado no próximo login certo, numa branch própria e com o formato do merge combinado antes. Bloqueio de deploy, branch própria, desenho antes do código: item 17 de `middleware/brasil/BACKLOG.md` (decisão do João, 2026-12-15).

**Tabela regionais espalhada**
A tabela `regionais` é gravada em `rotas.py`, `regionais.py` e `semear_teste.py` e lida em `acesso.py`. O módulo `regionais.py` deveria ser dono dela.

**Regras do Regional dentro de acesso.py**
`acesso.py` era só identidade e papel; agora guarda `PAPEL_REGIONAL`, `PENDENTE_MSG`, `QUEM_CONFIRMA_REGIONAL` e SQL da tabela `regionais`. Mover para `regionais.py` junto com o item acima.
