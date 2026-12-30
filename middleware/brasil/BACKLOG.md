# Backlog da gestão de abrigos

Pendências da fatia 1 (`feat/brasil-abrigos`). Contexto em `WALKTHROUGH.md` e nas ADRs 0005 a 0008.

## 1. Tempo de guarda dos dados de quem saiu (bloqueio)
- **O quê:** definir por quanto tempo nome, nome da mãe, CPF e datas de quem saiu do abrigo ficam guardados, e
  implementar a regra (apagar ou anonimizar depois do prazo).
- **Por quê:** são dados pessoais de gente vulnerável (LGPD). Hoje nada é apagado.
- **Quem decide / o que destrava:** o cliente, sob a LGPD. **Bloqueia carregar qualquer dado real**; até lá só os dados
  fictícios da semente (`semear_teste.py`).

## 2. Curadoria de quase-duplicados na lista compartilhada de itens (feito)
- Feito na ADR 0022: um Regional confirmado aprova o item novo ou o junta a um que já existe, levando o estoque e os pedidos.

## 3. Ligar o CSRF em modo de bloqueio (bloqueia deploy)
- **O quê:** ligar `CSRF_MODE=enforce`. Antes, todo formulário leva `{% csrf_token %}` (hoje só
  `entrar.html`; faltam os de `frontend/templates/`) e o fetch do
  encaminhador leva o cabeçalho `X-CSRF-Token` (o `csrf.js` e a `<meta name="csrf-token">` da `fix/security-backlog`).
- **Por quê:** `frontend/csrf.py` está instalado em modo `report`: ele só registra no log o POST sem token e deixa
  passar. Até o `enforce`, nenhum formulário está protegido por token; só pelo cookie `SameSite=Lax`.
- **Bloqueio de deploy:** não publicar em produção sem este item (decisão do João, 2026-12-15).

## 4. Link da marca no cabeçalho com altura menor que 44px no celular (feito)
- **Feito (2026-12-08):** os links do cabeçalho (marca, menu, Tema, Sair) têm 44px de altura e largura em qualquer
  largura; medido em 390px e 1280px na tela "Meu abrigo".
- **O quê:** o link da marca no cabeçalho tem cerca de 25px de altura em 390px; as demais áreas de toque já têm 44px.
- **Por quê:** difícil de tocar com o dedo; achado na conferência final (T11).
- **Quem decide / o que destrava:** só ajuste de CSS; não precisa de decisão de produto.

## 5. Botões desabilitados com pouco contraste e legenda do rodapé em 12px
- **O quê:** botões desabilitados ficam com contraste baixo e a legenda de cores do rodapé usa 12px (a linha de status "SISTEMA ONLINE · Última coleta" saiu do rodapé).
- **Por quê:** acessibilidade (legibilidade para quem usa o celular ao ar livre ou tem baixa visão).
- **Quem decide / o que destrava:** ajuste de CSS; confirmar com o design os valores de cor e tamanho.

## 6. Zoom do mapa sobrepõe "Crises visíveis"
- **O quê:** os botões de zoom do mapa ficam por cima do bloco "Crises visíveis".
- **Por quê:** esconde parte da informação e do controle.
- **Quem decide / o que destrava:** ajuste de layout do mapa; não precisa de decisão de produto.

## 7. Nota no PRODUCT.md sobre a exceção do "Urgente"
- **O quê:** registrar em `PRODUCT.md` que o "Urgente" do estoque é uma exceção deliberada à regra visual dos demais estados.
- **Por quê:** sem a nota, a exceção parece um erro de estilo e pode ser "corrigida" por engano.
- **Quem decide / o que destrava:** o João confirma o texto da nota.

## 8. Node 24 falha quando a pasta de testes inteira roda
- **O quê:** com Node 24, `node --test` apontando para a pasta toda falha; rodar o arquivo `e2e/app.spec.mjs` direto funciona.
- **Por quê:** quem rodar os testes de tela pela pasta vê falha que não é do código.
- **Quem decide / o que destrava:** investigar o comportamento do Node 24 ou fixar o comando no README.

## 9. Segurança adiada (`fix/security-backlog` e achados do SAST)
- **O quê:** fazer o `fix/security-backlog` e limpar os achados que o testkit aponta: CSRF em `cadastro.html` e
  `entrar.html` (item 3), `nan-injection` em `frontend/app.py`, SHA1 em `middleware/brasil/noticias.py`,
  `request-with-http` (`middleware/main.py`, `telegram_bot/bot.py`, `tools/`) e o `osv-scanner` de dependências, que já
  falha em `main`.
