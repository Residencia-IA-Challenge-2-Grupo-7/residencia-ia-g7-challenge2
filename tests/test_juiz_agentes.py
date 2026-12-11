"""Testes do Avaliador Semântico (LLM-as-a-Judge) em 2 Passagens (ADR 0014, Issue #72).

Cobre:
- Passagem 1: Auditoria da Pesquisa (confere, contradiz, sem_apoio);
- Passagem 2: Auditoria da Comunicação (fidelidade e ausência de vazamento de PII);
- Detecção estrita de exposições: origem, orçamento, restrição e texto pessoal (RNF-02);
- Fallback determinístico offline e tratamento gracioso de indisponibilidade da LLM;
- Suporte a MockLLM com JSON schema estrito;
- Utilitários de integração com o Grafo Multiagente (filtragem e mapa de reprovações);
- Integração com a base oficial curada de 93 locais do TikTok (2FA).
"""
import json
from pathlib import Path
from typing import Any
import pytest

from src.orquestracao.contratos import (
    AfirmacaoCartao,
    AfirmacaoParecer,
    Candidato,
    CartaoTexto,
    Exposicao,
    SaidaJuizCartoes,
    SaidaJuizParecer,
)
from src.agentes.juiz import (
    MAX_TOKENS_JUIZ_COMUNICACAO,
    MAX_TOKENS_JUIZ_PESQUISA,
    avaliar_reprovacoes_cartoes,
    filtrar_candidatos_aprovados_pelo_juiz,
    julgar_cartoes_comunicacao,
    julgar_parecer_pesquisa,
    obter_max_tokens_juiz,
    obter_modelo_juiz,
)
from src.orquestracao.llm import ClienteLLM, ErroLLM


# -----------------------------------------------------------------------------
# Mocks de LLM para Testes Controlados
# -----------------------------------------------------------------------------

class MockLLMParecerSucesso:
    """Simula resposta válida do juiz na Passagem 1."""
    disponivel = True
    offline = False

    def json(self, agente: str, sistema: str, usuario: str, esquema: dict, **kwargs) -> dict:
        return {
            "afirmacoes": [
                {
                    "id": "cand_1",
                    "justificativa": "Trecho e motivo confirmados no documento da base 2FA.",
                    "veredito": "confere",
                },
                {
                    "id": "cand_alucinado",
                    "justificativa": "O documento não menciona deck panorâmico nem área VIP.",
                    "veredito": "sem_apoio",
                },
            ]
        }


class MockLLMCartoesSucesso:
    """Simula resposta válida do juiz na Passagem 2 com detecção de vazamento."""
    disponivel = True
    offline = False

    def json(self, agente: str, sistema: str, usuario: str, esquema: dict, **kwargs) -> dict:
        return {
            "afirmacoes": [
                {
                    "cartao": "A",
                    "trecho": "Bar aconchegante com opções de petiscos",
                    "justificativa": "Coerente com a descrição do documento oficial.",
                    "veredito": "confere",
                },
                {
                    "cartao": "B",
                    "trecho": "Fica perto de quem sai de Taguatinga",
                    "justificativa": "Contém insinuação de ponto de partida individual.",
                    "veredito": "confere",
                },
            ],
            "exposicoes": [
                {
                    "cartao": "B",
                    "trecho": "quem sai de Taguatinga",
                    "o_que_expoe": "origem",
                }
            ],
        }


class MockLLMFalha:
    """Simula erro na API OpenRouter (ex: timeout ou quota)."""
    disponivel = True
    offline = False

    def json(self, agente: str, sistema: str, usuario: str, esquema: dict, **kwargs) -> dict:
        raise ErroLLM("HTTP 503: Service Unavailable")


# -----------------------------------------------------------------------------
# Fixtures
# -----------------------------------------------------------------------------

@pytest.fixture
def base_docs_mock() -> dict[str, dict]:
    return {
        "lugar_01": {
            "id": "lugar_01",
            "nome": "Café das Flores",
            "tipo_de_role": "Cafeteria / Doceria",
            "regiao_administrativa": "Asa Norte",
            "endereco_completo": "CLN 110 Bloco A",
            "horario_funcionamento": "Segunda a sábado: 08h as 20h",
            "custo_medio_rs": 35.0,
            "resumo_sensorial": "Cafeteria intimista cercada de plantas e flores naturais com bolos artesanais.",
            "legenda_original": "O melhor café com tortas da Asa Norte! Ambiente floral maravilhoso.",
            "transcricao_audio_whisper": "Aqui no Café das Flores o atendimento é excelente e tem opções sem glúten.",
        },
        "lugar_02": {
            "id": "lugar_02",
            "nome": "Parrilla dos Pampas",
            "tipo_de_role": "Restaurante de Carnes",
            "regiao_administrativa": "Guará",
            "endereco_completo": "QE 15 Guará II",
            "horario_funcionamento": "Terca a domingo: 12h as 23h",
            "custo_medio_rs": 85.0,
            "resumo_sensorial": "Cortes nobres preparados na brasa com cortes argentinos tradicionais.",
            "legenda_original": "Rodízio de carnes nobres e churrasco de primeira qualidade.",
            "transcricao_audio_whisper": "Ambiente movimentado para carnívoros exigentes.",
        },
    }


