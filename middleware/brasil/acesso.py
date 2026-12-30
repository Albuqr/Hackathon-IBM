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
# Quem confirma um Gestor Regional (ADR 0010) e cadastra os gestores (ADR 0025). Na fatia 3 passa a ser o Gestor de Área: só esta linha muda
# (e a linha correspondente da POLITICA do encaminhador, que um teste do frontend compara com esta).
QUEM_CONFIRMA_REGIONAL = ("admin",)
PAPEL_REGIONAL = "gestor_regional"
PENDENTE_MSG = "Cadastro de Regional em análise"
GEREM_CENTROS = (PAPEL_REGIONAL, "admin")  # centros de distribuição (ADR 0013)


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

        def sem_regional_pendente(x_brasil_usuario: str | None = Header(None)) -> None:
            """Rotas abertas sem identidade (só o segredo da API) continuam abertas. Com identidade, um Gestor
            Regional ainda não confirmado recebe 403: até a confirmação ele só vê o próprio status (ADR 0010)."""
            if x_brasil_usuario is None:
                return
            u = identidade(x_brasil_usuario)
            if u["role"] == PAPEL_REGIONAL and not regional_confirmado(cfg, u["id"]):
                raise HTTPException(403, PENDENTE_MSG)

        self.identidade = identidade
        self.sem_regional_pendente = sem_regional_pendente

    def exige(self, *papeis: str):
        """Dependência: usuário identificado e, se dados, com um destes papéis."""
        def dep(u: dict = Depends(self.identidade)) -> dict:
            if papeis and u["role"] not in papeis:
                raise HTTPException(403, "Seu perfil não pode fazer isto")
            return u
        dep.papeis = papeis  # lida pelo teste de escopo, que gera a lista de rotas por papel a partir do router
        return dep

    def exige_confirmado(self, *papeis: str):
        """Dependência: um destes papéis; o Gestor Regional, só com o cadastro confirmado (pendente: 403, ADR 0010)."""
        com_papel = self.exige(*papeis)

        def dep(u: dict = Depends(com_papel)) -> dict:
            if u["role"] == PAPEL_REGIONAL and not regional_confirmado(self.cfg, u["id"]):
                raise HTTPException(403, PENDENTE_MSG)
            return u
        return dep

    def regional_confirmado(self):
        """Dependência: Gestor Regional com o cadastro confirmado."""
        return self.exige_confirmado(PAPEL_REGIONAL)

    @staticmethod
    def proprio(u: dict, uid: int):
        """Só o próprio usuário (ou o admin) acessa dados deste uid."""
        if u["id"] != uid and u["role"] != "admin":
            raise HTTPException(403, "Estes dados são de outro usuário")


def regional_confirmado(cfg: Config, uid: int) -> bool:
    """O papel sozinho não basta: o Regional precisa da linha em `regionais` com status confirmado (ADR 0010)."""
    conn = db.conectar(cfg)
    try:
        return conn.execute("SELECT 1 FROM regionais WHERE user_id=? AND status='confirmado'", (uid,)).fetchone() is not None
    finally:
        conn.close()
