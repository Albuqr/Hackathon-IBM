# 0011 — Cobertura do Regional, município dividido e Regional mais próximo
status: accepted · date: 2026-12-09

## Context
O Gestor Regional (ADR 0010) escolhe os municípios que cobre, e todo abrigo neles, inclusive os novos, entra na visão dele. Decisões do cliente: dois Regionais podem dividir um município, e os abrigos desse município são distribuídos à mão; um abrigo num município que nenhum Regional cobre aparece para o Regional mais próximo (e, na fatia 3, para a Área), para que sempre alguém o veja. O Regional verifica os abrigos que vê; a verificação libera a busca entre abrigos por abrigo (ADR 0009, sem mudança). Nesta fatia o Regional vê contagens, nunca nomes de abrigados. João aprovou, em 9 de dezembro de 2026, a medida do "mais próximo" e a regra de empate abaixo.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| "Mais próximo" pela distância do abrigo ao centro de área do município coberto mais perto | conta simples, sem estado guardado; empata só quando o município mais perto é o mesmo município dividido | em município grande, o centro fica longe da borda (Porto Alegre: ~10 km) | atende (escolhida) |
| Distância do abrigo à borda do município coberto mais perto | mais fiel em município grande | empata muito: dois Regionais que dividem um município têm a mesma borda (Nova Santa Rita: 4,8 km para os dois pela borda de Canoas) | pior |
| Distância até a localização cadastrada do Regional (`users.lat/lon`) | ainda mais simples | depende de o Regional informar onde está, e ele pode estar longe da área que cobre | pior |
| Centro do município pela média dos vértices (`noticias._centro`) | já existe | erra em média 1,3 km e até 15 km nos municípios compridos do litoral do RS (Mostardas, Rio Grande) | pior |
| Empate fica com o Regional cadastrado primeiro | um dono só, sem passo extra | escolha arbitrária, diferente da regra do município dividido | trocada pela decisão de João |

## Decision
- **Cobertura:** `regional_municipios (regional_id, municipio_ibge)`. `PUT /brasil/regional/municipios` troca a lista inteira (até 200 códigos; código fora da malha do IBGE dá 422); `GET` devolve a lista com nome e UF. `GET /brasil/municipios?q=` sugere até 20 municípios pelo nome, sem acento nem caixa (primeiro os que começam com o texto). Todas as rotas desta ADR exigem Regional confirmado (`Acesso.regional_confirmado`: papel `gestor_regional` e `regionais.status = 'confirmado'` juntos); o pendente recebe 403.
- **Registro da cobertura:** a cobertura não pede aprovação de ninguém, mas cada inclusão e cada remoção de município fica em `regional_municipios_log` (Regional, município, `incluiu`/`removeu`, quando), na mesma transação do `PUT`. Só se acrescenta: nenhuma rota apaga ou muda o registro, e não há rota de leitura nesta fatia. Decisão de João (9/12), depois da revisão de segurança: um Regional pode incluir um município, verificar um abrigo ali e tirar o município, e a verificação continua valendo; o registro mostra que isso aconteceu. Verificar **não** exige ser o único Regional do abrigo: isso travaria os municípios divididos.
- **Quem vê um abrigo** (`cobertura.visao`), contando só Regionais confirmados:
  1. o município do abrigo é coberto: os Regionais que o cobrem;
  2. ninguém cobre o município: os Regionais mais próximos. A distância de um Regional é a menor distância em linha reta (`assistentes.haversine_km`) do ponto do abrigo ao centro de área de cada município que ele cobre (`malha.centro`, fórmula do laço sobre os anéis externos, calculado uma vez por município). Ganha a menor. Sem limite de distância nem de UF. Regional sem município não entra.
  3. **Empate:** havendo mais de um (município dividido, ou empate no mais próximo, que só acontece quando o município mais perto é o mesmo município dividido), todos veem o abrigo até um deles assumir (`POST /brasil/regional/abrigos/{id}/assumir`). Depois, só o dono. Assumir só vale com mais de um vendo o abrigo; sozinho, a rota responde 409. Assim, um Regional que passar a cobrir o município depois também vê os abrigos que já existiam.
  4. O dono (`abrigo_regional`) só vale enquanto ele estiver entre os que veem o abrigo pelas regras 1 e 2. Se deixar de cobrir o município, o abrigo volta para quem cobre.
