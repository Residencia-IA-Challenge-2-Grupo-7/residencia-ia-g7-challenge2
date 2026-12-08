"""Regras das salas (guia oficial, Telas 1 a 3): criar, entrar com os 4 campos, confirmar em segredo, cruzar
horários, gerar os cartões, votar e fechar com "Rolê orquestrado com sucesso!".

Quem pode o quê:

| Ação                         | Precisa de                        | Regra                                            |
|------------------------------|-----------------------------------|--------------------------------------------------|
| Criar sala                   | declarar 18+                      | RF-01, RF-03                                     |
| Entrar com os 4 campos       | código da sala, declarar 18+      | até 20 pessoas; menor de idade não é guardado    |
| Corrigir, confirmar, ver o próprio perfil | token do participante | o teto só volta para o dono                    |
| Gerar sugestões, fechar votação | token do organizador           | pelo menos 2 perfis confirmados                  |
| Votar                        | token do participante confirmado  | votação múltipla; pode trocar o voto até fechar  |

Tokens: `secrets.token_urlsafe`, devolvidos uma vez; só o SHA-256 fica guardado.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import threading
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlencode

from src.agentes import pessoal as agente_pessoal
from src.agentes.contratos import Membro
from src.agentes.grafo import cofre_da_sala, executar, executar_fluxo_multiagente
from src.agentes.llm import ClienteLLM, modo_offline
from src.interpretador.campos import PerfilInterpretado, interpretar_campos, interpretar_preferencias
from src.salas import integracoes as integ
from src.salas import sugestoes as motor
from src.salas.janelas import JanelaComum, cruzar
from src.salas.modelos import (COLETANDO, LIMITE_PARTICIPANTES, MINIMO_PARTICIPANTES, ORQUESTRADO, VOTACAO,
                               Participante, Resultado, Sala, Sugestao)
from src.state import Repositorio, obter_repositorio

logger = logging.getLogger("orquestrador.salas")

INTERVALO_EXPURGO = timedelta(hours=1)  # no máximo um expurgo LGPD por hora em cada processo
FUSO = timezone(timedelta(hours=-3))  # America/Sao_Paulo, sem horário de verão desde 2019
ALFABETO_CODIGO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sem 0/O e 1/I, para ditar o código sem erro
PREFIXO_CODIGO = "ROLE-"  # formato da issue #43 e do guia: ROLE-7KQ2 (32^4 ≈ 1 milhão de códigos)
MENSAGEM_SUCESSO = "🎉 Rolê orquestrado com sucesso!"
MOTOR_MULTIAGENTE = "multiagente_langgraph"
MOTOR_REGRAS = "regras"


class ErroSala(Exception):
    def __init__(self, status: int, mensagem: str, extra: dict | None = None):
        super().__init__(mensagem)
        self.status = status
        self.mensagem = mensagem
        self.extra = extra or {}


def agora_local() -> datetime:
    return datetime.now(FUSO).replace(tzinfo=None)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _confere(token: str | None, guardado: str) -> bool:
    return bool(token) and hmac.compare_digest(_hash(token), guardado)


def _nome(nome: str, campo: str) -> str:
    nome = " ".join((nome or "").split())
    if not 1 <= len(nome) <= 40:
        raise ErroSala(422, f"{campo} precisa ter de 1 a 40 caracteres.")
    return nome


_ROTULO_TIPO_CAMPO = {
    "Bar / Boteco / Pub": "bar",
    "Restaurante / Gastronomia": "restaurante",
    "Cafeteria / Doceria": "cafeteria",
    "Experiência / Evento": "evento",
    "Ao Ar Livre / Parque": "parque",
    "Esporte / Lazer Ativo": "esporte",
    "Arte / Cultura": "galeria",
    "Turismo / Patrimônio": "turismo",
}
_ROTULO_VIBE_CAMPO = {
    "Calmo / Bom para Conversar": "calmo",
    "Animado / Galera": "animado",
    "Romântico / Date": "romântico",
    "Baratinho": "baratinho",
    "Cultural / Alternativo": "alternativo",
    "Ao Ar Livre": "ar livre",
    "Kid Friendly": "crianças",
}
_ROTULO_TRANSPORTE_CAMPO = {
    "publico": "metrô/ônibus",
    "app": "Uber",
    "carro": "carro",
    "carona": "carona",
    "a_pe": "a pé",
    "bike": "bike",
}
_ROTULO_RESTRICAO_CAMPO = {
    "alim_vegetariano": "vegetariano",
    "alim_vegano": "vegano",
    "alim_sem_gluten": "sem glúten",
    "alim_sem_lactose": "sem lactose",
    "acess_entrada_sem_degrau": "acessibilidade",
}


def _fmt_hora_campo(dt: datetime, *, eh_fim_meia_noite: bool = False) -> str:
    if eh_fim_meia_noite:
        return "24h"
    base = f"{dt.hour}h{dt.minute:02d}" if dt.minute else f"{dt.hour}h"
    if 1 <= dt.hour <= 5:
        return f"{base} da madrugada"
    if dt.hour == 6:
        return f"{base} da manhã"
    return base


def _formatar_janelas_para_campos(janelas) -> str:
    """Converte `JanelaResolvida[]` em texto determinístico com data exata (`dd/mm`) que
    `interpretar_campos` relê fielmente sem drift de datas relativas (`hoje`/`amanhã`) e sem
    deslocar horários matinais/madrugada (`01h–06h`)."""
    partes = []
    for j in janelas or []:
        eh_meia_noite = j.fim.hour == 0 and j.fim.minute == 0 and j.fim.date() > j.inicio.date()
        prefixo = "" if j.disponivel else "não posso "
        partes.append(
            f"{prefixo}{j.inicio:%d/%m} das {_fmt_hora_campo(j.inicio)} às "
            f"{_fmt_hora_campo(j.fim, eh_fim_meia_noite=eh_meia_noite)}"
        )
    return "; ".join(partes)


def _formatar_preferencias_para_campos(perfil: PerfilInterpretado) -> str:
    """Reconstrói o campo 4 a partir apenas do `PerfilInterpretado` (sem persistir texto bruto, ADR 0008),
    preservando todos os tipos, vibes, restrições duras, meios de transporte e pet friendly."""
    p = perfil.preferencias
    partes: list[str] = []
    if p.texto_busca:
        partes.append(p.texto_busca)

    atual = interpretar_preferencias(", ".join(partes)) if partes else None
    tipos_atuais = set(atual.tipos) if atual else set()
    vibes_atuais = set(atual.vibes) if atual else set()
    restr_atuais = set(atual.restricoes) if atual else set()
    transp_atuais = set(atual.transporte) if atual else set()

    for t in p.tipos:
        if t not in tipos_atuais:
            rotulo = _ROTULO_TIPO_CAMPO.get(t)
            if rotulo:
                partes.append(rotulo)
    for v in p.vibes:
        if v not in vibes_atuais:
            rotulo = _ROTULO_VIBE_CAMPO.get(v)
            if rotulo:
                partes.append(rotulo)
    for r in p.restricoes:
        if r not in restr_atuais:
            rotulo = _ROTULO_RESTRICAO_CAMPO.get(r)
            if rotulo:
                partes.append(rotulo)
    for m in p.transporte:
        if m not in transp_atuais:
            rotulo = _ROTULO_TRANSPORTE_CAMPO.get(m)
            if rotulo:
                partes.append(f"vou de {rotulo}")
    if p.pet and not (atual and atual.pet):
        partes.append("pet friendly")
    return ", ".join(partes)


def adaptar_sala_para_multiagente(sala: Sala, agora: datetime | None = None) -> dict:
    """Adaptador dos participantes confirmados da `Sala` para o contrato `dados_sala` de
    `executar_fluxo_multiagente` (`src/agentes/grafo.py`, issue #94).

    Constrói a entrada estritamente a partir do `PerfilInterpretado` já confirmado (RA, janelas
    com datas resolvidas, teto e preferências — sem persistir endereços ou textos brutos, ADR 0008).
    Os dados alimentam apenas o Cofre interno do grafo e nunca entram no `MultiAgentState` nem no
    painel público (RNF-02).
    """
    confirmados = sala.confirmados()
    if len(confirmados) < MINIMO_PARTICIPANTES:
        raise ValueError("É preciso pelo menos 2 participantes confirmados para executar o fluxo multiagente.")
    ref = agora or agora_local()
    membros: list[dict] = []
    for p in confirmados:
        pf = p.perfil
        assert pf is not None
        membros.append({
            "nome": p.nome,
            "usuario": f"sala:{sala.codigo}:{p.id}",
            "origem": pf.ra or "",
            "horarios": _formatar_janelas_para_campos(pf.janelas),
            "teto": str(pf.teto) if pf.teto is not None else "",
            "preferencias": _formatar_preferencias_para_campos(pf),
        })
    return {"codigo": sala.codigo, "agora": ref, "membros": membros}


def _mapear_cartoes_multiagente(
    cartoes: list[dict],
    janelas_comuns: list[JanelaComum],
    perfis: dict[str, PerfilInterpretado],
    lugares_por_id: dict[str, dict],
    *,
    sala_codigo: str = "",
    nomes_por_pid: dict[str, str] | None = None,
    agora: datetime | None = None,
    store=None,
) -> list[Sugestao]:
    """Mapeia os cartões públicos do grafo multiagente para instâncias `Sugestao` da sala,
    preenchendo `por_participante` de forma sigilosa no servidor (chaveado por `participante_id`, RF-15/RNF-02)."""
    perfis_efetivos = perfis
    if store is not None and agora is not None:
        nomes_sala = list((nomes_por_pid or {}).values())
        perfis_efetivos = {}
        for i, (pid, pf) in enumerate(perfis.items(), 1):
            m = Membro(id=f"m{i}", usuario=f"sala:{sala_codigo}:{pid}",
                       nome=(nomes_por_pid or {}).get(pid, pid), perfil=pf)
            efetivo, _ = agente_pessoal.antes_do_role(m, store, agora, nomes_sala)
            perfis_efetivos[pid] = efetivo

    sugestoes: list[Sugestao] = []
    for i, c in enumerate(cartoes):
        lid = str(c["lugar_id"])
        lugar = lugares_por_id.get(lid, {})
        consumo = Decimal(str(c.get("consumo_estimado_rs", c.get("custo_medio_rs", 0)))).quantize(Decimal("0.01"))
        faixa = c.get("faixa_gasto_rs") or {}
        gasto_min = Decimal(str(faixa.get("min", consumo))).quantize(Decimal("0.01"))
        gasto_max = Decimal(str(faixa.get("max", consumo))).quantize(Decimal("0.01"))
        ini = datetime.fromisoformat(c["inicio"]) if isinstance(c["inicio"], str) else c["inicio"]
        fim = datetime.fromisoformat(c["fim"]) if isinstance(c["fim"], str) else c["fim"]

        # Calcula custo e tempo individuais no servidor (nunca vai para o painel público).
        # Limite superior exclusivo em `ini` + verificação de `fim <= jc.fim` evita casar
        # uma janela anterior adjacente (ex.: 14h–18h vs lugar que abre às 18h–22h).
        presentes = sorted(janelas_comuns[0].presentes) if janelas_comuns else sorted(perfis_efetivos)
        for jc in janelas_comuns:
            if jc.inicio <= ini < jc.fim and fim <= jc.fim:
                presentes = sorted(jc.presentes)
                break
        por_participante: dict[str, dict] = {}
        if lugar:
            for pid in presentes:
                pf = perfis_efetivos.get(pid)
                if pf is None:
                    continue
                d = motor._deslocamento(pf, lugar, ini)
                por_participante[pid] = (
                    {"modo": d["modo"], "minutos": d["minutos"],
                     "gasto_total_rs": str((consumo + d["custo_ida_volta"]).quantize(Decimal("0.01")))}
                    if d else None
                )

        sugestoes.append(
            Sugestao(
                id=str(c.get("id") or motor.LETRAS[i]),
                posicao=int(c.get("posicao") or (i + 1)),
                lugar_id=lid,
                nome=str(c.get("nome") or lugar.get("nome", "")),
                tipo=str(c.get("tipo") or lugar.get("tipo_de_role", "")),
                ra=c.get("ra"),
                regiao_texto=str(c.get("regiao_administrativa") or lugar.get("regiao_administrativa", "")),
                endereco=str(c.get("endereco") or lugar.get("endereco", "")),
                inicio=ini,
                fim=fim,
                horario_texto=str(c.get("horario") or ""),
                horario_situacao=str(c.get("horario_situacao") or "aberto"),
                contagem=str(c.get("quantos_podem") or ""),
                consumo_rs=consumo,
                gasto_min=gasto_min,
                gasto_max=gasto_max,
                tempo_medio_min=c.get("tempo_medio_chegada_min"),
                tempo_max_min=c.get("tempo_maximo_chegada_min"),
                nota_justica=float(c.get("nota_justica") or 0.0),
                pontuacao=float(c.get("pontuacao") or 0.0),
                explicacao=str(c.get("explicacao") or c.get("por_que_combina") or ""),
                tiktok_url=c.get("tiktok_url"),
                fonte=str(c.get("fonte") or integ.formatar_fonte_lugar(lugar)),
                fonte_tipo=str(c.get("fonte_tipo") or lugar.get("fonte_tipo") or "tiktok"),
                vibes=list(c.get("vibes") or []),
                por_participante=por_participante,
                titulo=str(c.get("titulo") or c.get("nome") or ""),
                resumo_acesso=str(c.get("resumo_acesso") or ""),
                por_que_combina=str(c.get("por_que_combina") or ""),
                texto_por=str(c.get("texto_por") or "reserva_por_regras"),
            )
        )
    return sugestoes


def _remapear_por_participante(sugestoes: list[Sugestao], mapa_membro_para_pid: dict[str, str]) -> list[Sugestao]:
    """Remapeia as chaves privadas de `s.por_participante` de `m1..mN` (Cofre) de volta para `Participante.id`
    para que `GET /api/salas/{codigo}/participantes/{pid}` devolva `meu_custo_e_tempo` corretamente (RF-15/RNF-02)."""
    for s in sugestoes:
        s.por_participante = {
            mapa_membro_para_pid.get(mid, mid): dados
            for mid, dados in (s.por_participante or {}).items()
        }
    return sugestoes


def _enriquecer_fallback(sugestoes: list[Sugestao], *, texto_por: str = "fallback_deterministico") -> list[Sugestao]:
    """Garante os campos textuais de cartão (`titulo`, `resumo_acesso`, `por_que_combina`) também no fallback/regras."""
    for s in sugestoes:
        if not s.titulo:
            s.titulo = s.nome
        if not s.resumo_acesso:
            s.resumo_acesso = (
                "Fica no meio do caminho para o grupo."
                if s.nota_justica >= 70
                else "Confira no seu painel individual o tempo estimado de chegada."
            )
        if not s.por_que_combina:
            s.por_que_combina = s.explicacao
        if not s.texto_por:
            s.texto_por = texto_por
    return sugestoes


def _flag_multiagente_ativa() -> bool:
    """Lê `ROLES_USAR_MULTIAGENTE` (padrão ativo; '0'/'false'/'off'/'nao' desliga o grafo e usa apenas regras)."""
    bruto = (os.environ.get("ROLES_USAR_MULTIAGENTE") or "").strip().lower()
    if bruto in {"0", "false", "nao", "não", "no", "off"}:
        return False
    return True


class GerenciadorSalas:
    def __init__(self, repo: Repositorio | None = None, relogio=agora_local, llm_horarios=None,
                 lugares: list[dict] | None = None, cliente_llm: ClienteLLM | None = None,
                 busca: str | None = None, store=None, usar_multiagente: bool | None = None,
                 incluir_base_aberta: bool | None = None):
        self.repo = repo or obter_repositorio()
        self.relogio = relogio
        self.llm_horarios = llm_horarios  # cliente do ADR 0007, só como reserva do campo de horários
        self._lugares = lugares
        self.cliente_llm = cliente_llm
        self.busca = busca
        self._store = store
        self.usar_multiagente = usar_multiagente
        self.incluir_base_aberta = incluir_base_aberta
        self._ultimo_expurgo: datetime | None = None
        self._trava_expurgo = threading.Lock()

    def _deve_usar_multiagente(self) -> bool:
        return self.usar_multiagente if self.usar_multiagente is not None else _flag_multiagente_ativa()

    @property
    def lugares(self):
        return self._lugares if self._lugares is not None else integ.carregar_lugares()

    # ------------------------------------------------------------ leitura e escrita

    def _sala(self, codigo: str) -> Sala:
        sala = self.repo.obter((codigo or "").strip().upper())
        if sala is None:
            raise ErroSala(404, "Sala não encontrada. Confira o código do convite.")
        return sala

    def _participante(self, sala: Sala, pid: str, token: str | None) -> Participante:
        p = sala.participantes.get(pid)
        if p is None or not _confere(token, p.token_hash):
            raise ErroSala(403, "Participante ou token inválido.")
        return p

    def _organizador(self, sala: Sala, token: str | None) -> None:
        if not _confere(token, sala.token_organizador_hash):
            raise ErroSala(403, "Só quem criou a sala pode fazer isso.")

    def confere_organizador(self, codigo: str, token: str | None) -> bool:
        """Diz se `token` é o token de organizador da sala `codigo`, sem lançar erro.

        Sala inexistente e token errado dão o mesmo `False`: quem pergunta não descobre se o código existe.
        Usado pelo vínculo de conta (`POST /api/auth/salas`) para provar o papel de organizador.
        Sem token nem lê o banco: no Supabase, `obter` remonta a sala inteira só para ser descartada.
        """
        if not token:
            return False
        sala = self.repo.obter((codigo or "").strip().upper())
        return sala is not None and _confere(token, sala.token_organizador_hash)

    def _novo_codigo(self) -> str:
        for _ in range(50):
            codigo = PREFIXO_CODIGO + "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(4))
            if not self.repo.existe(codigo):
                return codigo
        raise ErroSala(503, "Não foi possível gerar um código de sala agora. Tente de novo.")

    # ------------------------------------------------------------ descarte LGPD (ADR 0008)

    def expurgar_se_preciso(self) -> int | None:
        """Apaga as salas vencidas, se o último expurgo deste processo foi há mais de `INTERVALO_EXPURGO`.

        Roda em background depois de criar sala (`BackgroundTasks`), então nunca pode derrubar nada: erro vira
        um aviso no log (só o tipo do erro, sem dados de ninguém) e a próxima criação tenta de novo.
        Devolve quantas salas saíram, ou None se não era hora, se outro expurgo já estava rodando ou se falhou.
        """
        if not self._trava_expurgo.acquire(blocking=False):
            return None  # outra requisição já está expurgando
        try:
            agora = self.relogio()
            if self._ultimo_expurgo is not None and agora - self._ultimo_expurgo < INTERVALO_EXPURGO:
                return None
            try:
                removidas = self.repo.apagar_expiradas(agora)
            except Exception as erro:  # noqa: BLE001 - tarefa de fundo: registrar e seguir
                logger.warning("Expurgo LGPD falhou (%s); tenta de novo na próxima sala criada.",
                               type(erro).__name__)
                return None
            self._ultimo_expurgo = agora
            if removidas:
                logger.info("Expurgo LGPD: %d sala(s) vencida(s) apagada(s).", removidas)
            return removidas
        finally:
            self._trava_expurgo.release()

    # ------------------------------------------------------------ Tela 1: criar sala

    def criar_sala(self, nome_role: str, organizador: str, maior_de_idade: bool) -> tuple[Sala, str]:
        if not maior_de_idade:
            raise ErroSala(403, "O Orquestrador de Rolês é só para maiores de 18 anos. Nenhum dado foi guardado.")
        nome_role = " ".join((nome_role or "").split())
        if not 1 <= len(nome_role) <= 80:
            raise ErroSala(422, "O nome do rolê precisa ter de 1 a 80 caracteres.")
        token = secrets.token_urlsafe(24)
        sala = Sala(codigo=self._novo_codigo(), nome_role=nome_role, organizador_nome=_nome(organizador, "O nome"),
                    token_organizador_hash=_hash(token), criado_em=self.relogio())
        self.repo.salvar(sala)
        return sala, token

    # ------------------------------------------------------------ Tela 2: os 4 campos secretos

    def entrar(self, codigo: str, nome: str, maior_de_idade: bool, origem: str, horarios: str, teto: str,
               preferencias: str) -> tuple[Participante, str]:
        sala = self._sala(codigo)
        if not maior_de_idade:
            raise ErroSala(403, "O Orquestrador de Rolês é só para maiores de 18 anos. Nenhum dado foi guardado.")
        if sala.status == ORQUESTRADO:
            raise ErroSala(409, "Este rolê já foi orquestrado. Peça ao organizador para criar outra sala.")
        if len(sala.participantes) >= LIMITE_PARTICIPANTES:
            raise ErroSala(409, f"A sala já tem {LIMITE_PARTICIPANTES} pessoas, o máximo permitido.")
        nome = _nome(nome, "O nome")
        if any(p.nome.casefold() == nome.casefold() for p in sala.participantes.values()):
            raise ErroSala(409, "Já tem alguém com esse nome na sala. Use um apelido ou sobrenome.")
        perfil = interpretar_campos(origem, horarios, teto, preferencias, agora=self.relogio(), llm=self.llm_horarios)
        token = secrets.token_urlsafe(24)
        pid = secrets.token_hex(6)
        p = Participante(id=pid, nome=nome, token_hash=_hash(token), perfil=perfil, criado_em=self.relogio())
        sala.participantes[pid] = p
        self.repo.salvar(sala)
        return p, token

    def corrigir(self, codigo: str, pid: str, token: str | None, origem: str, horarios: str, teto: str,
                 preferencias: str) -> Participante:
        sala = self._sala(codigo)
        p = self._participante(sala, pid, token)
        if sala.status == ORQUESTRADO:
            raise ErroSala(409, "Este rolê já foi orquestrado.")
        p.perfil = interpretar_campos(origem, horarios, teto, preferencias, agora=self.relogio(), llm=self.llm_horarios)
        p.confirmado = False
        sala.votos.pop(pid, None)
        self.repo.salvar(sala)
        return p

    def confirmar(self, codigo: str, pid: str, token: str | None) -> Participante:
        sala = self._sala(codigo)
        p = self._participante(sala, pid, token)
        if p.perfil is None or p.perfil.pendencias:
            raise ErroSala(422, "Ainda falta responder algumas perguntas antes de confirmar.",
                           {"pendencias": p.perfil.pendencias if p.perfil else {}})
        p.confirmado = True
        self.repo.salvar(sala)
        return p

    def visao_do_participante(self, codigo: str, pid: str, token: str | None) -> dict:
        """O que só o dono vê: o perfil inteiro (com o teto) e o próprio custo e tempo em cada cartão (RF-15)."""
        sala = self._sala(codigo)
        p = self._participante(sala, pid, token)
        return {
            "participante_id": p.id, "nome": p.nome, "confirmado": p.confirmado,
            "perfil": p.perfil.para_dono() if p.perfil else None,
            "meus_votos": sala.votos.get(pid, []),
            "meu_custo_e_tempo": {s.id: s.por_participante.get(pid) for s in sala.sugestoes},
        }

    # ------------------------------------------------------------ Tela 3: painel, sugestões e votação

    def painel(self, codigo: str) -> dict:
        return self._painel(self._sala(codigo))

    def _painel(self, sala: Sala) -> dict:
        """O que todo o grupo vê. Nunca inclui teto, origem, horários individuais nem quem votou em quê."""
        confirmados = sala.confirmados()
        placar = Counter(o for ops in sala.votos.values() for o in ops)
        r = sala.resultado
        return {
            "codigo": sala.codigo, "nome_role": sala.nome_role, "organizador": sala.organizador_nome,
            "status": sala.status, "link_convite": f"/?codigo={sala.codigo}",
            "limite_participantes": LIMITE_PARTICIPANTES,
            "participantes": [{"id": p.id, "nome": p.nome, "preencheu": p.confirmado}
                              for p in sala.participantes.values()],
            "preencheram": f"{len(confirmados)} de {len(sala.participantes)}",
            "pode_gerar_sugestoes": len(confirmados) >= MINIMO_PARTICIPANTES and sala.status != ORQUESTRADO,
            "janela_escolhida": ({"horario": sala.janelas_comuns[0].texto(), "quantos_podem": sala.janelas_comuns[0].contagem}
                                 if sala.janelas_comuns else None),
            "sugestoes": [s.publico() for s in sala.sugestoes],
            "placar": {s.id: placar.get(s.id, 0) for s in sala.sugestoes},
            "votaram": f"{len(sala.votos)} de {len(confirmados)}",
            "resultado": ({"sugestao_id": r.sugestao_id, "votos": r.votos,
                           "desempate_por_justica": r.desempate_por_justica, "mensagem": r.mensagem,
                           "resumo_whatsapp": r.resumo_whatsapp,
                           "link_agenda": self._link_agenda(sala, r.sugestao_id)} if r else None),
            "avisos": sala.avisos,
            "motor": sala.motor,
            "trace_url": sala.trace_url,
        }

    def gerar_sugestoes(self, codigo: str, token_organizador: str | None) -> dict:
        sala = self._sala(codigo)
        self._organizador(sala, token_organizador)
        if sala.status == ORQUESTRADO:
            raise ErroSala(409, "A votação já foi fechada.")
        confirmados = sala.confirmados()
        if len(confirmados) < MINIMO_PARTICIPANTES:
            raise ErroSala(409, "É preciso pelo menos 2 pessoas com os dados confirmados. Convide mais alguém!")
        agora = self.relogio()
        perfis = {p.id: p.perfil for p in confirmados}
        sala.janelas_comuns = cruzar({pid: pf.janelas for pid, pf in perfis.items()}, agora)
        lugares = list(self.lugares)
        lugares_por_id = {str(l["id"]): l for l in lugares}

        usar_grafo = self._deve_usar_multiagente()
        motor_usado = MOTOR_MULTIAGENTE if usar_grafo else MOTOR_REGRAS
        trace_url: str | None = None
        avisos: list[str] = []
        sugestoes: list[Sugestao] = []

        if not sala.janelas_comuns:
            avisos.append("Não há horário em que pelo menos 2 pessoas possam. Que tal ampliar os dias?")
        elif not usar_grafo:
            res = motor.gerar(perfis, sala.janelas_comuns, lugares, agora)
            sugestoes = _enriquecer_fallback(res.sugestoes, texto_por="motor_deterministico")
            avisos.extend(res.avisos)
        else:
            cofre = cofre_da_sala(sala, lugares, agora, store=self._store)
            mapa_membro_para_pid = {f"m{i}": p.id for i, p in enumerate(confirmados, 1)}
            cliente_criado = self.cliente_llm is None
            cliente = ClienteLLM(offline=modo_offline()) if cliente_criado else self.cliente_llm
            busca = self.busca or (os.environ.get("AGENTES_BUSCA") or "").strip().lower() or None
            final = None
            erro_grafo: Exception | None = None
            usar_aberta = (self._lugares is None) if self.incluir_base_aberta is None else self.incluir_base_aberta
            try:
                final = executar(cofre, cliente, busca=busca, thread_id=sala.codigo,
                                 incluir_base_aberta=usar_aberta)
            except Exception as exc:
                erro_grafo = exc
                logger.warning("Falha no fluxo multiagente da sala %s (%s); acionando fallback determinístico.",
                               sala.codigo, type(exc).__name__)
            finally:
                if cliente_criado and hasattr(cliente.sessao, "close"):
                    try:
                        cliente.sessao.close()
                    except Exception:
                        pass

            if isinstance(final, dict):
                trace_url = final.get("trace_url")
                if cofre.sugestoes:
                    sugestoes = _remapear_por_participante(list(cofre.sugestoes), mapa_membro_para_pid)
                else:
                    cartoes_grafo = final.get("resultado_final_cartoes") or []
                    if cartoes_grafo:
                        sugestoes = _mapear_cartoes_multiagente(
                            cartoes_grafo,
                            sala.janelas_comuns,
                            perfis,
                            lugares_por_id=cofre.lugares or lugares_por_id,
                            sala_codigo=sala.codigo,
                            nomes_por_pid={p.id: p.nome for p in confirmados},
                            agora=agora,
                            store=self._store,
                        )
                if sugestoes:
                    motor_usado = MOTOR_MULTIAGENTE
                    if len(sugestoes) < 3:
                        avisos.append("Encontramos menos de 3 opções que atendem a todos os critérios do grupo.")

            if not sugestoes:
                motor_usado = MOTOR_REGRAS
                res = motor.gerar(perfis, sala.janelas_comuns, lugares, agora)
                sugestoes = _enriquecer_fallback(res.sugestoes)
                avisos.extend(res.avisos)
                if erro_grafo is not None:
                    avisos.append(
                        "O fluxo multiagente ficou indisponível agora; usamos a seleção determinística "
                        "respeitando orçamento e horários."
                    )
                elif sugestoes:
                    avisos.append(
                        "Nenhum local confirmou simultaneamente todas as travas estritas dos agentes; "
                        "exibindo opções filtradas por orçamento e horário para confirmação no local."
                    )

        sala.sugestoes = sugestoes
        sala.avisos = avisos
        sala.motor = motor_usado
        sala.trace_url = trace_url
        sala.votos = {}
        sala.resultado = None
        sala.status = VOTACAO if sala.sugestoes else COLETANDO
        self.repo.salvar(sala)
        return self._painel(sala)

    def votar(self, codigo: str, pid: str, token: str | None, opcoes: list[str]) -> dict:
        sala = self._sala(codigo)
        p = self._participante(sala, pid, token)
        if sala.status != VOTACAO:
            raise ErroSala(409, "A votação não está aberta.")
        if not p.confirmado:
            raise ErroSala(409, "Confirme seus dados antes de votar.")
        validas = {s.id for s in sala.sugestoes}
        escolha = list(dict.fromkeys(o.strip().upper() for o in opcoes))
        if not escolha or any(o not in validas for o in escolha):
            raise ErroSala(422, f"Escolha uma ou mais opções entre {', '.join(sorted(validas))}.")
        sala.votos[pid] = escolha
        if all(c.id in sala.votos for c in sala.confirmados()):
            self._fechar(sala)
        self.repo.salvar(sala)
        return self._painel(sala)

    def fechar_votacao(self, codigo: str, token_organizador: str | None) -> dict:
        sala = self._sala(codigo)
        self._organizador(sala, token_organizador)
        if sala.status != VOTACAO:
            raise ErroSala(409, "A votação não está aberta.")
        self._fechar(sala)
        self.repo.salvar(sala)
        return self._painel(sala)

    def _fechar(self, sala: Sala) -> None:
        """RF-25: vence o mais votado; empate (ou ninguém votou) vai para a melhor nota de justiça e, depois,
        para a melhor posição no ranking."""
        placar = Counter(o for ops in sala.votos.values() for o in ops)
        maior = max((placar.get(s.id, 0) for s in sala.sugestoes), default=0)
        empatados = [s for s in sala.sugestoes if placar.get(s.id, 0) == maior]
        vencedor = sorted(empatados, key=lambda s: (-s.nota_justica, s.posicao))[0]
        s = vencedor
        resumo = "\n".join([
            MENSAGEM_SUCESSO, f"*{sala.nome_role}*", f"📍 {s.nome} ({s.regiao_texto})", f"🏠 {s.endereco}",
            f"🗓️ {s.horario_texto}",
            f"💸 {motor._reais(s.gasto_min)} a {motor._reais(s.gasto_max)} por pessoa, transporte incluído",
            *([f"🎬 {s.tiktok_url}"] if s.tiktok_url else []),
        ])
        sala.resultado = Resultado(sugestao_id=s.id, votos=maior, desempate_por_justica=len(empatados) > 1,
                                   mensagem=MENSAGEM_SUCESSO, resumo_whatsapp=resumo, fechado_em=self.relogio())
        sala.status = ORQUESTRADO

    @staticmethod
    def _link_agenda(sala: Sala, sugestao_id: str) -> str | None:
        """Link do Google Agenda com o lugar e o horário (só dados públicos do cartão)."""
        s = next((x for x in sala.sugestoes if x.id == sugestao_id), None)
        if s is None:
            return None
        datas = f"{s.inicio:%Y%m%dT%H%M%S}/{s.fim:%Y%m%dT%H%M%S}"
        q = urlencode({"action": "TEMPLATE", "text": f"{sala.nome_role} – {s.nome}", "dates": datas,
                       "ctz": "America/Sao_Paulo", "location": s.endereco,
                       "details": f"Orquestrado pelo Orquestrador de Rolês. {s.tiktok_url or ''}".strip()})
        return f"https://calendar.google.com/calendar/render?{q}"
