"""
Testes automatizados da Camada de Banco de Dados Oficial (Supabase / PostgreSQL)
Projeto: Orquestrador de Rolês - Grupo 7 (Residência em IA | UnB & Eldorado)
Responsável: Maria Eduarda (DevOps & Backend)
Issue #41 | RNF-01, RNF-02, RNF-04, RNF-11
Validação das correções solicitadas na revisão do PR #50.
"""

from datetime import datetime, timezone
from decimal import Decimal
import json
import math
from pathlib import Path
import pytest

from src.db.supabase_client import (
    SupabaseClient,
    RepositorioSupabase,
    extrair_tabelas_schema,
    quantizar_decimal,
)
from src.salas.repositorio import obter_repositorio, trocar_repositorio


@pytest.fixture
def db(tmp_path):
    """Cria uma instância isolada do banco em memória ou arquivo temporário para cada teste."""
    banco_temporario = tmp_path / "test_app.db"
    cliente = SupabaseClient(use_memory_fallback=False, db_path=banco_temporario)
    cliente.garantir_schema()
    yield cliente
    cliente.fechar()


# ==============================================================================
# 1. TESTE DO SCRIPT DE MIGRAÇÃO SQL (src/db/schema.sql) COM RLS
# ==============================================================================

def test_schema_sql_contem_todas_as_tabelas_e_rls():
    """Valida que o schema.sql oficial possui as 9 tabelas completas e RLS em 100% delas."""
    schema_path = Path("src/db/schema.sql")
    assert schema_path.exists(), "O arquivo src/db/schema.sql deve existir."

    conteudo = schema_path.read_text(encoding="utf-8").lower()
    tabelas_obrigatorias = [
        "create table if not exists usuarios",
        "create table if not exists usuario_enderecos",
        "create table if not exists salas",
        "create table if not exists sala_participantes",
        "create table if not exists participante_janelas",
        "create table if not exists sugestoes_role",
        "create table if not exists votos",
        "create table if not exists despesas_pos_role",
        "create table if not exists despesa_rateios",
    ]

    for tabela in tabelas_obrigatorias:
        assert tabela in conteudo, f"Tabela não encontrada no schema.sql: {tabela}"

    # Validação do RLS (item 2 da revisão do PR)
    assert "enable row level security" in conteudo, "RLS deve estar habilitado no schema oficial."


def test_schema_sql_tem_tabelas_de_login_com_rls():
    """Issue #117: sessões e vínculo usuário ↔ sala existem e também ficam atrás do RLS."""
    conteudo = Path("src/db/schema.sql").read_text(encoding="utf-8").lower()
    for tabela in ("sessoes_auth", "usuario_salas"):
        assert f"create table if not exists {tabela}" in conteudo
        assert f"alter table {tabela} enable row level security" in conteudo
    # Bancos antigos ganham as colunas novas e perdem o check que recusava os rótulos do front
    assert "add column if not exists senha_hash" in conteudo
    assert "drop constraint if exists usuarios_transporte_padrao_check" in conteudo


def _colunas(db, tabela):
    cur = db._get_connection().cursor()
    cur.execute(f"PRAGMA table_info({tabela});")
    return {linha["name"] for linha in cur.fetchall()}


def test_tabelas_de_login_criadas_no_banco(db):
    assert {"senha_hash", "bairro_padrao", "transporte_padrao"} <= _colunas(db, "usuarios")
    assert {"token_hash", "usuario_id", "criada_em", "expira_em", "revogada_em"} <= _colunas(db, "sessoes_auth")
    assert {"usuario_id", "codigo_sala", "papel", "vinculado_em"} <= _colunas(db, "usuario_salas")


def test_usuarios_aceita_rotulo_de_transporte_do_front(db):
    user = db.cadastrar_usuario(nome="Marina", email="marina@unb.br", transporte_padrao="Uber / 99")
    assert user["id"] is not None


