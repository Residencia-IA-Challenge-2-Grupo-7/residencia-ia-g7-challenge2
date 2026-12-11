"""Recuperação léxica, fusão RRF e guardrails sobre a base curada de lugares do DF (Issue #130).

Concentra em `src/rag/` toda a lógica de carga da base oficial 2FA, pontuação léxica, fusão de rankings
(Reciprocal Rank Fusion), recuperação com guardrails (issue #33) e síntese determinística de reserva
(sem LLM). A infraestrutura pura de Langfuse permanece em `src/telemetria/telemetria.py`.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from langfuse import observe

from src.rag import guardrails as gr
from src.telemetria._env import carregar_env

logger = logging.getLogger(__name__)

# Garante que credenciais Langfuse no .env estejam carregadas antes dos decoradores @observe
carregar_env()

BUSCAS = ("lexica", "vetorial", "hibrida")
K_FUSAO = 60  # constante usual da fusão por posição (Reciprocal Rank Fusion)


def _obter_cliente_langfuse():
    """Obtém o cliente do Langfuse via módulo de telemetria (preserva monkeypatch em testes)."""
    from src.telemetria import telemetria as _telemetria

    return _telemetria.obter_cliente()


def carregar_base_oficial_leticia() -> List[Dict[str, Any]]:
    """Carrega os rolês reais auditados (2FA) a partir de `data/banco_aprovado_2fa.json`."""
    caminhos = [
        Path("data/banco_aprovado_2fa.json"),
        Path(__file__).resolve().parent.parent.parent / "data" / "banco_aprovado_2fa.json",
        Path("/app/data/banco_aprovado_2fa.json"),
        Path("/app/docs/dados/banco_aprovado_2fa.json"),
        Path(__file__).resolve().parent.parent.parent / "docs" / "dados" / "banco_aprovado_2fa.json",
        Path("docs/dados/banco_aprovado_2fa.json"),
    ]

    for p in caminhos:
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.warning("[RAG] Erro ao ler %s (%s)", p, type(e).__name__)

    print("[RAG] Arquivo banco_aprovado_2fa.json não encontrado nas rotas esperadas.")
    return []


def calcular_similaridade_leticia(
    pergunta: str, role: Dict[str, Any], categoria_filtro: Optional[str] = None
) -> float:
    """Calcula a aderência léxica entre a pergunta do usuário e um rolê da base auditada.

    Pondera categoria, RA (região administrativa), vibes e resumo sensorial.
    """
    p = pergunta.lower().strip()
    score = 0.50

    tipo = role.get("tipo_de_role", "").lower()
    regiao = role.get("regiao_administrativa", "").lower()
    nome = role.get("nome", "").lower()
    vibes_str = " ".join(role.get("vibes", [])).lower()
    resumo = role.get("resumo_sensorial", "").lower()
    texto_role = f"{nome} {tipo} {regiao} {vibes_str} {resumo}".lower()

    # 1. Checagens específicas de busca de balada / alta madrugada
    is_busca_balada = any(
        k in p
        for k in [
            "balada", "boate", "madrugada", "01h", "02h", "03h",
            "noitada", "club", "baladinha", "dançar", "dancar", "after",
        ]
    )

    if is_busca_balada:
        # Penaliza fortemente locais infantis com brinquedoteca
        if role.get("kid_friendly") or "kid" in vibes_str or "brinquedoteca" in resumo or "parquinho" in resumo:
            score -= 0.50
        # Bonifica locais que funcionam até tarde (ex: New Mercadito fecha 01h30)
        horario = str(role.get("horario_funcionamento", "")).lower()
        if any(h in horario for h in ["01h", "01h30", "02h", "00h", "madrugada"]):
            score += 0.35
        if "bar" in tipo or "pub" in tipo:
            score += 0.20
        elif "cafeteria" in tipo or "doceria" in tipo:
            score -= 0.40

    # 2. Checagem de itens alimentícios e experiências gastronômicas
    for termo in [
        "pizza", "rodízio", "rodizio", "hambúrguer", "burger", "sushi",
        "costela", "churrasco", "feijoada", "café", "cafe", "bolo", "doce", "sorvete",
    ]:
        if termo in p and termo in texto_role:
            score += 0.25

    # 3. Checagem de Categoria / Tipo de Estabelecimento
    is_busca_bar = any(k in p for k in ["bar", "boteco", "pub", "chopp", "cerveja", "drink", "happy hour"])
    is_busca_cafe = any(k in p for k in ["cafe", "café", "cafeteria", "doce", "doceria", "bolo", "torta", "lanche"])
    is_busca_parque = any(k in p for k in ["parque", "ar livre", "natureza", "piquenique", "caminhada", "domingo"])
    is_busca_restaurante = any(k in p for k in ["restaurante", "jantar", "almoço", "almoco", "carne"])
    is_busca_evento = any(k in p for k in ["evento", "festa", "show", "anime", "jogos", "experiência", "experiencia"])

    if is_busca_bar and not is_busca_balada:
        if "bar" in tipo or "boteco" in tipo or "pub" in tipo or "bar" in nome:
            score += 0.30
        elif "cafeteria" in tipo or "doceria" in tipo:
            score -= 0.40

    if is_busca_cafe:
        if "cafe" in tipo or "cafeteria" in tipo or "doceria" in tipo:
            score += 0.30
        elif "bar" in tipo or "pub" in tipo:
            score -= 0.30

    if is_busca_parque and ("ar livre" in tipo or "parque" in tipo):
        score += 0.30

    if is_busca_restaurante and ("restaurante" in tipo or "gastronomia" in tipo):
        score += 0.25

    if is_busca_evento and ("experiência" in tipo or "evento" in tipo):
        score += 0.30

    # 4. Checagem de Região Administrativa no DF
    if "asa sul" in p:
        if "asa sul" in regiao:
            score += 0.18
        else:
            score -= 0.15

    if "asa norte" in p:
        if "asa norte" in regiao:
            score += 0.18
        else:
            score -= 0.15

    if "águas claras" in p or "aguas claras" in p:
        if "águas claras" in regiao or "aguas claras" in regiao:
            score += 0.18

    if "taguatinga" in p and "taguatinga" in regiao:
        score += 0.18

    # 5. Checagem de Vibes extraídas do vídeo
    if any(k in p for k in ["alternativo", "underground", "diferente", "cult"]) and "alternativo" in vibes_str:
        score += 0.12
    if any(k in p for k in ["animado", "galera", "muvuca", "festa"]) and "animado" in vibes_str:
        score += 0.10
    if any(k in p for k in ["calmo", "conversa", "quieto", "tranquilo"]) and "calmo" in vibes_str:
        score += 0.12
    if any(k in p for k in ["date", "romantico", "romântico", "casal"]) and "romântico" in vibes_str:
        score += 0.15
    if any(k in p for k in ["kid", "criança", "crianca", "familia", "família", "infantil"]) and (
        role.get("kid_friendly") or "kid" in vibes_str
    ):
        if not is_busca_balada:
            score += 0.15
    if any(k in p for k in ["barato", "baratinho", "pouca grana"]) and (
        "barato" in role.get("faixa_de_preco", "").lower() or "baratinho" in vibes_str
    ):
        score += 0.10

    # 6. Palavras-chave genéricas adicionais da pergunta presentes no resumo ou nome
    palavras_pergunta = [
        w
        for w in p.split()
        if len(w) > 3
        and w not in ["para", "onde", "qual", "quero", "melhor", "depois", "mais", "sobre", "como", "lugar"]
    ]
    matches = sum(1 for w in palavras_pergunta if w in texto_role)
    if matches > 0:
        score += min(matches * 0.06, 0.20)

    # Bônus se categoria foi explicitamente filtrada
    if categoria_filtro and categoria_filtro.lower() in tipo:
        score += 0.15

    return min(max(round(score, 2), 0.20), 0.98)


def fundir_rankings(rankings: List[List[str]], k: int = K_FUSAO) -> List[str]:
    """Junta várias ordens de ids pela posição em cada uma (Reciprocal Rank Fusion): soma 1 / (k + posição).

    Não precisa calibrar as escalas das buscas (a léxica vai de 0,20 a 0,98; o cosseno, de outra faixa).
    """
    pontos: Dict[str, float] = {}
    for ranking in rankings:
        for posicao, ident in enumerate(ranking, start=1):
            pontos[ident] = pontos.get(ident, 0.0) + 1.0 / (k + posicao)
    return sorted(pontos, key=lambda i: -pontos[i])


@observe(name="recuperacao_vetorial_tiktok", as_type="retriever")
def _etapa_retriever(
    pergunta: str,
    top_k: int = 3,
    categoria: Optional[str] = None,
    guard: Optional[gr.Guardrails] = None,
    busca: str = "lexica",
) -> List[Dict[str, Any]]:
    """Span de recuperação sobre a base oficial auditada de lugares do DF.

    `busca`: "lexica" (pontuação por palavras, `calcular_similaridade_leticia`), "vetorial" (cosseno com os
    embeddings `gemini-embedding-001` da base, `src/rag/busca_vetorial.py`) ou "hibrida" (as duas ordens
    fundidas por posição). Sem embedding da pergunta (sem chave, API fora), volta para a léxica e registra o
    motivo em `guard.busca_erro`. Com `guard`, aplica antes o filtro duro de teto em reais (guardrail 2, RNF-04).
    """
    client = _obter_cliente_langfuse()
    banco_real = carregar_base_oficial_leticia()
    if guard is not None:
        banco_real = gr.aplicar_teto(guard, banco_real)

    candidatos = []
    for role in banco_real:
        # Se houver filtro estrito de categoria e não coincidir, pula
        if categoria and categoria.lower() not in role.get("tipo_de_role", "").lower():
            continue

        item = dict(role)
        item["score_similaridade"] = calcular_similaridade_leticia(pergunta, role, categoria)
        candidatos.append(item)

    # Ordena pelo score decrescente
    candidatos.sort(key=lambda x: x["score_similaridade"], reverse=True)
    efetiva = "lexica"
    if busca != "lexica" and candidatos:
        from src.rag import busca_vetorial

        cos, meta = busca_vetorial.similaridades(pergunta)
        if guard is not None:
            guard.embedding_ms, guard.embedding_custo_usd = meta["latencia_ms"], meta["custo_usd"]
            guard.busca_erro = meta["erro"]
        if cos is not None:
            efetiva = busca
            por_id = {c["id"]: c for c in candidatos}
            for c in candidatos:
                c["score_lexico"] = c["score_similaridade"]
                c["score_similaridade"] = cos.get(c["id"], 0.0)  # o guardrail 1b passa a olhar o cosseno
            ordem_vetorial = sorted(por_id, key=lambda i: -por_id[i]["score_similaridade"])
            if busca == "vetorial":
                ordem = ordem_vetorial
            else:
                ordem = fundir_rankings([[c["id"] for c in candidatos], ordem_vetorial])
            candidatos = [por_id[i] for i in ordem]
    if guard is not None:
        guard.busca = efetiva
    resultados = candidatos[:top_k]

    try:
        client.update_current_span(
            input=pergunta,
            output=[
                {"nome": r.get("nome"), "ra": r.get("regiao_administrativa"), "score": r.get("score_similaridade")}
                for r in resultados
            ],
            metadata={
                "base_dados": "data/banco_aprovado_2fa.json",
                "total_itens_carregados": len(banco_real),
                "top_k": top_k,
                "busca": efetiva,
                "categoria_filtro": categoria or "todas",
                "melhor_role_encontrado": resultados[0]["nome"] if resultados else "nenhum",
                "score_maximo": resultados[0]["score_similaridade"] if resultados else 0.0,
            },
        )
    except Exception:
        pass

    return resultados


@observe(name="sintese_resposta_deterministica", as_type="span")
def _etapa_generation(pergunta: str, roles: List[Dict[str, Any]]) -> str:
    """Monta a recomendação determinística em Python a partir dos lugares recuperados (sem chamada a LLM).

    Não registra tokens nem custos simulados no Langfuse; a geração real por LLM com os lugares como
    contexto fica em `src/rag/llm_rag.py` (issue #34).
    """
    client = _obter_cliente_langfuse()

    if not roles:
        return "Nenhum rolê correspondente foi encontrado na base de itens auditados do DF."

    top = roles[0]
    outros = [f"{r['nome']} ({r.get('regiao_administrativa')})" for r in roles[1:]]

    p_lower = pergunta.lower()
    is_busca_balada = any(
        k in p_lower
        for k in ["balada", "boate", "madrugada", "01h", "02h", "03h", "noitada", "club", "baladinha"]
    )

    if is_busca_balada:
        resposta_formatada = (
            "⚠️ Nota de Escopo: A nossa base de locais curados no DF foca prioritariamente em gastronomia, cafés, bares de happy hour e passeios culturais em Brasília, "
            "sem baladas ou boates de alta madrugada catalogadas. "
            f"O estabelecimento noturno mais próximo com música e drinks cadastrado é o '{top['nome']}' "
            f"em {top.get('regiao_administrativa')} ({top.get('endereco')}), cujo horário registrado é: {top.get('horario_funcionamento', 'Consulte no local')}! "
            f"Preço médio: R$ {top.get('custo_medio_rs', 'N/A')} ({top.get('faixa_de_preco', '')})."
        )
    else:
        resposta_formatada = (
            f"Para o seu pedido ({pergunta}), a recomendação oficial na base auditada do DF é o '{top['nome']}' "
            f"em {top.get('regiao_administrativa')} ({top.get('endereco')})! "
            f"{top.get('resumo_sensorial', '')} "
            f"Preço médio estimado: R$ {top.get('custo_medio_rs', 'N/A')} ({top.get('faixa_de_preco', '')}). "
        )

    if outros and not is_busca_balada:
        resposta_formatada += f"Outras opções auditadas no DF: {', '.join(outros)}."

    try:
        client.update_current_span(
            metadata={
                "provedor": "nenhum (texto montado em Python)",
                "fonte_dados": "Auditoria 2FA DF",
                "usa_llm": False,
            },
        )
    except Exception:
        pass

    return resposta_formatada


def recuperar_com_guardrails(
    pergunta: str, top_k: int = 3, categoria: Optional[str] = None, busca: str = "lexica"
) -> tuple[gr.Guardrails, List[Dict[str, Any]]]:
    """Recuperação do Modo B com os guardrails da issue #33: escopo do DF, teto em reais e aderência mínima.

    Devolve os guardrails avaliados e os lugares recuperados; quando um guardrail bloqueia, a lista vem vazia
    (nada é recomendado, RNF-03). Usada pela rota /rag/buscar e pelo comparativo A/B (issue #34).
    `busca`: "lexica" (padrão), "vetorial" ou "hibrida" (ver `_etapa_retriever`). O limiar de aderência é o da
    escala de cada uma: 0,65 na léxica e `LIMIAR_COSSENO` no cosseno; `guard.busca` diz qual rodou.
    """
    if busca not in BUSCAS:
        raise ValueError(f"busca deve ser um de {BUSCAS}, não {busca!r}")
    guard = gr.avaliar_pergunta(pergunta)
    roles: List[Dict[str, Any]] = []
    if guard.permitido:
        roles = _etapa_retriever(pergunta, top_k=top_k, categoria=categoria, guard=guard, busca=busca)
        if guard.permitido:
            limiar = gr.LIMIAR_SIMILARIDADE if guard.busca == "lexica" else gr.LIMIAR_COSSENO
            gr.avaliar_recuperacao(guard, [r["score_similaridade"] for r in roles], limiar=limiar)
    if not guard.permitido:
        roles = []
    return guard, roles


@observe(name="pipeline_orquestrador_rag")
def simular_recuperacao_rag(
    pergunta_usuario: str,
    top_k: int = 3,
    categoria: Optional[str] = None,
) -> Dict[str, Any]:
    """Pipeline completo de recuperação determinística integrado à base oficial auditada do DF."""
    inicio = time.time()
    client = _obter_cliente_langfuse()
    trace_id = client.get_current_trace_id()

    # Guardrails determinísticos (issue #33): escopo do DF, teto em reais e aderência mínima
    guard, roles = recuperar_com_guardrails(pergunta_usuario, top_k=top_k, categoria=categoria)
    if guard.permitido:
        resposta = _etapa_generation(pergunta_usuario, roles)
        if guard.avisos:
            resposta = " ".join(guard.avisos) + " " + resposta
    else:
        resposta = " ".join(guard.avisos)

    duracao_ms = round((time.time() - inicio) * 1000, 2)
    score_medio_recuperacao = round(
        sum(r["score_similaridade"] for r in roles) / max(len(roles), 1), 2
    )

    trace_url = None
    if trace_id:
        from src.telemetria.langfuse_agentes import obter_trace_url

        try:
            client.set_current_trace_as_public()
            trace_url = client.get_trace_url() or obter_trace_url(trace_id)
        except Exception:
            trace_url = obter_trace_url(trace_id)

        try:
            client.create_score(
                trace_id=trace_id,
                name="qualidade_recuperacao_rag",
                value=score_medio_recuperacao,
                comment=f"Média semântica dos top {len(roles)} rolês",
            )
            client.create_score(
                trace_id=trace_id,
                name="sla_latencia_rnf14",
                value=1.0 if duracao_ms < 5000 else 0.0,
                comment=f"Latência: {duracao_ms} ms (SLA <= 5000 ms)",
            )
        except Exception as exc:
            logger.warning("[Telemetria] Falha ao registrar scores (%s)", type(exc).__name__)

    return {
        "pergunta": pergunta_usuario,
        "resposta_ia": resposta,
        "roles_recuperados": roles,
        "resultados": roles,
        "total_encontrados": len(roles),
        "latencia_ms": duracao_ms,
        "latencia_total_segundos": round(duracao_ms / 1000.0, 4),
        "pontuacao_fidelidade": 1.0,  # RNF-03 Zero Alucinação: 100% ancorado na base auditada
        "fidelidade_rnf03": "100% auditado (data/banco_aprovado_2fa.json)",
        "qualidade_recuperacao": score_medio_recuperacao,
        "tokens_utilizados": 0,
        "custo_estimado_brl": 0.0,
        "trace_id": trace_id,
        "langfuse_trace_id": trace_id,
        "trace_url": trace_url,
        "status_sla": "conforme_rnf_14" if duracao_ms < 2500 else "atencao",
        "guardrails": guard.para_json(),
    }
