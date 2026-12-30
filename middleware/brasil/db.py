"""Banco próprio do Dash Brasil (ADR 0002).

Mesmo esquema do Crisis (init_db.py + colunas adicionadas por middleware/main.py),
mais a coluna `origem` em cada tabela e colunas/tabelas exclusivas do Brasil.
O banco do Crisis (DB_PATH) nunca é aberto aqui.
"""
import sqlite3

from .config import Config

ESQUEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT DEFAULT "volunteer",
    name TEXT, phone TEXT, telegram_id INTEGER, username TEXT,
    skills TEXT DEFAULT "[]",
    languages TEXT DEFAULT "[]",
    lat REAL DEFAULT 0, lon REAL DEFAULT 0,
    radius_km REAL DEFAULT 500,
    org_name TEXT, org_cnpj TEXT,
    available BOOLEAN DEFAULT 1,
    approved BOOLEAN DEFAULT 1,
    link_code TEXT UNIQUE,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil'
);
CREATE TABLE IF NOT EXISTS crises (
    id TEXT PRIMARY KEY, title TEXT,
    country TEXT, country_iso3 TEXT,
    lat REAL, lon REAL,
    severity REAL DEFAULT 0,
    urgency TEXT, crisis_type TEXT, source TEXT,
    people_affected INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil',
    municipio_ibge INTEGER,
    uf TEXT,
    verificacao TEXT DEFAULT 'verificada' CHECK(verificacao IN ('verificada','nao_verificada','descartada')),
    link_fonte TEXT,
    municipios_afetados TEXT DEFAULT '[]',
    visto_em TEXT,
    expira_em TEXT
);
CREATE TABLE IF NOT EXISTS missions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT, description TEXT,
    lat REAL, lon REAL, location TEXT,
    skills_needed TEXT, urgency TEXT DEFAULT "Media",
    status TEXT DEFAULT "Pendente",
    org_id INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    crisis_id TEXT, telegram_id INTEGER, user_id INTEGER, username TEXT,
    origem TEXT DEFAULT 'brasil'
);
CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    crisis_id TEXT, mission_id INTEGER,
    volunteer_id INTEGER,
    score REAL, status TEXT DEFAULT "pending",
    notified_at TEXT, responded_at TEXT,
    origem TEXT DEFAULT 'brasil'
);
CREATE TABLE IF NOT EXISTS subscriptions (
    user_id INTEGER, country_iso3 TEXT,
    origem TEXT DEFAULT 'brasil',
    PRIMARY KEY (user_id, country_iso3)
);
CREATE TABLE IF NOT EXISTS classifications_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    crisis_id TEXT, severity REAL,
    urgency TEXT, crisis_type TEXT,
    confidence REAL, justification TEXT,
    needs_review BOOLEAN, trend TEXT,
    classified_at TEXT,
    origem TEXT DEFAULT 'brasil'
);
CREATE TABLE IF NOT EXISTS crisis_associations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    crisis_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('volunteer','org')),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil',
    UNIQUE(crisis_id, user_id)
);
CREATE TABLE IF NOT EXISTS campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    org_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    crisis_id TEXT DEFAULT '',
    skills_needed TEXT DEFAULT '[]',
    target_volunteers INTEGER DEFAULT 10,
    start_date TEXT DEFAULT '',
    end_date TEXT DEFAULT '',
    urgency TEXT DEFAULT 'media',
    status TEXT DEFAULT 'active',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil'
);
CREATE TABLE IF NOT EXISTS telegram_subscribers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER NOT NULL,
    username TEXT,
    country TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil',
    UNIQUE(telegram_id, country)
);
CREATE TABLE IF NOT EXISTS campaign_volunteers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER REFERENCES campaigns(id),
    volunteer_id INTEGER REFERENCES users(id),
    status TEXT DEFAULT 'selected',
    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil',
    UNIQUE(campaign_id, volunteer_id)
);
-- exclusivas do Dash Brasil
CREATE TABLE IF NOT EXISTS fontes_status (
    fonte TEXT PRIMARY KEY,
    ok INTEGER,
    eventos INTEGER DEFAULT 0,
    erro TEXT,
    tentativa_em TEXT,
    ultimo_ok_em TEXT
);
CREATE TABLE IF NOT EXISTS notificacoes_pendentes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canal TEXT NOT NULL,
    user_id INTEGER,
    crisis_id TEXT,
    mensagem TEXT,
    criada_em TEXT DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil'
);
-- gestão de abrigos (ADR 0005): o abrigo nasce não verificado e já funciona
CREATE TABLE IF NOT EXISTS abrigos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gestor_id INTEGER NOT NULL REFERENCES users(id),
    nome TEXT NOT NULL,
    endereco TEXT DEFAULT '',
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    municipio_ibge INTEGER,
    uf TEXT,
    capacidade INTEGER NOT NULL CHECK(capacidade > 0),
    tipo TEXT NOT NULL CHECK(tipo IN ('permanente','temporario')),
    ativo INTEGER DEFAULT 1,
    sensivel INTEGER DEFAULT 0,
    verificado INTEGER DEFAULT 0,
    verificado_em TEXT,
    criado_em TEXT DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil'
);
-- centro de distribuição (ADR 0013): a linha de `abrigos` que é um centro
CREATE TABLE IF NOT EXISTS centros (
    abrigo_id INTEGER PRIMARY KEY REFERENCES abrigos(id),
    origem TEXT DEFAULT 'brasil'
);
-- toda leitura de `abrigos` passa por uma destas vistas (ADR 0013), menos a cópia do merge. IF NOT EXISTS não atualiza a
-- vista de um banco que já a tem: mudar uma delas pede DROP VIEW antes do CREATE, com autorização
-- só os abrigos, o padrão
CREATE VIEW IF NOT EXISTS vista_abrigos AS
SELECT * FROM abrigos WHERE id NOT IN (SELECT abrigo_id FROM centros);
-- abrigos e centros; o centro sai sem capacidade nem tipo, para nunca entrar numa soma, e nunca é sensível
CREATE VIEW IF NOT EXISTS vista_lugares AS
SELECT l.id, l.gestor_id, l.nome, l.endereco, l.lat, l.lon, l.municipio_ibge, l.uf, l.ativo, l.verificado,
    l.verificado_em, l.criado_em, c.abrigo_id IS NOT NULL AS centro,
    CASE WHEN c.abrigo_id IS NULL THEN l.capacidade END AS capacidade,
    CASE WHEN c.abrigo_id IS NULL THEN l.tipo END AS tipo,
    CASE WHEN c.abrigo_id IS NULL THEN l.sensivel ELSE 0 END AS sensivel
