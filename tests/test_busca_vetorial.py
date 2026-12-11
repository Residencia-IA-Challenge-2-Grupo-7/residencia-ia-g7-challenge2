"""Testes da busca vetorial e híbrida do Modo B (embeddings gemini-embedding-001 pela OpenRouter). Sem rede."""
import http.client
import io
import json
import logging
import math
import urllib.error
from pathlib import Path

import numpy as np
import pytest
import requests
from fastapi.testclient import TestClient

from src.logistica.transporte_df import resolver_ra
from src.main import app
from src.rag import banco_vetorial, busca_vetorial, coletor_tiktok_2fa, guardrails as gr, llm_pura
from src.telemetria import logger_metricas as lm
from src.rag.busca_lexica import fundir_rankings, recuperar_com_guardrails

RAIZ = Path(__file__).resolve().parent.parent
VETORES = {d["id"]: d for d in json.loads((RAIZ / "data" / "banco_vetorial_embeddings.json").read_text(encoding="utf-8"))}
DONA_CLEIDE = "tiktok_7612334793040186632"


class _Resposta:
    def __init__(self, status, corpo):
        self.status_code, self._corpo = status, corpo

    def json(self):
        return self._corpo


class EmbeddingsFalsos:
    """Imita /api/v1/embeddings devolvendo um vetor fixo e guarda o corpo enviado."""

    def __init__(self, vetor, status=200):
        self.vetor, self.status, self.corpos = list(vetor), status, []

    def post(self, url, timeout, headers, json):
        self.corpos.append(json)
        return _Resposta(self.status, {"data": [{"embedding": self.vetor}], "provider": "Google",
                                       "usage": {"prompt_tokens": 8, "cost": 1.2e-06}})


@pytest.fixture(autouse=True)
def isolar(monkeypatch, tmp_path):
    monkeypatch.setattr(lm, "ARQUIVO_CACHE_PADRAO", tmp_path / "cache.json")
    monkeypatch.setattr(lm, "ARQUIVO_METRICAS_PADRAO", tmp_path / "metricas.jsonl")
    lm._MEMORIA_CACHE.clear()
    busca_vetorial.limpar_cache()
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    monkeypatch.delenv("OFFLINE", raising=False)
    yield
    busca_vetorial.limpar_cache()


def _com_embedding(monkeypatch, vetor, status=200):
    falso = EmbeddingsFalsos(vetor, status)
    monkeypatch.setattr(busca_vetorial, "segredo", lambda nome: "chave-de-teste")
    monkeypatch.setattr(busca_vetorial, "requests", type("M", (), {"post": falso.post,
                                                                   "RequestException": requests.RequestException}))
    return falso


def test_fusao_por_posicao_premia_quem_vai_bem_nas_duas_ordens():
    assert fundir_rankings([["a", "b", "c"], ["b", "c", "a"]])[0] == "b"
    assert fundir_rankings([["a", "b"], ["a", "b"]]) == ["a", "b"]


def test_vetor_de_um_lugar_como_pergunta_traz_o_proprio_lugar_em_primeiro(monkeypatch):
    falso = _com_embedding(monkeypatch, VETORES[DONA_CLEIDE]["embedding_vector"])
    guard, lugares = recuperar_com_guardrails("rodízio de caldos com brinquedoteca", top_k=3, busca="vetorial")
    assert guard.busca == "vetorial" and guard.permitido
    assert lugares[0]["id"] == DONA_CLEIDE
    assert lugares[0]["score_similaridade"] == pytest.approx(1.0, abs=1e-3)
    assert "score_lexico" in lugares[0]
    corpo = falso.corpos[0]
    assert corpo["model"] == "google/gemini-embedding-001"
    assert corpo["provider"] == {"zdr": True, "data_collection": "deny"}  # sem retenção, como os LLMs


