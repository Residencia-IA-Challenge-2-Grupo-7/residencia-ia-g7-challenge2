import { BrasiliaProgress } from '../components/BrasiliaProgress';
import { MapAndHistoryAccordions } from '../components/MapAndHistoryAccordions';
import { Stepper } from '../components/Stepper';
import { TurmaPanel } from '../components/TurmaPanel';
import { HISTORY_ITEMS, RESULT_MAP_PINS } from '../data/mockRoom';
import type { AppRoute, FriendMember } from '../types/role';

const SUMMARY_TEXT =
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

interface ResultadoPageProps {
  roomCode: string;
  onNavigate: (route: AppRoute) => void;
  onToast: (message: string) => void;
}

export function ResultadoPage({ roomCode, onNavigate, onToast }: ResultadoPageProps) {
  const copySummary = () => {
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(SUMMARY_TEXT).catch(() => {});
    }
    onToast('Resumo copiado para a área de transferência!');
  };

  const shareWhatsApp = () => {
    copySummary();
    onToast('Texto pronto! Compartilhe no grupo do WhatsApp.');
  };

  const downloadIcs = () => {
    const ics = [
      'BEGIN:VCALENDAR',
      'VERSION:2.0',
      'PRODID:-//Qual o Plano//DF//PT-BR',
      'BEGIN:VEVENT',
      'SUMMARY:Sexta da Galera - Beirute Bar',
      'LOCATION:CLS 109 Bloco A, Asa Sul, Brasília - DF',
      'DESCRIPTION:Rolê fechado via Qual o Plano? (~R$ 65/pessoa)',
      'DTSTART:20261204T200000',
      'DTEND:20261204T233000',
      'END:VEVENT',
      'END:VCALENDAR',
    ].join('\r\n');

    const blob = new Blob([ics], { type: 'text/calendar;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'role-beirute-109-sul.ics';
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    onToast('Evento .ics baixado!');
  };

  return (
    <div className="workspace">
      <main className="main-col">
        <header className="stage-header">
          <div className="stage-header-title">
            <h1>Rolê fechado!</h1>
            <span className="info-tag">Sala #{roomCode}</span>
            <button
              type="button"
              className="btn-compact"
              onClick={() => onNavigate('/votacao')}
            >
              Reabrir votação
            </button>
          </div>
          <Stepper activeStep={4} inline onNavigate={onNavigate} />
        </header>

        <section className="winner-card" aria-label="Destino vencedor">
          <div className="winner-head">
            <div>
              <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                <span className="info-tag ok">Vencedor · 3 de 4 votos</span>
                <span className="info-tag on-dark">Sexta · 20h00</span>
                <span className="info-tag on-dark">Asa Sul</span>
              </div>
              <div className="winner-title-row">
                <div className="winner-badge-icon" aria-hidden="true">
                  🏆
                </div>
                <div>
                  <h2>Beirute Bar · Sexta, 20h00</h2>
                  <div className="winner-sub">
                    CLS 109 Bloco A · Asa Sul (próximo à Estação 108 Sul do Metrô)
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div className="winner-metrics">
            <div className="metric-box">
              <span>Estimativa justa</span>
              <strong>~R$ 65 / pessoa</strong>
            </div>
            <div className="metric-box">
              <span>Deslocamento médio</span>
              <strong>12 min · Metrô/Uber</strong>
            </div>
            <div className="metric-box">
              <span>Compatibilidade</span>
              <strong>4/4 dentro do teto</strong>
            </div>
          </div>

          <div className="winner-actions">
            <button type="button" className="btn-primary" onClick={shareWhatsApp}>
              Mandar no WhatsApp
            </button>
            <button type="button" className="btn-secondary on-dark" onClick={copySummary}>
              Copiar resumo
            </button>
            <button type="button" className="btn-secondary on-dark" onClick={downloadIcs}>
              Adicionar à agenda (.ics)
            </button>
          </div>
        </section>

        <section className="panel-card runnerups-card">
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '10px' }}>
            <h3 style={{ fontSize: '15px', fontWeight: 700 }}>Outras opções da rodada</h3>
            <span className="info-tag">Salvas caso queiram plano B</span>
          </div>
          <div className="runnerup-grid">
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
          </div>
        </section>
      </main>

      <aside className="right-panel" aria-label="Turma confirmada e mapa">
        <TurmaPanel title="Turma confirmada" members={CONFIRMED_MEMBERS} rightBadge="4/4 dentro" />

        <BrasiliaProgress title="Votos da turma" label="4 de 4 votaram" percentage={100} />

        <MapAndHistoryAccordions
          showMap
          pins={RESULT_MAP_PINS}
          defaultMapFooter="Ponto de encontro: CLS 109 Bloco A · Calçada lateral"
          historyItems={HISTORY_ITEMS.slice(0, 2)}
          onPinClick={(pin) => onToast(pin.infoText)}
        />
      </aside>
    </div>
  );
}
