"""Explicação agregada e acionável quando a geração entrega menos de 3 cartões (issue #189).

O grupo precisa saber **o que mudar** para ter mais opções, sem descobrir nada de ninguém (RNF-02). Por isso o texto:

- fala do grupo, nunca de uma pessoa: "a distância até os lugares", e não "quem mora longe";
- não diz restrição alimentar nem dinheiro de alguém (as mesmas frases que `validacao.varrer_cartao` reprova nos
  cartões); a restrição aparece como "o que o grupo pediu";
- só cita o motivo com **3 ou mais pessoas** na sala e quando ele atingiu **mais de um lugar**. Com 2 pessoas,
  "a distância pesou" diz à pessoa que mora perto que a outra mora longe; aí a explicação lista as alavancas sem
  dizer qual pesou.

Os vetos vêm dos lugares que os agentes de fato avaliaram (ver `vetos_avaliados` no gerenciador): são eles que
mostram o que barrou as opções plausíveis. Tudo é regra, sem LLM (RNF-04).
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping

MINIMO_CARTOES = 3
MINIMO_PESSOAS_PARA_CITAR_MOTIVO = 3
MINIMO_LUGARES_PARA_CITAR_MOTIVO = 2

ALAVANCAS: dict[str, tuple[str, str]] = {
    # motivo de veto: (o que pesou, o que o grupo pode fazer)
    "deslocamento": ("a distância até os lugares",
                     "combinar um ponto de encontro mais central ou topar ir de carro ou app"),
    "horario": ("os horários em comum", "ampliar os dias e horários de cada um"),
    "orcamento": ("o orçamento, com o transporte incluído",
                  "quem puder, ampliar o próprio limite, que continua em segredo"),
    "restricao": ("o que o grupo pediu", "abrir para outros tipos de rolê"),
}
"""Na ordem de desempate: a distância primeiro, porque é a que a regra da Menor Miséria (ADR 0013) não afrouxa."""

SEM_MOTIVO = ("Ampliar os dias e horários, combinar um ponto de encontro mais central ou rever o orçamento "
              "pode liberar mais opções.")


def _abertura(cartoes: int) -> str:
    if cartoes == 0:
        return "Não encontramos nenhum lugar em que tudo feche para o grupo."
    return f"Só encontramos {cartoes} {'opção' if cartoes == 1 else 'opções'} em que tudo fecha para o grupo."


def explicar_poucas_opcoes(vetos: Mapping[str, int], *, cartoes: int, pessoas: int) -> str | None:
    """Aviso para a sala quando há menos de `MINIMO_CARTOES` cartões; None quando há cartões suficientes.

    `vetos`: {motivo: quantos lugares}, só contagens. Cita no máximo os 2 motivos que mais pesaram.
    """
    if cartoes >= MINIMO_CARTOES:
        return None
    abertura = _abertura(cartoes)
    if pessoas < MINIMO_PESSOAS_PARA_CITAR_MOTIVO:
        return f"{abertura} {SEM_MOTIVO}"
    somados: Counter = Counter()
    for motivo, n in vetos.items():
        somados["horario" if motivo == "encerrado" else motivo] += n
    ordem = list(ALAVANCAS)
    pesaram = sorted((m for m, n in somados.items() if m in ALAVANCAS and n >= MINIMO_LUGARES_PARA_CITAR_MOTIVO),
                     key=lambda m: (-somados[m], ordem.index(m)))[:2]
    if not pesaram:
        return f"{abertura} {SEM_MOTIVO}"
    pesou = " e ".join(ALAVANCAS[m][0] for m in pesaram)
    fazer = "; ".join(ALAVANCAS[m][1] for m in pesaram)
    return f"{abertura} O que mais pesou: {pesou}. Para liberar opções: {fazer}."
