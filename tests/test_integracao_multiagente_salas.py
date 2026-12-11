"""Testes de integração da issue #94: Grafo Multiagente + RAG Vetorial em POST /api/salas/{codigo}/gerar-sugestoes.

Cobre:
1. Adaptador `adaptar_sala_para_multiagente` (participantes confirmados -> contrato `dados_sala`);
2. Fluxo completo via API com `OFFLINE=1` executando o grafo LangGraph real (em memória e SQLite/Supabase);
3. Mapeamento dos 3 a 4 cartões (`titulo`, `resumo_acesso`, `por_que_combina`, `custo_medio_rs`, `endereco`, `tiktok_url`)
   no estado da sala e em `GET /api/salas/{codigo}`, além do custo/tempo individual em `/participantes/{id}`;
4. Busca RAG vetorial (`src/rag/busca_vetorial.py`) integrada à Pesquisa com fallback determinístico em caso de
   falha/timeout da OpenRouter ou `OFFLINE=1`;
5. Registro de spans, `trace_url` e `flush_telemetria()` no Langfuse Cloud;
6. Verificação estrita de não vazamento do `Cofre` (RNF-02) nas respostas HTTP e nos payloads enviados ao LLM;
7. Resiliência quando o grafo lança exceção inesperada (fallback determinístico sem HTTP 500).
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import pytest
import requests
from fastapi.testclient import TestClient

from src.agentes import pesquisa
from src.orquestracao import ferramentas, grafo as grafo_mod
from src.orquestracao.contratos import Consulta
from src.orquestracao.llm import ClienteLLM
from src.db.supabase_client import RepositorioSupabase, SupabaseClient
from src.main import app
from src.rag import busca_vetorial
from src.salas import gerenciador_salas as gs_mod, rotas as salas_rotas
from src.salas.gerenciador_salas import GerenciadorSalas, adaptar_sala_para_multiagente
from src.salas.integracoes import carregar_lugares
from src.salas.rotas import obter_gerenciador
from src.salas.repositorio import RepositorioMemoria

AGORA = datetime(2026, 11, 17, 10, 0)
RAIZ = Path(__file__).resolve().parent.parent

MEMBROS_SALA = [
    {
        "nome": "Bia",
        "origem": "Ceilândia Centro",
        "horarios": "sábado depois das 18h",
        "teto": "83",
        "preferencias": "barzinho ou restaurante animado, vou de metrô",
    },
    {
        "nome": "Caio",
        "origem": "Asa Norte 408",
        "horarios": "sábado à noite",
        "teto": "147",
        "preferencias": "restaurante, vou de Uber",
    },
    {
        "nome": "Duda",
        "origem": "Samambaia",
        "horarios": "sábado depois das 17h",
        "teto": "67",
        "preferencias": "qualquer coisa, ônibus",
    },
    {
        "nome": "Leo",
        "origem": "Águas Claras perto da estação",
        "horarios": "sábado das 18h às 23h",
        "teto": "97",
        "preferencias": "café ou restaurante calmo, metrô",
    },
]
ORIGENS_PRIVADAS = ("Ceilândia Centro", "Asa Norte 408", "Águas Claras perto da estação", "Samambaia")


def _criar_e_confirmar_sala(cliente: TestClient, membros: list[dict] = MEMBROS_SALA):
    r = cliente.post(
        "/api/salas",
        json={"nome_role": "Encontro da Turma", "organizador": membros[0]["nome"], "maior_de_idade": True},
    )
    assert r.status_code == 201, r.text
    dados = r.json()
    codigo, tok_org = dados["codigo"], dados["token_organizador"]

    pessoas = {}
    for m in membros:
        re_p = cliente.post(f"/api/salas/{codigo}/participantes", json={**m, "maior_de_idade": True})
        assert re_p.status_code == 201, re_p.text
        corpo = re_p.json()
        rc = cliente.post(
            f"/api/salas/{codigo}/participantes/{corpo['participante_id']}/confirmar",
            headers={"X-Token": corpo["token"]},
        )
        assert rc.status_code == 200, rc.text
        pessoas[m["nome"]] = (corpo["participante_id"], corpo["token"])
    return codigo, tok_org, pessoas


def _garantir_zero_vazamento_cofre(painel: dict, membros: list[dict]):
    """Varre o JSON público do painel atrás de qualquer dado exclusivo do Cofre (RNF-02)."""
    texto = json.dumps(painel, ensure_ascii=False)
    texto_sem_tempos = re.sub(r'"tempo_(?:medio|maximo)_chegada_min":\s*\d+|~\d+\s*min', "", texto)
    for m in membros:
        assert not re.search(rf'(?<![\w.%]){m["teto"]}(?:[.,]00?)?(?![\w.%])', texto_sem_tempos), (
            f"Teto {m['teto']} de {m['nome']} vazou no painel público"
        )
        assert m["origem"] not in texto, f"Origem '{m['origem']}' vazou no painel público"
        assert m["horarios"] not in texto, f"Horários '{m['horarios']}' vazaram no painel público"
        assert m["preferencias"] not in texto, f"Preferências '{m['preferencias']}' vazaram no painel público"
    for chave_privada in ("por_participante", "campos_originais", "token_hash", '"teto'):
        assert chave_privada not in texto, f"Chave privada {chave_privada} vazou no painel público"


# ------------------------------------------------------------------ 1. Adaptador

def test_adaptador_converte_confirmados_para_contrato_dados_sala():
    g = GerenciadorSalas(RepositorioMemoria(), relogio=lambda: AGORA)
    sala, _ = g.criar_sala("Rolê do Grupo", "Bia", True)
    for i, m in enumerate(MEMBROS_SALA):
        p, tok = g.entrar(sala.codigo, m["nome"], True, m["origem"], m["horarios"], m["teto"], m["preferencias"])
        if i < 3:
            g.confirmar(sala.codigo, p.id, tok)

    sala_atual = g.repo.obter(sala.codigo)
    dados = adaptar_sala_para_multiagente(sala_atual, AGORA)
    assert dados["codigo"] == sala.codigo
    assert dados["agora"] == AGORA
    assert len(dados["membros"]) == 3  # somente confirmados
    # LGPD / ADR 0008: origem passada ao adaptador é somente a RA interpretada, nunca o texto/endereço bruto
    assert dados["membros"][0]["origem"] == "Ceilândia"
    assert dados["membros"][1]["origem"] == "Plano Piloto"
    assert "408" not in dados["membros"][1]["origem"]

    cofre = grafo_mod.cofre_dos_dados(dados)
    assert list(cofre.membros) == ["m1", "m2", "m3"]
    assert cofre.membros["m1"].perfil.ra == "Ceilândia"
    assert cofre.membros["m2"].perfil.teto == 147
    assert cofre.janelas


def test_lgpd_nao_persiste_texto_bruto_e_preserva_datas_relativas_e_perfil_completo(tmp_path):
    """Achados #1, #2 e #4: zero texto bruto persistido no banco (ADR 0008), sem drift em datas relativas
    ('amanhã'/'hoje') e round-trip fiel de acessibilidade, Arte/Cultura, Experiência/Evento e janela matinal 06h–10h."""
    relogio = {"agora": datetime(2026, 11, 10, 14, 0)}  # terça 10/11
    cli_db = SupabaseClient(use_memory_fallback=False, db_path=tmp_path / "lgpd.db")
    cli_db.garantir_schema()
    repo = RepositorioSupabase(cli_db)
    try:
        g = GerenciadorSalas(repo, relogio=lambda: relogio["agora"], cliente_llm=ClienteLLM(offline=True))
        sala, _ = g.criar_sala("Trilha e Cultura", "Ana", True)

        # Ana entra na terça com endereço detalhado e expressão relativa "amanhã"
        p1, t1 = g.entrar(
            sala.codigo, "Ana", True,
            "SQN 408 Bloco D apto 302",
            "amanhã das 6h da manhã às 10h",
            "80",
            "galeria ou evento, preciso de acessibilidade, vou de carro",
        )
        g.confirmar(sala.codigo, p1.id, t1)

        # Bia entra na quarta dizendo "hoje" para o mesmo dia (11/11)
        relogio["agora"] = datetime(2026, 11, 11, 5, 0)
        p2, t2 = g.entrar(
            sala.codigo, "Bia", True,
            "Águas Claras perto da estação",
            "hoje das 6h da manhã às 10h",
            "70",
            "esporte ou parque, vou de metrô",
        )
        g.confirmar(sala.codigo, p2.id, t2)

        # 1) LGPD: endereço detalhado NÃO existe em sala_participantes.perfil_json
        cur = cli_db._get_connection().cursor()
        cur.execute("SELECT perfil_json FROM sala_participantes;")
        raw_db = " ".join(str(r["perfil_json"]) for r in cur.fetchall())
        assert "Bloco D" not in raw_db and "apto 302" not in raw_db
        assert "campos_originais" not in raw_db

        # 2) Datas relativas + round-trip fiel no adaptador na quarta (dia seguinte à entrada da Ana)
        sala_db = repo.obter(sala.codigo)
        dados = adaptar_sala_para_multiagente(sala_db, relogio["agora"])
        cofre = grafo_mod.cofre_dos_dados(dados)
        assert cofre.janelas, "Ana ('amanhã' na terça) e Bia ('hoje' na quarta) devem coincidir em 11/11"
        assert cofre.janelas[0].inicio == datetime(2026, 11, 11, 6, 0)
        assert cofre.janelas[0].fim == datetime(2026, 11, 11, 10, 0)
        assert "acess_entrada_sem_degrau" in cofre.membros["m1"].perfil.preferencias.restricoes
        assert "Arte / Cultura" in cofre.membros["m1"].perfil.preferencias.tipos
        assert "Experiência / Evento" in cofre.membros["m1"].perfil.preferencias.tipos
    finally:
        cli_db.fechar()


def test_adaptador_recusa_menos_de_dois_confirmados():
    g = GerenciadorSalas(RepositorioMemoria(), relogio=lambda: AGORA)
    sala, _ = g.criar_sala("Só Uma Pessoa", "Bia", True)
    p, tok = g.entrar(sala.codigo, "Bia", True, "Guará", "sábado à noite", "80", "bar")
    g.confirmar(sala.codigo, p.id, tok)
    with pytest.raises(ValueError, match="pelo menos 2"):
        adaptar_sala_para_multiagente(g.repo.obter(sala.codigo), AGORA)


# ------------------------------------------------------------------ 2. Rota com OFFLINE=1 (Memória e SQLite/Supabase)

@pytest.mark.parametrize("backend", ["memoria", "supabase"])
def test_gerar_sugestoes_offline_executa_grafo_real_e_nao_vaza_cofre(backend, monkeypatch):
    monkeypatch.setenv("OFFLINE", "1")
    busca_vetorial.limpar_cache()

    cli_db = None
    if backend == "supabase":
        cli_db = SupabaseClient(use_memory_fallback=True)
        cli_db.garantir_schema()
        repo = RepositorioSupabase(cli_db)
    else:
        repo = RepositorioMemoria()

    chamadas_grafo: list[dict] = []
    original_executar = gs_mod.executar

    def espiar_executar(cofre, cliente_llm, **kwargs):
        chamadas_grafo.append({
            "sala_id": cofre.sala_id,
            "membros": list(cofre.membros),
            "offline": cliente_llm.offline,
        })
        return original_executar(cofre, cliente_llm, **kwargs)

    monkeypatch.setattr(gs_mod, "executar", espiar_executar)

    g = GerenciadorSalas(repo, relogio=lambda: AGORA)
    app.dependency_overrides[obter_gerenciador] = lambda: g
    try:
        cliente = TestClient(app)
        codigo, tok_org, pessoas = _criar_e_confirmar_sala(cliente)

        resp = cliente.post(f"/api/salas/{codigo}/gerar-sugestoes", headers={"X-Token": tok_org})
        assert resp.status_code == 200, resp.text
        painel = resp.json()

        # Garante que cofre_da_sala + executar (LangGraph real) foi executado em modo offline
        assert len(chamadas_grafo) == 1
        assert chamadas_grafo[0]["offline"] is True
        assert chamadas_grafo[0]["membros"] == ["m1", "m2", "m3", "m4"]

        assert painel["status"] == "votacao"
        assert painel["motor"] == "multiagente_langgraph"
        cartoes = painel["sugestoes"]
        assert 3 <= len(cartoes) <= 4

        base = {str(x["id"]): x for x in carregar_lugares()}
        for c in cartoes:
            assert c["lugar_id"] in base
            assert c["texto_por"] == "reserva_por_regras"
            for campo in (
                "titulo", "resumo_acesso", "por_que_combina", "custo_medio_rs",
                "consumo_estimado_rs", "endereco", "tiktok_url", "explicacao", "nota_justica",
            ):
                assert campo in c, f"Campo ausente no cartão: {campo}"
            assert c["titulo"].strip()
            assert c["resumo_acesso"].strip()
            assert c["por_que_combina"].strip()
            assert isinstance(c["custo_medio_rs"], (int, float))

        # Confere persistência em GET /api/salas/{codigo} (incluindo motor)
        painel_get = cliente.get(f"/api/salas/{codigo}").json()
        assert painel_get["status"] == "votacao"
        assert painel_get["motor"] == "multiagente_langgraph"
        assert len(painel_get["sugestoes"]) == len(cartoes)
        assert [c["titulo"] for c in painel_get["sugestoes"]] == [c["titulo"] for c in cartoes]
        assert [c["resumo_acesso"] for c in painel_get["sugestoes"]] == [c["resumo_acesso"] for c in cartoes]
        assert [c["por_que_combina"] for c in painel_get["sugestoes"]] == [c["por_que_combina"] for c in cartoes]

        # Confere remap m1..mN -> participante_id em meu_custo_e_tempo e respeito ao teto
        for m in MEMBROS_SALA:
            pid, tok = pessoas[m["nome"]]
            visao = cliente.get(f"/api/salas/{codigo}/participantes/{pid}", headers={"X-Token": tok}).json()
            assert set(visao["meu_custo_e_tempo"]) == {c["id"] for c in cartoes}
            for info in visao["meu_custo_e_tempo"].values():
                assert info is not None
                assert float(info["gasto_total_rs"]) <= float(m["teto"])

        # Sigilo absoluto (RNF-02) nas duas respostas públicas
        _garantir_zero_vazamento_cofre(painel, MEMBROS_SALA)
        _garantir_zero_vazamento_cofre(painel_get, MEMBROS_SALA)
    finally:
        app.dependency_overrides.clear()
        if cli_db is not None:
            cli_db.fechar()


# ------------------------------------------------------------------ 3. RAG Vetorial + LLM mockado + Zero Vazamento

class _RespHTTP:
    def __init__(self, corpo: dict, status: int = 200):
        self.status_code = status
        self._corpo = corpo

    def json(self):
        return self._corpo


class _SessaoLLMFalsa:
    def __init__(self):
        self.corpos: list[dict] = []

    def post(self, url, json=None, timeout=None, headers=None):  # noqa: A002
        self.corpos.append(json)
        agente = json["response_format"]["json_schema"]["name"]
        conteudo = json["messages"][1]["content"]
        if agente == "pesquisa_planejar":
            resp = {
                "consultas": [{"texto": "restaurante animado em Brasília", "tipos_role": ["comer_beber"],
                               "exigir": [], "ras": []}],
                "raciocinio": "buscar opções animadas para o grupo",
            }
        elif agente == "pesquisa_selecionar":
            m = re.search(r'<dados origem="documentos_da_base" marca="(\w+)">\n(.*)\n</dados marca="\1">',
                          conteudo, re.DOTALL)
            docs = __import__("json").loads(m.group(2))
            resp = {
                "candidatos": [{"id": d["id"], "motivo": "Combina com o grupo.", "trecho": d["nome"]}
                               for d in docs[:10]],
                "observacao": "",
            }
        elif agente == "comunicacao":
            m = re.search(r'<dados origem="fatos_dos_cartoes" marca="(\w+)">\n(.*)\n</dados marca="\1">',
                          conteudo, re.DOTALL)
            fatos = __import__("json").loads(m.group(2))["cartoes"]
            resp = {
                "cartoes": [
                    {
                        "id": f["id"],
                        "titulo": f"Encontro especial em {f['ra_do_lugar']}",
                        "resumo_acesso": "Fica no meio do caminho para o grupo chegar tranquilo.",
                        "por_que_combina": "Combina com o estilo pedido e cabe no orçamento da turma.",
                    }
                    for f in fatos
                ]
            }
        else:  # juiz_comunicacao / juiz_pesquisa
            resp = {"afirmacoes": [], "exposicoes": []}
        return _RespHTTP({
            "model": json["model"],
            "choices": [{"message": {"content": __import__("json").dumps(resp, ensure_ascii=False)}}],
            "usage": {"total_tokens": 120, "cost": 0.0001},
        })


def test_gerar_sugestoes_usa_rag_vetorial_comunicacao_llm_e_protege_cofre(monkeypatch):
    monkeypatch.delenv("OFFLINE", raising=False)
    busca_vetorial.limpar_cache()

    vetores_chamados: list[str] = []
    lugares = list(carregar_lugares())
    ids_v, mat = busca_vetorial.carregar_vetores()
    idx_por_id = {lid: i for i, lid in enumerate(ids_v)}
    # Escolhe um vetor real de bar/restaurante em Águas Claras ou Taguatinga para simular consulta semântica viável
    semente_id = next(
        l["id"] for l in lugares
        if l["id"] in idx_por_id
        and l.get("tipo_de_role") in ("Bar / Boteco / Pub", "Restaurante / Gastronomia")
        and "Águas Claras" in str(l.get("regiao_administrativa") or "")
        and float(l.get("custo_medio_rs") or 999) <= 45
    )
    vetor_semente = mat[idx_por_id[semente_id]]

    def fake_similaridades(pergunta: str, sessao=None):
        vetores_chamados.append(pergunta)
        scores = {i: round(float(c), 4) for i, c in zip(ids_v, mat @ vetor_semente)}
        return scores, {"latencia_ms": 12.5, "custo_usd": 1e-6, "cache_hit": False, "erro": None}

    monkeypatch.setattr(busca_vetorial, "similaridades", fake_similaridades)

    sessao_llm = _SessaoLLMFalsa()
    cliente_llm = ClienteLLM(sessao=sessao_llm, chave="sk-or-teste-falso")
    g = GerenciadorSalas(RepositorioMemoria(), relogio=lambda: AGORA, cliente_llm=cliente_llm, busca="vetorial")
    app.dependency_overrides[obter_gerenciador] = lambda: g
    try:
        cliente = TestClient(app)
        codigo, tok_org, _ = _criar_e_confirmar_sala(cliente)

        resp = cliente.post(f"/api/salas/{codigo}/gerar-sugestoes", headers={"X-Token": tok_org})
        assert resp.status_code == 200, resp.text
        painel = resp.json()

        # Busca vetorial foi de fato acionada na Pesquisa
        assert vetores_chamados, "Busca RAG vetorial deveria ter sido chamada pelo agente de Pesquisa"
        assert painel["status"] == "votacao"
        assert 3 <= len(painel["sugestoes"]) <= 4
        assert all(c["texto_por"] == "agente_comunicacao" for c in painel["sugestoes"])
        assert all(c["titulo"].startswith("Encontro especial em ") for c in painel["sugestoes"])

        # Nenhum dado do Cofre foi enviado à OpenRouter (RNF-02)
        assert sessao_llm.corpos
        for corpo in sessao_llm.corpos:
            texto_user = json.dumps([m for m in corpo["messages"] if m["role"] != "system"], ensure_ascii=False)
            for m in MEMBROS_SALA:
                assert not re.search(rf"\b{re.escape(m['nome'])}\b", texto_user), m["nome"]
                assert not re.search(rf"\b{re.escape(m['teto'])}\b", texto_user), m["teto"]
            for orig in ORIGENS_PRIVADAS:
                assert orig not in texto_user

        # E nenhum dado do Cofre apareceu na resposta pública
        _garantir_zero_vazamento_cofre(painel, MEMBROS_SALA)
    finally:
        app.dependency_overrides.clear()
        busca_vetorial.limpar_cache()


# ------------------------------------------------------------------ 4. Fallback determinístico do RAG vetorial

@pytest.mark.parametrize("modo_falha", ["timeout", "http_503", "offline"])
def test_pesquisa_vetorial_cai_para_lexica_em_falha_timeout_ou_offline(modo_falha, monkeypatch):
    busca_vetorial.limpar_cache()
    lugares = list(carregar_lugares())
    consulta = Consulta(texto="barzinho animado com música", tipos_role=["comer_beber"], exigir=[], ras=[])

    if modo_falha == "offline":
        monkeypatch.setenv("OFFLINE", "1")
        monkeypatch.setattr(busca_vetorial, "segredo", lambda _: "sk-or-chave-nao-deve-ser-usada")

        def nunca_chamar(*a, **k):
            raise AssertionError("OFFLINE=1 não pode disparar chamada HTTP")

        monkeypatch.setattr(busca_vetorial.requests, "post", nunca_chamar)
        itens, meta = ferramentas.buscar(consulta, lugares, busca="vetorial", k=6)
        assert meta["busca"] == "lexica"
        assert "offline" in (meta["erro"] or "").lower()
        assert len(itens) == 6
    else:
        monkeypatch.delenv("OFFLINE", raising=False)
        monkeypatch.setattr(busca_vetorial, "segredo", lambda _: "sk-or-teste")

        class _SessaoFalha:
            def post(self, *a, **k):
                if modo_falha == "timeout":
                    raise requests.Timeout("OpenRouter timeout 15s")
                return _RespHTTP({"error": "service unavailable"}, status=503)

        monkeypatch.setattr(
            busca_vetorial,
            "requests",
            type("M", (), {"post": _SessaoFalha().post, "RequestException": requests.RequestException}),
        )
        itens, meta = ferramentas.buscar(consulta, lugares, busca="vetorial", k=6)
        assert meta["busca"] == "lexica"
        assert meta["erro"]
        assert len(itens) == 6

        # Via `pesquisa.pesquisar(..., busca="vetorial")` também converge sem erro
        r = pesquisa.pesquisar(
            {"tamanho": 3, "tipos": ["Bar / Boteco / Pub"], "tipos_pedidos": {"Bar / Boteco / Pub": "3 de 3"},
             "vibes": [], "evitar": [], "restricoes": [], "trechos_pedido": ["barzinho"], "janela": None},
            None,
            lugares,
            ClienteLLM(sessao=_SessaoFalha(), chave="sk-or-teste"),
            busca="vetorial",
        )
        assert len(r["candidatos"]) >= 3
        assert all(b["busca"] == "lexica" for b in r["buscas"])

    busca_vetorial.limpar_cache()


# ------------------------------------------------------------------ 5. Langfuse Spans, trace_url e flush

def test_gerar_sugestoes_registra_spans_langfuse_trace_url_e_faz_flush(monkeypatch):
    monkeypatch.setenv("OFFLINE", "1")
    spans_registrados: list[dict] = []
    flushes = {"count": 0}
    trace_falso = "https://cloud.langfuse.com/project/proj-teste/traces/trace-issue-94"

    def fake_registrar(nome_agente="", entrada=None, saida=None, *, nomes_proibidos=None, **metadados):
        spans_registrados.append({
            "nome_agente": nome_agente,
            "entrada": entrada,
            "saida": saida,
            "nomes_proibidos": list(nomes_proibidos or []),
            "metadados": metadados,
        })

    monkeypatch.setattr(grafo_mod, "registrar_span_agente", fake_registrar)
    monkeypatch.setattr(grafo_mod, "obter_trace_url", lambda tid=None: trace_falso)
    monkeypatch.setattr(salas_rotas, "flush_telemetria", lambda: flushes.__setitem__("count", flushes["count"] + 1))

    g = GerenciadorSalas(RepositorioMemoria(), relogio=lambda: AGORA)
    app.dependency_overrides[obter_gerenciador] = lambda: g
    try:
        cliente = TestClient(app)
        codigo, tok_org, _ = _criar_e_confirmar_sala(cliente)
        resp = cliente.post(f"/api/salas/{codigo}/gerar-sugestoes", headers={"X-Token": tok_org})
        assert resp.status_code == 200, resp.text
        painel = resp.json()

        assert painel["trace_url"] == trace_falso
        assert cliente.get(f"/api/salas/{codigo}").json()["trace_url"] == trace_falso
        assert flushes["count"] == 1

        nomes_spans = {s["nome_agente"] for s in spans_registrados}
        esperados = {
            "grafo_sala_multiagente",
            "agente_0_pessoal",
            "agente_orquestrador_consolidar",
            "agente_1_pesquisa",
            "agente_2_logistica",
            "agente_3_validacao",
            "agente_4_comunicacao",
            "agente_3_validacao_textos",
            "agente_orquestrador_finalizar",
        }
        assert esperados <= nomes_spans, f"Faltam spans: {esperados - nomes_spans}"

        # Nenhum span recebeu teto ou origem individual e mascarar_pii real sanitiza nomes/chaves
        from src.telemetria.langfuse_agentes import mascarar_pii

        dump_spans = json.dumps(spans_registrados, ensure_ascii=False, default=str)
        for m in MEMBROS_SALA:
            assert m["origem"] not in dump_spans
            assert not re.search(rf'(?<![\w.]){m["teto"]}(?:[.,]00?)?(?![\w.])', dump_spans)
        assert all(set(s["nomes_proibidos"]) == {m["nome"] for m in MEMBROS_SALA} for s in spans_registrados)
        mascarado = mascarar_pii({"texto": "A Bia sai de Ceilândia", "teto": 83}, nomes_proibidos=["Bia"])
        assert "Bia" not in mascarado["texto"] and mascarado["teto"] == "[DADO_PRIVADO_REMOVIDO]"
    finally:
        app.dependency_overrides.clear()


# ------------------------------------------------------------------ 6. Resiliência em falha inesperada do grafo

def test_gerar_sugestoes_faz_fallback_deterministico_se_grafo_falhar(monkeypatch):
    from src.agentes.comunicacao import CartaoSugestaoValidado

    monkeypatch.setenv("OFFLINE", "1")

    def grafo_quebrado(*a, **k):
        raise RuntimeError("Falha simulada no orquestrador LangGraph")

    monkeypatch.setattr(gs_mod, "executar", grafo_quebrado)

    g = GerenciadorSalas(RepositorioMemoria(), relogio=lambda: AGORA)
    app.dependency_overrides[obter_gerenciador] = lambda: g
    try:
        cliente = TestClient(app)
        codigo, tok_org, _ = _criar_e_confirmar_sala(cliente)
        resp = cliente.post(f"/api/salas/{codigo}/gerar-sugestoes", headers={"X-Token": tok_org})
        assert resp.status_code == 200, resp.text
        painel = resp.json()
        assert painel["status"] == "votacao"
        assert painel["motor"] == "regras"
        assert 3 <= len(painel["sugestoes"]) <= 4
        assert any("indisponível" in a for a in painel["avisos"])
        assert all(c["texto_por"] == "fallback_deterministico" for c in painel["sugestoes"])
        assert all(c["titulo"] and c["resumo_acesso"] and c["por_que_combina"] for c in painel["sugestoes"])
        for c in painel["sugestoes"]:
            CartaoSugestaoValidado.model_validate(c)
            assert 0.0 <= c["pontuacao"] <= 1.0
        _garantir_zero_vazamento_cofre(painel, MEMBROS_SALA)
    finally:
        app.dependency_overrides.clear()


def test_flag_roles_usar_multiagente_desliga_grafo_e_expoe_motor_regras(monkeypatch):
    """ROLES_USAR_MULTIAGENTE=0 desvia do grafo LangGraph e usa diretamente o motor de regras."""
    monkeypatch.setenv("ROLES_USAR_MULTIAGENTE", "0")

    def nunca_executar(*a, **k):
        raise AssertionError("Com ROLES_USAR_MULTIAGENTE=0 o grafo não deve ser chamado")

    monkeypatch.setattr(gs_mod, "executar", nunca_executar)

    g = GerenciadorSalas(RepositorioMemoria(), relogio=lambda: AGORA)
    app.dependency_overrides[obter_gerenciador] = lambda: g
    try:
        cliente = TestClient(app)
        codigo, tok_org, _ = _criar_e_confirmar_sala(cliente)
        resp = cliente.post(f"/api/salas/{codigo}/gerar-sugestoes", headers={"X-Token": tok_org})
        assert resp.status_code == 200, resp.text
        painel = resp.json()
        assert painel["status"] == "votacao"
        assert painel["motor"] == "regras"
        assert painel["trace_url"] is None
        assert 3 <= len(painel["sugestoes"]) <= 4
        _garantir_zero_vazamento_cofre(painel, MEMBROS_SALA)
    finally:
        app.dependency_overrides.clear()


def test_no_finalizar_preserva_fonte_url_e_fonte_tipo_para_lugares_osm():
    """Preparação #124: lugares OSM/GDF sem tiktok_url usam fonte_url e fonte_tipo em no_finalizar."""
    lugar_osm = {
        "id": "osm_parque_aguas_claras",
        "nome": "Parque Ecológico de Águas Claras",
        "tipo_de_role": "Ao Ar Livre / Parque",
        "regiao_administrativa": "Águas Claras",
        "endereco": "Av. Castanheiras, Águas Claras",
        "lat": -15.8342,
        "lng": -48.0268,
        "custo_medio_rs": 0.0,
        "horario_funcionamento": "Todos os dias: 6h às 22h",
        "vibes": ["Ao Ar Livre"],
        "resumo_sensorial": "Parque arborizado com trilhas e quadras em Águas Claras.",
        "fonte_tipo": "osm",
        "fonte_url": "https://www.openstreetmap.org/way/123456",
        "verificado_em": "2026-12-03",
    }
    g = GerenciadorSalas(
        RepositorioMemoria(),
        relogio=lambda: AGORA,
        lugares=[lugar_osm],
        cliente_llm=ClienteLLM(offline=True),
    )
    sala, tok_org = g.criar_sala("Parque no Sábado", "Bia", True)
    p1, t1 = g.entrar(sala.codigo, "Bia", True, "Águas Claras", "sábado à tarde", "50", "parque, metrô")
    p2, t2 = g.entrar(sala.codigo, "Leo", True, "Taguatinga", "sábado à tarde", "50", "parque, ônibus")
    g.confirmar(sala.codigo, p1.id, t1)
    g.confirmar(sala.codigo, p2.id, t2)

    painel = g.gerar_sugestoes(sala.codigo, tok_org)
    assert painel["motor"] == "multiagente_langgraph"
    assert len(painel["sugestoes"]) == 1
    cartao = painel["sugestoes"][0]
    # Issue #221: fonte OSM verificável vai em `fonte_url`, nunca em `tiktok_url`.
    assert cartao["fonte_url"] == "https://www.openstreetmap.org/way/123456"
    assert cartao["tiktok_url"] is None
    assert cartao["fonte_tipo"] == "osm"
    assert "© openstreetmap contributors" in cartao["fonte"].lower()
    assert "autor desconhecido" not in cartao["fonte"].lower()


