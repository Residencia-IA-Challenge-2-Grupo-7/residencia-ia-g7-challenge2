import { useEffect, useRef, useState } from 'react';
import {
  apagarSala,
  ApiError,
  definirParticipantesEsperados,
  fecharVotacao,
  formatBrl,
  formatPriceRange,
  forgetSavedParticipant,
  gerarSugestoes,
  getRoomCredentials,
  removerParticipante,
  safeHttpUrl,
  votarSala,
} from '../api/salasApi';
import { fonteVerificavel } from '../utils/fonteVerificavel';
import { BrasiliaMascote, type MascoteMood } from '../components/BrasiliaMascote';
import { BrasiliaProgress } from '../components/BrasiliaProgress';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { ParticipantSwitcher } from '../components/ParticipantSwitcher';
import { Stepper } from '../components/Stepper';
import { TurmaPanel } from '../components/TurmaPanel';
import { VOTING_ROUNDS } from '../data/mockRoom';
import type {
  AppRoute,
  FriendMember,
  PainelSala,
  SavedParticipantSession,
  SugestaoPublica,
  TikTokPreviewData,
  VisaoParticipante,
  VotingPlaceOption,
} from '../types/role';

interface VotacaoPageProps {
  roomCode: string;
  isDemo: boolean;
  panel: PainelSala | null;
  myView: VisaoParticipante | null;
  savedParticipants: SavedParticipantSession[];
  showParticipantSwitcher?: boolean;
  isOrganizer: boolean;
  roomLoading: boolean;
  roomError: { status: number; message: string } | null;
  demoVotedPlaceId: string | null;
  onDemoVoteChange: (placeId: string | null) => void;
  onSwitchParticipant: (participantId: string) => void;
  onNewParticipant: () => void;
  onPanelUpdated: (nextPanel: PainelSala) => void;
  /** Depois de sair da sala: App limpa as credenciais locais do participante e volta à Home (issue #216). */
  onLeaveRoom: () => void;
  /** Depois de apagar a sala: App limpa tudo da sala neste aparelho e volta à Home (issue #216). */
  onRoomDeleted: () => void;
  onRefreshRoom: (silent?: boolean) => Promise<PainelSala | null>;
  onOpenDemo: () => void;
  onOpenTikTok: (preview: TikTokPreviewData) => void;
  onInvite: () => void;
  onNavigate: (route: AppRoute) => void;
  onToast: (message: string) => void;
}

const AVATAR_CLASSES = ['av-1', 'av-2', 'av-3', 'av-4'] as const;

const MULTIAGENT_STEPS = [
  {
    title: 'Buscando lugares',
    detail: 'Procurando, entre 289 lugares do DF, os que combinam com o gosto e o bolso da turma…',
  },
  {
    title: 'Equilibrando trajetos',
    detail: 'Calculando tempo e custo de cada pessoa para ninguém sair prejudicado…',
  },
  {
    title: 'Escrevendo as sugestões',
    detail: 'Explicando cada opção sem revelar o orçamento ou a origem de ninguém…',
  },
] as const;

// Polling da sala (#196): cadência base de 8s (a mesma do antigo setInterval) e
// backoff progressivo quando o conteúdo não muda — 8s → 16s → 32s (teto). O teto
// de ~32s equilibra economia (de 7,5 para ~1,9 ciclos/min por aba visível sem
// mudança; cada ciclo são 2 GETs) com latência: a votação é um processo humano
// de minutos e o pior atraso para aparecer uma mudança é ~32s, com o botão
// "↻ Atualizar" manual sempre disponível. Ao voltar à aba visível o refresh é
// imediato, então o teto não penaliza quem estava fora.
export const POLLING_BASE_MS = 8000;
export const POLLING_MAX_MS = 32000;

export function nextPollingDelay(currentDelayMs: number, changed: boolean): number {
  if (changed) return POLLING_BASE_MS;
  return Math.min(currentDelayMs * 2, POLLING_MAX_MS);
}

// Assinatura barata do conteúdo do painel que a turma vê mudar (status, quem
// confirmou/votou, placar, sugestões, contadores e flags de geração). É ela que
// decide o backoff: painel idêntico ao do ciclo anterior = nada mudou para
// ninguém; qualquer campo diferente reseta a cadência para a base.
export function painelPollingSignature(painel: PainelSala | null | undefined): string {
  if (!painel) return '';
  return JSON.stringify([
    painel.codigo,
    painel.status,
    painel.preencheram,
    painel.votaram,
    painel.participantes_esperados ?? null,
    painel.confirmados_total ?? null,
    painel.votaram_total ?? null,
    Boolean(painel.pode_gerar_sugestoes),
    Boolean(painel.gerar_automaticamente),
    Boolean(painel.gerando_sugestoes),
    painel.motivo_sem_sugestoes ?? null,
    painel.janela_escolhida,
    painel.sugestoes.map((s) => s.id),
    Object.entries(painel.placar ?? {}).sort(([a], [b]) => a.localeCompare(b)),
    painel.participantes.map((p) => [p.id, Boolean(p.preencheu), Boolean(p.votou)]),
    painel.avisos,
  ]);
}

function formatMotorLabel(motor: string | null | undefined): string {
  if (!motor) return '';
  if (motor === 'multiagente_langgraph') return 'Multiagente LangGraph';
  if (motor === 'regras') return 'Regras determinísticas';
  return motor;
}

function isOsmSource(sugestao: SugestaoPublica): boolean {
  return (sugestao.fonte_tipo ?? '').trim().toLowerCase() === 'osm';
}

function buildInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return '??';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

function parseFraction(text: string | undefined): { done: number; total: number } {
  if (!text) return { done: 0, total: 0 };
  const match = text.match(/(\d+)\s+de\s+(\d+)/);
  if (!match) return { done: 0, total: 0 };
  return { done: Number(match[1]), total: Number(match[2]) };
}

function iconForTipo(tipo: string): string {
  const t = tipo.toLowerCase();
  if (t.includes('café') || t.includes('cafe') || t.includes('padaria')) return '☕';
  if (t.includes('parque') || t.includes('ar livre') || t.includes('lazer')) return '🌳';
  if (t.includes('restaurante') || t.includes('jantar') || t.includes('pizza')) return '🍽️';
  return '🍻';
}

function parsePriceNumber(label: string): number {
  const match = label.match(/(\d+)/);
  return match ? Number(match[1]) : 9999;
}

type SortMode = 'ia' | 'preco' | 'votos' | 'tempo';

