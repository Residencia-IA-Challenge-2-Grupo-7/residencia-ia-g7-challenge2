import { useEffect, useState } from 'react';

interface ConfettiPiece {
  id: number;
  left: number;
  delay: number;
  duration: number;
  color: string;
  rotation: number;
  size: number;
}

const COLORS = ['#6366F1', '#14B8A6', '#F97316', '#FACC15', '#EC4899', '#38BDF8'];

const PIECES: ConfettiPiece[] = Array.from({ length: 32 }, (_, idx) => ({
  id: idx,
  left: ((idx * 31 + 7) % 96) + 2,
  delay: (idx % 8) * 0.08,
  duration: 2.1 + (idx % 5) * 0.28,
  color: COLORS[idx % COLORS.length],
  rotation: (idx * 47) % 360,
  size: 7 + (idx % 4) * 2,
}));

export function ConfettiBurst() {
  const [visible, setVisible] = useState(true);

  useEffect(() => {
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      setVisible(false);
      return;
    }
    const timer = window.setTimeout(() => setVisible(false), 3600);
    return () => window.clearTimeout(timer);
  }, []);

  if (!visible) return null;

  return (
    <div className="confetti-layer" aria-hidden="true">
      {PIECES.map((p) => (
        <span
          key={p.id}
          className="confetti-piece"
          style={{
            left: `${p.left}%`,
            width: `${p.size}px`,
            height: `${Math.round(p.size * 0.55)}px`,
            backgroundColor: p.color,
            animationDelay: `${p.delay}s`,
            animationDuration: `${p.duration}s`,
            transform: `rotate(${p.rotation}deg)`,
          }}
        />
      ))}
    </div>
  );
}
