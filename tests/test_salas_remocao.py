"""Sair da sala, remoção pelo organizador e apagar sala (issue #216).

Cobre as regras no `GerenciadorSalas`, as rotas `DELETE` (com rate-limit) e a
persistência nos dois repositórios de salas (memória e SQLite via
`RepositorioSupabase`), além do contrato novo de vínculos (`usuario_salas`) nos
dois repositórios de conta. Decisões de borda no ADR 0027: remoção em votação
volta para coleta descartando sugestões/votos; `participantes_esperados` não
muda sozinho; remoção é bloqueada após o rolê orquestrado e com despesa lançada.
"""
import json
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from src.auth.repositorio import RepositorioAuthMemoria, Usuario
from src.auth.rotas import GerenciadorAuth, trocar_repositorio_auth
from src.db.repositorio_auth import RepositorioAuthSQL
from src.db.supabase_client import RepositorioSupabase, SupabaseClient
from src.main import app
from src.orquestracao.llm import ClienteLLM
from src.rate_limit import limitador_remocao_sala
from src.salas.gerenciador_salas import ErroSala, GerenciadorSalas, chave_usuario_auth
from src.salas.modelos import COLETANDO, ORQUESTRADO, VOTACAO
from src.salas.repositorio import RepositorioMemoria
from src.salas.rotas import obter_gerenciador

TER = datetime(2026, 11, 10, 14, 0)  # terça-feira
AGORA_TZ = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)

LUGARES = [
    {"id": "perto", "nome": "Bar Perto", "tipo_de_role": "Bar / Boteco / Pub", "vibes": ["Calmo / Bom para Conversar"],
     "regiao_administrativa": "Taguatinga", "endereco": "QNA 1", "lat": -15.8147, "lng": -48.0251,
     "custo_medio_rs": 30, "horario_funcionamento": "Todos os dias: 18h às 01h", "ano_mes": "2026-10",
     "tiktok_url": "https://www.tiktok.com/@x/video/1", "autor_tiktok": "@x", "data_publicacao": "01/10/2026"},
    {"id": "caro", "nome": "Restaurante Caro", "tipo_de_role": "Restaurante / Gastronomia", "vibes": [],
     "regiao_administrativa": "Taguatinga", "endereco": "QNA 2", "lat": -15.8147, "lng": -48.0251,
     "custo_medio_rs": 200, "horario_funcionamento": "Todos os dias: 18h às 23h", "ano_mes": "2026-10"},
]

# (nome, origem, teto) — a organizadora também entra como participante, como nos demais testes de salas.
PESSOAS = [
    ("Rafaela", "Taguatinga", "61"),
    ("Bia", "Águas Claras", "47"),
    ("Cadu", "Ceilândia", "55"),
]


@pytest.fixture(params=["memoria", "supabase"])
def repo(request):
    if request.param == "supabase":
        cli_db = SupabaseClient(use_memory_fallback=True)
        cli_db.garantir_schema()
        yield RepositorioSupabase(cli_db)
        cli_db.fechar()
    else:
        yield RepositorioMemoria()


@pytest.fixture
def g(repo):
    return GerenciadorSalas(repo, relogio=lambda: TER, lugares=LUGARES,
                            cliente_llm=ClienteLLM(offline=True))


@pytest.fixture
def cliente(g):
    app.dependency_overrides[obter_gerenciador] = lambda: g
    yield TestClient(app)
    app.dependency_overrides.clear()


def _sala(g, esperados=3, confirmar=True):
    sala, tok_org = g.criar_sala("Rolê de sábado", "Rafaela", True, participantes_esperados=esperados)
    pessoas = {}
    for nome, origem, teto in PESSOAS:
        p, tok = g.entrar(sala.codigo, nome, True, origem, "sábado à noite", teto,
                          "barzinho calmo, vou de ônibus")
        if confirmar:
            g.confirmar(sala.codigo, p.id, tok)
        pessoas[nome] = (p.id, tok)
    return sala.codigo, tok_org, pessoas


def _nomes(painel):
    return [p["nome"] for p in painel["participantes"]]


# ------------------------------------------------------------- sair / remover

def test_participante_sai_com_proprio_token_e_some_do_painel(g):
    codigo, _tok_org, pessoas = _sala(g)
    pid_bia, tok_bia = pessoas["Bia"]

    resultado = g.remover_participante(codigo, pid_bia, tok_bia)

    painel = resultado["sala"]
    assert resultado["removido"] is True and resultado["saiu"] is True
    assert _nomes(painel) == ["Rafaela", "Cadu"]
    assert painel["confirmados_total"] == 2
    assert painel["preencheram"] == "2 de 2"
    assert painel["votaram"] == "0 de 2"
    # O token de quem saiu não volta a enxergar o próprio perfil.
    with pytest.raises(ErroSala) as e:
        g.visao_do_participante(codigo, pid_bia, tok_bia)
    assert e.value.status == 403