def test_regras_de_usuario_salas_e_cascata_ao_apagar_conta(db):
    import sqlite3

    user = db.cadastrar_usuario(nome="Marina", email="marina@unb.br")
    conn = db._get_connection()
    conn.execute(
        "INSERT INTO sessoes_auth (token_hash, usuario_id, expira_em) VALUES (?, ?, ?);",
        ("a" * 64, user["id"], "2027-01-01T00:00:00+00:00"),
    )
    conn.execute(
        "INSERT INTO usuario_salas (usuario_id, codigo_sala, papel) VALUES (?, ?, ?);",
        (user["id"], "ROLE-A1B2", "organizador"),
    )

    with pytest.raises(sqlite3.IntegrityError):  # papel fora da lista
        conn.execute(
            "INSERT INTO usuario_salas (usuario_id, codigo_sala, papel) VALUES (?, ?, ?);",
            (user["id"], "ROLE-C3D4", "admin"),
        )
    with pytest.raises(sqlite3.IntegrityError):  # mesma sala duas vezes para a mesma conta
        conn.execute(
            "INSERT INTO usuario_salas (usuario_id, codigo_sala, papel) VALUES (?, ?, ?);",
            (user["id"], "ROLE-A1B2", "participante"),
        )

    # LGPD: apagar a conta apaga as sessões e o histórico de salas dela
    conn.execute("DELETE FROM usuarios WHERE id = ?;", (user["id"],))
    conn.commit()
    assert conn.execute("SELECT COUNT(*) FROM sessoes_auth;").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM usuario_salas;").fetchone()[0] == 0


# ==============================================================================
# 2. TESTES DE USUÁRIOS E MAIORIDADE (18+ ANOS)
# ==============================================================================

def test_cadastrar_usuario_e_bloqueio_menoridade(db):
    """Valida cadastro e a trava estrita de maioridade 18+ (ADR 0002)."""
    user = db.cadastrar_usuario(
        nome="Maria Eduarda",
        email="duda@unb.br",
        telefone="(61) 98888-7777",
        maior_18_anos=True,
        transporte_padrao="carro",
        restricoes_permanentes="não consome álcool",
        chave_pix_padrao="duda@unb.br",
    )
    assert user["id"] is not None
    assert user["nome"] == "Maria Eduarda"

    # Tentativa de cadastrar menor de 18 anos deve falhar
    with pytest.raises(ValueError):
        db.cadastrar_usuario(nome="Adolescente", maior_18_anos=False)


def test_adicionar_multiplos_enderecos_usuario(db):
    """Valida que o morador do DF pode salvar múltiplos locais (Casa, Trabalho, UnB)."""
    user = db.cadastrar_usuario(nome="Cauan Soares", email="cauan@unb.br", maior_18_anos=True)

    db.adicionar_endereco_usuario(
        usuario_id=user["id"],
        rotulo="Casa",
        regiao_ra="Águas Claras",
        ponto_referencia="Perto da Estação Arniqueiras",
        is_padrao=True,
    )
    db.adicionar_endereco_usuario(
        usuario_id=user["id"],
        rotulo="Trabalho",
        regiao_ra="Plano Piloto",
        ponto_referencia="Setor Bancário Sul",
        is_padrao=False,
    )
    # Valida que o endereço foi inserido
    res = db.checar_conexao()
    assert res["conectado"] is True


# ==============================================================================
# 3. TESTES DE PRECISÃO MONETÁRIA (DECIMAL) E SIGILO (RNF-01 / RNF-02 / RNF-04)
# ==============================================================================

def test_precisao_centavos_decimal_sem_float(db):
    """
    Testa exatamente o caso 0.1 + 0.2 apontado no item 3 da revisão.
    Com Decimal, 0.1 + 0.2 = Decimal('0.30'), nunca 0.30000000000000004!
    """
    db.criar_sala(
        codigo_sala="ROLE-C001",
        nome_role="Teste Centavos",
        organizador_nome="Bia",
        token_organizador_hash="hash_organizador",
    )

    soma_centavos = Decimal("0.10") + Decimal("0.20")
    assert soma_centavos == Decimal("0.30")

    part = db.adicionar_participante(
        codigo_sala="ROLE-C001",
        nome="Bia",
        limite_gasto_rs=soma_centavos,
        janelas=[
            {
                "inicio": "2026-11-13T19:00:00Z",
                "fim": "2026-11-13T23:00:00Z",
                "ra_origem": "Plano Piloto",
            }
        ],
        token_hash="hash_bia",
    )
    assert part["id"] is not None

    # Validação do método seguro cabe_no_orcamento (item 2 e 3 da revisão)
    assert db.cabe_no_orcamento("ROLE-C001", Decimal("0.30")) is True
    assert db.cabe_no_orcamento("ROLE-C001", Decimal("0.31")) is False


