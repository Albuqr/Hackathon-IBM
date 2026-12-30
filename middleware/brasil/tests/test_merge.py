"""FR-004: merge do brasil.db no banco do Crisis."""
import os
import runpy
import sqlite3
from dataclasses import replace

import pytest

from middleware.brasil import db
from middleware.brasil.config import carregar
from middleware.brasil.merge_brasil import _preparar_crisis, unir

from .test_indices import NOMES

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


@pytest.fixture
def bancos(tmp_path, monkeypatch):
    # banco do Crisis com o esquema real (init_db.py) e o admin padrão (id 1)
    monkeypatch.chdir(tmp_path)
    runpy.run_path(os.path.join(RAIZ, "init_db.py"))
    crisis = str(tmp_path / "data" / "crisis.db")
    c = sqlite3.connect(crisis)
    for i in range(2, 7):
        c.execute("INSERT INTO users (email, password_hash, role, name) VALUES (?,?,?,?)", (f"u{i}@x.org", "h", "volunteer", f"U{i}"))
    c.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('ana@x.org','h','org','Ana Crisis')")  # id 7
    c.execute("INSERT INTO campaigns (org_id, title) VALUES (7, 'Campanha do Crisis')")  # id 1
    c.execute("INSERT INTO crises (id, title, country, lat, lon, severity) VALUES ('usgs-1','Sismo','Chile',-33,-70,3)")
    c.commit(); c.close()

    brasil = str(tmp_path / "data" / "brasil.db")
    monkeypatch.setenv("DB_PATH", crisis)
    monkeypatch.setenv("BRASIL_DB_PATH", brasil)
    db._prontos.clear()
    b = db.conectar(carregar())
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('x@br.org','h','volunteer','X')")   # id 1
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('y@br.org','h','volunteer','Y')")   # id 2
    b.execute("INSERT INTO users (email, password_hash, role, name, org_name) VALUES ('ana@x.org','h','org','Ana','ONG Ana')")  # id 3
    b.execute("INSERT INTO crises (id, title, country, lat, lon, severity, municipio_ibge, uf) VALUES ('cemaden-1','Chuva','Brasil',-30,-51,4,4314902,'RS')")
    b.execute("INSERT INTO campaigns (org_id, title, crisis_id) VALUES (3, 'Campanha da Ana no Brasil', 'cemaden-1')")  # id 1
    b.execute("INSERT INTO campaign_volunteers (campaign_id, volunteer_id, status) VALUES (1, 2, 'confirmed')")
    b.execute("INSERT INTO crisis_associations (crisis_id, user_id, role) VALUES ('cemaden-1', 1, 'volunteer')")
    b.commit(); b.close()
    return crisis, brasil


def linhas(path, sql, *p):
    c = sqlite3.connect(path)
    try:
        return c.execute(sql, p).fetchall()
    finally:
        c.close()


# AC-004.1
def test_ac_004_1_usuario_com_mesmo_email_vira_um_so_e_campanha_aponta_para_ele(bancos):
    crisis, brasil = bancos
    rel = unir(crisis, brasil)
    assert rel["usuarios_unificados"] == 1 and rel["usuarios_novos"] == 2
    assert linhas(crisis, "SELECT id FROM users WHERE email='ana@x.org'") == [(7,)]
    assert linhas(crisis, "SELECT org_id FROM campaigns WHERE title='Campanha da Ana no Brasil'") == [(7,)]


# AC-004.2
def test_ac_004_2_ids_renumerados_sem_mexer_no_crisis(bancos):
    crisis, brasil = bancos
    antes = linhas(crisis, "SELECT id, org_id, title FROM campaigns WHERE id=1")
    unir(crisis, brasil)
    assert linhas(crisis, "SELECT id, org_id, title FROM campaigns WHERE id=1") == antes
    [(novo_id,)] = linhas(crisis, "SELECT id FROM campaigns WHERE title='Campanha da Ana no Brasil'")
    assert novo_id != 1
    y = linhas(crisis, "SELECT id FROM users WHERE email='y@br.org'")[0][0]
    assert linhas(crisis, "SELECT campaign_id, volunteer_id, status FROM campaign_volunteers") == [(novo_id, y, "confirmed")]
    x = linhas(crisis, "SELECT id FROM users WHERE email='x@br.org'")[0][0]
    assert linhas(crisis, "SELECT crisis_id, user_id FROM crisis_associations") == [("cemaden-1", x)]
    assert linhas(crisis, "SELECT origem, uf FROM crises WHERE id='cemaden-1'") == [("brasil", "RS")]
    assert linhas(crisis, "SELECT origem FROM crises WHERE id='usgs-1'") == [("crisis",)]
    # sem duplicar ninguém por e-mail
    assert linhas(crisis, "SELECT email, COUNT(*) FROM users GROUP BY email HAVING COUNT(*) > 1") == []


