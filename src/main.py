import json
import logging
import os
import secrets
import threading
import time
import uuid
from typing import Literal, Optional
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from src.interface import COMPARATIVO_PAGE, ENTREGAVEIS_PAGE, HTML_PAGE, LANDING_PAGE
from src.auth.rotas import router as auth_router
from src.rag.comparador_ab import ErroComparativo, executar_comparacao_ab, listar_golden
from src.salas.rotas import router as salas_router
from src.telas.rotas import estaticos as telas_estaticos
from src.telas.rotas import router as telas_router
from src.telemetria.logger_metricas import sanitizar_texto_pii
from src.telemetria.telemetria import (
    carregar_base_oficial_leticia,
    checar_conexao_langfuse,
    disparar_primeiro_trace,
    flush_telemetria,
    simular_recuperacao_rag,
)
from src.voz.rotas import router as voz_router

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
FRONTEND_DIST_DIR = os.path.join(FRONTEND_DIR, "dist")
FRONTEND_ASSETS_DIR = next(
    (
        caminho
        for caminho in (
            os.path.join(FRONTEND_DIST_DIR, "assets"),
            os.path.join(FRONTEND_DIR, "public", "assets"),
            os.path.join(FRONTEND_DIR, "assets"),
        )
        if os.path.isdir(caminho)
    ),
    None,
)
_FRONTEND_HTML_HEADERS = {"Cache-Control": "no-cache"}

app = FastAPI(
    title="Orquestrador de Roles - RAG API",
    description="API do Orquestrador de Roles com Telemetria Langfuse (Grupo 7 - Challenge 2)",
    version="0.2.0",
)
app.include_router(auth_router)
app.include_router(salas_router)
app.include_router(voz_router)  # voz no campo de horários da Tela 2 (ADR 0017): /api/voz e /api/salas/{codigo}/voz
app.include_router(telas_router)  # Telas 1 a 3 do app (issue #42): /app, /sala/{codigo}, /sala/{codigo}/perfil
app.mount("/static/telas", telas_estaticos, name="telas_estaticos")
if FRONTEND_ASSETS_DIR:
    app.mount("/assets", StaticFiles(directory=FRONTEND_ASSETS_DIR), name="frontend_assets")


def _obter_ou_gerar_request_id(request: Request) -> str:
    """Obtém X-Request-ID válido do cabeçalho ou gera um identificador único curto."""
    existente = getattr(request.state, "request_id", None)
    if existente:
        return existente
    recebido = (request.headers.get("x-request-id") or "").strip()
    if recebido and len(recebido) <= 64 and all(c.isalnum() or c in "-_" for c in recebido):
        return recebido
    return uuid.uuid4().hex[:16]


def _registrar_log_http(
    request_id: str,
    method: str,
    path: str,
    status_code: int,
    duracao_ms: float,
    erro: Optional[str] = None,
) -> None:
    """Emite log estruturado em JSON com sanitização de PII (sem tokens ou segredos)."""
    evento = {
        "evento": "http_request",
        "request_id": request_id,
        "method": method,
        "path": sanitizar_texto_pii(path),
        "status_code": status_code,
        "duracao_ms": round(duracao_ms, 2),
    }
    if erro:
        evento["erro"] = sanitizar_texto_pii(erro)
    logger.info(json.dumps(evento, ensure_ascii=False))


@app.middleware("http")
async def middleware_observabilidade_http(request: Request, call_next):
    """Gera X-Request-ID, mede latência e registra logs estruturados sanitizados."""
    request_id = _obter_ou_gerar_request_id(request)
    request.state.request_id = request_id
    inicio = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        duracao_ms = (time.perf_counter() - inicio) * 1000.0
        _registrar_log_http(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status_code=500,
            duracao_ms=duracao_ms,
            erro=type(exc).__name__,
        )
        raise

    duracao_ms = (time.perf_counter() - inicio) * 1000.0
    response.headers["X-Request-ID"] = request_id
    _registrar_log_http(
        request_id=request_id,
        method=request.method,
        path=request.url.path,
        status_code=response.status_code,
        duracao_ms=duracao_ms,
    )
    return response


