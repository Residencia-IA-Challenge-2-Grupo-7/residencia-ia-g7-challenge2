import type { SavedParticipantSession } from '../types/role';

interface ParticipantSwitcherProps {
  savedParticipants: SavedParticipantSession[];
  activeParticipantId?: string;
  activeParticipantName?: string;
  onSwitch: (participantId: string) => void;
  onAddNew: () => void;
}

export function ParticipantSwitcher({
  savedParticipants,
  activeParticipantId,
  activeParticipantName,
  onSwitch,
  onAddNew,
}: ParticipantSwitcherProps) {
  const list: SavedParticipantSession[] = [...savedParticipants];
  if (
    activeParticipantId &&
    activeParticipantName &&
    !list.some((p) => p.participante_id === activeParticipantId)
  ) {
    list.push({
      participante_id: activeParticipantId,
      token: '',
      nome: activeParticipantName,
    });
  }

  if (list.length === 0) return null;

  return (
    <div
      className="participant-switcher"
      role="group"
      aria-label="Alternar participante neste navegador"
    >
      <span className="switcher-label">Testando como:</span>
      {list.map((p) => {
        const isActive = p.participante_id === activeParticipantId;
        return (
          <button
            key={p.participante_id}
            type="button"
            className={`btn-compact ${isActive ? 'switcher-active' : ''}`}
            onClick={() => onSwitch(p.participante_id)}
          >
            {p.nome}
          </button>
        );
      })}
      <button type="button" className="btn-compact" onClick={onAddNew}>
        + Entrar como outro amigo
      </button>
    </div>
  );
}