def test_hibrida_usa_as_duas_ordens_e_o_cosseno_no_guardrail(monkeypatch):
    _com_embedding(monkeypatch, VETORES[DONA_CLEIDE]["embedding_vector"])
    guard, lugares = recuperar_com_guardrails("rodízio de caldos com brinquedoteca em Águas Claras", busca="hibrida")
    assert guard.busca == "hibrida" and lugares[0]["id"] == DONA_CLEIDE
    assert guard.score_maximo == pytest.approx(1.0, abs=1e-3)


def test_pergunta_longe_de_todos_os_lugares_e_recusada_pelo_limiar_do_cosseno(monkeypatch):
    _, matriz = busca_vetorial.carregar_vetores()
    longe = -matriz.mean(axis=0)  # direção oposta à média da base: cosseno baixo com todos
    _com_embedding(monkeypatch, longe)
    guard, lugares = recuperar_com_guardrails("bar no DF", busca="vetorial")
    assert guard.busca == "vetorial" and not guard.permitido
    assert guard.motivo == "similaridade_baixa" and lugares == []
    assert guard.score_maximo < gr.LIMIAR_COSSENO


def test_sem_chave_a_busca_volta_para_a_lexica_e_diz_por_que(monkeypatch):
    monkeypatch.setattr(busca_vetorial, "segredo", lambda nome: None)
    guard, lugares = recuperar_com_guardrails("rodízio de caldos com brinquedoteca em Águas Claras", busca="vetorial")
    assert guard.busca == "lexica" and "OPENROUTER_API_KEY" in guard.busca_erro
    assert lugares and "score_lexico" not in lugares[0]


def test_api_fora_do_ar_tambem_volta_para_a_lexica(monkeypatch):
    _com_embedding(monkeypatch, [0.0] * 3072, status=503)
    guard, _ = recuperar_com_guardrails("rodízio de caldos em Águas Claras", busca="vetorial")
    assert guard.busca == "lexica" and "HTTP 503" in guard.busca_erro


def test_pergunta_fora_do_df_e_barrada_antes_do_embedding(monkeypatch):
    falso = _com_embedding(monkeypatch, VETORES[DONA_CLEIDE]["embedding_vector"])
    guard, lugares = recuperar_com_guardrails("bares em Copacabana", busca="vetorial")
    assert not guard.permitido and guard.motivo == "fora_do_df" and lugares == []
    assert falso.corpos == []  # nem chega a gastar o embedding


def test_busca_invalida():
    with pytest.raises(ValueError):
        recuperar_com_guardrails("bar", busca="semantica")


def test_rota_aceita_busca_e_raciocinio_e_recusa_valores_fora_da_lista(monkeypatch):
    monkeypatch.setattr(llm_pura, "segredo", lambda nome: None)  # sem LLM: os modos saem como indisponíveis
    _com_embedding(monkeypatch, VETORES[DONA_CLEIDE]["embedding_vector"])
    cliente = TestClient(app)
    r = cliente.post("/api/comparativo/executar", json={"id_golden": "golden_02", "busca": "vetorial",
                                                         "raciocinio": "high"})
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["configuracao"] == {"raciocinio": "high", "busca": "vetorial"}
    assert corpo["modo_b_rag"]["busca"] == "vetorial"
    assert corpo["modo_b_rag"]["fontes_utilizadas"][0]["id"] == DONA_CLEIDE
    for invalido in ({"id_golden": "golden_02", "busca": "semantica"}, {"id_golden": "golden_02", "raciocinio": "max"}):
        assert cliente.post("/api/comparativo/executar", json=invalido).status_code == 422


