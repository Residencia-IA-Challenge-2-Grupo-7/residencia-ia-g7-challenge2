"""Onde as contas, as sessões e os vínculos com salas ficam guardados (issue #117).

O `GerenciadorAuth` (em `rotas.py`) valida, gera hashes e decide os erros HTTP; quem guarda é um
`RepositorioAuth`. É o mesmo desenho de `src/salas/repositorio.py` para as salas: há o de memória, que serve para os
testes e para rodar local, e o de banco entra depois com os mesmos métodos.

Regras que todo repositório segue:
- Só guarda `senha_hash` e o SHA-256 do token de sessão, nunca a senha ou o token em claro.
- Não decide se uma sessão vale: guarda e devolve a `Sessao`; a regra (`Sessao.valida_em`) fica num lugar só.
- Devolve cópias: mudar um `Usuario` devolvido não muda nada guardado até chamar `atualizar_usuario`.
  Assim o de memória se comporta como um banco, e um esquecimento aparece já nos testes.
- `vincular_sala` nunca rebaixa organizador a participante, e faz isso de uma vez só (sem ler e depois
  gravar), porque o front pode mandar os dois vínculos da mesma sala quase ao mesmo tempo.
- `criar_usuario` é quem garante o e-mail único (sem "consulta e depois grava", que deixa duas
  requisições simultâneas passarem); se o e-mail já existe, levanta `EmailJaCadastrado`.
"""
from __future__ import annotations

import copy
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

BAIRRO_PADRAO = "Asa Norte (SQN 208)"
TRANSPORTE_PADRAO = "Uber / 99"
LIMITE_SALAS_VINCULADAS = 12  # quantas salas a API devolve; o histórico guardado é completo
PAPEL_ORGANIZADOR = "organizador"
PAPEL_PARTICIPANTE = "participante"


class EmailJaCadastrado(Exception):
    """Já existe uma conta com este e-mail."""


@dataclass
class Usuario:
    id: str
    nome: str
    email: str
    senha_hash: str
    bairro_padrao: str = BAIRRO_PADRAO
    transporte_padrao: str = TRANSPORTE_PADRAO
    criado_em: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def publico(self) -> dict:
        """O que pode sair na resposta da API: sem `senha_hash` e sem token (RNF-02)."""
        return {
            "id": self.id,
            "nome": self.nome,
            "email": self.email,
            "bairro_padrao": self.bairro_padrao,
            "transporte_padrao": self.transporte_padrao,
        }


@dataclass
class Sessao:
    """Uma sessão de login. Datas sempre com fuso (UTC), para comparar sem erro."""

    usuario_id: str
    criada_em: datetime
    expira_em: datetime
    revogada_em: datetime | None = None

    def valida_em(self, agora: datetime, prazo_maximo: timedelta | None = None) -> bool:
        """Vale se ninguém fez logout com ela e o prazo ainda não venceu.

        `prazo_maximo` é o prazo de hoje, contado de `criada_em`. Sessões gravadas quando o prazo era maior
        (`expira_em` mais longe) passam a valer só até `criada_em + prazo_maximo`: encurtar `AUTH_SESSAO_DIAS`
        vale também para quem já estava logado, sem precisar mexer nas linhas do banco (issue #195).
        """
        if self.revogada_em is not None or agora >= self.expira_em:
            return False
        return prazo_maximo is None or agora < self.criada_em + prazo_maximo


class RepositorioAuth(ABC):
    # Usuários
    @abstractmethod
    def criar_usuario(self, usuario: Usuario) -> None:
        """Grava a conta nova. Levanta `EmailJaCadastrado` se o e-mail já tiver dono."""

    @abstractmethod
    def obter_por_id(self, usuario_id: str) -> Usuario | None: ...

    @abstractmethod
    def obter_por_email(self, email: str) -> Usuario | None:
        """`email` já chega normalizado (minúsculas, sem espaços)."""

    @abstractmethod
    def atualizar_usuario(self, usuario: Usuario) -> None:
        """Grava nome, bairro e transporte padrão da conta."""

    @abstractmethod
    def atualizar_senha_hash(self, usuario_id: str, senha_hash: str) -> None:
        """Troca só o `senha_hash` da conta (rehash no login, issue #195). Conta inexistente é ignorada."""

    # Sessões
    @abstractmethod
    def criar_sessao(self, token_hash: str, sessao: Sessao) -> None: ...

    @abstractmethod
    def obter_sessao(self, token_hash: str) -> Sessao | None:
        """A sessão guardada (válida ou não), ou None se ela não existe."""

    @abstractmethod
    def revogar_sessao(self, token_hash: str, quando: datetime) -> None:
        """Logout: marca `revogada_em`. Só a primeira revogação conta; sessão inexistente é ignorada."""

    @abstractmethod
    def apagar_sessoes_encerradas(self, agora: datetime) -> int:
        """Apaga as sessões vencidas ou revogadas até `agora` (LGPD: não guardar além do necessário).

        Devolve quantas apagou.
        """

    # Vínculo usuário ↔ sala
    @abstractmethod
    def vincular_sala(self, usuario_id: str, codigo: str, papel: str, quando: datetime) -> None:
        """Liga a sala à conta, ou renova o vínculo (a sala volta ao topo da lista).

        Se a conta já é organizadora da sala, continua organizadora mesmo que chegue `participante`.
        """

    @abstractmethod
    def listar_salas(self, usuario_id: str, limite: int | None = LIMITE_SALAS_VINCULADAS) -> list[dict[str, str]]:
        """`[{"codigo", "papel"}]`, da vinculada por último para a mais antiga; `limite=None` devolve todas."""

    @abstractmethod
    def desvincular_sala(self, usuario_id: str, codigo: str) -> None:
        """Remove só o vínculo desta conta com esta sala (sair da sala, issue #216)."""

    @abstractmethod
    def apagar_vinculos_sala(self, codigo: str) -> int:
        """Remove os vínculos de todas as contas com esta sala (apagar a sala, issue #216).

        Devolve quantos vínculos saíram. `usuario_salas` não tem FK para `salas`, então
        apagar a sala não limpa os vínculos sozinho no banco.
        """


