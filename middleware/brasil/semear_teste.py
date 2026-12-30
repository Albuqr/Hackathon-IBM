"""Semeia crises e convites fixos no brasil.db para o E2E (frontend/brasil/tests/e2e/app.spec.mjs),
e abrigos, pessoas e estoque fictícios dos gestores de teste `gestor` e `gestor2` (ADRs 0005–0007),
as ONGs de teste `ong` e `ong2` com seus abrigos e um convite de gestão (ADR 0018),
e os Gestores Regionais de teste `regional`, `regional2` (confirmados) e `regional_pendente` (ADR 0010),
com o abrigo sensível de Canoas aprovado só para `regional` (ADR 0011), um centro de distribuição do `regional`
(ADR 0013), e pedidos em cada estado (ADR 0012).

Uso: BRASIL_DB_PATH=data/brasil-e2e.db BRASIL_DEV_LOGIN=1 CRISIS_MODO_DEV=1 python -m middleware.brasil.semear_teste
Recusa rodar sem BRASIL_DB_PATH explícito, para nunca misturar com dados reais.
"""
import os
import random
import sys
from datetime import datetime, timedelta, timezone

from . import centros, db, ingestao, pedidos
from .aprovacoes import aprovar
from .config import carregar
from .merge_brasil import _sql

CRISES = [
    # AC-006.1: duas crises em Porto Alegre (4314902), severidades 2 e 4
    {"id": "teste-poa-2", "title": "Teste vendaval fictício em Porto Alegre", "lat": -30.03, "lon": -51.22, "severity": 2,
     "crisis_type": "meteorological", "source": "cemaden", "municipio_ibge": 4314902},
    {"id": "teste-poa-4", "title": "Teste enxurrada fictícia em Porto Alegre", "lat": -30.05, "lon": -51.18, "severity": 4,
     "crisis_type": "geological", "source": "cemaden", "municipio_ibge": 4314902},
    # AC-008.1: outra UF e outro tipo
    {"id": "teste-altamira", "title": "Teste Altamira queimada", "lat": -3.2, "lon": -52.2, "severity": 5,
     "crisis_type": "wildfire", "source": "inpe", "municipio_ibge": 1500602},
    {"id": "teste-caxias", "title": "Teste Caxias do Sul chuva", "lat": -29.17, "lon": -51.18, "severity": 3,
     "crisis_type": "meteorological", "source": "cemaden", "municipio_ibge": 4305108},
    # brasil-app AC-004.1: duas crises na mesma coordenada (Pelotas)
    {"id": "teste-pelotas-2", "title": "Teste garoa fictícia em Pelotas", "lat": -31.77, "lon": -52.34, "severity": 2,
     "crisis_type": "meteorological", "source": "cemaden", "municipio_ibge": 4314407},
    {"id": "teste-pelotas-5", "title": "Teste cheia fictícia em Pelotas", "lat": -31.77, "lon": -52.34, "severity": 5,
     "crisis_type": "hydrological", "source": "cemaden", "municipio_ibge": 4314407},
    # brasil-app AC-007.1 / AC-009.1: alerta de área centrado em SC que alcança o RS
    {"id": "teste-aviso-sc-rs", "title": "Teste aviso chuvas SC e RS", "lat": -27.59, "lon": -48.55, "severity": 3,
     "crisis_type": "meteorological", "source": "inmet", "municipio_ibge": 4205407,
     "municipios_afetados": [4205407, 4321501, 4305108]},
    # AC-026.1: crise de notícia não verificada
    {"id": "teste-noticia-recife", "title": "Teste notícia alagamento Recife", "lat": -8.05, "lon": -34.9, "severity": 3,
     "crisis_type": "meteorological", "source": "noticias", "municipio_ibge": 2611606, "verificacao": "nao_verificada",
     "link_fonte": "https://agenciabrasil.ebc.com.br/teste"},
]


def main():
    if not os.environ.get("BRASIL_DB_PATH"):
        sys.exit("defina BRASIL_DB_PATH (ex.: data/brasil-e2e.db)")
    cfg = carregar()
    if not cfg.dev_login:
        sys.exit("defina BRASIL_DEV_LOGIN=1 e CRISIS_MODO_DEV=1 (a semente usa os usuários de teste)")
    agora = datetime.now(timezone.utc)
    visto = (agora - timedelta(hours=1)).isoformat()
    por_fonte: dict[str, list] = {}
    for c in CRISES:
        por_fonte.setdefault(c["source"], []).append({**c, "visto_em": visto})
    rel = ingestao.executar(cfg, fontes={k: (lambda v=v: v) for k, v in por_fonte.items()}, agora=agora)
    voluntarios(cfg)
    convites(cfg, agora)
    resumo = abrigos_teste(cfg, agora)
    regionais_teste(cfg)
    centro = centro_teste(cfg)  # depois dos Regionais: quem cria precisa cobrir o município
    pedidos_teste(cfg, centro)  # depois dos Regionais: quem envia e escala precisa ver o abrigo
    ong = ong_teste(cfg, agora)  # depois de abrigos_teste: o abrigo trazido é de um gestor
    print(f"semeado: {rel['gravadas']} crises em {cfg.db_path}")
    # só contagens: nunca nomes de pessoas abrigadas (ADR 0006)
    print("abrigos: {abrigos}, pessoas: {pessoas} ({presentes} presentes), famílias: {familias}, "
          "itens de estoque: {estoque}".format(**resumo))
    print("ONG: {ongs} contas, {abrigos_da_ong} abrigos, {convites} convite pendente, {presentes} pessoas presentes".format(**ong))


