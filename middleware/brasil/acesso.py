"""Quem está chamando a API do Brasil (ADR 0004, FR-024).

O frontend encaminha a identidade da sessão no cabeçalho X-Brasil-Usuario, assinada com a
BRASIL_IDENTIDADE_KEY e válida por 60 s ("<id>.<expira>.<hmac>"); a chamada só chega aqui com o segredo da API
(middleware/seguranca.py). O papel vem do brasil.db, nunca do corpo. O valor do cabeçalho nunca vai para o log.
"""
from fastapi import Depends, Header, HTTPException

from middleware.seguranca import chave_identidade, conferir_identidade

from . import db
from .config import Config

CABECALHO = "X-Brasil-Usuario"
# Quem confirma um Gestor Regional (ADR 0010). Na fatia 3 passa a ser o Gestor de Área: só esta linha muda
# (e a linha correspondente da POLITICA do encaminhador, que um teste do frontend compara com esta).
QUEM_CONFIRMA_REGIONAL = ("admin",)


class Acesso:
    def __init__(self, cfg: Config):
        self.cfg = cfg

        def identidade(x_brasil_usuario: str | None = Header(None)) -> dict:
            if x_brasil_usuario is None:
                raise HTTPException(401, "Entre para continuar")
            chave = chave_identidade()  # relida a cada pedido, como o SECRET_KEY
            if chave is None:
                raise HTTPException(503, "Serviço indisponível: BRASIL_IDENTIDADE_KEY inválida")
            uid = conferir_identidade(x_brasil_usuario, chave)
            if uid is None:
                raise HTTPException(401, "Identidade inválida ou expirada; entre de novo")
            conn = db.conectar(cfg)
            try:
                u = conn.execute("SELECT id, role FROM users WHERE id=?", (uid,)).fetchone()
            finally:
                conn.close()
            if not u:
                raise HTTPException(401, "Usuário desconhecido")
            return dict(u)

        self.identidade = identidade

    def exige(self, *papeis: str):
        """Dependência: usuário identificado e, se dados, com um destes papéis."""
        def dep(u: dict = Depends(self.identidade)) -> dict:
            if papeis and u["role"] not in papeis:
                raise HTTPException(403, "Seu perfil não pode fazer isto")
            return u
        return dep

    @staticmethod
    def proprio(u: dict, uid: int):
        """Só o próprio usuário (ou o admin) acessa dados deste uid."""
        if u["id"] != uid and u["role"] != "admin":
            raise HTTPException(403, "Estes dados são de outro usuário")
