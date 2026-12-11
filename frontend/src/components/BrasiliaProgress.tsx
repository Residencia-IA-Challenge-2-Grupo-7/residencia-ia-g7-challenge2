interface BrasiliaProgressProps {
  title: string;
  label: string;
  percentage: number;
  stickToBottom?: boolean;
}

export function BrasiliaProgress({
  title,
  label,
  percentage,
  stickToBottom = false,
}: BrasiliaProgressProps) {
  const clamped = Math.max(0, Math.min(100, percentage));

  return (
    <div
      className="vote-status-card"
      style={stickToBottom ? { marginTop: 'auto' } : undefined}
    >
      <div className="vote-status-top">
        <span>{title}</span>
        <strong>{label}</strong>
      </div>
      <div className="road-track">
        <div className="road-bar">
          <div className="road-fill" style={{ width: `${clamped}%` }} />
        </div>
        <img
          src="/assets/logos/carro_lateral_160.png"
          alt=""
          aria-hidden="true"
          className="road-car"
          style={{ left: `calc(${clamped}% - 22px)` }}
        />
      </div>
    </div>
  );
}
