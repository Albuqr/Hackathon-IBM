"""Cobertura do Gestor Regional (ADR 0011).

O Regional escolhe os municípios que cobre (códigos IBGE da malha). Só o Regional confirmado chega aqui.

Quem vê um abrigo (`visao`), com os Regionais confirmados:
- o município do abrigo é coberto: os Regionais que o cobrem;
- ninguém cobre o município: os Regionais mais próximos, pela distância do abrigo ao centro de área do
  município coberto mais perto (empate só acontece num município dividido);
- havendo mais de um, os dois veem até um assumir; o dono só vale enquanto estiver entre eles.
Abrigo sensível: só os Regionais que cobrem o município E têm aprovação válida do par Regional + abrigo
(aprovacoes.py, dada por QUEM_CONFIRMA_REGIONAL); nunca o mais próximo.
Quem não vê o abrigo recebe 404 em todas as rotas, como se ele não existisse (`abrigo_do_regional`).
O Regional vê contagens, nunca nomes de abrigados.
A mesma visão vale para os centros de distribuição (ADR 0013): as funções com "abrigo" no nome os deixam de fora, e as
com "lugar" trazem os dois. `lugar_do_gestor` é a única porta do estoque, dos pedidos e das saídas de um lugar.
"""
import math
from datetime import datetime, timezone
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, malha
from .abrigados import contar_presentes
from .abrigos import (PAPEL, SQL_ABRIGO, SQL_LUGAR, SQL_LUGARES, SQL_MUNICIPIO_SENSIVEL, SQL_SENSIVEIS,
                      abrigo_do_gestor)
from .acesso import GEREM_CENTROS, PAPEL_REGIONAL, QUEM_CONFIRMA_REGIONAL, Acesso
from .aprovacoes import aprovacoes, aprovar, conferir, enderecos_alterados, revogar, revogar_municipios
from .assistentes import haversine_km
from .config import Config
from .texto import normalizar

MUNICIPIOS_POR_REGIONAL = 200
SUGESTOES = 20
CENTRO_NAO_ENCONTRADO = "Centro não encontrado"
MARGEM_MAPA = 0.05  # graus em volta da região, para os marcadores não ficarem na borda
# Malha em volta da vista do painel: FOLGA_FUNDO da região para cada lado, entre FOLGA_MINIMA e FOLGA_MAXIMA graus. O mapa
# não sai dessa caixa (maxBounds no navegador): arrastar ou afastar nunca chega a um lugar sem os limites dos municípios.
FOLGA_FUNDO, FOLGA_MINIMA, FOLGA_MAXIMA = 0.5, 0.1, 1.0
# Proporção (largura / altura) dos mapas do painel: do mais largo (728x260, celular deitado e tablet) ao mais estreito
# (616x560, desktop). O fitBounds do Leaflet arredonda o zoom para baixo em passos de 0,5 (zoomSnap), o que deixa a vista
# até √2 maior que a região; o fundo tem de caber essa vista em qualquer um deles.
MAPA_MAIS_LARGO, MAPA_MAIS_ESTREITO, SOBRA_DO_ZOOM = 2.8, 1.1, math.sqrt(2)
LISTA_MUDOU = "Sua lista mudou em outra tela. Recarregue para ver a atual."


class Cobertura(BaseModel):
    municipios: list[int] = Field(max_length=MUNICIPIOS_POR_REGIONAL)
    # A lista que a tela carregou. Diferente da gravada (outra aba ou aparelho salvou depois), o PUT recusa com 409 em
    # vez de desfazer o que a outra tela salvou. Sem ela (tela antiga), troca a lista como antes.
    antes: list[int] | None = Field(default=None, max_length=MUNICIPIOS_POR_REGIONAL)


@lru_cache(maxsize=1)
def _nomes() -> list[tuple[str, dict]]:
    """(nome normalizado, município) de todos os municípios, em ordem alfabética."""
    return sorted(((normalizar(m["nome"]), m) for m in malha.carregar().municipios.values()), key=lambda x: x[0])


def _municipio(m: dict) -> dict:
    return {"id": m["id"], "nome": m["nome"], "uf": m["uf"]}


