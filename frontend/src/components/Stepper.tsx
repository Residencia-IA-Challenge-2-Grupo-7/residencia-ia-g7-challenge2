import type { AppRoute, RoomStatus } from '../types/role';

interface StepperProps {
  activeStep: 1 | 2 | 3 | 4 | 5;
  onNavigate: (route: AppRoute) => void;
  onSelectStep?: (step: 4 | 5) => void;
  posRoleUnlocked?: boolean;
  inline?: boolean;
  roomStatus?: RoomStatus;
  isDemo?: boolean;
}

const STEPS: Array<{
  step: 1 | 2 | 3 | 4 | 5;
  label: string;
  route: AppRoute;
  clickable: boolean;
}> = [
  { step: 1, label: 'Sala criada', route: '/', clickable: false },
  { step: 2, label: 'Meus dados', route: '/meus-dados', clickable: true },
  { step: 3, label: 'Votação', route: '/votacao', clickable: true },
  { step: 4, label: 'Resultado', route: '/resultado', clickable: true },
  { step: 5, label: 'Pós-Rolê', route: '/resultado', clickable: true },
];

export function Stepper({
  activeStep,
  onNavigate,
  onSelectStep,
  posRoleUnlocked = false,
  inline = false,
  roomStatus,
  isDemo = false,
}: StepperProps) {
  const isStepLocked = (step: 1 | 2 | 3 | 4 | 5): string | null => {
    if (step <= activeStep) return null;
    if (step === 5) {
      if (!posRoleUnlocked) {
        return 'Clique em "Finalizar rolê" no Resultado para liberar';
      }
      return null;
    }
    if (isDemo || !roomStatus) return null;
    if (step === 4 && roomStatus !== 'orquestrado') {
      return 'Disponível quando a votação terminar';
    }
    return null;
  };

  const handleStepClick = (item: (typeof STEPS)[number]) => {
    if ((item.step === 4 || item.step === 5) && onSelectStep) {
      onSelectStep(item.step);
      return;
    }
    onNavigate(item.route);
  };

  return (
    <nav
      className={inline ? 'stepper-inline' : 'stepper-card'}
      aria-label="Etapas do rolê"
    >
      {STEPS.map((item, idx) => {
        const status =
          item.step < activeStep ? 'done' : item.step === activeStep ? 'active' : 'pending';
        const lockedReason = isStepLocked(item.step);
        const content = (
          <>
            <span className="step-num" aria-hidden="true">
              {status === 'done' ? '✓' : lockedReason ? '🔒' : item.step}
            </span>
            <span className="step-label">{item.label}</span>
          </>
        );

        return (
          <div key={item.step} style={{ display: 'contents' }}>
            {item.clickable && !lockedReason ? (
              <button
                type="button"
                className={`step-item ${status}`}
                onClick={() => handleStepClick(item)}
                aria-current={status === 'active' ? 'step' : undefined}
              >
                {content}
              </button>
            ) : (
              <span
                className={`step-item static ${status} ${lockedReason ? 'locked' : ''}`}
                aria-current={status === 'active' ? 'step' : undefined}
                aria-disabled={lockedReason ? 'true' : undefined}
                title={lockedReason ?? undefined}
              >
                {content}
              </span>
            )}
            {idx < STEPS.length - 1 && <div className="step-connector" aria-hidden="true" />}
          </div>
        );
      })}
    </nav>
  );
}
