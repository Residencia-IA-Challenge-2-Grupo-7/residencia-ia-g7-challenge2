import csv
import http.client
import json
import logging
import math
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
RAG_DIR = Path(__file__).resolve().parent
if str(RAG_DIR) not in sys.path:
    sys.path.insert(0, str(RAG_DIR))

try:
    from src.rag.coletor_tiktok_2fa import (
        BANCO_APROVADO_FILE,
        DATA_DIR,
        QUARENTENA_FILE,
        load_env,
        load_json_list,
        save_json_list,
    )
except ImportError:
    from coletor_tiktok_2fa import (
        BANCO_APROVADO_FILE,
        DATA_DIR,
        QUARENTENA_FILE,
        load_env,
        load_json_list,
        save_json_list,
    )

VECTOR_DB_FILE = DATA_DIR / "banco_vetorial_embeddings.json"
CSV_CLEAN_FILE = DATA_DIR / "banco_aprovado_2fa.csv"
CSV_VECTOR_FILE = DATA_DIR / "banco_vetorial_embeddings.csv"
try:
    from src.rag.taxonomia import classificar_taxonomia
except ImportError:
    from taxonomia import classificar_taxonomia  # type: ignore


MODELO_EMBEDDING = "models/gemini-embedding-001"
DIMENSOES_EMBEDDING = 3072
EMBEDDING_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001:embedContent"
logger = logging.getLogger(__name__)


def _vetor_embedding_valido(valores: Any) -> bool:
    """Valida vetor de 3.072 dimensões numéricas finitas (sem bool) e norma > 0."""
    return (
        isinstance(valores, list)
        and len(valores) == DIMENSOES_EMBEDDING
        and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in valores
        )
        and any(v != 0 for v in valores)
    )


def gerar_embedding_gemini(texto: str, gem_key: str, *, tentativas: int = 3) -> Optional[List[float]]:
    """
    Converte o documento textual do local (Nome + Tipo + Vibes + Resumo + Áudio Whisper)
    em um Vetor Matemático real de 3.072 dimensões usando o modelo oficial
    models/gemini-embedding-001 da Google, com retry exponencial para falhas transitórias.
    """
    if not gem_key:
        return None
    payload = {
        "model": MODELO_EMBEDDING,
        "content": {"parts": [{"text": texto[:2500]}]},
    }
    body = json.dumps(payload).encode("utf-8")
    total_tentativas = max(1, tentativas)
    for tentativa in range(total_tentativas):
        try:
            req = urllib.request.Request(
                EMBEDDING_URL,
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": gem_key,
                },
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                valores = data.get("embedding", {}).get("values")
                if _vetor_embedding_valido(valores):
                    return valores
                logger.warning("Embedding Gemini inválido ou dimensão inesperada (%s)", len(valores) if isinstance(valores, list) else type(valores).__name__)
                return None
        except urllib.error.HTTPError as exc:
            logger.warning("Erro HTTP ao gerar embedding Gemini: status=%s", exc.code)
            exc.close()
            if exc.code in (400, 401, 403, 404):
                return None
        except (
            urllib.error.URLError,
            http.client.HTTPException,
            TimeoutError,
            OSError,
            json.JSONDecodeError,
            ValueError,
        ) as exc:
            logger.warning("Falha transitória ao gerar embedding Gemini (%s)", type(exc).__name__)
        if tentativa + 1 < total_tentativas:
            time.sleep(0.5 * (2 ** tentativa))
    return None


def similaridade_cosseno(v1: List[float], v2: List[float]) -> float:
    """Calcula o cosseno do ângulo entre dois vetores no espaço multidimensional."""
    if not v1 or len(v1) != len(v2):
        return 0.0
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    if n1 == 0 or n2 == 0:
        return 0.0
    return dot / (n1 * n2)


