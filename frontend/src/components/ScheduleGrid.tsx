import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { TimePeriod } from '../types/role';

const DAYS = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'] as const;
const API_DAYS = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo'] as const;

const PERIODS: Record<TimePeriod, { label: string; hours: string; startHour: number }> = {
  morning: { label: 'Manhã', hours: '(06h–12h)', startHour: 6 },
  afternoon: { label: 'Tarde', hours: '(12h–18h)', startHour: 12 },
  night: { label: 'Noite', hours: '(18h–00h)', startHour: 18 },
};

// Atalhos rápidos de 1 clique (H7 — flexibilidade e eficiência + Lei de Fitts no mobile)
const QUICK_PRESETS: ReadonlyArray<{
  id: string;
  label: string;
  period: TimePeriod;
  slots: string[];
}> = [
  {
    id: 'sex-noite',
    label: 'Sex noite (19h–23h)',
    period: 'night',
    slots: Array.from({ length: 8 }, (_, i) => `4-${38 + i}`),
  },
  {
    id: 'sab-tarde',
    label: 'Sáb tarde (14h–18h)',
    period: 'afternoon',
    slots: Array.from({ length: 8 }, (_, i) => `5-${28 + i}`),
  },
  {
    id: 'sab-noite',
    label: 'Sáb noite (19h–23h)',
    period: 'night',
    slots: Array.from({ length: 8 }, (_, i) => `5-${38 + i}`),
  },
  {
    id: 'dom-tarde',
    label: 'Dom tarde (14h–18h)',
    period: 'afternoon',
    slots: Array.from({ length: 8 }, (_, i) => `6-${28 + i}`),
  },
];

function formatGlobalSlot(slotIdx: number): string {
  const totalMins = slotIdx * 30;
  const hh = String(Math.floor(totalMins / 60)).padStart(2, '0');
  const mm = totalMins % 60 === 0 ? '00' : '30';
  return `${hh}h${mm}`;
}

/** Só para exibição: o fim do dia aparece como 00h, nunca 24h. O texto que vai para a API segue com 24h00. */
function formatGlobalSlotExibicao(slotIdx: number): string {
  return slotIdx >= 48 ? '00h00' : formatGlobalSlot(slotIdx);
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
          ranges.push(`${formatGlobalSlotExibicao(start)}–${formatGlobalSlotExibicao(prev + 1)}`);
          start = slots[i];
          prev = slots[i];
        }
      }
      ranges.push(`${formatGlobalSlotExibicao(start)}–${formatGlobalSlotExibicao(prev + 1)}`);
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

function normalizePt(raw: string): string {
  return raw
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/\be\s+meia\b/g, ':30')
    .replace(/\bmeia[- ]noite\b/g, '24h')
    .replace(/\bmeio[- ]dia\b/g, '12h');
}

function toMins(hhStr: string, mmStr?: string, hasNightHint = false): number {
  let h = Number(hhStr);
  const m = mmStr ? Number(mmStr) : 0;
  if (hasNightHint && h >= 1 && h < 12) h += 12;
  if (h > 24) h = 24;
  return h * 60 + Math.min(59, m);
}