def test_fr004_simular_nao_muda_nada_e_segundo_merge_e_recusado(bancos):
    crisis, brasil = bancos
    antes = open(crisis, "rb").read()
    assert unir(crisis, brasil, simular=True)["simulado"] is True
    assert linhas(crisis, "SELECT COUNT(*) FROM users")[0][0] == 7
    assert not linhas(crisis, "SELECT name FROM sqlite_master WHERE name='brasil_merge'")
    unir(crisis, brasil)
    with pytest.raises(SystemExit, match="já recebeu"):
        unir(crisis, brasil)
    assert antes != open(crisis, "rb").read()


def test_abrigos_entram_no_merge_com_gestor_e_abrigo_remapeados(bancos):
    crisis, brasil = bancos
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('gestor@br.org','h','gestor_abrigo','G')")  # id 4
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, municipio_ibge, uf, capacidade, tipo)
                 VALUES (4, 'Abrigo Fictício', -30.03, -51.22, 4314902, 'RS', 80, 'temporario')""")  # id 1
    b.execute("INSERT INTO abrigo_crises (abrigo_id, crisis_id) VALUES (1, 'cemaden-1')")
    b.commit(); b.close()
    c = sqlite3.connect(crisis)  # o Crisis já tem um abrigo com id 1: o do Brasil precisa ganhar outro id
    _preparar_crisis(c)
    c.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (7,'Do Crisis',-23,-46,10,'permanente')")
    c.commit(); c.close()
    rel = unir(crisis, brasil)
    assert rel["abrigos"] == 1 and rel["abrigo_crises"] == 1
    g = linhas(crisis, "SELECT id, role FROM users WHERE email='gestor@br.org'")[0]
    assert g[1] == "gestor_abrigo" and g[0] != 4
    [(aid, gid, verificado, origem)] = linhas(crisis, "SELECT id, gestor_id, verificado, origem FROM abrigos WHERE nome='Abrigo Fictício'")
    assert aid != 1 and (gid, verificado, origem) == (g[0], 0, "brasil")
    assert linhas(crisis, "SELECT abrigo_id, crisis_id FROM abrigo_crises") == [(aid, "cemaden-1")]


def test_itens_e_estoque_entram_no_merge_reaproveitando_o_item_que_o_crisis_ja_tem(bancos):
    """ADR 0007: `itens.nome_busca` é único. Item da lista base que o Crisis já tem é reaproveitado (o estoque passa
    a apontar para o id do Crisis); item novo do gestor ganha id novo e o criador remapeado."""
    crisis, brasil = bancos
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('gestor@br.org','h','gestor_abrigo','G')")  # id 4
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo)
                 VALUES (4, 'Abrigo Fictício', -30.03, -51.22, 80, 'temporario')""")  # id 1
    agua_br = b.execute("SELECT id FROM itens WHERE nome_busca='agua'").fetchone()[0]
    novo_br = b.execute("""INSERT INTO itens (nome, nome_busca, grupo, unidade, criado_por)
                           VALUES ('Fraldas', 'fraldas', 'sustento', 'pacotes', 4)""").lastrowid
    b.execute("INSERT INTO abrigo_itens (abrigo_id, item_id, status, quantidade) VALUES (1, ?, 'urgente', 300)", (agua_br,))
    b.execute("INSERT INTO abrigo_itens (abrigo_id, item_id, status) VALUES (1, ?, 'precisa')", (novo_br,))
    b.commit(); b.close()
    c = sqlite3.connect(crisis)  # o Crisis já tem itens com outros ids, entre eles a mesma Água
    _preparar_crisis(c)
    assert c.execute("SELECT COUNT(*) FROM itens").fetchone()[0] == 0  # a semente não vai pelo esquema
    c.execute("INSERT INTO itens (nome, nome_busca, grupo, unidade) VALUES ('Lonas', 'lonas', 'estrutura_ativos', 'unidades')")
    c.execute("INSERT INTO itens (nome, nome_busca, grupo, unidade) VALUES ('Água', 'agua', 'sustento', 'litros')")
    c.commit(); c.close()
    total_br = linhas(brasil, "SELECT COUNT(*) FROM itens")[0][0]
    rel = unir(crisis, brasil)
    assert rel["itens"] == total_br - 1 and rel["abrigo_itens"] == 2  # a Água não foi duplicada
    assert linhas(crisis, "SELECT nome_busca, COUNT(*) FROM itens GROUP BY nome_busca HAVING COUNT(*) > 1") == []
    [(agua_cr,)] = linhas(crisis, "SELECT id FROM itens WHERE nome_busca='agua'")
    g = linhas(crisis, "SELECT id FROM users WHERE email='gestor@br.org'")[0][0]
    [(fraldas, criador)] = linhas(crisis, "SELECT id, criado_por FROM itens WHERE nome_busca='fraldas'")
    assert criador == g and fraldas != novo_br
    [(aid,)] = linhas(crisis, "SELECT id FROM abrigos WHERE nome='Abrigo Fictício'")
    assert sorted(linhas(crisis, "SELECT abrigo_id, item_id, status, quantidade FROM abrigo_itens")) == sorted(
        [(aid, agua_cr, "urgente", 300.0), (aid, fraldas, "precisa", None)])
    assert agua_cr != agua_br