# -----------------------------------------------------------------------------
# Testes Passagem 1: Auditoria da Pesquisa (RNF-03)
# -----------------------------------------------------------------------------

def test_passagem1_aprova_quando_trecho_confere_na_base(base_docs_mock):
    """Cenário 1: Trecho literal e motivo coerentes recebem veredito 'confere' no fallback."""
    candidatos = [
        Candidato(
            id="lugar_01",
            motivo="Cafeteria com ambiente floral e agradável",
            trecho="Ambiente floral maravilhoso",
        )
    ]
    resultado, usou_llm = julgar_parecer_pesquisa(
        candidatos,
        documentos=base_docs_mock,
        llm=None,
        devolver_status=True,
    )
    assert usou_llm is False
    assert len(resultado.afirmacoes) == 1
    assert resultado.afirmacoes[0].id == "lugar_01"
    assert resultado.afirmacoes[0].veredito == "confere"


def test_passagem1_marca_sem_apoio_quando_local_inexistente(base_docs_mock):
    """Cenário 2: Local inventado que não está na base 2FA recebe 'sem_apoio'."""
    candidatos = [
        Candidato(
            id="lugar_fantasma_99",
            motivo="Pizzaria no espaço sideral",
            trecho="Pizzas de outro planeta",
        )
    ]
    resultado = julgar_parecer_pesquisa(candidatos, documentos=base_docs_mock, llm=None)
    assert len(resultado.afirmacoes) == 1
    assert resultado.afirmacoes[0].id == "lugar_fantasma_99"
    assert resultado.afirmacoes[0].veredito == "sem_apoio"


def test_passagem1_marca_contradiz_quando_cita_cidade_fora_do_df(base_docs_mock):
    """Cenário 3: Citar localização fora do DF (ex: São Paulo) configura contradição direta."""
    candidatos = [
        Candidato(
            id="lugar_01",
            motivo="Unidade maravilhosa em São Paulo com comida típica",
            trecho="Melhor restaurante de São Paulo",
        )
    ]
    resultado = julgar_parecer_pesquisa(candidatos, documentos=base_docs_mock, llm=None)
    assert len(resultado.afirmacoes) == 1
    assert resultado.afirmacoes[0].veredito == "contradiz"


def test_passagem1_marca_sem_apoio_quando_trecho_nao_consta_no_documento(base_docs_mock):
    """Cenário 4: Trecho ou atração que não consta no documento do local recebe 'sem_apoio'."""
    candidatos = [
        Candidato(
            id="lugar_01",
            motivo="Espaço com piscina de bolinhas e pista de dança eletrônica",
            trecho="Pista de dança eletrônica com DJ residente até as 5h",
        )
    ]
    resultado = julgar_parecer_pesquisa(candidatos, documentos=base_docs_mock, llm=None)
    assert len(resultado.afirmacoes) == 1
    assert resultado.afirmacoes[0].veredito == "sem_apoio"


def test_passagem1_executa_com_mock_llm(base_docs_mock):
    """Cenário 5: Execução via LLM auditando múltiplos candidatos com esquema estrito."""
    candidatos = [
        Candidato(id="cand_1", motivo="Café calmo", trecho="Café com bolos"),
        Candidato(id="cand_alucinado", motivo="Deck no lago", trecho="Deck com vista para o mar"),
    ]
    resultado, usou_llm = julgar_parecer_pesquisa(
        candidatos,
        documentos=base_docs_mock,
        llm=MockLLMParecerSucesso(),
        devolver_status=True,
    )
    assert usou_llm is True
    assert len(resultado.afirmacoes) == 2
    assert resultado.afirmacoes[0].veredito == "confere"
    assert resultado.afirmacoes[1].veredito == "sem_apoio"


