# Conjuntos de teste e resultados de medição

| Caminho | Conteúdo |
|---|---|
| `interpretador/frases.jsonl` | 50 frases com a saída esperada (intenções e campos resolvidos), os termos críticos para a voz e o código de quem grava. Data de referência: qui 05/11/2026 10h ([ADR 0007](../docs/decisoes/0007-interpretador-e-contrato-de-busca.md)) |
| `interpretador/horarios_fala.jsonl` | 57 frases coloquiais do campo de horários (H25–H57 vieram dos erros das vozes reais de 26/11), usadas para corrigir as regras (conjunto de **desenvolvimento**, não serve para medir acerto). Mesma data de referência ([experimento](../docs/experimentos/2026-11-24-horarios-fala.md)) |
| `interpretador/sala.json` | Sala fictícia (membros) e data de referência |
| `voz/README.md`, `voz/roteiro.md` e `voz/falas.jsonl` | Como acrescentar e julgar áudios, com o termo de consentimento; o que cada pessoa grava (60 gravações); e o gabarito das falas novas ([ADR 0017](../docs/decisoes/0017-voz-no-campo-de-horarios.md)) |
| `revalidar_base_expandida.py` | Revalida o Golden Dataset (20 casos, Juiz GLM 5.3 Flash) nas 4 configurações RAG sobre a base expandida (`289` 2FA + `79` oficiais DF) |
| `gate_base_oficial.py` | Gate amostral de qualidade e cobertura da base aberta oficial do DF (`data/base_aberta/lugares_oficiais_df.json`) |
| `checar_drift.py` e `baseline_drift.json` | Detector automático de drift (conhecimento, recuperação/qualidade e feedback) usado no workflow `checar-drift.yaml` |
| `coletar_langfuse_validacao.py` | Grava os números do trace de cada rodada da validação com usuários (duração, chamadas, erros, custo, motor e notas dos avaliadores) em `resultados/validacao-usuarios/langfuse.csv`, sem nenhum texto do trace ([protocolo](../docs/experimentos/2026-12-09-validacao-usuarios-producao.md)) |
| `consolidar_validacao.py` | Confere os CSVs das rodadas da validação com usuários (ficha do facilitador, Langfuse e questionário) e calcula as métricas M1 a M5 com as regras do plano de análise; grava `resultados/validacao-usuarios/resumo.json` e imprime as tabelas em Markdown |
| `diagnosticar_funil.py` | Diagnóstico agregado do funil de vetos do multiagente por sala (issue #189): teto de cartões da base, gargalo dominante, lugares que passariam em outra janela e cartões do grafo offline. Só contagens (RNF-02); salas reais entram por rótulo (`--sala R1=CÓDIGO`) |
| `resultados/` | Saída de `python -m voz medir` e `python -m interpretador avaliar` (sem áudio) e os CSVs da validação com usuários (`validacao-usuarios/`) |

O gabarito foi escrito em 05/11 e **precisa da revisão do grupo**. Para mudar uma frase, edite a linha e confira as datas pela data de referência. Os áudios nunca entram aqui: ficam em `data/raw/voz/` (fora do git).
