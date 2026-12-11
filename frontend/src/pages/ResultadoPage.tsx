import { useEffect, useState } from 'react';
import {
  buildWhatsappUrl,
  formatPriceRange,
  safeHttpUrl,
} from '../api/salasApi';
import { fonteVerificavel } from '../utils/fonteVerificavel';
import { BrasiliaMascote, type MascoteMood } from '../components/BrasiliaMascote';
import { BrasiliaProgress } from '../components/BrasiliaProgress';
import { ConfettiBurst } from '../components/ConfettiBurst';
import { ParticipantSwitcher } from '../components/ParticipantSwitcher';
import { PosRoleFeedbackCard } from '../components/PosRoleFeedbackCard';
import { PosRoleSection } from '../components/PosRoleSection';
import { Stepper } from '../components/Stepper';
import { TurmaPanel } from '../components/TurmaPanel';
import type {
  AppRoute,
  FriendMember,
  PainelSala,
  SavedParticipantSession,
  SugestaoPublica,
  VisaoParticipante,
} from '../types/role';

const DEMO_SUMMARY_TEXT =
  'Rolê fechado no Qual o Plano?!\n📍 Beirute Bar (CLS 109 Bloco A · Asa Sul)\n🗓️ Sexta-feira às 20h00\n💸 Média ~R$ 65/pessoa · Próx. Metrô 108 Sul';

const CONFIRMED_MEMBERS: FriendMember[] = [
  {
    id: 'joao',
    initials: 'JS',
    avatarClass: 'av-1',
    name: 'João',
    statusLine: 'Votou no Beirute · Asa Norte',
    tagText: 'Confirmado',
    tagTone: 'ok',
  },
  {
    id: 'pedro',
    initials: 'PM',
    avatarClass: 'av-2',
    name: 'Pedro',
    statusLine: 'Votou no Godofredo · Sudoeste',
    tagText: 'Confirmado',
    tagTone: 'ok',
  },
  {
    id: 'bia',
    initials: 'BL',
    avatarClass: 'av-3',
    name: 'Bia',
    statusLine: 'Votou no Beirute · Águas Claras',
    tagText: 'Confirmado',
    tagTone: 'ok',
  },
  {
    id: 'marina',
    initials: 'ME',
    avatarClass: 'av-4',
    name: 'Marina (Você)',
    statusLine: 'Votou no Beirute · Asa Norte',
    tagText: 'Confirmado',
    tagTone: 'ok',
  },
];

const AVATAR_CLASSES = ['av-1', 'av-2', 'av-3', 'av-4'] as const;

function buildInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return '??';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

function toIcsTimestamp(iso: string | undefined, fallback: string): string {
  if (!iso) return fallback;
  const cleaned = iso.replace(/[-:]/g, '').split('.')[0];
  return cleaned.length >= 15 ? cleaned.slice(0, 15) : fallback;
}

interface ResultadoPageProps {
  roomCode: string;
  isDemo: boolean;
  panel: PainelSala | null;
  myView: VisaoParticipante | null;
  participantToken?: string;
  organizerToken?: string;
  savedParticipants?: SavedParticipantSession[];
  showParticipantSwitcher?: boolean;
  roomLoading: boolean;
  roomError: { status: number; message: string } | null;
  onSwitchParticipant?: (participantId: string) => void;
  onNewParticipant?: () => void;
  onRefreshRoom: () => Promise<PainelSala | null>;
  onOpenDemo: () => void;
  onNavigate: (route: AppRoute) => void;
  onToast: (message: string) => void;
}

