"""Segredo da API para quem chama o middleware (cópia mínima de middleware/seguranca.py,
porque a imagem do frontend não leva o pacote middleware). Um teste garante que os dois concordam
sobre o token, a chave válida, o modo de desenvolvimento e as mensagens."""
import hashlib
import hmac
import os

CABECALHO = "X-Crisis-Token"
PADRAO_DEV = "hktn26-dev-secret"
MINIMO = 32
SEM_SEGREDO = (
    "SECRET_KEY ausente, com menos de 32 caracteres ou igual ao padrão de desenvolvimento: o serviço não sobe. "
    'Gere uma com: python -c "import secrets; print(secrets.token_hex(32))" e use a mesma na API, no frontend '
    "e no bot. Só no desenvolvimento local: CRISIS_MODO_DEV=1."
)
AVISO_DEV = "Modo de desenvolvimento (CRISIS_MODO_DEV=1): nunca use em produção nem com dados reais."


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
