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

MOTIVOS = ("horario", "encerrado", "restricao", "deslocamento", "orcamento")


def test_com_cartoes_suficientes_nao_explica():
    assert explicar_poucas_opcoes({"deslocamento": 9}, cartoes=3, pessoas=4) is None


def test_cita_os_dois_motivos_que_mais_pesaram_com_a_acao_de_cada():
    texto = explicar_poucas_opcoes({"deslocamento": 16, "restricao": 12, "orcamento": 3}, cartoes=0, pessoas=4)
    assert texto.startswith("Não encontramos nenhum lugar")
    assert "a distância até os lugares e o que o grupo pediu" in texto
    assert ALAVANCAS["deslocamento"][1] in texto and ALAVANCAS["restricao"][1] in texto
    assert ALAVANCAS["orcamento"][0] not in texto


def test_encerrado_soma_com_horario_e_singular_no_texto():
    texto = explicar_poucas_opcoes({"encerrado": 2, "horario": 1, "orcamento": 2}, cartoes=1, pessoas=3)
    assert texto.startswith("Só encontramos 1 opção ")
    assert "os horários em comum e o orçamento" in texto


def test_com_duas_pessoas_nao_diz_o_que_pesou():
    """Com 2 pessoas, "a distância pesou" contaria a quem mora perto que a outra mora longe."""
    texto = explicar_poucas_opcoes({"deslocamento": 20}, cartoes=0, pessoas=2)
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


def _sala_do_cenario(cenario_id: str, so_dois: bool = False) -> dict:
    c = carregar_cenario(cenario_id)
    ger = GerenciadorSalas(repo=RepositorioMemoria(), relogio=lambda: datetime.fromisoformat(c["agora_referencia"]),
                           cliente_llm=ClienteLLM(chave="", offline=True), usar_multiagente=True)
    amigos = c["amigos"][:2] if so_dois else c["amigos"]
    sala, token = ger.criar_sala("Teste", amigos[0]["nome_ficticio"], maior_de_idade=True)
    for a in amigos:
        t = a["campos_tela2"]
        p, tp = ger.entrar(sala.codigo, a["nome_ficticio"], origem=t["origem"], horarios=t["horarios"],
                           teto=t["teto"], preferencias=t["preferencias"], maior_de_idade=True)
        ger.confirmar(sala.codigo, p.id, tp)
    return c, ger.gerar_sugestoes(sala.codigo, token)


def test_sala_sem_lugar_viavel_explica_a_distancia_sem_expor_ninguem():
    c, painel = _sala_do_cenario("cenario_padrao_4_amigos")
    explicacoes = [a for a in painel["avisos"] if a.startswith("Não encontramos nenhum lugar")]
    assert len(explicacoes) == 1
    assert ALAVANCAS["deslocamento"][0] in explicacoes[0]          # o deslocamento veta todos os avaliados
    for amigo in c["amigos"]:
        t = amigo["campos_tela2"]
        for privado in (amigo["nome_ficticio"], t["origem"], t["teto"]):
            assert canon(privado) not in canon(" ".join(painel["avisos"]))


def test_sala_de_duas_pessoas_recebe_so_as_alavancas():
    _, painel = _sala_do_cenario("cenario_padrao_4_amigos", so_dois=True)
    pouca = [a for a in painel["avisos"] if a.startswith(("Não encontramos", "Só encontramos"))]
    assert pouca and all(a.endswith(SEM_MOTIVO) for a in pouca)


def test_sala_com_cartoes_suficientes_nao_recebe_explicacao():
    _, painel = _sala_do_cenario("cenario_controle_viavel")
    assert len(painel["sugestoes"]) >= explicacao.MINIMO_CARTOES
    assert not any(a.startswith(("Não encontramos", "Só encontramos")) for a in painel["avisos"])