class RepositorioAuthMemoria(RepositorioAuth):
    """Tudo em dicionários do processo: perde tudo ao reiniciar o servidor."""

    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._por_id: dict[str, Usuario] = {}
        self._por_email: dict[str, str] = {}             # email -> usuario_id
        self._sessoes: dict[str, Sessao] = {}            # sha256(token) -> Sessao
        self._salas: dict[str, list[dict]] = {}          # usuario_id -> vínculos, o mais recente primeiro

    def criar_usuario(self, usuario: Usuario) -> None:
        with self._trava:
            if usuario.email in self._por_email:
                raise EmailJaCadastrado(usuario.email)
            self._por_id[usuario.id] = copy.deepcopy(usuario)
            self._por_email[usuario.email] = usuario.id

    def obter_por_id(self, usuario_id: str) -> Usuario | None:
        with self._trava:
            u = self._por_id.get(usuario_id)
            return copy.deepcopy(u) if u else None

    def obter_por_email(self, email: str) -> Usuario | None:
        with self._trava:
            uid = self._por_email.get(email)
            u = self._por_id.get(uid) if uid else None
            return copy.deepcopy(u) if u else None

    def atualizar_usuario(self, usuario: Usuario) -> None:
        with self._trava:
            atual = self._por_id.get(usuario.id)
            if atual is None:
                return
            atual.nome = usuario.nome
            atual.bairro_padrao = usuario.bairro_padrao
            atual.transporte_padrao = usuario.transporte_padrao

    def atualizar_senha_hash(self, usuario_id: str, senha_hash: str) -> None:
        with self._trava:
            atual = self._por_id.get(usuario_id)
            if atual is not None:
                atual.senha_hash = senha_hash

    def criar_sessao(self, token_hash: str, sessao: Sessao) -> None:
        with self._trava:
            self._sessoes[token_hash] = copy.deepcopy(sessao)

    def obter_sessao(self, token_hash: str) -> Sessao | None:
        with self._trava:
            s = self._sessoes.get(token_hash)
            return copy.deepcopy(s) if s else None

    def revogar_sessao(self, token_hash: str, quando: datetime) -> None:
        with self._trava:
            s = self._sessoes.get(token_hash)
            if s is not None and s.revogada_em is None:
                s.revogada_em = quando

    def apagar_sessoes_encerradas(self, agora: datetime) -> int:
        with self._trava:
            encerradas = [
                h for h, s in self._sessoes.items()
                if s.expira_em <= agora or (s.revogada_em is not None and s.revogada_em <= agora)
            ]
            for h in encerradas:
                del self._sessoes[h]
            return len(encerradas)

    def vincular_sala(self, usuario_id: str, codigo: str, papel: str, quando: datetime) -> None:
        with self._trava:
            atuais = self._salas.get(usuario_id, [])
            if any(s["codigo"] == codigo and s["papel"] == PAPEL_ORGANIZADOR for s in atuais):
                papel = PAPEL_ORGANIZADOR
            restantes = [s for s in atuais if s["codigo"] != codigo]
            self._salas[usuario_id] = [{"codigo": codigo, "papel": papel, "vinculado_em": quando}, *restantes]

    def listar_salas(self, usuario_id: str, limite: int | None = LIMITE_SALAS_VINCULADAS) -> list[dict[str, str]]:
        with self._trava:
            itens = self._salas.get(usuario_id, [])
            if limite is not None:
                itens = itens[:limite]
            return [{"codigo": s["codigo"], "papel": s["papel"]} for s in itens]

    def desvincular_sala(self, usuario_id: str, codigo: str) -> None:
        cod = (codigo or "").strip().upper()
        with self._trava:
            if usuario_id in self._salas:
                self._salas[usuario_id] = [s for s in self._salas[usuario_id] if s["codigo"] != cod]

    def apagar_vinculos_sala(self, codigo: str) -> int:
        cod = (codigo or "").strip().upper()
        if not cod:
            return 0
        removidos = 0
        with self._trava:
            for usuario_id, itens in list(self._salas.items()):
                restantes = [s for s in itens if s["codigo"] != cod]
                removidos += len(itens) - len(restantes)
                self._salas[usuario_id] = restantes
        return removidos