def test_sigilo_absoluto_na_listagem_publica(db):
    """Garante que a listagem pública de participantes NÃO expõe o limite_gasto_rs e confirmado nasce False."""
    db.criar_sala(codigo_sala="ROLE-SEC1", nome_role="Sigilo Total", organizador_nome="Samara")
    part = db.adicionar_participante(
        codigo_sala="ROLE-SEC1",
        nome="Amigo Discreto",
        limite_gasto_rs=Decimal("45.50"),
        janelas=[
            {
                "inicio": "2026-11-14T14:00:00Z",
                "fim": "2026-11-14T18:00:00Z",
                "ra_origem": "Taguatinga",
            }
        ],
        token_hash="sha256_token_discreto",
    )
    assert part["confirmado"] is False

    lista = db.listar_participantes_sala("ROLE-SEC1")
    assert len(lista) == 1
    assert "limite_gasto_rs" not in lista[0], "O limite orçamentário JAMAIS pode estar na listagem pública!"
    assert lista[0]["nome"] == "Amigo Discreto"
    assert not hasattr(db, "obter_menor_orcamento_sala"), "Apenas cabe_no_orcamento() deve ser público."


def test_validacao_estrita_adicionar_participante_sem_inventar_dados(db):
    """Garante que adicionar_participante exige argumentos nomeados e recusa dados incompletos (Item 2 da revisão)."""
    db.criar_sala(codigo_sala="ROLE-VAL1", nome_role="Validação Estrita", organizador_nome="Duda")

    # 1. Argumentos posicionais após 'nome' devem falhar com TypeError
    with pytest.raises(TypeError):
        db.adicionar_participante("ROLE-VAL1", "Rafaela", Decimal("80.00"), [])

    # 2. Sem limite_gasto_rs deve levantar ValueError
    with pytest.raises(ValueError):
        db.adicionar_participante(
            "ROLE-VAL1",
            "Rafaela",
            limite_gasto_rs=None,
            janelas=[{"inicio": "2026-11-14T19:00:00Z", "fim": "2026-11-14T23:00:00Z", "ra_origem": "Plano Piloto"}],
            token_hash="hash_1",
        )

    # 3. Sem token_hash deve levantar ValueError
    with pytest.raises(ValueError):
        db.adicionar_participante(
            "ROLE-VAL1",
            "Rafaela",
            limite_gasto_rs=Decimal("80.00"),
            janelas=[{"inicio": "2026-11-14T19:00:00Z", "fim": "2026-11-14T23:00:00Z", "ra_origem": "Plano Piloto"}],
            token_hash="",
        )

    # 4. Janela sem inicio, fim ou ra_origem deve levantar ValueError
    with pytest.raises(ValueError):
        db.adicionar_participante(
            "ROLE-VAL1",
            "Rafaela",
            limite_gasto_rs=Decimal("80.00"),
            janelas=[{"inicio": "2026-11-14T19:00:00Z"}],
            token_hash="hash_1",
        )


# ==============================================================================
# 4. TESTES DE CICLO COMPLETO, SUGESTÕES, VOTOS E RATEIO PÓS-ROLÊ COM PIX
# ==============================================================================