- **Por quê:** o job `security` do CI fica vermelho por esses achados, quase todos já vinham de `main`. Adiado porque
  isto é um protótipo com semente fictícia, sem dados reais (2026-11-23).
- **Trava afrouxada até este item fechar (2026-12-09):** no PR, o semgrep só bloqueia achado novo em relação à base;
  na `main`, o scan completo só relata na aba Security. Ao fechar este item, apague a variável `SEMGREP_SO_RELATORIO`
  do job `security` em `.github/workflows/testkit.yml` para a `main` voltar a bloquear.
- **Quem decide / o que destrava:** **tem de estar feito antes de qualquer dado real ou deploy público.**

## 10. Conferir o CPF no celular em 390px
- **O quê:** olhar nas telas, em 390px de largura, que o CPF (000.000.000-00) não quebra no meio na lista, na
  confirmação da chegada e na busca.
- **Por quê:** o `white-space: nowrap` do `.cpf` só foi coberto por teste de código; a conferência visual não foi feita
  (2026-11-23). Em amostra funciona no desktop.
- **Quem decide / o que destrava:** antes de mostrar a usuários reais em celular.

## 11. Quatro testes de tela (e2e) falham por tempo limite de 30s
- **O quê:** em `frontend/brasil/tests/e2e/app.spec.mjs`, estes quatro testes param no tempo limite de 30s:
  - "AC-015.2 sair de uma crise pelo perfil devolve o Inscrever-se ao popup"
  - "AC-006.2 admin vê Confirmar na notícia; ONG vê Criar campanha e não Confirmar · AC-018.1 pré-preenchido"
  - "AC-019.1 campanha: convidar e remover voluntário, editar e encerrar"
  - "AC-015.1 perfil sem localização salva o resto (sem erro de local)"
- **Por quê:** procuravam partes de tela que o redesenho em etapas (`df92e36`, 2026-10-19) tirou: a lista "Minhas
  crises", o formulário único do perfil e o link "Gerenciar".
- **Feito (2026-12-28):** os quatro usam as telas de hoje. O redesenho também tinha passado a exigir localização para
  salvar nome e telefone; a regra original do AC-015.1 voltou.

## 12. Contornos e nome no modo Pixels do mapa principal
- **O quê:** no modo Pixels do mapa principal (`/brasil/mapa`), mostrar os contornos dos municípios por cima da
  grade (hoje a divisa das UFs fica por baixo dos pixels). Ao passar o mouse ou tocar, mostrar o nome da crise e o
  nome do município; hoje só aparece o `title` nativo, que o Chrome mostra com atraso e não atualiza. O mapa de Meu
  abrigo já faz isso (`frontend/brasil/static/abrigo.js`, com o motor compartilhado em `camadas.js`), então dá para
  reaproveitar.
- **Por quê:** consistência entre os dois mapas. Hoje o modo Pixels do mapa principal não diz o que está sob o ponteiro.
- **Quem decide / o que destrava:** adiado pelo João (2026-12-08); o cliente vai testar as telas do abrigo, não o mapa
  principal. Não precisa de decisão de produto para fazer.

## 13. Identidade do usuário sem assinatura (`X-Brasil-Usuario`) (feito)
- **Feito (2026-12-09):** o frontend assina a identidade com a `BRASIL_IDENTIDADE_KEY` (só na API e no frontend),
  válida por 60 s; a API recusa com 401 id trocado, assinatura adulterada, expirada ou ausente. A sessão do Flask usa
  uma chave derivada da mesma chave, com rótulo próprio. Detalhes no ADR 0004, atualização 2026-12-09.
- **O quê:** a identidade do usuário do Brasil viaja da API como um id inteiro puro no cabeçalho `X-Brasil-Usuario`
  (enviado por `frontend/brasil/api_cliente.py`, lido em `middleware/brasil/acesso.py` por `Acesso.identidade` e
  `Acesso.exige`). Quem tiver o token da API (`X-Crisis-Token`) age como qualquer usuário, inclusive o admin, só
  trocando o número. Direção possível (não decidida): assinar a identidade (HMAC com `SECRET_KEY` sobre id + validade)
  ou derivá-la do token de sessão.
- **Por quê:** o buraco existe mesmo com um `SECRET_KEY` válido: o papel vem do `brasil.db`, mas nada prova que o id é
  de quem está logado. Decisão do João (2026-12-08): corrigir numa branch separada.