export function VotacaoPage({
  roomCode,
  isDemo,
  panel,
  myView,
  savedParticipants,
  showParticipantSwitcher = false,
  isOrganizer,
  roomLoading,
  roomError,
  demoVotedPlaceId,
  onDemoVoteChange,
  onSwitchParticipant,
  onNewParticipant,
  onPanelUpdated,
  onLeaveRoom,
  onRoomDeleted,
  onRefreshRoom,
  onOpenDemo,
  onOpenTikTok,
  onInvite,
  onNavigate,
  onToast,
}: VotacaoPageProps) {
  const [roundIdx, setRoundIdx] = useState(0);
  const [sortMode, setSortMode] = useState<SortMode>('ia');
  const [selectedChoices, setSelectedChoices] = useState<string[]>([]);
  const [actionBusy, setActionBusy] = useState<null | 'generate' | 'vote' | 'close' | 'expected' | 'remove' | 'delete-room'>(null);
  const [agentStepIdx, setAgentStepIdx] = useState(0);
  const [demoSimulatingSearch, setDemoSimulatingSearch] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [closeDialogOpen, setCloseDialogOpen] = useState(false);
  // Último conteúdo sincronizado do servidor (sala + participante + votos ordenados).
  // O polling entrega um array novo com o mesmo conteúdo: comparar por conteúdo
  // (e não por identidade) evita re-aplicar a mesma seleção a cada ciclo (#219).
  const lastSyncedVotesRef = useRef<string | null>(null);
  // Voto salvo ao tocar, aguardando eco do servidor (chave sala|participante|votos
  // ordenados): enquanto o servidor não ecoa exatamente esses votos, um ciclo de
  // polling iniciado antes do POST não pode reverter a seleção otimista.
  const awaitingVoteEchoRef = useRef<string | null>(null);
  // Guarda síncrona contra toques concorrentes durante o POST de voto (o estado
  // actionBusy só muda no próximo render; o ref vale já no mesmo tick).
  const voteInFlightRef = useRef(false);
  // Espelho síncrono do POST de encerramento, para voto×encerrar serem
  // mutuamente exclusivos já no mesmo tick (o estado actionBusy chega depois).
  const closeInFlightRef = useRef(false);
  // Token do dono atual de actionBusy: o finally de voto/encerrar só limpa o
  // busy se ainda for o seu token — o término de um não zera o busy do outro.
  const actionBusyTokenRef = useRef(0);
  // Opção com POST de voto em voo: o botão dela mostra "Salvando…" e nunca
  // afirma "✓ salvo" antes da resposta do servidor.
  const [pendingVoteOptionId, setPendingVoteOptionId] = useState<string | null>(null);
  const [pendingRemoval, setPendingRemoval] = useState<{ id: string; nome: string; propria: boolean } | null>(null);
  const [deleteRoomDialogOpen, setDeleteRoomDialogOpen] = useState(false);

  useEffect(() => {
    const serverVotes = myView?.meus_votos ?? [];
    const syncKey = `${roomCode}|${myView?.participante_id ?? ''}|${[...serverVotes].sort().join('|')}`;
    const awaitingEcho = awaitingVoteEchoRef.current;
    if (awaitingEcho !== null) {
      const awaitingPrefix = awaitingEcho.split('|').slice(0, 2).join('|');
      const myPrefix = `${roomCode}|${myView?.participante_id ?? ''}`;
      if (awaitingPrefix !== myPrefix) {
        // Trocou de sala/participante com um eco pendente: libera o sync normal.
        awaitingVoteEchoRef.current = null;
      } else if (awaitingEcho === syncKey) {
        // O servidor ecoou exatamente o voto salvo ao tocar: atualiza a linha de
        // base e libera o sync (a seleção otimista já é essa, nada muda na tela).
        awaitingVoteEchoRef.current = null;
        lastSyncedVotesRef.current = syncKey;
        return;
      } else {
        // Polling pré-resposta (votos antigos): não reverte o toque otimista nem
        // atualiza a linha de base enquanto o eco do voto salvo não chega.
        return;
      }
    }
    if (lastSyncedVotesRef.current === syncKey) return;
    lastSyncedVotesRef.current = syncKey;
    setSelectedChoices(serverVotes);
  }, [myView?.meus_votos, myView?.participante_id, roomCode]);

  // Avança visualmente os estágios do grafo multiagente enquanto gera sugestões
  useEffect(() => {
    if (actionBusy !== 'generate' && !demoSimulatingSearch) {
      setAgentStepIdx(0);
      return;
    }
    setAgentStepIdx(0);
    const t1 = window.setTimeout(() => setAgentStepIdx(1), 2200);
    const t2 = window.setTimeout(() => setAgentStepIdx(2), 4600);
    const tEnd = demoSimulatingSearch
      ? window.setTimeout(() => {
          setDemoSimulatingSearch(false);
          onToast('Simulação multiagente concluída! Escolha sua opção.');
        }, 7200)
      : null;
    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
      if (tEnd !== null) window.clearTimeout(tEnd);
    };
  }, [actionBusy, demoSimulatingSearch, onToast]);

  // Polling da sala (#196): o callback e o painel chegam por props como objetos
  // novos a cada render/ciclo (o App recriava a arrow de onRefreshRoom e cada
  // GET devolve um painel novo), então depender deles destruía e recriava o
  // intervalo a cada ciclo. O agendador lê sempre o callback mais recente via
  // ref e só depende de primitivos estáveis (modo demo, sala ativa, código).
  const onRefreshRoomRef = useRef(onRefreshRoom);
  useEffect(() => {
    onRefreshRoomRef.current = onRefreshRoom;
  });

  // `panel` é objeto novo a cada ciclo; o booleano derivado é o mesmo enquanto
  // a sala estiver ativa (nem demo, nem orquestrado, com painel carregado).
  const pollingActive = !isDemo && panel !== null && panel.status !== 'orquestrado';
  useEffect(() => {
    if (!pollingActive) return;
    let cancelled = false;
    let timer: number | null = null;
    let delayMs = POLLING_BASE_MS;
    let lastSignature: string | null = null;

    const clearTimer = () => {
      if (timer !== null) {
        window.clearTimeout(timer);
        timer = null;
      }
    };

    const schedule = () => {
      if (cancelled || document.hidden) return;
      clearTimer();
      timer = window.setTimeout(() => {
        void tick();
      }, delayMs);
    };

    // Um tick por vez: o visibilitychange pode disparar tick() com outro ainda
    // em voo (ex.: logo após tocar). O refreshRoom do App já descarta resposta
    // tardia por sequência; aqui o tick concorrente nem dispara um segundo GET.
    let tickInFlight = false;
    const tick = async () => {
      if (tickInFlight) return;
      tickInFlight = true;
      timer = null;
      try {
        if (cancelled || document.hidden) return;
        const fetched = await onRefreshRoomRef.current(true);
        if (cancelled || document.hidden) return;
        // A 1ª amostra só estabelece a linha de base (não conta como "sem
        // mudança"); depois disso, conteúdo igual ao do ciclo anterior dobra a
        // espera até o teto e qualquer mudança volta à cadência base.
        const isFirstSample = lastSignature === null;
        const changed =
          fetched !== null &&
          !isFirstSample &&
          painelPollingSignature(fetched) !== lastSignature;
        if (fetched !== null) {
          lastSignature = painelPollingSignature(fetched);
        }
        delayMs = nextPollingDelay(delayMs, changed || isFirstSample);
        schedule();
      } finally {
        tickInFlight = false;
      }
    };

    const handleVisibilityChange = () => {
      if (cancelled) return;
      if (document.hidden) {
        // Aba oculta/em segundo plano: pausa total — nenhum GET enquanto oculta.
        clearTimer();
        return;
      }
      // Voltou à aba: refresh imediato na cadência base (não espera o timer).
      delayMs = POLLING_BASE_MS;
      clearTimer();
      void tick();
    };

    document.addEventListener('visibilitychange', handleVisibilityChange);
    schedule();
    return () => {
      cancelled = true;
      clearTimer();
      document.removeEventListener('visibilitychange', handleVisibilityChange);
    };
    // roomCode reinicia o agendador (e o delay) ao trocar de sala; panel e
    // onRefreshRoom entram só via refs/primitivo acima, de propósito.
  }, [pollingActive, roomCode]);

  const currentRound = VOTING_ROUNDS[roundIdx];
  const hasDemoVoted = demoVotedPlaceId !== null;

  const demoMembers: FriendMember[] = [
    {
      id: 'joao',
      initials: 'JS',
      avatarClass: 'av-1',
      name: 'João',
      statusLine: 'Votou · Asa Norte',
      tagText: 'Votou',
      tagTone: 'ok',
    },
    {
      id: 'pedro',
      initials: 'PM',
      avatarClass: 'av-2',
      name: 'Pedro',
      statusLine: 'Votou · Sudoeste',
      tagText: 'Votou',
      tagTone: 'ok',
    },
    {
      id: 'bia',
      initials: 'BL',
      avatarClass: 'av-3',
      name: 'Bia',
      statusLine: 'Votou · Águas Claras',
      tagText: 'Votou',
      tagTone: 'ok',
    },
    {
      id: 'marina',
      initials: 'ME',
      avatarClass: 'av-4',
      name: 'Marina (Você)',
      statusLine: hasDemoVoted ? 'Voto confirmado' : 'Falta escolher 1 opção',
      tagText: hasDemoVoted ? 'Votou' : 'Pendente',
      tagTone: hasDemoVoted ? 'ok' : 'warn',
    },
  ];

  const realMembers: FriendMember[] = (panel?.participantes ?? []).map((p, idx) => {
    const isMe = myView?.participante_id === p.id;
    // `votou` vem do painel para todas as pessoas (#217); o fallback por `meus_votos`
    // cobre painéis antigos/cache em que o campo ainda não existe.
    const voted = p.votou ?? (isMe && (myView?.meus_votos.length ?? 0) > 0);
    return {
      id: p.id,
      initials: buildInitials(p.nome),
      avatarClass: AVATAR_CLASSES[idx % AVATAR_CLASSES.length],
      name: isMe ? `${p.nome} (Você)` : p.nome,
      statusLine: voted
        ? 'Voto registrado'
        : p.preencheu
          ? 'Dados confirmados'
          : 'Preenchendo dados',
      tagText: voted ? 'Votou' : p.preencheu ? 'Pronto' : 'Preenchendo',
      tagTone: voted || p.preencheu ? 'ok' : 'warn',
    };
  });

  const cycleRound = (delta: number) => {
    const nextIdx = (roundIdx + delta + VOTING_ROUNDS.length) % VOTING_ROUNDS.length;
    setRoundIdx(nextIdx);
    onToast(`Exibindo: ${VOTING_ROUNDS[nextIdx].tag}`);
  };

  const toggleDemoVote = (option: VotingPlaceOption) => {
    if (demoVotedPlaceId === option.id) {
      onDemoVoteChange(null);
      onToast('Voto removido. Escolha uma opção.');
    } else {
      onDemoVoteChange(option.id);
      onToast(`Voto salvo em ${option.title}!`);
    }
  };

  // Tocar salva na hora (sem barra de confirmação): aplica a seleção otimista,
  // persiste com votarSala reusando a semântica do antigo confirmar (painel
  // atualizado + refresh) e reverte para as escolhas anteriores se falhar.
  const toggleRealChoice = async (optionId: string) => {
    if (!panel || panel.status !== 'votacao') return;
    if (!myView?.confirmado) {
      onToast('Confirme seus dados secretos antes de votar.');
      return;
    }
    if (actionBusy === 'vote' || voteInFlightRef.current) return;
    if (actionBusy === 'close' || closeInFlightRef.current) {
      onToast('A votação está sendo encerrada — aguarde um instante.');
      return;
    }
    const creds = getRoomCredentials(roomCode);
    if (!creds.participante_id || !creds.token) {
      const msg = 'Faltou a sua credencial desta sala neste aparelho. Atualize a página e tente de novo.';
      setActionError(msg);
      onToast(`Voto não salvado: ${msg}`);
      return;
    }
    const previousChoices = selectedChoices;
    const nextChoices = previousChoices.includes(optionId)
      ? previousChoices.filter((id) => id !== optionId)
      : [...previousChoices, optionId];
    if (nextChoices.length === 0) {
      // O backend rejeita voto vazio (422): desmarcar a última não esvazia.
      onToast('Ao menos uma opção precisa ficar marcada — é ela que conta como seu voto.');
      return;
    }
    voteInFlightRef.current = true;
    awaitingVoteEchoRef.current = `${roomCode}|${creds.participante_id}|${[...nextChoices].sort().join('|')}`;
    const busyToken = ++actionBusyTokenRef.current;
    setActionError(null);
    setActionBusy('vote');
    setPendingVoteOptionId(optionId);
    setSelectedChoices(nextChoices);
    try {
      const updated = await votarSala(roomCode, creds.participante_id, creds.token, nextChoices);
      // O POST bem-sucedido já é a confirmação do servidor (devolve o painel):
      // libera o eco aqui, sem depender do refresh seguinte. Se esse refresh
      // falhar (minha-visão transitória), o próximo poll corrige sem travar o
      // sync; a linha de base (lastSyncedVotesRef) NÃO avança para a chave nova,
      // então uma entrega antiga intermediária não reverte a seleção otimista.
      awaitingVoteEchoRef.current = null;
      onPanelUpdated(updated);
      await onRefreshRoom(true);
      onToast(
        updated.status === 'orquestrado'
          ? 'Todos votaram! Rolê fechado!'
          : `Voto salvo (${nextChoices.join(', ')})!`,
      );
    } catch (err) {
      awaitingVoteEchoRef.current = null;
      setSelectedChoices(previousChoices);
      const msg = err instanceof ApiError ? err.message : 'Não foi possível registrar seu voto.';
      setActionError(msg);
      // Toast visível de onde a pessoa está (o card): o erro no topo da página
      // não alcança quem acabou de tocar — rollback silencioso nunca mais.
      onToast(`Voto não salvado: ${msg}`);
    } finally {
      voteInFlightRef.current = false;
      if (actionBusyTokenRef.current === busyToken) {
        setActionBusy(null);
        setPendingVoteOptionId(null);
      }
    }
  };

  const handleGenerateSuggestions = async () => {
    if (actionBusy === 'generate') return;
    const creds = getRoomCredentials(roomCode);
    if (!creds.token_organizador) return;
    setActionError(null);
    setActionBusy('generate');
    try {
      const updated = await gerarSugestoes(roomCode, creds.token_organizador);
      onPanelUpdated(updated);
      onToast(
        updated.sugestoes.length > 0
          ? `${updated.sugestoes.length} sugestões geradas para votação!`
          : 'Nenhum local atendeu a todas as restrições do grupo.',
      );
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Erro ao gerar sugestões.');
    } finally {
      setActionBusy(null);
    }
  };

  const handleDefinirEsperados = async (quantidade: number) => {
    if (actionBusy === 'expected') return;
    const creds = getRoomCredentials(roomCode);
    if (!creds.token_organizador) return;
    setActionError(null);
    setActionBusy('expected');
    try {
      const updated = await definirParticipantesEsperados(roomCode, quantidade, creds.token_organizador);
      onPanelUpdated(updated);
      onToast(
        panel?.status === 'votacao'
          ? `Rolê para ${quantidade} pessoas.`
          : `Rolê para ${quantidade} pessoas. As sugestões saem sozinhas quando todos confirmarem!`,
      );
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Não foi possível ajustar o número de pessoas.');
    } finally {
      setActionBusy(null);
    }
  };

  const handleCloseVoting = async () => {
    // Exclusão mútua voto×encerrar: encerrar com voto em voo é a corrida que
    // devolvia 409 ao cartão de quem votava — avisa e mantém o diálogo aberto.
    if (voteInFlightRef.current || actionBusy === 'vote') {
      onToast('Aguarde o voto terminar de salvar para encerrar a votação.');
      return;
    }
    if (closeInFlightRef.current || actionBusy === 'close') return;
    const creds = getRoomCredentials(roomCode);
    if (!creds.token_organizador) return;
    const busyToken = ++actionBusyTokenRef.current;
    closeInFlightRef.current = true;
    setActionError(null);
    setActionBusy('close');
    try {
      const updated = await fecharVotacao(roomCode, creds.token_organizador);
      onPanelUpdated(updated);
      setCloseDialogOpen(false);
      onToast('Votação encerrada! Confira o vencedor.');
      onNavigate('/resultado');
    } catch (err) {
      setCloseDialogOpen(false);
      setActionError(err instanceof ApiError ? err.message : 'Erro ao encerrar votação.');
    } finally {
      closeInFlightRef.current = false;
      if (actionBusyTokenRef.current === busyToken) setActionBusy(null);
    }
  };

  const handleConfirmRemoval = async () => {
    if (!pendingRemoval || actionBusy === 'remove') return;
    const alvo = pendingRemoval;
    const creds = getRoomCredentials(roomCode);
    const token = alvo.propria ? creds.token : creds.token_organizador;
    if (!token || (alvo.propria && creds.participante_id !== alvo.id)) {
      setPendingRemoval(null);
      setActionError('Faltou a sua credencial desta sala neste aparelho. Atualize a página e tente de novo.');
      return;
    }
    setActionError(null);
    setActionBusy('remove');
    try {
      const resultado = await removerParticipante(roomCode, alvo.id, token);
      forgetSavedParticipant(roomCode, alvo.id);
      setPendingRemoval(null);
      if (alvo.propria) {
        onLeaveRoom();
        onToast('Você saiu da sala.');
      } else {
        onPanelUpdated(resultado.sala);
        onToast(
          resultado.sala.status === 'coletando' && (panel?.status === 'votacao')
            ? `${alvo.nome} foi removido(a). As sugestões foram descartadas para gerar de novo.`
            : `${alvo.nome} foi removido(a) da sala.`,
        );
      }
    } catch (err) {
      setPendingRemoval(null);
      setActionError(err instanceof ApiError ? err.message : 'Erro ao remover o participante.');
    } finally {
      setActionBusy(null);
    }
  };

  const handleDeleteRoom = async () => {
    if (actionBusy === 'delete-room') return;
    const creds = getRoomCredentials(roomCode);
    if (!creds.token_organizador) return;
    setActionError(null);
    setActionBusy('delete-room');
    try {
      await apagarSala(roomCode, creds.token_organizador);
      setDeleteRoomDialogOpen(false);
      onRoomDeleted();
      onToast('Sala apagada.');
    } catch (err) {
      setDeleteRoomDialogOpen(false);
      setActionError(err instanceof ApiError ? err.message : 'Erro ao apagar a sala.');
    } finally {
      setActionBusy(null);
    }
  };

  // Sair (na própria linha) e Remover (do organizador) por pessoa na turma (issue #216).
  // O organizador não ganha "Remover" na própria linha de participante: apaga a sala.
  const renderMemberAction = (member: FriendMember) => {
    if (isDemo || !panel) return null;
    const participante = panel.participantes.find((p) => p.id === member.id);
    if (!participante) return null;
    const propria = myView?.participante_id === participante.id;
    if (propria) {
      return (
        <button
          type="button"
          className="friend-action-btn"
          disabled={actionBusy === 'remove'}
          aria-label={`Sair da sala (${participante.nome})`}
          onClick={() => setPendingRemoval({ id: participante.id, nome: participante.nome, propria: true })}
        >
          Sair
        </button>
      );
    }
    const ehOrganizadorNaPropriaLinha =
      participante.nome.trim().toLocaleLowerCase('pt-BR') ===
      (panel.organizador ?? '').trim().toLocaleLowerCase('pt-BR');
    if (isOrganizer && !ehOrganizadorNaPropriaLinha) {
      return (
        <button
          type="button"
          className="friend-action-btn danger"
          disabled={actionBusy === 'remove'}
          aria-label={`Remover ${participante.nome} da sala`}
          onClick={() => setPendingRemoval({ id: participante.id, nome: participante.nome, propria: false })}
        >
          Remover
        </button>
      );
    }
    return null;
  };

  if (!isDemo && roomError) {
    return (
      <div className="workspace">
        <main id="conteudo-principal" className="main-col">
          <header className="stage-header">
            <div className="stage-header-title">
              <h1>Sala {roomCode}</h1>
            </div>
            <Stepper activeStep={3} inline roomStatus={panel?.status} isDemo={isDemo} onNavigate={onNavigate} />
          </header>
          <section className="panel-card status-state-card">
            <BrasiliaMascote
              mood="confused"
              variant="inline"
              size="sm"
              badge={roomError.status === 404 ? 'Sala não encontrada' : 'Ops!'}
            />
            <h2>{roomError.status === 404 ? 'Sala não encontrada' : 'Erro ao carregar sala'}</h2>
            <p className="card-sub">{roomError.message}</p>
            <div className="btn-row">
              <button type="button" className="btn-primary" onClick={() => void onRefreshRoom()}>
                Tentar de novo
              </button>
              <button type="button" className="btn-secondary" onClick={onOpenDemo}>
                Ver sala DEMO
              </button>
              <button type="button" className="btn-secondary" onClick={() => onNavigate('/')}>
                Início
              </button>
            </div>
          </section>
        </main>
      </div>
    );
  }

  const voteStats = isDemo
    ? { done: hasDemoVoted ? 4 : 3, total: 4 }
    : panel?.status === 'coletando'
      ? parseFraction(panel.preencheram)
      : parseFraction(panel?.votaram);
  const progressPct =
    voteStats.total > 0 ? Math.round((voteStats.done / voteStats.total) * 100) : 0;
  const progressTitle =
    !isDemo && panel?.status === 'coletando' ? 'Preenchimento da turma' : 'Votos da turma';
  const progressLabel = isDemo
    ? hasDemoVoted
      ? '4 de 4 votaram!'
      : '3 de 4 já votaram'
    : !panel
      ? 'Carregando…'
      : panel.status === 'coletando'
        ? `${panel.preencheram} confirmaram`
        : `${panel.votaram} votaram`;

  const realSuggestions = panel?.sugestoes ?? [];
  const esperados = panel?.participantes_esperados ?? null;
  const confirmadosTotal =
    panel?.confirmados_total ?? panel?.participantes.filter((p) => p.preencheu).length ?? 0;
  const votaramTotal =
    panel?.votaram_total ?? panel?.participantes.filter((p) => p.votou).length ?? 0;
  // Contadores agregados do funil (#217): totais por etapa no painel da turma.
  // "Resultado" só aparece quando a votação fecha (`orquestrado`).
  const stageSummary = isDemo
    ? [
        { id: 'meus-dados', label: 'Meus dados', value: '4 de 4' },
        { id: 'votacao', label: 'Votação', value: `${hasDemoVoted ? 4 : 3} de 4` },
      ]
    : panel
      ? [
          {
            id: 'meus-dados',
            label: 'Meus dados',
            value: `${confirmadosTotal} de ${panel.participantes.length}`,
          },
          {
            id: 'votacao',
            label: 'Votação',
            value: `${votaramTotal} de ${confirmadosTotal}`,
          },
          ...(panel.status === 'orquestrado'
            ? [{ id: 'resultado', label: 'Resultado', value: '✓ fechado' }]
            : []),
        ]
      : undefined;
  // #218: o ajuste de "Pessoas no rolê" fica visível no topo do painel, em
  // `coletando` e em `votacao` (o backend só barra quando já `orquestrado`).
  // As regras continuam no backend: mínimo = quem já entrou (nunca abaixo de
  // 2, de confirmados ou de participantes) e teto 20 — aqui só exibição/ação.
  const expectedMinimo = Math.max(
    2,
    confirmadosTotal,
    panel?.participantes.length ?? 0,
  );
  const expectedAtual = esperados ?? expectedMinimo;
  const showExpectedBar = !isDemo && panel != null && panel.status !== 'orquestrado';
  const canVoteReal = !isDemo && panel?.status === 'votacao' && Boolean(myView?.confirmado);

  const votacaoMascote: { mood: MascoteMood; badge: string; caption: string } =
    actionBusy === 'generate' || demoSimulatingSearch
      ? agentStepIdx === 0
        ? {
            mood: 'searching',
            badge: 'Agente de Pesquisa',
            caption: 'Explorando lugares na base RAG e catálogo oficial do DF…',
          }
        : {
            mood: 'searching-circle',
            badge: agentStepIdx === 1 ? 'Logística & Justiça' : 'Redigindo cartões',
            caption: 'Calculando trajetos justos pela regra da Menor Miséria…',
          }
      : panel?.status === 'orquestrado' || (isDemo && hasDemoVoted)
        ? {
            mood: 'celebrate',
            badge: 'Rolê fechado!',
            caption: 'Votos concluídos! A Brasília já chegou no destino da turma.',
          }
        : actionError || (panel?.avisos?.length ?? 0) > 0
          ? {
              mood: 'confused',
              badge: 'Atenção na sala',
              caption: 'Confira o aviso destacado — pode valer ajustar algum critério.',
            }
          : !isDemo && panel?.status === 'coletando'
            ? {
                mood: 'idle',
                badge: 'Sala de espera',
                caption: 'Aguardando a turma confirmar os dados secretos para gerar opções.',
              }
            : {
                mood: 'idle',
                badge: 'Hora do voto',
                caption: 'Toque em “Votar na opção” para salvar na hora — dá para mudar até a votação encerrar.',
              };
  const needsConfirmToVote =
    !isDemo && panel?.status === 'votacao' && realSuggestions.length > 0 && !myView?.confirmado;

  return (
    <div className="workspace">
      <main id="conteudo-principal" className="main-col">
        <header className="stage-header">
          <div className="stage-header-title">
            <h1>{!isDemo && panel?.status === 'coletando' ? 'Sala de espera' : 'Votação da turma'}</h1>
            <button
              type="button"
              className="btn-compact"
              onClick={() => onNavigate('/meus-dados')}
            >
              {myView ? 'Ajustar meus dados' : 'Preencher meus dados'}
            </button>
            {!isDemo && (
              <button
                type="button"
                className="btn-compact"
                onClick={() => void onRefreshRoom()}
                disabled={roomLoading}
              >
                {roomLoading ? 'Atualizando…' : '↻ Atualizar'}
              </button>
            )}
          </div>
          <Stepper activeStep={3} inline roomStatus={panel?.status} isDemo={isDemo} onNavigate={onNavigate} />
        </header>

        {showExpectedBar && (
          <section className="expected-participants-bar" aria-label="Pessoas no rolê">
            <div className="expected-participants-info">
              <strong>Pessoas no rolê: {esperados ?? 'não definido'}</strong>
              <span className="card-sub">
                {esperados != null
                  ? `${confirmadosTotal} de ${esperados} confirmaram. `
                  : `${confirmadosTotal} confirmaram. `}
                {isOrganizer
                  ? panel?.status === 'votacao'
                    ? 'Você ainda pode ajustar o número antes de encerrar a votação — as sugestões já foram geradas.'
                    : 'As sugestões saem sozinhas quando todos confirmarem — aumente se mais gente for entrar.'
                  : panel?.status === 'votacao'
                    ? 'Número esperado definido por quem criou a sala; as sugestões já foram geradas.'
                    : 'Número esperado definido por quem criou a sala; as sugestões saem sozinhas quando todos confirmarem.'}
              </span>
            </div>
            {isOrganizer ? (
              <div className="expected-participants-controls" aria-label="Ajustar número de pessoas no rolê">
                <button
                  type="button"
                  className="btn-secondary"
                  aria-label="Diminuir número de pessoas"
                  disabled={actionBusy === 'expected' || expectedAtual <= expectedMinimo}
                  onClick={() =>
                    void handleDefinirEsperados(
                      Math.max(expectedMinimo, expectedAtual - 1),
                    )
                  }
                >
                  −
                </button>
                <strong aria-live="polite">{expectedAtual}</strong>
                <button
                  type="button"
                  className="btn-secondary"
                  aria-label="Aumentar número de pessoas"
                  disabled={actionBusy === 'expected' || expectedAtual >= 20}
                  onClick={() =>
                    void handleDefinirEsperados(Math.min(20, Math.max(expectedMinimo, expectedAtual + 1)))
                  }
                >
                  +
                </button>
                <span className="card-sub" style={{ margin: 0 }} aria-live="polite">
                  {actionBusy === 'expected' ? 'Salvando…' : 'Pessoas no rolê'}
                </span>
              </div>
            ) : (
              <span className="info-tag ok" aria-label="Pessoas esperadas no rolê">
                {esperados != null
                  ? `${confirmadosTotal}/${esperados} confirmaram`
                  : `${confirmadosTotal} confirmaram`}
              </span>
            )}
          </section>
        )}

        {!isDemo && showParticipantSwitcher && (
          <ParticipantSwitcher
            savedParticipants={savedParticipants}
            activeParticipantId={myView?.participante_id}
            activeParticipantName={myView?.nome}
            onSwitch={onSwitchParticipant}
            onAddNew={onNewParticipant}
          />
        )}

        {actionError && (
          <div className="inline-feedback err" role="alert">
            {actionError}
          </div>
        )}

        {isDemo ? (
          <>
            <div className="demo-mascote-toolbar" aria-label="Simulação rápida da busca multiagente">
              <strong>Teste rápido DEMO:</strong>
              <button
                type="button"
                className="btn-compact"
                disabled={demoSimulatingSearch}
                onClick={() => setDemoSimulatingSearch(true)}
              >
                {demoSimulatingSearch
                  ? 'Rodando multiagente…'
                  : '✨ Simular busca multiagente (7s)'}
              </button>
              <button
                type="button"
                className="btn-compact"
                onClick={() => onNavigate('/resultado')}
              >
                Ir direto ao Resultado →
              </button>
            </div>

            {demoSimulatingSearch && (
              <div
                className="multiagent-progress"
                role="status"
                aria-live="polite"
                aria-busy="true"
                style={{ marginBottom: '12px' }}
              >
                <div className="multiagent-progress-layout">
                  <div className="multiagent-mascote-box">
                    <BrasiliaMascote
                      mood={agentStepIdx === 0 ? 'searching' : 'searching-circle'}
                      variant="card"
                      size="sm"
                      badge={MULTIAGENT_STEPS[agentStepIdx]?.title ?? 'Orquestrando'}
                      caption={MULTIAGENT_STEPS[agentStepIdx]?.detail}
                    />
                  </div>
                  <div className="multiagent-progress-body">
                    <div className="multiagent-progress-head">
                      <span className="multiagent-spinner" aria-hidden="true" />
                      <strong>Simulando orquestração multiagente…</strong>
                    </div>
                    <ol className="multiagent-steps">
                      {MULTIAGENT_STEPS.map((step, idx) => {
                        const stateClass =
                          idx < agentStepIdx
                            ? 'is-done'
                            : idx === agentStepIdx
                              ? 'is-active'
                              : '';
                        return (
                          <li key={step.title} className={`multiagent-step ${stateClass}`}>
                            <span className="multiagent-step-dot" aria-hidden="true">
                              {idx < agentStepIdx ? '✓' : idx + 1}
                            </span>
                            <div>
                              <strong>{step.title}</strong>
                              <span>{step.detail}</span>
                            </div>
                          </li>
                        );
                      })}
                    </ol>
                  </div>
                </div>
              </div>
            )}

            {hasDemoVoted && (
              <div className="finish-banner">
                <span>4/4 votos fechados! A Brasília chegou no destino.</span>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => onNavigate('/resultado')}
                >
                  Ver resultado final →
                </button>
              </div>
            )}

            <div className="section-head">
              <div className="section-head-left">
                <h2>3 opções selecionadas</h2>
                <span className="info-tag ok">{currentRound.tag}</span>
              </div>
              <div className="sort-pills-bar" role="group" aria-label="Ordenar opções">
                {(
                  [
                    ['ia', '✨ IA'],
                    ['preco', '💸 Menor preço'],
                    ['votos', '🔥 Mais votado'],
                  ] as const
                ).map(([mode, label]) => (
                  <button
                    key={mode}
                    type="button"
                    className={`sort-pill-btn ${sortMode === mode ? 'active' : ''}`}
                    aria-pressed={sortMode === mode}
                    onClick={() => setSortMode(mode)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <div className="carousel-controls">
                <button
                  type="button"
                  className="btn-compact"
                  onClick={() => cycleRound(-1)}
                  aria-label="Opções anteriores"
                >
                  ‹
                </button>
                <button
                  type="button"
                  className="btn-compact"
                  onClick={() => cycleRound(1)}
                  aria-label="Mais opções"
                >
                  ›
                </button>
                <button type="button" className="btn-compact" onClick={() => cycleRound(1)}>
                  Recalcular
                </button>
              </div>
            </div>

            <section className="roles-grid" aria-label="Cartões de votação">
              {[...currentRound.options]
                .sort((a, b) => {
                  if (sortMode === 'preco') {
                    return parsePriceNumber(a.priceLabel) - parsePriceNumber(b.priceLabel);
                  }
                  if (sortMode === 'votos') {
                    const va = a.baseVotes + (demoVotedPlaceId === a.id ? 1 : 0);
                    const vb = b.baseVotes + (demoVotedPlaceId === b.id ? 1 : 0);
                    return vb - va;
                  }
                  return 0;
                })
                .map((option) => {
                const isVoted = demoVotedPlaceId === option.id;
                const votes = option.baseVotes + (isVoted ? 1 : 0);
                const firstWord = option.title.split(' ')[0];

                return (
                  <article
                    key={option.id}
                    className={`${option.featured ? 'card-featured' : 'card-place'} ${
                      isVoted ? 'is-voted' : ''
                    }`}
                  >
                    <div>
                      <div className="card-top-tags">
                        {option.badgeTop && <span className="info-tag ok">{option.badgeTop}</span>}
                        <span className={`info-tag ${option.featured ? 'on-dark' : ''}`}>
                          {option.timeLabel}
                        </span>
                        <span className={`info-tag ${option.featured ? 'on-dark' : ''}`}>
                          {option.priceLabel}
                        </span>
                      </div>

                      <div className="place-header">
                        <div className="place-icon-box" aria-hidden="true">
                          {option.icon}
                        </div>
                        <div>
                          <h3 className="place-title">{option.title}</h3>
                          <div className="place-address">{option.address}</div>
                        </div>
                      </div>

                      <p className="place-desc">{option.description}</p>
                    </div>

                    {option.featured ? (
                      <div className="rationale-dark">
                        <strong>Por que o agente recomendou</strong>
                        <span>{option.rationale}</span>
                      </div>
                    ) : (
                      <div className="rationale-light">{option.rationale}</div>
                    )}

                    <div>
                      <div className="vote-count-line" style={{ marginBottom: '6px' }}>
                        <span>
                          Votos atuais: <strong>{votes}</strong>
                        </span>
                        <span style={{ color: option.featured ? 'var(--aqua)' : 'var(--muted)' }}>
                          {option.statusHint}
                        </span>
                      </div>
                      <div
                        className={`vote-meter ${option.featured ? 'on-dark' : ''}`}
                        aria-hidden="true"
                      >
                        <span
                          className="vote-meter-fill"
                          style={{ width: `${Math.min(100, Math.round((votes / 4) * 100))}%` }}
                        />
                      </div>

                      <div className="card-actions">
                        <button
                          type="button"
                          className={`btn-primary ${isVoted ? 'voted-state' : ''}`}
                          onClick={() => toggleDemoVote(option)}
                        >
                          {isVoted
                            ? '✓ Voto registrado'
                            : option.featured
                              ? `Votar no ${firstWord}`
                              : 'Votar'}
                        </button>
                        {(option.tiktokHandle?.trim() || option.tiktokDesc?.trim()) && (
                          <button
                            type="button"
                            className={`btn-secondary ${option.featured ? 'on-dark' : ''}`}
                            onClick={() =>
                              onOpenTikTok({
                                title: option.title,
                                subtitle: option.address,
                                handle: option.tiktokHandle,
                                description: option.tiktokDesc,
                              })
                            }
                          >
                            Checar lugar
                          </button>
                        )}
                      </div>
                    </div>
                  </article>
                );
              })}
            </section>

            <section className="organizer-zone" aria-labelledby="demo-organizer-zone-title">
              <div>
                <h3 id="demo-organizer-zone-title">Área de quem criou a sala (DEMO)</h3>
                <p className="card-sub">
                  {hasDemoVoted ? '4 de 4' : '3 de 4'} votaram. Ao encerrar, o lugar mais votado
                  vira o rolê e ninguém mais pode votar.
                </p>
              </div>
              <button
                type="button"
                className="btn-danger-outline"
                onClick={() => setCloseDialogOpen(true)}
              >
                Encerrar votação…
              </button>
            </section>
          </>
        ) : (
          <>
            {panel?.status === 'orquestrado' && (
              <div className="finish-banner">
                <span>{panel.resultado?.mensagem || '🎉 Rolê orquestrado com sucesso!'}</span>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => onNavigate('/resultado')}
                >
                  Ver resultado final →
                </button>
              </div>
            )}

            {(panel?.avisos?.length ?? 0) > 0 && (
              <div className="inline-feedback warn" role="status">
                {panel?.avisos.join(' ')}
              </div>
            )}

            {panel?.motivo_sem_sugestoes && (
              <div className="inline-feedback warn" role="status">
                <strong>Nenhum lugar encontrado.</strong> {panel.motivo_sem_sugestoes}
              </div>
            )}

            {realSuggestions.length === 0 ? (
              <section className="panel-card status-state-card">
                <div className="card-header">
                  <h2>{panel ? `${panel.nome_role} · ${panel.codigo}` : 'Carregando sala…'}</h2>
                  <span className="info-tag warn">
                    {panel ? `${panel.preencheram} confirmaram` : 'Sincronizando'}
                  </span>
                </div>
                <p className="card-sub">
                  {panel?.gerando_sugestoes
                    ? 'Gerando sugestões agora — os cartões aparecem aqui em alguns instantes.'
                    : panel?.gerar_automaticamente
                    ? 'Todo mundo confirmou! As sugestões serão geradas automaticamente — elas aparecem aqui em alguns instantes.'
                    : esperados
                      ? `Faltam ${Math.max(esperados - confirmadosTotal, 0)} de ${esperados} pessoas confirmarem para as sugestões serem geradas automaticamente.`
                      : panel?.pode_gerar_sugestoes
                        ? 'Todo mundo que entrou já confirmou. Quem criou a sala pode gerar as sugestões agora — ou definir quantas pessoas vêm no rolê (controle “Pessoas no rolê” no topo do painel, acima) para a geração sair sozinha quando todos confirmarem.'
                        : 'Faltam pessoas: são necessárias pelo menos 2 pessoas com os dados confirmados para gerar as sugestões.'}
                </p>

                <div className="btn-row">
                  {!myView?.confirmado && (
                    <button
                      type="button"
                      className="btn-primary"
                      onClick={() => onNavigate('/meus-dados')}
                    >
                      Preencher / confirmar meus dados →
                    </button>
                  )}

                  {isOrganizer && (
                    <button
                      type="button"
                      className="btn-primary"
                      disabled={
                        !panel?.pode_gerar_sugestoes ||
                        actionBusy === 'generate' ||
                        panel?.gerando_sugestoes ||
                        panel?.gerar_automaticamente
                      }
                      onClick={() => void handleGenerateSuggestions()}
                    >
                      {actionBusy === 'generate' || panel?.gerando_sugestoes || panel?.gerar_automaticamente
                        ? 'Gerando sugestões (aguarde)…'
                        : '✨ Gerar sugestões de rolê'}
                    </button>
                  )}

                  <button type="button" className="btn-secondary" onClick={onInvite}>
                    Convidar amigos
                  </button>
                </div>

                {actionBusy === 'generate' && (
                  <div
                    className="multiagent-progress"
                    role="status"
                    aria-live="polite"
                    aria-busy="true"
                  >
                    <div className="multiagent-progress-layout">
                      <div className="multiagent-mascote-box">
                        <BrasiliaMascote
                          mood={agentStepIdx === 0 ? 'searching' : 'searching-circle'}
                          variant="card"
                          size="sm"
                          badge={MULTIAGENT_STEPS[agentStepIdx]?.title ?? 'Orquestrando'}
                          caption={MULTIAGENT_STEPS[agentStepIdx]?.detail}
                        />
                      </div>
                      <div className="multiagent-progress-body">
                        <div className="multiagent-progress-head">
                          <span className="multiagent-spinner" aria-hidden="true" />
                          <strong>Orquestrando sugestões com o grafo multiagente…</strong>
                        </div>
                        <ol className="multiagent-steps">
                          {MULTIAGENT_STEPS.map((step, idx) => {
                            const stateClass =
                              idx < agentStepIdx
                                ? 'is-done'
                                : idx === agentStepIdx
                                  ? 'is-active'
                                  : '';
                            return (
                              <li key={step.title} className={`multiagent-step ${stateClass}`}>
                                <span className="multiagent-step-dot" aria-hidden="true">
                                  {idx < agentStepIdx ? '✓' : idx + 1}
                                </span>
                                <div>
                                  <strong>{step.title}</strong>
                                  <span>{step.detail}</span>
                                </div>
                              </li>
                            );
                          })}
                        </ol>
                      </div>
                    </div>
                  </div>
                )}
              </section>
            ) : (
              <>
                <div className="section-head">
                  <div className="section-head-left">
                    <h2>{realSuggestions.length} opções selecionadas</h2>
                    <span className="info-tag ok">
                      {panel?.janela_escolhida
                        ? `${panel.janela_escolhida.horario} · ${panel.janela_escolhida.quantos_podem}`
                        : 'Melhor combinação do grupo'}
                    </span>
                  </div>
                  <div className="sort-pills-bar" role="group" aria-label="Ordenar opções">
                    {(
                      [
                        ['ia', '✨ IA'],
                        ['preco', '💸 Menor preço'],
                        ['tempo', '⚡ Mais perto'],
                        ['votos', '🔥 Mais votado'],
                      ] as const
                    ).map(([mode, label]) => (
                      <button
                        key={mode}
                        type="button"
                        className={`sort-pill-btn ${sortMode === mode ? 'active' : ''}`}
                        aria-pressed={sortMode === mode}
                        onClick={() => setSortMode(mode)}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>

                {canVoteReal && (
                  <p className="vote-hint">
                    Tocar em “Votar na opção” salva seu voto na hora — você pode mudar a marcação até a votação encerrar.
                  </p>
                )}

                {needsConfirmToVote && (
                  <div className="inline-feedback warn vote-locked-note" role="status">
                    <span>
                      Para votar, confirme seus dados secretos primeiro (leva menos de 1 minuto).
                    </span>
                    <button
                      type="button"
                      className="btn-compact"
                      onClick={() => onNavigate('/meus-dados')}
                    >
                      Confirmar meus dados →
                    </button>
                  </div>
                )}

                <section
                  className={
                    realSuggestions.length === 4 ? 'roles-grid roles-grid--four' : 'roles-grid'
                  }
                  aria-label="Cartões de votação"
                >
                  {[...realSuggestions]
                    .sort((a, b) => {
                      if (sortMode === 'preco') {
                        return (
                          parsePriceNumber(a.faixa_gasto_rs?.min ?? '') -
                          parsePriceNumber(b.faixa_gasto_rs?.min ?? '')
                        );
                      }
                      if (sortMode === 'tempo') {
                        return (a.tempo_medio_chegada_min ?? 999) - (b.tempo_medio_chegada_min ?? 999);
                      }
                      if (sortMode === 'votos') {
                        return (panel?.placar[b.id] ?? 0) - (panel?.placar[a.id] ?? 0);
                      }
                      return 0;
                    })
                    .map((s, idx) => {
                    const featured = idx === 0;
                    const isSelected = selectedChoices.includes(s.id);
                    const isSavingThis = pendingVoteOptionId === s.id;
                    const votes = panel?.placar[s.id] ?? 0;
                    const totalVotes = Object.values(panel?.placar ?? {}).reduce(
                      (acc, n) => acc + n,
                      0,
                    );
                    const voteSharePct =
                      totalVotes > 0 ? Math.min(100, Math.round((votes / totalVotes) * 100)) : 0;
                    const myCost = myView?.meu_custo_e_tempo[s.id];
                    const meuInfoTexto =
                      myCost && myCost.minutos != null
                        ? `Seu trajeto: ~${myCost.minutos} min${myCost.modo ? ` (${myCost.modo})` : ''} · ${formatBrl(myCost.gasto_total_rs)}`
                        : s.tempo_medio_chegada_min != null
                          ? `Média: ~${s.tempo_medio_chegada_min} min`
                          : s.quantos_podem;
                    // Só com fonte verificável (issue #221); sem fonte, o cartão segue sem o botão.
                    const fonte = fonteVerificavel(s);

                    return (
                      <article
                        key={s.id}
                        className={`${featured ? 'card-featured' : 'card-place'} ${
                          isSelected ? 'is-voted' : ''
                        }`}
                      >
                        <div>
                          <div className="card-top-tags">
                            {featured && <span className="info-tag ok">Opção {s.id} · Top</span>}
                            <span className={`info-tag ${featured ? 'on-dark' : ''}`}>
                              {s.horario}
                            </span>
                            <span className={`info-tag ${featured ? 'on-dark' : ''}`}>
                              {formatPriceRange(s.faixa_gasto_rs)}
                            </span>
                          </div>

                          <div className="place-header">
                            <div className="place-icon-box" aria-hidden="true">
                              {iconForTipo(s.tipo)}
                            </div>
                            <div>
                              <h3 className="place-title">
                                {s.id}. {s.nome}
                              </h3>
                              <div className="place-address">
                                {s.regiao_administrativa || s.ra || 'DF'} · {s.endereco || 'Brasília'}
                              </div>
                            </div>
                          </div>

                          <p className="place-desc">
                            {s.tipo} · {s.quantos_podem}
                            {s.vibes.length > 0 ? ` · ${s.vibes.slice(0, 3).join(', ')}` : ''}
                          </p>
                        </div>

                        {featured ? (
                          <div className="rationale-dark">
                            <strong>Por que o agente recomendou</strong>
                            <span>{s.explicacao}</span>
                          </div>
                        ) : (
                          <div className="rationale-light">{s.explicacao}</div>
                        )}

                        {isOsmSource(s) && (
                          <div className={`osm-attribution ${featured ? 'on-dark' : ''}`}>
                            <span>Dados geográficos: </span>
                            <a
                              href="https://www.openstreetmap.org/copyright"
                              target="_blank"
                              rel="noopener noreferrer"
                            >
                              © OpenStreetMap contributors
                            </a>
                          </div>
                        )}

                        <div>
                          <div className="vote-count-line" style={{ marginBottom: '6px' }}>
                            <span>
                              Votos atuais: <strong>{votes}</strong>
                              {totalVotes > 0 ? ` (${voteSharePct}%)` : ''}
                            </span>
                            <span style={{ color: featured ? 'var(--aqua)' : 'var(--muted)' }}>
                              {meuInfoTexto}
                            </span>
                          </div>
                          <div
                            className={`vote-meter ${featured ? 'on-dark' : ''}`}
                            aria-hidden="true"
                          >
                            <span
                              className="vote-meter-fill"
                              style={{ width: `${voteSharePct}%` }}
                            />
                          </div>

                          <div className="card-actions">
                            {/* Durante o POST: aria-disabled (não disabled) para não
                                tirar o foco do teclado — a guarda síncrona
                                voteInFlightRef no toggle impede o duplo envio. O
                                rótulo só afirma "salvo" depois da resposta. */}
                            <button
                              type="button"
                              className={`btn-primary ${isSelected ? 'voted-state' : ''}`}
                              disabled={!canVoteReal}
                              aria-disabled={actionBusy === 'vote'}
                              aria-busy={isSavingThis}
                              aria-pressed={isSelected}
                              onClick={() => void toggleRealChoice(s.id)}
                            >
                              {isSavingThis
                                ? `Salvando opção ${s.id}…`
                                : isSelected
                                  ? `✓ Voto na opção ${s.id}`
                                  : `Votar na opção ${s.id}`}
                            </button>
                            {fonte && (
                              <button
                                type="button"
                                className={`btn-secondary ${featured ? 'on-dark' : ''}`}
                                onClick={() =>
                                  onOpenTikTok({
                                    title: s.nome,
                                    subtitle: `${s.regiao_administrativa || 'DF'} · ${s.endereco}`,
                                    handle: fonte.modalRotulo,
                                    description: s.explicacao,
                                    url: fonte.url,
                                    linkRotulo: fonte.linkRotulo,
                                  })
                                }
                              >
                                {fonte.botaoRotulo}
                              </button>
                            )}
                          </div>
                        </div>
                      </article>
                    );
                  })}
                </section>

                {isOrganizer && panel?.status === 'votacao' && (
                  <section className="organizer-zone" aria-labelledby="organizer-zone-title">
                    <div>
                      <h3 id="organizer-zone-title">Área de quem criou a sala</h3>
                      <p className="card-sub">
                        {panel.votaram} votaram. Ao encerrar, o lugar mais votado vira o rolê e
                        ninguém mais pode votar.
                      </p>
                    </div>
                    <button
                      type="button"
                      className="btn-danger-outline"
                      disabled={actionBusy === 'close' || actionBusy === 'vote'}
                      onClick={() => setCloseDialogOpen(true)}
                    >
                      Encerrar votação…
                    </button>
                  </section>
                )}

                {showParticipantSwitcher && (panel?.motor || safeHttpUrl(panel?.trace_url)) && (
                  <div className="engine-meta-bar" aria-label="Metadados da orquestração">
                    {panel?.motor && (
                      <span className="engine-meta-pill">
                        Motor: <strong>{formatMotorLabel(panel.motor)}</strong>
                      </span>
                    )}
                    {safeHttpUrl(panel?.trace_url) && (
                      <a
                        href={safeHttpUrl(panel?.trace_url) ?? undefined}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="engine-trace-link"
                      >
                        Trace Langfuse ↗
                      </a>
                    )}
                  </div>
                )}
              </>
            )}
          </>
        )}

        <ConfirmDialog
          open={closeDialogOpen}
          title="Encerrar a votação agora?"
          confirmLabel={actionBusy === 'close' ? 'Encerrando…' : 'Sim, encerrar votação'}
          cancelLabel="Continuar votando"
          tone="danger"
          busy={actionBusy === 'close'}
          onConfirm={() => {
            if (isDemo) {
              setCloseDialogOpen(false);
              onToast('Votação encerrada (DEMO)! Confira o vencedor.');
              onNavigate('/resultado');
              return;
            }
            void handleCloseVoting();
          }}
          onCancel={() => setCloseDialogOpen(false)}
        >
          <p>
            Até agora <strong>{isDemo ? (hasDemoVoted ? '4 de 4' : '3 de 4') : (panel?.votaram ?? '0')}</strong> votaram. Quem ainda não votou não
            poderá mais escolher, e o lugar mais votado vira o rolê da turma.
          </p>
          <p>Essa ação não pode ser desfeita.</p>
        </ConfirmDialog>

        <ConfirmDialog
          open={pendingRemoval !== null}
          title={pendingRemoval?.propria ? 'Sair desta sala?' : `Remover ${pendingRemoval?.nome ?? 'participante'}?`}
          confirmLabel={
            actionBusy === 'remove'
              ? 'Removendo…'
              : pendingRemoval?.propria
                ? 'Sim, sair da sala'
                : 'Sim, remover'
          }
          cancelLabel="Voltar"
          tone="danger"
          busy={actionBusy === 'remove'}
          onConfirm={() => void handleConfirmRemoval()}
          onCancel={() => setPendingRemoval(null)}
        >
          {pendingRemoval?.propria ? (
            <>
              <p>Seus dados e seu voto saem desta sala e você some do painel da turma.</p>
              <p>Se outras pessoas já estão votando, as sugestões e os votos serão descartados e a sala volta para a coleta.</p>
            </>
          ) : (
            <>
              <p>{pendingRemoval?.nome} sai do painel da turma e perde o acesso com o token atual.</p>
              {panel?.status === 'votacao' && (
                <p>Como a turma já está votando, as sugestões e os votos serão descartados e a sala volta para a coleta.</p>
              )}
            </>
          )}
          <p>Essa ação não pode ser desfeita.</p>
        </ConfirmDialog>

        <ConfirmDialog
          open={deleteRoomDialogOpen}
          title="Apagar esta sala?"
          confirmLabel={actionBusy === 'delete-room' ? 'Apagando…' : 'Sim, apagar a sala'}
          cancelLabel="Voltar"
          tone="danger"
          busy={actionBusy === 'delete-room'}
          onConfirm={() => void handleDeleteRoom()}
          onCancel={() => setDeleteRoomDialogOpen(false)}
        >
          <p>A sala inteira some para todo mundo: participantes, sugestões, votos e despesas lançadas.</p>
          <p>Essa ação não pode ser desfeita.</p>
        </ConfirmDialog>
      </main>

      <aside className="right-panel" aria-label="Turma e progresso">
        <BrasiliaMascote
          mood={votacaoMascote.mood}
          variant="card"
          size="sm"
          badge={votacaoMascote.badge}
          caption={votacaoMascote.caption}
        />

        <TurmaPanel
          title="Sua turma"
          members={isDemo ? demoMembers : realMembers}
          privacyNote="🔒 Seus valores, restrições e escolhas de voto não aparecem ligados ao seu nome. A turma vê só a etapa de cada pessoa (preencheu/votou), os contadores e o resultado agregado; o sistema cruza sem mostrar o valor de ninguém."
          stageSummary={stageSummary}
          onInvite={onInvite}
          memberAction={renderMemberAction}
          footer={
            !isDemo && isOrganizer ? (
              <div className="turma-footer-actions">
                <button
                  type="button"
                  className="btn-danger-outline"
                  disabled={actionBusy === 'delete-room'}
                  onClick={() => setDeleteRoomDialogOpen(true)}
                >
                  Apagar sala…
                </button>
              </div>
            ) : undefined
          }
        />

        <BrasiliaProgress title={progressTitle} label={progressLabel} percentage={progressPct} />
      </aside>
    </div>
  );
}