def test_o_estoque_por_cobertura_entra_no_merge_com_tudo_remapeado(bancos):
    """ADR 0019 e 0020: abrigo, item, pedido e pessoa das sete tabelas apontam para os ids do banco unido."""
    crisis, brasil = bancos
    t = "2026-12-28T12:00:00+00:00"
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('gestor@br.org','h','gestor_abrigo','G')")  # id 4
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo)
                 VALUES (4, 'Abrigo Fictício', -30.03, -51.22, 80, 'temporario')""")  # id 1
    agua = b.execute("SELECT id FROM itens WHERE nome_busca='agua'").fetchone()[0]
    novo = b.execute("""INSERT INTO itens (nome, nome_busca, grupo, unidade, criado_por)
                        VALUES ('Fraldinha', 'fraldinha', 'sustento', 'pacotes', 4)""").lastrowid
    b.execute("""INSERT INTO itens_tipo (item_id, tipo, situacao, juntado_em, decidido_por, decidido_em)
                 VALUES (?, 'so_pedido', 'juntado', ?, 4, ?)""", (novo, agua, t))
    b.execute("""INSERT INTO abrigo_estoque (abrigo_id, item_id, estoque, estoque_em, contado_em, contado_por, pedida)
                 VALUES (1, ?, 1500, ?, ?, 4, 200)""", (agua, t, t))
    b.execute("INSERT INTO estoque_contagens (abrigo_id, item_id, quantidade, por, em) VALUES (1, ?, 1500, 4, ?)", (agua, t))
    b.executemany("INSERT INTO abrigo_taxas (abrigo_id, item_id, taxa_anterior, taxa, extra_saude, por, em) "
                  "VALUES (1, ?, ?, ?, 5, 4, ?)", [(agua, 15, 17, t), (agua, 17, 18, t)])
    b.execute("INSERT INTO abrigo_margem (abrigo_id, margem, por, em) VALUES (1, 0.3, 4, ?)", (t,))
    pedido = b.execute("INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado) VALUES (1, ?, 200, 'recebido')",
                       (agua,)).lastrowid
    b.execute("INSERT INTO pedido_saidas (pedido_id, urgente, prazo, saiu_em, saiu_por) VALUES (?, 1, ?, ?, 4)", (pedido, t, t))
    b.execute("INSERT INTO pedido_recebimentos (pedido_id, enviada, recebida, por, em) VALUES (?, 200, 160, 4, ?)", (pedido, t))
    b.execute("INSERT INTO pedido_contestacoes (pedido_id, extra, motivo, por, em, aceita, decidido_por, decidido_em) "
              "VALUES (?, 50, 'Fictício', 4, ?, 1, 4, ?)", (pedido, t, t))
    b.commit(); b.close()
    c = sqlite3.connect(crisis)  # o Crisis já tem abrigo, item e pedido com esses ids: os do Brasil ganham outros
    _preparar_crisis(c)
    c.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (7,'Do Crisis',-23,-46,10,'permanente')")
    c.execute("INSERT INTO itens (nome, nome_busca, grupo, unidade) VALUES ('Lonas', 'lonas', 'estrutura_ativos', 'unidades')")
    c.execute("INSERT INTO pedidos (abrigo_id, item_id, quantidade) VALUES (1, 1, 5)")
    c.commit(); c.close()
    unir(crisis, brasil)

    def um(sql):
        [linha] = linhas(crisis, sql)
        return linha
    (g,), (aid,) = um("SELECT id FROM users WHERE email='gestor@br.org'"), um("SELECT id FROM abrigos WHERE nome='Abrigo Fictício'")
    (agua2,), (novo2,) = um("SELECT id FROM itens WHERE nome_busca='agua'"), um("SELECT id FROM itens WHERE nome_busca='fraldinha'")
    (ped2,) = um("SELECT id FROM pedidos WHERE estado='recebido'")
    assert (g, aid, agua2, novo2, ped2) != (4, 1, agua, novo, pedido) and aid != 1 and agua2 != agua and ped2 != pedido
    assert um("SELECT item_id, juntado_em, decidido_por FROM itens_tipo WHERE situacao='juntado'") == (novo2, agua2, g)
    assert um("SELECT abrigo_id, item_id, estoque, contado_por, pedida FROM abrigo_estoque") == (aid, agua2, 1500, g, 200)
    assert um("SELECT abrigo_id, item_id, quantidade, por FROM estoque_contagens") == (aid, agua2, 1500, g)
    assert linhas(crisis, "SELECT abrigo_id, item_id, taxa, por FROM abrigo_taxas ORDER BY id") == [  # a última é a que vale
        (aid, agua2, 17, g), (aid, agua2, 18, g)]
    assert um("SELECT abrigo_id, margem, por FROM abrigo_margem") == (aid, 0.3, g)
    assert um("SELECT pedido_id, urgente, saiu_por FROM pedido_saidas") == (ped2, 1, g)
    assert um("SELECT pedido_id, enviada, recebida, por FROM pedido_recebimentos") == (ped2, 200, 160, g)
    assert um("SELECT pedido_id, extra, por, decidido_por FROM pedido_contestacoes") == (ped2, 50, g, g)


def test_familias_e_abrigados_entram_no_merge_com_abrigo_e_familia_remapeados(bancos):
    crisis, brasil = bancos
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('gestor@br.org','h','gestor_abrigo','G')")  # id 4
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, municipio_ibge, uf, capacidade, tipo)
                 VALUES (4, 'Abrigo Fictício', -30.03, -51.22, 4314902, 'RS', 80, 'temporario')""")  # id 1
    b.execute("INSERT INTO familias (abrigo_id) VALUES (1)")  # id 1
    b.execute("""INSERT INTO abrigados (abrigo_id, familia_id, nome, nome_mae, cpf, nome_busca, entrada_em)
                 VALUES (1, 1, 'Pessoa Fictícia Um', 'Mãe Fictícia', '12345678901', 'pessoa ficticia um', '2026-11-18T10:00:00')""")
    b.execute("""INSERT INTO abrigados (abrigo_id, nome, nome_mae, nome_busca, entrada_em)
                 VALUES (1, 'Pessoa Fictícia Dois', 'Mãe Fictícia Dois', 'pessoa ficticia dois', '2026-11-18T11:00:00')""")
    b.commit(); b.close()
    c = sqlite3.connect(crisis)  # o Crisis já tem abrigo e família com id 1: os do Brasil ganham outros ids
    _preparar_crisis(c)
    c.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (7,'Do Crisis',-23,-46,10,'permanente')")
    c.execute("INSERT INTO familias (abrigo_id) VALUES (1)")
    c.commit(); c.close()
    rel = unir(crisis, brasil)
    assert rel["familias"] == 1 and rel["abrigados"] == 2
    [(aid,)] = linhas(crisis, "SELECT id FROM abrigos WHERE nome='Abrigo Fictício'")
    [(fid, fab)] = linhas(crisis, "SELECT id, abrigo_id FROM familias WHERE id > 1")
    assert aid != 1 and fid != 1 and fab == aid
    assert linhas(crisis, "SELECT abrigo_id, familia_id, cpf, origem FROM abrigados ORDER BY id") == [
        (aid, fid, "12345678901", "brasil"), (aid, None, None, "brasil")]