COBERTURA_TESTE = {"regional": (4314902, 4304606), "regional2": (4304606, 4307708)}  # POA e Canoas; Canoas e Esteio
# o abrigo sensível de Canoas: `regional` o vê com endereço; `regional2`, que também cobre Canoas, não o vê
APROVACAO_TESTE = {"regional": "Casa de Acolhimento de Teste"}


def regionais_teste(cfg):
    """ADR 0010: dois Regionais confirmados e um pendente; repetir a semente devolve cada um ao status inicial.
    ADR 0011: os dois confirmados dividem Canoas (COBERTURA_TESTE); o pendente não cobre nada. O admin de teste
    aprova o abrigo sensível de APROVACAO_TESTE (recriado por abrigos_teste, sem aprovação)."""
    from . import rotas  # cria os usuários de teste como o dev-login faria
    ids = {p: rotas.usuario_teste(p)["id"] for p in ("regional", "regional2", "regional_pendente")}
    admin = rotas.usuario_teste("admin")["id"]
    conn = db.conectar(cfg)
    try:
        for perfil, uid in ids.items():
            conn.execute("UPDATE regionais SET status=?, confirmado_por=NULL, confirmado_em=NULL WHERE user_id=?",
                         (rotas.USUARIOS_TESTE[perfil]["status"], uid))
            conn.execute("DELETE FROM regional_municipios WHERE regional_id=?", (uid,))
            conn.executemany("INSERT INTO regional_municipios (regional_id, municipio_ibge) VALUES (?,?)",
                             [(uid, m) for m in COBERTURA_TESTE.get(perfil, ())])
        for perfil, nome in APROVACAO_TESTE.items():
            a = conn.execute("SELECT id, municipio_ibge FROM vista_abrigos WHERE nome=? AND sensivel=1", (nome,)).fetchone()
            aprovar(conn, ids[perfil], a["id"], a["municipio_ibge"], admin)
        conn.commit()
    finally:
        conn.close()


VOLUNTARIOS = [  # campanha guiada: matching com habilidades em comum perto das crises do RS
    ("Bruno Matos", ["resgate", "motorista", "logística"], -30.0, -51.2),
    ("Elisa Moura", ["resgate", "primeiros socorros"], -29.9, -51.1),
    ("Carla Nunes", ["logística", "abrigo", "cozinha"], -30.1, -51.3),
    ("Rafael Lima", ["abrigo", "logística"], -29.7, -51.1),
    ("Júlia Campos", ["primeiros socorros", "enfermagem"], -31.7, -52.3),
    ("Paula Fontes", ["comunicação", "psicologia"], -29.2, -51.2),
]


def voluntarios(cfg):
    import json
    conn = db.conectar(cfg)
    try:
        conn.execute("DELETE FROM campaign_volunteers WHERE volunteer_id IN "
                     "(SELECT id FROM users WHERE email LIKE 'semente-%@teste.brasil')")
        conn.execute("DELETE FROM users WHERE email LIKE 'semente-%@teste.brasil'")
        for i, (nome, habs, lat, lon) in enumerate(VOLUNTARIOS):
            conn.execute("INSERT INTO users (email, password_hash, role, name, skills, lat, lon, radius_km) VALUES (?,?,?,?,?,?,?,?)",
                         (f"semente-{i}@teste.brasil", "-", "volunteer", nome, json.dumps(habs, ensure_ascii=False), lat, lon, 500))
        conn.commit()
    finally:
        conn.close()


