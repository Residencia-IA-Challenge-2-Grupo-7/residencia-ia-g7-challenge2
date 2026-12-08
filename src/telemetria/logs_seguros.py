"""Logs de erro sem dados pessoais (LGPD, ADR 0008; issue #131).

O problema: o texto de uma exceção pode carregar o que a pessoa digitou. Um erro do Postgres, por exemplo,
traz "Failing row contains (..., 'Guará QE 38', 37, ...)", com origem e teto juntos. A resposta da API já sai
limpa (`tratador_erro_interno` em `src/main.py`), mas o traceback ia inteiro para o log duas vezes: no
`logger.exception` do próprio tratador e no "Exception in ASGI application" do uvicorn, porque o Starlette
sempre relança o erro depois de responder.

A solução fica num lugar só: uma fábrica de `LogRecord` que, para todo registro com exceção, troca o traceback
por uma versão com os mesmos arquivos, linhas e tipos de erro, mas sem a mensagem. Vale para qualquer logger
(o nosso, o do uvicorn, o de bibliotecas), porque todo registro nasce na fábrica. O `request_id` do log
continua ligando o erro à requisição.
"""
from __future__ import annotations

import logging
import traceback
from types import TracebackType

MENSAGEM_OMITIDA = "[mensagem omitida: pode conter dados pessoais]"

_MARCA = "_sem_dados_pessoais"  # marca a fábrica já instalada, para não embrulhar duas vezes


def formatar_excecao_sem_mensagem(exc: BaseException) -> str:
    """O traceback de `exc` (e das exceções encadeadas) com tipos e linhas de código, sem o texto de nenhuma.

    Grupos de exceções (`ExceptionGroup`, que o AnyIO/Starlette usam em `TaskGroup`) também mostram cada
    sub-exceção, com o tipo e as linhas dela, para quem depura achar o erro de verdade.
    """
    partes: list[str] = []
    vistas: set[int] = set()

    def _uma(e: BaseException) -> None:
        vistas.add(id(e))
        causa = e.__cause__
        contexto = None if e.__suppress_context__ else e.__context__
        if causa is not None and id(causa) not in vistas:
            _uma(causa)
            partes.append("\nThe above exception was the direct cause of the following exception:\n\n")
        elif contexto is not None and id(contexto) not in vistas:
            _uma(contexto)
            partes.append("\nDuring handling of the above exception, another exception occurred:\n\n")
        tb: TracebackType | None = e.__traceback__
        if tb is not None:
            partes.append("Traceback (most recent call last):\n")
            partes.extend(traceback.format_tb(tb))
        tipo = type(e)
        nome = tipo.__qualname__ if tipo.__module__ == "builtins" else f"{tipo.__module__}.{tipo.__qualname__}"
        partes.append(f"{nome}: {MENSAGEM_OMITIDA}\n")
        if isinstance(e, BaseExceptionGroup):
            total = len(e.exceptions)
            for i, sub in enumerate(e.exceptions, 1):
                if id(sub) in vistas:
                    continue
                partes.append(f"\n+---------------- sub-exceção {i} de {total} ----------------\n")
                _uma(sub)

    _uma(exc)
    return "".join(partes).rstrip("\n")


def instalar_logs_sem_dados_pessoais() -> None:
    """Passa a gerar todo `LogRecord` com o traceback sem mensagens. Chamar mais de uma vez não muda nada."""
    fabrica_anterior = logging.getLogRecordFactory()
    if getattr(fabrica_anterior, _MARCA, False):
        return

    def fabrica(*args, **kwargs) -> logging.LogRecord:
        registro = fabrica_anterior(*args, **kwargs)
        info = registro.exc_info
        # Só a tupla (tipo, exceção, traceback) tem o que tratar: quem monta um LogRecord à mão pode passar
        # `exc_info=True`, e aí não há exceção capturada (o Formatter também não teria o que formatar).
        if isinstance(info, tuple) and len(info) >= 2 and isinstance(info[1], BaseException):
            # O Formatter usa `exc_text` pronto quando `exc_info` está vazio: o texto original nunca é montado.
            registro.exc_text = formatar_excecao_sem_mensagem(info[1])
            registro.exc_info = None
        return registro

    setattr(fabrica, _MARCA, True)
    logging.setLogRecordFactory(fabrica)