export function ResultadoPage({
  roomCode,
  isDemo,
  panel,
  myView,
  participantToken,
  organizerToken,
  savedParticipants = [],
  showParticipantSwitcher = false,
  roomLoading,
  roomError,
  onSwitchParticipant,
  onNewParticipant,
  onRefreshRoom,
  onOpenDemo,
  onNavigate,
  onToast,
}: ResultadoPageProps) {
  const storageKey = `qual_o_plano_role_finalizado_${roomCode}`;
  const [roleFinalizado, setRoleFinalizado] = useState<boolean>(() => {
    if (isDemo) return false;
    try {
      return window.localStorage.getItem(storageKey) === '1';
    } catch {
      return false;
    }
  });
  const [activeTab, setActiveTab] = useState<'resultado' | 'pos-role'>('resultado');
  const [splitDecision, setSplitDecision] = useState<'sim' | 'nao' | null>(null);
  const [posRoleHint, setPosRoleHint] = useState<{
    mood: MascoteMood;
    badge?: string;
    caption?: string;
  } | null>(null);
  const [feedbackHint, setFeedbackHint] = useState<{
    mood: MascoteMood;
    badge?: string;
    caption?: string;
  } | null>(null);
  const activePosRoleHint = feedbackHint ?? posRoleHint;

  useEffect(() => {
    if (isDemo) {
      setRoleFinalizado(false);
    } else {
      try {
        setRoleFinalizado(window.localStorage.getItem(storageKey) === '1');
      } catch {
        setRoleFinalizado(false);
      }
    }
    setActiveTab('resultado');
    setSplitDecision(null);
  }, [isDemo, storageKey]);

  const handleFinalizarRole = () => {
    if (!roleFinalizado) {
      setRoleFinalizado(true);
      if (!isDemo) {
        try {
          window.localStorage.setItem(storageKey, '1');
        } catch {
          // ignore storage quota errors
        }
      }
      onToast('Rolê marcado como finalizado! Escolha se precisa dividir a conta.');
    }
    setActiveTab('pos-role');
  };

  const resultado = !isDemo ? panel?.resultado : null;
  const winner: SugestaoPublica | null =
    !isDemo && resultado && panel
      ? (panel.sugestoes.find((s) => s.id === resultado.sugestao_id) ?? panel.sugestoes[0] ?? null)
      : null;
  const runnerUps: SugestaoPublica[] =
    !isDemo && panel && winner
      ? panel.sugestoes.filter((s) => s.id !== winner.id).slice(0, 2)
      : [];

  const summaryText = isDemo
    ? DEMO_SUMMARY_TEXT
    : resultado?.resumo_whatsapp ||
      (winner
        ? `Rolê fechado: ${winner.nome} (${winner.regiao_administrativa}) — ${winner.horario}`
        : '');

  const copySummary = () => {
    if (navigator.clipboard?.writeText && summaryText) {
      navigator.clipboard.writeText(summaryText).catch(() => {});
    }
    onToast('Resumo copiado para a área de transferência!');
  };

  const shareWhatsApp = () => {
    copySummary();
    if (!isDemo && summaryText) {
      window.open(buildWhatsappUrl(summaryText), '_blank', 'noopener,noreferrer');
    } else {
      onToast('Texto pronto! Compartilhe no grupo do WhatsApp.');
    }
  };

  const downloadIcs = () => {
    const title = isDemo ? 'Sexta da Galera - Beirute Bar' : `${panel?.nome_role ?? 'Rolê'} - ${winner?.nome ?? 'Destino'}`;
    const location = isDemo
      ? 'CLS 109 Bloco A, Asa Sul, Brasília - DF'
      : winner?.endereco || winner?.regiao_administrativa || 'Brasília - DF';
    const dtStart = isDemo ? '20261204T200000' : toIcsTimestamp(winner?.inicio, '20261204T200000');
    const dtEnd = isDemo ? '20261204T233000' : toIcsTimestamp(winner?.fim, '20261204T233000');

    const ics = [
      'BEGIN:VCALENDAR',
      'VERSION:2.0',
      'PRODID:-//Qual o Plano//DF//PT-BR',
      'BEGIN:VEVENT',
      `SUMMARY:${title}`,
      `LOCATION:${location}`,
      'DESCRIPTION:Rolê fechado via Qual o Plano?',
      `DTSTART:${dtStart}`,
      `DTEND:${dtEnd}`,
      'END:VEVENT',
      'END:VCALENDAR',
    ].join('\r\n');

    const blob = new Blob([ics], { type: 'text/calendar;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = isDemo ? 'role-beirute-109-sul.ics' : `role-${(panel?.codigo ?? roomCode).toLowerCase()}.ics`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    onToast('Evento .ics baixado!');
  };

  if (!isDemo && roomError) {
    return (
      <div className="workspace">
        <main id="conteudo-principal" className="main-col">
          <header className="stage-header">
            <div className="stage-header-title">
              <h1>Sala {roomCode}</h1>
            </div>
            <Stepper activeStep={4} inline roomStatus={panel?.status} isDemo={isDemo} onNavigate={onNavigate} />
          </header>
          <section className="panel-card status-state-card">
            <BrasiliaMascote
              mood="confused"
              variant="inline"
              size="sm"
              badge={roomError.status === 404 ? 'Sala não encontrada' : 'Ops!'}
              caption={roomError.message}
            />
            <h2>{roomError.status === 404 ? 'Sala não encontrada' : 'Erro ao carregar resultado'}</h2>
            <p className="card-sub">{roomError.message}</p>
            <div className="btn-row">
              <button type="button" className="btn-primary" onClick={() => void onRefreshRoom()}>
                Tentar de novo
              </button>
              <button type="button" className="btn-secondary" onClick={onOpenDemo}>
                Abrir sala DEMO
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

  if (!isDemo && (!panel || panel.status !== 'orquestrado' || !winner)) {
    return (
      <div className="workspace">
        <main id="conteudo-principal" className="main-col">
          <header className="stage-header">
            <div className="stage-header-title">
              <h1>Resultado do rolê</h1>
              <span className="info-tag">Sala {roomCode}</span>
            </div>
            <Stepper activeStep={4} inline roomStatus={panel?.status} isDemo={isDemo} onNavigate={onNavigate} />
          </header>
          <section className="panel-card status-state-card">
            <h2>{roomLoading ? 'Carregando resultado…' : 'A votação ainda não foi encerrada'}</h2>
            <p className="card-sub">
              {roomLoading
                ? 'Buscando dados atualizados da sala.'
                : 'Volte para a etapa de votação para escolher os locais ou encerrar a rodada.'}
            </p>
            <div className="btn-row">
              <button type="button" className="btn-primary" onClick={() => onNavigate('/votacao')}>
                Ir para votação →
              </button>
              <button type="button" className="btn-secondary" onClick={onOpenDemo}>
                Ver exemplo DEMO
              </button>
            </div>
          </section>
        </main>
      </div>
    );
  }

  const realMembers: FriendMember[] = (panel?.participantes ?? []).map((p, idx) => {
    const isMe = myView?.participante_id === p.id;
    return {
      id: p.id,
      initials: buildInitials(p.nome),
      avatarClass: AVATAR_CLASSES[idx % AVATAR_CLASSES.length],
      name: isMe ? `${p.nome} (Você)` : p.nome,
      statusLine: p.preencheu ? 'Participação confirmada' : 'Convidado',
      tagText: p.preencheu ? 'Confirmado' : 'Pendente',
      tagTone: p.preencheu ? 'ok' : 'warn',
    };
  });

  const agendaLink = !isDemo ? safeHttpUrl(resultado?.link_agenda) : null;
  // Link da fonte só com URL verificável, com rótulo da origem (issue #221).
  const fonteWinner = !isDemo && winner ? fonteVerificavel(winner) : null;
  const mapsQuery = isDemo
    ? 'Beirute Bar CLS 109 Bloco A Asa Sul Brasilia DF'
    : `${winner?.nome ?? ''} ${winner?.endereco ?? ''} ${winner?.regiao_administrativa ?? ''} Brasilia DF`.trim();
  const mapsUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(mapsQuery)}`;

  return (
    <div className="workspace">
      <ConfettiBurst />
      <main id="conteudo-principal" className="main-col">
        <header className="stage-header">
          <div className="stage-header-title">
            <h1>
              {activeTab === 'pos-role'
                ? 'Pós-Rolê'
                : isDemo
                  ? 'Rolê fechado!'
                  : resultado?.mensagem || '🎉 Rolê orquestrado com sucesso!'}
            </h1>
            <span className="info-tag">Sala {isDemo ? `#${roomCode}` : panel?.codigo}</span>
            <button
              type="button"
              className="btn-compact"
              onClick={() => onNavigate('/votacao')}
            >
              {isDemo ? 'Reabrir votação' : 'Ver votos da rodada'}
            </button>
          </div>
          <Stepper
            activeStep={activeTab === 'pos-role' ? 5 : 4}
            inline
            roomStatus={panel?.status}
            isDemo={isDemo}
            posRoleUnlocked={roleFinalizado}
            onSelectStep={(step) => setActiveTab(step === 5 ? 'pos-role' : 'resultado')}
            onNavigate={onNavigate}
          />
        </header>

        {!isDemo && showParticipantSwitcher && onSwitchParticipant && onNewParticipant && (
          <ParticipantSwitcher
            savedParticipants={savedParticipants}
            activeParticipantId={myView?.participante_id}
            activeParticipantName={myView?.nome}
            onSwitch={onSwitchParticipant}
            onAddNew={onNewParticipant}
          />
        )}

        {activeTab === 'resultado' ? (
          <div id="panel-resultado" className="resultado-tab-panel">
            <section className="winner-card" aria-label="Destino vencedor">
              <div className="winner-head">
                <div>
                  <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                    <span className="info-tag ok">
                      {isDemo
                        ? 'Vencedor · 3 de 4 votos'
                        : `Opção ${winner?.id} · ${resultado?.votos ?? 0} voto(s)${
                            resultado?.desempate_por_justica ? ' · desempate pelo trajeto mais justo' : ''
                          }`}
                    </span>
                    <span className="info-tag on-dark">
                      {isDemo ? 'Sexta · 20h00' : winner?.horario}
                    </span>
                    <span className="info-tag on-dark">
                      {isDemo ? 'Asa Sul' : winner?.regiao_administrativa || winner?.ra || 'DF'}
                    </span>
                    {roleFinalizado && <span className="info-tag ok">Rolê finalizado ✓</span>}
                  </div>
                  <div className="winner-title-row">
                    <BrasiliaMascote
                      mood="celebrate"
                      variant="medallion"
                      size="md"
                      badge="Rolê fechado!"
                      caption="Destino vencedor escolhido pela turma!"
                    />
                    <div>
                      <h2>{isDemo ? 'Beirute Bar · Sexta, 20h00' : `${winner?.nome} · ${winner?.horario}`}</h2>
                      <div className="winner-sub">
                        {isDemo
                          ? 'CLS 109 Bloco A · Asa Sul (próximo à Estação 108 Sul do Metrô)'
                          : `${winner?.endereco || 'Endereço em Brasília'} · ${
                              winner?.regiao_administrativa || winner?.ra || 'DF'
                            }`}
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              <div className="winner-metrics">
                <div className="metric-box">
                  <span>Estimativa justa</span>
                  <strong>
                    {isDemo ? '~R$ 65 / pessoa' : formatPriceRange(winner?.faixa_gasto_rs)}
                  </strong>
                </div>
                <div className="metric-box">
                  <span>Deslocamento médio</span>
                  <strong>
                    {isDemo
                      ? '12 min · Metrô/Uber'
                      : winner?.tempo_medio_chegada_min != null
                        ? `~${winner.tempo_medio_chegada_min} min (máx. ${winner.tempo_maximo_chegada_min} min)`
                        : 'Calculado para o grupo'}
                  </strong>
                </div>
                <div className="metric-box">
                  <span>Compatibilidade</span>
                  <strong>{isDemo ? '4/4 dentro do teto' : winner?.quantos_podem}</strong>
                </div>
              </div>

              <div className="winner-ticket-divider" aria-hidden="true" />

              <div className="winner-actions">
                <button type="button" className="btn-primary" onClick={shareWhatsApp}>
                  Mandar no WhatsApp
                </button>
                <a
                  href={mapsUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn-secondary on-dark"
                >
                  📍 Abrir no Maps ↗
                </a>
                {fonteWinner && (
                  <a
                    href={fonteWinner.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn-secondary on-dark"
                  >
                    {fonteWinner.linkRotulo}
                  </a>
                )}
                <button type="button" className="btn-secondary on-dark" onClick={copySummary}>
                  Copiar resumo
                </button>
                {agendaLink ? (
                  <a
                    href={agendaLink}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn-secondary on-dark"
                  >
                    Abrir no Google Agenda ↗
                  </a>
                ) : (
                  <button type="button" className="btn-secondary on-dark" onClick={downloadIcs}>
                    Adicionar à agenda (.ics)
                  </button>
                )}
                <button
                  type="button"
                  className="btn-secondary on-dark pos-role-finish-btn"
                  onClick={handleFinalizarRole}
                >
                  {roleFinalizado ? 'Abrir Pós-Rolê →' : '✓ Finalizar rolê'}
                </button>
              </div>

              {!isDemo && (winner?.fonte_tipo ?? '').trim().toLowerCase() === 'osm' && (
                <div className="osm-attribution on-dark" style={{ marginTop: '10px' }}>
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
            </section>

            <section className="panel-card runnerups-card">
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '10px' }}>
                <h3 style={{ fontSize: '15px', fontWeight: 700 }}>Outras opções da rodada</h3>
                <span className="info-tag">Salvas caso queiram plano B</span>
              </div>
              <div className="runnerup-grid">
                {isDemo ? (
                  <>
                    <div className="runnerup-item">
                      <div className="runnerup-top">
                        <strong>2º · Godofredo Boteco</strong>
                        <span className="info-tag">1 voto</span>
                      </div>
                      <p>CLN 408 Bloco B · Asa Norte · Sexta, 20h30 · ~R$ 75/pessoa</p>
                    </div>
                    <div className="runnerup-item">
                      <div className="runnerup-top">
                        <strong>3º · Café Rapport</strong>
                        <span className="info-tag">0 votos</span>
                      </div>
                      <p>CLS 201 Bloco B · Asa Sul · Sábado, 17h00 · ~R$ 55/pessoa</p>
                    </div>
                  </>
                ) : runnerUps.length === 0 ? (
                  <div className="runnerup-item">
                    <strong>Sem opções secundárias</strong>
                    <p>Apenas esta opção passou pelos critérios do grupo nesta rodada.</p>
                  </div>
                ) : (
                  runnerUps.map((opt, idx) => (
                    <div key={opt.id} className="runnerup-item">
                      <div className="runnerup-top">
                        <strong>
                          {idx + 2}º · {opt.nome}
                        </strong>
                        <span className="info-tag">{panel?.placar[opt.id] ?? 0} voto(s)</span>
                      </div>
                      <p>
                        {opt.endereco || opt.regiao_administrativa} · {opt.horario} ·{' '}
                        {formatPriceRange(opt.faixa_gasto_rs)}
                      </p>
                    </div>
                  ))
                )}
              </div>
            </section>
          </div>
        ) : (
          <div id="panel-pos-role" className="resultado-tab-panel">
            <div className="pos-role-banner">
              <div className="pos-role-banner-info">
                <span className="info-tag ok">Rolê finalizado ✓</span>
                <strong>
                  {isDemo ? 'Beirute Bar · Sexta, 20h00' : `${winner?.nome} · ${winner?.horario}`}
                </strong>
              </div>
              <button
                type="button"
                className="btn-compact"
                onClick={() => setActiveTab('resultado')}
              >
                ← Ver resultado do rolê
              </button>
            </div>

            {splitDecision === null && (
              <section className="panel-card pos-role-prompt-card" aria-label="Divisão de conta pós-rolê">
                <h3>Precisa dividir a conta com a turma?</h3>
                <p className="card-sub">
                  Lance o valor total, marque quem participou (inclusive itens separados) e gere o
                  Pix copia e cola individual com centavos exatos.
                </p>
                <div className="btn-row">
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() => setSplitDecision('sim')}
                  >
                    Sim, dividir conta / ver Pix
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => setSplitDecision('nao')}
                  >
                    Não precisa dividir
                  </button>
                </div>
              </section>
            )}

            {splitDecision === 'nao' && (
              <section className="panel-card pos-role-prompt-card" aria-label="Rolê finalizado sem divisão">
                <BrasiliaMascote
                  mood="celebrate"
                  variant="inline"
                  size="sm"
                  badge="Missão cumprida!"
                  caption="Rolê encerrado com sucesso e sem conta pendente — até o próximo!"
                />
                <h3>Tudo certo! Rolê finalizado sem conta para dividir</h3>
                <p className="card-sub">
                  Se alguém lembrar de alguma despesa depois, você pode abrir a divisão de conta a
                  qualquer momento. Aproveite para deixar sua avaliação do rolê ao lado!
                </p>
                <div className="btn-row">
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() => setSplitDecision('sim')}
                  >
                    Quero dividir uma conta
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => setActiveTab('resultado')}
                  >
                    Voltar ao resultado
                  </button>
                </div>
              </section>
            )}

            {splitDecision === 'sim' && (
              <PosRoleSection
                roomCode={isDemo ? roomCode : (panel?.codigo ?? roomCode)}
                isDemo={isDemo}
                participants={panel?.participantes ?? []}
                myParticipantId={myView?.participante_id}
                participantToken={participantToken}
                organizerToken={organizerToken}
                onToast={onToast}
                onMascoteHint={setPosRoleHint}
              />
            )}
          </div>
        )}
      </main>

      <aside
        className={`right-panel ${activeTab === 'pos-role' ? 'is-feedback-highlight' : ''}`}
        aria-label={activeTab === 'pos-role' ? 'Avaliação do rolê' : 'Turma confirmada e progresso'}
      >
        <BrasiliaMascote
          mood={
            activeTab === 'pos-role' && activePosRoleHint
              ? activePosRoleHint.mood
              : activeTab === 'pos-role' && splitDecision === null
                ? 'idle'
                : 'celebrate'
          }
          variant="card"
          size="sm"
          badge={
            activeTab === 'pos-role' && activePosRoleHint?.badge
              ? activePosRoleHint.badge
              : activeTab === 'pos-role' && splitDecision === null
                ? 'Pós-Rolê'
                : 'Rolê fechado!'
          }
          caption={
            activeTab === 'pos-role' && activePosRoleHint?.caption
              ? activePosRoleHint.caption
              : activeTab === 'pos-role' && splitDecision === null
                ? 'Divida a conta com Pix ou avalie o rolê para melhorar sua IA.'
                : 'Destino confirmado! Compartilhe no WhatsApp ou adicione na agenda.'
          }
        />

        {activeTab === 'pos-role' ? (
          <PosRoleFeedbackCard
            roomCode={isDemo ? roomCode : (panel?.codigo ?? roomCode)}
            isDemo={isDemo}
            activeToken={participantToken ?? organizerToken ?? null}
            onToast={onToast}
            onMascoteHint={setFeedbackHint}
          />
        ) : (
          <>
            <TurmaPanel
              title="Turma confirmada"
              members={isDemo ? CONFIRMED_MEMBERS : realMembers}
              rightBadge={isDemo ? '4/4 dentro' : panel?.votaram}
            />

            <BrasiliaProgress
              title="Votos da turma"
              label={isDemo ? '4 de 4 votaram' : `${panel?.votaram ?? ''} votaram`}
              percentage={100}
            />
          </>
        )}
      </aside>
    </div>
  );
}