def convites(cfg, agora):
    """brasil-app AC-016.1: a ONG de teste convida a voluntária de teste para 2 campanhas (convites pendentes)."""
    from . import rotas  # cria os usuários de teste como o dev-login faria
    ong, vol = rotas.usuario_teste("ong")["id"], rotas.usuario_teste("voluntario")["id"]
    conn = db.conectar(cfg)
    try:
        conn.execute("DELETE FROM campaign_volunteers")
        conn.execute("DELETE FROM campaigns")
        conn.execute("DELETE FROM crisis_associations")
        conn.execute("UPDATE crises SET verificacao='nao_verificada' WHERE id='teste-noticia-recife'")
        for titulo, crise, habs in (("Teste campanha POA", "teste-poa-4", '["resgate", "primeiros socorros"]'),
                                    ("Teste campanha Caxias", "teste-caxias", '["abrigo", "logística"]')):
            cid = conn.execute("""INSERT INTO campaigns (org_id, title, crisis_id, skills_needed, target_volunteers, status, created_at)
                                  VALUES (?,?,?,?,5,'active',?)""", (ong, titulo, crise, habs, agora.isoformat())).lastrowid
            conn.execute("INSERT INTO campaign_volunteers (campaign_id, volunteer_id, status, added_at) VALUES (?,?,'selected',?)",
                          (cid, vol, agora.isoformat()))
        conn.commit()
    finally:
        conn.close()


# ── abrigos de teste (ADRs 0005–0007) ─────────────────────────────────
# Tudo fictício: nomes inventados ("Exemplo", "Teste", "Fictício"), nenhum CPF.
# Pessoa: (nome, nome da mãe, necessidades, dias desde a entrada, dias desde a saída ou None).
# Uma chegada com 2+ pessoas vira uma família, como na API.
ABRIGOS_TESTE = [
    {"gestor": "gestor", "nome": "Ginásio da Escola Estadual Fictícia", "endereco": "Rua de Teste, 100 – Porto Alegre",
     "lat": -30.0346, "lon": -51.2177, "capacidade": 60, "tipo": "permanente", "sensivel": False,
     "crises": ["teste-poa-4"],
     "chegadas": [
         [("Carlos Exemplo Ramos", "Odete Exemplo Ramos", [], 3, None),
          ("Beatriz Exemplo Ramos", "Lurdes Fictícia Prado", ["gestante"], 3, None),
          ("Lucas Exemplo Ramos", "Beatriz Exemplo Ramos", [], 3, None)],  # criança, sem CPF
         [("Ivone Teste Moraes", "Cecília Teste Moraes", ["idoso", "saude"], 2, None)],
         [("Rui Fictício Dantas", "Alda Fictícia Dantas", ["deficiencia"], 2, None)],
         [("Pedro Fictício Lima", "Neusa Fictícia Lima", [], 4, 1)],  # já saiu
     ],
     "estoque": [("agua", "urgente", 500), ("colchoes", "sobrando", 60), ("equipe de saude", "precisa", 2),
                 ("cesta basica", "ok", 30)]},
    {"gestor": "gestor2", "nome": "Ginásio Municipal de Teste", "endereco": "Avenida Fictícia, 200 – Canoas",
     "lat": -29.9177, "lon": -51.1836, "capacidade": 40, "tipo": "temporario", "sensivel": False, "crises": [],
     "chegadas": [
         [("Marta Exemplo Nunes", "Iara Exemplo Nunes", [], 1, None),
          ("Davi Exemplo Nunes", "Marta Exemplo Nunes", [], 1, None)],
         [("Sílvio Teste Barros", "Rosa Teste Barros", ["idoso"], 1, None)],
     ],
     "estoque": [("agua", "ok", 200), ("cobertores", "urgente", 50), ("ambulancia", "precisa", 1)]},
    {"gestor": "gestor2", "nome": "Casa de Acolhimento de Teste", "endereco": "Endereço reservado (teste)",
     "lat": -29.92, "lon": -51.17, "capacidade": 12, "tipo": "permanente", "sensivel": True, "crises": [],
     "chegadas": [[("Joana Fictícia Reis", "Sara Fictícia Reis", ["saude"], 5, None)]],
     "estoque": [("roupas", "precisa", 30)]},
    # Eldorado do Sul: nenhum Regional cobre; aparece para o mais próximo (ADR 0011)
    {"gestor": "gestor2", "nome": "Escola Fictícia de Eldorado do Sul", "endereco": "Rua Fictícia, 50 – Eldorado do Sul",
     "lat": -30.08, "lon": -51.38, "capacidade": 30, "tipo": "temporario", "sensivel": False, "crises": [],
     "chegadas": [], "estoque": [("colchoes", "urgente", 15)]},
]


# ── gerador de pessoas e abrigos extras (demo cheia) ──────────────────
# Determinístico (Random(42)): nomes = primeiro nome + palavra-marca + sobrenome, sempre com "Fictício/Fictícia",
# "Exemplo" ou "Teste". Nenhum CPF. Primeiros nomes e sobrenomes das entradas escritas à mão (e "Joana", "Maria")
# ficam de fora das listas: testes e E2E procuram por eles, e a busca não pode achar um homônimo.
_HOMENS = ["Adriano", "Alberto", "André", "Arthur", "Bruno", "Caio", "Danilo", "Diego", "Eduardo", "Fábio", "Felipe",
           "Gabriel", "Gustavo", "Henrique", "Igor", "Jonas", "Leandro", "Marcelo", "Mateus", "Nelson", "Otávio",
           "Paulo", "Rafael", "Renato", "Samuel", "Vítor", "Wagner"]