@app.exception_handler(RequestValidationError)
async def tratador_erro_validacao(request: Request, exc: RequestValidationError):
    """Retorna 422 padronizado com campos inválidos sem expor valores sensíveis."""
    request_id = _obter_ou_gerar_request_id(request)
    detalhes = []
    campos = []
    for err in exc.errors():
        loc = [str(parte) for parte in err.get("loc", ()) if parte != "body"]
        campo = ".".join(loc) if loc else "requisicao"
        campos.append(campo)
        detalhes.append({
            "campo": campo,
            "mensagem": sanitizar_texto_pii(str(err.get("msg", "Valor inválido"))),
            "tipo": str(err.get("type", "validation_error")),
        })
    campos_unicos = ", ".join(dict.fromkeys(campos)) or "dados enviados"
    return JSONResponse(
        status_code=422,
        headers={"X-Request-ID": request_id},
        content={
            "erro": "dados_invalidos",
            "mensagem": f"Dados inválidos nos campos: {campos_unicos}.",
            "request_id": request_id,
            "detail": detalhes,
        },
    )


@app.exception_handler(TimeoutError)
async def tratador_timeout_externo(request: Request, exc: TimeoutError):
    """Retorna 504 amigável quando serviços externos ultrapassam o tempo limite."""
    request_id = _obter_ou_gerar_request_id(request)
    logger.warning(
        json.dumps(
            {
                "evento": "timeout_externo",
                "request_id": request_id,
                "path": sanitizar_texto_pii(request.url.path),
                "detalhe": sanitizar_texto_pii(str(exc)),
            },
            ensure_ascii=False,
        )
    )
    return JSONResponse(
        status_code=504,
        headers={"X-Request-ID": request_id},
        content={
            "erro": "tempo_esgotado",
            "mensagem": "O serviço externo demorou mais que o esperado para responder. Tente novamente em instantes.",
            "request_id": request_id,
        },
    )


@app.exception_handler(ConnectionError)
async def tratador_indisponibilidade_externa(request: Request, exc: ConnectionError):
    """Retorna 503 amigável quando há indisponibilidade de serviço externo."""
    request_id = _obter_ou_gerar_request_id(request)
    logger.warning(
        json.dumps(
            {
                "evento": "servico_indisponivel",
                "request_id": request_id,
                "path": sanitizar_texto_pii(request.url.path),
                "detalhe": sanitizar_texto_pii(str(exc)),
            },
            ensure_ascii=False,
        )
    )
    return JSONResponse(
        status_code=503,
        headers={"X-Request-ID": request_id},
        content={
            "erro": "servico_indisponivel",
            "mensagem": "Serviço externo temporariamente indisponível. Tente novamente em instantes.",
            "request_id": request_id,
        },
    )


@app.exception_handler(Exception)
async def tratador_erro_interno(request: Request, exc: Exception):
    """Loga traceback no servidor com request_id e retorna 500 limpo sem vazar detalhes."""
    request_id = _obter_ou_gerar_request_id(request)
    logger.exception(
        "Erro interno não tratado [request_id=%s method=%s path=%s]",
        request_id,
        request.method,
        sanitizar_texto_pii(request.url.path),
        exc_info=exc,
    )
    return JSONResponse(
        status_code=500,
        headers={"X-Request-ID": request_id},
        content={
            "erro": "erro_interno",
            "mensagem": "Ocorreu um erro interno inesperado. Tente novamente em instantes.",
            "request_id": request_id,
        },
    )


def _frontend_spa() -> HTMLResponse:
    dist_index = os.path.join(FRONTEND_DIST_DIR, "index.html")
    if os.path.isfile(dist_index):
        with open(dist_index, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read(), headers=_FRONTEND_HTML_HEADERS)
    return HTMLResponse(content=LANDING_PAGE, headers=_FRONTEND_HTML_HEADERS)