def buscar_municipios(q: str) -> list[dict]:
    """Municípios cujo nome começa com o texto (sem acento nem caixa); depois, os que o contêm."""
    alvo = normalizar(q)
    if len(alvo) < 2:
        return []
    comeca = [m for n, m in _nomes() if n.startswith(alvo)]
    contem = [m for n, m in _nomes() if alvo in n and not n.startswith(alvo)]
    return [_municipio(m) for m in (comeca + contem)[:SUGESTOES]]


def municipios_do_regional(conn, regional_id: int) -> list[dict]:
    """Os municípios que o Regional cobre, por nome. Um código que a malha não conhece (malha trocada depois da escolha)
    fica de fora, como em `_mais_proximos`: o painel não cai, e salvar a lista de novo o tira da cobertura."""
    m = malha.carregar()
    cods = [r[0] for r in conn.execute("SELECT municipio_ibge FROM regional_municipios WHERE regional_id=?", (regional_id,))]
    return sorted((_municipio(info) for c in cods if (info := m.info(c))), key=lambda x: (normalizar(x["nome"]), x["uf"]))


def _y(lat: float) -> float:
    """Latitude em unidades de Web Mercator (a projeção do Leaflet)."""
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def _lat(y: float) -> float:
    return math.degrees(2 * math.atan(math.exp(y)) - math.pi / 2)


def fundo_do_mapa(sul: float, oeste: float, norte: float, leste: float) -> tuple[float, float, float, float]:
    """(sul, oeste, norte, leste) da malha em volta da vista do painel: FOLGA_FUNDO da altura e da largura para cada
    lado, entre FOLGA_MINIMA e FOLGA_MAXIMA graus. Depois, em Web Mercator, a caixa cresce para os dois lados por igual
    até caber a vista inicial (fitBounds da região) no mapa mais largo e no mais estreito: largura de pelo menos
    MAPA_MAIS_LARGO vezes a altura da região e altura de pelo menos a largura dela dividida por MAPA_MAIS_ESTREITO, com a
    SOBRA_DO_ZOOM. Assim a vista inicial nunca mostra terra sem o limite dos municípios."""
    def folga(lado: float) -> float:
        return min(max(lado * FOLGA_FUNDO, FOLGA_MINIMA), FOLGA_MAXIMA)
    dy, dx = folga(norte - sul), folga(leste - oeste)
    largura, altura = math.radians(leste - oeste), _y(norte) - _y(sul)
    meia_largura = SOBRA_DO_ZOOM * max(largura, MAPA_MAIS_LARGO * altura) / 2
    meia_altura = SOBRA_DO_ZOOM * max(altura, largura / MAPA_MAIS_ESTREITO) / 2
    cx, cy = (oeste + leste) / 2, (_y(sul) + _y(norte)) / 2
    return (min(sul - dy, _lat(cy - meia_altura)), min(oeste - dx, cx - math.degrees(meia_largura)),
            max(norte + dy, _lat(cy + meia_altura)), max(leste + dx, cx + math.degrees(meia_largura)))


def _cruzam(a: tuple, b: tuple) -> bool:
    """As caixas (sul, oeste, norte, leste) se tocam."""
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def grupos_do_mapa(caixas: list[tuple]) -> list[tuple]:
    """Junta as caixas (sul, oeste, norte, leste) dos municípios cobertos e dos pontos em grupos: dois grupos cujos
    fundos (fundo_do_mapa) se cruzam viram um, até nenhum cruzar outro. Tudo perto dá um grupo só; um abrigo ou
    município distante fica num grupo à parte, e a malha vem só em volta de cada grupo, não da área entre eles."""
    grupos = list(caixas)
    while True:
        juntos: list[tuple] = []
        for c in grupos:
            fc = fundo_do_mapa(*c)
            for i, g in enumerate(juntos):
                if _cruzam(fc, fundo_do_mapa(*g)):
                    juntos[i] = (min(g[0], c[0]), min(g[1], c[1]), max(g[2], c[2]), max(g[3], c[3]))
                    break
            else:
                juntos.append(c)
        if len(juntos) == len(grupos):
            return juntos
        grupos = juntos


