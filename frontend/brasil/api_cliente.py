"""Adapter HTTP da API /brasil (ADR 0004).

Todo acesso do frontend do Brasil à API passa por aqui: manda o segredo da API e, quando há
usuário logado, a identidade da sessão assinada em X-Brasil-Usuario. Os testes trocam este adapter por
um falso via app.config["BRASIL_API"].

Falha de rede nunca leva à tela o texto da exceção (host, porta e caminho internos): vai para o log só o método, o
caminho sem a query (que pode ter o nome de uma pessoa buscada, ADR 0006) e o nome da classe da exceção.
"""
import logging

import requests
from urllib3.exceptions import NewConnectionError

from token_api import cabecalhos, identidade

log = logging.getLogger(__name__)

INDISPONIVEL = "Serviço indisponível no momento. Tente de novo."
DEMOROU = "O serviço demorou a responder. Confira antes de repetir."


def _nao_chegou(e: requests.RequestException) -> bool:
    """O pedido com certeza não chegou à API: prazo de conexão, conexão recusada ou nome não resolvido
    (NameResolutionError é subclasse de NewConnectionError). Conexão cortada depois do envio não conta."""
    if isinstance(e, requests.ConnectTimeout):
        return True
    if not isinstance(e, requests.ConnectionError):  # ReadTimeout, ChunkedEncodingError e o resto
        return False
    vistos, fila = set(), [e]
    while fila:
        x = fila.pop()
        if x is None or id(x) in vistos:
            continue
        vistos.add(id(x))
        if isinstance(x, NewConnectionError):
            return True
        fila += [getattr(x, "reason", None), x.__cause__, x.__context__]
        fila += [a for a in getattr(x, "args", ()) if isinstance(a, BaseException)]
    return False


class ApiHttp:
    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def __call__(self, metodo: str, caminho: str, usuario: int | None = None, timeout=30, **kw):
        """Chama a API /brasil; devolve (status, json). Falha de rede vira 503 (o pedido não chegou: pode repetir) ou
        504 (pode ter chegado e gravado: conferir antes de repetir), com mensagem neutra."""
        h = cabecalhos() | (identidade(usuario) if usuario is not None else {})
        sem_query = caminho.split("?", 1)[0]
        try:
            r = requests.request(metodo, f"{self.base}/brasil{caminho}", headers=h, timeout=timeout, **kw)
        except requests.RequestException as e:
            log.warning("API sem resposta: %s %s (%s)", metodo, sem_query, type(e).__name__)
            return (503, {"detail": INDISPONIVEL}) if _nao_chegou(e) else (504, {"detail": DEMOROU})
        try:
            return r.status_code, r.json()
        except ValueError:
            if r.status_code >= 500:
                log.warning("API respondeu %s sem JSON: %s %s", r.status_code, metodo, sem_query)
                return r.status_code, {"detail": INDISPONIVEL}
            return r.status_code, {"detail": f"Resposta inválida da API ({r.status_code})"}

    def arquivo(self, caminho: str, usuario: int, timeout=60, **kw) -> tuple[int, bytes, dict]:
        """Arquivo da API com a identidade de quem pede: (status, corpo, cabeçalhos). Falha de rede vira 503 sem corpo."""
        try:
            r = requests.get(f"{self.base}/brasil{caminho}", headers=cabecalhos() | identidade(usuario), timeout=timeout, **kw)
        except requests.RequestException:
            return 503, b"", {}
        return r.status_code, r.content, r.headers

    def bruto(self, caminho: str, timeout=60) -> bytes | None:
        """Conteúdo cru (malha); None se falhar."""
        try:
            r = requests.get(f"{self.base}/brasil{caminho}", headers=cabecalhos(), timeout=timeout)
            r.raise_for_status()
            return r.content
        except requests.RequestException:
            return None
