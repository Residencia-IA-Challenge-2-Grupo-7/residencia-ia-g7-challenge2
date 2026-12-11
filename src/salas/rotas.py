"""Rotas da API das salas (guia oficial, Telas 1 a 4), montadas em `src/main.py` sob `/api/salas`.

Autenticação leve: criar a sala devolve o `token_organizador`; entrar devolve o `token` do participante.
Os dois vão no cabeçalho `X-Token` das rotas que pedem. Nenhum token vai na URL (ficaria nos logs).

| Método e rota                                                              | Quem                   | Tela |
|----------------------------------------------------------------------------|------------------------|------|
| `POST /api/salas`                                                          | qualquer um            | 1    |
| `GET  /api/salas/{codigo}`                                                 | qualquer um            | 3    |
| `POST /api/salas/{codigo}/participantes`                                   | quem tem o link        | 2    |
| `PUT  /api/salas/{codigo}/participantes/{id}`                              | o participante         | 2    |
| `POST /api/salas/{codigo}/participantes/{id}/confirmar`                    | o participante         | 2    |
| `GET  /api/salas/{codigo}/participantes/{id}`                              | o participante         | 2 e 3 |
| `DELETE /api/salas/{codigo}/participantes/{id}`                            | o participante (sair) ou o organizador (remover outro) | 3 |
| `DELETE /api/salas/{codigo}`                                               | o organizador          | 1 e 3 |
| `PUT  /api/salas/{codigo}/participantes-esperados`                         | o organizador          | 1 e 3 |
| `POST /api/salas/{codigo}/gerar-sugestoes`                                 | o organizador (ou automático ao completar) | 3    |
| `POST /api/salas/{codigo}/votar`                                           | o participante         | 3    |
| `POST /api/salas/{codigo}/fechar-votacao`                                  | o organizador          | 3    |
| `POST /api/salas/{codigo}/despesas`                                        | pagador ou organizador | 4    |
| `GET  /api/salas/{codigo}/despesas`                                        | participante/organizador | 4  |
| `GET  /api/salas/{codigo}/despesas/{despesa_id}`                           | participante/organizador | 4  |
| `GET  /api/salas/{codigo}/despesas/{despesa_id}/pix`                       | o devedor              | 4    |
| `POST /api/salas/{codigo}/despesas/{despesa_id}/rateios/{devedor_id}/pagar`| pagador ou organizador | 4    |
| `POST /api/salas/{codigo}/pos-role/feedback`                               | participante ou conta  | 4    |
| `POST /api/salas/{codigo}/pos-role/feedback/confirmar`                     | participante ou conta  | 4    |
"""
from __future__ import annotations

import logging
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.orquestracao.contratos import ItemPreferencia, ItemRestricao
from src.rate_limit import limitador_pos_role, limitador_remocao_sala, verificar_rate_limit
from src.salas.gerenciador_salas import ErroSala, GerenciadorSalas, chave_usuario_auth
from src.telemetria.telemetria import flush_telemetria

logger = logging.getLogger("orquestrador.salas.rotas")

router = APIRouter(prefix="/api/salas", tags=["Salas"])
_gerenciador: GerenciadorSalas | None = None


def obter_gerenciador() -> GerenciadorSalas:
    global _gerenciador
    if _gerenciador is None:
        _gerenciador = GerenciadorSalas()
    return _gerenciador


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CriarSala(_Base):
    nome_role: str = Field(min_length=1, max_length=80, examples=["Aniversário da Galera"])
    organizador: str = Field(min_length=1, max_length=40, examples=["Rafaela"])
    maior_de_idade: bool = Field(description="Declaração de que tem 18 anos ou mais (RF-01)")
    participantes_esperados: int | None = Field(
        default=None, ge=2, le=20,
        description=(
            "Quantas pessoas vão participar (incluindo o organizador); com ele definido, as sugestões "
            "são geradas automaticamente quando essas pessoas confirmarem. Vazio = sem disparo "
            "automático (geração manual pelo organizador)"
        ),
        examples=[4],
    )


class DefinirParticipantesEsperados(_Base):
    quantidade: int = Field(ge=2, le=20, description="Novo número esperado de pessoas na sala", examples=[6])


class Campos(_Base):
    origem: str = Field("", max_length=200, description="De onde você vai sair no DF?",
                        examples=["Águas Claras perto da estação"])
    horarios: str = Field("", max_length=300, description="Quais dias e horários você pode?",
                          examples=["Sexta depois das 19h ou sábado à tarde"])
    teto: str = Field("", max_length=40, description="Qual seu limite máximo de gasto em R$? (secreto)",
                      examples=["60"])
    preferencias: str = Field("", max_length=300, description="O que você anima fazer e como vai?",
                              examples=["Barzinho ou café calmo, sou vegetariana, vou de metrô/Uber"])


