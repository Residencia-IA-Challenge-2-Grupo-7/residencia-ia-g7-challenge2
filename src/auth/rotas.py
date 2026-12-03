"""Rotas de cadastro, login, perfil e vínculo de salas do usuário (`/api/auth`).

Senhas usam PBKDF2-HMAC-SHA256 com salt aleatório por usuário (nunca em texto puro).
Sessões usam `secrets.token_urlsafe(24)` enviado no cabeçalho `X-Auth-Token` (nunca na URL).
Convidados continuam podendo entrar em qualquer sala por código sem criar conta.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from src.salas.gerenciador_salas import ErroSala, GerenciadorSalas
from src.salas.rotas import obter_gerenciador

router = APIRouter(prefix="/api/auth", tags=["Autenticação"])

_RE_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _hash_senha(senha: str, salt: bytes | None = None) -> str:
    s = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), s, 120_000)
    return f"{s.hex()}${digest.hex()}"


def _confere_senha(senha: str, guardado: str) -> bool:
    try:
        salt_hex, hash_hex = guardado.split("$", 1)
        esperado = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), bytes.fromhex(salt_hex), 120_000).hex()
        return hmac.compare_digest(esperado, hash_hex)
    except Exception:
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass
class Usuario:
    id: str
    nome: str
    email: str
    senha_hash: str
    bairro_padrao: str = "Asa Norte (SQN 208)"
    transporte_padrao: str = "Uber / 99"
    criado_em: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    salas: list[dict[str, str]] = field(default_factory=list)

    def publico(self) -> dict:
        return {
            "id": self.id,
            "nome": self.nome,
            "email": self.email,
            "bairro_padrao": self.bairro_padrao,
            "transporte_padrao": self.transporte_padrao,
        }


class GerenciadorAuth:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._por_id: dict[str, Usuario] = {}
        self._por_email: dict[str, str] = {}
        self._sessoes: dict[str, str] = {}  # sha256(token) -> user_id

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
        if len(senha or "") < 6:
            raise HTTPException(status_code=422, detail={"mensagem": "A senha precisa ter pelo menos 6 caracteres."})

        with self._lock:
            if email_limpo in self._por_email:
                raise HTTPException(
                    status_code=409,
                    detail={"mensagem": "Já existe uma conta com este e-mail. Tente entrar."},
                )
            uid = secrets.token_hex(8)
            usuario = Usuario(
                id=uid,
                nome=nome_limpo,
                email=email_limpo,
                senha_hash=_hash_senha(senha),
                bairro_padrao=(bairro_padrao or "").strip() or "Asa Norte (SQN 208)",
                transporte_padrao=(transporte_padrao or "").strip() or "Uber / 99",
            )
            self._por_id[uid] = usuario
            self._por_email[email_limpo] = uid
            token = secrets.token_urlsafe(24)
            self._sessoes[_token_hash(token)] = uid
            return usuario, token

    def login(self, email: str, senha: str) -> tuple[Usuario, str]:
        email_limpo = (email or "").strip().lower()
        with self._lock:
            uid = self._por_email.get(email_limpo)
            usuario = self._por_id.get(uid) if uid else None
            if usuario is None or not _confere_senha(senha or "", usuario.senha_hash):
                raise HTTPException(status_code=401, detail={"mensagem": "E-mail ou senha incorretos."})
            token = secrets.token_urlsafe(24)
            self._sessoes[_token_hash(token)] = usuario.id
            return usuario, token

    def autenticar(self, token: str | None) -> Usuario:
        if not token:
            raise HTTPException(status_code=401, detail={"mensagem": "Sessão não informada. Faça login."})
        with self._lock:
            uid = self._sessoes.get(_token_hash(token))
            usuario = self._por_id.get(uid) if uid else None
            if usuario is None:
                raise HTTPException(status_code=401, detail={"mensagem": "Sessão expirada ou inválida. Entre novamente."})
            return usuario

    def atualizar(self, token: str | None, nome: str | None, bairro: str | None, transporte: str | None) -> Usuario:
        usuario = self.autenticar(token)
        with self._lock:
            if nome is not None:
                limpo = " ".join(nome.split())
                if not 1 <= len(limpo) <= 60:
                    raise HTTPException(status_code=422, detail={"mensagem": "O nome precisa ter de 1 a 60 caracteres."})
                usuario.nome = limpo
            if bairro is not None and bairro.strip():
                usuario.bairro_padrao = bairro.strip()[:120]
            if transporte is not None and transporte.strip():
                usuario.transporte_padrao = transporte.strip()[:40]
            return usuario

    def logout(self, token: str | None) -> None:
        if not token:
            return
        with self._lock:
            self._sessoes.pop(_token_hash(token), None)

    def vincular_sala(self, token: str | None, codigo: str, papel: str) -> list[dict[str, str]]:
        usuario = self.autenticar(token)
        cod = (codigo or "").strip().upper()
        if not cod:
            raise HTTPException(status_code=422, detail={"mensagem": "Código da sala inválido."})
        with self._lock:
            restantes = [s for s in usuario.salas if s["codigo"] != cod]
            usuario.salas = [{"codigo": cod, "papel": papel}, *restantes][:12]
            return list(usuario.salas)


_auth = GerenciadorAuth()


def obter_auth() -> GerenciadorAuth:
    return _auth


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CadastroReq(_Base):
    nome: str = Field(min_length=1, max_length=60)
    email: str = Field(min_length=3, max_length=120)
    senha: str = Field(min_length=6, max_length=128)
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
def cadastrar_usuario(req: CadastroReq, auth: GerenciadorAuth = Depends(obter_auth)):
    usuario, token = auth.cadastrar(
        req.nome, req.email, req.senha, req.maior_de_idade, req.bairro_padrao, req.transporte_padrao
    )
    return {"token": token, "usuario": usuario.publico(), "salas_vinculadas": []}


@router.post("/login")
def login_usuario(
    req: LoginReq,
    auth: GerenciadorAuth = Depends(obter_auth),
    g: GerenciadorSalas = Depends(obter_gerenciador),
):
    usuario, token = auth.login(req.email, req.senha)
    return {
        "token": token,
        "usuario": usuario.publico(),
        "salas_vinculadas": _hidratar_salas(usuario.salas, g),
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
        "salas_vinculadas": _hidratar_salas(usuario.salas, g),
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


@router.post("/salas")
def vincular_sala(
    req: VincularSalaReq,
    x_auth_token: str | None = Header(None),
    auth: GerenciadorAuth = Depends(obter_auth),
    g: GerenciadorSalas = Depends(obter_gerenciador),
):
    salas = auth.vincular_sala(x_auth_token, req.codigo, req.papel)
    return {"salas_vinculadas": _hidratar_salas(salas, g)}
