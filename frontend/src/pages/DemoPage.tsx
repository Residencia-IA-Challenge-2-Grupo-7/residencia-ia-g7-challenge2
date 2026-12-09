import { ACTIVE_GROUPS, HISTORY_ITEMS } from '../data/mockRoom';
import type { AppRoute } from '../types/role';

interface DemoPageProps {
  onOpenDemoRoute: (target: AppRoute) => void;
}

export function DemoPage({ onOpenDemoRoute }: DemoPageProps) {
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
            Simule o fluxo completo de um rolê sem criar sala real nem gravar dados no servidor.
            Escolha por qual tela quer começar:
          </p>

          <div className="home-hero-actions">
            <button
              type="button"
              className="btn-hero-primary"
              onClick={() => onOpenDemoRoute('/meus-dados')}
            >
              ▶ Testar Meus Dados (DEMO) →
            </button>
            <button
              type="button"
              className="btn-hero-glass"
              onClick={() => onOpenDemoRoute('/votacao')}
            >
              🗳️ Ir para Votação (DEMO)
            </button>
            <button
              type="button"
              className="btn-hero-glass"
              onClick={() => onOpenDemoRoute('/resultado')}
            >
              🏆 Ver Resultado + Confete
            </button>
          </div>
        </div>
      </section>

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
    </main>
  );
}
