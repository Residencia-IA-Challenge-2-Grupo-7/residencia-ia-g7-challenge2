import { useState } from 'react';
import {
  BrasiliaMascote,
  MASCOTE_PRESETS,
  type MascoteMood,
} from '../components/BrasiliaMascote';
import { ACTIVE_GROUPS, HISTORY_ITEMS } from '../data/mockRoom';
import type { AppRoute } from '../types/role';

const ALL_MOODS: MascoteMood[] = [
  'idle',
  'secret',
  'listening',
  'searching',
  'searching-circle',
  'celebrate',
  'confused',
];

interface DemoPageProps {
  onOpenDemoRoute: (target: AppRoute) => void;
  onCreateQuickTestRoom?: () => Promise<void>;
}

export function DemoPage({ onOpenDemoRoute, onCreateQuickTestRoom }: DemoPageProps) {
  const [previewMood, setPreviewMood] = useState<MascoteMood>('celebrate');
  const [creatingQuick, setCreatingQuick] = useState(false);
  const [quickError, setQuickError] = useState<string | null>(null);

  const handleQuickRoom = async () => {
    if (!onCreateQuickTestRoom || creatingQuick) return;
    setCreatingQuick(true);
    setQuickError(null);
    try {
      await onCreateQuickTestRoom();
    } catch {
      setQuickError('Não foi possível criar a sala de teste rápido agora.');
    } finally {
      setCreatingQuick(false);
    }
  };
  return (
    <main id="conteudo-principal" className="home-workspace">
      <section className="home-hero-bento" aria-label="Ambiente de Teste e DEMO">
        <div className="home-hero-glow" aria-hidden="true" />
        <svg
          className="home-hero-cathedral"
          viewBox="0 0 220 120"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M35 112C68 84 85 45 92 10M185 112C152 84 135 45 128 10M60 112C82 82 95 48 100 10M160 112C138 82 125 48 120 10M85 112C96 84 104 48 107 10M135 112C124 84 116 48 113 10"
            stroke="currentColor"
            strokeWidth="2.4"
            strokeLinecap="round"
          />
          <line x1="20" y1="112" x2="200" y2="112" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
        </svg>

        <div className="home-hero-content">
          <div className="home-hero-pills">
            <span className="hero-stat-pill hero-stat-pill--accent">🧪 Somente ambiente de teste</span>
            <span className="hero-stat-pill">Offline / Mock</span>
            <span className="hero-stat-pill">Brasília · Dados fictícios</span>
          </div>

          <h1>Ambiente de Teste & DEMO</h1>
          <p className="home-hero-sub">
            Simule o fluxo completo sem criar sala real nem gravar dados no servidor.
          </p>
        </div>

        <div className="home-hero-actions">
          {onCreateQuickTestRoom && (
            <button
              type="button"
              className="btn-hero-primary"
              disabled={creatingQuick}
              onClick={() => void handleQuickRoom()}
            >
              {creatingQuick
                ? 'Preparando sala com 3 amigos…'
                : '⚡ Criar sala pronta (3 amigos confirmados)'}
            </button>
          )}
          <button
            type="button"
            className="btn-hero-glass"
            onClick={() => onOpenDemoRoute('/meus-dados')}
          >
            ▶ DEMO Meus Dados
          </button>
          <button
            type="button"
            className="btn-hero-glass"
            onClick={() => onOpenDemoRoute('/votacao')}
          >
            🗳️ DEMO Votação
          </button>
          <button
            type="button"
            className="btn-hero-glass"
            onClick={() => onOpenDemoRoute('/resultado')}
          >
            🏆 DEMO Resultado
          </button>
        </div>
      </section>

      {quickError && (
        <div className="inline-feedback err" role="alert">
          {quickError}
        </div>
      )}

      <div className="home-bento-grid home-bento-grid--two">
        <div className="home-col-stack">
          <section className="panel-card stretch groups-hero-card">
            <div className="groups-hero-head">
              <div>
                <h2>Grupos de exemplo (Mock)</h2>
                <p className="card-sub">
                  Estes grupos fictícios ficam isolados aqui e não aparecem em contas novas reais.
                </p>
              </div>
              <span className="info-tag">{ACTIVE_GROUPS.length} exemplos</span>
            </div>
            <div className="groups-list">
              {ACTIVE_GROUPS.map((group) => (
                <button
                  key={group.id}
                  type="button"
                  className={`group-item group-tone-${group.badgeTone}`}
                  onClick={() => onOpenDemoRoute(group.targetRoute)}
                >
                  <div className="group-main">
                    <strong>{group.name}</strong>
                    <span>{group.subtitle}</span>
                  </div>
                  <span
                    className={`info-tag ${group.badgeTone === 'default' ? '' : group.badgeTone}`}
                  >
                    {group.badgeText}
                  </span>
                </button>
              ))}
            </div>
          </section>
        </div>

        <div className="home-col-stack">
          <section className="panel-card stretch">
            <div className="card-header">
              <h2>Histórico de exemplo</h2>
              <span className="info-tag ok">Concluídos</span>
            </div>
            <p className="card-sub">Exemplos de rolês fechados para demonstração visual.</p>
            <div className="history-list">
              {HISTORY_ITEMS.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className="history-item"
                  onClick={() => item.route && onOpenDemoRoute(item.route)}
                >
                  <strong>{item.title}</strong>
                  <span>{item.meta}</span>
                </button>
              ))}
            </div>
          </section>
        </div>
      </div>

      <section className="panel-card mascote-lab-card" aria-label="Laboratório do Mascote 3D">
        <div className="card-header">
          <div>
            <h2>Laboratório do Mascote — Brasília Amarela Chibi</h2>
            <p className="card-sub">
              Clique em qualquer estado abaixo para reproduzir a animação em 24 fps no palco
              principal (os mini-cards mostram o poster estático para não sobrecarregar o navegador).
            </p>
          </div>
          <span className="info-tag ok">Estado ativo: {previewMood}</span>
        </div>

        <BrasiliaMascote mood={previewMood} variant="inline" size="lg" />

        <div className="mascote-lab-grid" role="list">
          {ALL_MOODS.map((mood) => {
            const preset = MASCOTE_PRESETS[mood];
            const isActive = previewMood === mood;
            return (
              <button
                key={mood}
                type="button"
                role="listitem"
                className={`mascote-lab-btn ${isActive ? 'is-active' : ''}`}
                aria-pressed={isActive}
                onClick={() => setPreviewMood(mood)}
              >
                <div className="mascote-lab-meta">
                  <strong>{preset.badge}</strong>
                  <code>{mood}</code>
                </div>
                <div className="mascote-stage">
                  <img
                    className="mascote-media"
                    src={`/assets/mascote/${mood}.webp?v=2`}
                    alt={preset.alt}
                    loading="lazy"
                    decoding="async"
                  />
                </div>
                <span className="mascote-caption">{preset.caption}</span>
              </button>
            );
          })}
        </div>
      </section>
    </main>
  );
}