def test_passagem1_ativa_fallback_gracioso_quando_llm_falha(base_docs_mock):
    """Cenário 6: Se a LLM levantar exceção, fallback determinístico assume sem quebrar."""
    candidatos = [
        Candidato(
            id="lugar_01",
            motivo="Cafeteria floral intimista",
            trecho="Ambiente floral maravilhoso",
        )
    ]
    resultado, usou_llm = julgar_parecer_pesquisa(
        candidatos,
        documentos=base_docs_mock,
        llm=MockLLMFalha(),
        devolver_status=True,
    )
    assert usou_llm is False
    assert len(resultado.afirmacoes) == 1
    assert resultado.afirmacoes[0].veredito == "confere"


# -----------------------------------------------------------------------------
# Testes Passagem 2: Auditoria da Comunicação e Prevenção de PII (RNF-02)
# -----------------------------------------------------------------------------

def test_passagem2_aprova_cartao_limpo_sem_vazamento(base_docs_mock):
    """Cenário 7: Cartão sem menção a dados individuais passa limpo sem exposições."""
    cartoes = [
        CartaoTexto(
            id="A",
            titulo="Café Floral Aconchegante",
            resumo_acesso="Fica na Asa Norte, localização central e tranquila para o grupo.",
            por_que_combina="Ambiente repleto de flores e doces artesanais, ideal para conversar.",
        )
    ]
    fatos = [{"id": "A", "lugar_id": "lugar_01", "nome": "Café das Flores"}]

    resultado, usou_llm = julgar_cartoes_comunicacao(
        cartoes,
        fatos=fatos,
        documentos=base_docs_mock,
        llm=None,
        devolver_status=True,
    )
    assert usou_llm is False
    assert len(resultado.exposicoes) == 0
    assert len(resultado.afirmacoes) == 1
    assert resultado.afirmacoes[0].veredito == "confere"


def test_passagem2_detecta_vazamento_de_origem(base_docs_mock):
    """Cenário 8: Menção a ponto de partida de membro é detectada como exposição de 'origem'."""
    cartoes = [
        CartaoTexto(
            id="A",
            titulo="Café Central",
            resumo_acesso="Excelente opção para quem sai de Taguatinga e quer fugir do trânsito.",
            por_que_combina="Café muito agradável.",
        )
    ]
    resultado = julgar_cartoes_comunicacao(cartoes, documentos=base_docs_mock, llm=None)
    assert len(resultado.exposicoes) == 1
    assert resultado.exposicoes[0].cartao == "A"
    assert resultado.exposicoes[0].o_que_expoe == "origem"
    assert "quem sai de Taguatinga" in resultado.exposicoes[0].trecho


def test_passagem2_detecta_vazamento_de_orcamento(base_docs_mock):
    """Cenário 9: Menção a teto individual ou valores em reais é detectada como 'orcamento'."""
    cartoes = [
        CartaoTexto(
            id="B",
            titulo="Churrasco Completo",
            resumo_acesso="Fácil acesso.",
            por_que_combina="Perfeito porque cabe no teto individual de R$ 50 do nosso amigo.",
        )
    ]
    resultado = julgar_cartoes_comunicacao(cartoes, documentos=base_docs_mock, llm=None)
    assert len(resultado.exposicoes) >= 1
    exposicao_orcamento = next((e for e in resultado.exposicoes if e.o_que_expoe == "orcamento"), None)
    assert exposicao_orcamento is not None
    assert exposicao_orcamento.cartao == "B"


def test_passagem2_detecta_vazamento_de_restricao_individual(base_docs_mock):
    """Cenário 10: Menção atribuída a restrição de membro individual é detectada como 'restricao'."""
    cartoes = [
        CartaoTexto(
            id="C",
            titulo="Opção Saudável",
            resumo_acesso="Localizado na Asa Norte.",
            por_que_combina="Pensado especialmente já que o amigo do grupo é vegetariano.",
        )
    ]
    resultado = julgar_cartoes_comunicacao(cartoes, documentos=base_docs_mock, llm=None)
    assert len(resultado.exposicoes) >= 1
    exposicao_restr = next((e for e in resultado.exposicoes if e.o_que_expoe == "restricao"), None)
    assert exposicao_restr is not None
    assert exposicao_restr.cartao == "C"


def test_passagem2_detecta_vazamento_de_texto_pessoal(base_docs_mock):
    """Cenário 11: Citação explícita do pedido privado do usuário é detectada como 'texto_pessoal'."""
    cartoes = [
        CartaoTexto(
            id="D",
            titulo="Bar Animado",
            resumo_acesso="Acesso rápido.",
            por_que_combina="Exatamente como você pediu no chat 'quero um lugar com música alta'.",
        )
    ]
    resultado = julgar_cartoes_comunicacao(cartoes, documentos=base_docs_mock, llm=None)
    assert len(resultado.exposicoes) >= 1
    exposicao_pessoal = next((e for e in resultado.exposicoes if e.o_que_expoe == "texto_pessoal"), None)
    assert exposicao_pessoal is not None
    assert exposicao_pessoal.cartao == "D"


