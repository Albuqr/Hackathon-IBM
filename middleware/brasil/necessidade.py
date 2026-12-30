"""A conta da cobertura (ADR 0019): quanto um lugar consome, para quantos dias o estoque dá e quanto falta pedir.

Módulo puro: recebe números e a hora, sem banco e sem relógio próprio. Quem chama passa datas com fuso.
Devolve None quando não há conta possível (sem taxa, nunca contado, ninguém registrado, só pedido): vale o status
marcado à mão.
"""
import math
from dataclasses import dataclass
from datetime import datetime

GRAVIDADE = ("urgente", "precisa", "ok", "sobrando")  # do pior para o melhor
# limites do status: (Urgente abaixo de, Precisa abaixo de, OK até, inclusive)
DIAS = (1, 3, 7)
PARTE = (0.8, 1, 1.2)  # parte das pessoas com o item
SEGUNDOS_DO_DIA = 86400


@dataclass(frozen=True)
class Regra:
    """O tipo do item e a taxa que vale no lugar: a do abrigo, se ele mudou, ou a de fábrica (`itens_tipo`)."""
    tipo: str  # consumo_dia, por_pessoa ou so_pedido
    base: str | None  # pessoa, ou abrigo (combustível: a taxa é o consumo do lugar inteiro)
    taxa: float | None
    extra_saude: float = 0  # a mais para quem tem problema de saúde ou é gestante
    margem: float = 0  # só no consumo por dia


@dataclass(frozen=True)
class Estadia:
    entrada: datetime
    saida: datetime | None
    extra: bool = False  # saúde ou gestante, uma vez só para quem é os dois


@dataclass(frozen=True)
class Conta:
    status: str
    dias: float | None  # só no consumo por dia
    parte: float | None  # só no item por pessoa: 0.8 = 80% das pessoas com o item
    alvo: float  # 7 dias, ou um por pessoa
    sugestao: int  # quanto pedir para chegar ao alvo; 0 quando não falta


def _redondo(x: float) -> float:
    """Tira o ruído da conta com decimais: 3 dias exatos não viram 2,9999999 dias e "Precisa"."""
    return round(x, 6)


def um_decimal(x: float) -> float:
    """Para a tela, sempre para baixo: 0,97 dia é "0,9 dia", nunca "1 dia" num item Urgente."""
    return math.floor(_redondo(x * 10)) / 10


def consumo_dia(regra: Regra, presentes: int, com_extra: int) -> float | None:
    if regra.tipo != "consumo_dia" or regra.taxa is None:
        return None
    por_dia = regra.taxa if regra.base == "abrigo" else presentes * regra.taxa + com_extra * regra.extra_saude
    return por_dia * (1 + regra.margem)


def estimar(regra: Regra, estoque: float, desde: datetime, agora: datetime, estadias: list[Estadia]) -> float:
    """O que resta do estoque de `desde`: cada pessoa só consome enquanto está no abrigo. Nunca menos que zero."""
    if regra.tipo != "consumo_dia" or regra.taxa is None:
        return estoque

    def dias_entre(inicio: datetime, fim: datetime) -> float:
        return max(0.0, (min(fim, agora) - max(inicio, desde)).total_seconds() / SEGUNDOS_DO_DIA)

    if regra.base == "abrigo":
        gasto = dias_entre(desde, agora) * regra.taxa
    else:
        gasto = sum(dias_entre(e.entrada, e.saida or agora) * (regra.taxa + (regra.extra_saude if e.extra else 0))
                    for e in estadias)
    return max(0.0, estoque - gasto * (1 + regra.margem))


def _status(valor: float, limites: tuple) -> str:
    urgente, precisa, ok = limites
    return "urgente" if valor < urgente else "precisa" if valor < precisa else "ok" if valor <= ok else "sobrando"


def _para_cima(falta: float) -> int:
    inteiro = math.ceil(_redondo(max(0.0, falta)))
    return inteiro if inteiro < 100 else math.ceil(inteiro / 10) * 10


def calcular(regra: Regra, estoque: float | None, presentes: int, com_extra: int, vindo: float = 0) -> Conta | None:
    """`estoque` já estimado para agora; `vindo` é o que aguarda saída ou está a caminho."""
    if estoque is None or regra.taxa is None or regra.tipo == "so_pedido":
        return None
    por_dia = regra.tipo == "consumo_dia"
    unidade = consumo_dia(regra, presentes, com_extra) if por_dia else presentes * regra.taxa
    if not unidade:
        return None
    valor = _redondo(estoque / unidade)
    status = _status(valor, DIAS if por_dia else PARTE)
    alvo = unidade * DIAS[2] if por_dia else unidade
    sugestao = _para_cima(alvo - estoque - vindo) if status in ("urgente", "precisa") else 0
    return Conta(status, valor if por_dia else None, None if por_dia else valor, alvo, sugestao)


def excedente(regra: Regra, estoque: float, conta: Conta) -> float:
    """O que passa da própria reserva: 7 dias, ou 120% das pessoas (P6), em unidades inteiras no item por pessoa. Só isso
    pode ir para outro lugar."""
    if regra.tipo == "consumo_dia":
        return max(0.0, estoque - conta.alvo)
    return max(0, math.floor(_redondo(estoque - conta.alvo * PARTE[2])))


def pior(calculado: str | None, marcado: str | None) -> str | None:
    """O status que vale: o gestor pode aumentar a urgência, nunca baixar."""
    return min((s for s in (calculado, marcado) if s), key=GRAVIDADE.index, default=None)