class Entrar(Campos):
    nome: str = Field(min_length=1, max_length=40, examples=["Bia"])
    maior_de_idade: bool


class Votar(_Base):
    participante_id: str
    opcoes: list[str] = Field(min_length=1, max_length=4, examples=[["A", "C"]])


def _rejeitar_bool_monetario(v):
    if isinstance(v, bool):
        raise ValueError("O valor monetário não pode ser booleano.")
    return v


class ItemDespesaReq(_Base):
    descricao: str = Field("", max_length=80, examples=["Chope"])
    valor: Decimal | str | int | float = Field(examples=["60.00"])
    excluidos: list[str] = Field(default_factory=list, max_length=20)
    consumidores: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("valor", mode="before")
    @classmethod
    def _validar_valor(cls, v):
        return _rejeitar_bool_monetario(v)


class LancarDespesa(_Base):
    valor_total_rs: Decimal | str | int | float = Field(examples=["200.00"])
    chave_pix: str = Field(min_length=1, max_length=120, examples=["rafaela@email.com"])
    tipo_chave_pix: Literal["cpf", "cnpj", "email", "telefone", "aleatoria", "evp"] | None = Field(
        default=None, examples=["email"]
    )
    pagador_participante_id: str | None = Field(default=None, max_length=64)
    participantes_presentes: list[str] | None = Field(default=None, max_length=20)
    itens: list[ItemDespesaReq] = Field(default_factory=list, max_length=50)
    descricao: str = Field("", max_length=80, examples=["Conta do bar"])
    cidade_pix: str = Field("Brasilia", max_length=40, examples=["Brasilia"])

    @field_validator("valor_total_rs", mode="before")
    @classmethod
    def _validar_valor_total(cls, v):
        return _rejeitar_bool_monetario(v)


class FeedbackPosRoleReq(_Base):
    comentario: str = Field(
        min_length=1,
        max_length=600,
        examples=["O lugar era ótimo, mas a música alta atrapalhou. Da próxima vou de metrô."],
    )


class ConfirmarFeedbackPosRoleReq(_Base):
    # Opt-in granular (issue #194): as listas são a seleção da revisão — só os
    # itens presentes aqui são gravados; os desmarcados ficam de fora do payload
    # e nunca chegam a `gravar_no_log`. Lista vazia = nada salvo.
    preferencias: list[ItemPreferencia] = Field(default_factory=list, max_length=20)
    restricoes: list[ItemRestricao] = Field(default_factory=list, max_length=10)
    frase_de_confirmacao: str = Field("", max_length=400)


def _erro(e: ErroSala) -> HTTPException:
    return HTTPException(status_code=e.status, detail={"mensagem": e.mensagem, **e.extra})


def _resolver_auth_pos_role(
    x_auth_token: str | None,
    codigo: str,
    *,
    opcional: bool = False,
) -> tuple[str | None, bool]:
    """Resolve `(usuario_chave_auth, vinculado_na_conta)` via `X-Auth-Token` (`/api/auth`)."""
    if not x_auth_token:
        return None, False
    from src.auth.rotas import obter_auth

    auth = obter_auth()
    try:
        usuario = auth.autenticar(x_auth_token)
    except HTTPException:
        if opcional:
            return None, False
        raise
    cod = (codigo or "").strip().upper()
    salas = auth.salas_do_usuario(usuario.id, limite=None)
    vinculado = any((item.get("codigo") or "").strip().upper() == cod for item in salas)
    return chave_usuario_auth(usuario.id), vinculado


def _resolver_usuario_chave_auth(x_auth_token: str | None, *, opcional: bool = False) -> str | None:
    """Resolve a chave pseudonimizada do usuário autenticado via `X-Auth-Token` (`/api/auth`)."""
    if not x_auth_token:
        return None
    from src.auth.rotas import obter_auth

    try:
        usuario = obter_auth().autenticar(x_auth_token)
    except HTTPException:
        if opcional:
            return None
        raise
    return chave_usuario_auth(usuario.id)