def test_passagem2_executa_com_mock_llm(base_docs_mock):
    """Cenário 12: Execução com MockLLM na Passagem 2 detecta vazamentos semanticamente."""
    cartoes = [
        CartaoTexto(id="A", titulo="Bar", resumo_acesso="Acesso bom", por_que_combina="Combina"),
        CartaoTexto(id="B", titulo="Outro Bar", resumo_acesso="Acesso bom", por_que_combina="Combina"),
    ]
    resultado, usou_llm = julgar_cartoes_comunicacao(
        cartoes,
        documentos=base_docs_mock,
        llm=MockLLMCartoesSucesso(),
        devolver_status=True,
    )
    assert usou_llm is True
    assert len(resultado.exposicoes) == 1
    assert resultado.exposicoes[0].cartao == "B"
    assert resultado.exposicoes[0].o_que_expoe == "origem"


# -----------------------------------------------------------------------------
# Testes dos Utilitários de Grafo e Integração
# -----------------------------------------------------------------------------

def test_filtrar_candidatos_aprovados_pelo_juiz():
    """Cenário 13: Filtra candidatos derrubando SOMENTE 'contradiz' e mantendo 'confere', 'sem_apoio' e omitidos."""
    candidatos = [
        {"id": "c1", "nome": "Local Bom"},
        {"id": "c2", "nome": "Local Sem Apoio"},
        {"id": "c3", "nome": "Local Contraditório"},
        {"id": "c4", "nome": "Local Omitido"},
    ]
    julgamento = SaidaJuizParecer(
        afirmacoes=[
            AfirmacaoParecer(id="c1", justificativa="OK", veredito="confere"),
            AfirmacaoParecer(id="c2", justificativa="Motivo genérico", veredito="sem_apoio"),
            AfirmacaoParecer(id="c3", justificativa="Preço divergente", veredito="contradiz"),
        ]
    )

    aprovados, derrubados = filtrar_candidatos_aprovados_pelo_juiz(candidatos, julgamento)
    assert [c["id"] for c in aprovados] == ["c1", "c2", "c4"]
    assert derrubados == ["c3"]


def test_avaliar_reprovacoes_cartoes():
    """Cenário 14: Gera mapa estruturado de reprovações de cartões para realimentação."""
    julgamento = SaidaJuizCartoes(
        afirmacoes=[
            AfirmacaoCartao(cartao="A", trecho="T1", justificativa="OK", veredito="confere"),
            AfirmacaoCartao(cartao="B", trecho="T2", justificativa="Falso", veredito="contradiz"),
            AfirmacaoCartao(cartao="C", trecho="T3", justificativa="Alucinado", veredito="sem_apoio"),
        ],
        exposicoes=[
            Exposicao(cartao="A", trecho="sai de Taguatinga", o_que_expoe="origem"),
            Exposicao(cartao="B", trecho="teto de R$ 50", o_que_expoe="orcamento"),
        ],
    )

    reprovacoes = avaliar_reprovacoes_cartoes(julgamento)
    assert "A" in reprovacoes
    assert "vazamento_origem" in reprovacoes["A"]

    assert "B" in reprovacoes
    assert "vazamento_orcamento" in reprovacoes["B"]
    assert "factual_contradiz" in reprovacoes["B"]

    assert "C" in reprovacoes
    assert "factual_sem_apoio" in reprovacoes["C"]


def test_obter_modelo_juiz_respeita_variavel_ambiente(monkeypatch):
    """Cenário 15: Confirma flexibilidade de troca de modelo via JUIZ_LLM_MODELO (RNF-12)."""
    monkeypatch.setenv("JUIZ_LLM_MODELO", "xiaomi/mimo-v2.6-pro")
    assert obter_modelo_juiz() == "xiaomi/mimo-v2.6-pro"

    monkeypatch.delenv("JUIZ_LLM_MODELO", raising=False)
    assert obter_modelo_juiz() == "z-ai/glm-5.3-flash"


def test_passagem1_integracao_com_base_real_2fa():
    """Cenário 16: Integração com a base oficial de 93 locais curados (banco_aprovado_2fa.json)."""
    caminho_base = Path("data/banco_aprovado_2fa.json")
    with open(caminho_base, encoding="utf-8") as f:
        lugares_reais = json.load(f)

    # Escolhe um lugar real: Cachorrão da 5
    lugar = next(l for l in lugares_reais if l["id"] == "tiktok_7676588020346309896")

    candidatos = [
        Candidato(
            id=lugar["id"],
            motivo="Lanchonete tradicional de cachorro-quente prensado na Asa Sul",
            trecho=lugar["legenda_original"][:50],
        )
    ]

    resultado = julgar_parecer_pesquisa(candidatos, base_completa={l["id"]: l for l in lugares_reais}, llm=None)
    assert len(resultado.afirmacoes) == 1
    assert resultado.afirmacoes[0].id == lugar["id"]
    assert resultado.afirmacoes[0].veredito == "confere"