- Nada é guardado sobre o "mais próximo": a conta é feita a cada leitura, então mudar a cobertura muda a visão na hora.
- **404 sem pista:** abrigo inexistente ou fora da visão responde o mesmo 404 ("Abrigo não encontrado") em assumir e verificar (`cobertura.abrigo_do_regional`), como `abrigo_do_gestor` faz para o gestor de abrigo.
- **Painel** (`GET /brasil/regional/painel`): os municípios do Regional e os abrigos que ele vê, com lista fechada de campos: local (endereço, coordenadas, município e UF), tipo, capacidade, pessoas presentes (só a contagem), ativo, sensível (o Regional vê endereço e coordenadas dos sensíveis; "sensível" só tira o abrigo do mapa público, confirmado por João em 9/12), verificado (e quando), itens Urgente/Precisa (`necessidades`) e Sobrando (`sobras`), e o motivo (`visao`): `cobertura` ou `mais_proximo` com a distância e o município de referência, `dividido` e `dono` (`voce`/`ninguem`), sem ids de outros Regionais.
- **Mapa** (`GET /brasil/regional/mapa`): o fundo do mapa do painel, com os municípios cobertos, as UFs em volta e a vista que cabe a cobertura e os abrigos que o Regional vê; os pontos dos abrigos vêm do painel.
- **Verificação** (`POST /brasil/regional/abrigos/{id}/verificar`): marca `abrigos.verificado` e `verificado_em` e grava quem verificou em `abrigo_verificacoes` (tabela nova; `abrigos` não muda). Verificar de novo não muda a data nem grava outra linha; um abrigo já verificado pela chave de teste (só no modo de desenvolvimento) fica sem registro de quem verificou. A busca entre abrigos segue a ADR 0009 sem mudança. A chave de teste `POST /brasil/dev/abrigos/{id}/verificar` continua só no modo de desenvolvimento. Ainda não existe desfazer a verificação nem soltar um abrigo assumido.
- `assumir` e `verificar` rodam em `BEGIN IMMEDIATE`: dois Regionais ao mesmo tempo não ficam os dois com o abrigo.
- As quatro tabelas novas (`regional_municipios`, `regional_municipios_log`, `abrigo_regional`, `abrigo_verificacoes`) entram em `ORDEM` e `REFERENCIAS` do merge (ADR 0002), com teste. A semente cobre Porto Alegre e Canoas com `regional`, Canoas e Esteio com `regional2`, e tem um abrigo em Eldorado do Sul, sem Regional.

## Consequences
Positivo: todo abrigo de um município coberto, ou de qualquer lugar quando existe ao menos um Regional com cobertura, tem alguém que o vê; a regra do empate é a mesma do município dividido; o Regional vê por que cada abrigo está no painel. Negativo: em município grande, o centro de área pode favorecer um Regional cuja borda está mais longe; o painel e o mapa percorrem todos os abrigos a cada leitura (fino para o protótipo). Futuro: a Área também vê os abrigos sem Regional (fatia 3); soltar um abrigo assumido e desfazer a verificação; se o número de abrigos crescer, filtrar por município antes de calcular a visão.

## Sources
- Decisões do cliente (`docs-cliente/decisoes-abrigos.md`, fora do Git) e aprovação de João em 2026-12-09, repetidas aqui.
- [Centroid of a polygon](https://en.wikipedia.org/wiki/Centroid#Of_a_polygon) · tier B · fórmula do laço usada em `malha._centroide`.