- **Quem decide / o que destrava:** o João. **Bloqueia carregar qualquer dado real**; não precisa de decisão de produto
  para começar.

## 14. Ingestão de crises sem identidade (`POST /brasil/eventos`) (feito)
- **Feito (2026-12-09):** a rota exige o token próprio `BRASIL_INGESTAO_TOKEN` (cabeçalho `X-Brasil-Ingestao`), valida
  o corpo com `EventoExterno` (422 se algum item for inválido), decide a verificação (notícia sempre não verificada) e
  só grava e atualiza. Detalhes no ADR 0004, atualização 2026-12-09.
- **O quê:** a rota `POST /brasil/eventos` (`salvar_eventos` em `middleware/brasil/inteligencia.py`) aceita crises de
  qualquer chamador com o token da API, sem checar papel. Direção possível (não decidida): exigir admin, como
  `POST /brasil/ingestao` já faz, ou um token próprio de ingestão.
- **Por quê:** quem tiver o token grava crises falsas no banco do Dash Brasil. O buraco também existe mesmo com um
  `SECRET_KEY` válido. Decisão do João (2026-12-08): corrigir numa branch separada.
- **Quem decide / o que destrava:** o João. **Bloqueia carregar qualquer dado real**; não precisa de decisão de produto
  para começar.

## 15. Gravação de crise não confere a fonte nem protege crise confirmada (feito)
- **Feito (2026-12-09):** a gravação recusa evento de outra fonte (só conta) e congela notícia confirmada ou
  descartada; a confirmada sai do mapa 7 dias depois da última visita da fonte. Detalhes no ADR 0004, atualização
  2026-12-09. Fica pendente: dar validade às notícias confirmadas antes desta mudança (UPDATE em massa, precisa de
  autorização do tech lead).
- **O quê:** o `ON CONFLICT(id)` de `_gravar` (`middleware/brasil/ingestao.py`) atualiza a crise sem conferir a
  fonte gravada. Um evento com o id de uma crise de outra fonte sobrescreve título, local, link e severidade dela;
  uma notícia ainda não verificada pode chegar a severidade 5 assim. Uma notícia já confirmada pelo admin mantém
  severidade e validade, mas título, local e link ainda são sobrescritos sem nova verificação. Achado na revisão de
  segurança do item 14 (2026-12-09). Vale para a ingestão interna e para a externa; pela externa, só com o
  `BRASIL_INGESTAO_TOKEN`.
- **Direção possível (não decidida):** atualizar só quando `crises.source = excluded.source`; e, numa notícia
  confirmada, não mexer no conteúdo ou devolvê-la para "não verificada".
- **Quem decide / o que destrava:** o João. Muda a regra de gravação da ingestão interna também.

## 16. Cadastro revela se o e-mail já tem conta (feito)
- Feito na ADR 0025: o cadastro aberto não existe mais, e só o admin, já dentro do sistema, recebe o "Já existe uma conta com este e-mail".

## 17. Senhas com SHA-256 sem sal (bloqueia deploy)
- **O quê:** `rotas._hash` guarda a senha com SHA-256 sem sal. Trocar por `generate_password_hash` do Werkzeug (já
  instalado, sem dependência nova); o hash antigo é trocado pelo novo no próximo login certo. O formato entra no
  merge (ADR 0002): combinar antes.
- **Bloqueio de deploy:** não publicar em produção sem este item; branch própria, com o desenho aprovado pelo João
  antes do código (decisão do João, 2026-12-15).

## 18. Cobertura sem aprovação (Q37) (bloqueia deploy)
- **O quê:** qualquer Regional confirmado inclui município por conta própria (ADR 0011) e, com a busca de nomes (ADR 0017), passa a procurar nomes nos abrigos dele. Falta aprovação da inclusão de município por quem confirma Regional (`QUEM_CONFIRMA_REGIONAL`).
- **Bloqueio de deploy:** não publicar em produção, nem carregar dado real, sem este item. Quem decide: João e o cliente.

## 19. Retenção e leitura dos registros de busca (bloqueia dado real)
- **O quê:** `buscas_abrigados_log` e `buscas_abrigados_resultados` guardam nomes buscados e abrigos vistos, agora também de Regionais. Falta prazo de guarda e quem pode ler (tela de auditoria fora do papel `gestor_abrigo`, ADR 0008).

## 20. A busca do gestor de abrigo gasta o limite ao digitar
- **O quê:** `pessoas.js` busca 350 ms depois de cada pausa; cada pausa com duas palavras conta uma das 30 buscas por hora e grava uma linha. Corrigir é buscar ao enviar. Não bloqueia deploy.