# ------------------------------------------------------------------ 7. Migração SQLite legado, janelas adjacentes e timeout na rota

def test_migracao_sqlite_legado_e_truncamento_titulo_longo(tmp_path):
    """Achados #3 e #6: banco SQLite criado sem colunas novas é migrado por garantir_schema() e titulo > 200 chars é truncado."""
    import sqlite3

    db_path = tmp_path / "legado.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript("""
        CREATE TABLE salas (
            id TEXT PRIMARY KEY,
            codigo_sala VARCHAR(16) NOT NULL UNIQUE,
            nome_role VARCHAR(120) NOT NULL,
            organizador_nome VARCHAR(80) NOT NULL,
            token_organizador_hash VARCHAR(64) NOT NULL,
            status VARCHAR(30) NOT NULL DEFAULT 'coletando',
            criador_id TEXT NULL,
            janela_escolhida_inicio TEXT NULL,
            janela_escolhida_fim TEXT NULL,
            sugestao_vencedora_id TEXT NULL,
            janelas_comuns_json TEXT NULL,
            resultado_json TEXT NULL,
            avisos_json TEXT NULL,
            expira_em TEXT NULL,
            criado_em TEXT NULL,
            atualizado_em TEXT NULL
        );
        CREATE TABLE sugestoes_role (
            id TEXT PRIMARY KEY,
            sala_id TEXT NOT NULL,
            posicao INT DEFAULT 1,
            letra_card VARCHAR(4) DEFAULT 'A',
            local_id VARCHAR(64) NOT NULL,
            nome_local VARCHAR(120) NOT NULL,
            tipo VARCHAR(60) NOT NULL DEFAULT 'bar',
            regiao_ra VARCHAR(80) NOT NULL,
            endereco TEXT NOT NULL,
            inicio TEXT NOT NULL,
            fim TEXT NOT NULL,
            horario_texto VARCHAR(120) NOT NULL,
            horario_situacao VARCHAR(40) DEFAULT 'aberto',
            contagem VARCHAR(40) DEFAULT 'todos podem',
            consumo_rs NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
            gasto_min NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
            gasto_max NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
            tempo_medio_min INT NULL,
            tempo_max_min INT NULL,
            nota_justica NUMERIC(5, 2) DEFAULT 0.00,
            pontuacao NUMERIC(5, 2) DEFAULT 0.00,
            explicacao TEXT NOT NULL,
            tiktok_url TEXT NULL,
            fonte VARCHAR(80) DEFAULT '2fa',
            criado_em TEXT NULL,
            CONSTRAINT uq_sugestao_sala_id UNIQUE (sala_id, id)
        );
    """)
    conn.commit()
    conn.close()

    cli = SupabaseClient(use_memory_fallback=False, db_path=db_path)
    try:
        cli.garantir_schema()
        repo = RepositorioSupabase(cli)
        g = GerenciadorSalas(repo, relogio=lambda: AGORA, cliente_llm=ClienteLLM(offline=True))
        sala, tok_org = g.criar_sala("Migração", "Bia", True)
        for m in MEMBROS_SALA[:2]:
            p, t = g.entrar(sala.codigo, m["nome"], True, m["origem"], m["horarios"], m["teto"], m["preferencias"])
            g.confirmar(sala.codigo, p.id, t)
        painel = g.gerar_sugestoes(sala.codigo, tok_org)
        assert painel["status"] == "votacao"
        assert all(0.0 <= c["pontuacao"] <= 1.0 for c in painel["sugestoes"])

        # Título > 200 chars é truncado com segurança antes do INSERT
        sala_obj = repo.obter(sala.codigo)
        sala_obj.sugestoes[0].titulo = "X" * 260
        repo.salvar(sala_obj)
        sala_rec = repo.obter(sala.codigo)
        assert len(sala_rec.sugestoes[0].titulo) == 200
    finally:
        cli.fechar()


def test_janelas_adjacentes_nao_atribuem_por_participante_a_quem_nao_pode():
    """Achado #5: lugar que abre 18h–22h não deve casar a janela adjacente 14h–18h."""
    from src.interpretador.campos import interpretar_campos
    from src.salas.janelas import JanelaComum

    perfis = {
        "p1": interpretar_campos("Taguatinga", "sábado das 14h às 24h", "80", "bar, ônibus", agora=AGORA),
        "p2": interpretar_campos("Águas Claras", "sábado das 14h às 24h", "80", "bar, metrô", agora=AGORA),
        "p3": interpretar_campos("Ceilândia", "sábado das 14h às 18h", "50", "bar, ônibus", agora=AGORA),
    }
    janelas = [
        JanelaComum(datetime(2026, 11, 21, 14, 0), datetime(2026, 11, 21, 18, 0), frozenset({"p1", "p2", "p3"}), 3),
        JanelaComum(datetime(2026, 11, 21, 18, 0), datetime(2026, 11, 22, 0, 0), frozenset({"p1", "p2"}), 3),
    ]
    lugar = {
        "id": "bar_noite", "nome": "Bar Noturno", "tipo_de_role": "Bar / Boteco / Pub",
        "regiao_administrativa": "Taguatinga", "endereco": "QNA 1", "lat": -15.8147, "lng": -48.0251,
        "custo_medio_rs": 30,
    }
    cartao = {
        "id": "A", "posicao": 1, "lugar_id": "bar_noite", "nome": "Bar Noturno", "tipo": "Bar / Boteco / Pub",
        "ra": "Taguatinga", "regiao_administrativa": "Taguatinga", "endereco": "QNA 1",
        "inicio": "2026-11-21T18:00:00", "fim": "2026-11-21T22:00:00",
        "horario": "sáb 21/11, 18h–22h", "horario_situacao": "aberto", "quantos_podem": "2 de 3 podem",
        "consumo_estimado_rs": "30.00", "faixa_gasto_rs": {"min": "41.00", "max": "41.00"},
        "nota_justica": 85.0, "pontuacao": 0.82, "explicacao": "ok",
    }
    sugestoes = gs_mod._mapear_cartoes_multiagente([cartao], janelas, perfis, {"bar_noite": lugar})
    assert set(sugestoes[0].por_participante) == {"p1", "p2"}
    assert "p3" not in sugestoes[0].por_participante
    assert sugestoes[0].pontuacao == pytest.approx(0.82)