def test_registro_de_buscas_entra_no_merge_com_usuario_remapeado(bancos):
    """ADR 0008: a auditoria da busca entre abrigos sobrevive ao merge, apontando para o usuário certo."""
    crisis, brasil = bancos
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('gestor@br.org','h','gestor_abrigo','G')")  # id 4
    b.execute("""INSERT INTO buscas_abrigados_log (user_id, consulta, buscado_em, resultados)
                 VALUES (4, 'Pessoa Fictícia', '2026-11-18T13:00:00+00:00', 2)""")
    b.execute("""INSERT INTO buscas_abrigados_log (user_id, consulta, buscado_em, resultados)
                 VALUES (3, 'ninguem', '2026-11-18T13:05:00+00:00', 0)""")  # Ana: mesmo e-mail no Crisis (id 7)
    b.commit(); b.close()
    rel = unir(crisis, brasil)
    assert rel["buscas_abrigados_log"] == 2
    [(g,)] = linhas(crisis, "SELECT id FROM users WHERE email='gestor@br.org'")
    assert linhas(crisis, "SELECT user_id, consulta, buscado_em, resultados, origem FROM buscas_abrigados_log ORDER BY id") == [
        (g, "Pessoa Fictícia", "2026-11-18T13:00:00+00:00", 2, "brasil"), (7, "ninguem", "2026-11-18T13:05:00+00:00", 0, "brasil")]
    assert g != 4


def test_regionais_entram_no_merge_com_usuario_e_confirmador_remapeados(bancos):
    """ADR 0010: o cadastro do Regional (sem id próprio, a chave é o usuário) sobrevive ao merge."""
    crisis, brasil = bancos
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('regional@br.org','h','gestor_regional','R')")  # id 4
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('pendente@br.org','h','gestor_regional','P')")  # id 5
    b.execute("""INSERT INTO regionais (user_id, orgao, status, confirmado_por, confirmado_em)
                 VALUES (4, 'Defesa Civil Fictícia', 'confirmado', 3, '2026-12-09T10:00:00+00:00')""")  # 3: Ana, id 7 no Crisis
    b.execute("INSERT INTO regionais (user_id, orgao) VALUES (5, 'Defesa Civil Fictícia 2')")
    b.commit(); b.close()
    rel = unir(crisis, brasil)
    assert rel["regionais"] == 2
    [(r,)] = linhas(crisis, "SELECT id FROM users WHERE email='regional@br.org'")
    [(p,)] = linhas(crisis, "SELECT id FROM users WHERE email='pendente@br.org'")
    assert r != 4 and p != 5
    assert linhas(crisis, "SELECT user_id, orgao, status, confirmado_por, origem FROM regionais ORDER BY user_id") == [
        (r, "Defesa Civil Fictícia", "confirmado", 7, "brasil"), (p, "Defesa Civil Fictícia 2", "pendente", None, "brasil")]