FROM abrigos l LEFT JOIN centros c ON c.abrigo_id = l.id;
CREATE TABLE IF NOT EXISTS abrigo_crises (
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    crisis_id TEXT NOT NULL,
    PRIMARY KEY (abrigo_id, crisis_id)
);
-- estoque e necessidades dos abrigos (ADR 0007): lista de itens compartilhada, que cresce
CREATE TABLE IF NOT EXISTS itens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    nome_busca TEXT NOT NULL UNIQUE,
    grupo TEXT NOT NULL CHECK(grupo IN ('sustento','profissionais','energia_mobilidade','estrutura_ativos')),
    unidade TEXT NOT NULL DEFAULT 'unidades',
    so_necessidade INTEGER NOT NULL DEFAULT 0 CHECK(so_necessidade IN (0,1)),
    criado_por INTEGER REFERENCES users(id),
    criado_em TEXT DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil'
);
CREATE TABLE IF NOT EXISTS abrigo_itens (
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    item_id INTEGER NOT NULL REFERENCES itens(id),
    status TEXT NOT NULL CHECK(status IN ('urgente','precisa','ok','sobrando')),
    quantidade REAL CHECK(quantidade IS NULL OR quantidade >= 0),
    atualizado_em TEXT DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil',
    PRIMARY KEY (abrigo_id, item_id)
);
-- lista base (nome_busca = texto.normalizar(nome)); INSERT OR IGNORE: roda em toda subida sem duplicar
INSERT OR IGNORE INTO itens (nome, nome_busca, grupo, unidade, so_necessidade) VALUES
    ('Alimentos', 'alimentos', 'sustento', 'kg', 0),
    ('Cesta básica', 'cesta basica', 'sustento', 'cestas', 0),
    ('Água', 'agua', 'sustento', 'litros', 0),
    ('Equipe de saúde', 'equipe de saude', 'profissionais', 'pessoas', 1),
    ('Bombeiros', 'bombeiros', 'profissionais', 'pessoas', 1),
    ('Polícia', 'policia', 'profissionais', 'pessoas', 1),
    ('Gasolina', 'gasolina', 'energia_mobilidade', 'litros', 0),
    ('Etanol', 'etanol', 'energia_mobilidade', 'litros', 0),
    ('Diesel', 'diesel', 'energia_mobilidade', 'litros', 0),
    ('AVGAS', 'avgas', 'energia_mobilidade', 'litros', 0),
    ('Carro', 'carro', 'energia_mobilidade', 'veículos', 1),
    ('Caminhão', 'caminhao', 'energia_mobilidade', 'veículos', 1),
    ('Ambulância', 'ambulancia', 'energia_mobilidade', 'veículos', 1),
    ('Colchões', 'colchoes', 'estrutura_ativos', 'unidades', 0),
    ('Cobertores', 'cobertores', 'estrutura_ativos', 'unidades', 0),
    ('Roupas', 'roupas', 'estrutura_ativos', 'peças', 0),
    ('Ferramentas', 'ferramentas', 'estrutura_ativos', 'unidades', 0);