_MULHERES = ["Adriana", "Aline", "Bianca", "Camila", "Carla", "Daniela", "Eliane", "Fernanda", "Gabriela", "Heloísa",
             "Isabela", "Jéssica", "Karina", "Letícia", "Luana", "Mariana", "Natália", "Patrícia", "Priscila",
             "Raquel", "Sabrina", "Tatiane", "Vanessa", "Viviane"]
_SOBRENOMES = ["Almeida", "Azevedo", "Batista", "Cardoso", "Carvalho", "Correia", "Duarte", "Freitas", "Gomes", "Lopes",
               "Machado", "Medeiros", "Monteiro", "Nascimento", "Oliveira", "Pereira", "Rocha", "Teixeira", "Vargas",
               "Vieira"]
_MARCAS = ["Fictício", "Exemplo", "Teste"]  # "Fictício" concorda com o gênero (Fictícia)
_NEC_ADULTO = [("idoso", 0.12), ("deficiencia", 0.06), ("saude", 0.10)]  # só valores de abrigados.NECESSIDADES
SEMENTE_PESSOAS = 42


def _nome(rng, homem: bool, marca: str, sobrenome: str) -> str:
    primeiro = rng.choice(_HOMENS if homem else _MULHERES)
    return f"{primeiro} {'Fictícia' if marca == 'Fictício' and not homem else marca} {sobrenome}"


def gerar_chegadas(rng, presentes: int, dias_max: int = 9, taxa_saida: float = 0.15) -> list:
    """Chegadas fictícias no formato de ABRIGOS_TESTE ("chegadas"): famílias (mãe e 1 a 3 filhos, às vezes um avô ou
    avó) e pessoas sozinhas, somando `presentes` pessoas que seguem no abrigo; além delas, quem já saiu (taxa_saida)."""
    chegadas, falta = [], presentes
    while falta > 0:
        marca, sobrenome = rng.choice(_MARCAS), rng.choice(_SOBRENOMES)
        dias = rng.randint(1, dias_max)
        # só sai quem chegou há mais de 1 dia: a saída vem depois da entrada
        saiu = rng.randint(0, dias - 1) if dias > 1 and rng.random() < taxa_saida else None
        if rng.random() < 0.55 and falta >= 2:  # família
            mae = _nome(rng, False, marca, sobrenome)
            membros = [(mae, _nome(rng, False, marca, sobrenome), ["gestante"] if rng.random() < 0.12 else [], dias, saiu)]
            for _ in range(min(rng.randint(1, 3), falta - 1)):
                membros.append((_nome(rng, rng.random() < 0.5, marca, sobrenome), mae,
                                ["saude"] if rng.random() < 0.08 else [], dias, saiu))
            if rng.random() < 0.2 and len(membros) < falta:
                membros.append((_nome(rng, rng.random() < 0.5, marca, sobrenome), _nome(rng, False, marca, sobrenome),
                                ["idoso"], dias, saiu))
            chegadas.append(membros)
        else:
            nec = [n for n, p in _NEC_ADULTO if rng.random() < p]
            chegadas.append([(_nome(rng, rng.random() < 0.5, marca, sobrenome), _nome(rng, False, marca, sobrenome),
                              nec, dias, saiu)])
        if saiu is None:
            falta -= len(chegadas[-1])
    return chegadas


_ESTOQUES = [  # (item, status possíveis, faixa de quantidade); "ok" e "sobrando" não abrem pedido
    ("agua", ("urgente", "precisa", "ok", "sobrando"), (100, 800)),
    ("cesta basica", ("precisa", "ok", "sobrando"), (10, 80)),
    ("alimentos", ("urgente", "precisa", "ok"), (50, 400)),
    ("colchoes", ("urgente", "precisa", "ok", "sobrando"), (10, 80)),
    ("cobertores", ("urgente", "precisa", "ok", "sobrando"), (20, 120)),
    ("roupas", ("precisa", "ok", "sobrando"), (20, 200)),
    ("ferramentas", ("precisa",), (5, 30)),
    ("equipe de saude", ("precisa",), (1, 4)),
    ("bombeiros", ("precisa",), (1, 3)),
    ("ambulancia", ("precisa",), (1, 2)),
    ("gasolina", ("precisa", "ok", "sobrando"), (20, 100)),
    ("diesel", ("precisa", "ok"), (20, 100)),
]


def _estoque(rng, quantos: int) -> list:
    return [(item, rng.choice(status), rng.randint(*faixa)) for item, status, faixa in rng.sample(_ESTOQUES, quantos)]