def test_organizador_remove_outro_mas_nao_a_si_mesmo(g):
    codigo, tok_org, pessoas = _sala(g)
    pid_bia, tok_bia = pessoas["Bia"]
    pid_rafa, _tok_rafa = pessoas["Rafaela"]

    # Organizador remove outro participante.
    resultado = g.remover_participante(codigo, pid_bia, tok_org)
    assert resultado["saiu"] is False
    assert _nomes(resultado["sala"]) == ["Rafaela", "Cadu"]
    with pytest.raises(ErroSala):
        g.visao_do_participante(codigo, pid_bia, tok_bia)

    # O organizador (mesmo nome da participante dele) não se remove por esta rota:
    # o caminho é sair com o token de participante ou apagar a sala.
    with pytest.raises(ErroSala) as e:
        g.remover_participante(codigo, pid_rafa, tok_org)
    assert e.value.status == 403 and "não remove a si mesmo" in e.value.mensagem
    assert "Rafaela" in _nomes(g.painel(codigo))


def test_erros_de_remocao_sem_sondagem(g):
    codigo, _tok_org, pessoas = _sala(g)
    pid_bia, tok_bia = pessoas["Bia"]
    _pid_cadu, tok_cadu = pessoas["Cadu"]

    # Token de outro participante: mesmo 403 para alvo existente e para pid inventado.
    mensagens = set()
    for alvo in (pid_bia, "pid-inventado"):
        with pytest.raises(ErroSala) as e:
            g.remover_participante(codigo, alvo, tok_cadu)
        assert e.value.status == 403
        mensagens.add(e.value.mensagem)
    assert mensagens == {"Participante ou token inválido."}

    # Sem token: o mesmo 403 genérico.
    with pytest.raises(ErroSala) as e:
        g.remover_participante(codigo, pid_bia, None)
    assert e.value.status == 403 and e.value.mensagem == "Participante ou token inválido."
    assert "Bia" in _nomes(g.painel(codigo))

    # Com o token do organizador (que já vê o painel), pid inexistente é 404 explícito.
    with pytest.raises(ErroSala) as e:
        g.remover_participante(codigo, "pid-inventado", _tok_org)
    assert e.value.status == 404


def test_remocao_em_votacao_descarta_sugestoes_e_votos(g):
    codigo, tok_org, pessoas = _sala(g, esperados=3)
    painel = g.gerar_sugestoes(codigo, tok_org)
    assert painel["status"] == VOTACAO and painel["sugestoes"]
    primeira = painel["sugestoes"][0]["id"]
    pid_rafa, tok_rafa = pessoas["Rafaela"]
    g.votar(codigo, pid_rafa, tok_rafa, [primeira])

    pid_cadu, _tok_cadu = pessoas["Cadu"]
    resultado = g.remover_participante(codigo, pid_cadu, tok_org)
    painel = resultado["sala"]

    assert painel["status"] == COLETANDO
    assert painel["sugestoes"] == [] and painel["placar"] == {}
    assert painel["resultado"] is None and painel["motor"] is None
    assert painel["janela_escolhida"] is None
    assert painel["confirmados_total"] == 2 and painel["votaram"] == "0 de 2"
    # A meta do organizador não muda sozinha; quem sai só sai dos contadores derivados.
    assert painel["participantes_esperados"] == 3
    assert any("descartados" in aviso for aviso in painel["avisos"])
    # Nem o voto de quem ficou sobrevive: a pergunta era para o grupo antigo.
    visao = g.visao_do_participante(codigo, pid_rafa, tok_rafa)
    assert visao["meus_votos"] == [] and visao["meu_custo_e_tempo"] == {}
    assert g.deve_gerar_automatico(codigo) is False
    # Persistido: reler do repositório (memória ou SQLite) mantém o descarte.
    assert g.painel(codigo)["status"] == COLETANDO


