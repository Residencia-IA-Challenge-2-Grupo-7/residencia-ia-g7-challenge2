"""Regras das salas (guia oficial, Telas 1 a 3): criar, entrar com os 4 campos, confirmar em segredo, cruzar
horários, gerar os cartões, votar e fechar com "Rolê orquestrado com sucesso!".

Quem pode o quê:

| Ação                         | Precisa de                        | Regra                                            |
|------------------------------|-----------------------------------|--------------------------------------------------|
| Criar sala                   | declarar 18+                      | RF-01, RF-03                                     |
| Entrar com os 4 campos       | código da sala, declarar 18+      | até 20 pessoas; menor de idade não é guardado    |
| Corrigir, confirmar, ver o próprio perfil | token do participante | o teto só volta para o dono                    |
| Sair da sala / remover participante | token do próprio participante ou do organizador (outro) | organizador não se remove por esta rota; em votação descarta sugestões/votos; bloqueado após orquestrado e com despesa lançada |
| Apagar sala                  | token do organizador           | apaga a sala inteira e os vínculos `usuario_salas` |
| Gerar sugestões              | token do organizador, ou automático ao completar o esperado | pelo menos 2 perfis confirmados                  |
| Fechar votação               | token do organizador           | pelo menos 2 perfis confirmados                  |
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
import time
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlencode

from src.agentes import pessoal as agente_pessoal
from src.agentes import validacao
from src.orquestracao.contratos import AtualizacaoLog, ItemPreferencia, ItemRestricao, Membro
from src.orquestracao.grafo import cofre_da_sala, executar, executar_fluxo_multiagente
from src.orquestracao.llm import ClienteLLM, modo_offline
from src.financas.divisao_conta import ItemConta, dividir_despesa
from src.financas.pix import ErroPix, gerar_pix, ler_campos, normalizar_chave
from src.interpretador.campos import PerfilInterpretado, interpretar_campos, interpretar_preferencias
from src.interpretador.numeros import canon
from src.salas import integracoes as integ
from src.salas import explicacao
from src.salas import sugestoes as motor
from src.salas.experimentos import metricas_experimentos, resolver_experimento_sala
from src.telemetria.langfuse_agentes import (observar_agente, registrar_motor_regras, registrar_score_trace,
                                             registrar_span_agente)
from src.salas.janelas import JanelaComum, cruzar
from src.salas.modelos import (COLETANDO, LIMITE_PARTICIPANTES, MINIMO_PARTICIPANTES, ORQUESTRADO, VOTACAO,
                               DespesaPosRole, ItemDespesa, Participante, RateioDespesa, Resultado, Sala, Sugestao,
                               url_fonte_verificavel)
from src.salas.repositorio import Repositorio, obter_repositorio, obter_store_log_pessoal
from src.telemetria.metricas_operacionais import metricas_operacionais
from src.telemetria.telemetria import flush_telemetria

logger = logging.getLogger("orquestrador.salas")

INTERVALO_EXPURGO = timedelta(hours=1)  # no máximo um expurgo LGPD por hora em cada processo
FUSO = timezone(timedelta(hours=-3))  # America/Sao_Paulo, sem horário de verão desde 2019
ALFABETO_CODIGO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sem 0/O e 1/I, para ditar o código sem erro
PREFIXO_CODIGO = "ROLE-"  # formato da issue #43 e do guia: ROLE-7KQ2 (32^4 ≈ 1 milhão de códigos)
MENSAGEM_SUCESSO = "🎉 Rolê orquestrado com sucesso!"
AVISO_FALHA_GERACAO_AUTO = (
    "A geração automática das sugestões falhou agora; nada foi gerado. "
    "Quem criou a sala pode gerar as sugestões pelo botão."
)
AVISO_CONFERENCIA_PIX = "Confira o nome de quem recebe e o valor no app do seu banco antes de confirmar o Pix."
# Issue #216: genérico de propósito — o painel é público e não nomeia quem saiu (RNF-02).
AVISO_PARTICIPANTE_REMOVIDO_VOTACAO = (
    "Um participante saiu ou foi removido durante a votação; as sugestões e os votos foram "
    "descartados. Quem criou a sala pode gerar as sugestões de novo pelo botão."
)
MAX_VALOR_DESPESA_RS = Decimal("99999999.99")  # compatível com NUMERIC(10, 2) em schema.sql
MOTOR_MULTIAGENTE = "multiagente_langgraph"
MOTOR_REGRAS = "regras"


def _mascarar_chave_pix(chave: str, tipo: str) -> str:
    """Mascara a chave Pix para exibição segura em listagens sem expor PII bruta (RNF-01/RNF-02)."""
    if tipo == "email" and "@" in chave:
        local, dominio = chave.split("@", 1)
        visivel = local[:2] if len(local) > 2 else local[:1]
        return f"{visivel}***@{dominio}"
    if tipo == "cpf" and len(chave) == 11:
        return f"***.{chave[3:6]}.{chave[6:9]}-**"
    if tipo == "cnpj" and len(chave) == 14:
        return f"**.{chave[2:5]}.{chave[5:8]}/****-{chave[-2:]}"
    if tipo == "telefone" and len(chave) >= 8:
        return f"{chave[:5]}*****{chave[-4:]}"
    if len(chave) >= 12:
        return f"{chave[:8]}...{chave[-4:]}"
    return "***"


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


def chave_usuario_auth(usuario_id: str) -> str:
    """Deriva chave pseudonimizada estável para o log pessoal a partir do ID da conta (RNF-02)."""
    return f"u:{hashlib.sha256(usuario_id.encode('utf-8')).hexdigest()[:24]}"


def _confere(token: str | None, guardado: str) -> bool:
    return bool(token) and hmac.compare_digest(_hash(token), guardado)


def _nome(nome: str, campo: str) -> str:
    nome = " ".join((nome or "").split())
    if not 1 <= len(nome) <= 40:
        raise ErroSala(422, f"{campo} precisa ter de 1 a 40 caracteres.")
    return nome


def _validar_participantes_esperados(quantidade: object, minimo_atual: int = 0) -> int | None:
    """None = o criador não definiu; senão entre o mínimo e o limite da sala, nunca abaixo de
    quem já está dentro dela (participantes já cadastrados, confirmados ou não)."""
    if quantidade is None:
        return None
    if isinstance(quantidade, bool) or not isinstance(quantidade, int):
        raise ErroSala(422, "O número de pessoas precisa ser um número inteiro.")
    if not MINIMO_PARTICIPANTES <= quantidade <= LIMITE_PARTICIPANTES:
        raise ErroSala(
            422,
            f"O rolê precisa ter entre {MINIMO_PARTICIPANTES} e {LIMITE_PARTICIPANTES} pessoas.",
        )
    if quantidade < minimo_atual:
        raise ErroSala(422, f"Já há {minimo_atual} pessoas na sala; o mínimo agora é esse número.")
    return quantidade


def vetos_avaliados(final: dict, cofre) -> Counter:
    """{motivo: lugares} somando todas as voltas do grafo: a Validação refeita sobre tudo o que a Pesquisa trouxe
    (`vistos`), com os trajetos que a Logística já calculou no cofre (issue #189). A contagem da última volta não
    serve: na volta final a Pesquisa costuma não ter candidato novo, e ela vem zerada. Sem nada avaliado, usa a
    triagem da base. Só contagens: nada de quem barrou o quê (RNF-02)."""
    vistos = [{"id": i} for i in (final.get("vistos") or []) if i in cofre.lugares]
    if vistos:
        contagem = validacao.validar_candidatos_regras(vistos, cofre=cofre).contagem
        if any(contagem.values()):
            return Counter({m: n for m, n in contagem.items() if n})
    return Counter(validacao.triagem_sem_deslocamento(cofre).values())


def _montar_motivo_sem_sugestoes(descartes: Counter, *, sem_janela: bool = False) -> str:
    """Razão agregada da geração vazia, sem atribuir nada a ninguém (RNF-02)."""
    if sem_janela:
        return (
            "Não encontramos nenhum lugar porque não há um horário em que pelo menos "
            "2 pessoas possam se encontrar. Que tal ampliar os dias e horários de cada um?"
        )
    partes: list[str] = []
    if descartes.get("nao_gratuito"):
        partes.append(f"{descartes['nao_gratuito']} lugares não eram gratuitos (o grupo pediu rolê gratuito)")
    if descartes.get("horario"):
        partes.append(
            f"{descartes['horario']} estavam fechados ou encerrados nos horários em que o grupo pode"
        )
    if descartes.get("orcamento"):
        partes.append(f"{descartes['orcamento']} ficaram acima do orçamento do grupo, transporte incluído")
    if descartes.get("deslocamento"):
        partes.append(f"{descartes['deslocamento']} ficavam longe demais para o grupo (mais de 75 min de viagem)")
    if not partes:
        return (
            "Nenhum lugar da base atendeu ao mesmo tempo ao horário, ao orçamento e às preferências "
            "do grupo. Ampliar os horários ou o orçamento pode liberar mais opções."
        )
    return (
        "Nenhum lugar pôde ser sugerido: " + "; ".join(partes) +
        ". Ampliar os horários ou o orçamento do grupo pode liberar opções."
    )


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
    `executar_fluxo_multiagente` (`src/orquestracao/grafo.py`, issue #94).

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
            "usuario": p.usuario_chave or f"sala:{sala.codigo}:{p.id}",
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
    usuarios_por_pid: dict[str, str] | None = None,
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
            usuario_key = (usuarios_por_pid or {}).get(pid) or f"sala:{sala_codigo}:{pid}"
            m = Membro(id=f"m{i}", usuario=usuario_key,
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
                # O dict `c` do grafo é o `Sugestao.publico()`: ele expõe a
                # fonte verificável em `fonte_url` (qualquer origem) e em
                # `tiktok_url` só para TikTok real (issue #221) — nos dois
                # casos com a mesma URL quando há TikTok. O campo persistido
                # `tiktok_url` guarda essa fonte; o rótulo sai no `publico()`.
                tiktok_url=url_fonte_verificavel(c.get("tiktok_url") or c.get("fonte_url")),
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
        self._trava_despesas = threading.RLock()
        self._ultimo_expurgo: datetime | None = None
        self._trava_expurgo = threading.Lock()
        # Uma geração por sala de cada vez (manual ou automática): sem trava, duplo clique,
        # confirmação repetida e clique do organizador disparavam o grafo em paralelo.
        self._travas_geracao: dict[str, threading.Lock] = {}
        self._travas_lock = threading.Lock()
        self._gerando: set[str] = set()

    def _deve_usar_multiagente(self) -> bool:
        return self.usar_multiagente if self.usar_multiagente is not None else _flag_multiagente_ativa()

    def _obter_store(self):
        return self._store if self._store is not None else obter_store_log_pessoal()

    def _trava_geracao(self, codigo: str) -> threading.Lock:
        cod = (codigo or "").strip().upper()
        with self._travas_lock:
            return self._travas_geracao.setdefault(cod, threading.Lock())

    def _esta_gerando(self, codigo: str) -> bool:
        with self._travas_lock:
            return (codigo or "").strip().upper() in self._gerando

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

    def _autenticar_ator(self, sala: Sala, token: str | None) -> tuple[str, Participante | None]:
        """Identifica o chamador pelo `X-Token`: participante da sala ou organizador."""
        if not token:
            raise ErroSala(403, "Envie o cabeçalho X-Token de participante ou organizador.")
        for p in sala.participantes.values():
            if _confere(token, p.token_hash):
                return "participante", p
        if _confere(token, sala.token_organizador_hash):
            return "organizador", None
        raise ErroSala(403, "Token inválido para esta sala.")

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

    def criar_sala(self, nome_role: str, organizador: str, maior_de_idade: bool,
                   participantes_esperados: int | None = None) -> tuple[Sala, str]:
        if not maior_de_idade:
            raise ErroSala(403, "O Orquestrador de Rolês é só para maiores de 18 anos. Nenhum dado foi guardado.")
        nome_role = " ".join((nome_role or "").split())
        if not 1 <= len(nome_role) <= 80:
            raise ErroSala(422, "O nome do rolê precisa ter de 1 a 80 caracteres.")
        token = secrets.token_urlsafe(24)
        sala = Sala(codigo=self._novo_codigo(), nome_role=nome_role, organizador_nome=_nome(organizador, "O nome"),
                    token_organizador_hash=_hash(token), criado_em=self.relogio(),
                    participantes_esperados=_validar_participantes_esperados(participantes_esperados))
        self.repo.salvar(sala)
        return sala, token

    def definir_participantes_esperados(self, codigo: str, token_organizador: str | None,
                                        quantidade: int | None) -> dict:
        """O criador define (ou aumenta) quantas pessoas vão participar; devolve o painel atualizado."""
        sala = self._sala(codigo)
        self._organizador(sala, token_organizador)
        if sala.status == ORQUESTRADO:
            raise ErroSala(409, "A votação já foi fechada.")
        sala.participantes_esperados = _validar_participantes_esperados(
            quantidade, len(sala.participantes)
        )
        self.repo.salvar(sala)
        return self._painel(sala)

    def apagar_sala(self, codigo: str, token_organizador: str | None) -> dict:
        """Apaga a sala inteira (issue #216), só com o token do organizador.

        No banco, a remoção da linha de `salas` derruba participantes, sugestões, votos
        e despesas/rateios em cascata, e os vínculos em `usuario_salas` saem junto (sem
        órfãos); o log pessoal da conta não é tocado (memória opt-in entre salas, como
        no expurgo LGPD). Depois daqui o código responde 404 como qualquer sala morta.
        """
        sala = self._sala(codigo)
        self._organizador(sala, token_organizador)
        if self._esta_gerando(sala.codigo):
            raise ErroSala(409, "Aguarde a geração de sugestões terminar para apagar a sala.")
        if not self.repo.apagar(sala.codigo):
            raise ErroSala(404, "Sala não encontrada. Confira o código do convite.")
        return {"codigo": sala.codigo, "apagada": True}

    def _completo_para_gerar(self, sala: Sala) -> bool:
        """O número esperado terminou de confirmar? Sem esperado definido não há disparo automático:
        'todos os que entraram até agora' dispararia cedo demais a cada nova confirmação.
        Nesse caso a geração segue manual pelo organizador (botão na Tela 3)."""
        if sala.participantes_esperados is None:
            return False
        return len(sala.confirmados()) >= sala.participantes_esperados

    def deve_gerar_automatico(self, codigo: str) -> bool:
        """True quando a sala completou, ainda não houve geração e nenhuma está em andamento."""
        if self._esta_gerando(codigo):
            return False
        sala = self.repo.obter((codigo or "").strip().upper())
        return bool(
            sala is not None
            and sala.status == COLETANDO
            and not sala.sugestoes
            and sala.motor is None
            and self._completo_para_gerar(sala)
        )

    def _sinalizar_falha_geracao_automatica(self, codigo: str) -> None:
        """Avisa no painel que a geração automática falhou (libera o botão manual em vez de travar a sala)."""
        try:
            sala = self.repo.obter((codigo or "").strip().upper())
            if sala is None or any(a.startswith(AVISO_FALHA_GERACAO_AUTO) for a in sala.avisos):
                return
            sala.avisos.append(AVISO_FALHA_GERACAO_AUTO)
            self.repo.salvar(sala)
        except Exception:  # sinalizar é best-effort: nunca derruba a tarefa de fundo
            pass

    def gerar_automatico_se_completo(self, codigo: str) -> dict | None:
        """Gera as sugestões em background assim que todos confirmam, sem esperar o organizador clicar."""
        if not self.deve_gerar_automatico(codigo):
            return None
        try:
            return self._gerar_sugestoes_sala(self._sala(codigo))
        except ErroSala as erro:
            if erro.status != 409:  # 409 = outra geração já está rodando; não é falha
                self._sinalizar_falha_geracao_automatica(codigo)
            return None
        except Exception as erro:  # tarefa de fundo: nunca derruba a requisição de quem confirmou
            logger.warning("Geração automática da sala %s falhou (%s).", codigo, type(erro).__name__)
            self._sinalizar_falha_geracao_automatica(codigo)
            return None
        finally:
            flush_telemetria()

    # ------------------------------------------------------------ Tela 2: os 4 campos secretos

    def entrar(self, codigo: str, nome: str, maior_de_idade: bool, origem: str, horarios: str, teto: str,
               preferencias: str, *, usuario_chave: str | None = None) -> tuple[Participante, str]:
        sala = self._sala(codigo)
        if not maior_de_idade:
            raise ErroSala(403, "O Orquestrador de Rolês é só para maiores de 18 anos. Nenhum dado foi guardado.")
        if sala.status == ORQUESTRADO:
            raise ErroSala(409, "Este rolê já foi orquestrado. Peça ao organizador para criar outra sala.")
        if len(sala.participantes) >= LIMITE_PARTICIPANTES:
            raise ErroSala(409, f"A sala já tem {LIMITE_PARTICIPANTES} pessoas, o máximo permitido.")
        if (sala.participantes_esperados is not None
                and len(sala.participantes) >= sala.participantes_esperados):
            raise ErroSala(
                409,
                f"Esta sala foi criada para {sala.participantes_esperados} pessoas e já está completa. "
                "Peça ao organizador para aumentar o número na sala.",
            )
        nome = _nome(nome, "O nome")
        if any(p.nome.casefold() == nome.casefold() for p in sala.participantes.values()):
            raise ErroSala(409, "Já tem alguém com esse nome na sala. Use um apelido ou sobrenome.")
        perfil = interpretar_campos(origem, horarios, teto, preferencias, agora=self.relogio(), llm=self.llm_horarios)
        token = secrets.token_urlsafe(24)
        pid = secrets.token_hex(6)
        p = Participante(
            id=pid, nome=nome, token_hash=_hash(token), perfil=perfil,
            criado_em=self.relogio(), usuario_chave=usuario_chave,
        )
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

    def remover_participante(self, codigo: str, pid: str, token: str | None) -> dict:
        """Sair da sala (token do próprio) ou remoção pelo organizador (issue #216).

        Auth sem sondagem, no padrão das rotas atuais: sem token, token de outro
        participante ou participante inexistente com token que não é o do alvo nem o
        do organizador recebem o mesmo 403 genérico. Com o token do organizador (que
        já enxerga o painel público), participante inexistente é 404 — e o organizador
        não é removido por esta rota: se o alvo é o participante de mesmo nome de quem
        criou a sala, o caminho é sair com o token de participante ou apagar a sala.

        Efeitos colaterais explícitos (decisão no ADR 0028):
        - sai de `participantes`, dos confirmados/contadores derivados do painel e do voto;
        - `participantes_esperados` NÃO muda sozinho (é a meta do organizador): os
          contadores (`confirmados_total`, `preencheram`, `votaram`, `pode_gerar_sugestoes`
          e a avaliação de geração automática) são recalculados do conjunto novo, então
          uma geração automática pendente deixa de estar completa quando um confirmado sai;
        - em votação, descarta sugestões, janelas, votos, resultado e motor e volta para
          coleta — os cartões foram calculados com o grupo antigo (janela/teto/justiça);
        - some do `por_participante` sigiloso dos cartões restantes e das listas de
          presentes/excluídos das despesas;
        - bloqueado (409) com geração em andamento, após o rolê orquestrado (as despesas
          do pós-rolê dependem dos participantes) e se for pagador ou devedor em despesa
          já lançada (apagar uma ponta da divisão quebraria a conta).

        A resposta é só o painel público: nenhum teto, origem, horário ou voto individual
        do removido (nem de ninguém) sai por aqui (RNF-02).
        """
        sala = self._sala(codigo)
        alvo = sala.participantes.get(pid)
        propria = alvo is not None and _confere(token, alvo.token_hash)
        organizador = _confere(token, sala.token_organizador_hash)
        if not propria and not organizador:
            raise ErroSala(403, "Participante ou token inválido.")
        if organizador and not propria:
            if alvo is None:
                raise ErroSala(404, "Participante não encontrado nesta sala.")
            nome_alvo = " ".join(alvo.nome.split()).casefold()
            nome_org = " ".join(sala.organizador_nome.split()).casefold()
            if nome_alvo == nome_org:
                raise ErroSala(
                    403,
                    "O organizador não remove a si mesmo por esta rota. "
                    "Saia com o seu token de participante ou apague a sala.",
                )
        assert alvo is not None  # propria ou organizador-com-alvo conferidos acima
        if sala.status == ORQUESTRADO:
            raise ErroSala(
                409,
                "Este rolê já foi orquestrado e não aceita remoção de participante. "
                "Quem criou a sala ainda pode apagá-la.",
            )
        if self._esta_gerando(sala.codigo):
            raise ErroSala(409, "Aguarde a geração de sugestões terminar para remover o participante.")
        for despesa in sala.despesas:
            if despesa.pagador_participante_id == pid or any(
                r.devedor_participante_id == pid for r in despesa.rateios
            ):
                raise ErroSala(
                    409,
                    "Este participante tem despesa lançada nesta sala e não pode sair "
                    "ou ser removido agora. Quem criou a sala pode apagar a sala inteira.",
                )

        del sala.participantes[pid]
        sala.votos.pop(pid, None)
        for sugestao in sala.sugestoes:
            sugestao.por_participante.pop(pid, None)
        for despesa in sala.despesas:
            despesa.participantes_presentes = [
                x for x in despesa.participantes_presentes if x != pid
            ]
            for item in despesa.itens:
                item.excluidos = [x for x in item.excluidos if x != pid]

        if sala.status == VOTACAO:
            sala.sugestoes = []
            sala.janelas_comuns = []
            sala.votos = {}
            sala.resultado = None
            sala.motor = None
            sala.trace_url = None
            sala.trace_id = None
            sala.experimento_ativo = None
            sala.experimento_variante = None
            sala.motivo_sem_sugestoes = ""
            sala.status = COLETANDO
            sala.avisos.append(AVISO_PARTICIPANTE_REMOVIDO_VOTACAO)

        self.repo.salvar(sala)
        return {
            "participante_id": pid,
            "removido": True,
            "saiu": bool(propria),
            "sala": self._painel(sala),
        }

    # ------------------------------------------------------------ Tela 3: painel, sugestões e votação

    def painel(self, codigo: str) -> dict:
        return self._painel(self._sala(codigo))

    def _painel(self, sala: Sala) -> dict:
        """O que todo o grupo vê. Nunca inclui teto, origem, horários individuais nem quem votou em quê.

        Estágio de cada pessoa (#217, RNF-02): expõe só fatos booleanos/agregados — ``preencheu``
        (dados confirmados) e ``votou`` (já registrou voto, sem nunca revelar a escolha) — mais os
        contadores ``confirmados_total``/``votaram_total``. Nenhum rótulo individual além desses.
        """
        confirmados = sala.confirmados()
        placar = Counter(o for ops in sala.votos.values() for o in ops)
        votaram_total = sum(1 for p in sala.participantes.values() if sala.votos.get(p.id))
        r = sala.resultado
        return {
            "codigo": sala.codigo, "nome_role": sala.nome_role, "organizador": sala.organizador_nome,
            "status": sala.status, "link_convite": f"/?codigo={sala.codigo}",
            "limite_participantes": LIMITE_PARTICIPANTES,
            "participantes": [{"id": p.id, "nome": p.nome, "preencheu": p.confirmado,
                               "votou": bool(sala.votos.get(p.id))}
                              for p in sala.participantes.values()],
            "preencheram": f"{len(confirmados)} de {len(sala.participantes)}",
            "participantes_esperados": sala.participantes_esperados,
            "confirmados_total": len(confirmados),
            "votaram_total": votaram_total,
            "gerando_sugestoes": self._esta_gerando(sala.codigo),
            "gerar_automaticamente": (
                sala.status == COLETANDO and not sala.sugestoes and sala.motor is None
                and self._completo_para_gerar(sala)
                and not self._esta_gerando(sala.codigo)
                and not any(a.startswith(AVISO_FALHA_GERACAO_AUTO) for a in sala.avisos)
            ),
            "motivo_sem_sugestoes": sala.motivo_sem_sugestoes or None,
            "pode_gerar_sugestoes": len(confirmados) >= MINIMO_PARTICIPANTES and sala.status != ORQUESTRADO,
            "janela_escolhida": ({"horario": sala.janelas_comuns[0].texto(), "quantos_podem": sala.janelas_comuns[0].contagem}
                                 if sala.janelas_comuns else None),
            "sugestoes": [s.publico() for s in sala.sugestoes],
            "placar": {s.id: placar.get(s.id, 0) for s in sala.sugestoes},
            "votaram": f"{votaram_total} de {len(confirmados)}",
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
        return self._gerar_sugestoes_sala(sala)

    def _gerar_sugestoes_sala(self, sala: Sala) -> dict:
        """Garante uma geração por sala de cada vez (manual ou automática), liberando no finally."""
        cod = sala.codigo.strip().upper()
        trava = self._trava_geracao(cod)
        if not trava.acquire(blocking=False):
            raise ErroSala(409, "As sugestões desta sala já estão sendo geradas. Aguarde um instante.")
        with self._travas_lock:
            self._gerando.add(cod)
        try:
            return self._executar_geracao_sala(sala)
        finally:
            with self._travas_lock:
                self._gerando.discard(cod)
            trava.release()

    def _executar_geracao_sala(self, sala: Sala) -> dict:
        """Núcleo da geração (manual pelo organizador ou automática ao completar a sala)."""
        confirmados = sala.confirmados()
        if len(confirmados) < MINIMO_PARTICIPANTES:
            raise ErroSala(409, "É preciso pelo menos 2 pessoas com os dados confirmados. Convide mais alguém!")
        agora = self.relogio()
        perfis = {p.id: p.perfil for p in confirmados}
        sala.janelas_comuns = cruzar({pid: pf.janelas for pid, pf in perfis.items()}, agora)
        texto_grupo = " ".join(
            pf.preferencias.texto_busca for pf in perfis.values() if pf.preferencias.texto_busca
        )
        teto_grupo = integ.teto_do_grupo([pf.teto for pf in perfis.values() if pf.teto is not None])
        # "Só gratuitos" vale para o pedido explícito e para teto do grupo zerado (sem repetir a palavra).
        pede_gratuito = motor.quer_gratuito(texto_grupo) or teto_grupo == 0
        lugares = list(self.lugares)
        if pede_gratuito and self._lugares is None:
            # Os gratuitos moram na base aberta oficial; sem ela a geração deterministicamente não acha nenhum.
            vistos = {str(l.get("id")) for l in lugares}
            lugares += [l for l in integ.carregar_lugares_oficiais() if str(l.get("id")) not in vistos]
        if pede_gratuito:
            # Filtro antes do cofre: vale para o multiagente e para o fallback, não só para o motor de regras.
            lugares = [
                l for l in lugares
                if motor._eh_gratuito(
                    l, Decimal(str(l.get("custo_medio_rs") or 0)).quantize(Decimal("0.01"))
                )
            ]
        lugares_por_id = {str(l["id"]): l for l in lugares}

        usar_grafo = self._deve_usar_multiagente()
        motor_usado = MOTOR_MULTIAGENTE if usar_grafo else MOTOR_REGRAS
        executou_experimento = usar_grafo and bool(sala.janelas_comuns)
        atribuicao_exp = resolver_experimento_sala(sala.codigo) if executou_experimento else None
        t0 = time.perf_counter()
        trace_url: str | None = None
        trace_id: str | None = None
        avisos: list[str] = []
        sugestoes: list[Sugestao] = []
        houve_fallback = False
        causa_fallback: str | None = None   # /metrics: "erro_grafo" ou "sem_lugar_viavel" (issue #189)
        span_motor_regras: tuple[str, str] | None = None  # (nome, motivo agregado) do trace mínimo (#215)
        custo_usd = 0.0
        explicacao_vazia = ""   # o grafo rodou e nenhum lugar fechou: o porquê, agregado (issue #189)
        descartes_vazio: Counter = Counter()

        if not sala.janelas_comuns:
            avisos.append("Não há horário em que pelo menos 2 pessoas possam. Que tal ampliar os dias?")
        elif not usar_grafo:
            res = motor.gerar(perfis, sala.janelas_comuns, lugares, agora)
            descartes_vazio = Counter(res.descartes)
            sugestoes = _enriquecer_fallback(res.sugestoes, texto_por="motor_deterministico")
            avisos.extend(res.avisos)
            span_motor_regras = ("motor_regras_direto", "motor_direto")
        else:
            store_log = self._obter_store()
            usuarios_por_pid = {p.id: p.usuario_chave for p in confirmados if p.usuario_chave}
            cofre = cofre_da_sala(sala, lugares, agora, store=store_log, usuarios=usuarios_por_pid)
            mapa_membro_para_pid = {f"m{i}": p.id for i, p in enumerate(confirmados, 1)}
            cliente_criado = self.cliente_llm is None
            cliente = ClienteLLM(offline=modo_offline()) if cliente_criado else self.cliente_llm
            busca = (
                self.busca
                or atribuicao_exp.busca
                or (os.environ.get("AGENTES_BUSCA") or "").strip().lower()
                or None
            )
            metadados_exp = {
                "experimento_ativo": atribuicao_exp.experimento_ativo,
                "experimento_variante": atribuicao_exp.variante,
            }
            final = None
            erro_grafo: Exception | None = None
            n_chamadas_antes = len(getattr(cliente, "chamadas", ()))
            usar_aberta = (self._lugares is None) if self.incluir_base_aberta is None else self.incluir_base_aberta
            try:
                final = executar(cofre, cliente, busca=busca, thread_id=sala.codigo,
                                 incluir_base_aberta=usar_aberta,
                                 metadados_experimento=metadados_exp)
            except Exception as exc:
                erro_grafo = exc
                logger.warning("Falha no fluxo multiagente da sala %s (%s); acionando fallback determinístico.",
                               sala.codigo, type(exc).__name__)
            finally:
                novas_chamadas = list(getattr(cliente, "chamadas", ()))[n_chamadas_antes:]
                custo_usd = sum(float(getattr(c, "custo_usd", 0.0) or 0.0) for c in novas_chamadas)
                if cliente_criado and hasattr(cliente.sessao, "close"):
                    try:
                        cliente.sessao.close()
                    except Exception:
                        pass

            if isinstance(final, dict):
                trace_url = final.get("trace_url")
                trace_id = final.get("trace_id")
                if not custo_usd and isinstance(final.get("metricas_llm"), dict):
                    custo_usd = float(final["metricas_llm"].get("custo_usd") or 0.0)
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
                            usuarios_por_pid=usuarios_por_pid,
                            agora=agora,
                            store=store_log,
                        )
                if pede_gratuito and sugestoes:
                    # A Pesquisa pode reintroduzir pago vindo dos índices; a saída nunca devolve pago ao grupo.
                    sugestoes = [s for s in sugestoes if s.consumo_rs == 0]
                if len(sugestoes) < explicacao.MINIMO_CARTOES:
                    texto = explicacao.explicar_poucas_opcoes(vetos_avaliados(final, cofre), cartoes=len(sugestoes),
                                                              pessoas=len(confirmados))
                    if texto and sugestoes:
                        avisos.append(texto)
                    elif texto:
                        explicacao_vazia = texto   # o fallback decide se vira aviso ou motivo_sem_sugestoes
                if sugestoes:
                    motor_usado = MOTOR_MULTIAGENTE

            if not sugestoes:
                houve_fallback = True
                causa_fallback = "erro_grafo" if erro_grafo is not None else "sem_lugar_viavel"
                motor_usado = MOTOR_REGRAS
                span_motor_regras = ("motor_regras_fallback", causa_fallback)
                # Fallback com o mesmo veto de distância dos agentes: sem ele, mostraria o lugar que eles vetaram
                res = motor.gerar(perfis, sala.janelas_comuns, lugares, agora, vetar_deslocamento=True)
                descartes_vazio = Counter(res.descartes)
                sugestoes = _enriquecer_fallback(res.sugestoes)
                if sugestoes or not explicacao_vazia:   # sem cartões, a explicação do grafo diz mais que a contagem
                    avisos.extend(res.avisos)
                if erro_grafo is not None:
                    avisos.append(
                        "O fluxo multiagente ficou indisponível agora; usamos a seleção determinística "
                        "respeitando horários, orçamento e distância."
                    )
                elif sugestoes:
                    if explicacao_vazia:
                        avisos.append(explicacao_vazia)
                    avisos.append(
                        "Nenhum local confirmou simultaneamente todas as travas estritas dos agentes; "
                        "exibindo opções filtradas por horário, orçamento e distância. Confirme no local o que "
                        "o grupo pediu."
                    )

        duracao_ms = (time.perf_counter() - t0) * 1000.0
        sala.sugestoes = sugestoes
        sala.motivo_sem_sugestoes = (
            "" if sugestoes
            else explicacao_vazia or _montar_motivo_sem_sugestoes(descartes_vazio, sem_janela=not sala.janelas_comuns)
        )
        sala.avisos = avisos
        sala.motor = motor_usado
        sala.trace_url = trace_url
        sala.trace_id = trace_id
        sala.experimento_ativo = atribuicao_exp.experimento_ativo if atribuicao_exp else None
        sala.experimento_variante = atribuicao_exp.variante if atribuicao_exp else None
        sala.votos = {}
        sala.resultado = None
        sala.status = VOTACAO if sala.sugestoes else COLETANDO
        self.repo.salvar(sala)
        metricas_operacionais.registrar_geracao_sugestoes(
            duracao_ms=duracao_ms,
            tentou_multiagente=executou_experimento,
            houve_fallback=houve_fallback,
            qtd_sugestoes=len(sugestoes),
            custo_usd=custo_usd,
            causa_fallback=causa_fallback,
        )
        if span_motor_regras is not None:
            # #215: trace mínimo sem PII quando quem responde é o motor de regras
            # (fallback ou direto); no-op com tracing desligado.
            registrar_motor_regras(
                span_motor_regras[0],
                motivo=span_motor_regras[1],
                qtd_cartoes=len(sugestoes),
                latencia_ms=duracao_ms,
            )
        if atribuicao_exp is not None:
            metricas_experimentos.registrar_execucao(
                sala.codigo,
                atribuicao_exp.variante,
                latencia_ms=duracao_ms,
                fallback=houve_fallback,
                qtd_sugestoes=len(sugestoes),
                custo_usd=custo_usd,
            )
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
        if sala.experimento_variante is not None or sala.motor == MOTOR_MULTIAGENTE:
            metricas_experimentos.registrar_voto(sala.codigo, variante=sala.experimento_variante)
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
            *([f"🎬 {s.fonte_verificavel()}"] if s.eh_fonte_tiktok()
              else [f"Fonte: {s.fonte_verificavel()}"] if s.fonte_verificavel() else []),
        ])
        sala.resultado = Resultado(sugestao_id=s.id, votos=maior, desempate_por_justica=len(empatados) > 1,
                                   mensagem=MENSAGEM_SUCESSO, resumo_whatsapp=resumo, fechado_em=self.relogio())
        sala.status = ORQUESTRADO
        if sala.trace_id:
            registrar_score_trace(
                "votacao_concluida",
                1.0,
                trace_id=sala.trace_id,
                data_type="BOOLEAN",
                comment=f"votos={maior}; desempate={len(empatados) > 1}",
                score_id=f"votacao-{sala.codigo}",
            )
            registrar_score_trace(
                "vencedor_nota_justica",
                float(s.nota_justica),
                trace_id=sala.trace_id,
                data_type="NUMERIC",
                score_id=f"justica-{sala.codigo}",
            )
            registrar_score_trace(
                "vencedor_posicao_ranking",
                float(s.posicao),
                trace_id=sala.trace_id,
                data_type="NUMERIC",
                score_id=f"posicao-{sala.codigo}",
            )
            registrar_score_trace(
                "houve_desempate",
                1.0 if len(empatados) > 1 else 0.0,
                trace_id=sala.trace_id,
                data_type="BOOLEAN",
                score_id=f"desempate-{sala.codigo}",
            )

    @staticmethod
    def _link_agenda(sala: Sala, sugestao_id: str) -> str | None:
        """Link do Google Agenda com o lugar e o horário (só dados públicos do cartão)."""
        s = next((x for x in sala.sugestoes if x.id == sugestao_id), None)
        if s is None:
            return None
        datas = f"{s.inicio:%Y%m%dT%H%M%S}/{s.fim:%Y%m%dT%H%M%S}"
        q = urlencode({"action": "TEMPLATE", "text": f"{sala.nome_role} – {s.nome}", "dates": datas,
                       "ctz": "America/Sao_Paulo", "location": s.endereco,
                       "details": f"Orquestrado pelo Orquestrador de Rolês. Fonte: {s.fonte_verificavel() or ''}".strip()})
        return f"https://calendar.google.com/calendar/render?{q}"

    # ------------------------------------------------------------ Tela 4: pós-rolê, divisão de conta e Pix

    @staticmethod
    def _gerar_pix_para_rateio(despesa: DespesaPosRole, valor: Decimal) -> tuple[str, dict]:
        descricao_pix = despesa.descricao or None
        payload = gerar_pix(
            despesa.chave_pix,
            despesa.pagador_nome,
            valor,
            cidade=despesa.cidade_pix or "Brasilia",
            descricao=descricao_pix,
            tipo_chave=despesa.tipo_chave_pix,
        )
        campos = ler_campos(payload)
        return payload, {
            "recebedor": campos.get("59", despesa.pagador_nome),
            "cidade": campos.get("60", despesa.cidade_pix),
            "valor_rs": campos.get("54", f"{valor:.2f}"),
            "tipo_chave_pix": despesa.tipo_chave_pix,
        }

    def _visao_despesa(
        self,
        despesa: DespesaPosRole,
        ator_tipo: str,
        ator_participante: Participante | None,
    ) -> dict:
        eh_pagador = ator_participante is not None and ator_participante.id == despesa.pagador_participante_id
        eh_gestor = ator_tipo == "organizador" or eh_pagador

        if eh_gestor:
            total_pago = sum((r.valor for r in despesa.rateios if r.pago_em is not None), Decimal("0.00"))
            total_pendente = sum((r.valor for r in despesa.rateios if r.pago_em is None), Decimal("0.00"))
            return {
                "id": despesa.id,
                "descricao": despesa.descricao,
                "pagador_participante_id": despesa.pagador_participante_id,
                "pagador_nome": despesa.pagador_nome,
                "valor_total_rs": f"{despesa.valor_total_rs:.2f}",
                "centavos_do_pagador_rs": f"{despesa.centavos_do_pagador:.2f}",
                "tipo_chave_pix": despesa.tipo_chave_pix,
                "chave_pix_mascarada": _mascarar_chave_pix(despesa.chave_pix, despesa.tipo_chave_pix),
                "participantes_presentes": list(despesa.participantes_presentes),
                "itens": [
                    {"descricao": i.descricao, "valor_rs": f"{i.valor:.2f}", "excluidos": list(i.excluidos)}
                    for i in despesa.itens
                ],
                "quitado": bool(despesa.quitado),
                "criado_em": despesa.criado_em.isoformat(),
                "papel_na_despesa": "pagador" if eh_pagador else "organizador",
                "total_pago_rs": f"{total_pago:.2f}",
                "total_pendente_rs": f"{total_pendente:.2f}",
                "rateios": [
                    {
                        "devedor_participante_id": r.devedor_participante_id,
                        "devedor_nome": r.devedor_nome,
                        "valor_rs": f"{r.valor:.2f}",
                        "pago": r.pago_em is not None,
                        "pago_em": r.pago_em.isoformat() if r.pago_em else None,
                    }
                    for r in despesa.rateios
                ],
                "meu_rateio": None,
            }

        # Participante que não pagou: sigilo estrito (RF-33 / RNF-02)
        meu = next(
            (r for r in despesa.rateios if ator_participante and r.devedor_participante_id == ator_participante.id),
            None,
        )
        if meu is None:
            # Participante isento não recebe detalhes financeiros nem lista de itens/presentes
            return {
                "id": despesa.id,
                "descricao": despesa.descricao,
                "pagador_participante_id": despesa.pagador_participante_id,
                "pagador_nome": despesa.pagador_nome,
                "quitado": bool(despesa.quitado),
                "criado_em": despesa.criado_em.isoformat(),
                "papel_na_despesa": "isento",
                "meu_rateio": None,
            }

        codigo_pix, pix_campos = self._gerar_pix_para_rateio(despesa, meu.valor)
        # Devedor vê o resumo da conta + próprio rateio e Pix, sem lista de presentes/excluídos de terceiros
        return {
            "id": despesa.id,
            "descricao": despesa.descricao,
            "pagador_participante_id": despesa.pagador_participante_id,
            "pagador_nome": despesa.pagador_nome,
            "valor_total_rs": f"{despesa.valor_total_rs:.2f}",
            "tipo_chave_pix": despesa.tipo_chave_pix,
            "chave_pix_mascarada": _mascarar_chave_pix(despesa.chave_pix, despesa.tipo_chave_pix),
            "quitado": bool(despesa.quitado),
            "criado_em": despesa.criado_em.isoformat(),
            "papel_na_despesa": "devedor",
            "meu_rateio": {
                "devedor_participante_id": meu.devedor_participante_id,
                "devedor_nome": meu.devedor_nome,
                "valor_rs": f"{meu.valor:.2f}",
                "pago": meu.pago_em is not None,
                "pago_em": meu.pago_em.isoformat() if meu.pago_em else None,
                "codigo_pix": codigo_pix,
                "pix_campos": pix_campos,
                "aviso_conferencia": AVISO_CONFERENCIA_PIX,
            },
        }

    def lancar_despesa(
        self,
        codigo: str,
        token: str | None,
        *,
        valor_total_rs: Decimal | str | int | float,
        chave_pix: str,
        tipo_chave_pix: str | None = None,
        pagador_participante_id: str | None = None,
        participantes_presentes: list[str] | None = None,
        itens: list[dict] | tuple[dict, ...] = (),
        descricao: str = "",
        cidade_pix: str = "Brasilia",
    ) -> dict:
        """RF-30 / RF-32 / RF-33: lança uma despesa do pós-rolê, divide em Decimal/Fraction e valida o Pix."""
        with self._trava_despesas:
            return self._lancar_despesa_bloqueado(
                codigo,
                token,
                valor_total_rs=valor_total_rs,
                chave_pix=chave_pix,
                tipo_chave_pix=tipo_chave_pix,
                pagador_participante_id=pagador_participante_id,
                participantes_presentes=participantes_presentes,
                itens=itens,
                descricao=descricao,
                cidade_pix=cidade_pix,
            )

    def _lancar_despesa_bloqueado(
        self,
        codigo: str,
        token: str | None,
        *,
        valor_total_rs: Decimal | str | int | float,
        chave_pix: str,
        tipo_chave_pix: str | None = None,
        pagador_participante_id: str | None = None,
        participantes_presentes: list[str] | None = None,
        itens: list[dict] | tuple[dict, ...] = (),
        descricao: str = "",
        cidade_pix: str = "Brasilia",
    ) -> dict:
        sala = self._sala(codigo)
        ator_tipo, ator_part = self._autenticar_ator(sala, token)

        if not sala.participantes:
            raise ErroSala(409, "A sala ainda não tem participantes para dividir despesas.")

        # Resolve pagador com verificação de permissão (RF-30)
        if ator_tipo == "participante":
            assert ator_part is not None
            if pagador_participante_id and pagador_participante_id != ator_part.id:
                raise ErroSala(403, "Um participante só pode lançar despesas em que ele mesmo é o pagador.")
            pagador = ator_part
        else:
            if not pagador_participante_id:
                raise ErroSala(422, "O organizador precisa informar `pagador_participante_id` ao lançar a despesa.")
            pagador = sala.participantes.get(pagador_participante_id)
            if pagador is None:
                raise ErroSala(422, "O pagador informado não faz parte desta sala.")

        # Resolve presentes (padrão: confirmados, ou todos os participantes se nenhum confirmou ainda)
        if participantes_presentes is None:
            confirmados = sala.confirmados()
            presentes = [p.id for p in confirmados] if confirmados else list(sala.participantes.keys())
            if pagador.id not in presentes:
                presentes.insert(0, pagador.id)
        else:
            presentes = list(participantes_presentes)
            desconhecidos = [pid for pid in presentes if pid not in sala.participantes]
            if desconhecidos:
                raise ErroSala(422, f"Participantes fora da sala: {', '.join(desconhecidos)}.")

        # Normaliza e valida itens com exclusões/consumidores
        itens_conta: list[ItemConta] = []
        itens_modelo: list[ItemDespesa] = []
        presentes_set = set(presentes)
        for item in itens:
            desc_item = " ".join(str(item.get("descricao") or "").split())[:80]
            excluidos_raw = list(item.get("excluidos") or [])
            consumidores_raw = list(item.get("consumidores") or [])
            if excluidos_raw and consumidores_raw:
                raise ErroSala(422, "Informe `excluidos` ou `consumidores` no item, não ambos ao mesmo tempo.")
            if consumidores_raw:
                desconhecidos_c = [pid for pid in consumidores_raw if pid not in presentes_set]
                if desconhecidos_c:
                    raise ErroSala(422, f"Consumidor não está entre os presentes: {', '.join(desconhecidos_c)}.")
                excluidos = [pid for pid in presentes if pid not in set(consumidores_raw)]
            else:
                excluidos = excluidos_raw
            try:
                ic = ItemConta(item["valor"], frozenset(excluidos), desc_item)
            except (KeyError, ValueError) as e:
                raise ErroSala(422, str(e)) from None
            if ic.valor <= 0:
                raise ErroSala(422, "O valor de cada item precisa ser maior que zero.")
            itens_conta.append(ic)
            itens_modelo.append(ItemDespesa(descricao=desc_item, valor=ic.valor, excluidos=sorted(ic.excluidos)))

        # Valida e normaliza a chave Pix antes de salvar (RF-33)
        try:
            chave_norm, tipo_norm = normalizar_chave(chave_pix, tipo_chave_pix)
        except ErroPix as e:
            raise ErroSala(422, str(e)) from None

        # Divisão exata em frações/centavos (RF-32, RNF-04)
        try:
            divisao = dividir_despesa(valor_total_rs, presentes, itens_conta, pagador=pagador.id)
        except ValueError as e:
            raise ErroSala(422, str(e)) from None

        if divisao.total > MAX_VALOR_DESPESA_RS:
            raise ErroSala(422, f"O valor total não pode ultrapassar R$ {MAX_VALOR_DESPESA_RS:.2f}.")

        descricao_limpa = " ".join((descricao or "").split())[:80]
        cidade_limpa = " ".join((cidade_pix or "Brasilia").split())[:40] or "Brasilia"

        # Garante que o BR Code é gerável com sucesso para o pagador (nome/cidade/chave válidos)
        try:
            amostra_valor = next(iter(divisao.devidos.values()), divisao.total)
            gerar_pix(
                chave_norm,
                pagador.nome,
                amostra_valor,
                cidade=cidade_limpa,
                descricao=descricao_limpa or None,
                tipo_chave=tipo_norm,
            )
        except ErroPix as e:
            raise ErroSala(422, str(e)) from None

        rateios = [
            RateioDespesa(
                devedor_participante_id=devedor_id,
                devedor_nome=sala.participantes[devedor_id].nome,
                valor=valor,
                pago_em=None,
            )
            for devedor_id, valor in divisao.devidos.items()
        ]
        despesa = DespesaPosRole(
            id=str(uuid.uuid4()),
            pagador_participante_id=pagador.id,
            pagador_nome=pagador.nome,
            valor_total_rs=divisao.total,
            chave_pix=chave_norm,
            tipo_chave_pix=tipo_norm,
            criado_em=self.relogio(),
            descricao=descricao_limpa,
            cidade_pix=cidade_limpa,
            centavos_do_pagador=divisao.centavos_do_pagador,
            participantes_presentes=list(presentes),
            itens=itens_modelo,
            rateios=rateios,
            quitado=(len(rateios) == 0),
        )
        sala.despesas.append(despesa)
        self.repo.salvar(sala)
        return self._visao_despesa(despesa, ator_tipo, ator_part)

    def listar_despesas(self, codigo: str, token: str | None) -> dict:
        """Lista despesas da sala aplicando sigilo por ator (pagador/organizador vs devedor)."""
        sala = self._sala(codigo)
        ator_tipo, ator_part = self._autenticar_ator(sala, token)
        despesas_visao = [self._visao_despesa(d, ator_tipo, ator_part) for d in sala.despesas]

        total_a_pagar = Decimal("0.00")
        total_a_receber = Decimal("0.00")
        total_pendente_sala = Decimal("0.00")
        for d in sala.despesas:
            pendente_d = sum((r.valor for r in d.rateios if r.pago_em is None), Decimal("0.00"))
            total_pendente_sala += pendente_d
            if ator_part is not None:
                if d.pagador_participante_id == ator_part.id:
                    total_a_receber += pendente_d
                else:
                    for r in d.rateios:
                        if r.devedor_participante_id == ator_part.id and r.pago_em is None:
                            total_a_pagar += r.valor

        resumo = {
            "codigo": sala.codigo,
            "papel": ator_tipo,
            "participante_id": ator_part.id if ator_part else None,
            "total_despesas": len(despesas_visao),
            "total_a_pagar_rs": f"{total_a_pagar:.2f}",
            "total_a_receber_rs": f"{total_a_receber:.2f}",
            "despesas": despesas_visao,
        }
        if ator_tipo == "organizador":
            resumo["total_pendente_sala_rs"] = f"{total_pendente_sala:.2f}"
        return resumo

    def obter_despesa(self, codigo: str, despesa_id: str, token: str | None) -> dict:
        sala = self._sala(codigo)
        ator_tipo, ator_part = self._autenticar_ator(sala, token)
        despesa = next((d for d in sala.despesas if d.id == despesa_id), None)
        if despesa is None:
            raise ErroSala(404, "Despesa não encontrada nesta sala.")
        return self._visao_despesa(despesa, ator_tipo, ator_part)

    def obter_pix_despesa(self, codigo: str, despesa_id: str, token: str | None) -> dict:
        """RF-33: devolve o código Pix BR Code estático exclusivamente para o devedor autenticado."""
        sala = self._sala(codigo)
        ator_tipo, ator_part = self._autenticar_ator(sala, token)
        if ator_tipo != "participante" or ator_part is None:
            raise ErroSala(403, "Use o X-Token de um participante devedor para consultar o Pix individual.")
        despesa = next((d for d in sala.despesas if d.id == despesa_id), None)
        if despesa is None:
            raise ErroSala(404, "Despesa não encontrada nesta sala.")
        rateio = next((r for r in despesa.rateios if r.devedor_participante_id == ator_part.id), None)
        if rateio is None:
            raise ErroSala(404, "Você não possui valor a pagar nesta despesa.")
        codigo_pix, pix_campos = self._gerar_pix_para_rateio(despesa, rateio.valor)
        return {
            "despesa_id": despesa.id,
            "descricao": despesa.descricao,
            "pagador_participante_id": despesa.pagador_participante_id,
            "pagador_nome": despesa.pagador_nome,
            "devedor_participante_id": rateio.devedor_participante_id,
            "devedor_nome": rateio.devedor_nome,
            "valor_rs": f"{rateio.valor:.2f}",
            "pago": rateio.pago_em is not None,
            "pago_em": rateio.pago_em.isoformat() if rateio.pago_em else None,
            "codigo_pix": codigo_pix,
            "pix_campos": pix_campos,
            "aviso_conferencia": AVISO_CONFERENCIA_PIX,
        }

    def dar_baixa_rateio(
        self,
        codigo: str,
        despesa_id: str,
        devedor_id: str,
        token: str | None,
    ) -> dict:
        """RF-34: apenas quem recebeu (pagador) ou o organizador pode dar baixa no pagamento de um devedor."""
        with self._trava_despesas:
            sala = self._sala(codigo)
            ator_tipo, ator_part = self._autenticar_ator(sala, token)
            despesa = next((d for d in sala.despesas if d.id == despesa_id), None)
            if despesa is None:
                raise ErroSala(404, "Despesa não encontrada nesta sala.")
            eh_pagador = ator_part is not None and ator_part.id == despesa.pagador_participante_id
            if ator_tipo != "organizador" and not eh_pagador:
                raise ErroSala(403, "Só quem pagou a despesa ou o organizador da sala pode confirmar o pagamento.")
            rateio = next((r for r in despesa.rateios if r.devedor_participante_id == devedor_id), None)
            if rateio is None:
                raise ErroSala(404, "Rateio não encontrado para este participante nesta despesa.")
            ja_estava_pago = rateio.pago_em is not None
            if not ja_estava_pago:
                rateio.pago_em = self.relogio()
            despesa.quitado = all(r.pago_em is not None for r in despesa.rateios)
            self.repo.salvar(sala)
            return {
                "despesa_id": despesa.id,
                "devedor_participante_id": rateio.devedor_participante_id,
                "devedor_nome": rateio.devedor_nome,
                "valor_rs": f"{rateio.valor:.2f}",
                "pago": True,
                "pago_em": rateio.pago_em.isoformat() if rateio.pago_em else None,
                "ja_estava_pago": ja_estava_pago,
                "despesa_quitada": despesa.quitado,
                "despesa": self._visao_despesa(despesa, ator_tipo, ator_part),
            }

    # ------------------------------------------------------------ Tela 4: Agente Pessoal pós-rolê (issue #183)

    def _obter_sala_pos_role(
        self,
        codigo: str,
        token: str | None,
        usuario_chave_auth: str | None,
        usuario_vinculado_auth: bool = False,
    ) -> Sala:
        """Obtém a sala para operações pós-rolê sem permitir sondagem de códigos por contas sem vínculo."""
        cod = (codigo or "").strip().upper()
        sala = self.repo.obter(cod)
        if sala is None:
            if not token and usuario_chave_auth and not usuario_vinculado_auth:
                raise ErroSala(
                    403,
                    "Sua conta não está vinculada a esta sala. Entre na sala para enviar feedback pós-rolê.",
                )
            raise ErroSala(404, f"Sala '{codigo}' não encontrada.")
        return sala

    def _autenticar_pos_role(
        self,
        sala: Sala,
        token: str | None,
        usuario_chave_auth: str | None,
        *,
        usuario_vinculado_auth: bool = False,
    ) -> str:
        """Autentica o chamador por `X-Token` (participante/organizador) ou sessão `/api/auth` (`usuario_chave_auth`).

        Quando a autenticação vem apenas por `X-Auth-Token`, exige vínculo da conta com a sala
        (participante com `usuario_chave` correspondente ou vínculo em `usuario_salas`).
        Retorna a chave pseudonimizada usada no `StoreLogPessoal` (nunca e-mail, nome ou UUID bruto).
        """
        ator_tipo: str | None = None
        ator_part: Participante | None = None
        if token:
            ator_tipo, ator_part = self._autenticar_ator(sala, token)
        elif not usuario_chave_auth:
            raise ErroSala(403, "Envie X-Token da sala ou X-Auth-Token da sua conta para continuar.")
        else:
            participa_da_sala = any(
                p.usuario_chave == usuario_chave_auth for p in sala.participantes.values()
            )
            if not (usuario_vinculado_auth or participa_da_sala):
                raise ErroSala(
                    403,
                    "Sua conta não está vinculada a esta sala. Entre na sala para enviar feedback pós-rolê.",
                )

        if usuario_chave_auth:
            return usuario_chave_auth
        if ator_tipo == "participante" and ator_part is not None:
            return ator_part.usuario_chave or f"sala:{sala.codigo}:{ator_part.id}"
        return f"org:{sala.codigo}"

    def propor_feedback_pos_role(
        self,
        codigo: str,
        comentario: str,
        *,
        token: str | None = None,
        usuario_chave_auth: str | None = None,
        usuario_vinculado_auth: bool = False,
    ) -> dict:
        """Analisa o comentário pós-rolê com o Agente Pessoal e devolve proposta sem gravar nada (opt-in LGPD)."""
        sala = self._obter_sala_pos_role(codigo, token, usuario_chave_auth, usuario_vinculado_auth)
        self._autenticar_pos_role(
            sala,
            token,
            usuario_chave_auth,
            usuario_vinculado_auth=usuario_vinculado_auth,
        )
        if sala.status != ORQUESTRADO:
            raise ErroSala(409, "O feedback pós-rolê só fica disponível depois que a votação for fechada.")

        texto = " ".join((comentario or "").split())
        if not texto:
            raise ErroSala(422, "Escreva um breve comentário sobre como foi o rolê.")
        if len(texto) > 600:
            raise ErroSala(422, "O comentário pode ter no máximo 600 caracteres.")

        cliente_criado = self.cliente_llm is None
        cliente = ClienteLLM(offline=modo_offline()) if cliente_criado else self.cliente_llm
        n0 = len(cliente.chamadas)

        @observar_agente("pessoal_pos_role")
        def _executar_analise() -> AtualizacaoLog:
            atualizacao = agente_pessoal.depois_do_role(texto, cliente)
            # Registra apenas contagens e flags (NUNCA o comentário bruto ou PII — RNF-02 / LGPD)
            registrar_span_agente(
                "agente_0_pessoal_pos_role",
                entrada={"sala_codigo": sala.codigo, "tamanho_comentario": len(texto)},
                saida={
                    "qtd_preferencias": len(atualizacao.preferencias),
                    "qtd_restricoes": len(atualizacao.restricoes),
                    "tentativa_de_instrucao": atualizacao.tentativa_de_instrucao,
                    "llm_disponivel": bool(cliente.disponivel),
                },
                etapa="propor_feedback_pos_role",
                llm_disponivel=bool(cliente.disponivel),
            )
            return atualizacao

        try:
            atualizacao = _executar_analise()
        except Exception as exc:  # noqa: BLE001 - fallback gracioso sem erro 500
            logger.warning("Falha ao analisar feedback pós-rolê (%s); devolvendo proposta vazia.", type(exc).__name__)
            atualizacao = AtualizacaoLog(
                preferencias=[],
                restricoes=[],
                tentativa_de_instrucao=False,
                frase_de_confirmacao="Não consegui ler seu comentário agora; nada foi guardado.",
            )
        finally:
            custo_chamadas = sum(c.custo_usd for c in cliente.chamadas[n0:] if c.custo_usd > 0)
            if custo_chamadas > 0:
                metricas_operacionais.registrar_custo_llm(custo_chamadas)
            if cliente_criado and hasattr(cliente.sessao, "close"):
                try:
                    cliente.sessao.close()
                except Exception:
                    pass

        return {
            "preferencias": [p.model_dump() for p in atualizacao.preferencias],
            "restricoes": [r.model_dump() for r in atualizacao.restricoes],
            "frase_de_confirmacao": atualizacao.frase_de_confirmacao,
            "tentativa_de_instrucao": atualizacao.tentativa_de_instrucao,
            "llm_disponivel": bool(cliente.disponivel),
        }

    def confirmar_feedback_pos_role(
        self,
        codigo: str,
        preferencias: list[ItemPreferencia | dict],
        restricoes: list[ItemRestricao | dict],
        *,
        token: str | None = None,
        usuario_chave_auth: str | None = None,
        usuario_vinculado_auth: bool = False,
        frase_de_confirmacao: str = "",
    ) -> dict:
        """Persiste apenas os itens explicitamente confirmados pelo usuário no log pessoal (apenas enumerações).

        Opt-in granular (issue #194): `preferencias`/`restricoes` são a *seleção*
        da revisão — o front envia só os itens marcados nos chips. Item omitido
        (desmarcado ou descartado) nunca chega a `gravar_no_log`; seleção vazia
        não grava nada nem conta um rolê avaliado.
        """
        sala = self._obter_sala_pos_role(codigo, token, usuario_chave_auth, usuario_vinculado_auth)
        usuario_chave = self._autenticar_pos_role(
            sala,
            token,
            usuario_chave_auth,
            usuario_vinculado_auth=usuario_vinculado_auth,
        )
        if sala.status != ORQUESTRADO:
            raise ErroSala(409, "O feedback pós-rolê só fica disponível depois que a votação for fechada.")

        prefs_validadas: list[ItemPreferencia] = []
        for item in preferencias or []:
            p = item if isinstance(item, ItemPreferencia) else ItemPreferencia.model_validate(item)
            if len(canon(p.trecho)) >= 3:
                prefs_validadas.append(p)

        # Descarta aspectos contraditórios (gosta e evita simultâneos na mesma confirmação)
        sentidos: dict[str, set[str]] = {}
        for p in prefs_validadas:
            sentidos.setdefault(p.aspecto, set()).add(p.sentido)
        prefs_validadas = [p for p in prefs_validadas if len(sentidos[p.aspecto]) == 1]

        restrs_validadas: list[ItemRestricao] = []
        for item in restricoes or []:
            r = item if isinstance(item, ItemRestricao) else ItemRestricao.model_validate(item)
            if len(canon(r.trecho)) >= 3:
                restrs_validadas.append(r)

        # Deduplica a seleção (mesmo aspecto:sentido / tipo repetido conta uma vez)
        vistas_prefs: set[tuple[str, str]] = set()
        prefs_unicas: list[ItemPreferencia] = []
        for p in prefs_validadas:
            chave_p = (p.aspecto, p.sentido)
            if chave_p not in vistas_prefs:
                vistas_prefs.add(chave_p)
                prefs_unicas.append(p)
        prefs_validadas = prefs_unicas
        vistos_tipos: set[str] = set()
        restrs_unicas: list[ItemRestricao] = []
        for r in restrs_validadas:
            if r.tipo not in vistos_tipos:
                vistos_tipos.add(r.tipo)
                restrs_unicas.append(r)
        restrs_validadas = restrs_unicas

        if not prefs_validadas and not restrs_validadas:
            return {
                "salvo": False,
                "itens_salvos": 0,
                "preferencias_salvas": 0,
                "restricoes_salvas": 0,
                "preferencias_confirmadas": [],
                "restricoes_confirmadas": [],
                "mensagem": "Nenhuma preferência ou restrição válida para salvar.",
            }

        atualizacao = AtualizacaoLog(
            preferencias=prefs_validadas,
            restricoes=restrs_validadas,
            frase_de_confirmacao=frase_de_confirmacao or "Confirmado pelo usuário.",
            tentativa_de_instrucao=False,
        )
        log = agente_pessoal.gravar_no_log(self._obter_store(), usuario_chave, atualizacao, self.relogio())
        persistente_entre_salas = usuario_chave.startswith("u:")
        logger.info(
            "Feedback pós-rolê confirmado na sala %s: %d preferência(s), %d restrição(ões).",
            sala.codigo,
            len(prefs_validadas),
            len(restrs_validadas),
        )
        mensagem = (
            "Preferências salvas no seu perfil pessoal! Elas serão consideradas nos próximos rolês."
            if persistente_entre_salas
            else "Preferências registradas nesta sala! Para que a IA lembre delas automaticamente nos próximos rolês, entre na sua conta."
        )
        return {
            "salvo": True,
            "itens_salvos": len(prefs_validadas) + len(restrs_validadas),
            "preferencias_salvas": len(prefs_validadas),
            "restricoes_salvas": len(restrs_validadas),
            # Exatamente o que foi gravado (só enumerações, sem trecho/PII — RNF-02):
            # o front confirma à pessoa o subconjunto salvo e os testes travam que
            # itens desmarcados não aparecem aqui nem no log.
            "preferencias_confirmadas": [f"{p.aspecto}:{p.sentido}" for p in prefs_validadas],
            "restricoes_confirmadas": [r.tipo for r in restrs_validadas],
            "roles_avaliados": log.get("roles_avaliados", 0),
            "persistente_entre_salas": persistente_entre_salas,
            "mensagem": mensagem,
        }