def test_base_vetorial_100_por_cento_vetores_3072_dimensoes():
    """Garante integridade vetorial 100% (issue #128), incluindo Boutique Cara Preta."""
    base_2fa = {
        d["id"]: d
        for d in json.loads((RAIZ / "data" / "banco_aprovado_2fa.json").read_text(encoding="utf-8"))
    }
    assert len(base_2fa) == 289
    assert len(VETORES) == 289
    assert set(base_2fa) == set(VETORES)
    assert "tiktok_7676106621365259538" in VETORES
    for item_id, registro in VETORES.items():
        vetor = registro.get("embedding_vector") or []
        assert registro.get("dimensoes_vetor") == 3072, item_id
        assert len(vetor) == 3072, item_id
        assert registro.get("modelo_embedding") == "models/gemini-embedding-001", item_id
        norma = float(np.linalg.norm(np.array(vetor, dtype=np.float32)))
        assert np.isfinite(norma) and norma > 0, item_id


def test_coletores_nao_desabilitam_verificacao_tls():
    """Garante que os coletores usam verificação TLS padrão e rótulo Gemini correto (issue #128)."""
    for caminho in (RAIZ / "src" / "rag" / "banco_vetorial.py", RAIZ / "src" / "rag" / "coletor_tiktok_2fa.py"):
        codigo = caminho.read_text(encoding="utf-8")
        assert "_create_unverified_context" not in codigo, caminho.name
        assert "nocheckcertificate" not in codigo, caminho.name
        assert "text-embedding-3-large" not in codigo, caminho.name


def test_coletores_nao_passam_chave_gemini_na_url():
    """Garante que a chave da API Gemini vai no header HTTP e nunca na query string da URL."""
    for caminho in (RAIZ / "src" / "rag" / "banco_vetorial.py", RAIZ / "src" / "rag" / "coletor_tiktok_2fa.py"):
        codigo = caminho.read_text(encoding="utf-8")
        assert "?key=" not in codigo, caminho.name


def test_gerar_embedding_gemini_usa_header_e_faz_retry_em_503(monkeypatch):
    """Envia x-goog-api-key no header, faz retry em 503, para em 401 e valida 3.072 dimensões."""
    chamadas = []
    vetor_valido = [0.01] * 3072

    class _RespUrllib:
        def __init__(self, payload):
            self._payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(self._payload).encode("utf-8")

    def fake_urlopen(req, timeout=10):
        chamadas.append((req.full_url, dict(req.header_items())))
        if len(chamadas) == 1:
            raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", {}, io.BytesIO(b""))
        return _RespUrllib({"embedding": {"values": vetor_valido}})

    monkeypatch.setattr(banco_vetorial.time, "sleep", lambda _: None)
    monkeypatch.setattr(banco_vetorial.urllib.request, "urlopen", fake_urlopen)

    res = banco_vetorial.gerar_embedding_gemini("teste", "chave-secreta", tentativas=3)
    assert res == vetor_valido
    assert len(chamadas) == 2
    assert "?key=" not in chamadas[0][0]
    headers_lower = {k.lower(): v for k, v in chamadas[0][1].items()}
    assert headers_lower.get("x-goog-api-key") == "chave-secreta"

    # 401 não deve repetir tentativas
    chamadas_401 = []

    def fake_401(req, timeout=10):
        chamadas_401.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b""))

    monkeypatch.setattr(banco_vetorial.urllib.request, "urlopen", fake_401)
    assert banco_vetorial.gerar_embedding_gemini("teste", "chave-invalida", tentativas=3) is None
    assert len(chamadas_401) == 1

    # Vetor com dimensão diferente de 3.072 é rejeitado
    monkeypatch.setattr(
        banco_vetorial.urllib.request,
        "urlopen",
        lambda req, timeout=10: _RespUrllib({"embedding": {"values": [0.1, 0.2]}}),
    )
    assert banco_vetorial.gerar_embedding_gemini("teste", "chave-ok", tentativas=2) is None

    # Vetor com bool, todo zerado ou NaN/inf é rejeitado
    for vetor_invalido in (
        [True] + [0.1] * 3071,
        [0.0] * 3072,
        [float("nan")] + [0.1] * 3071,
        [float("inf")] + [0.1] * 3071,
    ):
        monkeypatch.setattr(
            banco_vetorial.urllib.request,
            "urlopen",
            lambda req, timeout=10, vec=vetor_invalido: _RespUrllib({"embedding": {"values": vec}}),
        )
        assert banco_vetorial.gerar_embedding_gemini("teste", "chave-ok", tentativas=1) is None

    # IncompleteRead (http.client.HTTPException) entra no retry e recupera na tentativa seguinte
    chamadas_incomplete = []

    def fake_incomplete(req, timeout=10):
        chamadas_incomplete.append(req.full_url)
        if len(chamadas_incomplete) == 1:
            raise http.client.IncompleteRead(b"")
        return _RespUrllib({"embedding": {"values": vetor_valido}})

    monkeypatch.setattr(banco_vetorial.urllib.request, "urlopen", fake_incomplete)
    assert banco_vetorial.gerar_embedding_gemini("teste", "chave-ok", tentativas=2) == vetor_valido
    assert len(chamadas_incomplete) == 2


