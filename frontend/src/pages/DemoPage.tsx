import { ACTIVE_GROUPS, HISTORY_ITEMS } from '../data/mockRoom';
import type { AppRoute } from '../types/role';

interface DemoPageProps {
  onOpenDemoRoute: (target: AppRoute) => void;
}

export function DemoPage({ onOpenDemoRoute }: DemoPageProps) {
  return (
    <main id="conteudo-principal" className="home-workspace">
      <div className="page-head">
        <div>
          <h1>Ambiente de Teste & DEMO</h1>
          <p>
            Área separada do deploy oficial para simular o fluxo completo com dados fictícios de
            Brasília.
          </p>
        </div>
        <span className="info-tag warn">Somente ambiente de teste</span>
      </div>

      <div className="home-columns">
        <div className="home-col-stack">
          <section className="panel-card stretch">
            <div className="card-header">
              <h2>Simular fluxo completo</h2>
              <span className="info-tag melon">Offline / Mock</span>
            </div>
            <p className="card-sub">
              Abre a sala de exemplo pré-preenchida para testar as 4 telas sem criar sala real nem
              gravar dados no servidor.
            </p>
            <div className="home-action-stack">
              <button
                type="button"
                className="btn-primary"
                onClick={() => onOpenDemoRoute('/meus-dados')}
              >
                Testar Tela 2 (Meus dados DEMO) →
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => onOpenDemoRoute('/votacao')}
              >
                Testar Tela 3 (Votação DEMO) →
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => onOpenDemoRoute('/resultado')}
              >
                Testar Tela 4 (Resultado DEMO) →
              </button>
            </div>
          </section>
        </div>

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
              <span className="info-tag">Mock</span>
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
