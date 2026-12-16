"""Ingestão por orquestrador externo: POST /brasil/eventos (item 14 do BACKLOG, ADR 0004).

Quem grava é uma máquina (o watsonx hoje, qualquer orquestrador externo amanhã), não uma pessoa: em vez de papel de
usuário, a rota exige o token próprio da ingestão, BRASIL_INGESTAO_TOKEN, no cabeçalho X-Brasil-Ingestao, além do
X-Crisis-Token de toda a API. Sem o token configurado, a rota responde 503. O valor do cabeçalho nunca vai para o log.

O corpo é validado por EventoExterno: um item inválido derruba o envio inteiro com 422. Campos desconhecidos são
ignorados; o log só registra quantos. A verificação é decidida aqui: notícia entra sempre como não verificada (teto 3
em ingestao._gravar). Evento sem expira_em recebe a validade da fonte, para nada ficar no mapa para sempre.
"""
import hmac
import logging
import os
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from middleware.seguranca import token as token_da_api

from . import noticias
from .ingestao import FONTES_BR, FONTES_GLOBAIS, QUEIMADA_SEM_FOCO, iso, utc

CABECALHO = "X-Brasil-Ingestao"
MINIMO = 32
MAXIMO_EVENTOS = 5000
# Validade de um evento externo sem expira_em, contada de visto_em: ajuste aqui (ADR 0004, item 14).
# inpe e noticias usam as constantes da ingestão interna. As outras não têm validade na ingestão interna (saem
# quando somem da coleta seguinte); 24 h aprovado pelo João em 2026-12-09.
VALIDADE_POR_FONTE = {
    "inpe": QUEIMADA_SEM_FOCO,      # 48 h sem foco, como em ingestao._gravar
    "noticias": noticias.VALIDADE,  # 7 dias, como na coleta de notícias
    "inmet": timedelta(hours=24),
    "cemaden": timedelta(hours=24),
    "defesacivil": timedelta(hours=24),
    "rios": timedelta(hours=24),
    "emergencias": timedelta(days=30),  # como em tools/br_emergencias.py
    "sismos": timedelta(days=30),
    "secas": timedelta(days=30),
    "infodengue": timedelta(days=21),
    "usgs": timedelta(hours=24),
    "gdacs": timedelta(hours=24),
    "eonet": timedelta(hours=24),
    "reliefweb": timedelta(hours=24),
    "gdelt": timedelta(hours=24),
}

log = logging.getLogger("crisis.brasil.ingestao_externa")

Texto = Annotated[str, Field(max_length=300)]
CodigoIbge = Annotated[int, Field(ge=1_000_000, le=9_999_999)]


class EventoExterno(BaseModel):
    model_config = ConfigDict(extra="allow")  # campo desconhecido não derruba o envio; só é contado e descartado

    id: Annotated[str, Field(min_length=1, max_length=200)]
    lat: Annotated[float, Field(ge=-90, le=90)]
    lon: Annotated[float, Field(ge=-180, le=180)]
    source: Literal[FONTES_BR + FONTES_GLOBAIS]
    title: Texto | None = None
    severity: Annotated[float, Field(ge=0, le=5)] | None = None
    urgency: Annotated[str, Field(max_length=40)] | None = None
    crisis_type: Annotated[str, Field(max_length=40)] | None = None
    people_affected: Annotated[int, Field(ge=0)] | None = None
    municipio_ibge: CodigoIbge | None = None
    municipios_afetados: Annotated[list[CodigoIbge], Field(max_length=1000)] | None = None
    link_fonte: Annotated[str, Field(max_length=2000)] | None = None
    visto_em: datetime | None = None
    expira_em: datetime | None = None
    verificacao: Literal["nao_verificada"] | None = None  # aceito para não quebrar o agente; o servidor decide


Eventos = Annotated[list[EventoExterno], Field(max_length=MAXIMO_EVENTOS)]


def token_configurado(env=None) -> str | None:
    """BRASIL_INGESTAO_TOKEN válido: 32+ caracteres e diferente das outras chaves e do X-Crisis-Token. Senão None."""
    env = os.environ if env is None else env
    valor = env.get("BRASIL_INGESTAO_TOKEN", "")
    segredo = env.get("SECRET_KEY")
    outras = {segredo, env.get("BRASIL_IDENTIDADE_KEY"), token_da_api(segredo) if segredo else None}  # o bot tem esses
    return valor if len(valor) >= MINIMO and valor not in outras else None


def exige_token(x_brasil_ingestao: str | None = Header(None)) -> None:
    """Dependência da rota: token da ingestão conferido com compare_digest, relido a cada pedido."""
    esperado = token_configurado()
    if esperado is None:
        raise HTTPException(503, "Ingestão externa desligada: BRASIL_INGESTAO_TOKEN ausente ou inválido")
    if x_brasil_ingestao is None or not hmac.compare_digest(x_brasil_ingestao.encode(), esperado.encode()):
        raise HTTPException(401, "Token da ingestão ausente ou inválido")


def preparar(eventos: list[EventoExterno], agora: datetime) -> dict[str, list[dict]]:
    """Eventos validados → {fonte: [evento como a ingestão grava]}, com verificação e validade decididas aqui."""
    por_fonte: dict[str, list[dict]] = {}
    ignorados = 0
    for e in eventos:
        ignorados += len(e.model_extra or {})
        ev = e.model_dump(exclude_none=True, exclude=set(e.model_extra or {}))
        ev.pop("verificacao", None)
        if ev["source"] == "noticias":
            ev["verificacao"] = "nao_verificada"
        visto = min(utc(ev.get("visto_em"), agora), agora)  # visto no futuro não estende a validade
        ev["visto_em"] = iso(visto)
        if "expira_em" in ev:
            ev["expira_em"] = iso(utc(ev["expira_em"], agora))
        else:
            ev["expira_em"] = iso(visto + VALIDADE_POR_FONTE[ev["source"]])
        por_fonte.setdefault(ev["source"], []).append(ev)
    log.info("ingestão externa: %d eventos, %d campos ignorados", len(eventos), ignorados)
    return por_fonte