def test_remocao_invalida_geracao_automatica_pendente(g):
    codigo, _tok_org, pessoas = _sala(g, esperados=3)
    # Grupo completo para gerar (3 confirmados, 3 esperados), geração ainda pendente.
    assert g.deve_gerar_automatico(codigo) is True
    assert g.painel(codigo)["gerar_automaticamente"] is True

    pid_bia, tok_bia = pessoas["Bia"]
    g.remover_participante(codigo, pid_bia, tok_bia)

    painel = g.painel(codigo)
    assert painel["confirmados_total"] == 2
    assert painel["participantes_esperados"] == 3
    assert painel["gerar_automaticamente"] is False
    assert g.deve_gerar_automatico(codigo) is False


def test_remocao_bloqueada_apos_orquestrado(g):
    codigo, tok_org, pessoas = _sala(g, esperados=3)
    painel = g.gerar_sugestoes(codigo, tok_org)
    primeira = painel["sugestoes"][0]["id"]
    for pid, tok in pessoas.values():
        painel = g.votar(codigo, pid, tok, [primeira])
    assert painel["status"] == ORQUESTRADO

    pid_bia, tok_bia = pessoas["Bia"]
    with pytest.raises(ErroSala) as e:
        g.remover_participante(codigo, pid_bia, tok_bia)
    assert e.value.status == 409
    assert "Bia" in _nomes(g.painel(codigo))


def _despesa(g, codigo, pessoas, pagador):
    pid_pagador, tok_pagador = pessoas[pagador]
    presentes = [pid for pid, _tok in pessoas.values()]
    return g.lancar_despesa(
        codigo, tok_pagador, valor_total_rs="90.00", chave_pix="pagador@exemplo.com",
        participantes_presentes=presentes,
    )


def test_remocao_bloqueada_para_pagador_e_devedor_com_despesa(g):
    codigo, _tok_org, pessoas = _sala(g)
    _despesa(g, codigo, pessoas, "Rafaela")

    # Quem pagou e quem deve na despesa lançada não saem sem quebrar a soma.
    for nome in ("Rafaela", "Bia"):
        pid, tok = pessoas[nome]
        with pytest.raises(ErroSala) as e:
            g.remover_participante(codigo, pid, tok)
        assert e.value.status == 409, nome
    assert _nomes(g.painel(codigo)) == ["Rafaela", "Bia", "Cadu"]


# ---------------------------------------------------------------- apagar sala

def test_apagar_sala_so_organizador_e_some_tudo(g):
    codigo, tok_org, pessoas = _sala(g)
    _pid_bia, tok_bia = pessoas["Bia"]

    for token in (tok_bia, "token-errado", None):
        with pytest.raises(ErroSala) as e:
            g.apagar_sala(codigo, token)
        assert e.value.status == 403
    assert _nomes(g.painel(codigo)) == ["Rafaela", "Bia", "Cadu"]

    assert g.apagar_sala(codigo, tok_org) == {"codigo": codigo, "apagada": True}
    with pytest.raises(ErroSala) as e:
        g.painel(codigo)
    assert e.value.status == 404
    with pytest.raises(ErroSala) as e:
        g.apagar_sala(codigo, tok_org)
    assert e.value.status == 404


def test_apagar_sala_sql_apaga_despesas_e_vinculos(tmp_path):
    """No SQLite, apagar a sala derruba despesas/rateios e os vínculos `usuario_salas`."""
    caminho = tmp_path / "salas.db"
    cli_salas = SupabaseClient(db_path=caminho)
    cli_salas.garantir_schema()
    cli_auth = SupabaseClient(db_path=caminho)
    try:
        repo = RepositorioSupabase(cli_salas)
        g = GerenciadorSalas(repo, relogio=lambda: TER, lugares=LUGARES,
                             cliente_llm=ClienteLLM(offline=True))
        auth_repo = RepositorioAuthSQL(cli_auth)
        uid_org, uid_par = str(uuid.UUID(int=2161)), str(uuid.UUID(int=2162))
        auth_repo.criar_usuario(Usuario(id=uid_org, nome="Rafaela", email="rafa216@exemplo.com", senha_hash="h"))
        auth_repo.criar_usuario(Usuario(id=uid_par, nome="Bia", email="bia216@exemplo.com", senha_hash="h"))

        codigo, tok_org, pessoas = _sala(g)
        auth_repo.vincular_sala(uid_org, codigo, "organizador", AGORA_TZ)
        auth_repo.vincular_sala(uid_par, codigo, "participante", AGORA_TZ)
        _despesa(g, codigo, pessoas, "Rafaela")

        assert g.apagar_sala(codigo, tok_org)["apagada"] is True

        assert repo.obter(codigo) is None
        assert auth_repo.listar_salas(uid_org, limite=None) == []
        assert auth_repo.listar_salas(uid_par, limite=None) == []
        conn = cli_salas._get_connection()
        assert conn.execute("SELECT COUNT(*) AS n FROM despesas_pos_role;").fetchone()["n"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM despesa_rateios;").fetchone()["n"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM sala_participantes;").fetchone()["n"] == 0
    finally:
        cli_salas.fechar()
        cli_auth.fechar()


