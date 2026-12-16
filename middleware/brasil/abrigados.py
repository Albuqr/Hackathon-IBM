"""Pessoas abrigadas (ADR 0006).

Só o gestor de abrigo usa estas rotas, e só nos próprios abrigos (abrigo de outro gestor → 404).
Nome, nome da mãe e CPF nunca saem para voluntário, ONG, admin, mapa ou log: nada aqui imprime ou loga pessoas.

Busca por nome a partir de um abrigo do gestor (ADR 0009): se esse abrigo estiver verificado, procura em todos os
abrigos; senão, só nele.
Abrigo sensível (de proteção: mulheres, crianças...) só aparece na busca do próprio gestor (ADR 0008).
De outros abrigos a busca devolve só o nome e o caminho de contato, e só de quem não saiu; CPF, datas e abrigo
só aparecem para gente dos próprios abrigos. Em outros abrigos só se busca por nome e sobrenome (2+ palavras de 2+ letras), até 10 resultados e 30 buscas
por hora por gestor (429 além disso). Toda busca entre abrigos é gravada em `buscas_abrigados_log`
(quem, o quê, quando, quantos resultados), que nenhuma rota expõe.
"""
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, malha
from .abrigos import PAPEL, abrigo_do_gestor
from .acesso import Acesso
from .config import Config

NECESSIDADES = ("idoso", "deficiencia", "saude", "gestante")
LIMITE_BUSCA = 50  # até 50 dos próprios abrigos
LIMITE_BUSCA_OUTROS = 10  # e até 10 de outros: buscar gente de outro abrigo é raro e sensível (ADR 0008)
BUSCAS_OUTROS_POR_HORA = 30  # por gestor, contadas no registro de buscas
JANELA_BUSCAS = timedelta(hours=1)
MIN_PALAVRAS_OUTROS = 2  # nome e sobrenome...
MIN_LETRAS_PALAVRA = 2  # ...de pelo menos 2 letras cada
AVISO_NOME_COMPLETO = "Para buscar em outros abrigos, digite nome e sobrenome (pelo menos duas palavras de 2 letras ou mais)."
MUITAS_BUSCAS = "Você fez muitas buscas em outros abrigos. Tente de novo em até uma hora."
MAX_NOME_BUSCA = 200  # o mesmo limite do nome no cadastro
FOLGA_FUTURO = timedelta(minutes=10)  # relógio do celular adiantado; mais que isso é engano
INATIVO = "Este abrigo está inativo. Reative o abrigo antes de registrar chegadas."
# o abrigo não tem contato público: quem achou alguém de outro abrigo fala com a coordenação (ADR 0008)
CONTATO_OUTRO_ABRIGO = "Entre em contato com a coordenação regional."

SQL_PESSOA = ("SELECT id, abrigo_id, familia_id, nome, nome_mae, cpf, entrada_em, saida_em, necessidades "
              "FROM abrigados WHERE id=?")
SQL_DO_ABRIGO = ("SELECT id, abrigo_id, familia_id, nome, nome_mae, cpf, entrada_em, saida_em, necessidades "
                 "FROM abrigados WHERE abrigo_id=? AND (? = 0 OR saida_em IS NULL) ORDER BY entrada_em DESC, id")