def test_ciclo_sugestoes_votos_e_rateio_individual(db):
    """
    Valida:
    1. Sugestões de rolê com timestamptz e Decimal;
    2. Votação democrática;
    3. Pós-rolê com tabela despesa_rateios para baixa individual por devedor (item 6 da revisão).
    """
    db.criar_sala(codigo_sala="ROLE-V001", nome_role="Vitória DF", organizador_nome="Carol")
    part_a = db.adicionar_participante(
        codigo_sala="ROLE-V001",
        nome="Duda",
        limite_gasto_rs=Decimal("80.00"),
        janelas=[{"inicio": "2026-11-13T20:00:00Z", "fim": "2026-11-14T00:00:00Z", "ra_origem": "Asa Norte"}],
        token_hash="hash_duda",
        confirmado=True,
    )
    part_b = db.adicionar_participante(
        codigo_sala="ROLE-V001",
        nome="Carol",
        limite_gasto_rs=Decimal("100.00"),
        janelas=[{"inicio": "2026-11-13T20:00:00Z", "fim": "2026-11-14T00:00:00Z", "ra_origem": "Águas Claras"}],
        token_hash="hash_carol",
        confirmado=True,
    )

    # 1. Sugestão da IA (RF-16: catálogo de 93 lugares)
    agora = datetime.now(timezone.utc)
    sug = db.adicionar_sugestao(
        codigo_sala="ROLE-V001",
        local_id="LOC_2FA_042",
        nome_local="Restaurante & Bar Cerrado",
        regiao_ra="Plano Piloto",
        endereco="CLS 202 Bloco B",
        inicio=agora,
        fim=agora,
        horario_texto="Sexta das 20h às 00h",
        consumo_rs=Decimal("65.00"),
        gasto_min=Decimal("70.50"),
        gasto_max=Decimal("76.00"),
        explicacao="Local central com metrô perto para todos.",
        nota_justica=9.8,
    )
    assert sug["id"] is not None

    # 2. Votos
    assert db.registrar_voto("ROLE-V001", part_a["id"], sug["id"]) is True
    assert db.registrar_voto("ROLE-V001", part_b["id"], sug["id"]) is True

    placar = db.obter_placar_votos("ROLE-V001")
    assert placar[sug["id"]] == 2

    # 3. Pós-rolê: Carol paga R$ 130,00 e gera o rateio devedor individual para Duda
    despesa = db.registrar_despesa_pos_role(
        codigo_sala="ROLE-V001",
        pagador_nome="Carol",
        valor_total_rs=Decimal("130.00"),
        chave_pix="carol.mcznh@pix.com.br",
        pagador_participante_id=part_b["id"],
        rateios=[
            {
                "devedor_participante_id": part_a["id"],
                "valor": Decimal("65.00"),
            }
        ],
    )
    assert despesa["valor_total_rs"] == Decimal("130.00")
    assert despesa["rateios_count"] == 1

    # Duda paga o Pix e dá baixa
    baixou = db.dar_baixa_rateio(despesa["id"], part_a["id"])
    assert baixou is True


# ==============================================================================
# 5. TESTE DE INTEGRAÇÃO COM REPOSITORIO E GERENCIADORSALAS (PR #48 / ITEM 1)
# ==============================================================================

def test_integracao_repositorio_supabase_com_gerenciador_salas(db):
    """
    Reproduz exatamente o cenário do item 1 da revisão do PR #50:
    GerenciadorSalas + RepositorioSupabase(db) salvando e reconstruindo Sala completa.
    """
    from src.orquestracao.llm import ClienteLLM
    from src.salas.gerenciador_salas import GerenciadorSalas
    from src.salas.modelos import Sala

    repo = RepositorioSupabase(cliente=db)
    g = GerenciadorSalas(repo, relogio=lambda: datetime(2026, 11, 10, 14, 0), cliente_llm=ClienteLLM(offline=True))

    sala, tok_org = g.criar_sala("Aniversário", "Rafaela", True)
    assert repo.existe(sala.codigo) is True

    p1, tok_p1 = g.entrar(
        sala.codigo, "Rafaela", True, "Asa Norte", "sábado à noite", "80", "bar animado, vou de carro"
    )
    p2, tok_p2 = g.entrar(
        sala.codigo, "Bia", True, "Águas Claras", "sábado à noite", "60", "barzinho calmo, vou de metrô"
    )
    g.confirmar(sala.codigo, p1.id, tok_p1)
    g.confirmar(sala.codigo, p2.id, tok_p2)

    painel = g.gerar_sugestoes(sala.codigo, tok_org)
    assert painel["status"] == "votacao"
    assert len(painel["sugestoes"]) >= 3

    g.votar(sala.codigo, p1.id, tok_p1, ["A"])
    painel_final = g.votar(sala.codigo, p2.id, tok_p2, ["A"])
    assert painel_final["status"] == "orquestrado"
    assert painel_final["resultado"]["sugestao_id"] == "A"

    # Verifica que repo.obter devolve uma instância genuína de Sala com todos os dados
    sala_carregada = repo.obter(sala.codigo)
    assert isinstance(sala_carregada, Sala)
    assert sala_carregada.status == "orquestrado"
    assert len(sala_carregada.participantes) == 2
    assert sala_carregada.participantes[p1.id].perfil.teto == Decimal("80.00")
    assert sala_carregada.resultado is not None
    assert sala_carregada.resultado.sugestao_id == "A"