def _apagar_vinculos_conta_sala(codigo: str) -> None:
    """Apaga os vínculos `usuario_salas` da sala apagada (issue #216), best-effort.

    A sala já saiu do repositório de salas quando esta é chamada; se o repositório de
    contas estiver fora do ar, os vínculos órfãos são ignorados na hidratação das
    listas (`_hidratar_salas`) e a limpeza pode ser refeita. No Supabase os vínculos
    já saíram junto com a sala; esta chamada é idempotente (zero linhas nesse caso).
    """
    try:
        from src.auth.rotas import obter_auth

        obter_auth().apagar_vinculos_sala(codigo)
    except Exception as erro:  # noqa: BLE001 - best-effort: sucesso da sala não depende disto
        logger.warning("Limpeza de vínculos da sala apagada falhou (%s).", type(erro).__name__)


def _desvincular_conta_sala_opcional(x_auth_token: str | None, codigo: str) -> None:
    """Desliga a sala da conta da sessão, se houver `X-Auth-Token` válido (sair, issue #216).

    Opcional de propósito: a credencial da operação é o `X-Token` da sala; sessão de
    conta ausente ou expirada não pode bloquear quem está saindo.
    """
    if not x_auth_token:
        return
    try:
        from src.auth.rotas import obter_auth

        obter_auth().desvincular_sala(x_auth_token, codigo)
    except Exception as erro:  # noqa: BLE001 - best-effort, ver `_apagar_vinculos_conta_sala`
        logger.warning("Desvínculo da conta ao sair da sala falhou (%s).", type(erro).__name__)


