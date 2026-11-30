"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { WEEK_DAYS, addDays, addMonths, clampDay, dayAllowed, monthCells } from "@/lib/calendar";
import { beninDateKey, formatDayKey } from "@/lib/portal-rules";

type Props = { id?: string; label: string; value: string; onChange: (day: string) => void; min?: string; max?: string; clearable?: boolean };

// Champ de date commun au site : le calendrier du navigateur ne peut pas être mis aux couleurs d'Axis.
export function DateField({ id, label, value, onChange, min, max, clearable = false }: Props) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button id={id} type="button" className="field date-field" aria-haspopup="dialog" aria-label={`${label} : ${value ? formatDayKey(value, { dateStyle: "full" }) : "choisir une date"}`} onClick={() => setOpen(true)}>
        <span className={value ? undefined : "date-empty"}>{value ? formatDayKey(value, { weekday: "short", day: "numeric", month: "short", year: "numeric" }) : "Choisir une date"}</span>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="3" /><path d="M3 10h18M8 3v4M16 3v4" /></svg>
      </button>
      {/* Hors du formulaire : ni le style des champs ni le libellé parent ne s'appliquent au calendrier. */}
      {open && createPortal(<Calendar label={label} value={value} min={min} max={max} clearable={clearable} onPick={(day) => { onChange(day); setOpen(false); }} onClose={() => setOpen(false)} />, document.body)}
    </>
  );
}

function Calendar({ label, value, min, max, clearable, onPick, onClose }: Omit<Props, "id" | "onChange"> & { onPick: (day: string) => void; onClose: () => void }) {
  const today = beninDateKey();
  const [cursor, setCursor] = useState(() => clampDay(value || today, min, max));
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<Element | null>(null);

  useEffect(() => {
    trigger.current = document.activeElement;
    dialog.current?.showModal();
    dialog.current?.querySelector<HTMLElement>('[tabindex="0"]')?.focus();
    return () => (trigger.current as HTMLElement | null)?.focus();
  }, []);

  const month = cursor.slice(0, 7);
  const canPrevious = !min || month > min.slice(0, 7);
  const canNext = !max || month < max.slice(0, 7);

  function onKey(event: React.KeyboardEvent) {
    const moves: Record<string, () => string> = {
      ArrowLeft: () => addDays(cursor, -1), ArrowRight: () => addDays(cursor, 1),
      ArrowUp: () => addDays(cursor, -7), ArrowDown: () => addDays(cursor, 7),
      PageUp: () => addMonths(cursor, -1), PageDown: () => addMonths(cursor, 1),
    };
    const move = moves[event.key];
    if (!move) return;
    event.preventDefault();
    const next = clampDay(move(), min, max);
    setCursor(next);
    requestAnimationFrame(() => dialog.current?.querySelector<HTMLElement>(`[data-day="${next}"]`)?.focus());
  }

  return (
    <dialog ref={dialog} className="cal" aria-label={label} onClose={onClose} onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="cal-body">
        <p className="cal-label">{label}</p>
        <div className="cal-head">
          <button type="button" className="cal-nav" aria-label="Mois précédent" disabled={!canPrevious} onClick={() => setCursor(clampDay(addMonths(cursor, -1), min, max))}>‹</button>
          <strong aria-live="polite">{formatDayKey(cursor, { month: "long", year: "numeric" })}</strong>
          <button type="button" className="cal-nav" aria-label="Mois suivant" disabled={!canNext} onClick={() => setCursor(clampDay(addMonths(cursor, 1), min, max))}>›</button>
        </div>
        <div className="cal-grid" onKeyDown={onKey}>
          {WEEK_DAYS.map((name) => <span key={name} className="cal-week" aria-hidden="true">{name}</span>)}
          {monthCells(cursor).map((day, index) => day === null ? <span key={`vide-${index}`} /> : (
            <button key={day} type="button" data-day={day} tabIndex={day === cursor ? 0 : -1} disabled={!dayAllowed(day, min, max)}
              className={`cal-day${day === value ? " on" : ""}${day === today ? " today" : ""}`} aria-pressed={day === value}
              aria-label={formatDayKey(day, { dateStyle: "full" })} onClick={() => onPick(day)}>{Number(day.slice(8))}</button>
          ))}
        </div>
        <div className="cal-foot">
          {dayAllowed(today, min, max) && <button type="button" className="text-button" onClick={() => onPick(today)}>Aujourd’hui</button>}
          {clearable && value && <button type="button" className="text-button" onClick={() => onPick("")}>Effacer</button>}
          <button type="button" className="text-button" style={{ marginLeft: "auto" }} onClick={onClose}>Fermer</button>
        </div>
      </div>
    </dialog>
  );
}

// Jour et heure (location) : la valeur « AAAA-MM-JJTHH:MM » n'est transmise que complète.
export function DateTimeField({ id, label, value, onChange, min }: { id?: string; label: string; value: string; onChange: (next: string) => void; min?: string }) {
  const [day, setDay] = useState(value.slice(0, 10));
  const [time, setTime] = useState(value.slice(11, 16));
  useEffect(() => { if (value) { setDay(value.slice(0, 10)); setTime(value.slice(11, 16)); } }, [value]);
  const update = (nextDay: string, nextTime: string) => {
    setDay(nextDay); setTime(nextTime);
    onChange(nextDay && nextTime ? `${nextDay}T${nextTime}` : "");
  };
  return (
    <span className="date-time">
      <DateField id={id} label={label} value={day} min={min} onChange={(next) => update(next, time)} />
      <input className="field" type="time" aria-label={`${label} : heure`} value={time} onChange={(e) => update(day, e.target.value)} required />
    </span>
  );
}