# duas consultas, cada uma com seu limite: gente de outros abrigos nunca empurra a própria gente para fora da lista
_SQL_BUSCA_PROPRIOS = (
    "SELECT p.nome, p.nome_mae, p.cpf, p.entrada_em, p.saida_em, a.id AS abrigo_id, a.nome AS abrigo_nome, "
    "a.municipio_ibge FROM abrigados p JOIN vista_abrigos a ON a.id=p.abrigo_id "
    "WHERE p.nome_busca LIKE ? ESCAPE '\\' AND {filtro} "
    "ORDER BY p.saida_em IS NOT NULL, p.nome_busca, p.id LIMIT ?"
)
SQL_BUSCA_MEUS = _SQL_BUSCA_PROPRIOS.format(filtro="a.gestor_id = ?")  # origem verificada: todos os abrigos do gestor
SQL_BUSCA_ESTE = _SQL_BUSCA_PROPRIOS.format(filtro="a.id = ?")  # origem não verificada: só ela (ADR 0009)
SQL_BUSCA_OUTROS = (
    "SELECT p.nome FROM abrigados p JOIN vista_abrigos a ON a.id=p.abrigo_id "
    "WHERE p.nome_busca LIKE ? ESCAPE '\\' AND a.gestor_id != ? AND a.sensivel = 0 AND p.saida_em IS NULL "
    "ORDER BY p.nome_busca, p.id LIMIT ?"
)
SQL_NECESSIDADES = ("SELECT n.value, COUNT(DISTINCT p.id) FROM abrigados p, json_each(p.necessidades) n "
                    "WHERE p.abrigo_id=? AND p.saida_em IS NULL GROUP BY n.value")
# auditoria da busca entre abrigos (ADR 0008): só gravada; nenhuma rota lê esta tabela
SQL_BUSCAS_RECENTES = "SELECT COUNT(*) FROM buscas_abrigados_log WHERE user_id=? AND buscado_em > ?"
SQL_LOG_BUSCA = "INSERT INTO buscas_abrigados_log (user_id, consulta, buscado_em, resultados) VALUES (?,?,?,?)"


_APOSTROFOS = re.compile("['’‘ʼ`´]")


def nome_busca(texto: str) -> str:
    """Forma de busca, a mesma na gravação e na busca: sem acento, minúscula, espaços simples.

    Apóstrofos somem e juntam as partes ("D'Ávila" → "davila"); qualquer outra pontuação (hífen, ponto,
    vírgula, `%`, `_`...) vira espaço ("Maria-Clara  S." → "maria clara s"). Não é o `texto.normalizar`,
    que troca apóstrofo por espaço e só guarda a-z/0-9.
    """
    s = _APOSTROFOS.sub("", texto or "")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[\W_]+", " ", s).split())


def pode_buscar_outros(termo: str) -> bool:
    """A busca em outros abrigos exige nome e sobrenome: 2+ palavras de 2+ letras (termo já normalizado)."""
    return sum(len(p) >= MIN_LETRAS_PALAVRA for p in termo.split()) >= MIN_PALAVRAS_OUTROS


def _cpf(valor: str | None, n: int) -> str | None:
    """CPF opcional: aceita pontos, hífen e espaços e guarda só os dígitos; se vier, precisa ter 11
    (não confere dígito verificador). Letra ou outro caractere → 422."""
    if valor is None:
        return None
    if re.search(r"[^0-9.\-\s]", valor):  # 0-9 e não \d: \d aceita dígitos de outras escritas
        raise HTTPException(422, f"Pessoa {n}: o CPF deve ter só números (11 dígitos)")
    digitos = re.sub(r"[^0-9]", "", valor)
    if not digitos:
        return None
    if len(digitos) != 11:
        raise HTTPException(422, f"Pessoa {n}: o CPF precisa ter 11 dígitos (ou deixe em branco)")
    return digitos


# Horário de Brasília sem horário de verão (extinto em 2019); offset fixo para não depender do tzdata no Windows.
BRASILIA = timezone(timedelta(hours=-3))


def _em_utc(iso: str) -> datetime:
    """ISO com ou sem fuso; sem fuso = horário de Brasília."""
    d = datetime.fromisoformat(iso)
    return (d if d.tzinfo else d.replace(tzinfo=BRASILIA)).astimezone(timezone.utc)