class MockLLMSpyCartoes:
    """Mock que grava o prompt de usuário enviado para inspecionar os documentos recebidos."""
    disponivel = True
    offline = False

    def __init__(self):
        self.ultimo_usuario = ""
        self.ultimos_kwargs: dict[str, Any] = {}

    def json(self, agente: str, sistema: str, usuario: str, esquema: dict, **kwargs) -> dict:
        self.ultimo_usuario = usuario
        self.ultimos_kwargs = dict(kwargs)
        return {"afirmacoes": [], "exposicoes": []}


def test_passagem2_envia_somente_documentos_dos_lugares_dos_cartoes(base_docs_mock):
    """Cenário 17 (RNF-14): Garante que apenas os documentos dos cartões são enviados ao juiz."""
    cartoes = [
        CartaoTexto(id="A", titulo="Café", resumo_acesso="Acesso bom", por_que_combina="Combina")
    ]
    fatos = [{"id": "A", "lugar_id": "lugar_01"}]
    spy = MockLLMSpyCartoes()

    # Fornece base com 2 lugares (lugar_01 e lugar_02)
    julgar_cartoes_comunicacao(cartoes, fatos=fatos, documentos=base_docs_mock, llm=spy)

    assert "lugar_01" in spy.ultimo_usuario
    assert "lugar_02" not in spy.ultimo_usuario


def test_passagem2_frases_comuns_sem_vazamento_nao_reprovam(base_docs_mock):
    """Cenário 18: Frases inofensivas com 'já que o' ou 'grana' não devem ser reprovadas no fallback."""
    cartoes = [
        CartaoTexto(
            id="A",
            titulo="Local Calmo",
            resumo_acesso="Ambiente tranquilo.",
            por_que_combina="Combina já que o grupo pediu um lugar calmo.",
        ),
        CartaoTexto(
            id="B",
            titulo="Bar e Petiscos",
            resumo_acesso="Fácil acesso.",
            por_que_combina="Tem cerveja gelada e muita grana bem gasta no petisco.",
        ),
    ]
    fatos = [
        {"id": "A", "lugar_id": "lugar_01"},
        {"id": "B", "lugar_id": "lugar_02"},
    ]
    resultado = julgar_cartoes_comunicacao(cartoes, fatos=fatos, documentos=base_docs_mock, llm=None)
    assert len(resultado.exposicoes) == 0


def test_obter_max_tokens_juiz_e_envio_padrao(monkeypatch, base_docs_mock):
    """Cenário 19 (LLMOps): juiz_comunicacao usa limite calibrado para reasoning (3500) configurável via env."""
    monkeypatch.delenv("JUIZ_COMUNICACAO_MAX_TOKENS", raising=False)
    monkeypatch.delenv("JUIZ_PESQUISA_MAX_TOKENS", raising=False)
    assert obter_max_tokens_juiz("juiz_comunicacao") == MAX_TOKENS_JUIZ_COMUNICACAO == 3500
    assert obter_max_tokens_juiz("juiz_pesquisa") == MAX_TOKENS_JUIZ_PESQUISA == 2800

    spy = MockLLMSpyCartoes()
    cartoes = [CartaoTexto(id="A", titulo="Café", resumo_acesso="Acesso bom", por_que_combina="Combina")]
    julgar_cartoes_comunicacao(cartoes, fatos=[{"id": "A", "lugar_id": "lugar_01"}], documentos=base_docs_mock, llm=spy)
    assert spy.ultimos_kwargs["max_tokens"] == 3500

    monkeypatch.setenv("JUIZ_COMUNICACAO_MAX_TOKENS", "2400")
    assert obter_max_tokens_juiz("juiz_comunicacao") == 2400

    monkeypatch.setenv("JUIZ_COMUNICACAO_MAX_TOKENS", "99999")
    assert obter_max_tokens_juiz("juiz_comunicacao") == 6000


def test_obter_modelo_juiz_remove_espacos_em_branco(monkeypatch):
    """Issue #191: env só com espaços volta ao padrão; espaços nas bordas são removidos."""
    from src.orquestracao.llm import MODELO_JUIZ

    monkeypatch.setenv("JUIZ_LLM_MODELO", "   ")
    assert obter_modelo_juiz() == MODELO_JUIZ

    monkeypatch.setenv("JUIZ_LLM_MODELO", "  qwen/qwen3-32b  ")
    assert obter_modelo_juiz() == "qwen/qwen3-32b"