def test_gerar_sugestoes_pela_rota_cai_para_lexica_em_timeout_openrouter(monkeypatch):
    """Achado #14: timeout da OpenRouter na busca vetorial cai para léxica passando pela rota HTTP real."""
    monkeypatch.delenv("OFFLINE", raising=False)
    busca_vetorial.limpar_cache()
    monkeypatch.setattr(busca_vetorial, "segredo", lambda _: "sk-or-teste")

    class _SessaoTimeout:
        def post(self, *a, **k):
            raise requests.Timeout("OpenRouter timeout 15s")

    monkeypatch.setattr(
        busca_vetorial,
        "requests",
        type("M", (), {"post": _SessaoTimeout().post, "RequestException": requests.RequestException}),
    )

    g = GerenciadorSalas(
        RepositorioMemoria(),
        relogio=lambda: AGORA,
        cliente_llm=ClienteLLM(sessao=_SessaoTimeout(), chave="sk-or-teste"),
        busca="vetorial",
    )
    app.dependency_overrides[obter_gerenciador] = lambda: g
    try:
        cliente = TestClient(app)
        codigo, tok_org, _ = _criar_e_confirmar_sala(cliente)
        resp = cliente.post(f"/api/salas/{codigo}/gerar-sugestoes", headers={"X-Token": tok_org})
        assert resp.status_code == 200, resp.text
        painel = resp.json()
        assert painel["status"] == "votacao"
        assert 3 <= len(painel["sugestoes"]) <= 4
        _garantir_zero_vazamento_cofre(painel, MEMBROS_SALA)
    finally:
        app.dependency_overrides.clear()
        busca_vetorial.limpar_cache()