class ConsultaRAGRequest(BaseModel):
    pergunta: str = "Quero um café calmo e aconchegante para um date na Asa Norte"
    top_k: int = 3
    categoria: Optional[str] = None


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    """
    Entrega o frontend React + TypeScript do Qual o Plano? (frontend/dist/index.html).
    Se o cliente pedir explicitamente application/json (ex: curl/testes), retorna JSON.
    """
    accept = request.headers.get("accept", "")
    if "application/json" in accept and "text/html" not in accept:
        return status_api()
    return _frontend_spa()


@app.get("/favicon.ico", include_in_schema=False)
def frontend_favicon():
    if FRONTEND_ASSETS_DIR:
        caminho = os.path.join(FRONTEND_ASSETS_DIR, "logos", "favicon.ico")
        if os.path.isfile(caminho):
            return FileResponse(caminho, media_type="image/x-icon")
    raise HTTPException(status_code=404, detail="favicon.ico não encontrado.")


@app.get("/como-funciona", response_class=HTMLResponse, include_in_schema=False)
@app.get("/teste", response_class=HTMLResponse, include_in_schema=False)
@app.get("/meus-dados", response_class=HTMLResponse, include_in_schema=False)
@app.get("/votacao", response_class=HTMLResponse, include_in_schema=False)
@app.get("/resultado", response_class=HTMLResponse, include_in_schema=False)
@app.get("/criar_sala.html", response_class=HTMLResponse, include_in_schema=False)
@app.get("/meus_dados.html", response_class=HTMLResponse, include_in_schema=False)
@app.get("/home_sala_v2.html", response_class=HTMLResponse, include_in_schema=False)
@app.get("/resultado_role.html", response_class=HTMLResponse, include_in_schema=False)
def frontend_spa_routes():
    return _frontend_spa()


@app.get("/hub", response_class=HTMLResponse)
def hub_tecnico():
    """Rota preservada para o hub técnico anterior com links para RAG, Comparativo e Entregáveis."""
    return HTMLResponse(content=LANDING_PAGE)


@app.get("/rag", response_class=HTMLResponse)
@app.get("/demo", response_class=HTMLResponse)
def demo_interface():
    """Rota direta para a interface web do RAG."""
    return HTMLResponse(content=HTML_PAGE)


@app.get("/comparativo", response_class=HTMLResponse)
@app.get("/comparacao", response_class=HTMLResponse)
def comparativo_interface():
    """Rota da Interface Web de Comparação Lado a Lado: LLM Pura vs. RAG Ancorado (Issue #37)."""
    return HTMLResponse(content=COMPARATIVO_PAGE)