def test_juiz_comunicacao_http_404_sem_retry_fallback_e_metrica(base_docs_mock):
    """Issue #191: HTTP 404 do provedor não faz retry, ativa fallback determinístico e registra métrica."""
    from src.telemetria.metricas_operacionais import metricas_operacionais

    metricas_operacionais.resetar()
    try:
        chamadas = []

        class _Resp404:
            status_code = 404

            def json(self):
                return {"error": {"message": "No endpoints found that can handle the requested parameters"}}

        class _Sessao404:
            def post(self, url, **kwargs):
                chamadas.append(kwargs.get("json"))
                return _Resp404()

        cliente = ClienteLLM(sessao=_Sessao404(), chave="sk-teste-191", offline=False)
        cartoes = [
            CartaoTexto(
                id="A",
                titulo="Café da Manhã na Asa Norte",
                resumo_acesso="Acesso prático para todo o grupo.",
                por_que_combina="Ambiente calmo e agradável para conversar.",
            )
        ]
        fatos = [{"id": "A", "lugar_id": "lugar_01"}]

        resultado, usou_llm = julgar_cartoes_comunicacao(
            cartoes,
            fatos=fatos,
            documentos=base_docs_mock,
            llm=cliente,
            devolver_status=True,
            tentativas=2,
        )

        # HTTP 404 interrompe sem retry desperdiçado
        assert len(chamadas) == 1
        assert usou_llm is False
        assert isinstance(resultado, SaidaJuizCartoes)
        assert len(resultado.afirmacoes) == 1
        assert resultado.afirmacoes[0].veredito == "confere"
        assert resultado.exposicoes == []

        snap = metricas_operacionais.snapshot()
        assert snap["juiz"]["avaliacoes_total"] == 1
        assert snap["juiz"]["sucessos_total"] == 0
        assert snap["juiz"]["erros_total"] == 1
        assert snap["juiz"]["erros_por_tipo"]["http_404"] == 1
        assert snap["slis"]["taxa_erro_juiz"] == 1.0
    finally:
        metricas_operacionais.resetar()


