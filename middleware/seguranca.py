"""Segredo da API (ADR 0004).

Quem chama a API (frontend, bot do Telegram, tools do watsonx) manda o cabeçalho X-Crisis-Token.
O token é derivado do SECRET_KEY que já existe no .env, então não há variável nova; o valor bruto
do SECRET_KEY nunca trafega. Falha fechada: sem SECRET_KEY válida (32+ caracteres, diferente do padrão
de desenvolvimento) a API não sobe, a não ser no modo de desenvolvimento (CRISIS_MODO_DEV=1), em que fica
aberta como antes, com aviso na subida.

A identidade do Brasil (X-Brasil-Usuario) é assinada pelo frontend com a BRASIL_IDENTIDADE_KEY, que o bot não tem;
aqui só se confere. Sem essa chave válida, a API também não sobe fora do modo de desenvolvimento.

Uso: python -m middleware.seguranca   → imprime o token, para a conexão das tools no watsonx.
"""
import hashlib
import hmac
import logging
import os
import re
import time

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

# Identidade do Brasil (X-Brasil-Usuario): só o frontend assina, a API confere (ADR 0004, atualização 2026-12-09).
PADRAO_DEV_IDENTIDADE = "hktn26-dev-identidade"  # o mesmo de frontend/token_api.py
ROTULO_IDENTIDADE = b"brasil-identidade-v1"
VALIDADE_IDENTIDADE = 60  # segundos
FOLGA_RELOGIO = 60  # segundos aceitos de relógio adiantado no frontend
NUMERO = re.compile(r"[1-9][0-9]{0,17}", re.ASCII)  # forma única (sem zero à esquerda) e curta: int() nunca estoura
SEM_IDENTIDADE = (
    "BRASIL_IDENTIDADE_KEY ausente, com menos de 32 caracteres, igual ao padrão de desenvolvimento ou igual ao SECRET_KEY: "
    "o serviço não sobe. "
    'Gere uma com: python -c "import secrets; print(secrets.token_hex(32))" e use a mesma só na API e no frontend '
    "(nunca no bot). Só no desenvolvimento local: CRISIS_MODO_DEV=1."
)

log = logging.getLogger("crisis.seguranca")


def token(secret_key: str) -> str:
    return hmac.new(secret_key.encode(), ROTULO, hashlib.sha256).hexdigest()


def modo_dev(env=None) -> bool:
    return (os.environ if env is None else env).get("CRISIS_MODO_DEV", "") == "1"


def segredo(env=None) -> str | None:
    """SECRET_KEY válido para proteger a API, ou None se não houver um."""
    valor = (os.environ if env is None else env).get("SECRET_KEY", "")
    return valor if len(valor) >= MINIMO and valor != PADRAO_DEV else None


def chave_identidade(env=None) -> str | None:
    """Chave que assina a identidade do Brasil (BRASIL_IDENTIDADE_KEY): a válida, a de desenvolvimento ou None."""
    env = os.environ if env is None else env
    valor = env.get("BRASIL_IDENTIDADE_KEY", "")
    if len(valor) >= MINIMO and valor not in (PADRAO_DEV_IDENTIDADE, env.get("SECRET_KEY")):  # o bot tem o SECRET_KEY
        return valor
    return PADRAO_DEV_IDENTIDADE if modo_dev(env) else None


def _assinatura(chave: str, uid: int, expira: int) -> str:
    subchave = hmac.new(chave.encode(), ROTULO_IDENTIDADE, hashlib.sha256).digest()
    return hmac.new(subchave, f"{uid}|{expira}".encode(), hashlib.sha256).hexdigest()


def conferir_identidade(valor: str, chave: str, agora: float | None = None) -> int | None:
    """Id do usuário se `valor` ("<id>.<expira>.<hmac>") foi assinado com `chave` e ainda vale; senão None."""
    partes = valor.split(".")
    if len(partes) != 3 or not (NUMERO.fullmatch(partes[0]) and NUMERO.fullmatch(partes[1])):
        return None
    uid, expira = int(partes[0]), int(partes[1])
    if not hmac.compare_digest(partes[2].encode(), _assinatura(chave, uid, expira).encode()):
        return None
    agora = time.time() if agora is None else agora
    if not agora <= expira <= agora + VALIDADE_IDENTIDADE + FOLGA_RELOGIO:
        return None
    return uid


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
    if chave_identidade() is None:
        raise SystemExit(SEM_IDENTIDADE)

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
