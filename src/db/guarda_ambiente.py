"""Trava contra gravar no banco remoto a partir de uma máquina de desenvolvimento (issue #195).

Com `ROLES_REPOSITORIO=supabase`, salas e contas vão para o Postgres do `DATABASE_URL`; com
`METRICAS_PERSISTIR=1`, as métricas de `/metrics` também. Se esse endereço for o banco de produção e
`ENVIRONMENT` não for `producao`, um teste local escreve em produção sem ninguém perceber.
Quem chama: as fábricas de `src/salas/repositorio.py` e `src/auth/rotas.py` (derrubam a subida da API) e a
persistência de `src/telemetria/metricas_operacionais.py` (cai para memória).

A regra olha o host de destino, não só a variável:
- sem `DATABASE_URL`: SQLite local (`data/app_local.db`), liberado;
- host local (`localhost`, loopback, socket Unix, `base-pg` do docker-compose): liberado;
- qualquer outro host com `ENVIRONMENT` diferente de `producao`: bloqueado, a não ser que
  `ROLES_CONFIRMAR_BANCO_REMOTO` traga exatamente esse host. Pedir o host, e não um `=1`, impede que uma
  confirmação esquecida no `.env` libere um banco diferente do que a pessoa confirmou.

Host desconhecido conta como remoto (falha fechada). Mensagens e logs mostram só o host, nunca usuário ou senha.
Este módulo não importa o cliente do banco: a checagem é pura e roda antes de qualquer conexão.
"""
from __future__ import annotations

import ipaddress
import logging
import os
from collections.abc import Mapping
from urllib.parse import parse_qs, urlsplit

logger = logging.getLogger(__name__)

VARIAVEL_CONFIRMACAO = "ROLES_CONFIRMAR_BANCO_REMOTO"
AMBIENTES_PRODUCAO = frozenset({"producao", "production"})  # os mesmos aceitos pelo SupabaseClient
HOSTS_LOCAIS = frozenset({"localhost", "base-pg", "host.docker.internal"})


class BancoRemotoForaDeProducao(RuntimeError):
    """O processo ia gravar num banco remoto sem estar em produção e sem confirmação explícita."""


def _hosts_do_dsn(dsn: str) -> list[str]:
    """Hosts de destino de um DSN do Postgres, sem credenciais. Lista vazia = socket Unix padrão (local).

    Aceita URL (`postgresql://usuario:senha@host:5432/banco`, com `?host=`/`?hostaddr=` opcionais e vários
    hosts separados por vírgula) e o formato chave=valor da libpq (`host=... dbname=...`, com `hostaddr=...`
    valendo como host: um DSN só com `hostaddr=<IP remoto>` não é socket local). Com `host` e `hostaddr`
    presentes — na query da URL ou no formato chave=valor —, todos entram na lista (na URL, o host da query,
    ou o do netloc quando não há `?host=`, mais o `hostaddr`): qualquer remoto bloqueia (falha fechada) e a
    confirmação é a união dos destinos.
    """
    dsn = dsn.strip()
    if "://" in dsn:
        partes = urlsplit(dsn)
        consulta = parse_qs(partes.query)
        hosts_query = consulta.get("host", [])
        if hosts_query:
            brutos = ",".join(hosts_query).split(",")
        else:
            # netloc sem o "usuario:senha@"; rsplit porque a senha pode conter "@".
            enderecos = partes.netloc.rsplit("@", 1)[-1]
            brutos = enderecos.split(",") if enderecos else []
        # A libpq honra `hostaddr` (com precedência sobre o endereço de `host`) mesmo na forma URL:
        # ele entra na união, senão `?hostaddr=<remoto>` com netloc/`?host=` local passaria como local.
        hostaddr_query = consulta.get("hostaddr", [])
        if hostaddr_query:
            brutos += ",".join(hostaddr_query).split(",")
        hosts = []
        for bruto in brutos:
            bruto = bruto.strip()
            if bruto.startswith("["):  # IPv6 entre colchetes: [::1]:5432
                hosts.append(bruto[1:bruto.find("]")] if "]" in bruto else bruto[1:])
            else:
                hosts.append(bruto.rsplit(":", 1)[0] if bruto.count(":") == 1 else bruto)
        return [h for h in hosts if h]
    hosts_libpq: list[str] = []
    for par in dsn.split():
        chave, _, valor = par.partition("=")
        if chave.strip() in ("host", "hostaddr"):
            hosts_libpq.extend(h for h in valor.strip().strip("'\"").split(",") if h)
    return hosts_libpq


def host_e_local(host: str) -> bool:
    """`True` para loopback, socket Unix (caminho absoluto) e os nomes da lista `HOSTS_LOCAIS`."""
    host = host.strip().lower()
    if not host or host.startswith("/"):
        return True
    if host in HOSTS_LOCAIS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def verificar_destino_do_banco(ambiente: Mapping[str, str] | None = None) -> str:
    """Confere para onde o `DATABASE_URL` vai gravar e devolve uma descrição sem segredo.

    Levanta `BancoRemotoForaDeProducao` quando o destino é remoto, `ENVIRONMENT` não é produção e não há
    confirmação com o host certo. `ambiente` existe para os testes; por padrão lê `os.environ`.
    """
    env = os.environ if ambiente is None else ambiente
    dsn = (env.get("DATABASE_URL") or "").strip()
    if not dsn:
        return "SQLite local (data/app_local.db)"

    hosts = _hosts_do_dsn(dsn)
    remotos = [h for h in hosts if not host_e_local(h)]
    destino = ",".join(hosts) or "socket Unix local"
    if not remotos:
        return f"Postgres local ({destino})"

    nome_ambiente = (env.get("ENVIRONMENT") or "desenvolvimento").strip().lower()
    if nome_ambiente in AMBIENTES_PRODUCAO:
        return f"Postgres remoto ({destino})"

    confirmado = (env.get(VARIAVEL_CONFIRMACAO) or "").strip().lower()
    if confirmado and confirmado == destino.lower():
        logger.warning(
            "ATENÇÃO: gravando no banco remoto %s com ENVIRONMENT=%s (confirmado por %s).",
            destino, nome_ambiente, VARIAVEL_CONFIRMACAO,
        )
        return f"Postgres remoto ({destino}), confirmado fora de produção"

    raise BancoRemotoForaDeProducao(
        f"DATABASE_URL aponta para o banco remoto {destino}, mas ENVIRONMENT={nome_ambiente!r}: gravar nele fora "
        "de produção exige confirmação. Se for sem querer, use ROLES_REPOSITORIO=memoria ou apague DATABASE_URL "
        f"(vira SQLite local). Se for de propósito, confirme com {VARIAVEL_CONFIRMACAO}={destino}."
    )
