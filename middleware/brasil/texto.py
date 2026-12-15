"""Normalização de nomes, sem depender de outro módulo do Brasil."""
import re
import unicodedata


def normalizar(nome: str) -> str:
    """Sem acento, minúsculo, sem pontuação, espaços simples. É o `nome_busca` (único na tabela)."""
    s = unicodedata.normalize("NFKD", nome or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())
