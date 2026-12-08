"""Segredo da API (ADR 0004).

Quem chama a API (frontend, bot do Telegram, tools do watsonx) manda o cabeçalho X-Crisis-Token.
O token é derivado do SECRET_KEY que já existe no .env, então não há variável nova; o valor bruto
do SECRET_KEY nunca trafega. Falha fechada: sem SECRET_KEY válida (32+ caracteres, diferente do padrão
de desenvolvimento) a API não sobe, a não ser no modo de desenvolvimento (CRISIS_MODO_DEV=1), em que fica
aberta como antes, com aviso na subida.

Uso: python -m middleware.seguranca   → imprime o token, para a conexão das tools no watsonx.
"""
import hashlib
import hmac
import logging
import os

from fastapi.responses import JSONResponse

CABECALHO = "X-Crisis-Token"
PADRAO_DEV = "hktn26-dev-secret"  # o mesmo de frontend/token_api.py
MINIMO = 32
ROTULO = b"crisis-api-v1"
ISENTOS = {("GET", "/"), ("GET", "/brasil/saude")}
SEM_SEGREDO = (
    "SECRET_KEY ausente, com menos de 32 caracteres ou igual ao padrão de desenvolvimento: o serviço não sobe. "
    'Gere uma com: python -c "import secrets; print(secrets.token_hex(32))" e use a mesma na API, no frontend '
    "e no bot. Só no desenvolvimento local: CRISIS_MODO_DEV=1."
)
AVISO_DEV = "Modo de desenvolvimento (CRISIS_MODO_DEV=1): nunca use em produção nem com dados reais."

log = logging.getLogger("crisis.seguranca")


def token(secret_key: str) -> str:
    return hmac.new(secret_key.encode(), ROTULO, hashlib.sha256).hexdigest()


def modo_dev(env=None) -> bool:
    return (os.environ if env is None else env).get("CRISIS_MODO_DEV", "") == "1"


def segredo(env=None) -> str | None:
    """SECRET_KEY válido para proteger a API, ou None se não houver um."""
    valor = (os.environ if env is None else env).get("SECRET_KEY", "")
    return valor if len(valor) >= MINIMO and valor != PADRAO_DEV else None


def cabecalhos(env=None) -> dict:
    """Cabeçalhos que quem chama a API deve mandar ({} quando a proteção está desligada)."""
    s = segredo(env)
    return {CABECALHO: token(s)} if s else {}


def instalar(app):
    """Registra a checagem no app FastAPI. Sem SECRET_KEY válida, só sobe no modo de desenvolvimento."""
    if modo_dev():
        log.warning(AVISO_DEV)
        if segredo() is None:
            log.warning("API sem proteção: sem SECRET_KEY válida, o modo de desenvolvimento deixa a API aberta")
    elif segredo() is None:
        raise SystemExit(SEM_SEGREDO)

    @app.middleware("http")
    async def exigir_token(request, call_next):
        if request.method == "OPTIONS" or (request.method, request.url.path) in ISENTOS:
            return await call_next(request)
        s = segredo()  # relido a cada pedido
        if s is None:
            if modo_dev():
                return await call_next(request)
            return JSONResponse({"detail": "Serviço indisponível: SECRET_KEY inválida"}, status_code=503)
        recebido = request.headers.get(CABECALHO, "")
        if hmac.compare_digest(recebido.encode(), token(s).encode()):
            return await call_next(request)
        return JSONResponse({"detail": "Não autorizado"}, status_code=401)

    return app


if __name__ == "__main__":
    s = segredo()
    if s is None:
        raise SystemExit(SEM_SEGREDO)
    print(token(s))
