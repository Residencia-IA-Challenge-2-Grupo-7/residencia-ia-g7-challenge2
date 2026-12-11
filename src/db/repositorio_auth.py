"""`RepositorioAuth` sobre o banco (issue #117): contas, sessões e histórico de salas.

Usa o `SupabaseClient` da Eduarda: PostgreSQL quando há `DATABASE_URL`, SQLite com `db_path` nos testes. As
tabelas (`usuarios`, `sessoes_auth`, `usuario_salas`) vêm do `schema.sql`. Segue o mesmo contrato do
repositório de memória, conferido pelos mesmos testes (`tests/test_auth_repositorio.py`).

Diferenças entre os dois bancos que este arquivo resolve:
- marcador de parâmetro: o SQL é escrito com `?` (SQLite) e vira `%s` no Postgres;
- datas: o Postgres recebe e devolve `datetime` com fuso; no SQLite elas viram texto ISO em UTC, sempre no
  mesmo formato, para que a ordem alfabética seja a ordem do tempo (`ORDER BY vinculado_em`);
- erro de chave duplicada: `sqlite3.IntegrityError` ou `psycopg.errors.UniqueViolation`.
"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any

from src.auth.repositorio import (
    BAIRRO_PADRAO,
    LIMITE_SALAS_VINCULADAS,
    PAPEL_ORGANIZADOR,
    EmailJaCadastrado,
    RepositorioAuth,
    TRANSPORTE_PADRAO,
    Sessao,
    Usuario,
)
from src.db.supabase_client import PSYCOPG_DISPONIVEL, SupabaseClient

if PSYCOPG_DISPONIVEL:
    from psycopg import errors as _pg_erros

    _ERROS_DUPLICIDADE: tuple[type[Exception], ...] = (sqlite3.IntegrityError, _pg_erros.UniqueViolation)
else:
    _ERROS_DUPLICIDADE = (sqlite3.IntegrityError,)

_COLUNAS_USUARIO = "id, nome, email, senha_hash, bairro_padrao, transporte_padrao, criado_em"


class RepositorioAuthSQL(RepositorioAuth):
    def __init__(self, cliente: SupabaseClient | None = None) -> None:
        self.cliente = cliente or SupabaseClient()
        # Uma conexão só, usada por várias threads do FastAPI: a trava faz uma operação por vez.
        self._trava = threading.Lock()

    # ------------------------------------------------------------------ infraestrutura
    @property
    def _postgres(self) -> bool:
        return self.cliente.is_postgres

    def _executar(self, sql: str, parametros: tuple = (), buscar: str | None = None) -> Any:
        """Roda um comando. `buscar`: None (nada), "um" (uma linha ou None) ou "todos" (lista)."""
        def _rodar() -> Any:
            self.cliente.garantir_schema()
            conn = self.cliente._get_connection()
            if self._postgres:
                with conn.cursor() as cur:  # a conexão do Postgres está em autocommit
                    cur.execute(sql.replace("?", "%s"), parametros)
                    return self._resultado(cur, buscar)
            cur = conn.cursor()
            try:
                cur.execute(sql, parametros)
                resultado = self._resultado(cur, buscar)
                conn.commit()
                return resultado
            except Exception:
                conn.rollback()
                raise

        with self._trava:
            return self.cliente.executar_com_reconexao(_rodar)

    @staticmethod
    def _resultado(cur, buscar: str | None) -> Any:
        if buscar == "um":
            linha = cur.fetchone()
            return dict(linha) if linha is not None else None
        if buscar == "todos":
            return [dict(linha) for linha in cur.fetchall()]
        return cur.rowcount

    def _para_banco(self, quando: datetime) -> Any:
        if quando.tzinfo is None:
            raise ValueError("Datas de sessão e de vínculo precisam ter fuso (UTC).")
        utc = quando.astimezone(timezone.utc)
        return utc if self._postgres else utc.isoformat(timespec="microseconds")

    @staticmethod
    def _do_banco(valor: Any) -> datetime | None:
        if valor is None:
            return None
        if isinstance(valor, datetime):
            return valor.astimezone(timezone.utc)
        return datetime.fromisoformat(str(valor)).astimezone(timezone.utc)

    def _usuario(self, linha: dict | None) -> Usuario | None:
        if linha is None:
            return None
        criado = self._do_banco(linha["criado_em"])
        return Usuario(
            id=str(linha["id"]),
            nome=linha["nome"],
            email=linha["email"],
            senha_hash=linha["senha_hash"] or "",  # perfil sem senha: nenhum login confere
            bairro_padrao=linha["bairro_padrao"] or BAIRRO_PADRAO,
            transporte_padrao=linha["transporte_padrao"] or TRANSPORTE_PADRAO,
            criado_em=criado.isoformat() if criado else "",
        )

    # ------------------------------------------------------------------ usuários
    def criar_usuario(self, usuario: Usuario) -> None:
        try:
            self._executar(
                f"INSERT INTO usuarios ({_COLUNAS_USUARIO}, maior_18_anos) VALUES (?, ?, ?, ?, ?, ?, ?, ?);",
                (
                    usuario.id, usuario.nome, usuario.email, usuario.senha_hash,
                    usuario.bairro_padrao, usuario.transporte_padrao,
                    self._para_banco(datetime.fromisoformat(usuario.criado_em)),
                    True,  # só chega aqui quem passou pela trava de maioridade
                ),
            )
        except _ERROS_DUPLICIDADE as erro:
            raise EmailJaCadastrado(usuario.email) from erro

    def obter_por_id(self, usuario_id: str) -> Usuario | None:
        return self._usuario(self._executar(
            f"SELECT {_COLUNAS_USUARIO} FROM usuarios WHERE id = ?;", (usuario_id,), "um"))

    def obter_por_email(self, email: str) -> Usuario | None:
        return self._usuario(self._executar(
            f"SELECT {_COLUNAS_USUARIO} FROM usuarios WHERE email = ?;", (email,), "um"))

    def atualizar_usuario(self, usuario: Usuario) -> None:
        self._executar(
            "UPDATE usuarios SET nome = ?, bairro_padrao = ?, transporte_padrao = ?, atualizado_em = ? WHERE id = ?;",
            (usuario.nome, usuario.bairro_padrao, usuario.transporte_padrao,
             self._para_banco(datetime.now(timezone.utc)), usuario.id),
        )

    def atualizar_senha_hash(self, usuario_id: str, senha_hash: str) -> None:
        self._executar(
            "UPDATE usuarios SET senha_hash = ?, atualizado_em = ? WHERE id = ?;",
            (senha_hash, self._para_banco(datetime.now(timezone.utc)), usuario_id),
        )

    # ------------------------------------------------------------------ sessões
    def criar_sessao(self, token_hash: str, sessao: Sessao) -> None:
        self._executar(
            "INSERT INTO sessoes_auth (token_hash, usuario_id, criada_em, expira_em, revogada_em) VALUES (?, ?, ?, ?, ?);",
            (
                token_hash, sessao.usuario_id, self._para_banco(sessao.criada_em), self._para_banco(sessao.expira_em),
                self._para_banco(sessao.revogada_em) if sessao.revogada_em else None,
            ),
        )

    def obter_sessao(self, token_hash: str) -> Sessao | None:
        linha = self._executar(
            "SELECT usuario_id, criada_em, expira_em, revogada_em FROM sessoes_auth WHERE token_hash = ?;",
            (token_hash,), "um",
        )
        if linha is None:
            return None
        return Sessao(
            usuario_id=str(linha["usuario_id"]),
            criada_em=self._do_banco(linha["criada_em"]),
            expira_em=self._do_banco(linha["expira_em"]),
            revogada_em=self._do_banco(linha["revogada_em"]),
        )

    def revogar_sessao(self, token_hash: str, quando: datetime) -> None:
        # "AND revogada_em IS NULL": só a primeira revogação conta, num comando só.
        self._executar(
            "UPDATE sessoes_auth SET revogada_em = ? WHERE token_hash = ? AND revogada_em IS NULL;",
            (self._para_banco(quando), token_hash),
        )

    def apagar_sessoes_encerradas(self, agora: datetime) -> int:
        quando = self._para_banco(agora)
        return self._executar(
            "DELETE FROM sessoes_auth WHERE expira_em <= ? OR revogada_em <= ?;", (quando, quando))

    # ------------------------------------------------------------------ vínculo usuário ↔ sala
    def vincular_sala(self, usuario_id: str, codigo: str, papel: str, quando: datetime) -> None:
        # Gravar e aplicar a regra do organizador num comando só evita a corrida entre dois pedidos.
        self._executar(
            f"""
            INSERT INTO usuario_salas (usuario_id, codigo_sala, papel, vinculado_em) VALUES (?, ?, ?, ?)
            ON CONFLICT (usuario_id, codigo_sala) DO UPDATE SET
                papel = CASE WHEN usuario_salas.papel = '{PAPEL_ORGANIZADOR}' THEN '{PAPEL_ORGANIZADOR}'
                             ELSE excluded.papel END,
                vinculado_em = excluded.vinculado_em;
            """,
            (usuario_id, codigo, papel, self._para_banco(quando)),
        )

    def listar_salas(self, usuario_id: str, limite: int | None = LIMITE_SALAS_VINCULADAS) -> list[dict[str, str]]:
        sql = "SELECT codigo_sala, papel FROM usuario_salas WHERE usuario_id = ? ORDER BY vinculado_em DESC"
        parametros: tuple = (usuario_id,)
        if limite is not None:
            sql += " LIMIT ?"
            parametros += (limite,)
        linhas = self._executar(sql + ";", parametros, "todos")
        return [{"codigo": l["codigo_sala"], "papel": l["papel"]} for l in linhas]

    def desvincular_sala(self, usuario_id: str, codigo: str) -> None:
        cod = (codigo or "").strip().upper()
        if not cod:
            return
        self._executar(
            "DELETE FROM usuario_salas WHERE usuario_id = ? AND codigo_sala = ?;",
            (usuario_id, cod),
        )

    def apagar_vinculos_sala(self, codigo: str) -> int:
        cod = (codigo or "").strip().upper()
        if not cod:
            return 0
        return self._executar(
            "DELETE FROM usuario_salas WHERE codigo_sala = ?;", (cod,)
        ) or 0