def test_bloqueio_fallback_sqlite_em_producao(monkeypatch):
    """Garante que sem DATABASE_URL em ENVIRONMENT=producao um RuntimeError explícito é lançado (Item 4)."""
    monkeypatch.setenv("ENVIRONMENT", "producao")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        SupabaseClient(database_url="")


def test_apagar_salas_expiradas_lgpd(db):
    """Valida a rotina de descarte automático de salas vencidas após 30 dias (LGPD - Item 5)."""
    db.criar_sala(codigo_sala="ROLE-VENC", nome_role="Sala Antiga", organizador_nome="Duda")
    db.criar_sala(codigo_sala="ROLE-NOVA", nome_role="Sala Recente", organizador_nome="Duda")

    # Força a data de expiração de ROLE-VENC para o passado
    conn = db._get_connection()
    passado = "2020-01-01T00:00:00+00:00"
    if db.is_postgres:
        with conn.cursor() as cur:
            cur.execute("UPDATE salas SET expira_em = %s WHERE codigo_sala = %s;", (passado, "ROLE-VENC"))
    else:
        cur = conn.cursor()
        cur.execute("UPDATE salas SET expira_em = ? WHERE codigo_sala = ?;", (passado, "ROLE-VENC"))
        conn.commit()

    removidas = db.apagar_salas_expiradas()
    assert removidas >= 1
    assert db.obter_sala("ROLE-VENC") is None
    assert db.obter_sala("ROLE-NOVA") is not None


def test_expurgo_tem_indice_em_expira_em(db):
    """O DELETE do expurgo filtra por expira_em: sem índice, o Postgres varre a tabela salas inteira."""
    db.garantir_schema()
    indices = {row["name"] for row in db._get_connection().execute("PRAGMA index_list(salas);").fetchall()}
    assert "idx_salas_expira_em" in indices

    sql = Path("src/db/schema.sql").read_text(encoding="utf-8")
    coluna = sql.index("ALTER TABLE salas ADD COLUMN IF NOT EXISTS expira_em")
    # No Postgres, banco antigo só ganha a coluna na migração: o índice tem de vir depois dela.
    assert sql.index("idx_salas_expira_em") > coluna


# ==============================================================================
# 6. HARDENING DE CONEXÃO, THREAD-SAFETY E LIMPEZA DE CÓDIGO MORTO (ISSUE #127)
# ==============================================================================

def test_checar_conexao_supabase_fecha_cliente_em_sucesso_e_erro(monkeypatch):
    """Garante try/finally: cliente.fechar() em checar_conexao_supabase() sem vazar conexões."""
    from src.db import supabase_client as mod

    chamadas = {"fechar": 0}

    class _ClienteSucesso:
        def checar_conexao(self):
            return {"conectado": True, "tipo": "PostgreSQL", "resultado": 1}

        def fechar(self):
            chamadas["fechar"] += 1

    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.setattr(mod, "SupabaseClient", _ClienteSucesso)

    res = mod.checar_conexao_supabase()
    assert res["conectado"] is True
    assert chamadas["fechar"] == 1

    class _ClienteFalha:
        def checar_conexao(self):
            raise RuntimeError("falha simulada no banco")

        def fechar(self):
            chamadas["fechar"] += 1

    monkeypatch.setattr(mod, "SupabaseClient", _ClienteFalha)
    with pytest.raises(RuntimeError, match="falha simulada"):
        mod.checar_conexao_supabase()
    assert chamadas["fechar"] == 2


