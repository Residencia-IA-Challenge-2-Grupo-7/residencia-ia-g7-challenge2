"""Rate-limit simples em memória (janela deslizante) para endpoints sensíveis (Issue #129).

Protege `POST /api/auth/login` contra força bruta, `POST /api/auth/cadastro` contra o custo
do PBKDF2 sem autenticação (issue #238) e `POST /api/comparativo/executar` contra
abuso de créditos na OpenRouter, sem dependências externas.
"""
from __future__ import annotations

import math
import os
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request

_MAX_CHAVES_MEMORIA = 10_000


def _ler_int_env(nome: str, padrao: int) -> int:
    bruto = (os.environ.get(nome) or "").strip()
    if not bruto:
        return padrao
    try:
        valor = int(bruto)
        return valor if valor > 0 else padrao
    except ValueError:
        return padrao


class LimitadorTaxa:
    """Controlador de taxa por janela deslizante em memória, thread-safe e com relógio injetável."""

    def __init__(
        self,
        max_requisicoes: int,
        janela_segundos: int,
        *,
        relogio: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_requisicoes <= 0:
            raise ValueError("max_requisicoes deve ser maior que zero.")
        if janela_segundos <= 0:
            raise ValueError("janela_segundos deve ser maior que zero.")
        self.max_requisicoes = max_requisicoes
        self.janela_segundos = janela_segundos
        self._relogio = relogio
        self._registros: dict[str, deque[float]] = {}
        self._trava = threading.Lock()

    def _limpar_expiradas(self, agora: float) -> None:
        corte = agora - self.janela_segundos
        vazias = []
        for chave, fila in self._registros.items():
            while fila and fila[0] <= corte:
                fila.popleft()
            if not fila:
                vazias.append(chave)
        for chave in vazias:
            del self._registros[chave]

    def permitir(self, chave: str) -> tuple[bool, int]:
        """Registra uma tentativa para `chave`. Retorna `(permitido, retry_after_segundos)`."""
        agora = self._relogio()
        corte = agora - self.janela_segundos
        with self._trava:
            if len(self._registros) >= _MAX_CHAVES_MEMORIA:
                self._limpar_expiradas(agora)
                if len(self._registros) >= _MAX_CHAVES_MEMORIA:
                    self._registros.pop(next(iter(self._registros)), None)

            fila = self._registros.get(chave)
            if fila is None:
                fila = deque()
                self._registros[chave] = fila

            while fila and fila[0] <= corte:
                fila.popleft()

            if len(fila) >= self.max_requisicoes:
                espera = max(1, math.ceil(fila[0] + self.janela_segundos - agora))
                return False, espera

            fila.append(agora)
            return True, 0

    def limpar(self) -> None:
        """Remove todos os contadores em memória (útil para testes)."""
        with self._trava:
            self._registros.clear()


def chave_cliente_http(request: Request) -> str:
    """Identifica o cliente HTTP respeitando X-Forwarded-For atrás de proxy reverso (Azure)."""
    encaminhado = (request.headers.get("x-forwarded-for") or "").strip()
    if encaminhado:
        primeiro_ip = encaminhado.split(",", 1)[0].strip()
        if primeiro_ip:
            # Alguns proxies (ex.: Azure) podem enviar IPv4 com porta efêmera ("1.2.3.4:54321")
            if primeiro_ip.count(":") == 1 and "." in primeiro_ip:
                primeiro_ip = primeiro_ip.split(":", 1)[0]
            return primeiro_ip
    if request.client and request.client.host:
        return request.client.host
    return "desconhecido"


def verificar_rate_limit(limitador: LimitadorTaxa, request: Request, *, escopo: str = "") -> None:
    """Aplica o limitador à requisição atual e lança HTTP 429 com Retry-After se excedido."""
    cliente = chave_cliente_http(request)
    chave = f"{escopo}:{cliente}" if escopo else cliente
    permitido, retry_after = limitador.permitir(chave)
    if not permitido:
        raise HTTPException(
            status_code=429,
            detail={
                "erro": "limite_requisicoes",
                "mensagem": "Muitas requisições em sequência. Aguarde alguns segundos e tente novamente.",
            },
            headers={"Retry-After": str(retry_after)},
        )


limitador_login = LimitadorTaxa(
    max_requisicoes=_ler_int_env("RATE_LIMIT_LOGIN_MAX", 10),
    janela_segundos=_ler_int_env("RATE_LIMIT_LOGIN_JANELA_S", 60),
)

# Cadastro (issue #238): sem autenticação, cada tentativa paga o PBKDF2 (600k iterações);
# mesmos defaults do login, contador próprio para não misturar com o de login.
limitador_cadastro = LimitadorTaxa(
    max_requisicoes=_ler_int_env("RATE_LIMIT_CADASTRO_MAX", 10),
    janela_segundos=_ler_int_env("RATE_LIMIT_CADASTRO_JANELA_S", 60),
)

limitador_comparativo = LimitadorTaxa(
    max_requisicoes=_ler_int_env("RATE_LIMIT_COMPARATIVO_MAX", 5),
    janela_segundos=_ler_int_env("RATE_LIMIT_COMPARATIVO_JANELA_S", 60),
)

limitador_pos_role = LimitadorTaxa(
    max_requisicoes=_ler_int_env("RATE_LIMIT_POS_ROLE_MAX", 10),
    janela_segundos=_ler_int_env("RATE_LIMIT_POS_ROLE_JANELA_S", 60),
)

# Sair/remover participante e apagar sala (issue #216): operações raras e destrutivas;
# o limite baixo também freia sondagem de códigos/tokens por essas rotas.
limitador_remocao_sala = LimitadorTaxa(
    max_requisicoes=_ler_int_env("RATE_LIMIT_REMOCAO_SALA_MAX", 10),
    janela_segundos=_ler_int_env("RATE_LIMIT_REMOCAO_SALA_JANELA_S", 60),
)


def limpar_limitadores() -> None:
    """Limpa todos os limitadores globais (usado entre testes automatizados)."""
    limitador_login.limpar()
    limitador_cadastro.limpar()
    limitador_comparativo.limpar()
    limitador_pos_role.limpar()
    limitador_remocao_sala.limpar()
