"""Busca de pessoas por nome para o Gestor Regional (ADR 0017, emenda à 0008).

Só o Regional confirmado, só nos abrigos que o painel dele mostra (a visão é recalculada a cada busca; sensível só com
aprovação). Nome e sobrenome: cada palavra que conta (2+ letras, fora de, da, do, dos, das, e) precisa ser palavra inteira
do nome da pessoa, em qualquer ordem. Até 10 resultados e 30 buscas por hora (429); toda busca válida é gravada no
registro de buscas do `abrigados.py` (SQL_LOG_BUSCA) e os abrigos que apareceram em `buscas_abrigados_resultados`, na mesma transação.
Nunca sai nome da mãe, CPF, endereço nem total. Fora da visão responde igual a "ninguém". Nada aqui imprime ou loga nomes.
"""
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import db, malha
from .abrigados import JANELA_BUSCAS, SQL_BUSCAS_RECENTES, SQL_LOG_BUSCA, nome_busca
from .acesso import Acesso
from .config import Config
from .cobertura import abrigos_visiveis_ids

PARTICULAS = {"de", "da", "do", "dos", "das", "e"}
MAX_PALAVRAS = 6
LIMITE_RESULTADOS = 10
BUSCAS_POR_HORA = 30
MAX_NOME = 200
MIN_LETRAS = 2
AVISO_SENSIVEL = "Abrigo de proteção: não informe o local a quem procura."
NOME_INCOMPLETO = ("Digite nome e sobrenome: pelo menos duas palavras de 2 letras ou mais, "
                   "sem contar de, da, do, dos, das e e.")
MUITAS_BUSCAS = "Você fez muitas buscas. Tente de novo em até uma hora."

# Seis condições fixas, escritas por extenso: o que sobra recebe '%'. Nenhum texto do usuário entra no SQL, só parâmetros.
SQL_BUSCA = (
    "SELECT p.nome, a.nome AS abrigo_nome, a.municipio_ibge, a.uf, a.sensivel, a.id AS abrigo_id "
    "FROM abrigados p JOIN vista_abrigos a ON a.id = p.abrigo_id "
    "WHERE p.saida_em IS NULL "
    "AND p.abrigo_id IN (SELECT value FROM json_each(?)) "
    "AND (' ' || p.nome_busca || ' ') LIKE ? ESCAPE '\\' "
    "AND (' ' || p.nome_busca || ' ') LIKE ? ESCAPE '\\' "
    "AND (' ' || p.nome_busca || ' ') LIKE ? ESCAPE '\\' "
    "AND (' ' || p.nome_busca || ' ') LIKE ? ESCAPE '\\' "
    "AND (' ' || p.nome_busca || ' ') LIKE ? ESCAPE '\\' "
    "AND (' ' || p.nome_busca || ' ') LIKE ? ESCAPE '\\' "
    "ORDER BY p.nome_busca, p.id LIMIT ?"
)
SQL_GRAVA_RESULTADO = "INSERT INTO buscas_abrigados_resultados (busca_id, abrigo_id) VALUES (?, ?)"


def palavras_busca(termo: str) -> list[str]:
    """As palavras que contam do termo: normalizado, 2+ letras, fora das partículas, sem repetir, até MAX_PALAVRAS."""
    vistas = dict.fromkeys(p for p in nome_busca(termo).split() if len(p) >= MIN_LETRAS and p not in PARTICULAS)
    return list(vistas)[:MAX_PALAVRAS]


def pode_buscar_pessoa(termo: str) -> bool:
    """Exige 2 ou mais palavras diferentes que contam (antes do corte em MAX_PALAVRAS)."""
    return len({p for p in nome_busca(termo).split() if len(p) >= MIN_LETRAS and p not in PARTICULAS}) >= 2


def padrao(palavra: str) -> str:
    """Padrão LIKE de palavra inteira: entre espaços, com `\\`, `%` e `_` escapados."""
    return "% " + palavra.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + " %"


class Busca(BaseModel):
    # no corpo do POST, não na URL: a URL vai para o log de acesso do servidor (ADR 0008)
    nome: str


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    regional = acesso.regional_confirmado()

    @r.post("/regional/busca")
    def buscar_pessoas(d: Busca, u: dict = Depends(regional)):
        if len(d.nome) > MAX_NOME:
            raise HTTPException(422, f"Digite no máximo {MAX_NOME} caracteres do nome")
        if not pode_buscar_pessoa(d.nome):
            raise HTTPException(422, NOME_INCOMPLETO)
        termo = nome_busca(d.nome)
        palavras = palavras_busca(termo)
        padroes = [padrao(p) for p in palavras] + ["%"] * (MAX_PALAVRAS - len(palavras))
        conn = db.conectar(cfg)
        try:
            # contagem, escopo, consulta e registro numa só transação com escrita reservada: duas buscas simultâneas
            # do mesmo Regional não passam juntas do limite, e uma aprovação revogada em paralelo não vale
            conn.execute("BEGIN IMMEDIATE")
            agora = datetime.now(timezone.utc)
            desde = (agora - JANELA_BUSCAS).isoformat(timespec="seconds")
            if conn.execute(SQL_BUSCAS_RECENTES, (u["id"], desde)).fetchone()[0] >= BUSCAS_POR_HORA:
                raise HTTPException(429, MUITAS_BUSCAS)
            escopo = json.dumps(abrigos_visiveis_ids(conn, u["id"]))
            achados = conn.execute(SQL_BUSCA, (escopo, *padroes, LIMITE_RESULTADOS)).fetchall()
            busca_id = conn.execute(SQL_LOG_BUSCA, (u["id"], termo, agora.isoformat(timespec="seconds"),
                                                    len(achados))).lastrowid
            conn.executemany(SQL_GRAVA_RESULTADO, [(busca_id, i) for i in dict.fromkeys(x["abrigo_id"] for x in achados)])
            conn.commit()
        finally:
            conn.close()
        resultados = []
        for x in achados:
            info = malha.carregar().info(x["municipio_ibge"]) if x["municipio_ibge"] else None
            item = {"nome": x["nome"], "abrigo": {"nome": x["abrigo_nome"], "municipio": info["nome"] if info else None,
                                                  "uf": x["uf"]},
                    "sensivel": bool(x["sensivel"])}
            if x["sensivel"]:
                item["aviso"] = AVISO_SENSIVEL
            resultados.append(item)
        return {"resultados": resultados, "limite": LIMITE_RESULTADOS}

    return r