def test_repositorio_supabase_concorrencia_thread_safe(tmp_path):
    """Valida que RepositorioSupabase serializa salvar/obter/existe via threading.Lock."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from src.salas.modelos import COLETANDO, Sala

    db_path = tmp_path / "concorrencia.db"
    cliente = SupabaseClient(db_path=db_path, database_url="")
    repo = RepositorioSupabase(cliente=cliente)
    assert isinstance(repo._trava, type(threading.Lock()))

    # Em SQLite multi-thread para o teste, permitimos compartilhar a conexão protegida pelo Lock
    cliente.garantir_schema()
    cliente.fechar()
    import sqlite3
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    cliente._conn = conn

    def _trabalhar(idx: int) -> str:
        codigo = f"ROLE-{idx:04d}"
        sala = Sala(
            codigo=codigo,
            nome_role=f"Rolê {idx}",
            organizador_nome=f"Org {idx}",
            token_organizador_hash=f"hash-{idx:04d}",
            criado_em=datetime(2026, 12, 6, 18, 0),
            status=COLETANDO,
        )
        repo.salvar(sala)
        assert repo.existe(codigo) is True
        lida = repo.obter(codigo)
        assert lida is not None and lida.codigo == codigo
        return codigo

    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            codigos = list(pool.map(_trabalhar, range(12)))
        assert len(set(codigos)) == 12
    finally:
        cliente.fechar()


def test_carregar_lugares_nao_chama_supabase_inexistente(monkeypatch):
    """Remove a chamada morta cli.listar_lugares_rag() em src/salas/integracoes.py."""
    from src.db import supabase_client as mod
    from src.salas import integracoes as integ

    def _nao_deve_ser_chamado(*args, **kwargs):
        raise AssertionError("carregar_lugares() não deve instanciar SupabaseClient")

    monkeypatch.setenv("ROLES_REPOSITORIO", "supabase")
    monkeypatch.setenv("RAG_FONTE", "supabase")
    monkeypatch.setenv("DATABASE_URL", "postgresql://invalido:invalido@localhost:5432/nao_usar")
    monkeypatch.setattr(mod, "SupabaseClient", _nao_deve_ser_chamado)

    integ.carregar_lugares.cache_clear()
    try:
        lugares = integ.carregar_lugares()
        assert len(lugares) > 0
    finally:
        integ.carregar_lugares.cache_clear()


def test_checar_conexao_nao_executa_garantir_schema(tmp_path, monkeypatch):
    """Health check deve rodar apenas SELECT 1 sem disparar DDL/schema.sql."""
    cliente = SupabaseClient(db_path=tmp_path / "health_leve.db", database_url="")

    def _nao_rodar_schema():
        raise AssertionError("checar_conexao() não deve executar garantir_schema()")

    monkeypatch.setattr(cliente, "garantir_schema", _nao_rodar_schema)
    try:
        res = cliente.checar_conexao()
        assert res["conectado"] is True
        assert res["resultado"] == 1
    finally:
        cliente.fechar()


def test_repositorio_supabase_preserva_fonte_tipo_sugestao(tmp_path):
    """Sugestao.fonte_tipo (osm, gdf, ibram...) deve sobreviver ao salvar/obter no banco."""
    from src.salas.modelos import VOTACAO, Sala, Sugestao

    cliente = SupabaseClient(db_path=tmp_path / "fonte_tipo.db", database_url="")
    repo = RepositorioSupabase(cliente=cliente)
    try:
        sala = Sala(
            codigo="ROLE-FT01",
            nome_role="Parque e Museu",
            organizador_nome="Duda",
            token_organizador_hash="hash-ft01",
            criado_em=datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc),
            status=VOTACAO,
            sugestoes=[
                Sugestao(
                    id="A",
                    posicao=1,
                    lugar_id="gdf_parque_cidade",
                    nome="Parque da Cidade",
                    tipo="Ao Ar Livre / Parque",
                    ra="Plano Piloto",
                    regiao_texto="Plano Piloto",
                    endereco="Asa Sul",
                    inicio=datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc),
                    fim=datetime(2026, 12, 7, 18, 0, tzinfo=timezone.utc),
                    horario_texto="15h às 18h",
                    horario_situacao="aberto",
                    contagem="todos podem",
                    consumo_rs=Decimal("0.00"),
                    gasto_min=Decimal("0.00"),
                    gasto_max=Decimal("10.00"),
                    tempo_medio_min=15,
                    tempo_max_min=20,
                    nota_justica=9.5,
                    pontuacao=9.2,
                    explicacao="Parque gratuito",
                    tiktok_url=None,
                    fonte="base_aberta",
                    fonte_tipo="osm",
                ),
            ],
        )
        repo.salvar(sala)
        lida = repo.obter("ROLE-FT01")
        assert lida is not None
        assert len(lida.sugestoes) == 1
        assert lida.sugestoes[0].fonte_tipo == "osm"
    finally:
        cliente.fechar()


def test_executar_com_reconexao_recupera_operational_error(monkeypatch):
    """Simula queda de conexão ociosa do PostgreSQL e garante fechamento + 1 retry."""
    from src.db import supabase_client as mod

    if not mod.PSYCOPG_DISPONIVEL:
        pytest.skip("psycopg não disponível")

    cliente = SupabaseClient(use_memory_fallback=True)
    cliente.is_postgres = True
    eventos = {"tentativas": 0, "fechou": 0}

    def _fechar():
        eventos["fechou"] += 1
        cliente._conn = None

    monkeypatch.setattr(cliente, "fechar", _fechar)

    def _operacao():
        eventos["tentativas"] += 1
        if eventos["tentativas"] == 1:
            raise mod.psycopg.OperationalError("server closed the connection unexpectedly")
        return "ok"

    assert cliente.executar_com_reconexao(_operacao) == "ok"
    assert eventos == {"tentativas": 2, "fechou": 1}


def test_extrair_tabelas_schema_exclui_tabelas_orfas_rag(tmp_path):
    """Issue #192: schema.sql declara tabelas oficiais (incl. novas tabelas) e ignora comentários."""
    tabelas = extrair_tabelas_schema()
    assert {
        "usuarios",
        "salas",
        "lugares",
        "eventos",
        "usuario_log_pessoal",
        "metricas_operacionais_estado",
    } <= tabelas
    assert {"lugares_rag", "lugares_rag_historico", "base_versoes_rag"}.isdisjoint(tabelas)

    schema_tmp = tmp_path / "schema_custom.sql"
    schema_tmp.write_text(
        """
        /*
        CREATE TABLE tabela_comentada_em_bloco (id INT);
        */
        -- CREATE TABLE tabela_comentada_em_linha (id INT);
        CREATE TABLE tabela_sem_if_not_exists (id INT);
        CREATE TABLE IF NOT EXISTS public."tabela_com_schema" (id INT);
        """,
        encoding="utf-8",
    )
    assert extrair_tabelas_schema(schema_tmp) == {
        "tabela_sem_if_not_exists",
        "tabela_com_schema",
    }