def _coletar_estado_componentes() -> dict:
    """Coleta estado operacional dos componentes sem expor segredos."""
    try:
        langfuse_ok = bool(checar_conexao_langfuse())
    except Exception:
        langfuse_ok = False

    try:
        lugares = carregar_base_oficial_leticia()
        total_lugares = len(lugares)
    except Exception:
        total_lugares = 0

    repositorio = (os.environ.get("ROLES_REPOSITORIO") or "memoria").strip().lower() or "memoria"
    llm_configurada = bool((os.environ.get("OPENROUTER_API_KEY") or "").strip())

    supabase_configurado = bool(
        repositorio == "supabase"
        or os.environ.get("DATABASE_URL")
        or (os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_KEY"))
    )
    supabase_ok = False
    supabase_estado = "nao_configurado"
    if supabase_configurado:
        try:
            from src.db.supabase_client import checar_conexao_supabase

            res_supa = checar_conexao_supabase()
            supabase_ok = bool(
                res_supa.get("conectado") or res_supa.get("supabase_rest_status") == 200
            )
            supabase_estado = "conectado" if supabase_ok else "desconectado"
        except Exception:
            supabase_ok = False
            supabase_estado = "desconectado"

    return {
        "llm_openrouter": "configurada" if llm_configurada else "nao_configurada",
        "llm_openrouter_configurada": llm_configurada,
        "langfuse": "conectado" if langfuse_ok else "desconectado",
        "langfuse_conectado": langfuse_ok,
        "repositorio": repositorio,
        "supabase": supabase_estado,
        "supabase_conectado": supabase_ok,
        "base_lugares": {
            "total": total_lugares,
            "esperado": 93,
            "ok": total_lugares >= 93,
        },
    }


@app.get("/status")
def status_api():
    """Status estruturado em JSON para automações e monitoramento."""
    componentes = _coletar_estado_componentes()
    return {
        "projeto": "Orquestrador de Roles",
        "status": "online",
        "versao": os.environ.get("GIT_SHA", "desconhecido"),
        "ambiente": os.environ.get("ENVIRONMENT", "desenvolvimento"),
        "responsavel_devops": "Maria Eduarda",
        "telemetria_langfuse": componentes["langfuse"],
        "llm_openrouter": componentes["llm_openrouter"],
        "repositorio": componentes["repositorio"],
        "base_lugares": componentes["base_lugares"],
        "componentes": componentes,
        "doc": "/docs",
    }


@app.get("/health")
def health():
    """Health check com estado real dos componentes essenciais."""
    componentes = _coletar_estado_componentes()
    return {
        "status": "healthy",
        "componentes": componentes,
    }


@app.get("/telemetria/status")
def status_telemetria():
    """Verifica se as chaves e a conexao com o Langfuse Cloud estao operacionais."""
    conectado = checar_conexao_langfuse()
    return {
        "langfuse_conectado": conectado,
        "host": os.environ.get("LANGFUSE_BASE_URL", os.environ.get("LANGFUSE_HOST", "https://cloud.langfuse.com")),
        "public_key_configurada": bool(os.environ.get("LANGFUSE_PUBLIC_KEY")),
        "modulo": "ML/LLMOps - Observabilidade",
    }


@app.post("/telemetria/disparar-trace")
def acionar_primeiro_trace():
    """Gera um trace inicial completo no Langfuse Cloud para validar o dashboard."""
    resultado = disparar_primeiro_trace()
    return resultado


@app.post("/rag/buscar")
def buscar_roles(requisicao: ConsultaRAGRequest):
    """
    Executa a busca de roles com telemetria e tracing automatico no Langfuse.
    """
    resultado = simular_recuperacao_rag(
        pergunta_usuario=requisicao.pergunta,
        top_k=requisicao.top_k,
        categoria=requisicao.categoria,
    )
    flush_telemetria()
    return resultado


class ComparativoRequest(BaseModel):
    """Pergunta livre ou id de um caso do golden dataset (com o id, a pergunta pode ficar vazia)."""

    model_config = ConfigDict(extra="forbid")
    pergunta: Optional[str] = None
    id_golden: Optional[str] = None
    raciocinio: Literal["desligado", "low", "medium", "high"] = "desligado"  # vale para os dois modos
    busca: Literal["lexica", "vetorial", "hibrida"] = "lexica"  # só o Modo B


@app.get("/api/comparativo/golden")
def comparativo_golden():
    """Perguntas do golden dataset da semana 3 disponíveis para o comparativo (issue #34)."""
    perguntas = listar_golden()
    return {"total": len(perguntas), "perguntas": perguntas}


@app.post("/api/comparativo/executar")
def comparativo_executar(requisicao: ComparativoRequest):
    """
    Roda a mesma pergunta no Modo A (LLM pura, sem documentos) e no Modo B (RAG sobre a base de 93 lugares,
    com guardrails), lado a lado (issue #34). Com `id_golden`, devolve também o gabarito do caso.
    `raciocinio` liga o raciocínio do modelo nos dois modos; `busca` escolhe a busca do Modo B (por palavras,
    por embeddings `gemini-embedding-001` ou as duas juntas).
    """
    try:
        resultado = executar_comparacao_ab(requisicao.pergunta, requisicao.id_golden,
                                           raciocinio=requisicao.raciocinio, busca=requisicao.busca)
    except ErroComparativo as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    flush_telemetria()
    # O resultado fica guardado no servidor: /avaliar só recebe este id, nunca texto, gabarito ou trace do navegador
    resultado["id_comparativo"] = _guardar_comparativo(resultado)
    return resultado


class AvaliarRequest(BaseModel):
    """Só o id devolvido por `POST /api/comparativo/executar` (o resultado avaliado é o guardado no servidor)."""

    model_config = ConfigDict(extra="forbid")
    id_comparativo: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


TTL_COMPARATIVO_S = 900
MAX_COMPARATIVOS = 200
_COMPARATIVOS: dict[str, dict] = {}
_COMPARATIVOS_LOCK = threading.Lock()


def _guardar_comparativo(resultado: dict) -> str:
    """Guarda o resultado em memória com id aleatório e validade curta; descarta vencidos e excedentes."""
    agora = time.monotonic()
    id_comparativo = secrets.token_urlsafe(16)
    with _COMPARATIVOS_LOCK:
        for chave in [k for k, v in _COMPARATIVOS.items() if v["expira"] <= agora]:
            del _COMPARATIVOS[chave]
        while len(_COMPARATIVOS) >= MAX_COMPARATIVOS:
            del _COMPARATIVOS[next(iter(_COMPARATIVOS))]
        _COMPARATIVOS[id_comparativo] = {
            "dados": dict(resultado),
            "expira": agora + TTL_COMPARATIVO_S,
            "avaliacao": None,
            "trava": threading.Lock(),
        }
    return id_comparativo


@app.post("/api/comparativo/avaliar")
def comparativo_avaliar(requisicao: AvaliarRequest):
    """
    Motor de Avaliação Híbrida da Semana 3 (Issue #36): avalia um comparativo já executado pelo servidor
    (RNF-04 determinístico + LLM-as-a-Judge GLM 5.3 Flash, ADR 0014) e grava as notas no trace dele no Langfuse.
    A avaliação é feita uma única vez por id: repetir a chamada devolve o mesmo resultado, sem novo custo.
    """
    with _COMPARATIVOS_LOCK:
        entrada = _COMPARATIVOS.get(requisicao.id_comparativo)
        if entrada and entrada["expira"] <= time.monotonic():
            del _COMPARATIVOS[requisicao.id_comparativo]
            entrada = None
    if entrada is None:
        raise HTTPException(status_code=404, detail="Comparativo não encontrado ou expirado. Execute-o de novo.")

    with entrada["trava"]:
        if entrada["avaliacao"] is None:
            dados = entrada["dados"]
            try:
                from src.telemetria.evals_semana3 import avaliar_par_comparativo

                # O trace vem do resultado gerado pelo servidor, não do navegador
                trace_url = ((dados.get("modo_b_rag") or {}).get("trace_url") or "").rstrip("/")
                trace_id = trace_url.rsplit("/", 1)[-1] if "/traces/" in trace_url else None
                entrada["avaliacao"] = avaliar_par_comparativo(
                    dados, registrar_langfuse=bool(trace_id), trace_id=trace_id)
                flush_telemetria()
            except ErroComparativo as e:
                raise HTTPException(status_code=e.status, detail=str(e))
            except Exception:
                logger.exception("Falha ao avaliar o comparativo %s", requisicao.id_comparativo)
                raise HTTPException(status_code=500, detail="Falha ao avaliar o comparativo.")
        return {"comparativo": entrada["dados"], "avaliacao": entrada["avaliacao"]}


@app.get("/entregaveis", response_class=HTMLResponse)
def entregaveis_hub():
    """
    Central Interativa de Entregáveis (Semana 02):
    Permite aos monitores/avaliadores explorar relatórios, dados auditados 2FA,
    embeddings 3072d e código diretamente no navegador.
    """
    return HTMLResponse(content=ENTREGAVEIS_PAGE)


@app.get("/visualizar/relatorio-pdf")
def visualizar_relatorio_pdf():
    """Visualização inline do Relatório Técnico diretamente no navegador (sem forçar download)."""
    pdf_path = os.path.join(BASE_DIR, "docs/entregas/semana-02/RELATORIO_TECNICO_RAG_GRUPO7.pdf")
    if not os.path.isfile(pdf_path):
        raise HTTPException(status_code=404, detail="Relatório PDF não encontrado.")
    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        content_disposition_type="inline",
    )