-- abrigados (ADR 0006): dados pessoais só para o gestor do abrigo; CPF opcional, só 11 dígitos
CREATE TABLE IF NOT EXISTS familias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    criada_em TEXT DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil'
);
CREATE TABLE IF NOT EXISTS abrigados (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    familia_id INTEGER REFERENCES familias(id),
    nome TEXT NOT NULL,
    nome_mae TEXT NOT NULL,
    cpf TEXT CHECK(cpf IS NULL OR (length(cpf) = 11 AND cpf NOT GLOB '*[^0-9]*')),
    nome_busca TEXT NOT NULL,
    entrada_em TEXT NOT NULL,
    saida_em TEXT,
    necessidades TEXT DEFAULT '[]',
    origem TEXT DEFAULT 'brasil'
);
CREATE INDEX IF NOT EXISTS abrigados_abrigo ON abrigados (abrigo_id, saida_em);
-- auditoria da busca entre abrigos (ADR 0008): quem buscou, o quê, quando e quantos resultados; nenhuma rota lê
CREATE TABLE IF NOT EXISTS buscas_abrigados_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    consulta TEXT NOT NULL,
    buscado_em TEXT NOT NULL,
    resultados INTEGER NOT NULL,
    origem TEXT DEFAULT 'brasil'
);
-- Gestor Regional (ADR 0010): nasce pendente; quem confirma está em acesso.QUEM_CONFIRMA_REGIONAL
CREATE TABLE IF NOT EXISTS regionais (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    orgao TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pendente' CHECK(status IN ('pendente','confirmado')),
    confirmado_por INTEGER REFERENCES users(id),
    confirmado_em TEXT,
    criado_em TEXT DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil'
);
-- cobertura do Gestor Regional (ADR 0011): municípios que ele cobre, abrigo assumido e quem verificou
CREATE TABLE IF NOT EXISTS regional_municipios (
    regional_id INTEGER NOT NULL REFERENCES users(id),
    municipio_ibge INTEGER NOT NULL,
    origem TEXT DEFAULT 'brasil',
    PRIMARY KEY (regional_id, municipio_ibge)
);
CREATE INDEX IF NOT EXISTS regional_municipios_municipio ON regional_municipios (municipio_ibge);
CREATE TABLE IF NOT EXISTS abrigo_regional (
    abrigo_id INTEGER PRIMARY KEY REFERENCES abrigos(id),
    regional_id INTEGER NOT NULL REFERENCES users(id),
    atribuido_em TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil'
);
CREATE TABLE IF NOT EXISTS abrigo_verificacoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    regional_id INTEGER NOT NULL REFERENCES users(id),
    verificado_em TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil'
);
CREATE TABLE IF NOT EXISTS regional_municipios_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    regional_id INTEGER NOT NULL REFERENCES users(id),
    municipio_ibge INTEGER NOT NULL,
    acao TEXT NOT NULL CHECK(acao IN ('incluiu','removeu')),
    em TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil'
);
-- abrigo sensível só com aprovação (ADR 0011): o par Regional + abrigo, no município em que foi aprovado
CREATE TABLE IF NOT EXISTS abrigo_aprovacoes (
    regional_id INTEGER NOT NULL REFERENCES users(id),
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    municipio_ibge INTEGER NOT NULL,
    aprovado_por INTEGER NOT NULL REFERENCES users(id),
    aprovado_em TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil',
    PRIMARY KEY (regional_id, abrigo_id)
);
CREATE TABLE IF NOT EXISTS abrigo_aprovacoes_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    regional_id INTEGER NOT NULL REFERENCES users(id),
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    acao TEXT NOT NULL CHECK(acao IN ('aprovou','revogou','endereco_alterado','endereco_conferido')),
    por INTEGER NOT NULL REFERENCES users(id),
    em TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil'
);
-- pedidos do abrigo (ADR 0012, 0019): o que se pediu fica em abrigo_estoque.pedida; pela API, só pedidos.py grava aqui
CREATE TABLE IF NOT EXISTS pedidos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    item_id INTEGER NOT NULL REFERENCES itens(id),
    quantidade REAL NOT NULL CHECK(quantidade > 0),
    estado TEXT NOT NULL DEFAULT 'aberto'
        CHECK(estado IN ('aberto','escalado','a_caminho','recebido','fechado','cancelado')),
    fonte_tipo TEXT CHECK(fonte_tipo IS NULL OR fonte_tipo IN ('abrigo','centro','doador')),
    fonte_abrigo_id INTEGER REFERENCES abrigos(id),
    fonte_nome TEXT,
    enviado_por INTEGER REFERENCES users(id),
    escalado_por INTEGER REFERENCES users(id),
    criado_em TEXT DEFAULT CURRENT_TIMESTAMP,
    enviado_em TEXT,
    escalado_em TEXT,
    recebido_em TEXT,
    fechado_em TEXT,
    origem TEXT DEFAULT 'brasil'
);
-- cancelamento de um envio a caminho (ADR 0014): quem, quando e por quê; o motivo não vai para gestor de abrigo
CREATE TABLE IF NOT EXISTS pedido_cancelamentos (
    pedido_id INTEGER PRIMARY KEY REFERENCES pedidos(id),
    motivo TEXT NOT NULL,
    cancelado_por INTEGER NOT NULL REFERENCES users(id),
    cancelado_em TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil'
);
-- quais abrigos apareceram numa busca do Regional (ADR 0017); nenhuma rota lê. Uma linha por abrigo distinto
CREATE TABLE IF NOT EXISTS buscas_abrigados_resultados (
    busca_id INTEGER NOT NULL REFERENCES buscas_abrigados_log(id),
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    origem TEXT DEFAULT 'brasil',
    PRIMARY KEY (busca_id, abrigo_id)
);
-- a ONG e o abrigo dela (ADR 0018): criado pela ONG, ou trazido com o aceite do gestor. Vínculo atual = encerrado_em nulo;
-- a linha nunca é apagada. Só ong.abrigos_da_ong e ong.abrigo_da_ong a leem para a ONG
CREATE TABLE IF NOT EXISTS ong_abrigos (
    abrigo_id INTEGER PRIMARY KEY REFERENCES abrigos(id),
    ong_id INTEGER NOT NULL REFERENCES users(id),
    relacao TEXT NOT NULL CHECK(relacao IN ('criado','trazido')),
    desde TEXT NOT NULL,
    encerrado_em TEXT,
    origem TEXT DEFAULT 'brasil',
    CHECK(encerrado_em IS NULL OR relacao = 'trazido')
);
-- convites da ONG e, ao mesmo tempo, o registro de quem geriu o quê (ADR 0018); nunca se apaga linha. O código só em hash
CREATE TABLE IF NOT EXISTS ong_convites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ong_id INTEGER NOT NULL REFERENCES users(id),
    tipo TEXT NOT NULL CHECK(tipo IN ('gestao','entrada')),
    abrigo_id INTEGER REFERENCES abrigos(id),
    email TEXT NOT NULL,
    codigo_hash TEXT NOT NULL UNIQUE,
    estado TEXT NOT NULL DEFAULT 'pendente'
        CHECK(estado IN ('pendente','aceito','recusado','expirado','cancelado','encerrado')),
    tentativas INTEGER NOT NULL DEFAULT 0 CHECK(tentativas >= 0),
    criado_em TEXT NOT NULL,
    expira_em TEXT NOT NULL,
    resolvido_em TEXT,
    gestor_id INTEGER REFERENCES users(id),
    encerrado_em TEXT,
    encerrado_motivo TEXT CHECK(encerrado_motivo IS NULL OR encerrado_motivo IN ('saiu','trocado_pela_ong')),
    origem TEXT DEFAULT 'brasil',
    CHECK(tipo = 'entrada' OR abrigo_id IS NOT NULL)
);
-- um pedido da ONG a vários abrigos, de um item (ADR 0018)
CREATE TABLE IF NOT EXISTS ong_pedidos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ong_id INTEGER NOT NULL REFERENCES users(id),
    item_id INTEGER NOT NULL REFERENCES itens(id),
    modo TEXT NOT NULL CHECK(modo IN ('por_abrigo','igual')),
    total REAL CHECK(total IS NULL OR total > 0),
    criado_em TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil'
);
-- uma parte por abrigo; o pedido normal do abrigo nasce em pedidos._sincronizar
CREATE TABLE IF NOT EXISTS ong_pedido_partes (
    ong_pedido_id INTEGER NOT NULL REFERENCES ong_pedidos(id),
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    quantidade REAL NOT NULL CHECK(quantidade > 0),
    efeito TEXT NOT NULL CHECK(efeito IN ('criado','aumentado','mantido')),
    origem TEXT DEFAULT 'brasil',
    PRIMARY KEY (ong_pedido_id, abrigo_id)
);
-- estoque por cobertura (ADR 0019). O tipo de cada item e a taxa de fábrica, com a fonte; taxa vazia = sem conta, status à mão
CREATE TABLE IF NOT EXISTS itens_tipo (
    item_id INTEGER PRIMARY KEY REFERENCES itens(id),
    tipo TEXT NOT NULL CHECK(tipo IN ('consumo_dia','por_pessoa','so_pedido')),
    base TEXT CHECK(base IS NULL OR base IN ('pessoa','abrigo')),
    taxa REAL CHECK(taxa IS NULL OR taxa > 0),
    extra_saude REAL NOT NULL DEFAULT 0 CHECK(extra_saude >= 0),
    fonte TEXT,
    situacao TEXT NOT NULL DEFAULT 'pendente' CHECK(situacao IN ('pendente','aprovado','juntado')),
    juntado_em INTEGER REFERENCES itens(id),
    decidido_por INTEGER REFERENCES users(id),
    decidido_em TEXT,
    origem TEXT DEFAULT 'brasil',
    CHECK((tipo = 'so_pedido') = (base IS NULL)),
    CHECK(tipo != 'so_pedido' OR taxa IS NULL),
    CHECK(tipo != 'por_pessoa' OR base = 'pessoa'),
    CHECK(juntado_em != item_id),
    CHECK((situacao = 'juntado') = (juntado_em IS NOT NULL))
);
-- INSERT OR IGNORE, como a lista base: roda em toda subida e nunca muda o que já foi decidido
WITH base(nome_busca, tipo, base, taxa, extra_saude, fonte) AS (VALUES
    ('agua', 'consumo_dia', 'pessoa', 15, 5, 'Padrão Sphere: mínimo de 15 L por pessoa por dia'),
    ('alimentos', 'consumo_dia', 'pessoa', NULL, 0, NULL),
    ('cesta basica', 'consumo_dia', 'pessoa', NULL, 0, NULL),
    ('gasolina', 'consumo_dia', 'abrigo', NULL, 0, NULL),
    ('etanol', 'consumo_dia', 'abrigo', NULL, 0, NULL),
    ('diesel', 'consumo_dia', 'abrigo', NULL, 0, NULL),
    ('avgas', 'consumo_dia', 'abrigo', NULL, 0, NULL),
    ('colchoes', 'por_pessoa', 'pessoa', 1, 0, 'Um por pessoa'),
    ('cobertores', 'por_pessoa', 'pessoa', 1, 0, 'Um por pessoa'),
    ('roupas', 'por_pessoa', 'pessoa', NULL, 0, NULL),
    ('equipe de saude', 'so_pedido', NULL, NULL, 0, NULL),
    ('bombeiros', 'so_pedido', NULL, NULL, 0, NULL),
    ('policia', 'so_pedido', NULL, NULL, 0, NULL),
    ('carro', 'so_pedido', NULL, NULL, 0, NULL),
    ('caminhao', 'so_pedido', NULL, NULL, 0, NULL),
    ('ambulancia', 'so_pedido', NULL, NULL, 0, NULL),
    ('ferramentas', 'so_pedido', NULL, NULL, 0, NULL))