SQL_COBERTOS = (
    "SELECT rm.municipio_ibge, rm.regional_id FROM regional_municipios rm "
    "JOIN regionais r ON r.user_id = rm.regional_id AND r.status = 'confirmado' "
    "JOIN users u ON u.id = rm.regional_id AND u.role = 'gestor_regional'"
)
SQL_ITENS_DO_ABRIGO = (
    "SELECT i.id, i.nome, i.nome_busca, i.grupo, i.unidade, ai.status, ai.quantidade FROM abrigo_itens ai "
    "JOIN itens i ON i.id = ai.item_id WHERE ai.abrigo_id=? AND ai.status IN ('urgente','precisa','sobrando') "
    "ORDER BY CASE ai.status WHEN 'urgente' THEN 0 WHEN 'precisa' THEN 1 ELSE 2 END, i.nome_busca"
)
SQL_REGIONAIS = "SELECT u.id, u.name AS nome, r.orgao FROM regionais r JOIN users u ON u.id = r.user_id"


def coberturas(conn) -> dict[int, set[int]]:
    """Município → Regionais confirmados que o cobrem."""
    por_municipio: dict[int, set[int]] = {}
    for mun, rid in conn.execute(SQL_COBERTOS):
        por_municipio.setdefault(mun, set()).add(rid)
    return por_municipio


def _mais_proximos(lat: float, lon: float, por_municipio: dict[int, set[int]]) -> tuple[set[int], float | None, int | None]:
    """Regionais com o município coberto mais perto do ponto (todos os empatados), a distância e esse município."""
    m = malha.carregar()
    melhor, ganhadores, referencia = None, set(), None
    for mun, rids in por_municipio.items():
        centro = m.centro(mun)
        if centro is None:
            continue
        km = haversine_km(lat, lon, *centro)
        if melhor is None or km < melhor:
            melhor, ganhadores, referencia = km, set(rids), mun
        elif km == melhor:
            ganhadores |= rids
    return ganhadores, melhor, referencia


def visao(conn, abrigo: dict, por_municipio: dict[int, set[int]], aprovados: set[tuple[int, int]]) -> dict:
    """Quem vê o abrigo e por quê: {"regionais", "candidatos", "motivo", "dono", "km", "referencia"}.
    Sensível: só quem cobre o município e tem aprovação válida para o abrigo (`aprovados`); nunca o mais próximo."""
    cobrem = por_municipio.get(abrigo["municipio_ibge"])
    km = referencia = None
    if abrigo["sensivel"]:
        candidatos, motivo = {rid for rid in cobrem or () if (rid, abrigo["id"]) in aprovados}, "cobertura"
    elif cobrem:
        candidatos, motivo = set(cobrem), "cobertura"
    else:
        candidatos, km, referencia = _mais_proximos(abrigo["lat"], abrigo["lon"], por_municipio)
        motivo = "mais_proximo"
    linha = conn.execute("SELECT regional_id FROM abrigo_regional WHERE abrigo_id=?", (abrigo["id"],)).fetchone()
    dono = linha[0] if linha and linha[0] in candidatos else None
    return {"regionais": {dono} if dono else candidatos, "candidatos": candidatos, "motivo": motivo, "dono": dono,
            "km": km, "referencia": referencia}


def _visao_para(v: dict, rid: int) -> dict:
    """O que o Regional `rid` vê do motivo (sem ids de outros Regionais)."""
    d: dict = {"motivo": v["motivo"]}
    if v["motivo"] == "mais_proximo":
        d["km"] = round(v["km"], 1)
        d["referencia"] = malha.carregar().info(v["referencia"])["nome"]
    if len(v["candidatos"]) > 1:
        d["dividido"] = True
        d["dono"] = "voce" if v["dono"] == rid else "ninguem"
    elif v["dono"] == rid:
        d["dono"] = "voce"
    return d


def lugares_visiveis(conn, rid: int) -> list[tuple[dict, dict]]:
    """(lugar, visão) de cada abrigo e centro que o Regional `rid` vê, em ordem de nome em português (sem diferenciar
    maiúsculas e acentos, como o painel); `centro` diz qual é qual."""
    por_municipio, aprovados = coberturas(conn), aprovacoes(conn)
    saida = []
    for linha in sorted(conn.execute(SQL_LUGARES).fetchall(), key=lambda a: (normalizar(a["nome"]), a["id"])):
        a = dict(linha)
        v = visao(conn, a, por_municipio, aprovados)
        if rid in v["regionais"]:
            saida.append((a, v))
    return saida


