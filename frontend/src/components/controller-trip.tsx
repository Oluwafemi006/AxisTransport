"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch, formatDate } from "@/lib/api";
import { actionErrorText, beninDateKey } from "@/lib/portal-rules";
import { EmptyState, Loading, Notice, type NoticeState, SectionHeading, StatusBadge } from "./ui";

type Stop = { id: number; name: string };
type OptionTrip = { id: number; departure_at: string; route_detail: { label: string; stops?: Stop[] }; arrivals?: number[] };

// Trajet en cours (contrôleur, comme l'application) : arrêts du bus et confirmation d'arrivée.
// Le serveur refuse avant l'heure de départ et hors du jour du voyage ; l'arrivée au terminus termine le voyage.
export function ControllerTrip() {
  const [trips, setTrips] = useState<OptionTrip[] | null>(null);
  const [notice, setNotice] = useState<NoticeState>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const payload = await apiFetch<{ trips: OptionTrip[] }>("/staff/sales/options/");
      setTrips([...(payload.trips || [])].sort((a, b) => a.departure_at.localeCompare(b.departure_at)));
    } catch (reason) { setTrips([]); setNotice({ text: actionErrorText(reason, "Le trajet n’a pas pu être chargé."), tone: "error" }); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  if (trips === null) return <Loading />;
  const today = beninDateKey();
  const trip = trips.find((row) => beninDateKey(new Date(row.departure_at)) === today) ?? trips[0];
  if (!trip) return <EmptyState title="Aucun départ" text="Aucun départ aujourd’hui ni demain." />;
  const stops = trip.route_detail.stops ?? [];
  const arrived = new Set(trip.arrivals ?? []);
  const next = stops.slice(1).find((stop) => !arrived.has(stop.id)) ?? null;
  const last = stops.at(-1) ?? null;
  const isToday = beninDateKey(new Date(trip.departure_at)) === today;

  async function confirm(stop: Stop) {
    if (busy) return;
    const final = stop.id === last?.id;
    const question = final
      ? `Terminer le voyage ? Confirmer l’arrivée finale à ${stop.name} termine ce voyage : plus aucune vente ni contrôle.`
      : `Confirmer l’arrivée du bus à ${stop.name} ?`;
    if (!window.confirm(question)) return;
    setBusy(true); setNotice(null);
    try {
      const result = await apiFetch<{ stop: string; warning?: string }>("/staff/sales/arrival/", { method: "POST", body: JSON.stringify({ trip: trip.id, stop: stop.id }) });
      setNotice({ text: result.warning || `Arrivée à ${result.stop} confirmée.`, tone: result.warning ? "info" : "ok" });
      await load();
    } catch (reason) { setNotice({ text: actionErrorText(reason, "L’arrivée n’a pas été enregistrée."), tone: "error" }); }
    finally { setBusy(false); }
  }

  return (
    <section className="card min-w-0">
      <SectionHeading eyebrow={isToday ? "Aujourd’hui" : "Prochain départ"} title={trip.route_detail.label} />
      <p className="text-sm text-slate-600">Départ : <b>{formatDate(trip.departure_at)}</b></p>
      <ol className="mt-4 grid gap-2">
        {stops.map((stop, index) => (
          <li key={stop.id} className="flex min-w-0 items-center justify-between gap-3 rounded-[12px] border border-[var(--line)] px-3 py-2">
            <span className="min-w-0 break-words font-semibold">{stop.name}</span>
            {index === 0 ? <StatusBadge tone="grey">Départ</StatusBadge>
              : arrived.has(stop.id) ? <StatusBadge tone="green">Arrivé</StatusBadge>
              : stop.id === next?.id ? <StatusBadge tone="amber">Prochain arrêt</StatusBadge>
              : <StatusBadge tone="blue">À venir</StatusBadge>}
          </li>
        ))}
      </ol>
      <Notice notice={notice} className="mt-4" />
      {next ? (
        <div className="mt-4 grid gap-2">
          <button type="button" className="primary-button" disabled={busy} onClick={() => void confirm(next)}>{busy ? "Patientez…" : `Confirmer l’arrivée à ${next.name}`}</button>
          {last && next.id !== last.id && <button type="button" className="secondary-button" disabled={busy} onClick={() => void confirm(last)}>Arrivée finale à {last.name}</button>}
          <p className="text-xs text-slate-500">À confirmer seulement quand le bus est arrivé. Avant l’heure de départ, le serveur refuse.</p>
        </div>
      ) : <p className="mt-4 font-semibold text-[var(--navy)]">Voyage terminé.</p>}
    </section>
  );
}