@app.get("/download/relatorio-pdf")
def download_relatorio_pdf():
    """Download do Relatório Técnico Oficial de RAG (PDF)."""
    pdf_path = os.path.join(BASE_DIR, "docs/entregas/semana-02/RELATORIO_TECNICO_RAG_GRUPO7.pdf")
    if not os.path.isfile(pdf_path):
        raise HTTPException(status_code=404, detail="Relatório PDF não encontrado.")
    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        filename="RELATORIO_TECNICO_RAG_GRUPO7.pdf",
    )


def _primeiro_arquivo(*caminhos: str) -> Optional[str]:
    """Retorna o primeiro caminho existente na lista de candidatos (relativos a BASE_DIR ou absolutos)."""
    for caminho in caminhos:
        absoluto = caminho if os.path.isabs(caminho) else os.path.join(BASE_DIR, caminho)
        if os.path.isfile(absoluto):
            return absoluto
    return None


@app.get("/visualizar/relatorio-semana3-pdf")
def visualizar_relatorio_semana3_pdf():
    """Visualização inline do Relatório Técnico da Semana 03 diretamente no navegador."""
    pdf_path = _primeiro_arquivo(
        "docs/entregas/semana-03/RELATORIO_TECNICO_SEMANA_03.pdf",
        "docs/entregas/semana-03/RELATORIO_TECNICO_LLM_VS_RAG_GRUPO7.pdf",
    )
    if not pdf_path:
        raise HTTPException(status_code=404, detail="Relatório Técnico da Semana 03 ainda não disponível.")
    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        content_disposition_type="inline",
    )


