"""Explicação agregada quando faltam cartões (issue #189): acionável, e sem dizer nada de ninguém (RNF-02)."""
from datetime import datetime
from itertools import combinations

import pytest

from src.agentes.validacao import _RE_FRASES_DINHEIRO, _RE_FRASES_ORIGEM, _RE_FRASES_RESTRICAO_PRIVADA
from src.interpretador.lugares import _indice
from src.interpretador.numeros import canon
from src.orquestracao.cenarios import carregar_cenario
from src.orquestracao.llm import ClienteLLM
from src.salas import explicacao
from src.salas.explicacao import ALAVANCAS, SEM_MOTIVO, explicar_poucas_opcoes
from src.salas.gerenciador_salas import GerenciadorSalas
from src.salas.repositorio import RepositorioMemoria

MOTIVOS = ("horario", "encerrado", "restricao", "orcamento")


def test_com_cartoes_suficientes_nao_explica():
    assert explicar_poucas_opcoes({"orcamento": 9}, cartoes=3, pessoas=4) is None


def test_cita_os_dois_motivos_que_mais_pesaram_com_a_acao_de_cada():
    texto = explicar_poucas_opcoes({"horario": 16, "restricao": 12, "orcamento": 3}, cartoes=0, pessoas=4)
    assert texto.startswith("Não encontramos nenhum lugar")
    assert "os horários em comum e o que o grupo pediu" in texto
    assert ALAVANCAS["horario"][1] in texto and ALAVANCAS["restricao"][1] in texto
    assert ALAVANCAS["orcamento"][0] not in texto


def test_encerrado_soma_com_horario_e_singular_no_texto():
    texto = explicar_poucas_opcoes({"encerrado": 2, "horario": 1, "orcamento": 2}, cartoes=1, pessoas=3)
    assert texto.startswith("Só encontramos 1 opção ")
    assert "os horários em comum e o orçamento" in texto


def test_com_duas_pessoas_nao_diz_o_que_pesou():
    """Com 2 pessoas, citar o motivo contaria à outra o que só uma não podia/fazia."""
    texto = explicar_poucas_opcoes({"orcamento": 20}, cartoes=0, pessoas=2)
    assert texto.endswith(SEM_MOTIVO) and "O que mais pesou" not in texto


def test_motivo_de_um_lugar_so_nao_e_citado():
    texto = explicar_poucas_opcoes({"orcamento": 1}, cartoes=2, pessoas=5)
    assert texto.endswith(SEM_MOTIVO)


@pytest.mark.parametrize("pessoas", [2, 3, 6])
@pytest.mark.parametrize("cartoes", [0, 1, 2])
def test_nenhuma_combinacao_usa_frase_que_a_varredura_reprova(pessoas, cartoes):
    """As mesmas frases que reprovam um cartão (origem, dinheiro, restrição de alguém), em todas as combinações."""
    for k in (1, 2):
        for motivos in combinations(MOTIVOS, k):
            t = canon(explicar_poucas_opcoes({m: 5 for m in motivos}, cartoes=cartoes, pessoas=pessoas))
            assert not _RE_FRASES_ORIGEM.search(t), t
            assert not _RE_FRASES_DINHEIRO.search(t), t
            assert not _RE_FRASES_RESTRICAO_PRIVADA.search(t), t
            assert not any(f" {forma} " in f" {t} " for forma, _ in _indice() if len(forma) > 4), t


def _sala_do_cenario(cenario_id: str, so_dois: bool = False, teto_um: bool = False) -> dict:
    c = carregar_cenario(cenario_id)
    ger = GerenciadorSalas(repo=RepositorioMemoria(), relogio=lambda: datetime.fromisoformat(c["agora_referencia"]),
                           cliente_llm=ClienteLLM(chave="", offline=True), usar_multiagente=True)
    amigos = c["amigos"][:2] if so_dois else c["amigos"]
    sala, token = ger.criar_sala("Teste", amigos[0]["nome_ficticio"], maior_de_idade=True)
    for a in amigos:
        t = a["campos_tela2"]
        p, tp = ger.entrar(sala.codigo, a["nome_ficticio"], origem=t["origem"], horarios=t["horarios"],
                           teto="1" if teto_um else t["teto"], preferencias=t["preferencias"], maior_de_idade=True)
        ger.confirmar(sala.codigo, p.id, tp)
    return c, ger.gerar_sugestoes(sala.codigo, token)


def _textos(painel: dict) -> list[str]:
    return [*painel["avisos"], *([painel["motivo_sem_sugestoes"]] if painel.get("motivo_sem_sugestoes") else [])]


def test_sala_padrao_deixa_de_ficar_vazia_e_ganha_uma_opcao_com_explicacao_curta():
    """ADR 0030: o padrão sai de 0 para 1 cartão (o lugar que só caía por deslocamento) e, com menos de 3,
    recebe a explicação curta nos avisos, sem expor ninguém."""
    c, painel = _sala_do_cenario("cenario_padrao_4_amigos")
    assert len(painel["sugestoes"]) == 1
    assert painel["sugestoes"][0]["tempo_maximo_chegada_min"] > 75
    assert any(a.startswith("Só encontramos 1 opção") for a in painel["avisos"])
    assert not painel.get("motivo_sem_sugestoes")
    for amigo in c["amigos"]:
        t = amigo["campos_tela2"]
        for privado in (amigo["nome_ficticio"], t["origem"], t["teto"]):
            assert canon(privado) not in canon(" ".join(_textos(painel)))


