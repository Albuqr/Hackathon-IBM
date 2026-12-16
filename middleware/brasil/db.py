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
-- pedidos do abrigo (ADR 0012): Urgente/Precisa com quantidade é o pedido; pela API, só pedidos.py grava aqui e em abrigo_itens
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