## 21. A busca do gestor de abrigo casa em sequência e por pedaço de palavra
- **O quê:** `abrigados.buscar_abrigados` usa `LIKE '%termo inteiro%'`: "Joana Reis" não acha "Joana Fictícia Reis" e "ma si" acha "Amanda Silveira". O Regional corrige isso (ADR 0017); o gestor pode reusar `busca_regional.palavras_busca`. Não bloqueia deploy.

## 22. Texto do cliente
- **O quê:** acrescentar a "Para confirmar com o cliente" de `decisoes-abrigos.md` que o Regional busca nomes (palavras inteiras, 10 resultados, 30 por hora) e a seção "Busca de pessoas pelo Regional" no WALKTHROUGH.

## 23. Reservado, sem uso

## 24. A ONG pode convidar a si mesma com outro e-mail (bloqueia deploy)
- **O quê:** o convite é entregue pela própria ONG e o cadastro não confirma e-mail. A ONG pode abrir uma conta de gestor com outro e-mail, aceitar o próprio convite e passar a ver nome, mãe e CPF das pessoas do abrigo que "criou" (o gestor vê tudo do abrigo). Mitigações já no ADR 0018: a verificação cai a cada troca de gestor (o abrigo não herda a busca entre abrigos), o e-mail da própria conta é recusado, e `ong_convites` registra quem convidou, quem aceitou e quando. **Honestidade:** nenhuma rota lê esse registro em 2b, então hoje ele é só rastro.
- **Bloqueio de deploy:** não publicar em produção sem este item. Para destravar, o cliente decide uma de: confirmar a ONG antes de ela criar abrigo (reverte o Q39), o admin ler e conferir o registro, ou e-mail verificado no convite.

## 25. Qualquer conta `org` ganha o poder de criar abrigos e convidar gestores (bloqueia deploy)
- **O quê:** no Crisis o cadastro aceita `role=org`; depois do merge, essas contas criam abrigos e convidam gestores sem ninguém confirmar (efeito do Q39). Junto do item 24.
- **Bloqueio de deploy:** não publicar em produção sem este item. Destravar: confirmação de ONG (nível acima, como o Regional) ou limitar o papel.

## 26. Ninguém lê o registro de convites e de trocas de gestor
- **O quê:** `ong_convites` guarda cada período de gestão (quem aceitou, quando, como terminou), mas nenhuma rota o mostra. Falta uma tela do admin, só leitura. P5 decidiu não construir em 2b.
- **Quem decide / o que destrava:** o João; é o caminho mais barato para o item 24.

## 27. Abrigo sem gestor com envio a caminho
- **O quê:** ninguém confirma o recebimento, e o painel do Regional não mostra que o abrigo está sem gestor. P7 decidiu deixar para depois: é mudança pequena, mas à parte, porque altera uma rota já entregue.

## 28. Tirar da ONG um abrigo criado por ela; cadastro de ONG com CNPJ
- **O quê:** o abrigo `trazido` já sai da ONG pelo gestor (P8); o `criado` não sai em 2b. Também não há cadastro de ONG com CNPJ (`users.org_cnpj` já existe; Q39).

## 29. Limpar convites vencidos há muito tempo
- **O quê:** se `ong_convites` crescer, apagar os convites vencidos ou cancelados há muito tempo. Nunca os `aceito` nem os `encerrado`, que são o registro. Sem tarefa de fundo hoje: o vencido só é tratado como `expirado` na leitura.

## 30. Atualizar e publicar o kit de agentes (PR #42) (prioridade)
- **O quê:** enviar ao GitHub os três commits locais da branch `kit-agentes` (skill `build` de volta, versões dos servidores
  MCP fixadas, hook de commit que funciona no Windows), esperar o CI e só então fazer o merge do #42.
- **Por quê:** os commits só existem na máquina do João. O #42, como está no GitHub, aponta para arquivos que não existem
  e, no Windows, o hook deixa o commit passar sem testes.
- **Quem decide / o que destrava:** o João, que adiou o envio (2026-12-28). Não bloqueia deploy.

## 31. Envio Urgente à noite pode vencer sem ninguém ver
- **O quê:** no redesenho do estoque, o abrigo de origem confirma "Saiu" em até 2 horas num envio Urgente, e os avisos só
  existem dentro do app. Um envio mandado às 23h provavelmente vence à 1h, com o gestor dormindo ou fora do sistema.
