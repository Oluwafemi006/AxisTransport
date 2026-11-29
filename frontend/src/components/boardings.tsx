"use client";

import { useCallback, useEffect, useState } from "react";

import { apiFetch, formatDate } from "@/lib/api";
import { phoneHref } from "@/lib/portal-rules";
import { Loading, SectionHeading, useActionFeedback } from "./ui";

type Row = { booking: number; reference: string; names: string[]; phone: string; departure_at: string; direction: string; destination: string; contacted: boolean; emergency_contact: string };
type Payload = { date: string; cities: Array<{ city: string; bookings: Row[] }> };

// Montées de demain hors du départ du bus : l'agence appelle chaque client pour convenir du lieu.
export function BoardingsToConfirm() {
  const feedback = useActionFeedback();
  const [data, setData] = useState<Payload | null>(null);
  const [error, setError] = useState("");
  const [edits, setEdits] = useState<Record<number, string>>({});
  const load = useCallback(async () => {
    try { setData(await apiFetch<Payload>("/staff/boardings/")); setError(""); }
    catch { setError("La liste n’a pas pu être chargée. Réessayez."); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function post(row: Row, path: string, body: unknown, done: string) {
    try {
      await apiFetch(`/staff/boardings/${row.booking}/${path}/`, { method: "POST", body: JSON.stringify(body) });
      feedback.success(done);
      await load();
    } catch (reason) { feedback.failure(reason, "Non enregistré."); }
  }

  return (
    <section className="card mt-5 min-w-0">
      <SectionHeading eyebrow="Voyages de demain" title="Montées à confirmer" />
      <button className="secondary-button mb-3" onClick={() => void load()}>Actualiser</button>
      {error ? <p role="alert">{error}</p> : data === null ? <Loading /> : data.cities.length === 0 ? <p className="text-sm text-slate-500">Aucune montée intermédiaire demain.</p> : data.cities.map((group) => (
        <div key={group.city} className="mb-4">
          <h3 className="font-bold">{group.city} ({group.bookings.length})</h3>
          <ul className="space-y-3">
            {group.bookings.map((row) => (
              <li key={row.booking} className="rounded-lg border border-slate-200 p-3 text-sm">
                <p className="font-semibold">{row.names.join(", ")}</p>
                <p>{formatDate(row.departure_at)} · {row.direction} · descend à {row.destination}</p>
                {row.phone ? <a className="text-button" href={phoneHref(row.phone) ?? undefined}>{row.phone}</a> : <p>Téléphone : À renseigner</p>}
                <label className="mt-2 flex items-center gap-2"><input type="checkbox" checked={row.contacted} onChange={(e) => void post(row, "contacted", { contacted: e.target.checked }, "Enregistré.")} />Client contacté</label>
                <div className="mt-2 flex flex-wrap gap-2">
                  <input className="field min-w-0 flex-1" type="tel" aria-label={`Contact d’urgence ${row.reference}`} placeholder="Contact d’urgence" value={edits[row.booking] ?? row.emergency_contact} onChange={(e) => setEdits({ ...edits, [row.booking]: e.target.value })} />
                  <button className="secondary-button" onClick={() => void post(row, "emergency-contact", { emergency_contact: edits[row.booking] ?? row.emergency_contact }, "Contact d’urgence enregistré.")}>Enregistrer</button>
                </div>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}
