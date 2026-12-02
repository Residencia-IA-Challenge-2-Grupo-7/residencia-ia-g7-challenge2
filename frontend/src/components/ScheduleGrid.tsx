import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { TimePeriod } from '../types/role';

const DAYS = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'] as const;
const API_DAYS = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo'] as const;

const PERIODS: Record<TimePeriod, { label: string; buttonLabel: string; startHour: number }> = {
  morning: { label: 'Manhã', buttonLabel: 'Manhã (06h–12h)', startHour: 6 },
  afternoon: { label: 'Tarde', buttonLabel: 'Tarde (12h–18h)', startHour: 12 },
  night: { label: 'Noite', buttonLabel: 'Noite (18h–00h)', startHour: 18 },
};

function formatGlobalSlot(slotIdx: number): string {
  const totalMins = slotIdx * 30;
  const hh = String(Math.floor(totalMins / 60)).padStart(2, '0');
  const mm = totalMins % 60 === 0 ? '00' : '30';
  return `${hh}h${mm}`;
}

export function summarizeSelectedSlots(selected: string[]): string {
  const set = new Set(selected);
  const byDay: string[] = [];

  for (let d = 0; d < 7; d++) {
    const slots: number[] = [];
    for (let s = 0; s < 48; s++) {
      if (set.has(`${d}-${s}`)) slots.push(s);
    }
    if (slots.length > 0) {
      const ranges: string[] = [];
      let start = slots[0];
      let prev = slots[0];
      for (let i = 1; i < slots.length; i++) {
        if (slots[i] === prev + 1) {
          prev = slots[i];
        } else {
          ranges.push(`${formatGlobalSlot(start)}–${formatGlobalSlot(prev + 1)}`);
          start = slots[i];
          prev = slots[i];
        }
      }
      ranges.push(`${formatGlobalSlot(start)}–${formatGlobalSlot(prev + 1)}`);
      byDay.push(`${DAYS[d]} ${ranges.join(', ')}`);
    }
  }

  return byDay.length > 0 ? byDay.join(' · ') : 'Nenhum horário selecionado ainda';
}

export function slotsToApiHorarios(selected: string[]): string {
  const set = new Set(selected);
  const parts: string[] = [];
  const now = new Date();
  const todayGridIdx = (now.getDay() + 6) % 7; // Mon=0 .. Sun=6
  const nowMins = now.getHours() * 60 + now.getMinutes();

  for (let d = 0; d < 7; d++) {
    const slots: number[] = [];
    for (let s = 0; s < 48; s++) {
      if (set.has(`${d}-${s}`)) slots.push(s);
    }
    if (slots.length === 0) continue;

    let start = slots[0];
    let prev = slots[0];
    const ranges: Array<[number, number]> = [];
    for (let i = 1; i < slots.length; i++) {
      if (slots[i] === prev + 1) {
        prev = slots[i];
      } else {
        ranges.push([start, prev + 1]);
        start = slots[i];
        prev = slots[i];
      }
    }
    ranges.push([start, prev + 1]);

    const baseDay = API_DAYS[d];
    for (const [sIni, sFim] of ranges) {
      let dayExpr: string = baseDay;
      if (d === todayGridIdx) {
        dayExpr = sIni * 30 > nowMins ? 'hoje' : `${baseDay} que vem`;
      }
      parts.push(`${dayExpr} das ${formatGlobalSlot(sIni)} às ${formatGlobalSlot(sFim)}`);
    }
  }

  return parts.join(', ');
}

interface ScheduleGridProps {
  selectedSlots: string[];
  onChangeSlots: (slots: string[]) => void;
  onCleared?: () => void;
  voiceAvailable?: boolean;
  voiceRecording?: boolean;
  voiceBusy?: boolean;
  onToggleVoice?: () => void;
  voiceText?: string;
  onChangeVoiceText?: (next: string) => void;
  pendingQuestion?: string;
}