# ----------------------------------------------------------------------- rotas

def test_sair_pela_api_sem_vazar_dados_secretos(cliente):
    r = cliente.post("/api/salas", json={"nome_role": "Aniversário", "organizador": "Rafaela",
                                         "maior_de_idade": True})
    assert r.status_code == 201
    codigo = r.json()["codigo"]
    tokens = {}
    for nome, origem, teto in PESSOAS:
        r = cliente.post(f"/api/salas/{codigo}/participantes", json={
            "nome": nome, "maior_de_idade": True, "origem": origem, "horarios": "sábado à noite",
            "teto": teto, "preferencias": "barzinho, vou de ônibus"})
        assert r.status_code == 201, r.text
        tokens[nome] = (r.json()["participante_id"], r.json()["token"])
        r = cliente.post(f"/api/salas/{codigo}/participantes/{tokens[nome][0]}/confirmar",
                         headers={"X-Token": tokens[nome][1]})
        assert r.status_code == 200, r.text

    pid_bia, tok_bia = tokens["Bia"]
    r = cliente.delete(f"/api/salas/{codigo}/participantes/{pid_bia}", headers={"X-Token": tok_bia})
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["removido"] is True and corpo["saiu"] is True
    assert _nomes(corpo["sala"]) == ["Rafaela", "Cadu"]
    # Persistido nos dois repositórios: o painel relido já não tem a Bia.
    assert _nomes(cliente.get(f"/api/salas/{codigo}").json()) == ["Rafaela", "Cadu"]

    texto = json.dumps(corpo, ensure_ascii=False)
    assert tok_bia not in texto and '"token"' not in texto and '"teto"' not in texto
    assert "Águas Claras" not in texto and "sábado à noite" not in texto
    # O token de quem saiu não identifica mais ninguém.
    assert cliente.get(f"/api/salas/{codigo}/participantes/{pid_bia}",
                       headers={"X-Token": tok_bia}).status_code == 403


def test_apagar_sala_pela_api(cliente):
    r = cliente.post("/api/salas", json={"nome_role": "Aniversário", "organizador": "Rafaela",
                                         "maior_de_idade": True})
    codigo, tok_org = r.json()["codigo"], r.json()["token_organizador"]
    r = cliente.post(f"/api/salas/{codigo}/participantes", json={
        "nome": "Bia", "maior_de_idade": True, "origem": "Águas Claras", "horarios": "sábado à noite",
        "teto": "47", "preferencias": "barzinho"})
    tok_bia = r.json()["token"]

    assert cliente.delete(f"/api/salas/{codigo}", headers={"X-Token": tok_bia}).status_code == 403
    assert cliente.get(f"/api/salas/{codigo}").status_code == 200

    r = cliente.delete(f"/api/salas/{codigo}", headers={"X-Token": tok_org})
    assert r.status_code == 200 and r.json() == {"codigo": codigo, "apagada": True}
    assert cliente.get(f"/api/salas/{codigo}").status_code == 404
    assert cliente.delete(f"/api/salas/{codigo}", headers={"X-Token": tok_org}).status_code == 404


def test_rate_limit_nas_rotas_de_remocao(cliente):
    original = limitador_remocao_sala.max_requisicoes
    limitador_remocao_sala.max_requisicoes = 2
    try:
        url = "/api/salas/ROLE-ZZZZ"
        assert cliente.delete(url).status_code == 404
        assert cliente.delete(url).status_code == 404
        r = cliente.delete(url)
        assert r.status_code == 429 and r.headers.get("Retry-After")
    finally:
        limitador_remocao_sala.max_requisicoes = original


# ------------------------------------------------- vínculos de conta (auth)

@pytest.fixture(params=["memoria", "sqlite"])
def auth_repo(request, tmp_path):
    if request.param == "sqlite":
        cli_db = SupabaseClient(db_path=tmp_path / "auth.db")
        yield RepositorioAuthSQL(cli_db)
        cli_db.fechar()
    else:
        yield RepositorioAuthMemoria()


