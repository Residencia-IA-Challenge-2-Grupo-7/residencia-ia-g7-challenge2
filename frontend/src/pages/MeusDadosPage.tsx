import { useState } from 'react';
import { BrasiliaProgress } from '../components/BrasiliaProgress';
import { ScheduleGrid } from '../components/ScheduleGrid';
import { Stepper } from '../components/Stepper';
import { TurmaPanel } from '../components/TurmaPanel';
import type { AppRoute, FriendMember, SecretFormState, TransportMode } from '../types/role';

const TRANSPORTS: TransportMode[] = ['Uber / 99', 'Metrô DF', 'Carro próprio'];

interface MeusDadosPageProps {
  formState: SecretFormState;
  onChangeForm: (next: SecretFormState) => void;
  onInvite: () => void;
  onNavigate: (route: AppRoute) => void;
  onToast: (message: string) => void;
}

export function MeusDadosPage({
  formState,
  onChangeForm,
  onInvite,
  onNavigate,
  onToast,
}: MeusDadosPageProps) {
  const [savedNow, setSavedNow] = useState(false);

  const members: FriendMember[] = [
    {
      id: 'joao',
      initials: 'JS',
      avatarClass: 'av-1',
      name: 'João',
      statusLine: 'Preencheu · Asa Norte',
      tagText: 'Pronto',
      tagTone: 'ok',
    },
    {
      id: 'pedro',
      initials: 'PM',
      avatarClass: 'av-2',
      name: 'Pedro',
      statusLine: 'Preencheu · Sudoeste',
      tagText: 'Pronto',
      tagTone: 'ok',
    },
    {
      id: 'bia',
      initials: 'BL',
      avatarClass: 'av-3',
      name: 'Bia',
      statusLine: 'Preencheu · Águas Claras',
      tagText: 'Pronto',
      tagTone: 'ok',
    },
    {
      id: 'marina',
      initials: 'ME',
      avatarClass: 'av-4',
      name: 'Marina (Você)',
      statusLine: savedNow ? 'Enviado em sigilo' : 'Editando agora',
      tagText: savedNow ? 'Pronto' : 'Preenchendo',
      tagTone: savedNow ? 'ok' : 'warn',
    },
  ];

  const handleSave = () => {
    if (!formState.budget.trim()) {
      onToast('Digite quanto pode gastar no campo 1.');
      document.getElementById('budgetInput')?.focus();
      return;
    }
    if (formState.selectedSlots.length === 0) {
      onToast('Marque ao menos um quadradinho no calendário.');
      return;
    }
    setSavedNow(true);
    onToast('Dados secretos salvos! Abrindo votação...');
    window.setTimeout(() => onNavigate('/votacao'), 450);
  };

  return (
    <div className="workspace">
      <main className="main-col">
        <header className="stage-header">
          <div className="stage-header-title">
            <h1>Seus dados secretos</h1>
            <span className="info-tag ok">🔒 Só você e o agente veem</span>
          </div>
          <Stepper activeStep={2} inline onNavigate={onNavigate} />
        </header>

        <section className="panel-card form-card">
          <div className="fields-layout">
            <div className="left-fields">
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
                  onChange={(e) => onChangeForm({ ...formState, budget: e.target.value })}
                />
              </div>

              <div className="field">
                <label htmlFor="originInput">2. De onde saio e como chego</label>
                <div className="chip-toggles" style={{ marginBottom: '4px' }}>
                  {TRANSPORTS.map((mode) => (
                    <button
                      key={mode}
                      type="button"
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
                  value={formState.origin}
                  onChange={(e) => onChangeForm({ ...formState, origin: e.target.value })}
                />
              </div>

              <div className="field grow">
                <label htmlFor="vibeInput">
                  3. O que tô afim / restrições <span className="hint">(clima, comida, som)</span>
                </label>
                <textarea
                  id="vibeInput"
                  className="text-area"
                  value={formState.vibe}
                  onChange={(e) => onChangeForm({ ...formState, vibe: e.target.value })}
                />
              </div>
            </div>

            <ScheduleGrid
              selectedSlots={formState.selectedSlots}
              onChangeSlots={(slots) => onChangeForm({ ...formState, selectedSlots: slots })}
              onCleared={() => onToast('Horários limpos.')}
            />
          </div>

          <div className="form-footer">
            <span style={{ fontSize: '12.5px', fontWeight: 600, color: 'var(--muted)' }}>
              Você ainda pode ajustar até a galera fechar a rodada.
            </span>
            <div style={{ display: 'flex', gap: '10px' }}>
              <button type="button" className="btn-secondary" onClick={() => onNavigate('/')}>
                ← Voltar
              </button>
              <button type="button" className="btn-primary" onClick={handleSave}>
                Salvar e ir pra votação →
              </button>
            </div>
          </div>
        </section>
      </main>

      <aside className="right-panel" aria-label="Turma e preenchimento">
        <TurmaPanel
          title="Sua turma"
          members={members}
          privacyNote="🔒 Só você vê os valores exatos do seu formulário."
          onInvite={onInvite}
        />

        <BrasiliaProgress
          title="Preenchimento da turma"
          label={savedNow ? '4 de 4 enviaram!' : '3 de 4 já enviaram'}
          percentage={savedNow ? 100 : 75}
          stickToBottom
        />
      </aside>
    </div>
  );
}