- **O que observar no teste com o cliente:** quantos envios vencem sem resposta, a que horas, e se "Chegou mesmo assim"
  (24 horas depois do prazo) resolve na prática.
- **O que destrava:** avisar por WhatsApp ou push, ou outro prazo à noite. Decide o João, depois do teste.

## 32. A página da campanha para se o Leaflet não carregar
- **O quê:** `ong_campanha.html` desenha o minimapa antes de carregar a equipe. Se o Leaflet não vem do CDN, a página fica
  em "Carregando…", sem equipe nem próximo passo.
- **Por quê:** reproduzido em 2026-12-28, bloqueando o CDN. É a causa provável de uma falha solta do teste AC-019.1.
- **O que destrava:** servir o Leaflet pelo próprio app, em vez do CDN. É a correção preferida pelo João (2026-12-28), e
  também ajuda no uso sem internet.

## 33. Publicar o estoque novo: sem volta depois da troca (bloqueia o deploy)
- **O quê:** antes de publicar, parar a versão antiga e ter um backup conferido do banco do Brasil. Os passos estão no
  README, em "Checklist de publicação do estoque novo".
- **Por quê:** a versão nova copia `abrigo_itens` uma vez e não escreve mais nela. Se a antiga voltar, ou rodar junto,
  lê dados parados, pode reabrir pedidos já recebidos, e o que ela gravar se perde.
- **Quem decide / o que destrava:** o João autoriza a publicação, com o backup conferido.

## 34. Barra da água: mostrar o que está a caminho
- **O quê:** no cartão do item, a barra mostra só o estoque. O que está a caminho apareceria como um trecho mais claro.
- **Por quê:** o gestor vê de relance se o que já vem resolve a falta. Pedido pelo João (2026-12-28).
- **Quem decide / o que destrava:** nada. Não bloqueia deploy.

## 35. Corrigir um item depois de aprovado
- **O quê:** uma tela para mudar o nome, o grupo, o tipo ou o consumo de um item já aprovado, e para juntar dois aprovados.
- **Por quê:** hoje a decisão do Regional não tem volta pela tela (ADR 0022). O abrigo só muda o próprio consumo, em "Taxas".
- **Quem decide / o que destrava:** o João, depois do teste com o cliente. Não bloqueia deploy.

## 36. Trocar a própria senha
- **O quê:** não há tela para a pessoa trocar a senha. Quem entra com a senha gerada pelo admin (ADR 0025) continua com ela, e
  o admin a conhece: pode entrar no lugar dela, e nada registra quem criou a conta de Gestor de Abrigo. Se a resposta se perder
  na rede, não há como gerar outra senha. Direção possível: trocar no primeiro acesso. Fazer junto com o item 17 (bloqueia o
  deploy com dados reais).

## 37. Achados do teste com personas (2026-12-30), à espera de decisão
Cinco pessoas fictícias usaram o app sem explicação. O que era defeito claro já foi corrigido. Falta decidir:
- **"O que falta" só mostra o que alguém pediu.** Um abrigo com colchões em Urgente pela conta não aparece para o Regional.
- **O abrigo não sabe quem recebeu o pedido.** A tela diz "em aberto" e não diz quem cuida, nem se alguém viu.
- **O voluntário aceita o convite e fica sem próximo passo:** faltam local, data e contato, e não há como desistir.
- **Rotina do admin:** ao voltar, os passos já feitos aparecem de novo. O passo "onde falta gente" não leva a nenhuma ação.
- **Notícia e Regional:** "Descartar" não pergunta antes, e não dá para recusar um Regional pendente.
- **Cadastrar abrigo pede latitude e longitude:** falta marcar no mapa ou achar pelo endereço.
- **Ícones sem legenda:** o mesmo relógio significa "não verificado" e "sem contagem".
- **Mapa no celular:** abre no Brasil inteiro, e não na região da pessoa.
- **Telegram:** a tela manda falar com o bot, mas não diz o nome dele.

## 38. Achados da revisão isolada (2026-12-30), à espera de decisão
- **Chegada maior que o envio, sem o "Saiu":** a origem perde o que o destino digitou (5.000 num envio de 200). Proposta: descontar
  da origem no máximo o que foi enviado. Muda a ADR 0020.
- **Contagem depois do envio:** se a origem conta de novo e só então toca em "Saiu", o desconto acontece duas vezes.
- **Relatório:** um envio em que chegou 0 conta como recebido.
- **Juntar itens:** o valor de antes não fica guardado, e a tela não diz quantos abrigos mudam.
- **Centro com 0 em estoque mostra o ícone de OK.**
