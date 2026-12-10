"""Testes da consolidação da validação com usuários (issue #137, métricas M1 a M5).

Cada teste monta uma pasta sintética com 2 rodadas de 3 pessoas e confere as contas
contra valores calculados à mão.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pytest

from eval import consolidar_validacao as cv

RODADAS = [
    {"rodada": "R1", "data": "2026-12-10", "versao": "abc1234", "experimento_ab": "desligado",
     "n_participantes": "3", "role_real": "sim", "cold_start": "nao", "t_ultimo_confirmar": "05:00",
     "t_toque_gerar": "05:30", "t_cartoes": "06:10", "t_orquestrado": "09:00", "trace_id": "t1"},
    {"rodada": "R2", "data": "2026-12-11", "versao": "abc1234", "experimento_ab": "desligado",
     "n_participantes": "3", "role_real": "nao", "cold_start": "sim", "t_ultimo_confirmar": "04:00",
     "t_toque_gerar": "04:20", "t_cartoes": "05:30", "t_orquestrado": "08:00", "trace_id": "t2"},
]


def _pessoa(rodada, pessoa, papel="convidado", voz="nao", gasto="certa", tempo="certa", ajudas="0"):
    return {"rodada": rodada, "pessoa": pessoa, "papel": papel, "usou_voz": voz, "compreensao_gasto": gasto,
            "compreensao_tempo": tempo, "ajudas": ajudas, "viu_dado_alheio": "nao"}


PARTICIPANTES = [
    _pessoa("R1", "P1", "organizador", voz="sim"),
    _pessoa("R1", "P2"),
    _pessoa("R1", "P3", voz="sim", tempo="errada"),
    _pessoa("R2", "P1", "organizador", voz="sim"),
    _pessoa("R2", "P2", ajudas="1"),
    _pessoa("R2", "P3"),
]
VOZ = [
    {"rodada": "R1", "pessoa": "P1", "uso": "1", "resultado": "certo"},
    {"rodada": "R1", "pessoa": "P3", "uso": "1", "resultado": "perguntou"},
    {"rodada": "R1", "pessoa": "P3", "uso": "2", "resultado": "corrigido"},
    {"rodada": "R2", "pessoa": "P1", "uso": "1", "resultado": "certo"},
]
AJUDAS = [{"rodada": "R2", "pessoa": "P2", "momento": "02:10", "tela": "meus_dados",
           "duvida": "não achou onde confirmar"}]
LANGFUSE = [
    {"rodada": "R1", "trace_id": "t1", "coletado_em": "x", "duracao_s": "38.2", "chamadas_llm": "4",
     "erros_llm": "0", "custo_usd": "0.0028", "cartoes_gerados": "3", "motor_inferido": "multiagente_langgraph",
     "privacidade_rnf02": "1", "clareza_tom_cartoes": "0.8", "traces_na_sessao": "1"},
    {"rodada": "R2", "trace_id": "t2", "coletado_em": "x", "duracao_s": "66", "chamadas_llm": "4",
     "erros_llm": "1", "custo_usd": "0.003", "cartoes_gerados": "3", "motor_inferido": "multiagente_langgraph",
     "privacidade_rnf02": "", "clareza_tom_cartoes": "", "traces_na_sessao": "2"},
]


def _resposta(rodada: str, **mudancas: Any) -> dict[str, str]:
    base = {"1.1": rodada, "1.2": "Não", "1.3": "Não, preferi digitar",
            "2.1a": "Concordo", "2.1b": "Concordo", "2.1c": "Concordo", "2.1d": "Discordo", "2.1e": "Concordo",
            "3.1a": "Concordo totalmente", "3.1b": "Discordo totalmente", "3.1c": "Discordo totalmente",
            "4.1a": "Concordo", "4.1b": "Concordo", "4.1c": "Discordo", "4.1d": "Concordo", "4.1e": "Discordo",
            "5.1a": "", "5.1b": "", "5.1c": "",
            "6.1": "De 1 a 3 horas", "6.2": "", "6.3": ""}
    base.update(mudancas)
    return base


QUESTIONARIO = [
    _resposta("R1", **{"1.3": "Sim", "5.1a": "Concordo", "5.1b": "Concordo totalmente", "5.1c": "Discordo"}),
    _resposta("R1", **{"2.1a": "Discordo", "6.2": "Achar o botão\nde confirmar"}),
    _resposta("R1", **{"3.1a": "Concordo", "3.1b": "Concordo"}),  # suspeita: seguro e exposto ao mesmo tempo
    _resposta("R2", **{"1.2": "Sim", "4.1a": "Discordo"}),
    _resposta("R2", **{"4.1b": "Não se aplica"}),
    _resposta("R2", **{"6.1": "Não lembro"}),
]


def _gravar(caminho: Path, linhas: list[dict[str, str]], colunas=None, *, separador=",", encoding="utf-8"):
    colunas = colunas or list(linhas[0].keys())
    with caminho.open("w", encoding=encoding, newline="") as f:
        escritor = csv.DictWriter(f, fieldnames=colunas, delimiter=separador)
        escritor.writeheader()
        escritor.writerows(linhas)


def _pasta(tmp_path: Path, **trocas: list[dict[str, str]]) -> Path:
    dados = {"rodadas": RODADAS, "participantes": PARTICIPANTES, "voz": VOZ, "ajudas": AJUDAS,
             "langfuse": LANGFUSE, "questionario": QUESTIONARIO}
    dados.update(trocas)
    for nome, linhas in dados.items():
        if linhas is None:
            continue
        colunas = list(cv.COLUNAS_FICHA.get(nome, ())) or None
        _gravar(tmp_path / f"{nome}.csv", [dict(l) for l in linhas], colunas)
    return tmp_path


# ----------------------------------------------------------------------------- caminho feliz

def test_metricas_batem_com_a_conta_a_mao(tmp_path):
    r = cv.consolidar(_pasta(tmp_path))

    m1 = r["M1_tempo"]["por_rodada"]
    assert m1["R1"] == {"total_s": 540, "coleta_s": 300, "espera_s": 30, "geracao_s": 40, "votacao_s": 170,
                        "geracao_trace_s": 38.2, "meta_geracao_atingida": True, "role_real": True,
                        "cold_start": False}
    assert m1["R2"]["geracao_s"] == 70 and m1["R2"]["meta_geracao_atingida"] is False
    assert r["M1_tempo"]["mediana_total_s"] == 510
    assert r["M1_tempo"]["meta_geracao_atingida_em_todas"] is False

    m2 = r["M2_voz"]
    assert (m2["usos"], m2["sucesso"], m2["proporcao_sucesso"]) == (4, 3, 0.75)
    assert m2["meta_sucesso_atingida"] is False and m2["meta_erro_silencioso_atingida"] is True

    c = r["M3_compreensao"]
    assert (c["certas"], c["respostas"], c["meta_atingida"]) == (11, 12, True)

    assert r["ajudas"] == {"total": 1, "por_tela": {"meus_dados": 1}, "pessoas_ajudadas": 1}
    assert r["M5_langfuse"]["custo_total_usd"] == 0.0058


def test_questionario_inverte_itens_e_calcula_os_blocos(tmp_path):
    q = cv.consolidar(_pasta(tmp_path))["M3_M4_questionario"]
    blocos = q["blocos"]

    # 6 pessoas × 5 itens; 2.1d "Discordo" (R) vira 4; só um 2.1a "Discordo" fica abaixo de 4.
    assert blocos["M3_clareza"]["todos"] == {"concordam": 29, "respostas": 30, "proporcao": 0.9667}
    # 18 notas; na resposta suspeita, 3.1b "Concordo" (R) vira 2.
    assert blocos["M4_privacidade"]["todos"]["concordam"] == 17
    assert blocos["M4_privacidade"]["sem_suspeitas"]["proporcao"] == 1.0
    # "Não se aplica" sai da conta: 11 notas, 1 "Discordo".
    assert blocos["M4_satisfacao"]["todos"] == {"concordam": 10, "respostas": 11, "proporcao": 0.9091}
    assert blocos["M4_satisfacao"]["sem_quem_ja_usou"]["proporcao"] == 1.0
    assert blocos["M4_satisfacao"]["meta_atingida"] is True
    assert blocos["voz_percebida"]["todos"]["respostas"] == 3

    assert q["suspeitas"] == 1 and q["ja_usaram"] == 1
    assert q["microfone"] == {"sim": 1, "digitou": 5}
    assert q["ultimo_role_por_mensagens"]["de 1 a 3 horas"] == 5
    assert q["abertas_respondidas"] == {"6.2": 1, "6.3": 0}
    assert q["itens"]["2.1d"]["distribuicao"]["2"] == 6  # a distribuição guarda a nota bruta


def test_sigilo_fica_pendente_sem_nota_e_falha_com_vazamento(tmp_path):
    s = cv.consolidar(_pasta(tmp_path))["M4_sigilo"]
    assert s["rodadas_sem_nota"] == ["R2"] and s["meta_atingida"] is None

    vazou = [dict(p) for p in PARTICIPANTES]
    vazou[1]["viu_dado_alheio"] = "sim"
    s = cv.consolidar(_pasta(tmp_path, participantes=vazou))["M4_sigilo"]
    assert s["telas_com_dado_alheio"] == 1 and s["meta_atingida"] is False


# ----------------------------------------------------------------------------- formatos reais

def test_aceita_cabecalho_do_forms_e_csv_do_excel(tmp_path):
    pergunta_grade = {
        "2.1": "Sobre os cartões com as sugestões de lugar:", "3.1": "Sobre o que você informou no app:",
        "4.1": "Sobre combinar o rolê pelo app:", "5.1": "Sobre usar o microfone:",
    }
    cabecalhos = {}
    for codigo, texto in cv.ITENS_ESCALA.items():
        cabecalhos[codigo] = f"{pergunta_grade[codigo[:3]]} [{texto}]"
    cabecalhos.update({"1.1": "Código da rodada (o facilitador informa)",
                       "1.2": "Você já tinha usado este app antes de hoje?",
                       "1.3": "Você usou o microfone para dizer seus horários?",
                       "6.1": "Pense no último rolê que o seu grupo combinou por mensagens (WhatsApp ou outro). "
                              "Quanto tempo passou entre a primeira mensagem e a decisão de onde e quando ir?",
                       "6.2": "O que mais atrapalhou ou deu trabalho no app hoje?", "6.3": "O que mais ajudou?"})
    forms = [{cabecalhos[k]: v for k, v in r.items()} for r in QUESTIONARIO]

    pasta = _pasta(tmp_path, questionario=None)
    _gravar(pasta / "questionario.csv", forms)
    # Ficha salva pelo Excel em português: ponto e vírgula e Windows-1252.
    _gravar(pasta / "ajudas.csv", AJUDAS, list(cv.COLUNAS_FICHA["ajudas"]), separador=";", encoding="cp1252")

    r = cv.consolidar(pasta)
    assert r["M3_M4_questionario"]["blocos"]["M3_clareza"]["todos"]["concordam"] == 29
    assert r["ajudas"]["total"] == 1


def test_recusa_a_coluna_de_data_e_hora_do_forms(tmp_path):
    com_hora = [{"Carimbo de data/hora": "10/12/2026 15:42:07", **r} for r in QUESTIONARIO]
    with pytest.raises(cv.ErroDados, match="remova a coluna 'Carimbo de data/hora'"):
        cv.consolidar(_pasta(tmp_path, questionario=com_hora))


def test_coluna_desconhecida_e_valor_fora_da_escala(tmp_path):
    ruins = [dict(r) for r in QUESTIONARIO]
    for r in ruins:
        r["Pergunta inventada"] = "x"
    ruins[0]["2.1a"] = "Talvez"
    with pytest.raises(cv.ErroDados) as exc:
        cv.consolidar(_pasta(tmp_path, questionario=ruins))
    texto = str(exc.value)
    assert "não reconheci a coluna 'Pergunta inventada'" in texto
    assert "'Talvez' não é da escala C no item 2.1a" in texto


# ----------------------------------------------------------------------------- conferências

def test_lista_todos_os_problemas_de_uma_vez(tmp_path):
    rodadas = [dict(r) for r in RODADAS]
    rodadas[0]["n_participantes"] = "4"
    rodadas[1]["t_cartoes"] = "04:10"  # antes do toque em gerar
    participantes = [dict(p) for p in PARTICIPANTES]
    participantes[1]["usou_voz"] = "sim"  # sem linha em voz.csv
    participantes[5]["ajudas"] = "2"
    with pytest.raises(cv.ErroDados) as exc:
        cv.consolidar(_pasta(tmp_path, rodadas=rodadas, participantes=participantes))
    problemas = exc.value.problemas
    assert any("rodadas.csv diz 4 participantes" in p for p in problemas)
    assert any("R2: os tempos têm de crescer" in p for p in problemas)
    assert any("R1-P2: usou_voz" in p for p in problemas)
    assert any("R2-P3: participantes.csv diz 2 ajuda(s)" in p for p in problemas)


def test_valores_fora_da_lista_e_formatos(tmp_path):
    voz = [dict(v) for v in VOZ]
    voz[0]["resultado"] = "Errou"
    participantes = [dict(p) for p in PARTICIPANTES]
    participantes[0]["pessoa"] = "Ana"
    with pytest.raises(cv.ErroDados) as exc:
        cv.consolidar(_pasta(tmp_path, voz=voz, participantes=participantes))
    texto = str(exc.value)
    assert "'errou' não vale em resultado" in texto
    assert "pessoa 'Ana' fora do formato" in texto


def test_valores_com_acento_e_maiuscula_sao_aceitos(tmp_path):
    participantes = [dict(p) for p in PARTICIPANTES]
    participantes[1]["usou_voz"] = "Não"
    participantes[0]["papel"] = "Organizador"
    assert cv.consolidar(_pasta(tmp_path, participantes=participantes))["participantes"] == 6


def test_arquivos_opcionais_ausentes_viram_avisos(tmp_path):
    r = cv.consolidar(_pasta(tmp_path, questionario=None, langfuse=None))
    assert r["M3_M4_questionario"] is None
    assert r["M4_sigilo"]["meta_atingida"] is None
    assert any("questionario.csv não existe" in a for a in r["avisos"])
    assert any("langfuse.csv não existe" in a for a in r["avisos"])


def test_avisos_do_protocolo(tmp_path):
    so_uma = [RODADAS[0]]
    participantes = [p for p in PARTICIPANTES if p["rodada"] == "R1"]
    questionario = [q for q in QUESTIONARIO if q["1.1"] == "R1"][:2]
    r = cv.consolidar(_pasta(tmp_path, rodadas=so_uma, participantes=participantes,
                             voz=[v for v in VOZ if v["rodada"] == "R1"], ajudas=[],
                             questionario=questionario, langfuse=[LANGFUSE[0]]))
    assert any("pede pelo menos 2" in a for a in r["avisos"])
    assert any("2 de 3 pessoas responderam" in a for a in r["avisos"])


def test_ficha_obrigatoria_ausente(tmp_path):
    pasta = _pasta(tmp_path)
    (pasta / "voz.csv").unlink()
    with pytest.raises(cv.ErroDados, match="voz.csv não existe"):
        cv.consolidar(pasta)


@pytest.mark.parametrize("valor, esperado", [("05:30", 330), ("1:02:03", 3723), ("90:00", 5400),
                                             ("5:3", None), ("abc", None), ("", None)])
def test_segundos(valor, esperado):
    assert cv.segundos(valor) == esperado


# ----------------------------------------------------------------------------- saída

def test_cli_grava_json_e_imprime_markdown(tmp_path, capsys):
    pasta = _pasta(tmp_path)
    assert cv.main(["--pasta", str(pasta)]) == 0
    saida = capsys.readouterr().out
    assert "| R1 | 9:00 | 5:00 | 0:30 | 40 s | 38,2 s | 2:50 | atingida |" in saida
    assert "| 4 | 2 | 1 | 1 | 0 | 0 | 3 de 4 (75%) | **não atingida** | atingida |" in saida
    assert "| M4_privacidade | 17 de 18 (94%) | 100% |" in saida
    resumo = json.loads((pasta / "resumo.json").read_text(encoding="utf-8"))
    assert resumo["rodadas"] == ["R1", "R2"]


def test_rodadas_reais_tem_versao_preenchida():
    # Critério de aceite da #202: o CSV do piloto não pode voltar a ter
    # `versao` como nao_anotado. O SHA foi reconstruído do registro de
    # deploy de 10/12 (ver adendo no documento do experimento).
    caminho = (Path(__file__).resolve().parents[1]
               / "eval" / "resultados" / "validacao-usuarios" / "rodadas.csv")
    with caminho.open(encoding="utf-8") as f:
        linhas = list(csv.DictReader(f))
    assert {l["rodada"] for l in linhas} == {"R1", "R2"}
    for linha in linhas:
        assert linha["versao"] not in ("", "nao_anotado"), linha


def test_cli_explica_o_erro_e_sai_com_1(tmp_path, capsys):
    pasta = _pasta(tmp_path)
    (pasta / "rodadas.csv").write_text("rodada\nR1\n", encoding="utf-8")
    assert cv.main(["--pasta", str(pasta), "--sem-json"]) == 1
    assert "faltam as colunas" in capsys.readouterr().err
    assert not (pasta / "resumo.json").exists()