@app.get("/download/relatorio-semana3-pdf")
def download_relatorio_semana3_pdf():
    """Download do Relatório Técnico Oficial da Semana 03 (PDF)."""
    pdf_path = _primeiro_arquivo(
        "docs/entregas/semana-03/RELATORIO_TECNICO_SEMANA_03.pdf",
        "docs/entregas/semana-03/RELATORIO_TECNICO_LLM_VS_RAG_GRUPO7.pdf",
    )
    if not pdf_path:
        raise HTTPException(status_code=404, detail="Relatório Técnico da Semana 03 ainda não disponível.")
    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        filename="RELATORIO_TECNICO_SEMANA_03.pdf",
    )


@app.get("/download/entregavel-semana3-zip")
def download_entregavel_semana3_zip():
    """Download do Pacote ZIP Completo de Entregáveis da Semana 03."""
    zip_path = _primeiro_arquivo(
        "docs/entregas/semana-03/Entregavel_Grupo7_Semana_03.zip",
        "docs/entregas/semana-03/Entregavel_Grupo7_Comparacao_LLM_RAG.zip",
    )
    if not zip_path:
        raise HTTPException(status_code=404, detail="Pacote ZIP da Semana 03 ainda não disponível.")
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename="Entregavel_Grupo7_Semana_03.zip",
    )


