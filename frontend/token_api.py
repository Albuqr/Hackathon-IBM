"""Segredo da API para quem chama o middleware (cópia mínima de middleware/seguranca.py,
porque a imagem do frontend não leva o pacote middleware). Um teste garante que os dois concordam
sobre o token, a chave válida, o modo de desenvolvimento e as mensagens."""
import hashlib
import hmac
import os
import time

CABECALHO = "X-Crisis-Token"
PADRAO_DEV = "hktn26-dev-secret"
MINIMO = 32
SEM_SEGREDO = (
    "SECRET_KEY ausente, com menos de 32 caracteres ou igual ao padrão de desenvolvimento: o serviço não sobe. "
    'Gere uma com: python -c "import secrets; print(secrets.token_hex(32))" e use a mesma na API, no frontend '
    "e no bot. Só no desenvolvimento local: CRISIS_MODO_DEV=1."
)
AVISO_DEV = "Modo de desenvolvimento (CRISIS_MODO_DEV=1): nunca use em produção nem com dados reais."

# Identidade do Brasil: só o frontend assina; a API confere em middleware/seguranca.py (ADR 0004, 2026-12-09).
IDENTIDADE = "X-Brasil-Usuario"
PADRAO_DEV_IDENTIDADE = "hktn26-dev-identidade"
ROTULO_IDENTIDADE = b"brasil-identidade-v1"
ROTULO_SESSAO = b"flask-session-v1"  # a mesma chave não serve a dois usos: cada uso tem a sua subchave
VALIDADE_IDENTIDADE = 60  # segundos
SEM_IDENTIDADE = (
    "BRASIL_IDENTIDADE_KEY ausente, com menos de 32 caracteres, igual ao padrão de desenvolvimento ou igual ao SECRET_KEY: "
    "o serviço não sobe. "
    'Gere uma com: python -c "import secrets; print(secrets.token_hex(32))" e use a mesma só na API e no frontend '
    "(nunca no bot). Só no desenvolvimento local: CRISIS_MODO_DEV=1."
)


def modo_dev(env=None) -> bool:
    return (os.environ if env is None else env).get("CRISIS_MODO_DEV", "") == "1"


def segredo(env=None) -> str | None:
    valor = (os.environ if env is None else env).get("SECRET_KEY", "")
    return valor if len(valor) >= MINIMO and valor != PADRAO_DEV else None


def conferir_subida(log) -> None:
    """Na subida do serviço: sem SECRET_KEY válida e fora do modo de desenvolvimento, encerra com SEM_SEGREDO."""
    if modo_dev():
        log.warning(AVISO_DEV)
    elif segredo() is None:
        raise SystemExit(SEM_SEGREDO)


def cabecalhos() -> dict:
    s = segredo()
    if s is None:
        return {}
    return {CABECALHO: hmac.new(s.encode(), b"crisis-api-v1", hashlib.sha256).hexdigest()}


def chave_identidade(env=None) -> str | None:
    env = os.environ if env is None else env
    valor = env.get("BRASIL_IDENTIDADE_KEY", "")
    if len(valor) >= MINIMO and valor not in (PADRAO_DEV_IDENTIDADE, env.get("SECRET_KEY")):  # o bot tem o SECRET_KEY
        return valor
    return PADRAO_DEV_IDENTIDADE if modo_dev(env) else None


def conferir_subida_identidade() -> None:
    """Só o frontend chama (o bot não tem a chave): sem BRASIL_IDENTIDADE_KEY válida, encerra com SEM_IDENTIDADE."""
    if chave_identidade() is None:
        raise SystemExit(SEM_IDENTIDADE)


def chave_sessao(env=None) -> str:
    """Chave do cookie de sessão do Flask, derivada da BRASIL_IDENTIDADE_KEY com rótulo próprio."""
    return hmac.new(chave_identidade(env).encode(), ROTULO_SESSAO, hashlib.sha256).hexdigest()


def identidade(uid: int, agora: float | None = None) -> dict:
    """Cabeçalho X-Brasil-Usuario assinado, "<id>.<expira>.<hmac>", válido por VALIDADE_IDENTIDADE segundos."""
    expira = int(time.time() if agora is None else agora) + VALIDADE_IDENTIDADE
    subchave = hmac.new(chave_identidade().encode(), ROTULO_IDENTIDADE, hashlib.sha256).digest()
    assinatura = hmac.new(subchave, f"{int(uid)}|{expira}".encode(), hashlib.sha256).hexdigest()
    return {IDENTIDADE: f"{int(uid)}.{expira}.{assinatura}"}