def test_cobertura_assumido_e_verificacoes_entram_no_merge_remapeados(bancos):
    """ADR 0011: municípios do Regional, o registro deles, abrigo assumido e quem verificou apontam para os ids novos."""
    crisis, brasil = bancos
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('regional@br.org','h','gestor_regional','R')")  # id 4
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('gestor@br.org','h','gestor_abrigo','G')")  # id 5
    b.execute("INSERT INTO regionais (user_id, orgao, status) VALUES (4, 'Defesa Civil Fictícia', 'confirmado')")
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, municipio_ibge, uf, capacidade, tipo)
                 VALUES (5, 'Abrigo Fictício', -29.91, -51.18, 4304606, 'RS', 80, 'temporario')""")  # id 1
    b.execute("INSERT INTO regional_municipios (regional_id, municipio_ibge) VALUES (4, 4304606)")
    b.execute("INSERT INTO regional_municipios (regional_id, municipio_ibge) VALUES (4, 4314902)")
    b.execute("INSERT INTO abrigo_regional (abrigo_id, regional_id, atribuido_em) VALUES (1, 4, '2026-12-09T10:00:00+00:00')")
    b.execute("INSERT INTO abrigo_verificacoes (abrigo_id, regional_id, verificado_em) VALUES (1, 4, '2026-12-09T11:00:00+00:00')")
    b.execute("""INSERT INTO regional_municipios_log (regional_id, municipio_ibge, acao, em)
                 VALUES (4, 4304606, 'incluiu', '2026-12-09T09:00:00+00:00')""")
    b.commit(); b.close()
    c = sqlite3.connect(crisis)  # o Crisis já tem um abrigo com id 1: o do Brasil ganha outro id
    _preparar_crisis(c)
    c.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (7,'Do Crisis',-23,-46,10,'permanente')")
    c.commit(); c.close()
    rel = unir(crisis, brasil)
    assert (rel["regional_municipios"], rel["abrigo_regional"], rel["abrigo_verificacoes"], rel["regional_municipios_log"]) == (2, 1, 1, 1)
    [(r,)] = linhas(crisis, "SELECT id FROM users WHERE email='regional@br.org'")
    [(aid,)] = linhas(crisis, "SELECT id FROM abrigos WHERE nome='Abrigo Fictício'")
    assert r != 4 and aid != 1
    assert linhas(crisis, "SELECT regional_id, municipio_ibge, origem FROM regional_municipios ORDER BY municipio_ibge") == [
        (r, 4304606, "brasil"), (r, 4314902, "brasil")]
    assert linhas(crisis, "SELECT abrigo_id, regional_id FROM abrigo_regional") == [(aid, r)]
    assert linhas(crisis, "SELECT abrigo_id, regional_id, verificado_em FROM abrigo_verificacoes") == [
        (aid, r, "2026-12-09T11:00:00+00:00")]
    assert linhas(crisis, "SELECT regional_id, municipio_ibge, acao FROM regional_municipios_log") == [(r, 4304606, "incluiu")]


def test_pedidos_entram_no_merge_com_abrigo_item_fonte_e_autores_remapeados(bancos):
    """Sprint regional-pedidos: o pedido aponta para o abrigo de destino, o item, o abrigo de origem, quem enviou e
    quem escalou; tudo isso ganha os ids novos."""
    crisis, brasil = bancos
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('gestor@br.org','h','gestor_abrigo','G')")  # id 4
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('regional@br.org','h','gestor_regional','R')")  # id 5
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, municipio_ibge, uf, capacidade, tipo)
                 VALUES (4, 'Abrigo Destino Fictício', -30.03, -51.22, 4314902, 'RS', 80, 'temporario')""")  # id 1
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, municipio_ibge, uf, capacidade, tipo)
                 VALUES (4, 'Abrigo Origem Fictício', -30.04, -51.23, 4314902, 'RS', 80, 'temporario')""")  # id 2
    agua_br = b.execute("SELECT id FROM itens WHERE nome_busca='agua'").fetchone()[0]
    b.execute("""INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado, fonte_tipo, fonte_abrigo_id, enviado_por)
                 VALUES (1, ?, 200, 'a_caminho', 'abrigo', 2, 5)""", (agua_br,))
    b.execute("""INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado, escalado_por, escalado_em)
                 VALUES (1, ?, 100, 'escalado', 5, '2026-12-14T10:00:00+00:00')""", (agua_br,))
    b.commit(); b.close()
    c = sqlite3.connect(crisis)  # o Crisis já tem abrigos, usuários e a Água com outros ids
    _preparar_crisis(c)
    c.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (7,'Do Crisis',-23,-46,10,'permanente')")
    c.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (7,'Do Crisis 2',-23,-46,10,'permanente')")
    c.execute("INSERT INTO itens (nome, nome_busca, grupo, unidade) VALUES ('Lonas', 'lonas', 'estrutura_ativos', 'unidades')")
    c.execute("INSERT INTO itens (nome, nome_busca, grupo, unidade) VALUES ('Água', 'agua', 'sustento', 'litros')")
    c.commit(); c.close()
    rel = unir(crisis, brasil)
    assert rel["pedidos"] == 2
    [(destino,)] = linhas(crisis, "SELECT id FROM abrigos WHERE nome='Abrigo Destino Fictício'")
    [(origem,)] = linhas(crisis, "SELECT id FROM abrigos WHERE nome='Abrigo Origem Fictício'")
    [(agua_cr,)] = linhas(crisis, "SELECT id FROM itens WHERE nome_busca='agua'")
    [(regional,)] = linhas(crisis, "SELECT id FROM users WHERE email='regional@br.org'")
    assert (destino, origem) != (1, 2) and agua_cr != agua_br and regional != 5
    assert linhas(crisis, """SELECT abrigo_id, item_id, quantidade, estado, fonte_tipo, fonte_abrigo_id, enviado_por,
                             escalado_por, escalado_em, origem FROM pedidos ORDER BY quantidade DESC""") == [
        (destino, agua_cr, 200.0, "a_caminho", "abrigo", origem, regional, None, None, "brasil"),
        (destino, agua_cr, 100.0, "escalado", None, None, None, regional, "2026-12-14T10:00:00+00:00", "brasil")]


def test_cancelamentos_entram_no_merge_com_o_pedido_e_quem_cancelou_remapeados(bancos):
    """Contrato A da sprint regional-lote-1: `pedido_cancelamentos` tem o pedido como chave e quem cancelou como usuário;
    os dois ganham os ids novos, e o motivo e a data vão como estão."""
    crisis, brasil = bancos
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('gestor@br.org','h','gestor_abrigo','G')")  # id 4
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('regional@br.org','h','gestor_regional','R')")  # id 5
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, municipio_ibge, uf, capacidade, tipo)
                 VALUES (4, 'Abrigo Destino Fictício', -30.03, -51.22, 4314902, 'RS', 80, 'temporario')""")  # id 1
    agua_br = b.execute("SELECT id FROM itens WHERE nome_busca='agua'").fetchone()[0]
    b.execute("""INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado, fonte_tipo, fonte_nome, enviado_por)
                 VALUES (1, ?, 200, 'cancelado', 'doador', 'Doador Fictício', 5)""", (agua_br,))  # id 1
    b.execute("""INSERT INTO pedido_cancelamentos (pedido_id, motivo, cancelado_por, cancelado_em)
                 VALUES (1, 'Carga errada, volta para o estoque', 5, '2026-12-16T10:00:00+00:00')""")
    b.commit(); b.close()
    c = sqlite3.connect(crisis)  # o Crisis já tem um pedido com o id 1: o do Brasil ganha outro id
    _preparar_crisis(c)
    c.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (7,'Do Crisis',-23,-46,10,'permanente')")
    lonas = c.execute("INSERT INTO itens (nome, nome_busca, grupo, unidade) VALUES ('Lonas', 'lonas', 'estrutura_ativos', 'unidades')").lastrowid
    c.execute("INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado, origem) VALUES (1, ?, 5, 'aberto', 'crisis')", (lonas,))
    c.commit(); c.close()
    rel = unir(crisis, brasil)
    assert (rel["pedidos"], rel["pedido_cancelamentos"]) == (1, 1)
    [(pedido,)] = linhas(crisis, "SELECT id FROM pedidos WHERE origem='brasil'")
    [(regional,)] = linhas(crisis, "SELECT id FROM users WHERE email='regional@br.org'")
    assert pedido != 1 and regional != 5
    assert linhas(crisis, "SELECT pedido_id, motivo, cancelado_por, cancelado_em, origem FROM pedido_cancelamentos") == [
        (pedido, "Carga errada, volta para o estoque", regional, "2026-12-16T10:00:00+00:00", "brasil")]
    assert linhas(crisis, "PRAGMA foreign_key_check") == []