# abrigos extras, espalhados pelo RS: (nome, município, lat, lon, capacidade, tipo, pessoas presentes)
_EXTRAS = [
    ("Salão Paroquial Fictício do Menino Deus", "Porto Alegre", -30.0510, -51.2150, 20, "temporario", 12),
    ("Centro Comunitário de Teste da Restinga", "Porto Alegre", -30.1400, -51.1450, 35, "temporario", 22),
    ("Escola Exemplo da Zona Norte", "Porto Alegre", -29.9900, -51.1300, 20, "temporario", 15),
    ("Ginásio Fictício do Mathias Velho", "Canoas", -29.9200, -51.2000, 25, "temporario", 18),
    ("Igreja Exemplo de Canoas", "Canoas", -29.9000, -51.1700, 10, "temporario", 8),
    ("Pavilhão de Teste de São Leopoldo", "São Leopoldo", -29.7600, -51.1470, 30, "permanente", 20),
    ("Escola Fictícia de Novo Hamburgo", "Novo Hamburgo", -29.6880, -51.1300, 20, "temporario", 14),
    ("Clube Exemplo de Guaíba", "Guaíba", -30.1130, -51.3250, 15, "temporario", 10),
    ("Centro Comunitário Fictício de Eldorado do Sul", "Eldorado do Sul", -30.0850, -51.6150, 15, "temporario", 9),
    ("Ginásio de Teste de Esteio", "Esteio", -29.8610, -51.1790, 20, "permanente", 12),
    ("Escola Exemplo de Sapucaia do Sul", "Sapucaia do Sul", -29.8280, -51.1450, 15, "temporario", 10),
    ("Salão Fictício de Gravataí", "Gravataí", -29.9440, -50.9920, 20, "temporario", 14),
    ("Abrigo de Teste de Viamão", "Viamão", -30.0810, -51.0230, 10, "permanente", 6),
]
# quem entra além do que está escrito à mão: (nome do abrigo escrito à mão, nova capacidade, pessoas presentes a mais)
_REFORCOS = [("Ginásio da Escola Estadual Fictícia", 80, 25), ("Ginásio Municipal de Teste", 60, 15)]


def _completar_abrigos_de_teste():
    """Soma ao ABRIGOS_TESTE os extras acima e as pessoas geradas dos dois abrigos maiores (as escritas à mão ficam)."""
    rng = random.Random(SEMENTE_PESSOAS)
    for a in ABRIGOS_TESTE:
        for nome, capacidade, mais in _REFORCOS:
            if a["nome"] == nome:
                a["capacidade"] = capacidade
                a["chegadas"] = a["chegadas"] + gerar_chegadas(rng, mais)
    for i, (nome, cidade, lat, lon, capacidade, tipo, presentes) in enumerate(_EXTRAS):
        ABRIGOS_TESTE.append({
            "gestor": "gestor" if i % 2 == 0 else "gestor2", "nome": nome, "endereco": f"Rua Fictícia, {100 + 37 * i} – {cidade}",
            "lat": lat, "lon": lon, "capacidade": capacidade, "tipo": tipo, "sensivel": False,
            "crises": ["teste-poa-4"] if cidade == "Porto Alegre" else [],
            "chegadas": gerar_chegadas(rng, presentes), "estoque": _estoque(rng, rng.randint(3, 6))})


_completar_abrigos_de_teste()


