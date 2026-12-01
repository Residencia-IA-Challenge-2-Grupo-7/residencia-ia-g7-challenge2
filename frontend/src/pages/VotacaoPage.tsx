import { useState } from 'react';
import { BrasiliaProgress } from '../components/BrasiliaProgress';
import { MapAndHistoryAccordions } from '../components/MapAndHistoryAccordions';
import { Stepper } from '../components/Stepper';
import { TurmaPanel } from '../components/TurmaPanel';
import { HISTORY_ITEMS, VOTING_MAP_PINS, VOTING_ROUNDS } from '../data/mockRoom';
import type { AppRoute, FriendMember, TikTokPreviewData, VotingPlaceOption } from '../types/role';

interface VotacaoPageProps {
  votedPlaceId: string | null;
  onVoteChange: (placeId: string | null) => void;
  onOpenTikTok: (preview: TikTokPreviewData) => void;
  onInvite: () => void;
  onNavigate: (route: AppRoute) => void;
  onToast: (message: string) => void;
}

export function VotacaoPage({
  votedPlaceId,
  onVoteChange,
  onOpenTikTok,
  onInvite,
  onNavigate,
  onToast,
}: VotacaoPageProps) {
  const [roundIdx, setRoundIdx] = useState(0);
  const currentRound = VOTING_ROUNDS[roundIdx];
  const hasVoted = votedPlaceId !== null;

  const members: FriendMember[] = [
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
      statusLine: hasVoted ? 'Voto confirmado' : 'Falta escolher 1 opção',
      tagText: hasVoted ? 'Votou' : 'Pendente',
      tagTone: hasVoted ? 'ok' : 'warn',
    },
  ];

  const cycleRound = (delta: number) => {
    const nextIdx = (roundIdx + delta + VOTING_ROUNDS.length) % VOTING_ROUNDS.length;
    setRoundIdx(nextIdx);
    onToast(`Exibindo: ${VOTING_ROUNDS[nextIdx].tag}`);
  };

  const toggleVote = (option: VotingPlaceOption) => {
    if (votedPlaceId === option.id) {
      onVoteChange(null);
      onToast('Voto removido. Escolha uma opção.');
    } else {
      onVoteChange(option.id);
      onToast(`Voto salvo em ${option.title}!`);
    }
  };

  return (
    <div className="workspace">
      <main className="main-col">
        <header className="stage-header">
          <div className="stage-header-title">
            <h1>Votação da turma</h1>
            <button
              type="button"
              className="btn-compact"
              onClick={() => onNavigate('/meus-dados')}
            >
              Ajustar meus dados
            </button>
          </div>
          <Stepper activeStep={3} inline onNavigate={onNavigate} />
        </header>

        {hasVoted && (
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
            <h2>3 opções selecionadas para o grupo</h2>
            <span className="info-tag ok">{currentRound.tag}</span>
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
          {currentRound.options.map((option) => {
            const isVoted = votedPlaceId === option.id;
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
                  <div className="vote-count-line" style={{ marginBottom: '8px' }}>
                    <span>
                      Votos atuais: <strong>{votes}</strong>
                    </span>
                    <span style={{ color: option.featured ? 'var(--aqua)' : 'var(--muted)' }}>
                      {option.statusHint}
                    </span>
                  </div>

                  <div className="card-actions">
                    <button
                      type="button"
                      className={`btn-primary ${isVoted ? 'voted-state' : ''}`}
                      onClick={() => toggleVote(option)}
                    >
                      {isVoted
                        ? '✓ Voto registrado'
                        : option.featured
                          ? `Votar no ${firstWord}`
                          : 'Votar'}
                    </button>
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
                      TikTok
                    </button>
                  </div>
                </div>
              </article>
            );
          })}
        </section>
      </main>

      <aside className="right-panel" aria-label="Turma, progresso e mapa">
        <TurmaPanel title="Sua turma" members={members} onInvite={onInvite} />

        <BrasiliaProgress
          title="Votos da turma"
          label={hasVoted ? '4 de 4 votaram!' : '3 de 4 já votaram'}
          percentage={hasVoted ? 100 : 75}
        />

        <MapAndHistoryAccordions
          showMap
          pins={VOTING_MAP_PINS}
          historyItems={HISTORY_ITEMS.slice(0, 2)}
          onNavigate={onNavigate}
        />
      </aside>
    </div>
  );
}
