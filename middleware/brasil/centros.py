"""Centros de distribuição (ADR 0013).

Um lugar com estoque, status e sobra, sem pessoas: uma linha de `abrigos` marcada em `centros`. Regional confirmado e
admin criam e gerem; o Regional, os da visão dele (cobertura.py), e o admin, todos. O que um Regional cria já nasce
assumido por ele. Nunca é sensível, e a capacidade gravada (1, porque a coluna exige) nunca sai daqui.

Inativo, não manda e não abre pedido; o que já está a caminho chega (a regra fica em pedidos.py).
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, pedidos
from .abrigos import SQL_CENTROS, local
from .acesso import GEREM_CENTROS, PAPEL_REGIONAL, Acesso
from .cobertura import atribuir, cartoes_de, centro_de, coberturas, lugares_visiveis, resumo_centro
from .config import Config

FORA_DA_COBERTURA = "O centro precisa ficar num município que você cobre. Mude o local ou inclua o município na sua cobertura."
ASSUMA_ANTES = "Outro Regional também vê este centro. Para {}, assuma o centro antes, em Minha região."


class DadosCentro(BaseModel):
    nome: str = Field(min_length=2, max_length=200)
    endereco: str = Field("", max_length=300)
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    ativo: bool = True


def _conferir_cobertura(conn, municipio_ibge: int, u: dict):
    if u["role"] == PAPEL_REGIONAL and u["id"] not in coberturas(conn).get(municipio_ibge, set()):
        raise HTTPException(422, FORA_DA_COBERTURA)


def criar(conn, d: DadosCentro, u: dict) -> int:
    """Grava o centro e devolve o id. As duas linhas na mesma transação: se a segunda falha, não sobra um abrigo. Do
    Regional, só em município que ele cobre, e já assumido por ele."""
    lugar = local(d.lat, d.lon)
    conn.execute("BEGIN IMMEDIATE")
    _conferir_cobertura(conn, lugar["municipio_ibge"], u)
    cid = conn.execute(
        """INSERT INTO abrigos (gestor_id, nome, endereco, lat, lon, municipio_ibge, uf, capacidade, tipo, ativo, sensivel)
           VALUES (?,?,?,?,?,?,?,1,'permanente',?,0)""",
        (u["id"], d.nome.strip(), d.endereco.strip(), d.lat, d.lon, lugar["municipio_ibge"], lugar["uf"],
         int(d.ativo))).lastrowid
    conn.execute("INSERT INTO centros (abrigo_id) VALUES (?)", (cid,))
    if u["role"] == PAPEL_REGIONAL:
        atribuir(conn, cid, u["id"])
    conn.commit()
    return cid


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    gerente = acesso.exige_confirmado(*GEREM_CENTROS)

    def resumo_de(conn, centro_id: int, u: dict) -> dict:
        a, v = centro_de(conn, centro_id, u)
        return resumo_centro(a, v, u["id"], cartoes_de(conn, [a])[a["id"]])

    @r.get("/centros")
    def centros(u: dict = Depends(gerente)):
        conn = db.conectar(cfg)
        try:
            if u["role"] == PAPEL_REGIONAL:
                centros = [(a, v) for a, v in lugares_visiveis(conn, u["id"]) if a["centro"]]
            else:
                centros = [(dict(a), None) for a in conn.execute(SQL_CENTROS).fetchall()]
            itens = cartoes_de(conn, [a for a, _ in centros])
            return [resumo_centro(a, v, u["id"], itens[a["id"]]) for a, v in centros]
        finally:
            conn.close()

    @r.get("/centros/municipio")
    def municipio_do_ponto(lat: float, lon: float, u: dict = Depends(gerente)):
        """Para o formulário: mostra o município antes de salvar."""
        return local(lat, lon)

    @r.post("/centros")
    def criar_centro(d: DadosCentro, u: dict = Depends(gerente)):
        conn = db.conectar(cfg)
        try:
            return resumo_de(conn, criar(conn, d, u), u)
        finally:
            conn.close()

    @r.get("/centros/{centro_id}")
    def obter_centro(centro_id: int, u: dict = Depends(gerente)):
        conn = db.conectar(cfg)
        try:
            return resumo_de(conn, centro_id, u)
        finally:
            conn.close()

    @r.put("/centros/{centro_id}")
    def editar_centro(centro_id: int, d: DadosCentro, u: dict = Depends(gerente)):
        """O município só é conferido quando muda: o centro visto como "mais próximo" continua editável. Para mudá-lo, o
        Regional precisa cobrir o novo; o centro fica com quem mudou. Ativar ou desativar refaz os pedidos do centro.
        Se outro Regional também vê o centro, mudar de município e desativar pedem que ele seja assumido antes."""
        lugar = local(d.lat, d.lon)
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            antes, v = centro_de(conn, centro_id, u)
            mudou = lugar["municipio_ibge"] != antes["municipio_ibge"]
            if mudou:
                _conferir_cobertura(conn, lugar["municipio_ibge"], u)
            desativou = bool(antes["ativo"]) and not d.ativo
            if (mudou or desativou) and v and len(v["candidatos"]) > 1 and v["dono"] != u["id"]:
                raise HTTPException(409, ASSUMA_ANTES.format("mudá-lo de município" if mudou else "desativá-lo"))
            conn.execute("UPDATE abrigos SET nome=?, endereco=?, lat=?, lon=?, municipio_ibge=?, uf=?, ativo=? WHERE id=?",
                         (d.nome.strip(), d.endereco.strip(), d.lat, d.lon, lugar["municipio_ibge"], lugar["uf"],
                          int(d.ativo), centro_id))
            if mudou and u["role"] == PAPEL_REGIONAL:
                atribuir(conn, centro_id, u["id"])
            if d.ativo != bool(antes["ativo"]):
                pedidos.refazer(conn, centro_id)
            conn.commit()
            return resumo_de(conn, centro_id, u)
        finally:
            conn.close()

    return r