def test_centros_entram_no_merge_com_id_colidindo_e_o_pedido_que_sai_do_centro_aponta_para_o_id_novo(bancos):
    """ADR 0013: `centros` marca uma linha de `abrigos`; o id do centro, quem o criou e `pedidos.fonte_abrigo_id` ganham
    os ids novos, e nenhuma chave estrangeira fica solta."""
    crisis, brasil = bancos
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('gestor@br.org','h','gestor_abrigo','G')")  # id 4
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('regional@br.org','h','gestor_regional','R')")  # id 5
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, municipio_ibge, uf, capacidade, tipo)
                 VALUES (4, 'Abrigo Destino Fictício', -30.03, -51.22, 4314902, 'RS', 80, 'temporario')""")  # id 1
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, municipio_ibge, uf, capacidade, tipo)
                 VALUES (5, 'Centro Fictício Norte', -30.04, -51.23, 4314902, 'RS', 1, 'permanente')""")  # id 2
    b.execute("INSERT INTO centros (abrigo_id) VALUES (2)")
    agua_br = b.execute("SELECT id FROM itens WHERE nome_busca='agua'").fetchone()[0]
    b.execute("""INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado, fonte_tipo, fonte_abrigo_id, fonte_nome,
                 enviado_por) VALUES (1, ?, 200, 'a_caminho', 'centro', 2, 'Centro Fictício Norte', 5)""", (agua_br,))
    b.commit(); b.close()
    c = sqlite3.connect(crisis)  # o Crisis já tem abrigos com os ids 1 e 2: os do Brasil ganham outros ids
    _preparar_crisis(c)
    c.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (7,'Do Crisis',-23,-46,10,'permanente')")
    c.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (7,'Do Crisis 2',-23,-46,10,'permanente')")
    c.commit(); c.close()
    rel = unir(crisis, brasil)
    assert (rel["abrigos"], rel["centros"], rel["pedidos"]) == (2, 1, 1)
    [(destino,)] = linhas(crisis, "SELECT id FROM abrigos WHERE nome='Abrigo Destino Fictício'")
    [(centro, gestor)] = linhas(crisis, "SELECT id, gestor_id FROM abrigos WHERE nome='Centro Fictício Norte'")
    [(regional,)] = linhas(crisis, "SELECT id FROM users WHERE email='regional@br.org'")
    assert centro not in (1, 2) and gestor == regional and regional != 5
    assert linhas(crisis, "SELECT abrigo_id, origem FROM centros") == [(centro, "brasil")]
    assert linhas(crisis, "SELECT abrigo_id, fonte_tipo, fonte_abrigo_id, fonte_nome, enviado_por FROM pedidos") == [
        (destino, "centro", centro, "Centro Fictício Norte", regional)]
    assert linhas(crisis, "PRAGMA foreign_key_check") == []


