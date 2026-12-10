"""Testes unitários e de integração para o Agente 4 (Comunicação e Formatação de Cartões).

Issues #69, #71 e #130 (consolidação da implementação única usada pelo grafo LangGraph):
- RF-06: Cartões de recomendação explicados e estruturados;
- RNF-02: Sigilo absoluto de PII, orçamentos individuais e origens;
- RNF-03: Ancoragem na base curada 2FA de Brasília;
- RNF-04: Cálculos matemáticos, financeiros e logísticos fora do LLM;
- RNF-16: Responsabilidade e segurança em locais com bebidas alcoólicas.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.agentes.comunicacao import (
    CartaoSugestaoValidado,
    LIMITE_MAXIMO_CARTOES,
    escrever,
    montar_fatos,
    texto_conforme_regras,
    texto_reserva,
)
from src.orquestracao.llm import ClienteLLM, ErroLLM, prompt, versao_prompt


class MockLLMSucesso(ClienteLLM):
    """Mock de LLM que retorna JSON estrito em conformidade com as regras."""

    def __init__(self, cartoes_resposta: list[dict] | None = None):
        super().__init__(chave="sk-mock-valido")
        self.chamadas_recebidas: list[str] = []
        self._cartoes = cartoes_resposta or [
            {
                "id": "A",
                "titulo": "Café acolhedor no Guará",
                "resumo_acesso": "Fica no meio do caminho para o grupo sem ninguém atravessar a cidade.",
                "por_que_combina": "Ambiente tranquilo e perfeito para conversar com todo mundo junto.",
            }
        ]

    def json(self, agente: str, prompt_sistema: str, prompt_usuario: str, esquema: dict, **kwargs) -> dict:
        self.chamadas_recebidas.append(prompt_usuario)
        return {"cartoes": self._cartoes}


class MockLLMFalha(ClienteLLM):
    """Mock de LLM que dispara ErroLLM."""

    def __init__(self):
        super().__init__(chave="sk-mock-valido")

    def json(self, agente: str, prompt_sistema: str, prompt_usuario: str, esquema: dict, **kwargs) -> dict:
        raise ErroLLM("Falha na API da LLM simulada")


def _ranking_e_docs(n: int = 2):
    ranking = [
        {
            "id": f"loc_{i}",
            "nome": f"Lugar {i}",
            "ra_do_lugar": "Guará" if i == 1 else "Planaltina",
            "pior_trajeto_min": 30 if i == 1 else 70,
            "diferenca_min": 10 if i == 1 else 50,
            "horario_situacao": "aberto" if i == 1 else "provavel",
            "quantos_podem": "4 de 4" if i == 1 else "3 de 4",
        }
        for i in range(1, n + 1)
    ]
    candidatos = [
        {"id": f"loc_{i}", "motivo": f"Combina com a turma no lugar {i}.", "trecho": f"ambiente {i}"}
        for i in range(1, n + 1)
    ]
    documentos = {
        f"loc_{i}": {
            "id": f"loc_{i}",
            "tipo": "Café / Gastronomia" if i == 1 else "Bar / Cervejaria",
            "vibes": ["calmo"] if i == 1 else ["animado"],
            "descricao": f"Descrição do lugar {i}",
        }
        for i in range(1, n + 1)
    }
    return ranking, candidatos, documentos


# -----------------------------------------------------------------------------
# montar_fatos: sinais determinísticos, limite de 4 cartões e ausência de PII
# -----------------------------------------------------------------------------
def test_montar_fatos_calcula_sinais_logisticos_e_limita_4_cartoes():
    ranking, candidatos, documentos = _ranking_e_docs(6)
    aprovados = [f"loc_{i}" for i in range(1, 7)]

    fatos = montar_fatos(aprovados, ranking, candidatos, documentos, teto_aplicado=True)

    assert len(fatos) == LIMITE_MAXIMO_CARTOES
    assert [f["id"] for f in fatos] == ["A", "B", "C", "D"]
    assert fatos[0]["sinais"] == {
        "chegada_equilibrada": True,
        "cabe_no_orcamento_do_grupo": True,
        "todos_podem_na_janela": True,
    }
    assert fatos[1]["sinais"] == {
        "chegada_equilibrada": False,
        "cabe_no_orcamento_do_grupo": True,
        "todos_podem_na_janela": False,
    }


# -----------------------------------------------------------------------------
# Validação de texto em código (texto_conforme_regras)
# -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "texto_invalido",
    [
        "Fica a apenas 15 min de distância.",  # números e 'min'
        "Custa cerca de R$ 50 por pessoa.",    # 'R$' e número
        "Custa R$ cinquenta por pessoa.",      # 'R$' sem dígitos
        "Aceita R$ na porta.",                 # 'R$' isolado
        "Gasto de vinte reais.",               # 'reais'
        "Apenas 3 km da estação.",             # número e 'km'
        "Perfeito pra quem sai de Ceilândia.", # origem individual
        "Ótimo para quem vem de Taguatinga.",  # origem individual
        "Saindo de Águas Claras é rápido.",    # origem individual
        "",                                    # vazio
        "   ",                                 # espaços
    ],
)
def test_texto_conforme_regras_rejeita_violacoes(texto_invalido: str):
    assert texto_conforme_regras(texto_invalido) is False


@pytest.mark.parametrize(
    "texto_valido",
    [
        "Fica no meio do caminho para o grupo, sem ninguém atravessar o DF.",
        "Ambiente descontraído e aconchegante, ideal para bater papo.",
        "Vale combinar a volta com carona ou transporte sem dirigir.",
        "Um cantinho acolhedor com música ambiente suave.",
    ],
)
def test_texto_conforme_regras_aceita_textos_limpos(texto_valido: str):
    assert texto_conforme_regras(texto_valido) is True


# -----------------------------------------------------------------------------
# texto_reserva: equilíbrio, modo seguro e lembrete RNF-16 para bares
# -----------------------------------------------------------------------------
def test_texto_reserva_respeita_sinais_e_modo_seguro():
    ranking, candidatos, documentos = _ranking_e_docs(2)
    fatos = montar_fatos(["loc_1", "loc_2"], ranking, candidatos, documentos, teto_aplicado=True)

    c_perto = texto_reserva(fatos[0], seguro=True)
    assert "Fica no meio do caminho" in c_perto["resumo_acesso"]
    assert "Cabe no orçamento do grupo." in c_perto["por_que_combina"]
    assert texto_conforme_regras(c_perto["resumo_acesso"])
    assert texto_conforme_regras(c_perto["por_que_combina"])

    c_longe = texto_reserva(fatos[1], seguro=True)
    assert "Confira no seu painel" in c_longe["resumo_acesso"]
    assert "Confirme o horário antes de ir." in c_longe["por_que_combina"]
    assert "transporte sem dirigir" in c_longe["por_que_combina"]  # RNF-16 para Bar / Cervejaria
    assert texto_conforme_regras(c_longe["resumo_acesso"])
    assert texto_conforme_regras(c_longe["por_que_combina"])


def test_texto_reserva_seguro_false_pontua_motivo_e_evita_falso_positivo_de_bar():
    fato_publico = {
        "id": "A",
        "nome": "Parque da Cidade",
        "tipo": "Espaço público / Ar livre",
        "motivo_da_pesquisa": "Ótimo espaço ao ar livre para caminhar",
        "horario_situacao": "aberto",
        "sinais": {"chegada_equilibrada": True, "cabe_no_orcamento_do_grupo": True, "todos_podem_na_janela": True},
    }
    cartao = texto_reserva(fato_publico, seguro=False)
    assert "caminhar. Cabe no orçamento do grupo." in cartao["por_que_combina"]
    assert "transporte sem dirigir" not in cartao["por_que_combina"]


# -----------------------------------------------------------------------------
# escrever: uso de LLM, reescrita parcial, fallback e lista vazia
# -----------------------------------------------------------------------------
def test_escrever_com_llm_e_sem_llm():
    ranking, candidatos, documentos = _ranking_e_docs(1)
    fatos = montar_fatos(["loc_1"], ranking, candidatos, documentos, teto_aplicado=True)

    # Lista vazia
    assert escrever([], {}, MockLLMSucesso()) == {"cartoes": [], "usou_llm": False}

    # LLM responde com sucesso e não recebe lugar_id no payload
    mock = MockLLMSucesso()
    res_ok = escrever(fatos, {"tipos": ["Café"]}, mock)
    assert res_ok["usou_llm"] is True
    assert res_ok["cartoes"][0]["id"] == "A"
    assert "lugar_id" not in mock.chamadas_recebidas[0]

    # LLM falha -> cai na reserva determinística
    res_falha = escrever(fatos, {"tipos": ["Café"]}, MockLLMFalha())
    assert res_falha["usou_llm"] is False
    assert len(res_falha["cartoes"]) == 1

    # Cliente None -> reserva determinística
    res_none = escrever(fatos, {"tipos": ["Café"]}, None)
    assert res_none["usou_llm"] is False
    assert len(res_none["cartoes"]) == 1


def test_escrever_reescrita_envia_apenas_cartoes_reprovados():
    ranking, candidatos, documentos = _ranking_e_docs(2)
    fatos = montar_fatos(["loc_1", "loc_2"], ranking, candidatos, documentos, teto_aplicado=True)

    mock = MockLLMSucesso(
        cartoes_resposta=[
            {
                "id": "B",
                "titulo": "Bar animado",
                "resumo_acesso": "Vale combinar o transporte com a turma.",
                "por_que_combina": "Ótimo ambiente para reunir o grupo.",
            }
        ]
    )
    res = escrever(fatos, {"tipos": ["Bar"]}, mock, correcoes={"B": ["removeu número"]})
    assert res["usou_llm"] is True
    assert [c["id"] for c in res["cartoes"]] == ["B"]
    assert '"id": "B"' in mock.chamadas_recebidas[0]
    assert '"id": "A"' not in mock.chamadas_recebidas[0]


def test_escrever_nao_chama_llm_quando_correcoes_nao_casam_e_cai_em_reserva_se_incompleto():
    ranking, candidatos, documentos = _ranking_e_docs(2)
    fatos = montar_fatos(["loc_1", "loc_2"], ranking, candidatos, documentos, teto_aplicado=True)

    # Correções sem interseção -> lista vazia, zero chamadas ao LLM
    mock_sem_uso = MockLLMSucesso()
    res_vazio = escrever(fatos, {"tipos": ["Café"]}, mock_sem_uso, correcoes={"Z": ["não existe"]})
    assert res_vazio == {"cartoes": [], "usou_llm": False}
    assert mock_sem_uso.chamadas_recebidas == []

    # LLM devolve só 1 de 2 cartões -> fallback determinístico
    mock_incompleto = MockLLMSucesso(
        cartoes_resposta=[
            {"id": "A", "titulo": "Só A", "resumo_acesso": "Fácil acesso.", "por_que_combina": "Combina."}
        ]
    )
    res_incompleto = escrever(fatos, {"tipos": ["Café"]}, mock_incompleto)
    assert res_incompleto["usou_llm"] is False
    assert [c["id"] for c in res_incompleto["cartoes"]] == ["A", "B"]


# -----------------------------------------------------------------------------
# Prompt do Anfitrião e Versionamento
# -----------------------------------------------------------------------------
def test_prompt_anfitriao_carrega_versao_oficial():
    assert versao_prompt("comunicacao") == "2026-11-17.2"
    prompt_txt = prompt("comunicacao")
    assert "Você é o anfitrião" in prompt_txt
    assert "chegada_equilibrada" in prompt_txt
    assert "cabe_no_orcamento_do_grupo" in prompt_txt
    assert "RNF-16" in prompt_txt
    assert "Não escreva números nem algarismos" in prompt_txt
    assert "Nunca mencione de onde alguém sai" in prompt_txt


# -----------------------------------------------------------------------------
# Validação estrita por Pydantic (extra='forbid')
# -----------------------------------------------------------------------------
def test_cartao_sugestao_validado_rejeita_campos_extras():
    """Garante que campos privados de membros ou chaves inventadas sejam banidos (RNF-02)."""
    dados_validos = {
        "id": "A",
        "posicao": 1,
        "lugar_id": "lugar_1",
        "nome": "Bar do Parque",
        "tipo": "Bar",
        "regiao_administrativa": "Águas Claras",
        "endereco": "Rua 10, Águas Claras - DF",
        "inicio": None,
        "fim": None,
        "horario": "Sábado a partir das 18h",
        "horario_situacao": "aberto",
        "quantos_podem": "4 de 4",
        "consumo_estimado_rs": "50.00",
        "faixa_gasto_rs": {"min": "50.00", "max": "70.00"},
        "tempo_medio_chegada_min": 30,
        "tempo_maximo_chegada_min": 40,
        "nota_justica": 82.5,
        "pontuacao": 0.85,
        "explicacao": "Ambiente descontraído.",
        "tiktok_url": None,
        "fonte": "TikTok @exemplo",
        "vibes": ["Animado"],
        "titulo": "Noite animada em Águas Claras",
        "resumo_acesso": "Fica no meio do caminho para todos.",
        "por_que_combina": "Espaço ideal para grupos grandes.",
    }

    cartao = CartaoSugestaoValidado.model_validate(dados_validos)
    assert cartao.id == "A"
    assert cartao.pontuacao == 0.85

    with pytest.raises(ValidationError):
        CartaoSugestaoValidado.model_validate({**dados_validos, "orcamento_privado": "100.00"})

    with pytest.raises(ValidationError):
        CartaoSugestaoValidado.model_validate({**dados_validos, "origem_membro_1": "Ceilândia"})


# ----------------------------------------------------------------------------- telemetria (#188)

def test_escrever_registra_so_fatos_publicos_na_telemetria():
    """A entrada do span llm:comunicacao leva os fatos públicos dos lugares.

    Antes, o prompt inteiro (chaves sistema/usuario) era mascarado no
    Langfuse e o avaliador fidelidade_rag pontuava no escuro (~0,49);
    o pedido do grupo (com trechos livres) continua fora da telemetria.
    """
    class _CapturaKwargs(MockLLMSucesso):
        def __init__(self):
            super().__init__(cartoes_resposta=[
                {"id": "A", "titulo": "Café no Guará", "resumo_acesso": "Perto para o grupo.",
                 "por_que_combina": "Ambiente tranquilo para conversar."},
                {"id": "B", "titulo": "Bar animado", "resumo_acesso": "Perto para o grupo.",
                 "por_que_combina": "Ambiente animado para a turma."},
            ])
            self.kwargs_recebidos = {}

        def json(self, agente, prompt_sistema, prompt_usuario, esquema, **kwargs):
            self.kwargs_recebidos = kwargs
            return super().json(agente, prompt_sistema, prompt_usuario, esquema, **kwargs)

    ranking, candidatos, documentos = _ranking_e_docs(2)
    aprovados = [f"loc_{i}" for i in range(1, 3)]
    fatos = montar_fatos(aprovados, ranking, candidatos, documentos, teto_aplicado=True)
    mock = _CapturaKwargs()
    res = escrever(fatos, {"tipos": ["Café"], "trechos_pedido": ["TRECHO-LIVRE-NAO-REGISTRAR"]}, mock)
    assert res["usou_llm"] is True

    entrada = mock.kwargs_recebidos.get("entrada_telemetria") or {}
    assert "fatos_publicos" in entrada
    assert [f["nome"] for f in entrada["fatos_publicos"]] == ["Lugar 1", "Lugar 2"]
    assert "TRECHO-LIVRE-NAO-REGISTRAR" not in str(entrada)
    # Whitelist da revisão (#188): nem motivo_da_pesquisa (texto livre de
    # LLM) nem sinais vão para a telemetria — só evidência da base.
    for fato in entrada["fatos_publicos"]:
        assert "motivo_da_pesquisa" not in fato
        assert "sinais" not in fato
        assert "trechos_do_documento" in fato