INSERT OR IGNORE INTO itens_tipo (item_id, tipo, base, taxa, extra_saude, fonte, situacao)
SELECT i.id, b.tipo, b.base, b.taxa, b.extra_saude, b.fonte, 'aprovado' FROM base b JOIN itens i ON i.nome_busca = b.nome_busca;
-- item criado por gestor: só pedido, até um Regional aprovar
INSERT OR IGNORE INTO itens_tipo (item_id, tipo) SELECT id, 'so_pedido' FROM itens;
-- o item no abrigo ou centro: `estoque` é o que havia em `estoque_em`; `pedida` é o que se pediu e ainda não chegou
CREATE TABLE IF NOT EXISTS abrigo_estoque (
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    item_id INTEGER NOT NULL REFERENCES itens(id),
    estoque REAL CHECK(estoque IS NULL OR estoque >= 0),
    estoque_em TEXT,
    contado_em TEXT,
    contado_por INTEGER REFERENCES users(id),
    status_manual TEXT CHECK(status_manual IS NULL OR status_manual IN ('urgente','precisa','ok','sobrando')),
    status_manual_em TEXT,  -- quando o gestor marcou; vazio = veio da cópia ou do sistema, e a conta o substitui
    pedida REAL CHECK(pedida IS NULL OR pedida > 0),
    nao_usa INTEGER NOT NULL DEFAULT 0 CHECK(nao_usa IN (0,1)),
    atualizado_em TEXT DEFAULT CURRENT_TIMESTAMP,
    origem TEXT DEFAULT 'brasil',
    PRIMARY KEY (abrigo_id, item_id),
    CHECK((estoque IS NULL) = (estoque_em IS NULL))
);
-- cópia de `abrigo_itens`, que ninguém mais lê nem escreve. Linha que já existe nunca muda, então repetir não faz nada.
-- OK com conta possível não vira status à mão (esconderia uma sobra calculada); Ferramentas passou a ser só pedido
INSERT OR IGNORE INTO abrigo_estoque
    (abrigo_id, item_id, estoque, estoque_em, contado_em, status_manual, pedida, atualizado_em)