def test_sala_sem_lugar_viavel_explica_por_motivo_vivo_sem_expor_ninguem():
    """Com teto de R$ 1 para todo mundo, grafo e fallback não acham nada por orçamento/restrição (motivos vivos,
    ADR 0030): a sala fica sem cartão e o motivo_sem_sugestoes traz a explicação, sem repetir nos avisos."""
    c, painel = _sala_do_cenario("cenario_padrao_4_amigos", teto_um=True)
    assert painel["sugestoes"] == []
    assert painel["motivo_sem_sugestoes"].startswith("Não encontramos nenhum lugar")
    assert ALAVANCAS["orcamento"][0] in painel["motivo_sem_sugestoes"]
    assert not any(a.startswith("Não encontramos") for a in painel["avisos"])
    for amigo in c["amigos"]:
        t = amigo["campos_tela2"]
        for privado in (amigo["nome_ficticio"], t["origem"]):
            assert canon(privado) not in canon(" ".join(_textos(painel)))


def test_sala_de_duas_pessoas_recebe_so_as_alavancas():
    _, painel = _sala_do_cenario("cenario_padrao_4_amigos", so_dois=True)
    pouca = [a for a in _textos(painel) if a.startswith(("Não encontramos", "Só encontramos"))]
    assert pouca and all(a.endswith(SEM_MOTIVO) for a in pouca)


def test_sala_com_cartoes_suficientes_nao_recebe_explicacao():
    _, painel = _sala_do_cenario("cenario_controle_viavel")
    assert len(painel["sugestoes"]) >= explicacao.MINIMO_CARTOES
    assert not any(a.startswith(("Não encontramos", "Só encontramos")) for a in painel["avisos"])


# ------------------------------------------------------------------ sem veto de deslocamento no fallback (ADR 0030)

def test_motor_de_regras_fallback_e_igual_ao_solo_sem_veto_de_distancia():
    """Fallback é a mesma chamada de `gerar` do motor solo: sem parâmetro de veto, mesmos cartões e descartes,
    inclusive trajetos acima de 75 min (a distância só ordena)."""
    import inspect

    from src.orquestracao.grafo import cofre_dos_dados
    from src.orquestracao.cenarios import para_entrada_do_grafo
    from src.salas import integracoes as integ
    from src.salas import sugestoes as motor
    from src.logistica.transporte_df import TEMPO_ACEITAVEL_MIN

    assert "vetar_deslocamento" not in inspect.signature(motor.gerar).parameters
    c = carregar_cenario("cenario_padrao_4_amigos")
    cofre = cofre_dos_dados(para_entrada_do_grafo(c), lugares=list(integ.carregar_lugares()))
    perfis = {m.id: m.perfil for m in cofre.membros.values()}
    sozinho = motor.gerar(perfis, cofre.janelas, list(cofre.lugares.values()), cofre.agora)
    assert any(s.tempo_max_min and s.tempo_max_min > TEMPO_ACEITAVEL_MIN for s in sozinho.sugestoes)
    fallback = motor.gerar(perfis, cofre.janelas, list(cofre.lugares.values()), cofre.agora)
    assert [s.nome for s in fallback.sugestoes] == [s.nome for s in sozinho.sugestoes]
    assert dict(fallback.descartes) == dict(sozinho.descartes)
    assert fallback.descartes.get("deslocamento", 0) == 0


def test_grafo_entrega_lugar_longo_que_so_caia_pelo_veto_de_deslocamento():
    """Grupo com alguém vegetariano: sem o veto (ADR 0030), o grafo entrega o lugar que passa horário, orçamento
    e restrição mesmo com trajeto acima de 75 min — não precisa mais cair no fallback por causa do tempo."""
    import tests.test_salas_backend as tb

    ger = GerenciadorSalas(repo=RepositorioMemoria(), relogio=lambda: tb.TER,
                           cliente_llm=ClienteLLM(chave="", offline=True), usar_multiagente=True)
    sala, token = ger.criar_sala("Teste", tb.PARTICIPANTES[0]["nome"], maior_de_idade=True)
    for p in tb.PARTICIPANTES:
        pid, tp = ger.entrar(sala.codigo, p["nome"], origem=p["origem"], horarios=p["horarios"], teto=p["teto"],
                             preferencias=p["preferencias"], maior_de_idade=True)
        ger.confirmar(sala.codigo, pid.id, tp)
    painel = ger.gerar_sugestoes(sala.codigo, token)
    assert painel["motor"] == "multiagente_langgraph" and len(painel["sugestoes"]) == 1
    assert any(s["tempo_maximo_chegada_min"] and s["tempo_maximo_chegada_min"] > 75
               for s in painel["sugestoes"])
    assert any(a.startswith(("Não encontramos", "Só encontramos")) for a in painel["avisos"])