def _custo_numerico(valor: Any) -> float | None:
    """Converte custo_medio_rs de forma segura, retornando None para valores não numéricos."""
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return float(str(valor).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None


def montar_texto_para_vetorizacao(item: Dict[str, Any]) -> str:
    """
    Monta o 'Documento Semântico' que será transformado em números (Embedding).
    Inclui macrocategoria/subcategoria, gratuidade, horário e suporta tanto TikTok quanto fontes abertas/agendas.
    """
    tipo_role = item.get("tipo_de_role") or "Experiência / Evento"
    macro = item.get("macro_categoria")
    sub = item.get("subcategoria")
    if not macro or not sub:
        macro, sub = classificar_taxonomia(str(tipo_role), str(item.get("nome") or ""), str(item.get("resumo_sensorial") or ""))

    vibes_str = ", ".join(item.get("vibes") or [])
    kid_str = "Sim, Kid Friendly (ótimo para crianças e família)." if item.get("kid_friendly") else ""
    custo = _custo_numerico(item.get("custo_medio_rs"))
    gratuito = bool(item.get("gratuito") or (custo is not None and custo == 0.0))
    preco_str = (
        "Gratuito (R$ 0.0)"
        if gratuito
        else f"{item.get('faixa_de_preco') or 'Consultar'} (R$ {custo if custo is not None else 's/d'})"
    )
    horario_str = item.get("horario_funcionamento") or "Consultar no local"

    partes = [
        f"Local: {item.get('nome')}",
        f"Categoria: {tipo_role} ({macro}/{sub})",
        f"Região: {item.get('regiao_administrativa')} ({item.get('endereco')})",
        f"Faixa de Preço: {preco_str}",
        f"Horário: {horario_str}",
        f"Vibes: {vibes_str}. {kid_str}".strip(),
        f"Experiência: {item.get('resumo_sensorial') or ''}",
    ]
    relato = (item.get("transcricao_audio_whisper") or item.get("evidencia") or "").strip()
    if relato:
        rotulo_relato = "Relato do TikTok" if item.get("transcricao_audio_whisper") else f"Fonte ({item.get('fonte_tipo', 'oficial')})"
        partes.append(f"{rotulo_relato}: {relato[:500]}")
    return " | ".join(partes)


def _formatar_vibes(vibes: Any) -> Any:
    """Serializa lista de vibes para exportação tabular em CSV."""
    return " | ".join(vibes) if isinstance(vibes, list) else vibes


def exportar_csvs(registros_vetorizados: List[Dict[str, Any]]) -> None:
    """
    Exporta o banco de dados em dois formatos CSV para facilitar o trabalho da equipe:
    1. banco_aprovado_2fa.csv: Tabela limpa para Excel / Google Sheets / Pandas (sem os 3.072 números)
    2. banco_vetorial_embeddings.csv: Tabela completa incluindo a coluna embedding_vector (3.072 dimensões)
    """
    cols_clean = [
        "id",
        "nome",
        "tipo_de_role",
        "vibes",
        "kid_friendly",
        "evidencia_kid_friendly",
        "regiao_administrativa",
        "endereco",
        "lat",
        "lng",
        "faixa_de_preco",
        "custo_medio_rs",
        "tiktok_url",
        "data_publicacao",
        "horario_funcionamento",
        "resumo_sensorial",
        "transcricao_audio_whisper",
        "status_2fa",
    ]
    cols_vector = cols_clean + ["modelo_embedding", "dimensoes_vetor", "embedding_vector"]

    with open(CSV_CLEAN_FILE, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols_clean)
        w.writeheader()
        for item in registros_vetorizados:
            row = {k: item.get(k, "") for k in cols_clean}
            row["vibes"] = _formatar_vibes(row["vibes"])
            w.writerow(row)

    with open(CSV_VECTOR_FILE, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols_vector)
        w.writeheader()
        for item in registros_vetorizados:
            row = {k: item.get(k, "") for k in cols_vector}
            row["vibes"] = _formatar_vibes(row["vibes"])
            if isinstance(row["embedding_vector"], list):
                row["embedding_vector"] = json.dumps(row["embedding_vector"])
            w.writerow(row)


def sincronizar_banco_vetorial(*, regerar_se_alterado: bool = False) -> List[Dict[str, Any]]:
    """
    Lê todos os locais aprovados no 2FA, gera os vetores (embeddings de 3.072 dimensões)
    para aqueles que ainda não têm vetor válido (ou cujo texto mudou, se `regerar_se_alterado=True`)
    e salva no arquivo do Banco de Dados Vetorial (JSON e CSV).
    """
    env = load_env()
    gem_key = env.get("GEMINI_API_KEY", "")

    aprovados = load_json_list(BANCO_APROVADO_FILE)
    banco_vetorial_atual = load_json_list(VECTOR_DB_FILE)
    mapa_existentes: Dict[str, Tuple[List[float], str]] = {}
    for x in banco_vetorial_atual:
        vec = x.get("embedding_vector")
        if _vetor_embedding_valido(vec):
            doc_existente = str(x.get("documento_indexado") or "")
            if x.get("id"):
                mapa_existentes[str(x["id"])] = (vec, doc_existente)
            if x.get("video_id"):
                mapa_existentes[f"vid:{x['video_id']}"] = (vec, doc_existente)

    registros_vetorizados = []
    for item in aprovados:
        chave_id = str(item.get("id") or "")
        chave_vid = f"vid:{item['video_id']}" if item.get("video_id") else ""
        doc_texto = montar_texto_para_vetorizacao(item)
        existente = mapa_existentes.get(chave_id) or (mapa_existentes.get(chave_vid) if chave_vid else None)

        vetor: Optional[List[float]] = None
        doc_final = doc_texto
        if existente is not None:
            vec_existente, doc_existente = existente
            if not regerar_se_alterado or doc_existente == doc_texto:
                vetor = vec_existente
                doc_final = doc_existente or doc_texto

        if not vetor:
            vetor = gerar_embedding_gemini(doc_texto, gem_key)
            if vetor:
                doc_final = doc_texto
            elif existente is not None:
                vec_existente, doc_existente = existente
                logger.warning(
                    "Falha ao regenerar embedding de %s (%s); preservando vetor existente",
                    chave_id or chave_vid or "registro",
                    item.get("nome") or "sem nome",
                )
                vetor = vec_existente
                doc_final = doc_existente or doc_texto
            else:
                doc_final = doc_texto

        registro = {
            **item,
            "documento_indexado": doc_final,
            "modelo_embedding": MODELO_EMBEDDING,
            "dimensoes_vetor": len(vetor) if vetor else 0,
            "embedding_vector": vetor or [],
        }
        registros_vetorizados.append(registro)

    save_json_list(VECTOR_DB_FILE, registros_vetorizados)
    exportar_csvs(registros_vetorizados)
    return registros_vetorizados


def buscar_no_banco_vetorial(pergunta_usuario: str, top_k: int = 3) -> List[Tuple[float, Dict[str, Any]]]:
    """
    Transforma a frase do usuário em um vetor de 3.072 números e calcula a
    Similaridade de Cosseno contra todos os lugares do Banco de Dados Vetorial.
    """
    env = load_env()
    gem_key = env.get("GEMINI_API_KEY", "")
    banco = load_json_list(VECTOR_DB_FILE)
    if not banco:
        banco = sincronizar_banco_vetorial()

    vetor_pergunta = gerar_embedding_gemini(pergunta_usuario, gem_key)
    if not vetor_pergunta:
        return []

    resultados = []
    for item in banco:
        vetor_local = item.get("embedding_vector", [])
        if vetor_local:
            score = similaridade_cosseno(vetor_pergunta, vetor_local)
            resultados.append((score, item))

    resultados.sort(key=lambda x: x[0], reverse=True)
    return resultados[:top_k]


def imprimir_banco_vetorial_no_terminal() -> None:
    """
    Exibe o Banco de Dados Vetorial diretamente no Terminal (CLI), mostrando:
    1. A tabela de locais aprovados no 2FA
    2. A amostra real do vetor matemático de 3.072 dimensões de cada local
    3. Uma simulação ao vivo de Busca Vetorial Semântica (RAG)
    """
    banco = sincronizar_banco_vetorial()

    print("\n" + "=" * 88)
    print("BANCO DE DADOS VETORIAL (2FA + EMBEDDINGS) — VISÃO DIRETA NO TERMINAL")
    print("=" * 88)
    print(f"Arquivo físico onde fica salvo: {VECTOR_DB_FILE}")
    print(f"Modelo de Vetorização: Google models/gemini-embedding-001")
    print(f"Total de documentos (lugares aprovados no 2FA): {len(banco)}")
    print("-" * 88)

    for idx, item in enumerate(banco, 1):
        vetor = item.get("embedding_vector", [])
        amostra_vetor = [round(v, 5) for v in vetor[:6]]
        vibes_fmt = ", ".join(item.get("vibes", []))
        print(f"\n[{idx}] {item.get('nome')} ({item.get('regiao_administrativa')})")
        print(f"    • Tipo de Rolê (Fator 1): {item.get('tipo_de_role')}")
        print(f"    • Vibes (Fator 1)       : {vibes_fmt}")
        print(f"    • Endereço (Fator 2)    : {item.get('endereco')}")
        print(f"    • Faixa Preço (Fator 2) : {item.get('faixa_de_preco')} (Média R$ {item.get('custo_medio_rs')})")
        print(f"    • Link TikTok Guardado  : {item.get('tiktok_url')}")
        print(f"    • Vetor ({item.get('dimensoes_vetor')} números) : {amostra_vetor} ... (mais {max(0, len(vetor)-6)} coordenadas)")

    print("\n" + "=" * 88)
    print("TESTE DE BUSCA VETORIAL POR SIGNIFICADO (SEM USAR PALAVRAS EXATAS)")
    print("=" * 88)

    perguntas_teste = [
        "Quero levar as crianças pequenas para ver luzes e passear em família gastando bem pouquinho",
        "Tô com muita fome, quero comer um lanche artesanal caprichado com carne e queijo",
        "Quero tomar um sorvete ou doce zero açúcar num lugar tranquilo na Asa Sul",
    ]

    for p in perguntas_teste:
        print(f"\nPergunta do Usuário: \"{p}\"")
        ranking = buscar_no_banco_vetorial(p, top_k=2)
        for pos, (score, loc) in enumerate(ranking, 1):
            seta = "[TOP 1] MATCH #1" if pos == 1 else "   Match #2"
            print(
                f"   {seta} -> Score Vetorial: {score:.4f} | {loc['nome']} "
                f"({loc['tipo_de_role']} em {loc['regiao_administrativa']} - R$ {loc['custo_medio_rs']})"
            )
    print("\n" + "=" * 88 + "\n")


if __name__ == "__main__":
    imprimir_banco_vetorial_no_terminal()