export function ScheduleGrid({
  selectedSlots,
  onChangeSlots,
  onCleared,
  voiceAvailable = false,
  voiceRecording = false,
  voiceBusy = false,
  onToggleVoice,
  voiceText = '',
  onChangeVoiceText,
  pendingQuestion,
}: ScheduleGridProps) {
  const [period, setPeriod] = useState<TimePeriod>('night');
  const dragStateRef = useRef<{
    anchorRow: number;
    anchorCol: number;
    selectMode: boolean;
    snapshot: Set<string>;
    baseSlot: number;
  } | null>(null);

  const selectedSet = useMemo(() => new Set(selectedSlots), [selectedSlots]);
  const summaryText = useMemo(() => summarizeSelectedSlots(selectedSlots), [selectedSlots]);
  const baseSlot = PERIODS[period].startHour * 2;

  const applyRectSelection = useCallback(
    (targetRow: number, targetCol: number) => {
      const drag = dragStateRef.current;
      if (!drag) return;

      const next = new Set(drag.snapshot);
      const rMin = Math.min(drag.anchorRow, targetRow);
      const rMax = Math.max(drag.anchorRow, targetRow);
      const cMin = Math.min(drag.anchorCol, targetCol);
      const cMax = Math.max(drag.anchorCol, targetCol);

      for (let r = rMin; r <= rMax; r++) {
        for (let c = cMin; c <= cMax; c++) {
          const key = `${c}-${drag.baseSlot + r}`;
          if (drag.selectMode) next.add(key);
          else next.delete(key);
        }
      }

      onChangeSlots(Array.from(next));
    },
    [onChangeSlots],
  );

  useEffect(() => {
    const handlePointerMove = (e: PointerEvent) => {
      if (!dragStateRef.current) return;
      const target = document.elementFromPoint(e.clientX, e.clientY);
      const slotEl = target?.closest<HTMLElement>('[data-slot-row][data-slot-col]');
      if (!slotEl) return;
      const row = Number(slotEl.dataset.slotRow);
      const col = Number(slotEl.dataset.slotCol);
      if (!Number.isNaN(row) && !Number.isNaN(col)) {
        applyRectSelection(row, col);
      }
    };

    const handlePointerUp = () => {
      dragStateRef.current = null;
    };

    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerup', handlePointerUp);
    return () => {
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerup', handlePointerUp);
    };
  }, [applyRectSelection]);

  const handleSlotPointerDown = (row: number, col: number, gSlot: number) => {
    const key = `${col}-${gSlot}`;
    dragStateRef.current = {
      anchorRow: row,
      anchorCol: col,
      selectMode: !selectedSet.has(key),
      snapshot: new Set(selectedSlots),
      baseSlot,
    };
    applyRectSelection(row, col);
  };

  return (
    <div className="cal-col">
      <div className="field" style={{ flex: 1, minHeight: 0 }}>
        <label>
          4. Horários que consigo{' '}
          <span className="hint">(clique e arraste nos quadrados · 30 min)</span>
        </label>

        <div className="cal-box">
          <div className="cal-toolbar">
            <div className="period-tabs" role="tablist" aria-label="Período do dia">
              {(Object.keys(PERIODS) as TimePeriod[]).map((key) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={period === key}
                  className={`period-btn ${period === key ? 'active' : ''}`}
                  onClick={() => setPeriod(key)}
                >
                  {PERIODS[key].buttonLabel}
                </button>
              ))}
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <div className="cal-legend">
                <span className="legend-item">
                  <span className="legend-swatch" />
                  Livre
                </span>
                <span className="legend-item">
                  <span className="legend-swatch active" />
                  Posso
                </span>
              </div>
              <button
                type="button"
                className="btn-compact"
                onClick={() => {
                  onChangeSlots([]);
                  onChangeVoiceText?.('');
                  onCleared?.();
                }}
              >
                Limpar
              </button>
              {voiceAvailable && onToggleVoice && (
                <button
                  type="button"
                  className={`btn-compact ${voiceRecording ? 'is-recording' : ''}`}
                  disabled={voiceBusy}
                  onClick={onToggleVoice}
                  title="Falar seus dias e horários por áudio"
                >
                  {voiceBusy ? 'Lendo voz…' : voiceRecording ? '⏹ Parar' : '🎙 Falar'}
                </button>
              )}
            </div>
          </div>

          <div className="cal-grid" aria-label="Grade semanal de disponibilidade">
            <div />
            {DAYS.map((day) => (
              <div key={day} className="cal-day-head">
                {day}
              </div>
            ))}

            {Array.from({ length: 12 }, (_, r) => {
              const gSlot = baseSlot + r;
              return (
                <Fragment key={gSlot}>
                  <div className="cal-time-label">
                    {r % 2 === 0 ? formatGlobalSlot(gSlot) : ''}
                  </div>
                  {DAYS.map((day, c) => {
                    const key = `${c}-${gSlot}`;
                    const isSelected = selectedSet.has(key);
                    return (
                      <button
                        key={key}
                        type="button"
                        data-slot-row={r}
                        data-slot-col={c}
                        aria-label={`${day} ${formatGlobalSlot(gSlot)}`}
                        aria-pressed={isSelected}
                        className={`cal-slot ${isSelected ? 'selected' : ''}`}
                        onPointerDown={(e) => {
                          e.preventDefault();
                          handleSlotPointerDown(r, c, gSlot);
                        }}
                      />
                    );
                  })}
                </Fragment>
              );
            })}
          </div>

          {voiceText && onChangeVoiceText && (
            <div className="voice-inline-row">
              <span className="hint" style={{ fontWeight: 700 }}>Áudio:</span>
              <input
                type="text"
                className="text-input compact-input"
                value={voiceText}
                onChange={(e) => onChangeVoiceText(e.target.value)}
                aria-label="Texto transcrito dos horários"
              />
            </div>
          )}

          {pendingQuestion && (
            <div className="inline-feedback err" role="alert">
              ❓ {pendingQuestion}
            </div>
          )}

          <div className="cal-summary" title={voiceText || summaryText}>
            Selecionado: {voiceText ? `${voiceText}${selectedSlots.length ? ` · ${summaryText}` : ''}` : summaryText}
          </div>
        </div>
      </div>
    </div>
  );
}
