"""Diagnóstico agregado do funil de vetos (issue #189): coerência dos números, gabarito dos cenários e RNF-02."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from eval import diagnosticar_funil as diag
from src.orquestracao.cenarios import carregar_cenario, carregar_cenarios, para_entrada_do_grafo
from src.orquestracao.grafo import cofre_dos_dados
from src.salas import integracoes as integ

LUGARES = list(integ.carregar_lugares())


@pytest.fixture(scope="module")
def saida():
    """Roda uma vez para o módulo: cada execução passa a base inteira pela Logística e pela Validação."""
    salas = [diag.diagnosticar(rotulo, montar) for rotulo, montar in diag._cofres_dos_cenarios(LUGARES)]
    return {s.rotulo: s for s in salas}


def test_um_diagnostico_por_cenario(saida):
    assert set(saida) == {f"cenario:{c['id']}" for c in carregar_cenarios()}


def test_numeros_coerentes_entre_si(saida):
    for s in saida.values():
        vetados = s.lugares_avaliados - s.aprovados
        assert 0 <= s.aprovados <= s.lugares_avaliados
        assert sum(s.vetado_so_por.values()) <= vetados
        assert all(s.vetado_so_por[m] <= s.vetos_por_motivo[m] for m in diag.MOTIVOS)
        assert s.resgataveis_com_todos <= s.resgataveis_outra_janela <= vetados
        assert s.cartoes_possiveis <= s.cartoes_possiveis_qualquer_janela <= 4


def test_bate_com_o_gabarito_dos_cenarios(saida):
    """O padrão tem só 1 viável (sem veto de deslocamento, ADR 0030); o controle tem espaço para 3 cartões."""
    assert carregar_cenario("cenario_padrao_4_amigos")["resultados_esperados"]["veredito"] == "com_lugar_viavel"
    padrao = saida["cenario:cenario_padrao_4_amigos"]
    assert padrao.aprovados == 1 and padrao.cartoes_possiveis == 1 and padrao.cartoes_grafo_offline == 1
    assert "deslocamento" not in padrao.vetos_por_motivo
    assert saida["cenario:cenario_controle_viavel"].cartoes_possiveis >= 3


def test_deterministico():
    cenario = para_entrada_do_grafo(carregar_cenario("cenario_controle_viavel"))
    montar = lambda: cofre_dos_dados(cenario, lugares=LUGARES)  # noqa: E731
    assert diag.diagnosticar("X", montar) == diag.diagnosticar("X", montar)


def test_saida_sem_dado_individual(saida):
    """RNF-02: só contagens. Nenhum nome, origem, marcador de membro ou id de lugar."""
    texto = json.dumps([vars(s) for s in saida.values()], ensure_ascii=False)
    proibidos = {"m1", "m2", "m3", "m4"} | {l["id"] for l in LUGARES}
    for c in carregar_cenarios():
        proibidos |= {a["nome_ficticio"] for a in c["amigos"]} | {a["campos_tela2"]["origem"] for a in c["amigos"]}
        membros = cofre_dos_dados(para_entrada_do_grafo(c), lugares=LUGARES).membros
        proibidos |= {m.perfil.ra for m in membros.values() if m.perfil.ra}
    vazados = sorted(p for p in proibidos if f'"{p}"' in texto or f" {p} " in texto)
    assert vazados == []


@pytest.mark.parametrize("par", ["ABC123=ABC123", "r1=ABC123", "R1=", "UM-ROTULO-MUITO-LONGO-DEMAIS=ABC"])
def test_rotulo_invalido_e_recusado(par):
    with pytest.raises(SystemExit):
        list(diag._cofres_das_salas([par], LUGARES))


def test_sala_inexistente_nao_ecoa_o_codigo():
    with pytest.raises(SystemExit) as erro:
        list(diag._cofres_das_salas(["R9=CODIGO-SECRETO"], LUGARES))
    assert "CODIGO-SECRETO" not in str(erro.value)


def test_agora_da_sala_em_horario_de_brasilia():
    """Sala criada às 01:30 UTC de domingo ainda é sábado 22:30 em Brasília: o dia das janelas não pode mudar."""
    utc = SimpleNamespace(criado_em=datetime(2026, 12, 6, 1, 30, tzinfo=timezone.utc))
    assert diag._agora_da_sala(utc) == datetime(2026, 12, 5, 22, 30)
    sem_fuso = SimpleNamespace(criado_em=datetime(2026, 12, 5, 22, 30))
    assert diag._agora_da_sala(sem_fuso) == datetime(2026, 12, 5, 22, 30)


def test_main_grava_json_e_desliga_o_langfuse(tmp_path, monkeypatch, capsys):
    """O diagnóstico não pode criar trace nem score: contaminaria as métricas que ele mesmo mede."""
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    arquivo = tmp_path / "funil" / "antes.json"
    assert diag.main(["--saida", str(arquivo)]) == 0
    assert diag.os.environ["LANGFUSE_TRACING_ENABLED"] == "false"
    gravado = json.loads(arquivo.read_text(encoding="utf-8"))
    assert gravado["resumo"]["salas"] == len(carregar_cenarios())
    assert json.loads(capsys.readouterr().out) == gravado


def test_sala_do_banco_e_lida_sem_aplicar_schema_nem_gravar(tmp_path, monkeypatch, capsys):
    """Contra produção, o diagnóstico só pode ler: nem o schema.sql (CREATE/ALTER) nem a sala são gravados."""
    from src.db.supabase_client import RepositorioSupabase, SupabaseClient
    from src.orquestracao.llm import ClienteLLM
    from src.salas.gerenciador_salas import GerenciadorSalas
    from src.salas.repositorio import trocar_repositorio

    c = carregar_cenario("cenario_controle_viavel")
    cliente = SupabaseClient(use_memory_fallback=False, db_path=tmp_path / "salas.db")
    cliente.garantir_schema()
    ger = GerenciadorSalas(RepositorioSupabase(cliente=cliente), cliente_llm=ClienteLLM(chave="", offline=True),
                           relogio=lambda: datetime.fromisoformat(c["agora_referencia"]), usar_multiagente=True)
    sala, _ = ger.criar_sala("Teste", c["amigos"][0]["nome_ficticio"], maior_de_idade=True)
    for a in c["amigos"]:
        t = a["campos_tela2"]
        p, tp = ger.entrar(sala.codigo, a["nome_ficticio"], origem=t["origem"], horarios=t["horarios"],
                           teto=t["teto"], preferencias=t["preferencias"], maior_de_idade=True)
        ger.confirmar(sala.codigo, p.id, tp)

    leitor = RepositorioSupabase(cliente=SupabaseClient(use_memory_fallback=False, db_path=tmp_path / "salas.db"))
    aplicar_schema = leitor.cliente.garantir_schema

    def espia():   # o garantir_schema real só sai cedo, sem tocar no banco, com _schema_inicializado ligado
        assert leitor.cliente._schema_inicializado, "aplicaria o schema.sql (CREATE/ALTER) no banco"
        aplicar_schema()

    monkeypatch.setattr(leitor.cliente, "garantir_schema", espia)
    monkeypatch.setattr(leitor, "salvar", lambda *_: pytest.fail("gravou a sala"))
    trocar_repositorio(leitor)
    try:
        assert diag.main(["--sala", f"R1={sala.codigo}"]) == 0
    finally:
        trocar_repositorio(None)
    saida = capsys.readouterr().out
    assert sala.codigo not in saida
    assert json.loads(saida)["salas"][0]["rotulo"] == "R1"