def test_banco_unido_ganha_as_vistas_quando_a_api_o_abre_e_o_centro_so_aparece_em_vista_lugares(bancos):
    """O merge só cria tabelas: abrir o banco do Crisis pelo db.conectar cria `vista_abrigos` e `vista_lugares`."""
    crisis, brasil = bancos
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('gestor@br.org','h','gestor_abrigo','G')")  # id 4
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, municipio_ibge, uf, capacidade, tipo)
                 VALUES (4, 'Abrigo Fictício', -30.03, -51.22, 4314902, 'RS', 80, 'temporario')""")
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, municipio_ibge, uf, capacidade, tipo, sensivel)
                 VALUES (4, 'Centro Fictício Norte', -30.04, -51.23, 4314902, 'RS', 1, 'permanente', 1)""")
    b.execute("INSERT INTO centros (abrigo_id) VALUES (2)")
    b.commit(); b.close()
    unir(crisis, brasil)
    db._prontos.clear()
    unido = db.conectar(replace(carregar(), db_path=crisis))
    try:
        abrigos = unido.execute("SELECT nome FROM vista_abrigos ORDER BY nome").fetchall()
        lugares = unido.execute("SELECT nome, centro, capacidade, sensivel FROM vista_lugares ORDER BY nome").fetchall()
    finally:
        unido.close()
    assert [tuple(r) for r in abrigos] == [("Abrigo Fictício",)]
    assert [tuple(r) for r in lugares] == [("Abrigo Fictício", 0, 80, 0), ("Centro Fictício Norte", 1, None, 0)]


