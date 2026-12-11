import { useEffect, useRef, useState } from 'react';
import {
  ApiError,
  confirmarDados,
  corrigirDados,
  entrarSala,
  getRoomCredentials,
  obterStatusVoz,
  saveRoomCredentials,
  transcreverVozHorarios,
} from '../api/salasApi';
import { BrasiliaMascote, type MascoteMood } from '../components/BrasiliaMascote';
import { BrasiliaProgress } from '../components/BrasiliaProgress';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { ParticipantSwitcher } from '../components/ParticipantSwitcher';
import { ScheduleGrid, parseVoiceHorariosToSlots, slotsToApiHorarios } from '../components/ScheduleGrid';
import { Stepper } from '../components/Stepper';
import { TurmaPanel } from '../components/TurmaPanel';
import { REGIOES_DATALIST_ID } from '../data/regioesDf';
import {
  TRANSPORT_MODES,
  type AppRoute,
  type FriendMember,
  type PainelSala,
  type PerfilDono,
  type SavedParticipantSession,
  type SecretFormState,
  type TransportMode,
  type VisaoParticipante,
} from '../types/role';

const TRANSPORTS = TRANSPORT_MODES;

function mapApiTransport(raw: string | undefined, fallback: TransportMode): TransportMode {
  if (!raw) return fallback;
  const norm = raw.toLowerCase();
  if (norm.includes('metr') || norm.includes('nibus') || norm.includes('onibus') || norm.includes('públ') || norm.includes('publ')) {
    return 'Ônibus / Metrô';
  }
  if (norm.includes('carro')) return 'Carro próprio';
  if (norm.includes('uber') || norm.includes('99') || norm.includes('app')) return 'Uber / 99';
  return fallback;
}

function janelasToSlots(janelas: PerfilDono['janelas']): string[] {
  const slotSet = new Set<string>();
  for (const j of janelas ?? []) {
    if (j.disponivel === false) continue;
    const start = new Date(j.inicio);
    const end = new Date(j.fim);
    if (!Number.isNaN(start.getTime()) && !Number.isNaN(end.getTime()) && end > start) {
      const dayIdx = (start.getDay() + 6) % 7;
      const sMins = start.getHours() * 60 + start.getMinutes();
      let eMins = end.getHours() * 60 + end.getMinutes();
      if (eMins === 0) eMins = 24 * 60;
      const sSlot = Math.max(12, Math.floor(sMins / 30));
      const eSlot = Math.min(47, Math.max(sSlot, Math.ceil(eMins / 30) - 1));
      for (let s = sSlot; s <= eSlot; s++) {
        slotSet.add(`${dayIdx}-${s}`);
      }
    } else if (j.texto) {
      for (const slot of parseVoiceHorariosToSlots(j.texto).slots) {
        slotSet.add(slot);
      }
    }
  }
  return Array.from(slotSet);
}

function perfilToSecretForm(perfil: PerfilDono, current: SecretFormState): SecretFormState {
  const vibeParts = [
    ...(perfil.tipos ?? []),
    ...(perfil.vibes ?? []),
    ...(perfil.restricoes ?? []),
  ].filter(Boolean);
  const slots = janelasToSlots(perfil.janelas);
  return {
    budget: perfil.teto ? String(perfil.teto) : current.budget,
    transport: mapApiTransport(perfil.transporte?.[0], current.transport),
    origin: perfil.ra || perfil.regiao || current.origin,
    vibe: vibeParts.length > 0 ? vibeParts.join(', ') : current.vibe,
    selectedSlots: slots.length > 0 ? slots : current.selectedSlots,
  };
}