def abrigos_teste(cfg, agora) -> dict:
    """Recria os abrigos de teste de `gestor` e `gestor2` (todos os abrigos desses dois, só deles), não verificados.
    Idempotente: apaga antes pedidos, estoque, pessoas, famílias, vínculos e abrigos desses gestores, os centros do
    `regional`, que centro_teste recria, e tudo da ONG de teste (ADR 0018: as quatro tabelas `ong_*` e os abrigos de `ong`
    e `ong2`, que ong_teste recria; as linhas de `ong_abrigos` apontam para abrigos dos gestores, então saem primeiro).
    Devolve só contagens."""
    from . import rotas  # cria os usuários de teste como o dev-login faria
    gestores = {p: rotas.usuario_teste(p)["id"] for p in ("gestor", "gestor2")}
    conn = db.conectar(cfg)
    try:
        ids = (*gestores.values(), rotas.usuario_teste("regional")["id"], *(rotas.usuario_teste(p)["id"] for p in ONGS_TESTE))
        n = len(ids)
        lugares = [r[0] for r in conn.execute(_sql("SELECT id FROM vista_lugares WHERE gestor_id IN ({marcas})", marcas=n), ids)]
        k = len(lugares)
        # a ONG primeiro: partes, pedidos, convites e vínculos apontam para abrigos e itens
        conn.execute(_sql("DELETE FROM ong_pedido_partes WHERE abrigo_id IN ({marcas_lugares}) OR ong_pedido_id IN "
                          "(SELECT id FROM ong_pedidos WHERE ong_id IN ({marcas}))", marcas=n, marcas_lugares=k), (*lugares, *ids))
        conn.execute(_sql("DELETE FROM ong_pedidos WHERE ong_id IN ({marcas})", marcas=n), ids)
        for tabela in ("ong_convites", "ong_abrigos"):
            conn.execute(_sql("DELETE FROM {t} WHERE ong_id IN ({marcas}) OR abrigo_id IN ({marcas_lugares})",
                              t=tabela, marcas=n, marcas_lugares=k), (*ids, *lugares))
        for tabela in ("pedido_cancelamentos", "pedido_saidas", "pedido_recebimentos", "pedido_contestacoes"):
            conn.execute(_sql("DELETE FROM {t} WHERE pedido_id IN (SELECT p.id FROM pedidos p JOIN vista_lugares l "
                              "ON l.id IN (p.abrigo_id, p.fonte_abrigo_id) WHERE l.gestor_id IN ({marcas}))", t=tabela, marcas=n), ids)
        conn.execute(_sql("DELETE FROM pedidos WHERE abrigo_id IN ({marcas_lugares}) OR fonte_abrigo_id IN ({marcas_lugares})",
                          marcas_lugares=k), (*lugares, *lugares))
        for tabela in ("buscas_abrigados_resultados", "abrigo_itens", "abrigo_estoque", "estoque_contagens", "abrigo_taxas",
                       "abrigo_margem", "abrigados", "familias", "abrigo_crises", "abrigo_regional", "abrigo_verificacoes",
                       "abrigo_aprovacoes", "abrigo_aprovacoes_log", "centros", "abrigos_aparencia"):
            conn.execute(_sql("DELETE FROM {t} WHERE abrigo_id IN ({marcas_lugares})", t=tabela, marcas_lugares=k), lugares)
        conn.execute(_sql("DELETE FROM abrigos WHERE gestor_id IN ({marcas})", marcas=n), ids)
        resumo = {"abrigos": 0, "pessoas": 0, "presentes": 0, "familias": 0, "estoque": 0}
        for a in ABRIGOS_TESTE:
            _criar_abrigo(conn, gestores[a["gestor"]], a, agora, resumo)
        return resumo
    finally:
        conn.close()


def _criar_abrigo(conn, gestor_id: int, a: dict, agora, resumo: dict) -> int:
    """Insere um abrigo de teste com as pessoas e o estoque de `a`, somando em `resumo`. Devolve o id."""
    import json
    from .abrigados import nome_busca
    from .abrigos import local
    lugar = local(a["lat"], a["lon"])
    aid = conn.execute(
        """INSERT INTO abrigos (gestor_id, nome, endereco, lat, lon, municipio_ibge, uf, capacidade, tipo, ativo,
           sensivel, verificado, criado_em) VALUES (?,?,?,?,?,?,?,?,?,1,?,0,?)""",
        (gestor_id, a["nome"], a["endereco"], a["lat"], a["lon"], lugar["municipio_ibge"], lugar["uf"],
         a["capacidade"], a["tipo"], int(a["sensivel"]), (agora - timedelta(days=6)).isoformat())).lastrowid
    resumo["abrigos"] += 1
    conn.executemany("INSERT INTO abrigo_crises (abrigo_id, crisis_id) VALUES (?,?)",
                     [(aid, c) for c in a["crises"] if conn.execute("SELECT 1 FROM crises WHERE id=?", (c,)).fetchone()])
    for chegada in a["chegadas"]:
        familia = None
        if len(chegada) > 1:
            familia = conn.execute("INSERT INTO familias (abrigo_id) VALUES (?)", (aid,)).lastrowid
            resumo["familias"] += 1
        for nome, mae, nec, dias, saiu in chegada:
            saida = (agora - timedelta(days=saiu)).isoformat(timespec="seconds") if saiu is not None else None
            conn.execute(
                """INSERT INTO abrigados (abrigo_id, familia_id, nome, nome_mae, cpf, nome_busca, entrada_em, saida_em,
                   necessidades) VALUES (?,?,?,?,NULL,?,?,?,?)""",
                (aid, familia, nome, mae, nome_busca(nome), (agora - timedelta(days=dias)).isoformat(timespec="seconds"),
                 saida, json.dumps(nec)))
            resumo["pessoas"] += 1
            resumo["presentes"] += saida is None
    conn.commit()  # _gravar abre a própria transação
    for item, status, qtd in a["estoque"]:  # itens da lista base (db.ESQUEMA), pelo nome_busca
        _gravar(conn, aid, gestor_id, _item_id(conn, item), status, qtd)
        resumo["estoque"] += 1
    return aid


def _item_id(conn, nome_busca: str) -> int:
    return conn.execute("SELECT id FROM itens WHERE nome_busca=?", (nome_busca,)).fetchone()["id"]


