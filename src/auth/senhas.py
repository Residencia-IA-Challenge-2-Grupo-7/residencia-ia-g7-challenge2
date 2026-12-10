"""Hash de senha com PBKDF2-HMAC-SHA256 e salt aleatório por conta (ADR 0019, issue #195).

Dois formatos convivem em `usuarios.senha_hash`:
- versionado: `pbkdf2_sha256$<iterações>$<salt_hex>$<hash_hex>`. O custo vai junto com o hash, então dá para
  subir as iterações sem invalidar as senhas já guardadas: cada hash diz com quantas foi feito;
- legado: `<salt_hex>$<hash_hex>`, sempre com `ITERACOES_LEGADO` (contas criadas antes da issue #195).

`confere` lê os dois. `hash_para_gravar` é o único ponto que decide o formato e o custo das senhas novas;
hoje grava no legado, para que um deploy desta versão possa ser desfeito sem travar ninguém (o código anterior
só lê o legado). A troca para o formato versionado vem num commit à parte.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

ALGORITMO = "pbkdf2_sha256"
ITERACOES_LEGADO = 120_000
TAMANHO_SALT = 16  # bytes
# Teto de sanidade ao ler um hash: um valor absurdo vindo do banco não pode travar o login por minutos.
ITERACOES_MAXIMAS = 10_000_000


def _derivar(senha: str, salt: bytes, iteracoes: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), salt, iteracoes).hex()


def gerar_hash(senha: str, iteracoes: int, *, salt: bytes | None = None) -> str:
    """Hash no formato versionado. `salt` só é passado nos testes; o padrão é um salt aleatório novo."""
    if not 1 <= iteracoes <= ITERACOES_MAXIMAS:
        raise ValueError(f"iterações fora do intervalo 1..{ITERACOES_MAXIMAS}: {iteracoes}")
    s = salt if salt is not None else secrets.token_bytes(TAMANHO_SALT)
    return f"{ALGORITMO}${iteracoes}${s.hex()}${_derivar(senha, s, iteracoes)}"


def gerar_hash_legado(senha: str, *, salt: bytes | None = None) -> str:
    """Hash no formato antigo `salt$hash`, com `ITERACOES_LEGADO`."""
    s = salt if salt is not None else secrets.token_bytes(TAMANHO_SALT)
    return f"{s.hex()}${_derivar(senha, s, ITERACOES_LEGADO)}"


def hash_para_gravar(senha: str) -> str:
    """O hash que o cadastro grava. Por enquanto, o legado (veja a docstring do módulo)."""
    return gerar_hash_legado(senha)


def _decompor(guardado: str) -> tuple[int, bytes, str] | None:
    """`(iterações, salt, hash_hex)` de um hash guardado, em qualquer dos dois formatos; `None` se inválido."""
    partes = (guardado or "").split("$")
    try:
        if len(partes) == 4 and partes[0] == ALGORITMO:
            iteracoes, salt_hex, hash_hex = int(partes[1]), partes[2], partes[3]
        elif len(partes) == 2:
            iteracoes, (salt_hex, hash_hex) = ITERACOES_LEGADO, partes
        else:
            return None
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return None
    if not 1 <= iteracoes <= ITERACOES_MAXIMAS or not salt or not hash_hex:
        return None
    return iteracoes, salt, hash_hex


def iteracoes_do_hash(guardado: str) -> int | None:
    """Com quantas iterações o hash foi feito; `None` se o texto não for um hash reconhecido."""
    partes = _decompor(guardado)
    return partes[0] if partes else None


def confere(senha: str, guardado: str) -> bool:
    """A senha bate com o hash guardado? Hash vazio (perfil sem login) ou corrompido nunca confere."""
    partes = _decompor(guardado)
    if partes is None:
        return False
    iteracoes, salt, hash_hex = partes
    return hmac.compare_digest(_derivar(senha or "", salt, iteracoes), hash_hex)