@router.post("", status_code=201)
def criar_sala(req: CriarSala, tarefas: BackgroundTasks, g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 1: cria a sala e devolve o link de convite e o token do organizador (guarde-o).

    Depois de responder, apaga as salas vencidas há mais de 30 dias (ADR 0008), no máximo uma vez por hora.
    """
    try:
        sala, token = g.criar_sala(
            req.nome_role, req.organizador, req.maior_de_idade,
            participantes_esperados=req.participantes_esperados,
        )
    except ErroSala as e:
        raise _erro(e)
    tarefas.add_task(g.expurgar_se_preciso)
    return {"codigo": sala.codigo, "link_convite": f"/?codigo={sala.codigo}", "token_organizador": token,
            "sala": g.painel(sala.codigo)}


@router.get("/{codigo}")
def painel(codigo: str, g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 3: o que todo o grupo vê (sem teto, origem nem horários de ninguém)."""
    try:
        return g.painel(codigo)
    except ErroSala as e:
        raise _erro(e)


@router.delete("/{codigo}")
def apagar_sala(codigo: str, request: Request, x_token: str | None = Header(None),
                g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Telas 1 e 3: só o organizador apaga a sala inteira (issue #216), com rate-limit.

    Apaga também os vínculos em `usuario_salas`; despesas/rateios vão junto pela
    cascata da sala e o log pessoal da conta não é tocado (memória entre salas).
    """
    verificar_rate_limit(limitador_remocao_sala, request, escopo="apagar_sala")
    try:
        resultado = g.apagar_sala(codigo, x_token)
    except ErroSala as e:
        raise _erro(e)
    _apagar_vinculos_conta_sala(resultado["codigo"])
    return resultado


@router.post("/{codigo}/participantes", status_code=201)
def entrar(
    codigo: str,
    req: Entrar,
    x_auth_token: str | None = Header(None),
    g: GerenciadorSalas = Depends(obter_gerenciador),
):
    """Tela 2: recebe os 4 campos, interpreta e devolve o resumo para a pessoa confirmar em segredo."""
    usuario_chave = _resolver_usuario_chave_auth(x_auth_token, opcional=True)
    try:
        p, token = g.entrar(
            codigo, req.nome, req.maior_de_idade, req.origem, req.horarios, req.teto,
            req.preferencias, usuario_chave=usuario_chave,
        )
    except ErroSala as e:
        raise _erro(e)
    return {"participante_id": p.id, "token": token, "confirmado": False, "perfil": p.perfil.para_dono()}


@router.put("/{codigo}/participantes/{pid}")
def corrigir(codigo: str, pid: str, req: Campos, x_token: str | None = Header(None),
             g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 2: reenvia os 4 campos (quando o resumo saiu errado ou havia pergunta pendente)."""
    try:
        p = g.corrigir(codigo, pid, x_token, req.origem, req.horarios, req.teto, req.preferencias)
    except ErroSala as e:
        raise _erro(e)
    return {"participante_id": p.id, "confirmado": False, "perfil": p.perfil.para_dono()}


@router.post("/{codigo}/participantes/{pid}/confirmar")
def confirmar(codigo: str, pid: str, tarefas: BackgroundTasks,
              x_token: str | None = Header(None),
              g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 2: botão "Confirmar em Segredo".

    Se esta confirmação atinge o número esperado de pessoas da sala, agenda a geração
    automática das sugestões — sem esperar o organizador clicar. Sem esperado definido,
    não há disparo automático (a geração é manual pelo organizador na Tela 3).
    """
    try:
        g.confirmar(codigo, pid, x_token)
        if g.deve_gerar_automatico(codigo):
            tarefas.add_task(g.gerar_automatico_se_completo, codigo)
        return {"participante_id": pid, "confirmado": True, "sala": g.painel(codigo)}
    except ErroSala as e:
        raise _erro(e)


@router.put("/{codigo}/participantes-esperados")
def definir_participantes_esperados(codigo: str, req: DefinirParticipantesEsperados,
                                    tarefas: BackgroundTasks,
                                    x_token: str | None = Header(None),
                                    g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Telas 1 e 3: o criador define ou aumenta quantas pessoas vão participar.

    Se o novo número já estiver completo, agenda a geração automática das sugestões.
    """
    try:
        painel = g.definir_participantes_esperados(codigo, x_token, req.quantidade)
        if g.deve_gerar_automatico(codigo):
            tarefas.add_task(g.gerar_automatico_se_completo, codigo)
        return painel
    except ErroSala as e:
        raise _erro(e)


@router.get("/{codigo}/participantes/{pid}")
def minha_visao(codigo: str, pid: str, x_token: str | None = Header(None),
                g: GerenciadorSalas = Depends(obter_gerenciador)):
    """O próprio perfil (com o teto) e o próprio custo e tempo em cada cartão. Só para o dono."""
    try:
        return g.visao_do_participante(codigo, pid, x_token)
    except ErroSala as e:
        raise _erro(e)


@router.delete("/{codigo}/participantes/{pid}")
def remover_participante(codigo: str, pid: str, request: Request,
                         x_token: str | None = Header(None),
                         x_auth_token: str | None = Header(None),
                         g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 3: sair da sala com o token do próprio participante ou ser removido pelo organizador.

    Com rate-limit; o organizador não se remove por esta rota (apagar a sala é o
    caminho) e, em votação, a remoção descarta sugestões/votos e volta para coleta
    (ver `GerenciadorSalas.remover_participante`). Se quem saiu estava com a conta
    logada (`X-Auth-Token`), o vínculo da conta com a sala também é desligado; a
    remoção de outro pelo organizador não identifica a conta do removido, então o
    vínculo dele só deixa de ser hidratado quando a sala é apagada.
    """
    verificar_rate_limit(limitador_remocao_sala, request, escopo="remover_participante")
    try:
        resultado = g.remover_participante(codigo, pid, x_token)
    except ErroSala as e:
        raise _erro(e)
    if resultado.get("saiu"):
        _desvincular_conta_sala_opcional(x_auth_token, codigo)
    return resultado


@router.post("/{codigo}/gerar-sugestoes")
def gerar_sugestoes(codigo: str, x_token: str | None = Header(None),
                    g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 3: cruza horários, aplica o teto do grupo e o deslocamento e devolve 3 a 4 cartões.

    Manual (organizador) ou regeneração: a primeira geração é automática quando todos
    confirmam (ver `confirmar`). Se nenhum lugar atender, o painel traz `motivo_sem_sugestoes`.
    """
    try:
        return g.gerar_sugestoes(codigo, x_token)
    except ErroSala as e:
        raise _erro(e)
    finally:
        flush_telemetria()


@router.post("/{codigo}/votar")
def votar(codigo: str, req: Votar, x_token: str | None = Header(None),
          g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 3: votação múltipla. Quando todos os confirmados votam, a votação fecha sozinha."""
    try:
        return g.votar(codigo, req.participante_id, x_token, req.opcoes)
    except ErroSala as e:
        raise _erro(e)


@router.post("/{codigo}/fechar-votacao")
def fechar_votacao(codigo: str, x_token: str | None = Header(None),
                   g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 3: o organizador fecha a votação sem esperar quem não votou (RF-25)."""
    try:
        return g.fechar_votacao(codigo, x_token)
    except ErroSala as e:
        raise _erro(e)
    finally:
        flush_telemetria()


@router.post("/{codigo}/despesas", status_code=201)
def lancar_despesa(codigo: str, req: LancarDespesa, x_token: str | None = Header(None),
                   g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 4 (pós-rolê): lança uma despesa, calcula rateio em Decimal/Fraction e valida a chave Pix."""
    try:
        return g.lancar_despesa(
            codigo,
            x_token,
            valor_total_rs=req.valor_total_rs,
            chave_pix=req.chave_pix,
            tipo_chave_pix=req.tipo_chave_pix,
            pagador_participante_id=req.pagador_participante_id,
            participantes_presentes=req.participantes_presentes,
            itens=[i.model_dump() for i in req.itens],
            descricao=req.descricao,
            cidade_pix=req.cidade_pix,
        )
    except ErroSala as e:
        raise _erro(e)


@router.get("/{codigo}/despesas")
def listar_despesas(codigo: str, x_token: str | None = Header(None),
                    g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 4 (pós-rolê): lista despesas com sigilo por ator (rateios para pagador/org; meu_rateio+Pix para devedor)."""
    try:
        return g.listar_despesas(codigo, x_token)
    except ErroSala as e:
        raise _erro(e)


@router.get("/{codigo}/despesas/{despesa_id}")
def obter_despesa(codigo: str, despesa_id: str, x_token: str | None = Header(None),
                  g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 4 (pós-rolê): consulta uma despesa específica respeitando sigilo por ator."""
    try:
        return g.obter_despesa(codigo, despesa_id, x_token)
    except ErroSala as e:
        raise _erro(e)


@router.get("/{codigo}/despesas/{despesa_id}/pix")
def obter_pix_despesa(codigo: str, despesa_id: str, x_token: str | None = Header(None),
                      g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 4 (pós-rolê): devolve o código Pix BR Code estático (CRC16) exclusivo do devedor autenticado."""
    try:
        return g.obter_pix_despesa(codigo, despesa_id, x_token)
    except ErroSala as e:
        raise _erro(e)


@router.post("/{codigo}/despesas/{despesa_id}/rateios/{devedor_id}/pagar")
def dar_baixa_rateio(codigo: str, despesa_id: str, devedor_id: str, x_token: str | None = Header(None),
                     g: GerenciadorSalas = Depends(obter_gerenciador)):
    """Tela 4 (pós-rolê): pagador ou organizador marca o rateio individual de um devedor como pago (RF-34)."""
    try:
        return g.dar_baixa_rateio(codigo, despesa_id, devedor_id, x_token)
    except ErroSala as e:
        raise _erro(e)


@router.post("/{codigo}/pos-role/feedback")
def propor_feedback_pos_role(
    codigo: str,
    req: FeedbackPosRoleReq,
    request: Request,
    x_token: str | None = Header(None),
    x_auth_token: str | None = Header(None),
    g: GerenciadorSalas = Depends(obter_gerenciador),
):
    """Tela 4 (pós-rolê): analisa o comentário com o Agente Pessoal e devolve proposta para revisão (sem gravar)."""
    verificar_rate_limit(limitador_pos_role, request, escopo="pos_role_feedback")
    usuario_chave_auth, usuario_vinculado_auth = _resolver_auth_pos_role(
        x_auth_token, codigo, opcional=bool(x_token)
    )
    try:
        return g.propor_feedback_pos_role(
            codigo,
            req.comentario,
            token=x_token,
            usuario_chave_auth=usuario_chave_auth,
            usuario_vinculado_auth=usuario_vinculado_auth,
        )
    except ErroSala as e:
        raise _erro(e)
    finally:
        flush_telemetria()


@router.post("/{codigo}/pos-role/feedback/confirmar")
def confirmar_feedback_pos_role(
    codigo: str,
    req: ConfirmarFeedbackPosRoleReq,
    request: Request,
    x_token: str | None = Header(None),
    x_auth_token: str | None = Header(None),
    g: GerenciadorSalas = Depends(obter_gerenciador),
):
    """Tela 4 (pós-rolê): grava no log pessoal apenas os itens explicitamente confirmados pelo usuário (opt-in)."""
    verificar_rate_limit(limitador_pos_role, request, escopo="pos_role_confirmar")
    usuario_chave_auth, usuario_vinculado_auth = _resolver_auth_pos_role(
        x_auth_token, codigo, opcional=bool(x_token)
    )
    try:
        return g.confirmar_feedback_pos_role(
            codigo,
            req.preferencias,
            req.restricoes,
            token=x_token,
            usuario_chave_auth=usuario_chave_auth,
            usuario_vinculado_auth=usuario_vinculado_auth,
            frase_de_confirmacao=req.frase_de_confirmacao,
        )
    except ErroSala as e:
        raise _erro(e)
