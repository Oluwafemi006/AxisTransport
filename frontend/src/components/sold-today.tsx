"use client";

import { useCallback, useEffect, useState } from "react";
import { EmptyState, Loading, Notice, type NoticeState, SectionHeading, StatusBadge, ticketTone } from "./ui";
import { apiFetch, money } from "@/lib/api";
import { soldTicketWhatsappHref } from "@/lib/portal-rules";
import type { SoldTicket } from "@/lib/types";

type DaySummary = { ticket_cash_fcfa: number; report_cash_fcfa: number; parcel_cash_fcfa: number; sold_tickets: number; parcels: number; cash_fcfa: number; mobile_money_fcfa: number; scanned_tickets: number };

// Résumé du jour de l'agent connecté : chiffres calculés par le serveur (/staff/sales/summary/), jamais ici.
export function DaySummaryCard({ refreshKey = 0 }: { refreshKey?: number }) {
  const [data, setData] = useState<DaySummary | null>(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(async () => {
    try { setData(await apiFetch<DaySummary>("/staff/sales/summary/")); setFailed(false); }
    catch { setFailed(true); }
  }, []);
  useEffect(() => { void load(); }, [load, refreshKey]);

  const tiles: [string, string][] = data ? [
    ["Billets vendus", String(data.sold_tickets)],
    ["Colis enregistrés", String(data.parcels)],
    ["Espèces à remettre", money(data.cash_fcfa)],
    ["Espèces : billets", money(data.ticket_cash_fcfa)],
    ["Espèces : reports", money(data.report_cash_fcfa)],
    ["Espèces : colis", money(data.parcel_cash_fcfa)],
    ["Billets en Mobile Money", money(data.mobile_money_fcfa)],
  ] : [];
  return (
    <section className="card mt-5">
      <SectionHeading eyebrow="Mes ventes du jour" title="Ma journée" />
      {failed ? <Notice notice={{ text: "Le résumé du jour n’a pas pu être chargé. Réessayez.", tone: "error" }} /> : data === null ? <Loading /> : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {tiles.map(([label, value]) => (
              <div key={label} className="min-w-0 rounded-lg border border-slate-200 p-3">
                <p className="text-xs text-slate-500">{label}</p>
                <p className="mt-1 text-lg font-extrabold break-words">{value}</p>
              </div>
            ))}
          </div>
          <p className="mt-3 text-sm">Espèces de la journée, calculées comme la clôture de caisse. La clôture couvre la période depuis la précédente.</p>
        </>
      )}
      <button className="secondary-button mt-3" onClick={() => void load()}>Actualiser</button>
    </section>
  );
}

// Billets vendus aujourd'hui (lecture seule) : l'agent voit ses ventes, l'administrateur toutes (décidé par le serveur).
export function SoldToday({ refreshKey = 0 }: { refreshKey?: number }) {
  const [rows, setRows] = useState<SoldTicket[] | null>(null);
  const [notice, setNotice] = useState<NoticeState>(null);

  const load = useCallback(async () => {
    try {
      setRows(await apiFetch<SoldTicket[]>("/staff/sales/today/"));
      setNotice(null);
    } catch {
      setRows([]);
      setNotice({ text: "La liste des billets vendus n’a pas pu être chargée. Réessayez.", tone: "error" });
    }
  }, []);

  useEffect(() => { void load(); }, [load, refreshKey]);

  const origin = typeof window === "undefined" ? "" : window.location.origin;
  return (
    <section className="card mt-5">
      <SectionHeading eyebrow="Lecture seule" title="Billets vendus aujourd’hui" />
      <button className="secondary-button mb-3" onClick={() => void load()}>Actualiser</button>
      {rows === null ? <Loading /> : rows.length === 0 ? <EmptyState title="Aucun billet vendu" text="Les billets vendus aujourd’hui apparaîtront ici." /> : (
        <ul className="space-y-2">
          {rows.map((row) => {
            const link = row.public_url || `${origin}/t/${encodeURIComponent(row.reference)}`;
            return (
              <li key={row.id} className="rounded-lg border border-slate-200 p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="min-w-0 flex-1 font-semibold break-all">{row.reference}</p>
                  <StatusBadge tone={ticketTone(row.status)}>{row.status_display}</StatusBadge>
                </div>
                <p className="mt-1">{row.route} · Siège {row.seat} · {row.passenger_name}</p>
                <p className="text-slate-500">
                  {money(row.amount_fcfa)} · vendu à {new Date(row.sold_at).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", timeZone: "Africa/Porto-Novo" })}
                  {row.sold_by_name ? ` · ${row.sold_by_name}` : ""}
                </p>
                <div className="mt-2 flex flex-wrap gap-2">
                  <a className="secondary-button" href={link} target="_blank" rel="noreferrer">Ouvrir le billet</a>
                  <a className="primary-button" href={soldTicketWhatsappHref(row, link)} target="_blank" rel="noopener noreferrer">Envoyer par WhatsApp</a>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      <Notice notice={notice} />
    </section>
  );
}