def _gravar(conn, abrigo_id: int, quem: int, item_id: int, status: str, quantidade: float):
    """Pede (Urgente/Precisa) ou conta (OK/Sobrando) como a rota faria (ADR 0019). O status à mão só vai onde não há conta."""
    from . import cartoes, estoque_calculado
    lugar, u, agora = {"id": abrigo_id}, {"id": quem}, cartoes.agora()
    conn.execute("BEGIN IMMEDIATE")
    if status in cartoes.PRECISA:
        pedidos.pedir(conn, abrigo_id, item_id, quantidade, agora)
    else:
        estoque_calculado.contar(conn, lugar, item_id, quantidade, u, agora)
    if cartoes.um(conn, abrigo_id, item_id, agora)["status_calculado"] is None:
        estoque_calculado.marcar(conn, lugar, item_id, status, u, agora)
    conn.commit()


# ── a ONG e seus abrigos (ADR 0018) ──
ONGS_TESTE = ("ong", "ong2")
# o código do convite de teste só existe aqui e no WALKTHROUGH; no banco fica o SHA-256 (como manda o desenho)
CODIGO_CONVITE_TESTE = "7KQM-2WXP-4DNF"
# abrigos criados pela ONG: nascem sem gestor (gestor_id = a própria ONG), não verificados, em Porto Alegre
ONG_ABRIGOS_TESTE = [
    {"ong": "ong", "nome": "Abrigo da ONG Sem Gestor de Teste", "endereco": "Rua Fictícia, 300 – Porto Alegre",
     "lat": -30.01, "lon": -51.2, "capacidade": 25, "tipo": "temporario", "sensivel": False, "crises": [],
     "chegadas": [  # 3 presentes, 2 com necessidade especial: a ONG vê "menos de 5"
         [("Helena Exemplo Prado", "Rita Exemplo Prado", ["idoso"], 2, None),
          ("Tiago Fictício Prado", "Helena Exemplo Prado", [], 2, None)],
         [("Nair Teste Souza", "Cida Teste Souza", ["deficiencia"], 1, None)]],
     "estoque": []},
    {"ong": "ong2", "nome": "Abrigo da Segunda ONG de Teste", "endereco": "Avenida Fictícia, 400 – Porto Alegre",
     "lat": -30.06, "lon": -51.16, "capacidade": 20, "tipo": "temporario", "sensivel": False, "crises": [],
     "chegadas": [], "estoque": []},
]
ONG_TRAZIDO_TESTE = "Ginásio Municipal de Teste"  # abrigo de `gestor2` que entrou na ONG `ong`; o gestor continua o gestor
ONG_CONVITE_EMAIL = "gestor@teste.brasil"  # o convite de gestão pendente do abrigo sem gestor


def ong_teste(cfg, agora) -> dict:
    """ADR 0018: `ong` com um abrigo criado por ela, sem gestor (com um convite de gestão pendente para `gestor`, código
    CODIGO_CONVITE_TESTE) e um abrigo de `gestor2` que entrou (trazido); `ong2` com um abrigo seu, para provar o isolamento.
    A limpeza é de abrigos_teste (as tabelas `ong_*` saem antes dos abrigos); aqui só se grava, direto nas tabelas. Devolve
    só contagens."""
    import hashlib
    from . import rotas  # cria os usuários de teste como o dev-login faria
    ong = {p: rotas.usuario_teste(p)["id"] for p in ONGS_TESTE}
    conn = db.conectar(cfg)
    try:
        resumo = {"abrigos": 0, "pessoas": 0, "presentes": 0, "familias": 0, "estoque": 0}
        criado = {}
        for a in ONG_ABRIGOS_TESTE:
            aid = _criar_abrigo(conn, ong[a["ong"]], a, agora, resumo)  # gestor_id = a ONG: "sem gestor"
            conn.execute("INSERT INTO ong_abrigos (abrigo_id, ong_id, relacao, desde) VALUES (?,?,'criado',?)",
                         (aid, ong[a["ong"]], agora.isoformat()))
            criado[a["ong"]] = aid
        trazido = conn.execute("SELECT id FROM vista_abrigos WHERE nome=? AND gestor_id=?",
                               (ONG_TRAZIDO_TESTE, rotas.usuario_teste("gestor2")["id"])).fetchone()["id"]
        conn.execute("INSERT INTO ong_abrigos (abrigo_id, ong_id, relacao, desde) VALUES (?,?,'trazido',?)",
                     (trazido, ong["ong"], agora.isoformat()))
        hash_ = hashlib.sha256(CODIGO_CONVITE_TESTE.replace("-", "").upper().encode()).hexdigest()
        conn.execute("""INSERT INTO ong_convites (ong_id, tipo, abrigo_id, email, codigo_hash, estado, criado_em, expira_em)
                        VALUES (?,'gestao',?,?,?,'pendente',?,?)""",
                     (ong["ong"], criado["ong"], ONG_CONVITE_EMAIL, hash_, agora.isoformat(),
                      (agora + timedelta(days=7)).isoformat()))
        conn.commit()
        return {"ongs": len(ONGS_TESTE), "abrigos_da_ong": resumo["abrigos"] + 1, "convites": 1, "presentes": resumo["presentes"]}
    finally:
        conn.close()


