"""Evita deriva: toda variável CRISIS_* e BRASIL_* lida no código precisa estar no .env.example."""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def test_variaveis_crisis_estao_no_env_example():
    exemplo = (RAIZ / ".env.example").read_text(encoding="utf-8")
    usadas = set()
    for arq in (RAIZ / "middleware").glob("*.py"):
        usadas |= set(re.findall(r"\"(CRISIS_[A-Z_]+)\"", arq.read_text(encoding="utf-8")))
    assert usadas, "nenhuma variável CRISIS_* encontrada (regex quebrou?)"
    faltando = [v for v in sorted(usadas) if not re.search(rf"^{v}=", exemplo, re.M)]
    assert not faltando, f"faltam no .env.example: {faltando}"


# Nomes BRASIL_* entre aspas que não são variável de ambiente.
NAO_SAO_ENV = {"BRASIL_API"}  # chave do app.config do Flask (frontend/brasil), não lida do ambiente


def test_variaveis_brasil_estao_no_env_example():
    exemplo = (RAIZ / ".env.example").read_text(encoding="utf-8")
    arquivos = [*(RAIZ / "middleware" / "brasil").rglob("*.py"), *(RAIZ / "frontend" / "brasil").glob("*.py")]
    usadas = set()
    for arq in arquivos:
        if "tests" in arq.parts:
            continue
        usadas |= set(re.findall(r"\"(BRASIL_[A-Z_]+)\"", arq.read_text(encoding="utf-8")))
    usadas -= NAO_SAO_ENV
    assert usadas, "nenhuma variável BRASIL_* encontrada (regex quebrou?)"
    faltando = [v for v in sorted(usadas) if not re.search(rf"^{v}=", exemplo, re.M)]
    assert not faltando, f"faltam no .env.example: {faltando}"


def test_reliefweb_appname_esta_no_env_example():
    exemplo = (RAIZ / ".env.example").read_text(encoding="utf-8")
    assert "RELIEFWEB_APPNAME" in (RAIZ / "tools" / "fetch_reliefweb.py").read_text(encoding="utf-8")
    assert re.search(r"^RELIEFWEB_APPNAME=", exemplo, re.M)
