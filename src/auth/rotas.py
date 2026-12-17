"""Rotas de cadastro, login, perfil e vínculo de salas do usuário (`/api/auth`).

Senhas usam PBKDF2-HMAC-SHA256 com salt aleatório por usuário (nunca em texto puro), em `src/auth/senhas.py`.
Sessões usam `secrets.token_urlsafe(24)` enviado no cabeçalho `X-Auth-Token` (nunca na URL), valem
`AUTH_SESSAO_DIAS` dias (padrão 7, issue #195) contados do login, inclusive as abertas quando o prazo era maior,
e o logout as revoga.
Onde tudo fica guardado segue o mesmo interruptor das salas: `ROLES_REPOSITORIO=memoria` (padrão) ou `supabase`.
Convidados continuam podendo entrar em qualquer sala por código sem criar conta.
Vincular uma sala como `organizador` exige também o `X-Token` de organizador daquela sala (issue #131).
O armazenamento fica em `src/auth/repositorio.py` (issue #117).
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from src.auth import senhas
from src.auth.repositorio import (
    BAIRRO_PADRAO,
    LIMITE_SALAS_VINCULADAS,
    PAPEL_ORGANIZADOR,
    TRANSPORTE_PADRAO,
    EmailJaCadastrado,
    RepositorioAuth,
    RepositorioAuthMemoria,
    Sessao,
    Usuario,
)
from src.demo_seed import DEMO_EMAIL, garantir_ambiente_demo, modo_demo_ativo
from src.rate_limit import limitador_cadastro, limitador_login, verificar_rate_limit
from src.salas.gerenciador_salas import ErroSala, GerenciadorSalas
from src.salas.rotas import obter_gerenciador

router = APIRouter(prefix="/api/auth", tags=["Autenticação"])
logger = logging.getLogger(__name__)

_RE_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


DIAS_SESSAO_PADRAO = 7  # era 30 até a issue #195
# Mínimo para senhas novas (OWASP, issue #195). Só o cadastro confere: contas antigas com 6 ou 7 caracteres
# continuam entrando. Se mudar, mude também SENHA_MINIMA em frontend/src/pages/AuthPage.tsx.
SENHA_MINIMA = 8


def _dias_sessao_do_ambiente() -> int:
    """`AUTH_SESSAO_DIAS` do ambiente. Valor inválido derruba a subida da API, em vez de valer em silêncio."""
    bruto = os.environ.get("AUTH_SESSAO_DIAS", "").strip()
    if not bruto:
        return DIAS_SESSAO_PADRAO
    try:
        dias = int(bruto)
    except ValueError:
        raise RuntimeError(f"AUTH_SESSAO_DIAS precisa ser um número inteiro de dias, veio {bruto!r}.") from None
    if dias <= 0:
        raise RuntimeError(f"AUTH_SESSAO_DIAS precisa ser maior que zero, veio {dias}.")
    return dias


def _agora_utc() -> datetime:
    return datetime.now(timezone.utc)


class GerenciadorAuth:
    """Regras de conta e sessão. Valida, gera hashes e escolhe o erro HTTP; quem guarda é o repositório.

    `relogio` existe para os testes andarem no tempo sem esperar: em produção é a hora atual em UTC.
    """

    def __init__(
        self,
        repositorio: RepositorioAuth | None = None,
        *,
        dias_sessao: int | None = None,
        relogio: Callable[[], datetime] = _agora_utc,
    ) -> None:
        if dias_sessao is not None and dias_sessao <= 0:
            raise ValueError("dias_sessao precisa ser maior que zero.")
        self._repo = repositorio or RepositorioAuthMemoria()
        self._dias_sessao = dias_sessao if dias_sessao is not None else _dias_sessao_do_ambiente()
        self._relogio = relogio

    def _abrir_sessao(self, usuario_id: str) -> str:
        token = secrets.token_urlsafe(24)
        agora = self._relogio()
        sessao = Sessao(usuario_id=usuario_id, criada_em=agora, expira_em=agora + timedelta(days=self._dias_sessao))
        self._repo.criar_sessao(_token_hash(token), sessao)
        return token

    def cadastrar(
        self,
        nome: str,
        email: str,
        senha: str,
        maior_de_idade: bool,
        bairro_padrao: str = "",
        transporte_padrao: str = "",
    ) -> tuple[Usuario, str]:
        if not maior_de_idade:
            raise HTTPException(
                status_code=403,
                detail={"mensagem": "O Orquestrador de Rolês é exclusivo para maiores de 18 anos."},
            )
        nome_limpo = " ".join((nome or "").split())
        if not 1 <= len(nome_limpo) <= 60:
            raise HTTPException(status_code=422, detail={"mensagem": "Informe um nome com 1 a 60 caracteres."})
        email_limpo = (email or "").strip().lower()
        if not _RE_EMAIL.match(email_limpo):
            raise HTTPException(status_code=422, detail={"mensagem": "Digite um e-mail válido."})
        if len(senha or "") < SENHA_MINIMA:
            raise HTTPException(
                status_code=422,
                detail={"mensagem": f"A senha precisa ter pelo menos {SENHA_MINIMA} caracteres."},
            )

        usuario = Usuario(
            id=str(uuid.uuid4()),  # a coluna usuarios.id é UUID no Postgres
            nome=nome_limpo,
            email=email_limpo,
            senha_hash=senhas.hash_para_gravar(senha),
            bairro_padrao=(bairro_padrao or "").strip() or BAIRRO_PADRAO,
            transporte_padrao=(transporte_padrao or "").strip() or TRANSPORTE_PADRAO,
        )
        try:
            self._repo.criar_usuario(usuario)
        except EmailJaCadastrado:
            raise HTTPException(
                status_code=409,
                detail={"mensagem": "Já existe uma conta com este e-mail. Tente entrar."},
            ) from None
        return usuario, self._abrir_sessao(usuario.id)

    def login(self, email: str, senha: str) -> tuple[Usuario, str]:
        email_limpo = (email or "").strip().lower()
        usuario = self._repo.obter_por_email(email_limpo)
        tem_senha = usuario is not None and bool(usuario.senha_hash)
        # Sem conta (ou conta sem senha), confere contra um hash fictício do mesmo custo: a resposta leva o mesmo
        # tempo de uma senha errada, e o tempo não revela quais e-mails têm conta.
        guardado = usuario.senha_hash if tem_senha else senhas.hash_ficticio()
        if not senhas.confere(senha or "", guardado) or not tem_senha:
            raise HTTPException(status_code=401, detail={"mensagem": "E-mail ou senha incorretos."})
        self._refazer_hash_se_preciso(usuario, senha)
        # Cada login varre as sessões vencidas ou revogadas de todos (LGPD); com o índice em expira_em é barato.
        self._repo.apagar_sessoes_encerradas(self._relogio())
        return usuario, self._abrir_sessao(usuario.id)

    def _refazer_hash_se_preciso(self, usuario: Usuario, senha: str) -> None:
        """Hash legado ou abaixo do custo atual vira um hash novo, agora que temos a senha em mãos (issue #195).

        Falhar aqui não pode impedir o login: a senha já conferiu, o hash antigo continua valendo e a migração
        tenta de novo no próximo login.
        """
        if not senhas.precisa_refazer(usuario.senha_hash):
            return
        novo = senhas.hash_para_gravar(senha)
        try:
            self._repo.atualizar_senha_hash(usuario.id, novo)
        except Exception as erro:  # noqa: BLE001 - qualquer falha do banco cai aqui; o login segue
            logger.warning("Rehash da senha falhou (%s); fica para o próximo login.", type(erro).__name__)
            return
        usuario.senha_hash = novo

    def autenticar(self, token: str | None) -> Usuario:
        if not token:
            raise HTTPException(status_code=401, detail={"mensagem": "Sessão não informada. Faça login."})
        sessao = self._repo.obter_sessao(_token_hash(token))
        usuario = None
        if sessao is not None and sessao.valida_em(self._relogio(), timedelta(days=self._dias_sessao)):
            usuario = self._repo.obter_por_id(sessao.usuario_id)
        # Mesma resposta para token inexistente, vencido ou revogado: não contamos qual foi o caso.
        if usuario is None:
            raise HTTPException(status_code=401, detail={"mensagem": "Sessão expirada ou inválida. Entre novamente."})
        return usuario

    def atualizar(self, token: str | None, nome: str | None, bairro: str | None, transporte: str | None) -> Usuario:
        usuario = self.autenticar(token)
        if nome is not None:
            limpo = " ".join(nome.split())
            if not 1 <= len(limpo) <= 60:
                raise HTTPException(status_code=422, detail={"mensagem": "O nome precisa ter de 1 a 60 caracteres."})
            usuario.nome = limpo
        if bairro is not None and bairro.strip():
            usuario.bairro_padrao = bairro.strip()[:120]
        if transporte is not None and transporte.strip():
            usuario.transporte_padrao = transporte.strip()[:40]
        self._repo.atualizar_usuario(usuario)
        return usuario

    def logout(self, token: str | None) -> None:
        if not token:
            return
        self._repo.revogar_sessao(_token_hash(token), self._relogio())

    def salas_do_usuario(self, usuario_id: str, limite: int = LIMITE_SALAS_VINCULADAS) -> list[dict[str, str]]:
        return self._repo.listar_salas(usuario_id, limite)

    def vincular_sala(
        self,
        token: str | None,
        codigo: str,
        papel: str,
        *,
        prova_organizador: Callable[[str], bool] | None = None,
    ) -> list[dict[str, str]]:
        """Liga a sala `codigo` à conta dona de `token`.

        `papel="organizador"` só passa se `prova_organizador(codigo)` devolver True (na API, o `X-Token` da sala
        confere). Sem prova, nega: o padrão é fechado, para um chamador novo não abrir a brecha por esquecimento.
        A ordem importa: primeiro a sessão (401), depois o papel (403).
        """
        usuario = self.autenticar(token)
        cod = (codigo or "").strip().upper()
        if not cod:
            raise HTTPException(status_code=422, detail={"mensagem": "Código da sala inválido."})
        if papel == "organizador" and not (prova_organizador is not None and prova_organizador(cod)):
            # Mesma resposta para token ausente, errado ou sala inexistente: não contamos qual foi o caso.
            raise HTTPException(
                status_code=403,
                detail={"mensagem": "Só quem criou a sala pode vinculá-la como organizador."},
            )
        self._repo.vincular_sala(usuario.id, cod, papel, self._relogio())
        return self.salas_do_usuario(usuario.id)

    def desvincular_sala(self, token: str | None, codigo: str) -> None:
        """Desliga a sala da conta dona da sessão `token` (sair da sala, issue #216).

        Exige sessão válida (401 sem ela, como `autenticar`); quem chama pela rota de
        salas trata o erro como opcional — o `X-Token` da sala é a credencial principal.
        Sair como participante não desliga o papel de organizador da mesma conta na
        mesma sala (são credenciais distintas; apagar a sala limpa todos os vínculos).
        """
        usuario = self.autenticar(token)
        cod = (codigo or "").strip().upper()
        if not cod:
            return
        papel = next(
            (s["papel"] for s in self._repo.listar_salas(usuario.id, limite=None) if s["codigo"] == cod),
            None,
        )
        if papel is not None and papel != PAPEL_ORGANIZADOR:
            self._repo.desvincular_sala(usuario.id, cod)

    def apagar_vinculos_sala(self, codigo: str) -> int:
        """Apaga os vínculos de todas as contas com a sala (apagar a sala, issue #216)."""
        return self._repo.apagar_vinculos_sala((codigo or "").strip().upper())


def _criar_repositorio_auth() -> RepositorioAuth:
    """O repositório escolhido por `ROLES_REPOSITORIO`, o mesmo interruptor das salas (`src/salas/repositorio.py`)."""
    tipo = os.environ.get("ROLES_REPOSITORIO", "memoria").strip().lower()
    if tipo == "memoria":
        return RepositorioAuthMemoria()
    if tipo == "supabase":
        # Import só aqui: quem roda em memória não precisa carregar o cliente do banco.
        from src.db.guarda_ambiente import verificar_destino_do_banco
        from src.db.repositorio_auth import RepositorioAuthSQL

        # Banco remoto fora de produção sem confirmação derruba a subida da API (issue #195).
        logger.info("Contas e sessões em: %s", verificar_destino_do_banco())
        return RepositorioAuthSQL()  # não conecta agora: a conexão abre no primeiro uso
    raise RuntimeError(f"ROLES_REPOSITORIO={tipo!r} não tem repositório de auth. Use 'memoria' ou 'supabase'.")


# Criado na importação: um ROLES_REPOSITORIO ou AUTH_SESSAO_DIAS inválido, ou banco remoto fora de produção sem
# confirmação (src/db/guarda_ambiente.py), impede a API de subir.
_auth = GerenciadorAuth(_criar_repositorio_auth())


def obter_auth() -> GerenciadorAuth:
    return _auth


def trocar_repositorio_auth(repositorio: RepositorioAuth | None) -> None:
    """Para testes: passa a usar outro repositório (None volta ao escolhido pelo ambiente)."""
    global _auth
    _auth = GerenciadorAuth(repositorio if repositorio is not None else _criar_repositorio_auth())


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CadastroReq(_Base):
    nome: str = Field(min_length=1, max_length=60)
    email: str = Field(min_length=3, max_length=120)
    # Sem min_length aqui: o mínimo é regra do GerenciadorAuth, que responde com a mensagem em português.
    # Com min_length, o Pydantic barrava antes e o front mostrava "String should have at least N characters".
    senha: str = Field(max_length=128)
    maior_de_idade: bool
    bairro_padrao: str = Field("", max_length=120)
    transporte_padrao: str = Field("", max_length=40)


class LoginReq(_Base):
    email: str = Field(min_length=3, max_length=120)
    senha: str = Field(min_length=1, max_length=128)


class AtualizarPerfilReq(_Base):
    nome: str | None = Field(None, min_length=1, max_length=60)
    bairro_padrao: str | None = Field(None, max_length=120)
    transporte_padrao: str | None = Field(None, max_length=40)


class VincularSalaReq(_Base):
    codigo: str = Field(min_length=3, max_length=20)
    papel: Literal["organizador", "participante"] = "participante"


def _hidratar_salas(salas: list[dict[str, str]], g: GerenciadorSalas) -> list[dict]:
    saida = []
    for item in salas:
        cod = item["codigo"]
        try:
            p = g.painel(cod)
            saida.append({
                "codigo": p["codigo"],
                "nome_role": p["nome_role"],
                "status": p["status"],
                "preencheram": p["preencheram"],
                "papel": item["papel"],
            })
        except ErroSala:
            continue
    return saida


@router.post("/cadastro", status_code=201)
def cadastrar_usuario(req: CadastroReq, request: Request, auth: GerenciadorAuth = Depends(obter_auth)):
    if modo_demo_ativo():
        raise HTTPException(
            403,
            "Cadastro oficial desativado nesta versão demo. Use 'Entrar na conta demo' para testar.",
        )
    # Antes da derivação da senha (PBKDF2) e da checagem de duplicado (issue #238):
    # o 429 é genérico e não revela se o e-mail já tem conta.
    verificar_rate_limit(limitador_cadastro, request, escopo="cadastro")
    usuario, token = auth.cadastrar(
        req.nome, req.email, req.senha, req.maior_de_idade, req.bairro_padrao, req.transporte_padrao
    )
    return {"token": token, "usuario": usuario.publico(), "salas_vinculadas": []}


@router.get("/demo-status")
def status_demo():
    """Informa ao frontend se a versão está rodando em modo demo (sem cadastro oficial)."""
    return {"modo_demo": modo_demo_ativo()}


@router.post("/demo")
def entrar_conta_demo(
    request: Request,
    auth: GerenciadorAuth = Depends(obter_auth),
    g: GerenciadorSalas = Depends(obter_gerenciador),
):
    """Entra na conta demo pré-populada com salas em todos os estágios (portfólio)."""
    if not modo_demo_ativo():
        raise HTTPException(404, "Modo demo desativado.")
    verificar_rate_limit(limitador_login, request, escopo="login")
    credenciais = garantir_ambiente_demo(auth, g)
    usuario = auth._repo.obter_por_email(DEMO_EMAIL)
    if usuario is None:
        raise HTTPException(500, "Não foi possível inicializar a conta demo.")
    token = auth._abrir_sessao(usuario.id)
    return {
        "token": token,
        "usuario": usuario.publico(),
        "salas_vinculadas": _hidratar_salas(auth.salas_do_usuario(usuario.id), g),
        "demo_credenciais": credenciais,
    }


@router.post("/login")
def login_usuario(
    req: LoginReq,
    request: Request,
    auth: GerenciadorAuth = Depends(obter_auth),
    g: GerenciadorSalas = Depends(obter_gerenciador),
):
    verificar_rate_limit(limitador_login, request, escopo="login")
    usuario, token = auth.login(req.email, req.senha)
    return {
        "token": token,
        "usuario": usuario.publico(),
        "salas_vinculadas": _hidratar_salas(auth.salas_do_usuario(usuario.id), g),
    }


@router.get("/me")
def meu_perfil(
    x_auth_token: str | None = Header(None),
    auth: GerenciadorAuth = Depends(obter_auth),
    g: GerenciadorSalas = Depends(obter_gerenciador),
):
    usuario = auth.autenticar(x_auth_token)
    return {
        "usuario": usuario.publico(),
        "salas_vinculadas": _hidratar_salas(auth.salas_do_usuario(usuario.id), g),
    }


@router.put("/me")
def atualizar_meu_perfil(
    req: AtualizarPerfilReq,
    x_auth_token: str | None = Header(None),
    auth: GerenciadorAuth = Depends(obter_auth),
):
    usuario = auth.atualizar(x_auth_token, req.nome, req.bairro_padrao, req.transporte_padrao)
    return {"usuario": usuario.publico()}


@router.post("/logout")
def logout_usuario(x_auth_token: str | None = Header(None), auth: GerenciadorAuth = Depends(obter_auth)):
    auth.logout(x_auth_token)
    return {"ok": True}


@router.get("/salas")
def listar_minhas_salas(
    limite: int = Query(LIMITE_SALAS_VINCULADAS, ge=1, le=100),
    x_auth_token: str | None = Header(None),
    auth: GerenciadorAuth = Depends(obter_auth),
    g: GerenciadorSalas = Depends(obter_gerenciador),
):
    """Histórico de salas da conta, da vinculada por último para a mais antiga (até `limite`)."""
    usuario = auth.autenticar(x_auth_token)
    return {"salas_vinculadas": _hidratar_salas(auth.salas_do_usuario(usuario.id, limite), g)}


@router.post("/salas")
def vincular_sala(
    req: VincularSalaReq,
    x_auth_token: str | None = Header(None),
    x_token: str | None = Header(None),
    auth: GerenciadorAuth = Depends(obter_auth),
    g: GerenciadorSalas = Depends(obter_gerenciador),
):
    """Vincula a sala à conta. Como `organizador`, exige o `X-Token` devolvido na criação da sala (403 sem ele)."""
    salas = auth.vincular_sala(
        x_auth_token,
        req.codigo,
        req.papel,
        prova_organizador=lambda cod: g.confere_organizador(cod, x_token),
    )
    return {"salas_vinculadas": _hidratar_salas(salas, g)}