CENTRO_TESTE = {"nome": "Centro de Distribuição de Teste", "endereco": "Rua Fictícia, 900 – Canoas", "lat": -29.93, "lon": -51.18}
ESTOQUE_CENTRO_TESTE = [("agua", "sobrando", 800), ("roupas", "sobrando", 60), ("cesta basica", "precisa", 40)]


def centro_teste(cfg) -> int:
    """ADR 0013: um centro em Canoas, criado (e por isso assumido) pelo `regional`, com sobras e um pedido próprio. Os
    centros dele foram apagados em abrigos_teste. Devolve o id."""
    from . import rotas  # cria os usuários de teste como o dev-login faria
    regional = rotas.usuario_teste("regional")
    conn = db.conectar(cfg)
    try:
        cid = centros.criar(conn, centros.DadosCentro(**CENTRO_TESTE), regional)
        for item, status, qtd in ESTOQUE_CENTRO_TESTE:
            _gravar(conn, cid, regional["id"], _item_id(conn, item), status, qtd)
        return cid
    finally:
        conn.close()


def pedidos_teste(cfg, centro: int):
    """ADR 0012 e 0020: pedidos aberto, escalado, aguardando saída, a caminho, recebido e fechado, pelas mesmas funções das rotas (nunca
    INSERT direto em `pedidos`). Os abertos nasceram em abrigos_teste, com o estoque."""
    from . import cartoes, rotas  # cria os usuários de teste como o dev-login faria
    regional, gestor2 = rotas.usuario_teste("regional"), rotas.usuario_teste("gestor2")
    conn = db.conectar(cfg)
    try:
        abrigo = {r["nome"]: r["id"] for r in conn.execute("SELECT id, nome FROM vista_abrigos WHERE gestor_id IN (?,?)",
                                                           (rotas.usuario_teste("gestor")["id"], gestor2["id"]))}
        escola, municipal = abrigo["Ginásio da Escola Estadual Fictícia"], abrigo["Ginásio Municipal de Teste"]
        eldorado, casa = abrigo["Escola Fictícia de Eldorado do Sul"], abrigo["Casa de Acolhimento de Teste"]

        def aberto(abrigo_id: int, item: str) -> int:
            return conn.execute(pedidos.SQL_ABERTO, (abrigo_id, _item_id(conn, item))).fetchone()["id"]

        # a caminho, e o resto continua aberto: 200 dos 500 litros de água da Escola, de um doador
        doador = pedidos.Envio(quantidade=200, fonte={"tipo": "doador", "nome": "Doador Fictício"})
        pedidos.enviar(conn, aberto(escola, "agua"), [doador], regional)
        # escalado: os cobertores do Ginásio Municipal
        pedidos.escalar(conn, aberto(municipal, "cobertores"), regional)
        # recebido: 10 dos 15 colchões de Eldorado, da sobra da Escola, que confirmou "Saiu"
        sobra = pedidos.Envio(quantidade=10, fonte={"tipo": "abrigo", "abrigo_id": escola})
        [enviado] = pedidos.enviar(conn, aberto(eldorado, "colchoes"), [sobra], regional)
        pedidos.saiu(conn, escola, enviado["id"], rotas.usuario_teste("gestor"))
        pedidos.receber(conn, eldorado, enviado["id"], gestor2)
        # aguardando saída: mais 3 colchões da Escola, que ela ainda não confirmou; 2 continuam abertos
        pedidos.enviar(conn, aberto(eldorado, "colchoes"), [pedidos.Envio(quantidade=3, fonte=sobra.fonte)], regional)
        # a caminho, do centro: 10 das 30 peças de roupa da Casa de Acolhimento; 20 continuam abertas
        roupas = pedidos.Envio(quantidade=10, fonte={"tipo": "centro", "centro_id": centro})
        pedidos.enviar(conn, aberto(casa, "roupas"), [roupas], regional)
        # fechado: a Escola pediu cesta básica, desistiu e contou de novo
        cesta, gestor = _item_id(conn, "cesta basica"), rotas.usuario_teste("gestor")["id"]
        _gravar(conn, escola, gestor, cesta, "urgente", 10)
        conn.execute("BEGIN IMMEDIATE")
        pedidos.fechar(conn, escola, cesta, cartoes.agora())
        conn.commit()
        _gravar(conn, escola, gestor, cesta, "ok", 30)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