def _data(valor: str | None, campo: str) -> str:
    """Data/hora ISO guardada sempre em UTC ("2026-11-18T13:30:00+00:00"), para comparar e ordenar como texto.
    Vazio = agora; sem fuso = horário de Brasília (a tela manda em UTC, com `Z`). Mais de FOLGA_FUTURO no futuro → 422:
    uma entrada no futuro deixaria a saída "agora" (padrão) antes dela, e a pessoa não sairia mais."""
    if not valor:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        d = _em_utc(valor)
    except (ValueError, OverflowError):  # OverflowError: fuso que leva a data para fora dos anos 1–9999 em UTC
        raise HTTPException(422, f"{campo} inválida: use data e hora ISO (ex.: 2026-11-18T14:30)")
    if d > datetime.now(timezone.utc) + FOLGA_FUTURO:
        raise HTTPException(422, f"A {campo.lower()} não pode estar no futuro")
    return d.isoformat(timespec="seconds")


def _pessoa(r) -> dict:
    p = dict(r)
    p["necessidades"] = json.loads(p["necessidades"] or "[]")
    p["presente"] = p["saida_em"] is None
    return p


def contar_presentes(conn, abrigo_id: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM abrigados WHERE abrigo_id=? AND saida_em IS NULL", (abrigo_id,)).fetchone()[0]


def contar_necessidades(conn, abrigo_id: int) -> dict[str, int]:
    """Quantas pessoas presentes têm cada necessidade especial; 0 quando ninguém. Só números, nunca as pessoas. O número
    pequeno identifica: quem o mostra fora do abrigo esconde de 1 a 4 (ADR 0018)."""
    achadas = dict(tuple(x) for x in conn.execute(SQL_NECESSIDADES, (abrigo_id,)))
    return {n: achadas.get(n, 0) for n in NECESSIDADES}


def presentes_por_abrigo(conn) -> dict[int, int]:
    """Abrigo → pessoas presentes, numa consulta só; abrigo sem ninguém não aparece."""
    return dict(tuple(x) for x in conn.execute("SELECT abrigo_id, COUNT(*) FROM abrigados WHERE saida_em IS NULL GROUP BY abrigo_id"))


def lotacao(conn, a: dict) -> dict:
    n, cap = contar_presentes(conn, a["id"]), a["capacidade"]
    return {"capacidade": cap, "presentes": n, "livres": max(cap - n, 0), "lotado": n >= cap, "acima": max(n - cap, 0)}


class Pessoa(BaseModel):
    nome: str = Field(max_length=200)
    nome_mae: str = Field(max_length=200)
    cpf: str | None = Field(None, max_length=30)
    necessidades: list[Literal["idoso", "deficiencia", "saude", "gestante"]] = []


class Chegada(BaseModel):
    pessoas: list[Pessoa] = Field(min_length=1, max_length=50)
    entrada_em: str | None = None


class Saida(BaseModel):
    saida_em: str | None = None


class Busca(BaseModel):
    # no corpo do POST, não na URL: a URL vai para o log de acesso do servidor, e nome de abrigado não pode ir
    nome: str = ""


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    gestor = acesso.exige(PAPEL)

    def conectar():
        return db.conectar(cfg)

    @r.post("/abrigos/{abrigo_id}/chegadas")
    def registrar_chegada(abrigo_id: int, d: Chegada, u: dict = Depends(gestor)):
        """Uma chegada: 1 pessoa sozinha ou um grupo (2+ viram uma família). Passar da capacidade só avisa."""
        limpas = []
        for n, p in enumerate(d.pessoas, 1):
            nome, mae = " ".join(p.nome.split()), " ".join(p.nome_mae.split())
            if not nome or not mae:
                raise HTTPException(422, f"Pessoa {n}: informe o nome e o nome da mãe")
            limpas.append((nome, mae, _cpf(p.cpf, n), list(dict.fromkeys(p.necessidades))))
        entrada = _data(d.entrada_em, "Data de entrada")
        conn = conectar()
        try:
            a = abrigo_do_gestor(conn, abrigo_id, u)
            if not a["ativo"]:  # saída continua liberada: quem está lá sempre pode sair
                raise HTTPException(409, INATIVO)
            avisos = []
            cpfs = [c for _, _, c, _ in limpas if c]
            if len(cpfs) != len(set(cpfs)):
                avisos.append("O mesmo CPF aparece duas vezes nesta chegada. Confira.")
            repetidos = [c for c in set(cpfs) if conn.execute(
                "SELECT 1 FROM abrigados WHERE abrigo_id=? AND cpf=? AND saida_em IS NULL", (abrigo_id, c)).fetchone()]
            if repetidos:
                avisos.append("Já existe pessoa presente neste abrigo com o mesmo CPF. Confira se não é registro repetido.")
            familia = None
            if len(limpas) > 1:
                familia = conn.execute("INSERT INTO familias (abrigo_id) VALUES (?)", (abrigo_id,)).lastrowid
            ids = [conn.execute(
                """INSERT INTO abrigados (abrigo_id, familia_id, nome, nome_mae, cpf, nome_busca, entrada_em, necessidades)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (abrigo_id, familia, nome, mae, cpf, nome_busca(nome), entrada, json.dumps(nec))).lastrowid
                for nome, mae, cpf, nec in limpas]
            conn.commit()
            lot = lotacao(conn, a)
            if lot["acima"]:
                avisos.append(f"O abrigo passou da capacidade: {lot['presentes']} pessoas para {lot['capacidade']} vagas.")
            return {"familia_id": familia, "pessoas": [_pessoa(conn.execute(SQL_PESSOA, (i,)).fetchone()) for i in ids],
                    "lotacao": lot, "avisos": avisos}
        finally:
            conn.close()

    @r.get("/abrigos/{abrigo_id}/pessoas")
    def pessoas_abrigo(abrigo_id: int, presentes: int = 1, u: dict = Depends(gestor)):
        """Pessoas do abrigo agrupadas por família (quem chegou sozinho é um grupo de uma pessoa)."""
        conn = conectar()
        try:
            a = abrigo_do_gestor(conn, abrigo_id, u)
            grupos: dict = {}
            for linha in conn.execute(SQL_DO_ABRIGO, (abrigo_id, 1 if presentes else 0)):
                p = _pessoa(linha)
                chave = ("f", p["familia_id"]) if p["familia_id"] else ("p", p["id"])
                grupos.setdefault(chave, {"familia_id": p["familia_id"], "pessoas": []})["pessoas"].append(p)
            return {"lotacao": lotacao(conn, a), "grupos": list(grupos.values())}
        finally:
            conn.close()

    @r.get("/abrigos/{abrigo_id}/lotacao")
    def lotacao_abrigo(abrigo_id: int, u: dict = Depends(gestor)):
        conn = conectar()
        try:
            return lotacao(conn, abrigo_do_gestor(conn, abrigo_id, u))
        finally:
            conn.close()

    @r.post("/abrigados/{pessoa_id}/saida")
    def registrar_saida(pessoa_id: int, d: Saida | None = None, u: dict = Depends(gestor)):
        conn = conectar()
        try:
            linha = conn.execute(SQL_PESSOA, (pessoa_id,)).fetchone()
            try:
                if not linha:
                    raise HTTPException(404)
                a = abrigo_do_gestor(conn, linha["abrigo_id"], u)
            except HTTPException:
                # inexistente ou de outro gestor: mesma resposta, que não revela se o id existe; e antes do 409/422,
                # que diriam se a pessoa já saiu ou quando entrou
                raise HTTPException(404, "Pessoa não encontrada")
            if linha["saida_em"] is not None:
                raise HTTPException(409, "A saída desta pessoa já foi registrada")
            saida = _data(d.saida_em if d else None, "Data de saída")
            if _em_utc(saida) < _em_utc(linha["entrada_em"]):
                raise HTTPException(422, "A saída não pode ser antes da entrada")
            conn.execute("UPDATE abrigados SET saida_em=? WHERE id=?", (saida, pessoa_id))
            conn.commit()
            return {"pessoa": _pessoa(conn.execute(SQL_PESSOA, (pessoa_id,)).fetchone()), "lotacao": lotacao(conn, a)}
        finally:
            conn.close()

    @r.post("/abrigos/{abrigo_id}/busca")
    def buscar_abrigados(abrigo_id: int, d: Busca, u: dict = Depends(gestor)):
        """Busca por nome a partir de um abrigo do gestor, sem acento e sem diferença de maiúsculas. Gente dos próprios
        abrigos vem completa (com CPF); de outros abrigos, só o nome e o caminho de contato (ADR 0008). Só abrigo
        verificado busca fora de si mesmo (ADR 0009)."""
        if len(d.nome) > MAX_NOME_BUSCA:
            raise HTTPException(422, f"Digite no máximo {MAX_NOME_BUSCA} caracteres do nome")
        termo = nome_busca(d.nome)
        if len(termo) < 2:
            raise HTTPException(422, "Digite pelo menos 2 letras do nome")
        padrao = "%" + re.sub(r"([\\%_])", r"\\\1", termo) + "%"
        conn = conectar()
        try:
            todos = bool(abrigo_do_gestor(conn, abrigo_id, u)["verificado"])
            aviso = None
            em_outros = todos and pode_buscar_outros(termo)
            if todos and not em_outros:
                aviso = AVISO_NOME_COMPLETO  # só os próprios abrigos: não consulta outros, não conta, não registra
            if em_outros:
                # a contagem, a consulta e o registro ficam numa só transação com escrita reservada: duas buscas
                # simultâneas do mesmo gestor não passam juntas do limite
                conn.execute("BEGIN IMMEDIATE")
                desde = (datetime.now(timezone.utc) - JANELA_BUSCAS).isoformat(timespec="seconds")
                if conn.execute(SQL_BUSCAS_RECENTES, (u["id"], desde)).fetchone()[0] >= BUSCAS_OUTROS_POR_HORA:
                    # busca recusada não consulta nada e, como as outras recusas (ADR 0008), não é registrada
                    raise HTTPException(429, MUITAS_BUSCAS)
            meus = conn.execute(SQL_BUSCA_MEUS if todos else SQL_BUSCA_ESTE,
                                (padrao, u["id"] if todos else abrigo_id, LIMITE_BUSCA)).fetchall()
            outros = conn.execute(SQL_BUSCA_OUTROS, (padrao, u["id"], LIMITE_BUSCA_OUTROS)).fetchall() if em_outros else []
            if em_outros:  # busca entre abrigos: fica registrada, mesmo sem resultado (ADR 0008)
                # logo depois da consulta, antes de montar a resposta: um erro depois não apaga o rastro.
                # grava o termo usado na busca (normalizado), não o digitado: pontuação de enchimento não o esconde
                conn.execute(SQL_LOG_BUSCA, (u["id"], termo, datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                             len(meus) + len(outros)))
                conn.commit()
            resultados = []
            for x in meus:  # os próprios primeiro
                info = malha.carregar().info(x["municipio_ibge"]) if x["municipio_ibge"] else None
                resultados.append({"nome": x["nome"], "nome_mae": x["nome_mae"], "cpf": x["cpf"],
                                   "abrigo": {"id": x["abrigo_id"], "nome": x["abrigo_nome"],
                                              "municipio": info.get("nome") if info else None},
                                   "entrada_em": x["entrada_em"], "saida_em": x["saida_em"],
                                   "presente": x["saida_em"] is None, "meu_abrigo": True})
            resultados += [{"nome": x["nome"], "meu_abrigo": False, "contato": CONTATO_OUTRO_ABRIGO} for x in outros]
            resposta = {"escopo": "todos" if todos else "este_abrigo", "resultados": resultados, "limite": LIMITE_BUSCA}
            if todos:  # campos novos só no escopo `todos`: a resposta de abrigo não verificado não muda
                resposta["limite_outros"] = LIMITE_BUSCA_OUTROS
                if aviso:
                    resposta["aviso"] = aviso
            return resposta
        finally:
            conn.close()

    return r