SELECT abrigo_id, item_id, tinha, CASE WHEN tinha IS NOT NULL THEN em END, CASE WHEN tinha IS NOT NULL THEN em END,
    marcado, pediu, em
FROM (SELECT a.abrigo_id, a.item_id,
        COALESCE(strftime('%Y-%m-%dT%H:%M:%S+00:00', a.atualizado_em), strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')) AS em,
        CASE WHEN a.status IN ('ok','sobrando') THEN a.quantidade END AS tinha,
        CASE WHEN a.status IN ('urgente','precisa') THEN NULLIF(a.quantidade, 0) END AS pediu,
        CASE WHEN a.status != 'ok' OR a.quantidade IS NULL OR t.taxa IS NULL OR l.centro THEN a.status END AS marcado
    FROM abrigo_itens a JOIN itens_tipo t ON t.item_id = a.item_id JOIN vista_lugares l ON l.id = a.abrigo_id
    WHERE NOT (t.tipo = 'so_pedido' AND t.situacao = 'aprovado' AND a.status IN ('ok','sobrando')));
-- cada contagem real, no nome de quem contou; nunca se apaga nem se muda linha
CREATE TABLE IF NOT EXISTS estoque_contagens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    item_id INTEGER NOT NULL REFERENCES itens(id),
    quantidade REAL NOT NULL CHECK(quantidade >= 0),
    estimado_antes REAL,
    por INTEGER NOT NULL REFERENCES users(id),
    em TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil'
);
-- cada mudança de taxa do abrigo; só se acrescenta linha, e a última do item é a que vale (taxa vazia = voltou à de
-- fábrica). No combustível, a taxa é o consumo do abrigo por dia
CREATE TABLE IF NOT EXISTS abrigo_taxas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    item_id INTEGER NOT NULL REFERENCES itens(id),
    taxa_anterior REAL,
    taxa REAL CHECK(taxa IS NULL OR taxa > 0),
    extra_anterior REAL,
    extra_saude REAL CHECK(extra_saude IS NULL OR extra_saude >= 0),
    por INTEGER NOT NULL REFERENCES users(id),
    em TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil',
    CHECK((taxa IS NULL) = (extra_saude IS NULL))
);
-- cada mudança da margem de segurança (0.2 = 20%), do mesmo jeito; sem linha ou vazia, vale a padrão
CREATE TABLE IF NOT EXISTS abrigo_margem (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    abrigo_id INTEGER NOT NULL REFERENCES abrigos(id),
    margem_anterior REAL,
    margem REAL CHECK(margem IS NULL OR margem BETWEEN 0.1 AND 1),
    por INTEGER NOT NULL REFERENCES users(id),
    em TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil'
);
-- envio que sai de um abrigo (ADR 0020): em `pedidos` ele é 'a_caminho'; sem `saiu_em`, ainda aguarda a saída.
-- vencido no prazo: `expirou_em`, e ele fica mesmo se o destino depois disser que chegou (aí `saiu_em` segue vazio)
CREATE TABLE IF NOT EXISTS pedido_saidas (
    pedido_id INTEGER PRIMARY KEY REFERENCES pedidos(id),
    urgente INTEGER NOT NULL CHECK(urgente IN (0,1)),
    prazo TEXT NOT NULL,
    saiu_em TEXT,
    saiu_por INTEGER REFERENCES users(id),
    expirou_em TEXT,
    origem TEXT DEFAULT 'brasil',
    CHECK(saiu_em IS NULL OR expirou_em IS NULL)
);
-- o "Chegou" com a quantidade real: a diferença para a enviada fica registrada
CREATE TABLE IF NOT EXISTS pedido_recebimentos (
    pedido_id INTEGER PRIMARY KEY REFERENCES pedidos(id),
    enviada REAL NOT NULL CHECK(enviada > 0),
    recebida REAL NOT NULL CHECK(recebida >= 0),
    por INTEGER NOT NULL REFERENCES users(id),
    em TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil'
);
-- chegou mais do que o enviado: o que passa espera a decisão de um Regional (ADR 0026)
CREATE TABLE IF NOT EXISTS pedido_contestacoes (
    pedido_id INTEGER PRIMARY KEY REFERENCES pedidos(id),
    extra REAL NOT NULL CHECK(extra > 0),
    motivo TEXT NOT NULL,
    por INTEGER NOT NULL REFERENCES users(id),
    em TEXT NOT NULL,
    aceita INTEGER CHECK(aceita IN (0,1)),
    decidido_por INTEGER REFERENCES users(id),
    decidido_em TEXT,
    origem TEXT DEFAULT 'brasil',
    CHECK((aceita IS NULL) = (decidido_em IS NULL) AND (aceita IS NULL) = (decidido_por IS NULL))
);
-- `pedidos` com o estado de verdade: o CHECK de pedidos.estado não aceita 'aguardando_saida', e mudá-lo recriaria a tabela
CREATE VIEW IF NOT EXISTS vista_pedidos AS
SELECT p.id, p.abrigo_id, p.item_id, p.quantidade,
    CASE WHEN p.estado = 'a_caminho' AND s.pedido_id IS NOT NULL AND s.saiu_em IS NULL
        THEN 'aguardando_saida' ELSE p.estado END AS estado,
    p.fonte_tipo, p.fonte_abrigo_id, p.fonte_nome, p.enviado_por, p.escalado_por, p.criado_em, p.enviado_em,
    p.escalado_em, p.recebido_em, p.fechado_em, p.origem,
    s.urgente AS saida_urgente, s.prazo AS saida_prazo, s.saiu_em, s.expirou_em AS saida_expirou_em
