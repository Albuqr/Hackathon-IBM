"""O que a ONG vê dos seus abrigos: contagens, nunca nomes (ADR 0018). Rotas em breve; o passo 0 só liga o módulo à API."""
from fastapi import APIRouter

from .acesso import Acesso
from .config import Config


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    return APIRouter()
