import type { AppRoute } from '../types/role';

interface ComoFuncionaPageProps {
  onNavigate: (route: AppRoute) => void;
}

export function ComoFuncionaPage({ onNavigate }: ComoFuncionaPageProps) {
  return (
    <main id="conteudo-principal" className="home-workspace">
      <section className="home-hero-bento" aria-label="Sobre o Qual o Plano?">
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
            <span className="hero-stat-pill">📍 35 RAs do DF</span>
            <span className="hero-stat-pill hero-stat-pill--accent">Privacidade no orçamento</span>
            <span className="hero-stat-pill">Sem login obrigatório para convidados</span>
          </div>

          <h1>Como funciona o Qual o Plano?</h1>
          <p className="home-hero-sub">
            Do convite no WhatsApp até o rolê fechado em Brasília, sem climão de orçamento e com
            trajeto justo para todo mundo.
          </p>
        </div>

        <div className="home-hero-actions">
          <button type="button" className="btn-hero-primary" onClick={() => onNavigate('/')}>
            Ir para Meus Rolês →
          </button>
        </div>
      </section>

      <section className="how-horizontal" aria-label="Passo a passo">
        <div className="how-horizontal-head">
          <h2>Passo a passo em 4 etapas</h2>
          <span className="info-tag">Sem login obrigatório para convidados</span>
        </div>

        <div className="how-horizontal-grid">
          <div className="how-step-card">
            <span className="how-num n1">1</span>
            <div className="how-text">
              <strong>Abra a sala</strong>
              <p>Crie um link rápido para o rolê e envie o código no grupo do WhatsApp.</p>
            </div>
          </div>
          <div className="how-step-card">
            <span className="how-num n2">2</span>
            <div className="how-text">
              <strong>Respostas secretas</strong>
              <p>Cada pessoa informa quanto pode gastar, de onde sai e marca os horários livres.</p>
            </div>
          </div>
          <div className="how-step-card">
            <span className="how-num n3">3</span>
            <div className="how-text">
              <strong>Agente filtra opções</strong>
              <p>O sistema cruza tudo em sigilo e só sugere lugares que cabem para todo mundo.</p>
            </div>
          </div>
          <div className="how-step-card">
            <span className="how-num n4">4</span>
            <div className="how-text">
              <strong>Votou, fechou</strong>
              <p>A turma vota no card favorito e o vencedor já sai com horário, endereço e agenda.</p>
            </div>
          </div>
        </div>
      </section>

      <div className="how-two-cols">
        <section className="panel-card">
          <div className="card-header">
            <h2>Por que em sigilo?</h2>
            <span className="info-tag ok">Privacidade</span>
          </div>
          <p className="card-sub">
            Ninguém precisa falar no grupo aberto que está sem grana no fim do mês ou que mora longe.
            Você informa seu teto e sua região só para o agente, que protege quem tem menor orçamento
            e pior deslocamento no DF.
          </p>
        </section>

        <section className="panel-card">
          <div className="card-header">
            <h2>Justiça no trajeto para o grupo</h2>
            <span className="info-tag melon">35 RAs do DF</span>
          </div>
          <p className="card-sub">
            O cálculo considera distância, custo de transporte (Uber/99, Metrô, Ônibus ou carro) e
            tempo de chegada para ordenar as opções e minimizar o pior trajeto para qualquer pessoa do grupo.
          </p>
        </section>
      </div>
    </main>
  );
}