def _na_visao(conn, r, u: dict) -> tuple[dict, dict]:
    if r:
        v = visao(conn, dict(r), coberturas(conn), aprovacoes(conn))
        if u["id"] in v["regionais"]:
            return dict(r), v
    raise HTTPException(404, "Abrigo não encontrado")


def abrigo_do_regional(conn, abrigo_id: int, u: dict) -> tuple[dict, dict]:
    """O abrigo e a visão dele, se este Regional o vê. Inexistente, fora da visão ou centro → 404 (não revela)."""
    return _na_visao(conn, conn.execute(SQL_ABRIGO, (abrigo_id,)).fetchone(), u)


def lugar_do_regional(conn, lugar_id: int, u: dict) -> tuple[dict, dict]:
    """O abrigo ou centro e a visão dele, se este Regional o vê; senão, o mesmo 404."""
    return _na_visao(conn, conn.execute(SQL_LUGAR, (lugar_id,)).fetchone(), u)


def centro_de(conn, centro_id: int, u: dict) -> tuple[dict, dict | None]:
    """O centro e a visão dele (None para o admin, que vê todos), se esta pessoa o gere. Inexistente, fora da visão ou
    abrigo → o mesmo 404."""
    if u["role"] == PAPEL_REGIONAL:
        try:
            centro, v = lugar_do_regional(conn, centro_id, u)
        except HTTPException:
            raise HTTPException(404, CENTRO_NAO_ENCONTRADO) from None
    else:
        r, v = conn.execute(SQL_LUGAR, (centro_id,)).fetchone(), None
        centro = dict(r) if r and u["role"] in GEREM_CENTROS else None
    if not centro or not centro["centro"]:
        raise HTTPException(404, CENTRO_NAO_ENCONTRADO)
    return centro, v


def lugar_do_gestor(conn, lugar_id: int, u: dict) -> dict:
    """O lugar que esta pessoa gere: o gestor de abrigo, o próprio abrigo; Regional e admin, só centros. O resto, abrigo
    na visão do Regional inclusive, é 404."""
    if u["role"] == PAPEL:
        return {**abrigo_do_gestor(conn, lugar_id, u), "centro": 0}
    return centro_de(conn, lugar_id, u)[0]


def atribuir(conn, lugar_id: int, regional_id: int):
    """O lugar passa a ser só deste Regional; repetir não muda a data."""
    conn.execute("""INSERT INTO abrigo_regional (abrigo_id, regional_id, atribuido_em) VALUES (?,?,?)
                    ON CONFLICT(abrigo_id) DO UPDATE SET regional_id=excluded.regional_id,
                    atribuido_em=excluded.atribuido_em WHERE abrigo_regional.regional_id != excluded.regional_id""",
                 (lugar_id, regional_id, datetime.now(timezone.utc).isoformat()))


def _item(r) -> dict:
    return {"id": r["id"], "nome": r["nome"], "nome_busca": r["nome_busca"], "grupo": r["grupo"], "unidade": r["unidade"],
            "status": r["status"], "quantidade": r["quantidade"]}


def _necessidades(itens: list[dict]) -> list[dict]:
    """Os itens Urgente ou Precisa."""
    return [x for x in itens if x["status"] in ("urgente", "precisa")]


def resumo_centro(conn, a: dict, v: dict | None, rid: int) -> dict:
    """Lista fechada de campos do centro: sem capacidade, pessoas nem verificação, que centro não tem (ADR 0013). Para
    o admin, que vê todos, sem visão."""
    m = malha.carregar().info(a["municipio_ibge"]) or {}
    itens = [_item(x) for x in conn.execute(SQL_ITENS_DO_ABRIGO, (a["id"],))]
    return {"id": a["id"], "nome": a["nome"], "endereco": a["endereco"], "lat": a["lat"], "lon": a["lon"],
            "municipio_ibge": a["municipio_ibge"], "municipio": m.get("nome"), "uf": a["uf"], "ativo": bool(a["ativo"]),
            "necessidades": _necessidades(itens), "sobras": [x for x in itens if x["status"] == "sobrando"],
            "visao": _visao_para(v, rid) if v else None}


def resumo(conn, a: dict, v: dict, rid: int) -> dict:
    """Lista fechada de campos do abrigo para o Regional: contagem de pessoas, nunca nomes."""
    return {**resumo_centro(conn, a, v, rid), "capacidade": a["capacidade"], "presentes": contar_presentes(conn, a["id"]),
            "tipo": a["tipo"], "sensivel": bool(a["sensivel"]), "verificado": bool(a["verificado"]),
            "verificado_em": a["verificado_em"]}