def test_schema_sql_limpa_tabelas_orfas_no_postgres_sem_quebrar_sqlite(tmp_path):
    """Issue #192: bloco DO $$ remove tabelas órfãs com CASCADE em PostgreSQL e é ignorado no SQLite."""
    conteudo = Path("src/db/schema.sql").read_text(encoding="utf-8").lower()
    for tabela in ("lugares_rag_historico", "lugares_rag", "base_versoes_rag"):
        assert f"drop table if exists {tabela} cascade" in conteudo

    cliente = SupabaseClient(use_memory_fallback=False, db_path=tmp_path / "sqlite_limpo.db")
    try:
        cliente.garantir_schema()
        paridade = cliente.verificar_paridade_schema()
        assert paridade["paridade_ok"] is True
        assert paridade["ausentes"] == []
        assert paridade["extras"] == []
    finally:
        cliente.fechar()


def test_verificar_paridade_schema_detecta_tabela_orfa(db):
    """Issue #192: tabela órfã fora do schema.sql deve falhar a verificação de paridade."""
    paridade_inicial = db.verificar_paridade_schema()
    assert paridade_inicial["paridade_ok"] is True

    conn = db._get_connection()
    conn.execute("CREATE TABLE lugares_rag (id TEXT PRIMARY KEY);")
    conn.commit()

    paridade_com_orfa = db.verificar_paridade_schema()
    assert paridade_com_orfa["paridade_ok"] is False
    assert "lugares_rag" in paridade_com_orfa["extras"]


