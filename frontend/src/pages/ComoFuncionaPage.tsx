import type { AppRoute } from '../types/role';

interface ComoFuncionaPageProps {
  onNavigate: (route: AppRoute) => void;
}

export function ComoFuncionaPage({ onNavigate }: ComoFuncionaPageProps) {
  return (
    <div className="home-workspace">
      <div className="page-head">
        <div>
          <h1>Como funciona o Qual o Plano?</h1>
          <p>Do convite no WhatsApp até o rolê fechado em Brasília, sem climão de orçamento.</p>
        </div>
        <div className="btn-row">
          <button type="button" className="btn-primary" onClick={() => onNavigate('/')}>
            Ir para Meus Rolês →
          </button>
          <button type="button" className="btn-secondary" onClick={() => onNavigate('/votacao')}>
            Abrir DEMO
          </button>
        </div>
      </div>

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
              <strong>Agente filtra 3 opções</strong>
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

      <div className="home-columns" style={{ gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)' }}>
        <section className="panel-card">
          <div className="card-header">
            <h2>Por que em sigilo?</h2>
            <span className="info-tag ok">Privacidade</span>
          </div>
          <p className="card-sub">
            Ninguém precisa falar no grupo aberto que está sem grana no fim do mês ou que mora longe.
            Você digita seu teto e sua região só para o agente, que protege quem tem menor orçamento
            e pior deslocamento no DF.
          </p>
        </section>

        <section className="panel-card">
          <div className="card-header">
            <h2>Quer testar sem preencher tudo?</h2>
            <span className="info-tag melon">Modo DEMO</span>
          </div>
          <p className="card-sub">
            Você pode simular direto a tela de votação com 4 amigos fictícios em Brasília e ver o
            resultado final pronto.
          </p>
          <div className="btn-row">
            <button type="button" className="btn-primary" onClick={() => onNavigate('/votacao')}>
              Testar votação DEMO →
            </button>
            <button type="button" className="btn-secondary" onClick={() => onNavigate('/meus-dados')}>
              Ver tela de Meus Dados
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
