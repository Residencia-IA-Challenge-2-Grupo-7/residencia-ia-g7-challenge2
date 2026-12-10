-- ==============================================================================
-- ESQUEMA OFICIAL DO BANCO DE DADOS (ORQUESTRADOR DE ROLÊS - GRUPO 7)
-- ==============================================================================
-- PostgreSQL / Supabase na nuvem (sa-east-1) & Docker local (pgvector/pg17)
-- 
-- Decisões de Negócio & Segurança implementadas:
-- 1. Row Level Security (RLS) habilitado em 100% das tabelas.
-- 2. Moeda e Centavos estritos com NUMERIC(10,2) (sem ponto flutuante).
-- 3. Horários com TIMESTAMPTZ (início e fim) com rastreabilidade de data.
-- 4. Sigilo Orçamentário e Segredos (token_hash e token_organizador_hash SHA-256).
-- 5. Rateio individual pós-rolê com tabela despesa_rateios e Pix BACEN.
-- 6. Integridade referencial composta: votos amarrados rigorosamente à mesma sala.
-- 7. Descarte LGPD automatizado (expira_em padrão em 30 dias).
-- 8. Contas com login (issue #117): senha só como hash PBKDF2, sessões só como SHA-256 do token.
-- ==============================================================================

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ------------------------------------------------------------------------------
-- 1. TABELA: usuarios (Perfil permanente opcional)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS usuarios (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    nome VARCHAR(80) NOT NULL,
    email VARCHAR(120) UNIQUE NULL,
    telefone VARCHAR(30) NULL,
    maior_18_anos BOOLEAN NOT NULL CHECK (maior_18_anos IS TRUE),
    senha_hash VARCHAR(255) NULL,                      -- PBKDF2-HMAC-SHA256 'pbkdf2_sha256$iter$salt$hash' (legado: 'salt$hash'); NULL = sem login
    bairro_padrao VARCHAR(120) NULL,                   -- ponto de partida padrão da conta (ex: 'Asa Norte (SQN 208)')
    transporte_padrao VARCHAR(40) DEFAULT 'misto',     -- texto livre validado na API (ex: 'Uber / 99', 'Metrô DF')
    restricoes_permanentes TEXT NULL,
    chave_pix_padrao VARCHAR(120) NULL,
    tipo_chave_pix_padrao VARCHAR(30) DEFAULT 'aleatoria',
    criado_em TIMESTAMPTZ DEFAULT NOW(),
    atualizado_em TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_usuarios_email ON usuarios(email);

-- Migração idempotente para bancos criados antes da issue #117 (o SQLite de teste pula blocos DO $$)
DO $$
BEGIN
    ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS senha_hash VARCHAR(255) NULL;
    ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS bairro_padrao VARCHAR(120) NULL;
    -- O front grava os rótulos que a pessoa vê ('Uber / 99', 'Ônibus'...); o CHECK antigo os recusava
    ALTER TABLE usuarios DROP CONSTRAINT IF EXISTS usuarios_transporte_padrao_check;
END $$;

-- ------------------------------------------------------------------------------
-- 2. TABELA: usuario_enderecos (Pontos de partida frequentes no DF)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS usuario_enderecos (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    usuario_id UUID NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    rotulo VARCHAR(50) NOT NULL,                       -- 'Casa', 'Trabalho', 'UnB'
    regiao_ra VARCHAR(80) NOT NULL,                    -- RA do DF (ex: 'Águas Claras', 'Plano Piloto')
    ponto_referencia VARCHAR(200) NULL,                -- Opcional (LGPD)
    is_padrao BOOLEAN DEFAULT FALSE,
    criado_em TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_usuario_enderecos_usuario ON usuario_enderecos(usuario_id);

-- ------------------------------------------------------------------------------
-- 3. TABELA: salas
-- Salas de combinação de rolê (ROLE-XXXX)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS salas (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    codigo_sala VARCHAR(16) NOT NULL UNIQUE,           -- Código amigável (ex: 'ROLE-A1B2')
    nome_role VARCHAR(120) NOT NULL,
    organizador_nome VARCHAR(80) NOT NULL,
    token_organizador_hash VARCHAR(64) NOT NULL,       -- SHA-256 do token do criador
    status VARCHAR(30) NOT NULL DEFAULT 'coletando' CHECK (status IN ('coletando', 'votacao', 'orquestrado', 'finalizada')),
    criador_id UUID NULL REFERENCES usuarios(id) ON DELETE SET NULL,
    janela_escolhida_inicio TIMESTAMPTZ NULL,
    janela_escolhida_fim TIMESTAMPTZ NULL,
    sugestao_vencedora_id UUID NULL,                   -- FK vinculada posteriormente
    janelas_comuns_json JSONB NULL,                    -- Janelas comuns calculadas (JanelaComum)
    resultado_json JSONB NULL,                         -- Metadados do resultado final (Resultado)
    avisos_json JSONB NULL,                            -- Avisos da orquestração
    motor VARCHAR(40) NULL,                            -- "multiagente_langgraph" | "regras" (Issue #94 / #132)
    trace_url TEXT NULL,                               -- Link público do trace no Langfuse Cloud (Issue #94)
    participantes_esperados INTEGER NULL CHECK (participantes_esperados IS NULL OR participantes_esperados BETWEEN 2 AND 20),
    motivo_sem_sugestoes TEXT NOT NULL DEFAULT '',     -- razão agregada quando a geração não encontra lugar
    expira_em TIMESTAMPTZ DEFAULT (NOW() + INTERVAL '30 days'), -- Descarte LGPD (ADR 0008)
    criado_em TIMESTAMPTZ DEFAULT NOW(),
    atualizado_em TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT uq_salas_id_codigo UNIQUE (id, codigo_sala)
);

CREATE INDEX IF NOT EXISTS idx_salas_codigo ON salas(codigo_sala);
CREATE INDEX IF NOT EXISTS idx_salas_status ON salas(status);

-- ------------------------------------------------------------------------------
-- 4. TABELA: sala_participantes
-- Participantes da sala com credencial e sigilo financeiro (RNF-01 e RNF-02)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sala_participantes (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    codigo_participante VARCHAR(64) NULL,              -- Identificador de domínio (ex: token_hex de 12 chars)
    sala_id UUID NOT NULL REFERENCES salas(id) ON DELETE CASCADE,
    usuario_id UUID NULL REFERENCES usuarios(id) ON DELETE SET NULL,
    nome VARCHAR(80) NOT NULL,
    token_hash VARCHAR(64) NOT NULL,                   -- SHA-256 do token individual
    confirmado BOOLEAN NOT NULL DEFAULT FALSE,
    limite_gasto_rs NUMERIC(10, 2) NULL CHECK (limite_gasto_rs IS NULL OR limite_gasto_rs >= 0), -- 100% SIGILOSO
    vibe_hoje VARCHAR(200) NULL,
    transporte_hoje VARCHAR(40) NULL,
    perfil_json JSONB NULL,                            -- PerfilInterpretado completo (sem expor no painel público)
    respondeu_em TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT uq_participante_sala_id UNIQUE (sala_id, id)
);

CREATE INDEX IF NOT EXISTS idx_sala_participantes_sala ON sala_participantes(sala_id);

-- ------------------------------------------------------------------------------
-- 5. TABELA: participante_janelas
-- Janelas de disponibilidade com data e origem de saída por janela
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS participante_janelas (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    participante_id UUID NOT NULL REFERENCES sala_participantes(id) ON DELETE CASCADE,
    inicio TIMESTAMPTZ NOT NULL,
    fim TIMESTAMPTZ NOT NULL,
    disponivel BOOLEAN NOT NULL DEFAULT TRUE,
    ra_origem VARCHAR(80) NOT NULL,                    -- RA de onde sai neste horário
    criado_em TIMESTAMPTZ DEFAULT NOW(),
    CHECK (fim > inicio)
);

CREATE INDEX IF NOT EXISTS idx_participante_janelas_part ON participante_janelas(participante_id);

-- ------------------------------------------------------------------------------
-- 5B. TABELAS DE CATÁLOGO E CONHECIMENTO: lugares e eventos (Estratégia E)
-- Separação entre lugares permanentes e eventos datados, com proveniência.
-- Nota de SSOT (ADR 0024): `lugares` recebe a base aberta oficial do DF
-- (`data/base_aberta/lugares_oficiais_df.json`) via `sync-supabase.yaml`; a base
-- curada 2FA e seus vetores (289 locais, 3.072 dims) têm SSOT em JSON/RAM.
-- `documento_indexado`, `embedding_json` e `embedding` ficam reservados para escala futura.
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lugares (
    id VARCHAR(64) PRIMARY KEY,                        -- Ex: 'tiktok_...', 'osm_...', 'gdf_...'
    nome VARCHAR(160) NOT NULL,
    tipo_de_role VARCHAR(60) NOT NULL,
    macro_categoria VARCHAR(40) NOT NULL DEFAULT 'gastronomia'
        CHECK (macro_categoria IN ('gastronomia', 'esporte', 'arte_cultura', 'turismo', 'natureza', 'vida_noturna', 'familia')),
    subcategoria VARCHAR(60) NOT NULL DEFAULT 'restaurante',
    regiao_ra VARCHAR(80) NOT NULL,
    endereco TEXT NOT NULL,
    lat NUMERIC(9, 6) NULL,
    lng NUMERIC(9, 6) NULL,
    coord_precisao VARCHAR(20) NOT NULL DEFAULT 'desconhecida'
        CHECK (coord_precisao IN ('exata', 'geocodificada', 'ra', 'desconhecida')),
    gratuito BOOLEAN NOT NULL DEFAULT FALSE,
    faixa_de_preco VARCHAR(40) NOT NULL DEFAULT 'Moderado ($$)',
    custo_medio_rs NUMERIC(10, 2) NOT NULL DEFAULT 0.00 CHECK (custo_medio_rs >= 0),
    horarios_json JSONB NULL,                          -- Lista estruturada [{dia, abre, fecha}]
    horario_texto TEXT NOT NULL DEFAULT 'Consultar no local',
    vibes_json JSONB NULL,
    kid_friendly BOOLEAN NOT NULL DEFAULT FALSE,
    resumo_sensorial TEXT NULL,
    place_id VARCHAR(120) NULL,
    fonte_tipo VARCHAR(30) NOT NULL DEFAULT 'tiktok'
        CHECK (fonte_tipo IN ('tiktok', 'osm', 'gdf', 'ibram', 'secec', 'setur', 'cadastur', 'wikidata', 'agenda_oficial', 'busca_web', 'comunidade')),
    fonte_url TEXT NULL,
    licenca VARCHAR(80) NOT NULL DEFAULT 'uso_academico',
    metodo VARCHAR(40) NOT NULL DEFAULT 'extracao_ia_2fa',
    status VARCHAR(30) NOT NULL DEFAULT 'ativo'
        CHECK (status IN ('ativo', 'fechado_temporariamente', 'fechado', 'em_reconferencia')),
    documento_indexado TEXT NULL,
    embedding_json JSONB NULL,
    verificado_em TIMESTAMPTZ DEFAULT NOW(),
    criado_em TIMESTAMPTZ DEFAULT NOW(),
    atualizado_em TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_lugares_macro_ra ON lugares(macro_categoria, regiao_ra);
CREATE INDEX IF NOT EXISTS idx_lugares_status ON lugares(status);

-- Tabela reservada para futura ingestão de agenda oficial (0 registros ativos; ADR 0024)
CREATE TABLE IF NOT EXISTS eventos (
    id VARCHAR(64) PRIMARY KEY,
    lugar_id VARCHAR(64) NULL REFERENCES lugares(id) ON DELETE SET NULL,
    titulo VARCHAR(200) NOT NULL,
    macro_categoria VARCHAR(40) NOT NULL DEFAULT 'arte_cultura'
        CHECK (macro_categoria IN ('gastronomia', 'esporte', 'arte_cultura', 'turismo', 'natureza', 'vida_noturna', 'familia')),
    subcategoria VARCHAR(60) NOT NULL DEFAULT 'evento_cultural',
    regiao_ra VARCHAR(80) NOT NULL,
    endereco TEXT NOT NULL DEFAULT '',
    lat NUMERIC(9, 6) NULL,
    lng NUMERIC(9, 6) NULL,
    inicio TIMESTAMPTZ NOT NULL,
    fim TIMESTAMPTZ NOT NULL,
    recorrencia_rrule VARCHAR(160) NULL,
    expira_em TIMESTAMPTZ NOT NULL,
    gratuito BOOLEAN NOT NULL DEFAULT FALSE,
    preco_min_rs NUMERIC(10, 2) NOT NULL DEFAULT 0.00 CHECK (preco_min_rs >= 0),
    preco_max_rs NUMERIC(10, 2) NOT NULL DEFAULT 0.00 CHECK (preco_max_rs >= 0),
    meia_entrada BOOLEAN NOT NULL DEFAULT TRUE,
    esgotado BOOLEAN NOT NULL DEFAULT FALSE,
    cancelado BOOLEAN NOT NULL DEFAULT FALSE,
    link_oficial TEXT NULL,
    fonte_tipo VARCHAR(30) NOT NULL DEFAULT 'agenda_oficial'
        CHECK (fonte_tipo IN ('tiktok', 'osm', 'gdf', 'cadastur', 'wikidata', 'agenda_oficial', 'busca_web', 'comunidade')),
    fonte_url TEXT NULL,
    evidencia TEXT NULL,
    verificado_em TIMESTAMPTZ DEFAULT NOW(),
    criado_em TIMESTAMPTZ DEFAULT NOW(),
    CHECK (fim >= inicio)
);

CREATE INDEX IF NOT EXISTS idx_eventos_janela ON eventos(inicio, expira_em);
CREATE INDEX IF NOT EXISTS idx_eventos_ra ON eventos(regiao_ra);

-- ------------------------------------------------------------------------------
-- 6. TABELA: sugestoes_role
-- Cartões de sugestão da IA vinculados ao catálogo validado de lugares/eventos
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sugestoes_role (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    sala_id UUID NOT NULL REFERENCES salas(id) ON DELETE CASCADE,
    posicao INT DEFAULT 1,
    letra_card VARCHAR(4) DEFAULT 'A',                 -- 'A', 'B', 'C', 'D'
    local_id VARCHAR(64) NOT NULL,                     -- RF-16: identificador no catálogo
    lugar_ref_id VARCHAR(64) NULL REFERENCES lugares(id) ON DELETE SET NULL,
    nome_local VARCHAR(120) NOT NULL,
    tipo VARCHAR(60) NOT NULL DEFAULT 'bar',
    regiao_ra VARCHAR(80) NOT NULL,
    regiao_texto VARCHAR(120) NULL,
    endereco TEXT NOT NULL,
    inicio TIMESTAMPTZ NOT NULL,
    fim TIMESTAMPTZ NOT NULL,
    horario_texto VARCHAR(120) NOT NULL,
    horario_situacao VARCHAR(40) DEFAULT 'aberto',
    contagem VARCHAR(40) DEFAULT 'todos podem',
    consumo_rs NUMERIC(10, 2) NOT NULL DEFAULT 0.00 CHECK (consumo_rs >= 0),
    gasto_min NUMERIC(10, 2) NOT NULL DEFAULT 0.00 CHECK (gasto_min >= 0),
    gasto_max NUMERIC(10, 2) NOT NULL DEFAULT 0.00 CHECK (gasto_max >= 0),
    tempo_medio_min INT NULL,
    tempo_max_min INT NULL,
    nota_justica NUMERIC(5, 2) DEFAULT 0.00,           -- Algoritmo Menor Miséria
    pontuacao NUMERIC(5, 2) DEFAULT 0.00,
    explicacao TEXT NOT NULL,
    titulo VARCHAR(200) NULL,                          -- Título acolhedor gerado pelo agente de Comunicação
    resumo_acesso TEXT NULL,                           -- Resumo de acesso gerado pelo agente de Comunicação
    por_que_combina TEXT NULL,                         -- Motivo de afinidade gerado pelo agente de Comunicação
    texto_por VARCHAR(60) NULL,                        -- Origem do texto (agente_comunicacao, reserva_por_regras...)
    tiktok_url TEXT NULL,
    fonte VARCHAR(80) DEFAULT '2fa',
    fonte_tipo VARCHAR(40) NOT NULL DEFAULT 'tiktok',
    vibes_json JSONB NULL,
    por_participante_json JSONB NULL,                  -- Custo e tempo por participante (RF-15)
    criado_em TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT uq_sugestao_sala_id UNIQUE (sala_id, id)
);

CREATE INDEX IF NOT EXISTS idx_sugestoes_sala ON sugestoes_role(sala_id);

-- Adiciona a FK da sugestão vencedora e garante migração idempotente de colunas em bancos já existentes
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_salas_sugestao_vencedora'
    ) THEN
        ALTER TABLE salas ADD CONSTRAINT fk_salas_sugestao_vencedora
        FOREIGN KEY (sugestao_vencedora_id) REFERENCES sugestoes_role(id) ON DELETE SET NULL;
    END IF;

    ALTER TABLE salas ADD COLUMN IF NOT EXISTS organizador_nome VARCHAR(80) NOT NULL DEFAULT 'Organizador';
    ALTER TABLE salas ADD COLUMN IF NOT EXISTS token_organizador_hash VARCHAR(64) NOT NULL DEFAULT '';
    ALTER TABLE salas ADD COLUMN IF NOT EXISTS janela_escolhida_inicio TIMESTAMPTZ NULL;
    ALTER TABLE salas ADD COLUMN IF NOT EXISTS janela_escolhida_fim TIMESTAMPTZ NULL;
    ALTER TABLE salas ADD COLUMN IF NOT EXISTS expira_em TIMESTAMPTZ DEFAULT (NOW() + INTERVAL '30 days');
    ALTER TABLE salas ADD COLUMN IF NOT EXISTS janelas_comuns_json JSONB NULL;
    ALTER TABLE salas ADD COLUMN IF NOT EXISTS resultado_json JSONB NULL;
    ALTER TABLE salas ADD COLUMN IF NOT EXISTS avisos_json JSONB NULL;
    ALTER TABLE salas ADD COLUMN IF NOT EXISTS motor VARCHAR(40) NULL;
    ALTER TABLE salas ADD COLUMN IF NOT EXISTS trace_url TEXT NULL;
    ALTER TABLE salas ADD COLUMN IF NOT EXISTS participantes_esperados INTEGER NULL;
    ALTER TABLE salas ADD COLUMN IF NOT EXISTS motivo_sem_sugestoes TEXT NOT NULL DEFAULT '';
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'salas' AND column_name = 'criador_nome'
    ) THEN
        ALTER TABLE salas ALTER COLUMN criador_nome DROP NOT NULL;
    END IF;

    ALTER TABLE sala_participantes ADD COLUMN IF NOT EXISTS codigo_participante VARCHAR(64) NULL;
    ALTER TABLE sala_participantes ADD COLUMN IF NOT EXISTS token_hash VARCHAR(64) NOT NULL DEFAULT '';
    ALTER TABLE sala_participantes ADD COLUMN IF NOT EXISTS confirmado BOOLEAN NOT NULL DEFAULT FALSE;
    ALTER TABLE sala_participantes ADD COLUMN IF NOT EXISTS perfil_json JSONB NULL;
    ALTER TABLE sala_participantes ALTER COLUMN limite_gasto_rs DROP NOT NULL;
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'sala_participantes' AND column_name = 'janelas_disponiveis_json'
    ) THEN
        ALTER TABLE sala_participantes ALTER COLUMN janelas_disponiveis_json DROP NOT NULL;
    END IF;

    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS posicao INT DEFAULT 1;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS letra_card VARCHAR(4) DEFAULT 'A';
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS tipo VARCHAR(60) NOT NULL DEFAULT 'bar';
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS regiao_texto VARCHAR(120) NULL;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS inicio TIMESTAMPTZ NULL;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS fim TIMESTAMPTZ NULL;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS horario_texto VARCHAR(120) NOT NULL DEFAULT 'Consultar no local';
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS horario_situacao VARCHAR(40) DEFAULT 'aberto';
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS contagem VARCHAR(40) DEFAULT 'todos podem';
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS consumo_rs NUMERIC(10, 2) NOT NULL DEFAULT 0.00;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS gasto_min NUMERIC(10, 2) NOT NULL DEFAULT 0.00;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS gasto_max NUMERIC(10, 2) NOT NULL DEFAULT 0.00;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS tempo_medio_min INT NULL;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS tempo_max_min INT NULL;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS nota_justica NUMERIC(5, 2) DEFAULT 0.00;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS pontuacao NUMERIC(5, 2) DEFAULT 0.00;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS explicacao TEXT NOT NULL DEFAULT '';
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS titulo VARCHAR(200) NULL;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS resumo_acesso TEXT NULL;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS por_que_combina TEXT NULL;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS texto_por VARCHAR(60) NULL;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS tiktok_url TEXT NULL;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS fonte VARCHAR(80) DEFAULT '2fa';
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS fonte_tipo VARCHAR(40) NOT NULL DEFAULT 'tiktok';
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS vibes_json JSONB NULL;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS por_participante_json JSONB NULL;
    ALTER TABLE sugestoes_role ADD COLUMN IF NOT EXISTS lugar_ref_id VARCHAR(64) NULL REFERENCES lugares(id) ON DELETE SET NULL;
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'sugestoes_role' AND column_name = 'dia_horario_sugerido'
    ) THEN
        ALTER TABLE sugestoes_role ALTER COLUMN dia_horario_sugerido DROP NOT NULL;
    END IF;
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'sugestoes_role' AND column_name = 'faixa_gasto_rs'
    ) THEN
        ALTER TABLE sugestoes_role ALTER COLUMN faixa_gasto_rs DROP NOT NULL;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector') THEN
        CREATE EXTENSION IF NOT EXISTS vector;
        ALTER TABLE lugares ADD COLUMN IF NOT EXISTS embedding vector(3072);
    END IF;
END $$;

-- Descarte LGPD (ADR 0008): o DELETE de apagar_salas_expiradas() filtra por expira_em.
-- Fica depois do bloco acima, e não junto da tabela, porque bancos antigos só ganham expira_em nele.
CREATE INDEX IF NOT EXISTS idx_salas_expira_em ON salas(expira_em);

-- ------------------------------------------------------------------------------
-- 7. TABELA: votos
-- Votação democrática vinculada estritamente à mesma sala
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS votos (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    sala_id UUID NOT NULL,
    participante_id UUID NOT NULL,
    sugestao_id UUID NOT NULL,
    votado_em TIMESTAMPTZ DEFAULT NOW(),
    FOREIGN KEY (sala_id, participante_id) REFERENCES sala_participantes(sala_id, id) ON DELETE CASCADE,
    FOREIGN KEY (sala_id, sugestao_id) REFERENCES sugestoes_role(sala_id, id) ON DELETE CASCADE,
    CONSTRAINT uq_voto_participante_sugestao UNIQUE (participante_id, sugestao_id)
);

CREATE INDEX IF NOT EXISTS idx_votos_sala ON votos(sala_id);

-- ------------------------------------------------------------------------------
-- 8. TABELA: despesas_pos_role
-- Divisão da conta e geração de Pix BACEN
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS despesas_pos_role (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    sala_id UUID NOT NULL REFERENCES salas(id) ON DELETE CASCADE,
    pagador_participante_id UUID NULL REFERENCES sala_participantes(id) ON DELETE SET NULL,
    pagador_nome VARCHAR(80) NOT NULL,
    valor_total_rs NUMERIC(10, 2) NOT NULL CHECK (valor_total_rs >= 0),
    chave_pix VARCHAR(120) NOT NULL,
    tipo_chave_pix VARCHAR(30) DEFAULT 'aleatoria',
    itens_json JSONB NULL,
    comprovante_url TEXT NULL,
    quitado BOOLEAN DEFAULT FALSE,
    criado_em TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_despesas_sala ON despesas_pos_role(sala_id);

-- ------------------------------------------------------------------------------
-- 9. TABELA: despesa_rateios
-- Baixa individual por devedor no Pix
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS despesa_rateios (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    despesa_id UUID NOT NULL REFERENCES despesas_pos_role(id) ON DELETE CASCADE,
    devedor_participante_id UUID NOT NULL REFERENCES sala_participantes(id) ON DELETE CASCADE,
    valor NUMERIC(10, 2) NOT NULL CHECK (valor >= 0),
    pago_em TIMESTAMPTZ NULL,
    criado_em TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT uq_despesa_devedor UNIQUE (despesa_id, devedor_participante_id)
);

CREATE INDEX IF NOT EXISTS idx_despesa_rateios_despesa ON despesa_rateios(despesa_id);

-- Migração idempotente para bancos antigos no Supabase onde `despesas_pos_role` foi criada
-- antes da adição de `pagador_participante_id` (e colunas auxiliares do pós-rolê).
DO $$
BEGIN
    ALTER TABLE despesas_pos_role
        ADD COLUMN IF NOT EXISTS pagador_participante_id UUID NULL REFERENCES sala_participantes(id) ON DELETE SET NULL;
    ALTER TABLE despesas_pos_role ADD COLUMN IF NOT EXISTS pagador_nome VARCHAR(80) NOT NULL DEFAULT '';
    ALTER TABLE despesas_pos_role ADD COLUMN IF NOT EXISTS valor_total_rs NUMERIC(10, 2) NOT NULL DEFAULT 0.00;
    ALTER TABLE despesas_pos_role ADD COLUMN IF NOT EXISTS chave_pix VARCHAR(120) NOT NULL DEFAULT '';
    ALTER TABLE despesas_pos_role ADD COLUMN IF NOT EXISTS tipo_chave_pix VARCHAR(30) DEFAULT 'aleatoria';
    ALTER TABLE despesas_pos_role ADD COLUMN IF NOT EXISTS itens_json JSONB NULL;
    ALTER TABLE despesas_pos_role ADD COLUMN IF NOT EXISTS comprovante_url TEXT NULL;
    ALTER TABLE despesas_pos_role ADD COLUMN IF NOT EXISTS quitado BOOLEAN DEFAULT FALSE;
    ALTER TABLE despesas_pos_role ADD COLUMN IF NOT EXISTS criado_em TIMESTAMPTZ DEFAULT NOW();

    ALTER TABLE despesa_rateios ADD COLUMN IF NOT EXISTS pago_em TIMESTAMPTZ NULL;
    ALTER TABLE despesa_rateios ADD COLUMN IF NOT EXISTS criado_em TIMESTAMPTZ DEFAULT NOW();
END $$;

-- ------------------------------------------------------------------------------
-- 10. TABELA: sessoes_auth (issue #117)
-- Sessões de login. Guarda só o SHA-256 do token; o token em si vai no cabeçalho X-Auth-Token.
-- Logout preenche revogada_em em vez de apagar a linha.
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sessoes_auth (
    token_hash VARCHAR(64) PRIMARY KEY,                -- SHA-256 (hex) do token
    usuario_id UUID NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    criada_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expira_em TIMESTAMPTZ NOT NULL,
    revogada_em TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS idx_sessoes_auth_usuario ON sessoes_auth(usuario_id);
CREATE INDEX IF NOT EXISTS idx_sessoes_auth_expira ON sessoes_auth(expira_em);

-- ------------------------------------------------------------------------------
-- 11. TABELA: usuario_salas (issue #117)
-- Histórico de salas de cada conta (criadas e participadas).
-- Sem FK para salas: o vínculo nasce antes do participante e precisa funcionar com as
-- salas em memória (ROLES_REPOSITORIO=memoria). Salas que sumiram são ignoradas na leitura.
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS usuario_salas (
    usuario_id UUID NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    codigo_sala VARCHAR(20) NOT NULL,                  -- mesmo limite da API (VincularSalaReq)
    papel VARCHAR(20) NOT NULL CHECK (papel IN ('organizador', 'participante')),
    vinculado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (usuario_id, codigo_sala)
);

CREATE INDEX IF NOT EXISTS idx_usuario_salas_recentes ON usuario_salas(usuario_id, vinculado_em DESC);

-- ------------------------------------------------------------------------------
-- 12. TABELA: usuario_log_pessoal (issue #183)
-- Memória de longo prazo do Agente Pessoal (apenas enumerações fechadas e datas;
-- nunca texto livre, valor em reais, nome de terceiros, endereço ou chave Pix — RNF-02).
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS usuario_log_pessoal (
    usuario_chave VARCHAR(128) PRIMARY KEY,            -- chave pseudonimizada (ex: 'u:<sha256>' ou 'sala:<cod>:<pid>')
    log_json JSONB NOT NULL,                           -- {"preferencias": {...}, "restricoes": {...}, "roles_avaliados": N}
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 13. TABELA: metricas_operacionais_estado (issue #193)
-- Estado agregado das métricas operacionais (/metrics — zero PII, RNF-02) para
-- sobreviver a scale-to-zero (minReplicas=0) e redeploys no Azure Container Apps.
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS metricas_operacionais_estado (
    chave VARCHAR(64) PRIMARY KEY,                     -- ex.: 'global'
    janela_desde TIMESTAMPTZ NOT NULL,                 -- início da janela acumulada (UTC)
    estado_json JSONB NOT NULL,                        -- contadores numéricos, amostras de latência e custo 24h
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ==============================================================================
-- MIGRAÇÃO IDEMPOTENTE DE CONSTRAINTS (PostgreSQL)
-- Garante aceitação das fontes oficiais (ibram/secec/setur) em bancos já criados
-- ==============================================================================
DO $$
BEGIN
    ALTER TABLE lugares DROP CONSTRAINT IF EXISTS lugares_fonte_tipo_check;
    ALTER TABLE lugares
        ADD CONSTRAINT lugares_fonte_tipo_check
        CHECK (fonte_tipo IN ('tiktok', 'osm', 'gdf', 'ibram', 'secec', 'setur', 'cadastur', 'wikidata', 'agenda_oficial', 'busca_web', 'comunidade'));
END $$;

-- ==============================================================================
-- LIMPEZA IDEMPOTENTE DE TABELAS ÓRFÃS LEGADAS (Issue #192 / ADR 0024)
-- A base curada 2FA (289 locais + embeddings 3.072 dims) tem SSOT nos JSONs em
-- data/ carregados em RAM (ADRs 0012, 0021, 0022, 0024). Estas tabelas antigas
-- não são referenciadas pelo app e estavam fora do schema.sql.
-- ==============================================================================
DO $$
BEGIN
    DROP TABLE IF EXISTS lugares_rag_historico CASCADE;
    DROP TABLE IF EXISTS lugares_rag CASCADE;
    DROP TABLE IF EXISTS base_versoes_rag CASCADE;
END $$;

-- ==============================================================================
-- BLINDAGEM ROW LEVEL SECURITY (RLS) - RNF-01 e RNF-02
-- Habilita RLS em todas as tabelas para bloquear acesso REST desprotegido
-- ==============================================================================
ALTER TABLE usuarios ENABLE ROW LEVEL SECURITY;
ALTER TABLE usuario_enderecos ENABLE ROW LEVEL SECURITY;
ALTER TABLE salas ENABLE ROW LEVEL SECURITY;
ALTER TABLE sala_participantes ENABLE ROW LEVEL SECURITY;
ALTER TABLE participante_janelas ENABLE ROW LEVEL SECURITY;
ALTER TABLE sugestoes_role ENABLE ROW LEVEL SECURITY;
ALTER TABLE votos ENABLE ROW LEVEL SECURITY;
ALTER TABLE despesas_pos_role ENABLE ROW LEVEL SECURITY;
ALTER TABLE despesa_rateios ENABLE ROW LEVEL SECURITY;
ALTER TABLE sessoes_auth ENABLE ROW LEVEL SECURITY;
ALTER TABLE usuario_salas ENABLE ROW LEVEL SECURITY;
ALTER TABLE usuario_log_pessoal ENABLE ROW LEVEL SECURITY;
ALTER TABLE metricas_operacionais_estado ENABLE ROW LEVEL SECURITY;
ALTER TABLE lugares ENABLE ROW LEVEL SECURITY;
ALTER TABLE eventos ENABLE ROW LEVEL SECURITY;

-- ==============================================================================
-- POLICIES EXPLÍCITAS: usuario_log_pessoal (issue #194)
-- Antes: RLS habilitado, mas nenhuma policy em pg_policies — funcionava só porque
-- a app conecta como dona do banco (DATABASE_URL); qualquer chave `anon`/PostgREST
-- ficaria num limbo silencioso (negado por omissão, sem intenção registrada).
-- Agora, de forma idempotente a cada aplicação deste schema (sync-supabase.yaml
-- e garantir_schema() no boot):
--   * `service_role` lê e escreve (policy FOR ALL + GRANT explícito) — é a via do
--     backend (StoreLogPessoalSupabase) e também bypassa RLS por BYPASSRLS no Supabase;
--   * `anon` e `authenticated` NÃO têm policy nem GRANT nesta tabela: deny-by-default
--     do RLS (sem policy aplicável = nenhuma linha visível/gravável via PostgREST).
--     Policies legadas permissivas para esses papéis, se existirem no painel do
--     Supabase, são derrubadas pelo loop abaixo. O acesso da pessoa ao próprio log
--     continua só pelo backend FastAPI (auth + vínculo com a sala), nunca direto.
--   * Sem FORCE ROW LEVEL SECURITY: forçar aplicaria a policy também à dona da
--     tabela e quebraria a conexão atual da app (sem policy para o owner).
-- Os blocos são guardados pela existência dos papéis porque este schema também
-- roda no PostgreSQL local (docker pgvector), que não tem `service_role`/`anon`.
-- No SQLite de teste, `_adaptar_sql_para_sqlite` ignora blocos DO $$ e statements
-- de policy/grant (SQLite não tem RLS; lá o limite é a camada de aplicação).
-- ==============================================================================
DO $$
DECLARE
    r RECORD;
BEGIN
    FOR r IN
        SELECT policyname FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'usuario_log_pessoal'
          AND (roles::text[] && ARRAY['anon', 'authenticated', 'public'])
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS %I ON public.usuario_log_pessoal', r.policyname);
    END LOOP;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        EXECUTE 'DROP POLICY IF EXISTS usuario_log_pessoal_service_role_all ON usuario_log_pessoal';
        EXECUTE 'CREATE POLICY usuario_log_pessoal_service_role_all ON usuario_log_pessoal FOR ALL TO service_role USING (true) WITH CHECK (true)';
        EXECUTE 'REVOKE ALL ON usuario_log_pessoal FROM service_role';
        EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON usuario_log_pessoal TO service_role';
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        EXECUTE 'REVOKE ALL ON usuario_log_pessoal FROM anon';
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        EXECUTE 'REVOKE ALL ON usuario_log_pessoal FROM authenticated';
    END IF;
END $$;
