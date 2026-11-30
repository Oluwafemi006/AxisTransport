"use client";

import { SelectField } from "./select-field";
import { DateField } from "./date-field";
import { type ListPeriod } from "@/lib/portal-rules";

// Sélecteur commun aux listes Billets, Colis et Locations (heure du Bénin, filtré par le serveur).
export function PeriodFilter({ value, onChange, statuses, status, onStatus }: {
  value: ListPeriod;
  onChange: (next: ListPeriod) => void;
  statuses: Array<[string, string]>;
  status: string;
  onStatus: (next: string) => void;
}) {
  return (
    <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4 lg:items-end">
      <label className="block"><span className="field-label">Jours</span>
        <SelectField className="field" value={value.mode} onChange={(e) => onChange({ ...value, mode: e.target.value as ListPeriod["mode"] })}>
          <option value="day">Un jour</option>
          <option value="period">Une période</option>
          <option value="all">Tous les jours</option>
        </SelectField>
      </label>
      {value.mode === "day" && (
        <label className="block"><span className="field-label">Jour</span>
          <DateField label="Jour" value={value.day} onChange={(next) => onChange({ ...value, day: next })} clearable />
        </label>
      )}
      {value.mode === "period" && (
        <>
          <label className="block"><span className="field-label">Du</span>
            <DateField label="Du" value={value.start} onChange={(next) => onChange({ ...value, start: next })} clearable />
          </label>
          <label className="block"><span className="field-label">Au</span>
            <DateField label="Au" value={value.end} onChange={(next) => onChange({ ...value, end: next })} clearable />
          </label>
        </>
      )}
      <label className="block"><span className="field-label">Statut</span>
        <SelectField className="field" value={status} onChange={(e) => onStatus(e.target.value)}>
          <option value="">Tous les statuts</option>
          {statuses.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </SelectField>
      </label>
    </div>
  );
}