FROM pedidos p LEFT JOIN pedido_saidas s ON s.pedido_id = p.id;
-- ícone e cor que o gestor escolheu para o abrigo no mapa dele (ADR 0027); sem linha, casa verde
CREATE TABLE IF NOT EXISTS abrigos_aparencia (
    abrigo_id INTEGER PRIMARY KEY REFERENCES abrigos(id),
    icone TEXT NOT NULL,
    cor TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil'
);
-- o que o admin mudou nas fontes (ADR 0028): pausou uma do sistema, ou acrescentou a sua. Sem linha, a fonte está ativa
CREATE TABLE IF NOT EXISTS fontes_config (
    fonte TEXT PRIMARY KEY NOT NULL,
    tipo TEXT NOT NULL CHECK(tipo IN ('padrao','rss','geojson')),
    nome TEXT,
    url TEXT,
    crisis_type TEXT,
    estado TEXT NOT NULL CHECK(estado IN ('ativa','pausada','removida')),
    por INTEGER REFERENCES users(id),
    em TEXT NOT NULL,
    origem TEXT DEFAULT 'brasil'
);
-- as crises que as telas mostram: as de fonte pausada ou removida ficam no banco, mas fora daqui
CREATE VIEW IF NOT EXISTS vista_crises AS
SELECT * FROM crises WHERE COALESCE(source, '') NOT IN (SELECT fonte FROM fontes_config WHERE estado != 'ativa');
-- índices medidos (ADR 0016): cada um serve as consultas da linha de cima dele. O merge só copia tabelas; o banco unido os
-- ganha quando a API o abre
-- o pedido aberto e o que está a caminho de um item (pedidos._sincronizar)
CREATE INDEX IF NOT EXISTS pedidos_abrigo_item ON pedidos (abrigo_id, item_id);
-- o relatório do Regional: pedidos ativos e recebidos num período
CREATE INDEX IF NOT EXISTS pedidos_estado_recebido ON pedidos (estado, recebido_em, abrigo_id);
-- "O que saiu" de um abrigo ou centro
CREATE INDEX IF NOT EXISTS pedidos_fonte ON pedidos (fonte_abrigo_id, enviado_em) WHERE fonte_abrigo_id IS NOT NULL;
-- endereço alterado depois da aprovação de abrigo sensível
CREATE INDEX IF NOT EXISTS abrigo_aprovacoes_log_regional_abrigo ON abrigo_aprovacoes_log (regional_id, abrigo_id);
-- os abrigos de um gestor, e a busca de pessoas neles
CREATE INDEX IF NOT EXISTS abrigos_gestor ON abrigos (gestor_id);
-- buscas da última hora, para o limite
CREATE INDEX IF NOT EXISTS buscas_abrigados_log_user ON buscas_abrigados_log (user_id, buscado_em);
-- o histórico de uma crise na ingestão
CREATE INDEX IF NOT EXISTS classifications_log_crisis ON classifications_log (crisis_id, classified_at);
"""

_prontos: set[str] = set()


def conectar(cfg: Config) -> sqlite3.Connection:
    conn = sqlite3.connect(cfg.db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if cfg.db_path not in _prontos:
        conn.executescript(ESQUEMA)
        conn.commit()
        _prontos.add(cfg.db_path)
    return conn