export function parseVoiceHorariosToSlots(texto: string): {
  slots: string[];
  suggestedPeriod?: TimePeriod;
} {
  const norm = normalizePt(texto || '');
  if (!norm.trim()) return { slots: [] };

  const todayIdx = (new Date().getDay() + 6) % 7;
  const dayPatterns: Array<[RegExp, number]> = [
    [/\b(?:segunda|seg)(?:-?feira)?\b/, 0],
    [/\b(?:terca|ter)(?:-?feira)?\b/, 1],
    [/\b(?:quarta|qua)(?:-?feira)?\b/, 2],
    [/\b(?:quinta|qui)(?:-?feira)?\b/, 3],
    [/\b(?:sexta|sex)(?:-?feira)?\b/, 4],
    [/\b(?:sabado|sab)\b/, 5],
    [/\b(?:domingo|dom)\b/, 6],
    [/\bhoje\b/, todayIdx],
    [/\bamanha\b/, (todayIdx + 1) % 7],
  ];

  const clauses = norm.split(/[,;.]|\bou\b/).map((c) => c.trim()).filter(Boolean);
  const slotSet = new Set<string>();
  let lastDays: number[] = [todayIdx];
  let firstSlot: number | null = null;

  for (const clause of clauses) {
    const foundDays: number[] = [];
    for (const [rx, idx] of dayPatterns) {
      if (rx.test(clause) && !foundDays.includes(idx)) foundDays.push(idx);
    }
    if (/\bfim de semana\b|\bfds\b/.test(clause)) {
      for (const idx of [5, 6]) {
        if (!foundDays.includes(idx)) foundDays.push(idx);
      }
    }
    const days = foundDays.length > 0 ? foundDays : lastDays;
    lastDays = days;

    const nightHint = /\bnoite\b/.test(clause);
    const afternoonHint = /\btarde\b/.test(clause);
    let startM: number | null = null;
    let endM: number | null = null;

    const rangeMatch = clause.match(
      /(?:das|de|entre)?\s*(\d{1,2})(?:[:h](\d{2}))?\s*(?:h|hs|horas)?\s*(?:as|a|ate|e|-|–)\s*(\d{1,2})(?:[:h](\d{2}))?/,
    );
    if (rangeMatch) {
      startM = toMins(rangeMatch[1], rangeMatch[2], nightHint || afternoonHint);
      endM = toMins(rangeMatch[3], rangeMatch[4], nightHint || afternoonHint || startM >= 12 * 60);
      if (endM <= startM && endM <= 12 * 60) endM += 12 * 60;
      if (endM <= startM) endM = startM + 180;
    } else {
      const afterMatch = clause.match(/(?:depois\s+das|a\s+partir\s+das|apos\s+as)\s*(\d{1,2})(?:[:h](\d{2}))?/);
      const untilMatch = clause.match(/(?:ate\s+as|ate)\s*(\d{1,2})(?:[:h](\d{2}))?/);
      const singleMatch = clause.match(/\b(?:as|das)\s*(\d{1,2})(?:[:h](\d{2}))?/);

      if (afterMatch) {
        startM = toMins(afterMatch[1], afterMatch[2], nightHint || afternoonHint);
        if (!nightHint && !afternoonHint && startM < 12 * 60 && startM >= 6 * 60) {
          // heurística: "depois das 7" geralmente é 19h se não falou manhã
          if (startM <= 11 * 60 && !/\bmanha\b/.test(clause)) startM += 12 * 60;
        }
        endM = 24 * 60;
      } else if (untilMatch) {
        endM = toMins(untilMatch[1], untilMatch[2], nightHint || afternoonHint);
        startM = endM >= 18 * 60 ? 18 * 60 : endM >= 12 * 60 ? 12 * 60 : 8 * 60;
      } else if (singleMatch) {
        startM = toMins(singleMatch[1], singleMatch[2], nightHint || afternoonHint);
        endM = Math.min(24 * 60, startM + 180);
      } else if (/\bmanha\b/.test(clause)) {
        startM = 8 * 60;
        endM = 12 * 60;
      } else if (/\balmoco\b/.test(clause)) {
        startM = 12 * 60;
        endM = 15 * 60;
      } else if (/\btarde\b/.test(clause)) {
        startM = 13 * 60;
        endM = 18 * 60;
      } else if (/\bnoite\b/.test(clause)) {
        startM = 19 * 60;
        endM = 23 * 60 + 30;
      }
    }

    if (startM !== null && endM !== null) {
      const sSlot = Math.max(12, Math.floor(startM / 30));
      const eSlot = Math.min(47, Math.max(sSlot, Math.ceil(endM / 30) - 1));
      if (firstSlot === null) firstSlot = sSlot;
      for (const d of days) {
        for (let s = sSlot; s <= eSlot; s++) {
          slotSet.add(`${d}-${s}`);
        }
      }
    }
  }

  let suggestedPeriod: TimePeriod | undefined;
  if (firstSlot !== null) {
    suggestedPeriod = firstSlot < 24 ? 'morning' : firstSlot < 36 ? 'afternoon' : 'night';
  }
  return { slots: Array.from(slotSet), suggestedPeriod };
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

  useEffect(() => {
    if (!voiceText.trim()) return;
    const { suggestedPeriod } = parseVoiceHorariosToSlots(voiceText);
    if (suggestedPeriod) setPeriod(suggestedPeriod);
  }, [voiceText]);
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

  const countsByPeriod = useMemo<Record<TimePeriod, number>>(() => {
    const counts: Record<TimePeriod, number> = { morning: 0, afternoon: 0, night: 0 };
    for (const key of selectedSlots) {
      const slotNum = Number(key.split('-')[1]);
      if (Number.isNaN(slotNum)) continue;
      if (slotNum >= 12 && slotNum < 24) counts.morning += 1;
      else if (slotNum >= 24 && slotNum < 36) counts.afternoon += 1;
      else if (slotNum >= 36 && slotNum < 48) counts.night += 1;
    }
    return counts;
  }, [selectedSlots]);

  const togglePreset = (preset: (typeof QUICK_PRESETS)[number]) => {
    const allSelected = preset.slots.every((s) => selectedSet.has(s));
    const next = new Set(selectedSlots);
    if (allSelected) {
      for (const s of preset.slots) next.delete(s);
    } else {
      for (const s of preset.slots) next.add(s);
      setPeriod(preset.period);
    }
    onChangeSlots(Array.from(next));
  };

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

  const handleSlotKeyToggle = (col: number, gSlot: number) => {
    const key = `${col}-${gSlot}`;
    const next = new Set(selectedSlots);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    onChangeSlots(Array.from(next));
  };

  return (
    <div className="cal-col">
      <div className="field" style={{ flex: 1, minHeight: 0 }}>
        <label>
          4. Horários que consigo{' '}
          <span className="hint">(clique e arraste nos quadrados · 30 min)</span>
        </label>
        {voiceAvailable && onToggleVoice && (
          <p className="hint voice-field-hint" id="horarios-voz-hint">
            ou dite com o microfone
          </p>
        )}

        <div className="cal-box">
          <div className="quick-slot-presets" role="group" aria-label="Atalhos rápidos de horário">
            <span className="quick-presets-label">Atalhos:</span>
            {QUICK_PRESETS.map((preset) => {
              const active = preset.slots.every((s) => selectedSet.has(s));
              return (
                <button
                  key={preset.id}
                  type="button"
                  aria-pressed={active}
                  className={`quick-preset-chip ${active ? 'selected' : ''}`}
                  onClick={() => togglePreset(preset)}
                >
                  {active ? '✓ ' : '+ '}
                  {preset.label}
                </button>
              );
            })}
          </div>

          <div className="cal-toolbar">
            <div className="period-tabs" role="group" aria-label="Período do dia">
              {(Object.keys(PERIODS) as TimePeriod[]).map((key) => {
                const count = countsByPeriod[key];
                return (
                  <button
                    key={key}
                    type="button"
                    aria-pressed={period === key}
                    className={`period-btn ${period === key ? 'active' : ''}`}
                    onClick={() => setPeriod(key)}
                  >
                    {PERIODS[key].label}{' '}
                    <span className="period-hours">{PERIODS[key].hours}</span>
                    {count > 0 && (
                      <span
                        className="period-count"
                        aria-label={`${count} blocos marcados`}
                      >
                        {count}
                      </span>
                    )}
                  </button>
                );
              })}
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
                  className={`btn-compact btn-voice ${voiceRecording ? 'is-recording' : ''}`}
                  disabled={voiceBusy}
                  onClick={onToggleVoice}
                  title="Falar seus dias e horários por áudio"
                  aria-label={
                    voiceBusy
                      ? 'Lendo voz, aguarde'
                      : voiceRecording
                        ? 'Parar gravação e encerrar horários por voz'
                        : 'Falar seus dias e horários por áudio'
                  }
                  aria-pressed={voiceRecording}
                  aria-describedby="horarios-voz-hint"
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
                    {r % 2 === 0 ? formatGlobalSlotExibicao(gSlot) : ''}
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
                        aria-label={`${day} ${formatGlobalSlotExibicao(gSlot)}`}
                        aria-pressed={isSelected}
                        className={`cal-slot ${isSelected ? 'selected' : ''}`}
                        onPointerDown={(e) => {
                          e.preventDefault();
                          handleSlotPointerDown(r, c, gSlot);
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            handleSlotKeyToggle(c, gSlot);
                          }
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