def sensiveis_para_aprovar(conn) -> dict:
    """Para quem confirma Regional: cada par (Regional confirmado, abrigo sensível ativo ou inativo num município que
    ele cobre), em "pendentes" ou "aprovados"; e, em "sem_regional", o abrigo sensível de município sem Regional
    confirmado (ninguém mais o vê: fica com o nível acima, ADR 0011). Com as necessidades (enquanto não há aprovação,
    só o admin as vê), sem endereço nem ponto. Abrigos com item Urgente primeiro, depois nome do abrigo, depois nome do
    Regional; nos aprovados, os de endereço alterado ainda não conferido vêm antes de todos."""
    m = malha.carregar()
    por_municipio, aprovadas = coberturas(conn), aprovacoes(conn)
    regionais = {x["id"]: dict(x) for x in conn.execute(SQL_REGIONAIS)}
    alterado = enderecos_alterados(conn)
    pendentes, aprovados, sem_regional = [], [], []
    for a in conn.execute(SQL_SENSIVEIS).fetchall():
        cobrem = por_municipio.get(a["municipio_ibge"], set())
        abrigo = {"id": a["id"], "nome": a["nome"], "municipio": (m.info(a["municipio_ibge"]) or {}).get("nome"),
                  "uf": a["uf"], "ativo": bool(a["ativo"])}
        necessidades = _necessidades([_item(x) for x in conn.execute(SQL_ITENS_DO_ABRIGO, (a["id"],))])
        if not cobrem:  # nenhum Regional confirmado no município: fica com o nível acima (ADR 0011)
            sem_regional.append({"abrigo": abrigo, "necessidades": necessidades})
            continue
        for rid in cobrem:
            par = {"regional": regionais[rid], "abrigo": abrigo, "necessidades": necessidades}
            if (rid, a["id"]) in aprovadas:
                aprovados.append({**par, "endereco_alterado_em": alterado.get((rid, a["id"]))})
            else:
                pendentes.append(par)

    def ordem_abrigo(p: dict):
        return (not any(n["status"] == "urgente" for n in p["necessidades"]), normalizar(p["abrigo"]["nome"]),
                p["abrigo"]["id"])

    def ordem(p: dict):
        return (*ordem_abrigo(p), normalizar(p["regional"]["nome"]), p["regional"]["id"])
    return {"pendentes": sorted(pendentes, key=ordem),
            "aprovados": sorted(aprovados, key=lambda p: (p["endereco_alterado_em"] is None, *ordem(p))),
            "sem_regional": sorted(sem_regional, key=ordem_abrigo)}


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    regional = acesso.regional_confirmado()
    confirmador = acesso.exige(*QUEM_CONFIRMA_REGIONAL)

    @r.get("/municipios")
    def busca(q: str = "", u: dict = Depends(regional)):
        return buscar_municipios(q[:80])

    @r.get("/regional/municipios")
    def meus_municipios(u: dict = Depends(regional)):
        conn = db.conectar(cfg)
        try:
            return municipios_do_regional(conn, u["id"])
        finally:
            conn.close()

    @r.put("/regional/municipios")
    def cobrir(d: Cobertura, u: dict = Depends(regional)):
        """Troca a lista inteira de municípios cobertos. Sem aprovação, mas cada inclusão e remoção fica em
        `regional_municipios_log` (quem, qual município, quando), na mesma transação. Tirar um município revoga as
        aprovações de abrigo sensível deste Regional dali (repor o município não as devolve). Com `antes` diferente da
        lista gravada (os códigos que a malha conhece, os mesmos que a tela recebeu), 409 sem gravar nem revogar."""
        m = malha.carregar()
        cods = sorted(set(d.municipios))
        if any(m.info(c) is None for c in cods):
            raise HTTPException(422, "Município desconhecido")
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            antes = {x[0] for x in conn.execute("SELECT municipio_ibge FROM regional_municipios WHERE regional_id=?",
                                                (u["id"],))}
            if d.antes is not None and set(d.antes) != {c for c in antes if m.info(c) is not None}:
                raise HTTPException(409, LISTA_MUDOU)
            agora = datetime.now(timezone.utc).isoformat()
            removidos = sorted(antes - set(cods))
            mudancas = ([(u["id"], c, "incluiu", agora) for c in cods if c not in antes]
                        + [(u["id"], c, "removeu", agora) for c in removidos])
            conn.execute("DELETE FROM regional_municipios WHERE regional_id=?", (u["id"],))
            conn.executemany("INSERT INTO regional_municipios (regional_id, municipio_ibge) VALUES (?,?)",
                             [(u["id"], c) for c in cods])
            conn.executemany("INSERT INTO regional_municipios_log (regional_id, municipio_ibge, acao, em) VALUES (?,?,?,?)",
                             mudancas)
            revogar_municipios(conn, u["id"], removidos, u["id"])
            conn.commit()
            return municipios_do_regional(conn, u["id"])
        finally:
            conn.close()

    @r.get("/regional/mapa")
    def mapa(u: dict = Depends(regional)):
        """Fundo do mapa do painel: os municípios cobertos, os vizinhos e as UFs em volta; a vista (`limites`) que cabe
        a cobertura e os abrigos e centros que o Regional vê (os pontos vêm do painel); e o `fundo`, a caixa até onde a
        malha vai, da qual o mapa não sai. Os dois saem só do que o Regional vê: nenhum abrigo de fora estica a caixa."""
        m = malha.carregar()
        conn = db.conectar(cfg)
        try:
            cods = [x["id"] for x in municipios_do_regional(conn, u["id"])]
            pontos = [(a["lon"], a["lat"]) for a, _ in lugares_visiveis(conn, u["id"]) if a["lat"] is not None]
        finally:
            conn.close()
        # (sul, oeste, norte, leste) de cada município coberto e de cada ponto, com a margem
        caixas = [(s - MARGEM_MAPA, o - MARGEM_MAPA, n + MARGEM_MAPA, l + MARGEM_MAPA)
                  for o, s, l, n in [m.caixa(c) for c in cods] + [(x, y, x, y) for x, y in pontos]]
        if not caixas:
            vazio = {"type": "FeatureCollection", "features": []}
            return {"municipios": vazio, "vizinhos": vazio, "estados": vazio, "limites": None, "fundo": None}
        sul, oeste = min(c[0] for c in caixas), min(c[1] for c in caixas)
        norte, leste = max(c[2] for c in caixas), max(c[3] for c in caixas)
        fundo = fundo_do_mapa(sul, oeste, norte, leste)
        cobertos = set(cods)
        # a malha vem em volta de cada grupo (um só, no caso comum): um abrigo ou município distante soma só a malha
        # em volta dele, não a de todos os municípios entre ele e o resto
        vizinhos: dict[int, dict] = {}
        estados: dict[str, dict] = {}
        for g in grupos_do_mapa(caixas):
            fg = fundo_do_mapa(*g)
            for f in m.na_caixa(*fg)["features"]:
                if f["properties"]["id"] not in cobertos:
                    vizinhos.setdefault(f["properties"]["id"], f)
            for f in m.na_caixa(*fg, ufs=True)["features"]:
                estados.setdefault(f["properties"]["sigla"], f)
        return {"municipios": {"type": "FeatureCollection", "features": [m.feicao(c) for c in cods]},
                "vizinhos": {"type": "FeatureCollection", "features": list(vizinhos.values())},
                "estados": {"type": "FeatureCollection", "features": list(estados.values())},
                "limites": [[sul, oeste], [norte, leste]], "fundo": [[fundo[0], fundo[1]], [fundo[2], fundo[3]]]}

    @r.get("/regional/painel")
    def painel(u: dict = Depends(regional)):
        """Abrigos que este Regional vê, com contagens, necessidades, sobras e o motivo de cada um aparecer; e, numa
        lista à parte, os centros de distribuição."""
        conn = db.conectar(cfg)
        try:
            lugares = lugares_visiveis(conn, u["id"])
            return {"municipios": municipios_do_regional(conn, u["id"]),
                    "abrigos": [resumo(conn, a, v, u["id"]) for a, v in lugares if not a["centro"]],
                    "centros": [resumo_centro(conn, a, v, u["id"]) for a, v in lugares if a["centro"]]}
        finally:
            conn.close()

    @r.post("/regional/abrigos/{abrigo_id}/assumir")
    def assumir(abrigo_id: int, u: dict = Depends(regional)):
        """O abrigo ou centro passa a ser só deste Regional (município dividido ou empate no mais próximo). Só com mais de um
        Regional vendo o abrigo: sozinho não assume, para que quem passar a cobrir o município depois também o veja.
        BEGIN IMMEDIATE: dois Regionais assumindo ao mesmo tempo não ficam os dois com o abrigo."""
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            a, v = lugar_do_regional(conn, abrigo_id, u)
            if len(v["candidatos"]) < 2:
                raise HTTPException(409, f"Só você vê este {'centro' if a['centro'] else 'abrigo'}; não há com quem dividir")
            atribuir(conn, abrigo_id, u["id"])
            conn.commit()
            a, v = lugar_do_regional(conn, abrigo_id, u)
            return (resumo_centro if a["centro"] else resumo)(conn, a, v, u["id"])
        finally:
            conn.close()

    @r.post("/regional/abrigos/{abrigo_id}/verificar")
    def verificar(abrigo_id: int, u: dict = Depends(regional)):
        """A verificação de verdade (ADR 0005): libera a busca em todos os abrigos a partir deste (ADR 0009).
        Verificar de novo não muda a data. Quem verificou fica em `abrigo_verificacoes`."""
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            a, v = abrigo_do_regional(conn, abrigo_id, u)
            if not a["verificado"]:
                agora = datetime.now(timezone.utc).isoformat()
                conn.execute("UPDATE abrigos SET verificado=1, verificado_em=? WHERE id=?", (agora, abrigo_id))
                conn.execute("INSERT INTO abrigo_verificacoes (abrigo_id, regional_id, verificado_em) VALUES (?,?,?)",
                             (abrigo_id, u["id"], agora))
                a, v = abrigo_do_regional(conn, abrigo_id, u)
            conn.commit()
            return resumo(conn, a, v, u["id"])
        finally:
            conn.close()

    @r.get("/admin/sensiveis")
    def sensiveis(u: dict = Depends(confirmador)):
        conn = db.conectar(cfg)
        try:
            return sensiveis_para_aprovar(conn)
        finally:
            conn.close()

    @r.post("/admin/sensiveis/{regional_id}/{abrigo_id}/aprovar")
    def aprovar_sensivel(regional_id: int, abrigo_id: int, u: dict = Depends(confirmador)):
        """O Regional passa a ver o abrigo sensível (com endereço e ponto). Só para Regional confirmado, abrigo sensível
        e município que ele cobre; senão 404. Devolve a lista nova."""
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            a = conn.execute(SQL_MUNICIPIO_SENSIVEL, (abrigo_id,)).fetchone()
            if not a or regional_id not in coberturas(conn).get(a["municipio_ibge"], set()):
                raise HTTPException(404, "Abrigo sensível não encontrado na cobertura deste Regional")
            aprovar(conn, regional_id, abrigo_id, a["municipio_ibge"], u["id"])
            conn.commit()
            return sensiveis_para_aprovar(conn)
        finally:
            conn.close()

    @r.post("/admin/sensiveis/{regional_id}/{abrigo_id}/revogar")
    def revogar_sensivel(regional_id: int, abrigo_id: int, u: dict = Depends(confirmador)):
        """O Regional deixa de ver o abrigo sensível. Sem aprovação → 404. Devolve a lista nova."""
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            if not revogar(conn, [(regional_id, abrigo_id)], u["id"]):
                raise HTTPException(404, "Aprovação não encontrada")
            conn.commit()
            return sensiveis_para_aprovar(conn)
        finally:
            conn.close()

    @r.post("/admin/sensiveis/{regional_id}/{abrigo_id}/conferir")
    def conferir_sensivel(regional_id: int, abrigo_id: int, u: dict = Depends(confirmador)):
        """"Manter aprovação": o admin conferiu a mudança de endereço e o Regional continua vendo o abrigo. Fica no
        registro, e o alerta some até a próxima mudança. Sem aprovação → 404. Devolve a lista nova."""
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            if not conferir(conn, regional_id, abrigo_id, u["id"]):
                raise HTTPException(404, "Aprovação não encontrada")
            conn.commit()
            return sensiveis_para_aprovar(conn)
        finally:
            conn.close()

    return r