interface MeusDadosPageProps {
  roomCode: string;
  isDemo: boolean;
  panel: PainelSala | null;
  myView: VisaoParticipante | null;
  savedParticipants: SavedParticipantSession[];
  showParticipantSwitcher?: boolean;
  roomLoading: boolean;
  roomError: { status: number; message: string } | null;
  defaultParticipantName: string;
  formState: SecretFormState;
  onChangeForm: (next: SecretFormState) => void;
  onSwitchParticipant: (participantId: string) => void;
  onNewParticipant: () => void;
  onRefreshRoom: () => Promise<PainelSala | null>;
  onOpenDemo: () => void;
  onInvite: () => void;
  onNavigate: (route: AppRoute) => void;
  onToast: (message: string) => void;
}

const AVATAR_CLASSES = ['av-1', 'av-2', 'av-3', 'av-4'] as const;

function buildInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return '??';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export function MeusDadosPage({
  roomCode,
  isDemo,
  panel,
  myView,
  savedParticipants,
  showParticipantSwitcher = false,
  roomLoading,
  roomError,
  defaultParticipantName,
  formState,
  onChangeForm,
  onSwitchParticipant,
  onNewParticipant,
  onRefreshRoom,
  onOpenDemo,
  onInvite,
  onNavigate,
  onToast,
}: MeusDadosPageProps) {
  const [participantName, setParticipantName] = useState(defaultParticipantName);
  const [isAdult, setIsAdult] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [interpretedPerfil, setInterpretedPerfil] = useState<PerfilDono | null>(null);
  const [savedDemo, setSavedDemo] = useState(false);
  const [budgetFocused, setBudgetFocused] = useState(false);
  const [simMoodOverride, setSimMoodOverride] = useState<MascoteMood | null>(null);

  // Voice transcription (ADR 0017: apenas campo de horários)
  const [voiceAvailable, setVoiceAvailable] = useState(false);
  const [voiceMaxSec, setVoiceMaxSec] = useState(25);
  const [voiceConsent, setVoiceConsent] = useState(false);
  const [voiceRecording, setVoiceRecording] = useState(false);
  const [voiceBusy, setVoiceBusy] = useState(false);
  const [voiceText, setVoiceText] = useState('');
  const [voiceConsentOpen, setVoiceConsentOpen] = useState(false);
  const [lastSentKey, setLastSentKey] = useState<string | null>(null);
  const summaryRef = useRef<HTMLDivElement | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const voiceTimerRef = useRef<number | null>(null);
  const hydratedKeyRef = useRef<string | null>(null);

  useEffect(() => {
    setParticipantName(defaultParticipantName);
  }, [defaultParticipantName, roomCode, myView?.participante_id]);

  useEffect(() => {
    setInterpretedPerfil(myView?.perfil ?? null);
    setFormError(null);
  }, [roomCode, myView?.participante_id, myView?.perfil]);

  useEffect(() => {
    if (isDemo) return;
    const key = myView?.participante_id ? `${roomCode}:${myView.participante_id}` : null;
    if (!key || !myView?.perfil) {
      hydratedKeyRef.current = null;
      return;
    }
    if (hydratedKeyRef.current === key) return;
    hydratedKeyRef.current = key;
    const hydrated = perfilToSecretForm(myView.perfil, formState);
    setLastSentKey(JSON.stringify(hydrated));
    onChangeForm(hydrated);
  }, [isDemo, roomCode, myView?.participante_id, myView?.perfil, formState, onChangeForm]);

  useEffect(() => {
    if (isDemo) {
      setVoiceAvailable(false);
      return;
    }
    let active = true;
    obterStatusVoz()
      .then((res) => {
        if (!active) return;
        setVoiceAvailable(Boolean(res.disponivel));
        if (res.max_s) setVoiceMaxSec(res.max_s);
      })
      .catch(() => {
        if (active) setVoiceAvailable(false);
      });
    return () => {
      active = false;
    };
  }, [isDemo]);

  useEffect(() => {
    return () => {
      if (voiceTimerRef.current !== null) window.clearTimeout(voiceTimerRef.current);
      if (recorderRef.current && recorderRef.current.state === 'recording') {
        recorderRef.current.stop();
      }
    };
  }, []);

  const stopRecording = () => {
    if (voiceTimerRef.current !== null) {
      window.clearTimeout(voiceTimerRef.current);
      voiceTimerRef.current = null;
    }
    if (recorderRef.current && recorderRef.current.state === 'recording') {
      recorderRef.current.stop();
    }
    setVoiceRecording(false);
  };

  const handleToggleVoice = async () => {
    if (voiceRecording) {
      stopRecording();
      return;
    }
    if (!voiceConsent) {
      setVoiceConsentOpen(true);
      return;
    }
    await startRecording();
  };

  const startRecording = async () => {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      onToast('Seu navegador não suporta gravação de áudio.');
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks: BlobPart[] = [];
      const recorder = new MediaRecorder(stream);
      recorderRef.current = recorder;

      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunks.push(ev.data);
      };

      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
        if (blob.size === 0) return;
        setVoiceBusy(true);
        try {
          const res = await transcreverVozHorarios(roomCode, blob);
          setVoiceText(res.texto);
          const { slots } = parseVoiceHorariosToSlots(res.texto);
          if (slots.length > 0) {
            onChangeForm({ ...formState, selectedSlots: slots });
            onToast(res.aviso || 'Horários marcados no calendário! Confira os quadrados.');
          } else {
            onToast(res.aviso || 'Horários transcritos! Confira abaixo antes de salvar.');
          }
        } catch (err) {
          onToast(err instanceof ApiError ? err.message : 'Falha ao transcrever áudio.');
        } finally {
          setVoiceBusy(false);
        }
      };

      recorder.start();
      setVoiceRecording(true);
      voiceTimerRef.current = window.setTimeout(stopRecording, voiceMaxSec * 1000);
    } catch {
      onToast('Não consegui acessar o microfone. Use a digitação ou o calendário.');
    }
  };

  const demoMembers: FriendMember[] = [
    {
      id: 'joao',
      initials: 'JS',
      avatarClass: 'av-1',
      name: 'João',
      statusLine: 'Confirmado na sala',
      tagText: 'Pronto',
      tagTone: 'ok',
    },
    {
      id: 'pedro',
      initials: 'PM',
      avatarClass: 'av-2',
      name: 'Pedro',
      statusLine: 'Confirmado na sala',
      tagText: 'Pronto',
      tagTone: 'ok',
    },
    {
      id: 'bia',
      initials: 'BL',
      avatarClass: 'av-3',
      name: 'Bia',
      statusLine: 'Confirmado na sala',
      tagText: 'Pronto',
      tagTone: 'ok',
    },
    {
      id: 'marina',
      initials: 'ME',
      avatarClass: 'av-4',
      name: 'Marina (Você)',
      statusLine: savedDemo ? 'Enviado em sigilo' : 'Editando agora',
      tagText: savedDemo ? 'Pronto' : 'Preenchendo',
      tagTone: savedDemo ? 'ok' : 'warn',
    },
  ];

  const realMembers: FriendMember[] = (panel?.participantes ?? []).map((p, idx) => {
    const isMe = myView?.participante_id === p.id;
    // Estágio coerente com a votação (#217): quem já votou aparece "Votou" para todos.
    const voted = p.votou ?? (isMe && (myView?.meus_votos.length ?? 0) > 0);
    return {
      id: p.id,
      initials: buildInitials(p.nome),
      avatarClass: AVATAR_CLASSES[idx % AVATAR_CLASSES.length],
      name: isMe ? `${p.nome} (Você)` : p.nome,
      statusLine: voted
        ? 'Voto registrado'
        : p.preencheu
          ? 'Dados confirmados em segredo'
          : 'Preenchendo formulário',
      tagText: voted ? 'Votou' : p.preencheu ? 'Pronto' : 'Preenchendo',
      tagTone: voted || p.preencheu ? 'ok' : 'warn',
    };
  });

  const members = isDemo ? demoMembers : realMembers;
  const totalCount = isDemo ? 4 : Math.max(1, members.length);
  const readyCount = isDemo
    ? savedDemo
      ? 4
      : 3
    : (panel?.participantes.filter((p) => p.preencheu).length ?? 0);
  const progressPct = isDemo
    ? savedDemo
      ? 100
      : 75
    : members.length > 0
      ? Math.round((readyCount / totalCount) * 100)
      : 0;
  const progressLabel = isDemo
    ? savedDemo
      ? '4 de 4 enviaram!'
      : '3 de 4 já enviaram'
    : members.length > 0
      ? `${readyCount} de ${members.length} confirmaram`
      : 'Aguardando participantes';

  const alreadyJoined = !isDemo && Boolean(myView?.participante_id);
  const pendencias = interpretedPerfil?.pendencias ?? {};
  const hasPendencias = Object.keys(pendencias).length > 0;

  const mascoteState: { mood: MascoteMood; badge?: string; caption: string } =
    simMoodOverride !== null
      ? {
          mood: simMoodOverride,
          caption: `Simulação rápida do estado "${simMoodOverride}" no painel da sala.`,
        }
      : voiceRecording || voiceBusy
      ? {
          mood: 'listening',
          badge: voiceRecording ? 'Ouvindo você' : 'Transcrevendo…',
          caption: voiceRecording
            ? 'Pode falar seus dias e horários — seu áudio não fica salvo.'
            : 'Convertendo sua fala para o calendário sem guardar gravação…',
        }
      : submitting || confirming
        ? {
            mood: 'searching',
            badge: confirming ? 'Salvando sigilo' : 'Interpretando…',
            caption: 'Lendo seus 4 campos secretos e cruzando com as RAs do DF…',
          }
        : formError || hasPendencias
          ? {
              mood: 'confused',
              badge: 'Ajuste rápido',
              caption: 'Deu uma engasgadinha — confira o campo destacado para continuar.',
            }
          : budgetFocused
            ? {
                mood: 'secret',
                badge: 'Olhos fechadinhos',
                caption: 'Ninguém da sala vê seu orçamento — fica trancado só no agente.',
              }
            : savedDemo || myView?.confirmado
              ? {
                  mood: 'celebrate',
                  badge: 'Confirmado!',
                  caption: 'Seus dados secretos foram salvos. Bora pra votação!',
                }
              : interpretedPerfil && !hasPendencias
                ? {
                    mood: 'secret',
                    badge: 'Resumo secreto',
                    caption: 'Confira o resumo entendido e clique em Confirmar em segredo.',
                  }
                : {
                    mood: 'idle',
                    badge: 'Pronta pro rolê',
                    caption: 'Preencha os 4 campos secretos — só você e o agente veem.',
                  };
  const currentFormKey = JSON.stringify(formState);
  const formDirty = lastSentKey === null || lastSentKey !== currentFormKey;
  const readyToConfirm = Boolean(interpretedPerfil) && !hasPendencias && !formDirty;

  useEffect(() => {
    if (!readyToConfirm || myView?.confirmado) return;
    const el = summaryRef.current;
    if (!el) return;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    el.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'center' });
    el.focus({ preventScroll: true });
  }, [readyToConfirm, interpretedPerfil, myView?.confirmado]);

  const handleSave = async () => {
    setFormError(null);

    if (!formState.budget.trim()) {
      setFormError('Informe quanto pode gastar no campo 1.');
      document.getElementById('budgetInput')?.focus();
      return;
    }
    if (!formState.origin.trim()) {
      setFormError('Informe de onde você vai sair no DF no campo 2.');
      document.getElementById('originInput')?.focus();
      return;
    }

    const horariosTexto =
      formState.selectedSlots.length > 0
        ? slotsToApiHorarios(formState.selectedSlots)
        : voiceText.trim();
    if (!horariosTexto) {
      setFormError('Marque ao menos um horário no calendário (ou fale por áudio).');
      return;
    }

    if (isDemo) {
      setInterpretedPerfil({
        ra: formState.origin.trim(),
        regiao: formState.origin.trim(),
        teto: formState.budget.trim(),
        transporte: [formState.transport],
        tipos: [],
        vibes: formState.vibe ? [formState.vibe.trim()] : [],
        restricoes: [],
        janelas: [],
        pet: false,
        completo: true,
        pendencias: {},
        resumo: `Teto: ${formState.budget.trim()} · Saída: ${formState.origin.trim()} (${formState.transport}) · Horários: ${horariosTexto}`,
      });
      setLastSentKey(JSON.stringify(formState));
      onToast('Resumo pronto! Confira abaixo e confirme em segredo.');
      return;
    }

    const cleanName = participantName.trim();
    if (!alreadyJoined) {
      if (!cleanName) {
        setFormError('Digite seu nome ou apelido para entrar na sala.');
        document.getElementById('participantNameInput')?.focus();
        return;
      }
      if (!isAdult) {
        setFormError('O Orquestrador de Rolês é exclusivo para maiores de 18 anos.');
        return;
      }
    }

    const payload = {
      origem: formState.origin.trim(),
      horarios: horariosTexto,
      teto: formState.budget.trim(),
      preferencias: [formState.vibe.trim(), `Transporte: ${formState.transport}`]
        .filter(Boolean)
        .join(' · '),
    };

    setSubmitting(true);
    try {
      const creds = getRoomCredentials(roomCode);
      let perfilRecebido: PerfilDono;
      if (alreadyJoined && creds.participante_id && creds.token) {
        const res = await corrigirDados(roomCode, creds.participante_id, creds.token, payload);
        perfilRecebido = res.perfil;
      } else {
        const res = await entrarSala(roomCode, {
          nome: cleanName,
          maior_de_idade: true,
          ...payload,
        });
        saveRoomCredentials(roomCode, {
          participante_id: res.participante_id,
          token: res.token,
          nome_sugerido: cleanName,
        });
        perfilRecebido = res.perfil;
      }

      setInterpretedPerfil(perfilRecebido);
      setLastSentKey(JSON.stringify(formState));
      await onRefreshRoom();

      if (Object.keys(perfilRecebido.pendencias || {}).length > 0) {
        onToast('Falta só esclarecer os pontos destacados em vermelho.');
      } else {
        onToast('Confira o resumo e confirme em segredo para liberar seu voto.');
      }
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : 'Não foi possível enviar seus dados agora. Tente novamente.';
      setFormError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirm = async () => {
    if (isDemo) {
      setSavedDemo(true);
      onToast('Dados confirmados em segredo! Indo para a votação...');
      onNavigate('/votacao');
      return;
    }
    const creds = getRoomCredentials(roomCode);
    if (!creds.participante_id || !creds.token) return;

    setConfirming(true);
    setFormError(null);
    try {
      await confirmarDados(roomCode, creds.participante_id, creds.token);
      await onRefreshRoom();
      onToast('Dados confirmados em segredo! Indo para a votação...');
      onNavigate('/votacao');
    } catch (err) {
      const apiErr = err instanceof ApiError ? err : null;
      const pend =
        apiErr?.detail &&
        typeof apiErr.detail === 'object' &&
        !Array.isArray(apiErr.detail) &&
        apiErr.detail.pendencias
          ? (apiErr.detail.pendencias as Record<string, string>)
          : null;
      if (pend) {
        setInterpretedPerfil((prev) => (prev ? { ...prev, pendencias: pend } : prev));
      } else {
        setFormError(apiErr?.message ?? 'Erro ao confirmar dados.');
      }
    } finally {
      setConfirming(false);
    }
  };

  if (!isDemo && roomError) {
    return (
      <div className="workspace">
        <main id="conteudo-principal" className="main-col">
          <header className="stage-header">
            <div className="stage-header-title">
              <h1>Sala {roomCode}</h1>
            </div>
            <Stepper activeStep={2} inline roomStatus={panel?.status} isDemo={isDemo} onNavigate={onNavigate} />
          </header>
          <section className="panel-card status-state-card">
            <BrasiliaMascote
              mood="confused"
              variant="inline"
              size="sm"
              badge={roomError.status === 404 ? 'Sala não encontrada' : 'Ops!'}
              caption={roomError.message}
            />
            <h2>{roomError.status === 404 ? 'Sala não encontrada' : 'Erro ao carregar sala'}</h2>
            <p className="card-sub">{roomError.message}</p>
            <div className="btn-row">
              <button type="button" className="btn-primary" onClick={() => void onRefreshRoom()}>
                Tentar de novo
              </button>
              <button type="button" className="btn-secondary" onClick={onOpenDemo}>
                Abrir sala DEMO
              </button>
              <button type="button" className="btn-secondary" onClick={() => onNavigate('/')}>
                Voltar para Início
              </button>
            </div>
          </section>
        </main>
      </div>
    );
  }

  return (
    <div className="workspace">
      <main id="conteudo-principal" className="main-col">
        <header className="stage-header">
          <div className="stage-header-title">
            <h1>Seus dados secretos</h1>
            <span className="info-tag ok" title="Só você e o agente veem">
              🔒<span className="lock-text"> Só você e o agente veem</span>
            </span>
            {!isDemo && panel && <span className="info-tag">Sala {panel.codigo}</span>}
          </div>
          <Stepper activeStep={2} inline roomStatus={panel?.status} isDemo={isDemo} onNavigate={onNavigate} />
        </header>

        {!isDemo && showParticipantSwitcher && (
          <ParticipantSwitcher
            savedParticipants={savedParticipants}
            activeParticipantId={myView?.participante_id}
            activeParticipantName={myView?.nome}
            onSwitch={onSwitchParticipant}
            onAddNew={onNewParticipant}
          />
        )}

        {(isDemo || showParticipantSwitcher) && (
          <div className="demo-mascote-toolbar" aria-label="Atalhos rápidos de teste das animações">
            <strong>Testar mascote aqui:</strong>
            <button
              type="button"
              className="btn-compact"
              onClick={() => setSimMoodOverride(simMoodOverride === 'secret' ? null : 'secret')}
            >
              🔒 Sigilo
            </button>
            <button
              type="button"
              className="btn-compact"
              onClick={() =>
                setSimMoodOverride(simMoodOverride === 'listening' ? null : 'listening')
              }
            >
              🎙️ Voz
            </button>
            <button
              type="button"
              className="btn-compact"
              onClick={() =>
                setSimMoodOverride(simMoodOverride === 'searching' ? null : 'searching')
              }
            >
              🗺️ Buscando
            </button>
            <button
              type="button"
              className="btn-compact"
              onClick={() =>
                setSimMoodOverride(simMoodOverride === 'confused' ? null : 'confused')
              }
            >
              ❓ Pendência
            </button>
            <button
              type="button"
              className="btn-compact"
              onClick={() =>
                setSimMoodOverride(simMoodOverride === 'celebrate' ? null : 'celebrate')
              }
            >
              🎉 Sucesso
            </button>
            {simMoodOverride !== null && (
              <button
                type="button"
                className="btn-compact"
                onClick={() => setSimMoodOverride(null)}
              >
                Voltar ao automático
              </button>
            )}
          </div>
        )}

        {!isDemo && panel?.status === 'orquestrado' ? (
          <section className="panel-card status-state-card">
            <h2>Este rolê já foi orquestrado!</h2>
            <p className="card-sub">
              A votação da sala {panel.codigo} já foi encerrada. Confira o destino escolhido com a
              turma.
            </p>
            <div className="btn-row">
              <button type="button" className="btn-primary" onClick={() => onNavigate('/resultado')}>
                Ver resultado final →
              </button>
              <button type="button" className="btn-secondary" onClick={() => onNavigate('/')}>
                Voltar para Início
              </button>
            </div>
          </section>
        ) : (
          <section className="panel-card form-card">
            {roomLoading && !panel && !isDemo && (
              <div className="inline-feedback info">Carregando informações da sala {roomCode}…</div>
            )}

            {formError && (
              <div className="inline-feedback err" role="alert">
                {formError}
              </div>
            )}

            {interpretedPerfil && !hasPendencias && (
              <div
                ref={summaryRef}
                tabIndex={-1}
                className={`summary-confirm-card ${formDirty ? 'is-stale' : ''} ${
                  myView?.confirmado && !formDirty ? 'is-confirmed' : ''
                }`}
                role="region"
                aria-label="Resumo do que o agente entendeu"
              >
                <div className="summary-confirm-text">
                  <strong>
                    {myView?.confirmado && !formDirty
                      ? '✓ Dados confirmados em segredo'
                      : 'Foi isso que entendemos. Está certo?'}
                  </strong>
                  <p>{interpretedPerfil.resumo}</p>
                  {formDirty && (
                    <span className="summary-stale-note">
                      Você alterou algo depois do resumo. Envie de novo para atualizar.
                    </span>
                  )}
                </div>
                {!formDirty && (
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={confirming}
                    onClick={() => void handleConfirm()}
                  >
                    {confirming
                      ? 'Confirmando…'
                      : myView?.confirmado
                        ? 'Ir para a votação →'
                        : 'Sim, confirmar em segredo ✓'}
                  </button>
                )}
              </div>
            )}

            <div className="fields-layout">
              <div className="left-fields">
                {!isDemo && !alreadyJoined && (
                  <div className="inline-id-row">
                    <div className="field" style={{ flex: 1 }}>
                      <label htmlFor="participantNameInput">Seu nome na sala</label>
                      <input
                        id="participantNameInput"
                        type="text"
                        autoComplete="name"
                        className="text-input compact-input"
                        placeholder="Ex: Marina"
                        maxLength={40}
                        value={participantName}
                        onChange={(e) => setParticipantName(e.target.value)}
                      />
                    </div>
                    <label className="checkbox-row" style={{ paddingTop: '18px' }}>
                      <input
                        type="checkbox"
                        checked={isAdult}
                        onChange={(e) => setIsAdult(e.target.checked)}
                      />
                      +18 anos
                    </label>
                  </div>
                )}

                <div className="field">
                  <label htmlFor="budgetInput">
                    1. Quanto posso gastar <span className="hint">(texto livre, só você vê)</span>
                  </label>
                  <input
                    id="budgetInput"
                    type="text"
                    className="text-input"
                    placeholder="Ex: Até R$ 70 por pessoa"
                    value={formState.budget}
                    onFocus={() => setBudgetFocused(true)}
                    onBlur={() => setBudgetFocused(false)}
                    onChange={(e) => onChangeForm({ ...formState, budget: e.target.value })}
                  />
                  {pendencias.teto && (
                    <div className="inline-feedback err" role="alert">
                      ❓ {pendencias.teto}
                    </div>
                  )}
                </div>

                <div className="field">
                  <label htmlFor="originInput">2. De onde saio e como chego</label>
                  <div className="chip-toggles" role="group" aria-label="Meio de transporte" style={{ marginBottom: '4px' }}>
                    {TRANSPORTS.map((mode) => (
                      <button
                        key={mode}
                        type="button"
                        aria-pressed={formState.transport === mode}
                        className={`chip-toggle ${formState.transport === mode ? 'selected' : ''}`}
                        onClick={() => onChangeForm({ ...formState, transport: mode })}
                      >
                        {mode}
                      </button>
                    ))}
                  </div>
                  <input
                    id="originInput"
                    type="text"
                    className="text-input"
                    list={REGIOES_DATALIST_ID}
                    autoComplete="off"
                    placeholder="Comece a digitar: Asa Norte, Taguatinga, Guará…"
                    value={formState.origin}
                    onChange={(e) => onChangeForm({ ...formState, origin: e.target.value })}
                  />
                  {pendencias.origem && (
                    <div className="inline-feedback err" role="alert">
                      ❓ {pendencias.origem}
                    </div>
                  )}
                </div>

                <div className="field grow">
                  <label htmlFor="vibeInput">
                    3. O que tô afim / restrições <span className="hint">(clima, comida, som)</span>
                  </label>
                  <textarea
                    id="vibeInput"
                    className="text-area"
                    placeholder="Ex: Barzinho calmo, opção vegetariana, música ao vivo..."
                    value={formState.vibe}
                    onChange={(e) => onChangeForm({ ...formState, vibe: e.target.value })}
                  />
                </div>
              </div>

              <ScheduleGrid
                selectedSlots={formState.selectedSlots}
                onChangeSlots={(slots) => onChangeForm({ ...formState, selectedSlots: slots })}
                onCleared={() => onToast('Horários limpos.')}
                voiceAvailable={!isDemo && voiceAvailable}
                voiceRecording={voiceRecording}
                voiceBusy={voiceBusy}
                onToggleVoice={() => void handleToggleVoice()}
                voiceText={voiceText}
                onChangeVoiceText={setVoiceText}
                pendingQuestion={pendencias.horarios}
              />
            </div>

            <div className="form-footer">
              <div className="form-footer-privacy">
                {(readyToConfirm && !myView?.confirmado) || alreadyJoined ? (
                  <span className="form-footer-hint">
                    {readyToConfirm && !myView?.confirmado
                      ? 'Tudo certo? Falta só confirmar em segredo.'
                      : 'Alterou algo? Envie de novo e confirme antes da votação.'}
                  </span>
                ) : null}
                <p className="privacy-note privacy-summary">
                  🔒 Só você vê seus valores e restrições — orçamento, origem, horários e o que
                  procura não aparecem por pessoa para a turma. A turma vê só nome e etapa
                  (preencheu/votou) e os totais; o sistema cruza sem mostrar o valor de ninguém.
                </p>
              </div>
              <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                <button type="button" className="btn-secondary" onClick={() => onNavigate('/')}>
                  ← Voltar
                </button>
                {readyToConfirm ? (
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={confirming}
                    onClick={() => void handleConfirm()}
                  >
                    {confirming
                      ? 'Confirmando…'
                      : myView?.confirmado
                        ? 'Ir para a votação →'
                        : 'Confirmar em segredo ✓'}
                  </button>
                ) : (
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={submitting}
                    onClick={() => void handleSave()}
                  >
                    {submitting
                      ? 'Entendendo seus dados…'
                      : isDemo
                        ? 'Salvar e ir pra votação →'
                        : alreadyJoined
                          ? 'Enviar alterações →'
                          : 'Enviar e ver resumo →'}
                  </button>
                )}
              </div>
            </div>
          </section>
        )}
      </main>

      <aside className="right-panel" aria-label="Turma e preenchimento">
        <BrasiliaMascote
          mood={mascoteState.mood}
          variant="card"
          size="sm"
          badge={mascoteState.badge}
          caption={mascoteState.caption}
        />

        <TurmaPanel title="Sua turma" members={members} onInvite={onInvite} />

        <BrasiliaProgress
          title="Preenchimento da turma"
          label={progressLabel}
          percentage={progressPct}
          stickToBottom
        />
      </aside>

      <ConfirmDialog
        open={voiceConsentOpen}
        title="Usar o microfone?"
        confirmLabel="Permitir e gravar"
        cancelLabel="Agora não"
        onConfirm={() => {
          setVoiceConsentOpen(false);
          setVoiceConsent(true);
          void startRecording();
        }}
        onCancel={() => setVoiceConsentOpen(false)}
      >
        <p>
          Seu áudio é usado só para transformar sua fala em horários e <strong>não fica salvo</strong>.
          Fale algo como “sexta depois das 19h ou sábado à tarde” (até {voiceMaxSec} segundos).
        </p>
      </ConfirmDialog>
    </div>
  );
}