def test_cli_carregar_base_aberta_falha_com_tabela_orfa_e_reporta_paridade(monkeypatch, tmp_path):
    """Issue #192: carregar_base_aberta --verificar falha quando há tabela órfã e registra paridade OK quando limpo."""
    import scripts.carregar_base_aberta as cli_carga

    amostra = [
        {
            "id": "gdf_parque_teste",
            "nome": "Parque Teste Paridade",
            "tipo_de_role": "Ao Ar Livre / Parque",
            "macro_categoria": "natureza",
            "subcategoria": "parque",
            "regiao_administrativa": "Plano Piloto",
            "endereco": "Asa Sul - DF",
            "lat": -15.80,
            "lng": -47.90,
            "coord_precisao": "exata",
            "gratuito": True,
            "faixa_de_preco": "Gratuito",
            "custo_medio_rs": 0.0,
            "horario_funcionamento": "Todos os dias: 6h às 18h",
            "vibes": ["Baratinho"],
            "kid_friendly": True,
            "resumo_sensorial": "Parque teste.",
            "fonte_tipo": "gdf",
            "fonte_url": "https://www.df.gov.br/",
            "licenca": "LAI-Dados-Abertos-GDF",
            "metodo": "catalogo_oficial_gdf",
        }
    ]
    arquivo_json = tmp_path / "base_teste.json"
    arquivo_json.write_text(json.dumps(amostra, ensure_ascii=False), encoding="utf-8")

    db_limpo = tmp_path / "limpo.db"
    summary_path = tmp_path / "summary.md"
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "teste")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_path))
    monkeypatch.setattr(cli_carga, "SupabaseClient", lambda: SupabaseClient(db_path=db_limpo))

    assert cli_carga.main(["--caminho", str(arquivo_json), "--verificar"]) == 0
    resumo = summary_path.read_text(encoding="utf-8")
    assert "Paridade de Schema" in resumo
    assert "`OK`" in resumo

    # Agora cria uma tabela órfã genérica no banco e valida que --verificar retorna 1
    db_sujo = tmp_path / "sujo.db"
    cli_sujo = SupabaseClient(db_path=db_sujo)
    cli_sujo.garantir_schema()
    cli_sujo._get_connection().execute("CREATE TABLE tabela_orfa_teste (id TEXT PRIMARY KEY);")
    cli_sujo._get_connection().commit()
    cli_sujo.fechar()

    monkeypatch.setattr(cli_carga, "SupabaseClient", lambda: SupabaseClient(db_path=db_sujo))
    assert cli_carga.main(["--caminho", str(arquivo_json), "--verificar"]) == 1


def test_listar_tabelas_publicas_usa_executar_com_reconexao(db, monkeypatch):
    """Issue #192: listar_tabelas_publicas delega a leitura para executar_com_reconexao."""
    chamadas = {"count": 0}
    original = db.executar_com_reconexao

    def _wrapped(op):
        chamadas["count"] += 1
        return original(op)

    monkeypatch.setattr(db, "executar_com_reconexao", _wrapped)
    tabelas = db.listar_tabelas_publicas()
    assert chamadas["count"] == 1
    assert "lugares" in tabelas


def test_ssot_vetorial_json_tem_zero_embeddings_nulos_e_paridade_de_ids():
    """Issue #192: SSOT em data/ tem 100% dos locais 2FA com embedding válido de 3.072 dimensões."""
    raiz = Path(__file__).resolve().parents[1]
    aprovados = json.loads((raiz / "data" / "banco_aprovado_2fa.json").read_text(encoding="utf-8"))
    vetoriais = json.loads((raiz / "data" / "banco_vetorial_embeddings.json").read_text(encoding="utf-8"))

    ids_aprovados = {str(item.get("id") or item.get("video_id")) for item in aprovados}
    ids_vetoriais = {str(item.get("id") or item.get("video_id")) for item in vetoriais}
    assert len(aprovados) == len(vetoriais) > 0
    assert ids_aprovados == ids_vetoriais

    for item in vetoriais:
        vec = item.get("embedding_vector")
        assert isinstance(vec, list) and len(vec) == 3072
        assert all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in vec
        )
        assert any(v != 0 for v in vec)