def test_similaridade_cosseno_trata_tamanhos_diferentes_e_vetor_nulo():
    """Evita zip silencioso em vetores incompatíveis e divisão por zero."""
    assert banco_vetorial.similaridade_cosseno([1.0, 0.0], [1.0]) == 0.0
    assert banco_vetorial.similaridade_cosseno([], []) == 0.0
    assert banco_vetorial.similaridade_cosseno([0.0, 0.0], [1.0, 1.0]) == 0.0
    assert banco_vetorial.similaridade_cosseno([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)


def test_load_env_remove_aspas_de_valores(monkeypatch, tmp_path):
    """load_env remove aspas simples/duplas de valores no .env."""
    env_file = tmp_path / ".env"
    env_file.write_text('GEMINI_API_KEY="chave-com-aspas"\nGROQ_API_KEY=\'groq-aspas\'\n', encoding="utf-8")
    monkeypatch.setattr(coletor_tiktok_2fa, "ENV_FILE", env_file)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    env = coletor_tiktok_2fa.load_env()
    assert env["GEMINI_API_KEY"] == "chave-com-aspas"
    assert env["GROQ_API_KEY"] == "groq-aspas"


def test_sincronizar_banco_vetorial_preserva_doc_existente_e_regenera_invalido(monkeypatch, tmp_path):
    """Reaproveita vetores válidos preservando o texto indexado e regenera inválidos ou alterados."""
    banco_arq = tmp_path / "banco_aprovado.json"
    vet_arq = tmp_path / "banco_vetorial.json"
    csv_limpo = tmp_path / "clean.csv"
    csv_vet = tmp_path / "vet.csv"

    item_a = {
        "id": "loc_a",
        "nome": "Local A",
        "tipo_de_role": "Café / Doceria",
        "regiao_administrativa": "Plano Piloto",
        "endereco": "CLS 102",
        "custo_medio_rs": 30.0,
        "faixa_de_preco": "Barato ($)",
    }
    item_b = {**item_a, "id": "loc_b", "nome": "Local B"}
    banco_arq.write_text(json.dumps([item_a, item_b]), encoding="utf-8")

    vec_a = [0.2] * 3072
    vet_arq.write_text(
        json.dumps([
            {**item_a, "documento_indexado": "doc_antigo_a", "embedding_vector": vec_a},
            {**item_b, "documento_indexado": "doc_b", "embedding_vector": [0.1, 0.2]},  # dimensão inválida
        ]),
        encoding="utf-8",
    )

    monkeypatch.setattr(banco_vetorial, "BANCO_APROVADO_FILE", banco_arq)
    monkeypatch.setattr(banco_vetorial, "VECTOR_DB_FILE", vet_arq)
    monkeypatch.setattr(banco_vetorial, "CSV_CLEAN_FILE", csv_limpo)
    monkeypatch.setattr(banco_vetorial, "CSV_VECTOR_FILE", csv_vet)
    monkeypatch.setattr(banco_vetorial, "load_env", lambda: {"GEMINI_API_KEY": "chave-teste"})

    chamados = []
    vec_novo = [0.5] * 3072

    def fake_embed(texto, gem_key):
        chamados.append(texto)
        return vec_novo

    monkeypatch.setattr(banco_vetorial, "gerar_embedding_gemini", fake_embed)

    # Modo padrão: preserva vec_a (com doc_antigo_a) e regenera loc_b (tinha apenas 2 dims)
    res1 = banco_vetorial.sincronizar_banco_vetorial()
    assert len(chamados) == 1
    assert res1[0]["documento_indexado"] == "doc_antigo_a"
    assert res1[0]["embedding_vector"] == vec_a
    assert res1[1]["dimensoes_vetor"] == 3072
    assert res1[1]["embedding_vector"] == vec_novo

    # Com regerar_se_alterado=True: loc_a cujo texto mudou também é regenerado
    chamados.clear()
    res2 = banco_vetorial.sincronizar_banco_vetorial(regerar_se_alterado=True)
    assert len(chamados) == 1
    assert res2[0]["embedding_vector"] == vec_novo
    assert "Local: Local A" in res2[0]["documento_indexado"]


def test_sincronizar_preserva_vetor_existente_quando_regeneracao_falha(monkeypatch, tmp_path, caplog):
    """Em falha na regeneração, preserva (vec_existente, doc_existente) e emite warning sem zerar vetor."""
    banco_arq = tmp_path / "banco_aprovado.json"
    vet_arq = tmp_path / "banco_vetorial.json"
    csv_limpo = tmp_path / "clean.csv"
    csv_vet = tmp_path / "vet.csv"

    item_a = {
        "id": "loc_a",
        "nome": "Local A Atualizado",
        "tipo_de_role": "Café / Doceria",
        "regiao_administrativa": "Plano Piloto",
        "endereco": "CLS 102",
        "custo_medio_rs": 30.0,
        "faixa_de_preco": "Barato ($)",
    }
    item_sem_vec = {**item_a, "id": "loc_novo", "nome": "Local Novo"}
    banco_arq.write_text(json.dumps([item_a, item_sem_vec]), encoding="utf-8")

    vec_a = [0.25] * 3072
    vet_arq.write_text(
        json.dumps([
            {**item_a, "documento_indexado": "doc_antigo_a", "embedding_vector": vec_a},
        ]),
        encoding="utf-8",
    )

    monkeypatch.setattr(banco_vetorial, "BANCO_APROVADO_FILE", banco_arq)
    monkeypatch.setattr(banco_vetorial, "VECTOR_DB_FILE", vet_arq)
    monkeypatch.setattr(banco_vetorial, "CSV_CLEAN_FILE", csv_limpo)
    monkeypatch.setattr(banco_vetorial, "CSV_VECTOR_FILE", csv_vet)
    monkeypatch.setattr(banco_vetorial, "load_env", lambda: {"GEMINI_API_KEY": "chave-teste"})
    monkeypatch.setattr(banco_vetorial, "gerar_embedding_gemini", lambda texto, gem_key: None)

    with caplog.at_level(logging.WARNING, logger=banco_vetorial.logger.name):
        res = banco_vetorial.sincronizar_banco_vetorial(regerar_se_alterado=True)

    assert res[0]["embedding_vector"] == vec_a
    assert res[0]["dimensoes_vetor"] == 3072
    assert res[0]["documento_indexado"] == "doc_antigo_a"
    assert res[1]["embedding_vector"] == []
    assert res[1]["dimensoes_vetor"] == 0
    assert any("loc_a" in rec.message and "preservando vetor existente" in rec.message for rec in caplog.records)


def test_base_2fa_integridade_geografica_e_ras_resolvidas():
    """Garante 289/289 registros com lat/lng válidos e RAs resolvidas sem ambiguidade."""
    base_2fa = json.loads((RAIZ / "data" / "banco_aprovado_2fa.json").read_text(encoding="utf-8"))
    por_id = {d["id"]: d for d in base_2fa}
    assert len(base_2fa) == 289
    for reg in base_2fa:
        ra = reg.get("regiao_administrativa")
        assert resolver_ra(ra), reg["id"]
        lat, lng = reg.get("lat"), reg.get("lng")
        assert isinstance(lat, (int, float)) and not isinstance(lat, bool) and math.isfinite(lat), reg["id"]
        assert isinstance(lng, (int, float)) and not isinstance(lng, bool) and math.isfinite(lng), reg["id"]

    assert por_id["tiktok_7670312298690481415"]["regiao_administrativa"] == "Sudoeste/Octogonal"
    assert por_id["tiktok_7660161333119192327"]["regiao_administrativa"] == "Sudoeste/Octogonal"
    tradicional = por_id["tiktok_7688862229533445383"]
    assert (tradicional["lat"], tradicional["lng"]) == (-15.619, -47.6515)
    assert "Centróide Oficial" in tradicional["fonte_validacao_fator2"]


def test_embedding_emite_generation_sem_conteudo_com_modelo_tokens_e_custo(monkeypatch):
    """Issue #215 item 5: o caminho de similaridades emite generation com modelo, latência,
    tokens/custo e sem a pergunta em input/output/metadata."""
    from contextlib import contextmanager
    from unittest.mock import patch

    class _Obs:
        def __init__(self, kwargs):
            self.init_kwargs = kwargs
            self.updates = []

        def update(self, **kwargs):
            self.updates.append(kwargs)

    class _ClienteFake:
        def __init__(self):
            self.observations = []

        @contextmanager
        def start_as_current_observation(self, **kwargs):
            obs = _Obs(kwargs)
            self.observations.append(obs)
            yield obs

    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    _com_embedding(monkeypatch, [0.1] * 3072)
    fake = _ClienteFake()
    pergunta = "rolê secreto fictício 215 com ZuleikaFicticia"
    with patch("langfuse.get_client", return_value=fake):
        vetor, meta = busca_vetorial.vetor_da_pergunta(pergunta)
    assert vetor is not None and meta["erro"] is None
    assert len(fake.observations) == 1
    obs = fake.observations[0]
    assert obs.init_kwargs["as_type"] == "generation"
    assert obs.init_kwargs["model"] == "google/gemini-embedding-001"
    assert obs.init_kwargs["input"] is None
    texto = json.dumps([obs.init_kwargs, obs.updates], ensure_ascii=False)
    assert "ZuleikaFicticia" not in texto and "segreto fictício" not in texto
    upd = obs.updates[0]
    assert upd["output"] is None
    assert upd["usage_details"] == {"input": 8, "total": 8}
    assert upd["cost_details"] == {"total": pytest.approx(1.2e-06)}
    assert upd["metadata"]["latencia_ms"] >= 0


def test_coletor_fecha_http_error_em_transcrever_audio(monkeypatch, tmp_path):
    """Garante que HTTPError capturado no coletor tem o handle fechado (evita ResourceWarning)."""
    audio = tmp_path / "amostra.mp3"
    audio.write_bytes(b"fake-mp3")
    erro_http = urllib.error.HTTPError(
        "https://api.groq.com/openai/v1/audio/transcriptions",
        503,
        "Service Unavailable",
        {},
        io.BytesIO(b"erro"),
    )

    def fake_urlopen(req, timeout=25):
        raise erro_http

    monkeypatch.setattr(coletor_tiktok_2fa.urllib.request, "urlopen", fake_urlopen)
    assert coletor_tiktok_2fa.transcrever_audio_whisper_groq(audio, "groq-key") == ""
    assert erro_http.fp.closed is True
