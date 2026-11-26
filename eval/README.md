# Conjuntos de teste e resultados de medição

| Caminho | Conteúdo |
|---|---|
| `interpretador/frases.jsonl` | 50 frases com a saída esperada (intenções e campos resolvidos), os termos críticos para a voz e o código de quem grava. Data de referência: qui 05/11/2026 10h ([ADR 0007](../docs/decisoes/0007-interpretador-e-contrato-de-busca.md)) |
| `interpretador/horarios_fala.jsonl` | 42 frases coloquiais do campo de horários (H25–H42 vieram dos erros da primeira voz real, em 26/11), usadas para corrigir as regras (conjunto de **desenvolvimento**, não serve para medir acerto). Mesma data de referência ([experimento](../docs/experimentos/2026-11-24-horarios-fala.md)) |
| `interpretador/sala.json` | Sala fictícia (membros) e data de referência |
| `voz/README.md`, `voz/roteiro.md` e `voz/falas.jsonl` | Como acrescentar e julgar áudios, com o termo de consentimento; o que cada pessoa grava (60 gravações); e o gabarito das falas novas ([ADR 0017](../docs/decisoes/0017-voz-no-campo-de-horarios.md)) |
| `comparativo_ab.py` | Roda o comparativo A/B (issue #34) em todos os casos do golden, com raciocínio e busca do Modo B escolhidos por argumento, e grava o JSON bruto para a avaliação das issues #36 e #38 ([ADR 0011](../docs/decisoes/0011-comparativo-ab-com-o-mesmo-llm.md)) |
| `calibrar_busca.py` | Compara a busca por palavras, a vetorial e a híbrida, sem LLM, e calibra o limiar do cosseno ([ADR 0012](../docs/decisoes/0012-busca-vetorial-pela-openrouter.md)) |
| `llm_pura_raciocinio.py` | Modo A sem raciocínio × raciocínio alto ([experimento](../docs/experimentos/2026-11-10-llm-pura-raciocinio.md)) |
| `resultados/` | Saída de `python -m voz medir` e `python -m interpretador avaliar` (sem áudio) |

O gabarito foi escrito em 05/11 e **precisa da revisão do grupo**. Para mudar uma frase, edite a linha e confira as datas pela data de referência. Os áudios nunca entram aqui: ficam em `data/raw/voz/` (fora do git).
