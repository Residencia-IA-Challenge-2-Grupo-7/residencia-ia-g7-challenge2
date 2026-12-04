import type { AppRoute } from '../types/role';

interface StepperProps {
  activeStep: 1 | 2 | 3 | 4;
  onNavigate: (route: AppRoute) => void;
  inline?: boolean;
}

const STEPS: Array<{
  step: 1 | 2 | 3 | 4;
  label: string;
  route: AppRoute;
  clickable: boolean;
}> = [
  { step: 1, label: 'Sala criada', route: '/', clickable: false },
  { step: 2, label: 'Meus dados', route: '/meus-dados', clickable: true },
  { step: 3, label: 'Votação', route: '/votacao', clickable: true },
  { step: 4, label: 'Resultado', route: '/resultado', clickable: true },
];

export function Stepper({ activeStep, onNavigate, inline = false }: StepperProps) {
  return (
    <nav
      className={inline ? 'stepper-inline' : 'stepper-card'}
      aria-label="Etapas do rolê"
    >
      {STEPS.map((item, idx) => {
        const status =
          item.step < activeStep ? 'done' : item.step === activeStep ? 'active' : 'pending';
        const content = (
          <>
            <span className="step-num">{status === 'done' ? '✓' : item.step}</span>
            <span className="step-label">{item.label}</span>
          </>
        );

        return (
          <div key={item.step} style={{ display: 'contents' }}>
            {item.clickable ? (
              <button
                type="button"
                className={`step-item ${status}`}
                onClick={() => onNavigate(item.route)}
                aria-current={status === 'active' ? 'step' : undefined}
              >
                {content}
              </button>
            ) : (
              <span
                className={`step-item static ${status}`}
                aria-current={status === 'active' ? 'step' : undefined}
              >
                {content}
              </span>
            )}
            {idx < STEPS.length - 1 && <div className="step-connector" />}
          </div>
        );
      })}
    </nav>
  );
}