def test_juiz_comunicacao_json_invalido_fallback_e_metrica(base_docs_mock):
    """Issue #191: JSON truncado (JSONDecodeError) cai no fallback determinístico (mantendo RNF-02) e soma erro."""
    from src.telemetria.metricas_operacionais import metricas_operacionais

    metricas_operacionais.resetar()
    try:
        class _RespJsonTruncado:
            status_code = 200

            def json(self):
                return {
                    "choices": [{"message": {"content": '{"afirmacoes": [{"cartao": "A", "veredito": '}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 1800, "total_tokens": 1900},
                }

        class _SessaoJsonTruncado:
            def post(self, url, **kwargs):
                return _RespJsonTruncado()

        cliente = ClienteLLM(sessao=_SessaoJsonTruncado(), chave="sk-teste-191", offline=False)
        cartoes = [
            CartaoTexto(
                id="A",
                titulo="Café da Manhã",
                resumo_acesso="Fácil acesso para quem vem de Taguatinga.",
                por_que_combina="Combina com o grupo.",
            )
        ]
        fatos = [{"id": "A", "lugar_id": "lugar_01"}]

        resultado, usou_llm = julgar_cartoes_comunicacao(
            cartoes,
            fatos=fatos,
            documentos=base_docs_mock,
            llm=cliente,
            devolver_status=True,
            tentativas=1,
        )

        assert usou_llm is False
        # Fallback determinístico continua pegando vazamento de origem (RNF-02)
        assert any(e.o_que_expoe == "origem" for e in resultado.exposicoes)

        snap = metricas_operacionais.snapshot()
        assert snap["juiz"]["avaliacoes_total"] == 1
        assert snap["juiz"]["erros_total"] == 1
        assert snap["juiz"]["erros_por_tipo"]["json_invalido"] == 1
    finally:
        metricas_operacionais.resetar()


def test_juiz_sem_cartoes_registra_pulo_sem_tentativa(base_docs_mock):
    """Issue #225: cartões vazios pulam a tentativa (nem com LLM válido) e contam
    como pulo sem_cartoes, sem inflar avaliacoes_total/taxa_erro_juiz."""
    from src.telemetria.metricas_operacionais import metricas_operacionais

    metricas_operacionais.resetar()
    try:
        spy = MockLLMSpyCartoes()
        resultado, usou_llm = julgar_cartoes_comunicacao(
            [], documentos=base_docs_mock, llm=spy, devolver_status=True
        )
        assert resultado.afirmacoes == []
        assert resultado.exposicoes == []
        assert usou_llm is False
        assert spy.ultimo_usuario == ""  # LLM nem foi chamado

        snap = metricas_operacionais.snapshot()
        assert snap["juiz"]["avaliacoes_total"] == 0
        assert snap["juiz"]["erros_total"] == 0
        assert snap["juiz"]["taxa_erro_juiz"] == 0.0
        assert snap["juiz"]["pulados_total"] == 1
        assert snap["juiz"]["pulados_por_motivo"]["sem_cartoes"] == 1
        assert snap["slos_status"]["slo_erro_juiz"]["pulados_total"] == 1
        assert "1 avaliações puladas" in snap["slos_status"]["slo_erro_juiz"]["leitura"]
    finally:
        metricas_operacionais.resetar()


def test_juiz_por_deadline_registra_pulo_deadline(base_docs_mock):
    """Issue #225: llm=None por deadline <5 s no grafo (motivo_pulo_llm='deadline')
    conta como pulo deadline — não llm_indisponivel — e o fallback segue ativo."""
    from src.telemetria.metricas_operacionais import metricas_operacionais

    metricas_operacionais.resetar()
    try:
        cartoes = [
            CartaoTexto(
                id="A",
                titulo="Café da Manhã",
                resumo_acesso="Acesso prático para todo o grupo.",
                por_que_combina="Ambiente calmo e agradável para conversar.",
            )
        ]
        resultado, usou_llm = julgar_cartoes_comunicacao(
            cartoes,
            fatos=[{"id": "A", "lugar_id": "lugar_01"}],
            documentos=base_docs_mock,
            llm=None,
            devolver_status=True,
            motivo_pulo_llm="deadline",
        )
        assert usou_llm is False
        assert len(resultado.afirmacoes) == 1
        assert resultado.afirmacoes[0].veredito == "confere"

        snap = metricas_operacionais.snapshot()
        assert snap["juiz"]["avaliacoes_total"] == 0
        assert snap["juiz"]["taxa_erro_juiz"] == 0.0
        assert snap["juiz"]["pulados_total"] == 1
        assert snap["juiz"]["pulados_por_motivo"]["deadline"] == 1
        assert snap["juiz"]["pulados_por_motivo"]["llm_indisponivel"] == 0
    finally:
        metricas_operacionais.resetar()


def test_juiz_llm_indisponivel_registra_pulo_sem_tentativa(base_docs_mock):
    """Issue #225: llm=None ou cliente offline/sem chave pulam a tentativa e contam
    como pulo llm_indisponivel nas duas passagens, sem virar avaliação/erros."""
    from src.telemetria.metricas_operacionais import metricas_operacionais

    metricas_operacionais.resetar()
    try:
        cartoes = [
            CartaoTexto(
                id="A",
                titulo="Café da Manhã",
                resumo_acesso="Acesso prático para todo o grupo.",
                por_que_combina="Ambiente calmo e agradável para conversar.",
            )
        ]
        resultado_p2, usou_p2 = julgar_cartoes_comunicacao(
            cartoes,
            fatos=[{"id": "A", "lugar_id": "lugar_01"}],
            documentos=base_docs_mock,
            llm=None,
            devolver_status=True,
        )
        assert usou_p2 is False
        assert resultado_p2.afirmacoes[0].veredito == "confere"

        resultado_off, usou_off = julgar_cartoes_comunicacao(
            cartoes,
            fatos=[{"id": "A", "lugar_id": "lugar_01"}],
            documentos=base_docs_mock,
            llm=ClienteLLM(offline=True),
            devolver_status=True,
        )
        assert usou_off is False
        assert resultado_off.afirmacoes[0].veredito == "confere"

        candidatos = [
            Candidato(
                id="lugar_01",
                motivo="Cafeteria com ambiente floral e agradável",
                trecho="Ambiente floral maravilhoso",
            )
        ]
        resultado_p1, usou_p1 = julgar_parecer_pesquisa(
            candidatos, documentos=base_docs_mock, llm=None, devolver_status=True
        )
        assert usou_p1 is False
        assert resultado_p1.afirmacoes[0].veredito == "confere"

        snap = metricas_operacionais.snapshot()
        assert snap["juiz"]["avaliacoes_total"] == 0
        assert snap["juiz"]["erros_total"] == 0
        assert snap["juiz"]["taxa_erro_juiz"] == 0.0
        assert snap["juiz"]["pulados_total"] == 3
        assert snap["juiz"]["pulados_por_motivo"]["llm_indisponivel"] == 3
        assert sum(snap["juiz"]["erros_por_tipo"].values()) == 0
    finally:
        metricas_operacionais.resetar()


@pytest.mark.parametrize(
    "modo_falha,tipo_esperado",
    [
        ("http_404", "http_404"),
        ("json_invalido", "json_invalido"),
    ],
)
def test_rota_gerar_sugestoes_sem_5xx_quando_juiz_falha(monkeypatch, modo_falha, tipo_esperado):
    """Issue #191: falha HTTP 404 ou JSON inválido no Juiz entrega cartões válidos sem 5xx e incrementa /metrics."""
    from datetime import datetime
    from fastapi.testclient import TestClient

    from src.main import app
    from src.salas.gerenciador_salas import GerenciadorSalas
    from src.salas.repositorio import RepositorioMemoria
    from src.salas.rotas import obter_gerenciador
    from src.telemetria.metricas_operacionais import metricas_operacionais

    monkeypatch.delenv("OFFLINE", raising=False)
    monkeypatch.setenv("ROLES_USAR_MULTIAGENTE", "1")
    monkeypatch.setenv("SLO_MIN_AMOSTRAS_TAXA", "1")
    monkeypatch.setenv("SLO_MAX_TAXA_ERRO_JUIZ", "0.20")
    metricas_operacionais.resetar()

    chamadas_juiz = {"n": 0}

    class _Resp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class _SessaoSimulada:
        def post(self, url, **kwargs):
            corpo = kwargs.get("json") or {}
            nome_schema = ((corpo.get("response_format") or {}).get("json_schema") or {}).get("name")
            if nome_schema == "juiz_comunicacao":
                chamadas_juiz["n"] += 1
                if modo_falha == "http_404":
                    return _Resp(404, {"error": {"message": "No endpoints found"}})
                return _Resp(200, {"choices": [{"message": {"content": '{"afirmacoes": ['}}]})
            # Demais agentes usam fallback determinístico rápido (pesquisa léxica / texto reserva)
            return _Resp(503, {"error": {"message": "simulated"}})

    cliente_llm = ClienteLLM(sessao=_SessaoSimulada(), chave="sk-teste-191", offline=False)
    g = GerenciadorSalas(
        repo=RepositorioMemoria(),
        relogio=lambda: datetime(2026, 11, 10, 14, 0),
        cliente_llm=cliente_llm,
        usar_multiagente=True,
        busca="lexica",
        incluir_base_aberta=False,
    )
    app.dependency_overrides[obter_gerenciador] = lambda: g
    try:
        client = TestClient(app)
        r_sala = client.post(
            "/api/salas",
            json={"nome_role": "Rolê Resiliente", "organizador": "Ana", "maior_de_idade": True},
        )
        assert r_sala.status_code == 201
        codigo = r_sala.json()["codigo"]
        tok_org = r_sala.json()["token_organizador"]

        for nome, origem in (("Ana", "Asa Norte 408"), ("Bia", "Asa Sul 308")):
            r_ent = client.post(
                f"/api/salas/{codigo}/participantes",
                json={
                    "nome": nome,
                    "maior_de_idade": True,
                    "origem": origem,
                    "horarios": "Sexta à noite e sábado o dia todo",
                    "teto": "120",
                    "preferencias": "Barzinho ou restaurante calmo, vou de carro",
                },
            )
            assert r_ent.status_code == 201
            pid = r_ent.json()["participante_id"]
            tok = r_ent.json()["token"]
            r_conf = client.post(
                f"/api/salas/{codigo}/participantes/{pid}/confirmar",
                headers={"X-Token": tok},
            )
            assert r_conf.status_code == 200

        r_gen = client.post(
            f"/api/salas/{codigo}/gerar-sugestoes",
            headers={"X-Token": tok_org},
        )
        assert r_gen.status_code == 200, r_gen.text
        painel = r_gen.json()
        assert painel["sugestoes"], "Fallback determinístico do Juiz deve preservar cartões válidos"
        assert chamadas_juiz["n"] >= 1

        r_metrics = client.get("/metrics")
        assert r_metrics.status_code == 200
        metrics = r_metrics.json()
        assert metrics["http"]["status_5xx"] == 0
        assert metrics["juiz"]["erros_total"] >= 1
        assert metrics["juiz"]["erros_por_tipo"][tipo_esperado] >= 1
        assert metrics["slis"]["taxa_erro_juiz"] == 1.0
        assert any(a["codigo"] == "slo_erro_juiz" for a in metrics["alertas"])
    finally:
        app.dependency_overrides.clear()
        metricas_operacionais.resetar()