def test_banco_unido_ganha_os_indices_quando_a_api_o_abre(bancos):
    """ADR 0016: o merge só copia tabelas; os `CREATE INDEX IF NOT EXISTS` rodam quando db.conectar abre o banco unido."""
    crisis, brasil = bancos
    unir(crisis, brasil)
    db._prontos.clear()
    unido = db.conectar(replace(carregar(), db_path=crisis))
    try:
        existentes = {r[0] for r in unido.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    finally:
        unido.close()
    assert set(NOMES) <= existentes


def test_ident_valida_e_coloca_aspas():
    import pytest
    from middleware.brasil.merge_brasil import _ident
    assert _ident("abrigo_itens") == '"abrigo_itens"'
    assert _ident("_x1") == '"_x1"'
    for ruim in ("a;drop", 'a"b', "1abc", "", "a b", "a-b", "main.users", "a\n", None):
        with pytest.raises(ValueError):
            _ident(ruim)


def test_tabelas_da_busca_do_regional_e_da_ong_entram_no_merge_remapeadas(bancos):
    """ADR 0017 e 0018: as cinco tabelas do lote 2 sobrevivem ao merge, com cada id apontando para a linha certa, inclusive
    as de chave composta; o fim do vínculo (`encerrado_em`) chega igual."""
    crisis, brasil = bancos
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('gestor@br.org','h','gestor_abrigo','G')")  # id 4
    for nome in ("Criado pela ONG", "Trazido que saiu"):  # ids 1 e 2
        b.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (4, ?, -30, -51, 10, 'temporario')",
                  (nome,))
    item = b.execute("""INSERT INTO itens (nome, nome_busca, grupo, unidade, criado_por)
                        VALUES ('Fraldas', 'fraldas', 'sustento', 'pacotes', 4)""").lastrowid
    b.execute("INSERT INTO buscas_abrigados_log (user_id, consulta, buscado_em, resultados) VALUES (4, 'joana reis', 't', 1)")
    b.execute("INSERT INTO buscas_abrigados_resultados (busca_id, abrigo_id) VALUES (1, 2)")
    b.execute("INSERT INTO ong_abrigos (abrigo_id, ong_id, relacao, desde) VALUES (1, 3, 'criado', 'd1')")  # 3: Ana, 7 no Crisis
    b.execute("INSERT INTO ong_abrigos (abrigo_id, ong_id, relacao, desde, encerrado_em) VALUES (2, 3, 'trazido', 'd2', 'fim')")
    b.execute("""INSERT INTO ong_convites (ong_id, tipo, abrigo_id, email, codigo_hash, estado, criado_em, expira_em, gestor_id)
                 VALUES (3, 'gestao', 1, 'gestor@br.org', 'hash1', 'aceito', 'c', 'e', 4)""")
    b.execute("INSERT INTO ong_pedidos (ong_id, item_id, modo, criado_em) VALUES (3, ?, 'por_abrigo', 'p')", (item,))  # id 1
    b.execute("INSERT INTO ong_pedido_partes (ong_pedido_id, abrigo_id, quantidade, efeito) VALUES (1, 1, 5, 'criado')")
    b.commit(); b.close()
    c = sqlite3.connect(crisis)  # o Crisis já tem abrigo, busca e pedido da ONG com id 1: os do Brasil ganham outros ids
    _preparar_crisis(c)
    c.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (7,'Do Crisis',-23,-46,10,'permanente')")
    c.execute("INSERT INTO itens (nome, nome_busca, grupo, unidade) VALUES ('Lonas', 'lonas', 'estrutura_ativos', 'unidades')")
    c.execute("INSERT INTO buscas_abrigados_log (user_id, consulta, buscado_em, resultados) VALUES (7, 'do crisis', 't', 0)")
    c.execute("INSERT INTO ong_pedidos (ong_id, item_id, modo, criado_em) VALUES (7, 1, 'por_abrigo', 'p')")
    c.commit(); c.close()
    rel = unir(crisis, brasil)
    assert [rel[t] for t in ("buscas_abrigados_resultados", "ong_abrigos", "ong_convites", "ong_pedidos", "ong_pedido_partes")] == [
        1, 2, 1, 1, 1]
    [(g,)] = linhas(crisis, "SELECT id FROM users WHERE email='gestor@br.org'")
    [(criado,)] = linhas(crisis, "SELECT id FROM abrigos WHERE nome='Criado pela ONG'")
    [(saiu,)] = linhas(crisis, "SELECT id FROM abrigos WHERE nome='Trazido que saiu'")
    [(fraldas,)] = linhas(crisis, "SELECT id FROM itens WHERE nome_busca='fraldas'")
    [(busca,)] = linhas(crisis, "SELECT id FROM buscas_abrigados_log WHERE consulta='joana reis'")
    [(pedido,)] = linhas(crisis, "SELECT id FROM ong_pedidos WHERE item_id=?", fraldas)
    assert len({g, criado, saiu, busca, pedido}) > 1 and 1 not in (criado, busca, pedido)
    assert linhas(crisis, "SELECT busca_id, abrigo_id FROM buscas_abrigados_resultados") == [(busca, saiu)]
    assert linhas(crisis, "SELECT abrigo_id, ong_id, relacao, encerrado_em FROM ong_abrigos ORDER BY desde") == [
        (criado, 7, "criado", None), (saiu, 7, "trazido", "fim")]
    assert linhas(crisis, "SELECT ong_id, abrigo_id, gestor_id, estado FROM ong_convites") == [(7, criado, g, "aceito")]
    assert linhas(crisis, "SELECT ong_id FROM ong_pedidos WHERE id=?", pedido) == [(7,)]
    assert linhas(crisis, "SELECT ong_pedido_id, abrigo_id, quantidade FROM ong_pedido_partes") == [(pedido, criado, 5)]