@app.get("/download/entregavel-zip")
def download_entregavel_zip():
    """Download do Pacote ZIP Completo de Entregáveis da Semana 02."""
    zip_path = os.path.join(BASE_DIR, "docs/entregas/semana-02/Entregavel_Grupo7_Base_Conhecimento_e_RAG.zip")
    if not os.path.isfile(zip_path):
        raise HTTPException(status_code=404, detail="Pacote ZIP não encontrado.")
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename="Entregavel_Grupo7_Base_Conhecimento_e_RAG.zip",
    )


@app.get("/api/entregaveis/arquivo")
def api_entregavel_arquivo(caminho: str = Query(..., description="Caminho relativo do arquivo")):
    """
    Entrega o conteúdo de arquivos de entrega de forma segura (somente leitura
    em diretórios permitidos: docs, data, src/rag).
    """
    caminho_limpo = os.path.normpath(caminho).replace("\\", "/")
    if caminho_limpo.startswith("/"):
        caminho_limpo = caminho_limpo.lstrip("/")

    permitidos = ("docs/", "data/", "src/rag/")
    if not any(caminho_limpo.startswith(p) for p in permitidos) or ".." in caminho_limpo:
        raise HTTPException(status_code=403, detail="Acesso não autorizado a este caminho.")

    caminho_absoluto = os.path.join(BASE_DIR, caminho_limpo)
    if not os.path.isfile(caminho_absoluto):
        raise HTTPException(status_code=404, detail=f"Arquivo {caminho_limpo} não encontrado.")

    tamanho = os.path.getsize(caminho_absoluto)
    ext = os.path.splitext(caminho_absoluto)[1].lower()

    try:
        with open(caminho_absoluto, "r", encoding="utf-8", errors="replace") as f:
            conteudo = f.read()
        return JSONResponse({
            "caminho": caminho_limpo,
            "tipo": ext.lstrip("."),
            "tamanho": tamanho,
            "conteudo": conteudo,
        })
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/entregaveis/dados")
def api_entregavel_dados(colecao: str = Query("aprovados", description="aprovados, quarentena, vetores, golden_semana3 ou benchmark_semana3")):
    """
    Retorna coleções estruturadas para tabelas interativas na Central de Entregáveis.
    """
    if colecao == "aprovados":
        path = os.path.join(BASE_DIR, "data/banco_aprovado_2fa.json")
    elif colecao == "quarentena":
        path = os.path.join(BASE_DIR, "data/fila_quarentena_2fa.json")
    elif colecao == "vetores":
        path = os.path.join(BASE_DIR, "data/banco_vetorial_embeddings.json")
    elif colecao == "golden_semana3":
        path = os.path.join(BASE_DIR, "data/golden_dataset_semana3.json")
    elif colecao == "benchmark_semana3":
        path = os.path.join(BASE_DIR, "data/resultados_benchmark_semana3.json")
    else:
        raise HTTPException(
            status_code=400,
            detail="Coleção inválida. Use: aprovados, quarentena, vetores, golden_semana3 ou benchmark_semana3."
        )

    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Arquivo de dados não encontrado.")

    try:
        with open(path, "r", encoding="utf-8") as f:
            dados = json.load(f)

        if colecao == "vetores":
            # Retorna resumo leve dos vetores (preview dos primeiros 5 floats de cada vetor de 3072)
            amostra = []
            for d in dados:
                vetor = d.get("embedding_vector") or []
                amostra.append({
                    "id": d.get("id"),
                    "nome": d.get("nome"),
                    "regiao_administrativa": d.get("regiao_administrativa"),
                    "tipo_de_role": d.get("tipo_de_role"),
                    "documento_indexado": d.get("documento_indexado"),
                    "modelo_embedding": d.get("modelo_embedding", "text-embedding-3-large"),
                    "dimensoes_vetor": d.get("dimensoes_vetor", 3072),
                    "vetor_preview": vetor[:5],
                })
            return JSONResponse({"total": len(amostra), "dados": amostra})

        return JSONResponse({"total": len(dados), "dados": dados})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

