import { useState } from 'react';
import type { AppRoute, DfMapPin, HistoryEntry } from '../types/role';

interface MapAndHistoryAccordionsProps {
  showMap: boolean;
  pins?: DfMapPin[];
  defaultMapFooter?: string;
  historyItems: HistoryEntry[];
  onNavigate?: (route: AppRoute) => void;
  onPinClick?: (pin: DfMapPin) => void;
}

export function MapAndHistoryAccordions({
  showMap,
  pins = [],
  defaultMapFooter,
  historyItems,
  onNavigate,
  onPinClick,
}: MapAndHistoryAccordionsProps) {
  const [openSection, setOpenSection] = useState<'map' | 'history' | null>(
    showMap ? 'map' : null,
  );
  const [activePinId, setActivePinId] = useState<string>(pins[0]?.id ?? '');

  const activePin = pins.find((p) => p.id === activePinId) ?? pins[0];

  const toggle = (target: 'map' | 'history') => {
    setOpenSection((prev) => (prev === target ? null : target));
  };

  return (
    <div className="accordions-group">
      {showMap && (
        <section className="retractable-card">
          <button
            type="button"
            className="retractable-btn"
            aria-expanded={openSection === 'map'}
            onClick={() => toggle('map')}
          >
            <span className="retractable-title">Mapa do DF</span>
            <span className="retractable-pill">
              {openSection === 'map' ? 'Fechar aba ▴' : 'Abrir aba ▾'}
            </span>
          </button>

          {openSection === 'map' && (
            <div className="retractable-body">
              <div className="df-map-canvas" aria-label="Mapa esquemático do Plano Piloto">
                <div className="df-road h" />
                <div className="df-road v" />
                {pins.map((pin) => (
                  <button
                    key={pin.id}
                    type="button"
                    className={`map-pin-btn ${activePinId === pin.id ? 'active' : ''}`}
                    style={{ top: pin.top, left: pin.left }}
                    onClick={() => {
                      setActivePinId(pin.id);
                      onPinClick?.(pin);
                    }}
                  >
                    {pin.label}
                  </button>
                ))}
              </div>
              <div
                style={{
                  marginTop: '6px',
                  fontSize: '11.5px',
                  fontWeight: 700,
                  color: 'var(--ink)',
                }}
              >
                {defaultMapFooter ?? activePin?.infoText ?? ''}
              </div>
            </div>
          )}
        </section>
      )}

      {historyItems.length > 0 && (
        <section className="retractable-card">
          <button
            type="button"
            className="retractable-btn"
            aria-expanded={openSection === 'history'}
            onClick={() => toggle('history')}
          >
            <span className="retractable-title">Histórico de rolês</span>
            <span className="retractable-pill">
              {openSection === 'history' ? 'Fechar aba ▴' : 'Abrir aba ▾'}
            </span>
          </button>

          {openSection === 'history' && (
            <div className="retractable-body">
              <div className="history-list">
                {historyItems.map((item) =>
                  item.route && onNavigate ? (
                    <button
                      key={item.id}
                      type="button"
                      className="history-item"
                      onClick={() => onNavigate(item.route!)}
                    >
                      <strong>{item.title}</strong>
                      <span>{item.meta}</span>
                    </button>
                  ) : (
                    <div key={item.id} className="history-item">
                      <strong>{item.title}</strong>
                      <span>{item.meta}</span>
                    </div>
                  ),
                )}
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
