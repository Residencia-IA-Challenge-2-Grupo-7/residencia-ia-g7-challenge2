"""Triagem antes da Pesquisa (issue #189): a Validação descarta da busca só os lugares que ela vetaria com certeza.

A propriedade central é a **segurança**: nenhum lugar tirado da busca passaria em todos os vetos. Ela é conferida
lugar a lugar, na base inteira, contra a Validação completa (com o deslocamento calculado pela Logística)."""
from decimal import Decimal

import pytest

from src.agentes import logistica, pesquisa, validacao
from src.orquestracao.cenarios import carregar_cenario, carregar_cenarios, para_entrada_do_grafo
from src.orquestracao.grafo import cofre_dos_dados, executar
from src.orquestracao.llm import ClienteLLM
from src.salas import integracoes as integ

LUGARES = list(integ.carregar_lugares())
MOTIVOS = ("horario", "encerrado", "restricao", "deslocamento", "orcamento")


def _cofre(cenario_id: str):
    cofre = cofre_dos_dados(para_entrada_do_grafo(carregar_cenario(cenario_id)), lugares=LUGARES)
    cofre.perfis_efetivos = {m.id: m.perfil for m in cofre.membros.values()}
    return cofre


def _motivos_completos(cofre) -> dict[str, set[str]]:
    """{id: motivos} pela Validação completa, com o deslocamento de cada um calculado pela Logística."""
    analises: dict = {}
    ranking = logistica.executar_agente_logistica([{"id": i} for i in cofre.lugares], cofre.perfis_efetivos,
                                                  lugares=cofre.lugares, janelas=cofre.janelas, agora=cofre.agora,
                                                  analises=analises)
    motivos = {}
    for r in ranking:
        rel = validacao.validar_candidatos_regras([{"id": r["id"]}], analises_completas=analises, cofre=cofre)
        motivos[r["id"]] = {m for m in MOTIVOS if rel.contagem.get(m)}
    return motivos


@pytest.fixture(scope="module", params=[c["id"] for c in carregar_cenarios()])
def caso(request):
    cofre = _cofre(request.param)
    return cofre, validacao.triagem_sem_deslocamento(cofre), _motivos_completos(cofre)


def test_nunca_tira_lugar_que_passaria(caso):
    _, triagem, completos = caso
    assert triagem, "os cenários têm lugares fechados ou caros demais"
    for lid, motivo in triagem.items():
        assert completos[lid], f"{lid} foi tirado da busca, mas passa em todos os vetos"
        assert motivo in completos[lid]


def test_pega_todo_veto_de_horario_evento_e_restricao(caso):
    """Esses vetos não dependem do deslocamento: a triagem tem de pegar todos."""
    _, triagem, completos = caso
    esperados = {lid for lid, ms in completos.items() if ms & {"horario", "encerrado", "restricao"}}
    assert esperados <= set(triagem)


def test_orcamento_so_pelo_consumo_e_no_limite_nao_tira():
    """Consumo igual ao teto ainda pode passar (domingo, ônibus grátis); 1 centavo acima, nunca."""
    cofre = _cofre("cenario_controle_viavel")
    triagem = validacao.triagem_sem_deslocamento(cofre)
    lid = next(i for i, l in cofre.lugares.items() if i not in triagem)
    jc, _, _ = logistica.janela_avaliada(cofre.lugares[lid], cofre.janelas, cofre.agora)
    menor_teto = min(cofre.perfis_efetivos[m].teto for m in jc.presentes if cofre.perfis_efetivos[m].teto)
    cofre.lugares = {lid: {**cofre.lugares[lid], "custo_medio_rs": float(menor_teto)}}
    assert validacao.triagem_sem_deslocamento(cofre) == {}
    cofre.lugares = {lid: {**cofre.lugares[lid], "custo_medio_rs": float(menor_teto + Decimal("0.01"))}}
    assert validacao.triagem_sem_deslocamento(cofre) == {lid: "orcamento"}


def test_quem_nao_informou_teto_nao_restringe():
    cofre = _cofre("cenario_controle_viavel")
    for p in cofre.perfis_efetivos.values():
        p.teto = None
    assert "orcamento" not in set(validacao.triagem_sem_deslocamento(cofre).values())


def test_sem_janela_nao_tira_nada():
    cofre = _cofre("cenario_controle_viavel")
    cofre.janelas = []
    assert validacao.triagem_sem_deslocamento(cofre) == {}


def test_pesquisa_so_recebe_a_base_viavel(monkeypatch):
    """No grafo, os lugares da triagem nem chegam à busca; o LLM não recebe teto nenhum (RNF-02)."""
    cofre = _cofre("cenario_controle_viavel")
    triagem = validacao.triagem_sem_deslocamento(cofre)
    recebidos: list[set[str]] = []
    original = pesquisa.pesquisar

    def espia(grupo, pedido, lugares, *a, **k):
        recebidos.append({l["id"] for l in lugares})
        assert not any("teto" in chave for chave in grupo)
        return original(grupo, pedido, lugares, *a, **k)

    monkeypatch.setattr(pesquisa, "pesquisar", espia)
    final = executar(_cofre("cenario_controle_viavel"), ClienteLLM(offline=True), busca="lexica")
    assert recebidos and all(not (ids & triagem.keys()) for ids in recebidos)
    assert all(ids == set(cofre.lugares) - triagem.keys() for ids in recebidos)
    texto = next(m["texto"] for m in final["mensagens"] if m["de"] == "Pesquisa")
    assert f"{len(triagem)} lugares da base ficaram fora da busca" in texto
