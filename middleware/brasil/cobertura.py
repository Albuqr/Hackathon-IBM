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
from datetime import datetime, timezone
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import cartoes, db, malha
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


class Cobertura(BaseModel):
    municipios: list[int] = Field(max_length=MUNICIPIOS_POR_REGIONAL)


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
    m = malha.carregar()
    cods = [r[0] for r in conn.execute("SELECT municipio_ibge FROM regional_municipios WHERE regional_id=?", (regional_id,))]
    return sorted((_municipio(m.info(c)) for c in cods), key=lambda x: (normalizar(x["nome"]), x["uf"]))


SQL_COBERTOS = (
    "SELECT rm.municipio_ibge, rm.regional_id FROM regional_municipios rm "
    "JOIN regionais r ON r.user_id = rm.regional_id AND r.status = 'confirmado' "
    "JOIN users u ON u.id = rm.regional_id AND u.role = 'gestor_regional'"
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
    """(lugar, visão) de cada abrigo e centro que o Regional `rid` vê, em ordem de nome; `centro` diz qual é qual."""
    por_municipio, aprovados = coberturas(conn), aprovacoes(conn)
    saida = []
    for linha in conn.execute(SQL_LUGARES).fetchall():
        a = dict(linha)
        v = visao(conn, a, por_municipio, aprovados)
        if rid in v["regionais"]:
            saida.append((a, v))
    return saida


def abrigos_visiveis_ids(conn, rid: int) -> list[int]:
    """Ids dos abrigos (sem os centros) que o Regional `rid` vê: o escopo da busca de pessoas (ADR 0017)."""
    return [a["id"] for a, _ in lugares_visiveis(conn, rid) if not a["centro"]]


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


def _item(c: dict, status: str, quantidade: float | None) -> dict:
    return {**{k: c[k] for k in ("id", "nome", "nome_busca", "grupo", "unidade")}, "status": status, "quantidade": quantidade}


def _necessidades(itens: list[dict]) -> list[dict]:
    """Os itens Urgente ou Precisa, os Urgentes primeiro, com o que falta chegar."""
    return [_item(c, s, c["pedida"]) for s in cartoes.PRECISA for c in itens if c["status"] == s]


def _sobras(itens: list[dict]) -> list[dict]:
    """O que o lugar pode ceder, e quanto; Sobrando sem quantidade também aparece."""
    return [_item(c, "sobrando", c["cede"] or None) for c in itens if c["cede"] or c["status"] == "sobrando"]


def cartoes_de(conn, lugares) -> dict[int, list[dict]]:
    """Os itens em uso de cada lugar, de uma vez, para `resumo` e `resumo_centro`."""
    return cartoes.por_lugar(conn, [a["id"] for a in lugares], cartoes.agora())


def resumo_centro(a: dict, v: dict | None, rid: int, itens: list[dict]) -> dict:
    """Lista fechada de campos do centro: sem capacidade, pessoas nem verificação, que centro não tem (ADR 0013). Para
    o admin, que vê todos, sem visão."""
    m = malha.carregar().info(a["municipio_ibge"]) or {}
    return {"id": a["id"], "nome": a["nome"], "endereco": a["endereco"], "lat": a["lat"], "lon": a["lon"],
            "municipio_ibge": a["municipio_ibge"], "municipio": m.get("nome"), "uf": a["uf"], "ativo": bool(a["ativo"]),
            "necessidades": _necessidades(itens), "sobras": _sobras(itens),
            "visao": _visao_para(v, rid) if v else None}


def resumo(conn, a: dict, v: dict, rid: int, itens: list[dict]) -> dict:
    """Lista fechada de campos do abrigo para o Regional: contagem de pessoas, nunca nomes."""
    return {**resumo_centro(a, v, rid, itens), "capacidade": a["capacidade"], "presentes": contar_presentes(conn, a["id"]),
            "tipo": a["tipo"], "sensivel": bool(a["sensivel"]), "verificado": bool(a["verificado"]),
            "verificado_em": a["verificado_em"], "status": cartoes.pior_status(itens)}


def item_do_abrigo(c: dict) -> dict:
    """Lista fechada do item na página do abrigo (ADR 0021): sem consumo nem sugestão e, onde o consumo muda com a saúde
    das pessoas, sem o estoque. Com ele e o que foi pedido dá para calcular quantas têm problema de saúde."""
    return {**{k: c[k] for k in ("id", "nome", "grupo", "unidade", "tipo_item", "status", "contado_em", "precisa_contar", "pedida")},
            "cobertura": cartoes.cobertura(c), "estoque": None if c["extra_saude"] else c["estoque"]}


def sensiveis_para_aprovar(conn) -> dict:
    """Para quem confirma Regional: cada par (Regional confirmado, abrigo sensível ativo ou inativo num município que
    ele cobre), em "pendentes" ou "aprovados". Com as necessidades (enquanto não há aprovação, só o admin as vê), sem
    endereço nem ponto. Abrigos com item Urgente primeiro, depois nome do abrigo, depois nome do Regional; nos
    aprovados, os de endereço alterado ainda não conferido vêm antes de todos."""
    m = malha.carregar()
    por_municipio, aprovadas = coberturas(conn), aprovacoes(conn)
    regionais = {x["id"]: dict(x) for x in conn.execute(SQL_REGIONAIS)}
    alterado = enderecos_alterados(conn)
    pendentes, aprovados = [], []
    sensiveis = conn.execute(SQL_SENSIVEIS).fetchall()
    itens = cartoes_de(conn, sensiveis)
    for a in sensiveis:
        cobrem = por_municipio.get(a["municipio_ibge"], set())
        if not cobrem:
            continue
        abrigo = {"id": a["id"], "nome": a["nome"], "municipio": (m.info(a["municipio_ibge"]) or {}).get("nome"),
                  "uf": a["uf"], "ativo": bool(a["ativo"])}
        necessidades = _necessidades(itens[a["id"]])
        for rid in cobrem:
            par = {"regional": regionais[rid], "abrigo": abrigo, "necessidades": necessidades}
            if (rid, a["id"]) in aprovadas:
                aprovados.append({**par, "endereco_alterado_em": alterado.get((rid, a["id"]))})
            else:
                pendentes.append(par)

    def ordem(p: dict):
        return (not any(n["status"] == "urgente" for n in p["necessidades"]), normalizar(p["abrigo"]["nome"]),
                p["abrigo"]["id"], normalizar(p["regional"]["nome"]), p["regional"]["id"])
    return {"pendentes": sorted(pendentes, key=ordem),
            "aprovados": sorted(aprovados, key=lambda p: (p["endereco_alterado_em"] is None, *ordem(p)))}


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
        aprovações de abrigo sensível deste Regional dali (repor o município não as devolve)."""
        m = malha.carregar()
        cods = sorted(set(d.municipios))
        if any(m.info(c) is None for c in cods):
            raise HTTPException(422, "Município desconhecido")
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            antes = {x[0] for x in conn.execute("SELECT municipio_ibge FROM regional_municipios WHERE regional_id=?",
                                                (u["id"],))}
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
        """Fundo do mapa do painel: só os municípios cobertos e as UFs em volta, e a vista que cabe a cobertura e os
        abrigos e centros que o Regional vê (os pontos vêm do painel)."""
        m = malha.carregar()
        conn = db.conectar(cfg)
        try:
            cods = [x["id"] for x in municipios_do_regional(conn, u["id"])]
            pontos = [(a["lon"], a["lat"]) for a, _ in lugares_visiveis(conn, u["id"]) if a["lat"] is not None]
        finally:
            conn.close()
        caixas = [m.caixa(c) for c in cods] + [(x, y, x, y) for x, y in pontos]
        if not caixas:
            vazio = {"type": "FeatureCollection", "features": []}
            return {"municipios": vazio, "estados": vazio, "limites": None}
        oeste, sul = min(c[0] for c in caixas) - MARGEM_MAPA, min(c[1] for c in caixas) - MARGEM_MAPA
        leste, norte = max(c[2] for c in caixas) + MARGEM_MAPA, max(c[3] for c in caixas) + MARGEM_MAPA
        return {"municipios": {"type": "FeatureCollection", "features": [m.feicao(c) for c in cods]},
                "estados": m.na_caixa(sul, oeste, norte, leste, ufs=True), "limites": [[sul, oeste], [norte, leste]]}

    @r.get("/regional/painel")
    def painel(u: dict = Depends(regional)):
        """Abrigos que este Regional vê, com contagens, necessidades, sobras e o motivo de cada um aparecer; e, numa
        lista à parte, os centros de distribuição."""
        conn = db.conectar(cfg)
        try:
            lugares = lugares_visiveis(conn, u["id"])
            itens = cartoes_de(conn, [a for a, _ in lugares])
            return {"municipios": municipios_do_regional(conn, u["id"]),
                    "abrigos": [resumo(conn, a, v, u["id"], itens[a["id"]]) for a, v in lugares if not a["centro"]],
                    "centros": [resumo_centro(a, v, u["id"], itens[a["id"]]) for a, v in lugares if a["centro"]]}
        finally:
            conn.close()

    @r.get("/regional/abrigos/{abrigo_id}")
    def pagina_do_abrigo(abrigo_id: int, u: dict = Depends(regional)):
        """O abrigo e os itens que ele usa, só leitura. Centro é 404: a página dele é o estoque."""
        conn = db.conectar(cfg)
        try:
            a, v = abrigo_do_regional(conn, abrigo_id, u)
            itens = cartoes_de(conn, [a])[abrigo_id]
            return {**resumo(conn, a, v, u["id"], itens), "itens": [item_do_abrigo(c) for c in itens]}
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
            itens = cartoes_de(conn, [a])[a["id"]]
            return resumo_centro(a, v, u["id"], itens) if a["centro"] else resumo(conn, a, v, u["id"], itens)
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
            return resumo(conn, a, v, u["id"], cartoes_de(conn, [a])[a["id"]])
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