def test_contrato_desvincular_e_apagar_vinculos(auth_repo):
    u1, u2 = str(uuid.UUID(int=2163)), str(uuid.UUID(int=2164))
    auth_repo.criar_usuario(Usuario(id=u1, nome="Rafaela", email="r216@exemplo.com", senha_hash="h"))
    auth_repo.criar_usuario(Usuario(id=u2, nome="Bia", email="b216@exemplo.com", senha_hash="h"))
    auth_repo.vincular_sala(u1, "ROLE-AAAA", "organizador", AGORA_TZ)
    auth_repo.vincular_sala(u1, "ROLE-BBBB", "participante", AGORA_TZ)
    auth_repo.vincular_sala(u2, "ROLE-AAAA", "participante", AGORA_TZ)

    auth_repo.desvincular_sala(u1, "ROLE-AAAA")
    assert auth_repo.listar_salas(u1, limite=None) == [{"codigo": "ROLE-BBBB", "papel": "participante"}]
    assert auth_repo.listar_salas(u2, limite=None) == [{"codigo": "ROLE-AAAA", "papel": "participante"}]

    assert auth_repo.apagar_vinculos_sala("ROLE-AAAA") == 1
    assert auth_repo.apagar_vinculos_sala("ROLE-AAAA") == 0
    assert auth_repo.listar_salas(u2, limite=None) == []
    assert auth_repo.listar_salas(u1, limite=None) == [{"codigo": "ROLE-BBBB", "papel": "participante"}]


def test_apagar_sala_pela_api_limpa_vinculos_da_conta(cliente):
    auth_repo = RepositorioAuthMemoria()
    trocar_repositorio_auth(auth_repo)
    try:
        auth = GerenciadorAuth(auth_repo)
        usuario, _tok_auth = auth.cadastrar("Marina", "marina216@exemplo.com", "segredo123", True)
        r = cliente.post("/api/salas", json={"nome_role": "Aniversário", "organizador": "Rafaela",
                                             "maior_de_idade": True})
        codigo, tok_org = r.json()["codigo"], r.json()["token_organizador"]
        auth_repo.vincular_sala(usuario.id, codigo, "organizador", AGORA_TZ)

        r = cliente.delete(f"/api/salas/{codigo}", headers={"X-Token": tok_org})
        assert r.status_code == 200, r.text
        assert auth_repo.listar_salas(usuario.id, limite=None) == []
    finally:
        trocar_repositorio_auth(None)


def test_desvincular_sala_preserva_papel_de_organizador():
    """Sair como participante não desliga o vínculo de organizador da mesma conta."""
    auth_repo = RepositorioAuthMemoria()
    auth = GerenciadorAuth(auth_repo)
    usuario, tok_auth = auth.cadastrar("Rafaela", "rafa216org@exemplo.com", "segredo123", True)
    auth_repo.vincular_sala(usuario.id, "ROLE-AAAA", "organizador", AGORA_TZ)
    auth_repo.vincular_sala(usuario.id, "ROLE-BBBB", "participante", AGORA_TZ)

    auth.desvincular_sala(tok_auth, "ROLE-AAAA")  # papel de organizador fica
    auth.desvincular_sala(tok_auth, "ROLE-BBBB")  # papel de participante sai
    assert auth_repo.listar_salas(usuario.id, limite=None) == [
        {"codigo": "ROLE-AAAA", "papel": "organizador"}
    ]


def test_sair_pela_api_desvincula_a_conta_logada(cliente, g):
    auth_repo = RepositorioAuthMemoria()
    trocar_repositorio_auth(auth_repo)
    try:
        auth = GerenciadorAuth(auth_repo)
        usuario, tok_auth = auth.cadastrar("Bia", "bia216sair@exemplo.com", "segredo123", True)
        codigo, _tok_org, _pessoas = _sala(g, esperados=None)
        # Entra de novo com a conta já vinculada logicamente: cria participante com a chave da conta.
        sala = g.repo.obter(codigo)
        assert sala is not None
        p, tok = g.entrar(codigo, "Bia Conta", True, "Águas Claras", "sábado à noite", "47", "bar",
                          usuario_chave=chave_usuario_auth(usuario.id))
        g.confirmar(codigo, p.id, tok)
        auth_repo.vincular_sala(usuario.id, codigo, "participante", AGORA_TZ)

        r = cliente.delete(f"/api/salas/{codigo}/participantes/{p.id}",
                           headers={"X-Token": tok, "X-Auth-Token": tok_auth})
        assert r.status_code == 200, r.text
        assert r.json()["saiu"] is True
        assert auth_repo.listar_salas(usuario.id, limite=None) == []
    finally:
        trocar_repositorio_auth(None)
