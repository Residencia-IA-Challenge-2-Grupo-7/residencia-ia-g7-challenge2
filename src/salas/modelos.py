"""Estado de uma sala: participantes, perfis secretos, cartões de sugestão, votos e resultado.

Mapeia as tabelas do banco da Eduarda (guia oficial): `salas` (Sala), `sala_participantes` (Participante, com o
perfil secreto), `sugestoes_role` (Sugestao), `votos` (Sala.votos) e `despesas_pos_role` / `despesa_rateios`
(DespesaPosRole / RateioDespesa, pós-rolê — issue #133).

O que é segredo fica marcado no campo. Só `painel_publico()` do gerenciador monta o que o grupo vê.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from src.interpretador.campos import PerfilInterpretado
from src.salas.janelas import JanelaComum

LIMITE_PARTICIPANTES = 20  # RF-03
MINIMO_PARTICIPANTES = 2   # RF-03 e RF-05
RETENCAO_LGPD = timedelta(days=30)  # ADR 0008: a sala e os 4 campos de todos somem 30 dias depois de criada
FUSO_BRASILIA = timezone(timedelta(hours=-3))  # datas sem fuso nas salas são horário de Brasília (`agora_local`)

# Situações da sala
COLETANDO = "coletando"        # recebendo os 4 campos
VOTACAO = "votacao"            # cartões gerados, votos abertos
ORQUESTRADO = "orquestrado"    # votação fechada, rolê escolhido


@dataclass
class Participante:
    id: str
    nome: str
    token_hash: str                       # segredo: só o hash do token fica guardado
    perfil: PerfilInterpretado | None     # segredo: tem o teto e a origem
    confirmado: bool = False
    criado_em: datetime | None = None
    usuario_chave: str | None = None      # id pseudonimizado para o log pessoal (RNF-02)


@dataclass
class Sugestao:
    id: str                               # "A", "B", "C", "D"
    posicao: int                          # lugar no ranking (1 = melhor)
    lugar_id: str
    nome: str
    tipo: str
    ra: str | None
    regiao_texto: str
    endereco: str
    inicio: datetime
    fim: datetime
    horario_texto: str
    horario_situacao: str                 # aberto, provavel ou incerto
    contagem: str                         # "4 de 5 podem"
    consumo_rs: Decimal
    gasto_min: Decimal                    # consumo + transporte, do menor ao maior (RF-15)
    gasto_max: Decimal
    tempo_medio_min: int | None
    tempo_max_min: int | None
    nota_justica: float
    pontuacao: float
    explicacao: str
    tiktok_url: str | None
    fonte: str
    fonte_tipo: str = "tiktok"
    vibes: list[str] = field(default_factory=list)
    por_participante: dict[str, dict] = field(default_factory=dict)  # segredo: custo e tempo de cada um
    titulo: str = ""
    resumo_acesso: str = ""
    por_que_combina: str = ""
    texto_por: str = ""

    def publico(self) -> dict:
        return {
            "id": self.id, "posicao": self.posicao, "lugar_id": self.lugar_id, "nome": self.nome,
            "titulo": self.titulo or self.nome, "tipo": self.tipo,
            "ra": self.ra, "regiao_administrativa": self.regiao_texto, "endereco": self.endereco,
            "inicio": self.inicio.isoformat(), "fim": self.fim.isoformat(), "horario": self.horario_texto,
            "horario_situacao": self.horario_situacao, "quantos_podem": self.contagem,
            "consumo_estimado_rs": str(self.consumo_rs),
            "custo_medio_rs": float(self.consumo_rs),
            "faixa_gasto_rs": {"min": str(self.gasto_min), "max": str(self.gasto_max)},
            "tempo_medio_chegada_min": self.tempo_medio_min, "tempo_maximo_chegada_min": self.tempo_max_min,
            "nota_justica": self.nota_justica, "pontuacao": self.pontuacao, "explicacao": self.explicacao,
            "resumo_acesso": self.resumo_acesso, "por_que_combina": self.por_que_combina,
            "texto_por": self.texto_por or "motor_deterministico",
            "tiktok_url": self.tiktok_url,
            "fonte": self.fonte, "fonte_tipo": self.fonte_tipo, "vibes": self.vibes,
        }


@dataclass
class Resultado:
    sugestao_id: str
    votos: int
    desempate_por_justica: bool
    mensagem: str
    resumo_whatsapp: str
    fechado_em: datetime


@dataclass
class ItemDespesa:
    descricao: str
    valor: Decimal
    excluidos: list[str] = field(default_factory=list)


@dataclass
class RateioDespesa:
    devedor_participante_id: str
    devedor_nome: str
    valor: Decimal
    pago_em: datetime | None = None


@dataclass
class DespesaPosRole:
    id: str
    pagador_participante_id: str
    pagador_nome: str
    valor_total_rs: Decimal
    chave_pix: str                            # segredo: dado pessoal (CPF/telefone/e-mail/aleatória)
    tipo_chave_pix: str
    criado_em: datetime
    descricao: str = ""
    cidade_pix: str = "Brasilia"
    centavos_do_pagador: Decimal = Decimal("0.00")
    participantes_presentes: list[str] = field(default_factory=list)
    itens: list[ItemDespesa] = field(default_factory=list)
    rateios: list[RateioDespesa] = field(default_factory=list)
    quitado: bool = False


@dataclass
class Sala:
    codigo: str
    nome_role: str
    organizador_nome: str
    token_organizador_hash: str
    criado_em: datetime
    status: str = COLETANDO
    participantes: dict[str, Participante] = field(default_factory=dict)
    janelas_comuns: list[JanelaComum] = field(default_factory=list)
    sugestoes: list[Sugestao] = field(default_factory=list)
    votos: dict[str, list[str]] = field(default_factory=dict)  # participante -> cartões (votação múltipla)
    resultado: Resultado | None = None
    despesas: list[DespesaPosRole] = field(default_factory=list)  # segredo: chave Pix e rateios individuais (RF-32..34)
    avisos: list[str] = field(default_factory=list)
    motor: str | None = None              # "multiagente_langgraph" | "regras"
    trace_url: str | None = None
    trace_id: str | None = None
    experimento_ativo: str | None = None      # "desligado" | "ab_busca" (Issue #161)
    experimento_variante: str | None = None   # "controle_A" | "tratamento_B" | "padrao"
    participantes_esperados: int | None = None  # quantas pessoas o criador espera na sala (None = não definido)
    motivo_sem_sugestoes: str = ""              # razão agregada quando a geração não encontra lugar (sem atribuir a ninguém)

    def confirmados(self) -> list[Participante]:
        return [p for p in self.participantes.values() if p.confirmado and p.perfil is not None]
