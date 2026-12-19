"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { DateField } from "./date-field";
import { EmptyState, Loading, Notice, type NoticeState, SectionHeading, StatusBadge, ticketTone } from "./ui";
import { apiFetch, money } from "@/lib/api";
import { actionErrorText, beninDateKey, formatDayKey } from "@/lib/portal-rules";
import { soldTicketWhatsappHref } from "@/lib/portal-rules";
import type { SoldTicket } from "@/lib/types";

// Jour affiché (faire le point sur un jour passé) : aujourd'hui au Bénin par défaut ; le serveur refuse le futur.
let pickerCount = 0;

function DayPicker({ day, onChange }: { day: string; onChange: (day: string) => void }) {
  const today = beninDateKey();
  const [id] = useState(() => `jour-${(pickerCount += 1)}`);
  return (
    <div className="mb-3 max-w-64">
      <span className="field-label">Jour</span>
      {/* Calendrier du site (règle du projet) ; jamais un jour futur. */}
      <DateField id={id} label="Jour" value={day} max={today} onChange={(value) => onChange(value || today)} />
    </div>
  );
}

function dayQuery(day: string) {
  return day && day !== beninDateKey() ? `?date=${encodeURIComponent(day)}` : "";
}

function dayLabel(day: string) {
  return day === beninDateKey() ? "aujourd’hui" : `le ${formatDayKey(day, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}`;
}

// Prévient « Ma journée » qu'une vente a changé (annulation), pour recalculer les espèces à remettre.
const SALES_CHANGED = "axis-sales-changed";

type DaySummary = { ticket_cash_fcfa: number; report_cash_fcfa: number; parcel_cash_fcfa: number; sold_tickets: number; parcels: number; cash_fcfa: number; mobile_money_fcfa: number; scanned_tickets: number };

// Résumé du jour de l'agent connecté : chiffres calculés par le serveur (/staff/sales/summary/), jamais ici.
export function DaySummaryCard({ refreshKey = 0 }: { refreshKey?: number }) {
  const [data, setData] = useState<DaySummary | null>(null);
  const [failed, setFailed] = useState(false);
  const [day, setDay] = useState(() => beninDateKey());
  const load = useCallback(async () => {
    try { setData(await apiFetch<DaySummary>(`/staff/sales/summary/${dayQuery(day)}`)); setFailed(false); }
    catch { setFailed(true); }
  }, [day]);
  useEffect(() => { void load(); }, [load, refreshKey]);
  useEffect(() => {
    const reload = () => void load();
    window.addEventListener(SALES_CHANGED, reload);
    return () => window.removeEventListener(SALES_CHANGED, reload);
  }, [load]);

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
      <SectionHeading eyebrow={`Mes ventes ${dayLabel(day)}`} title="Ma journée" />
      <DayPicker day={day} onChange={(value) => { setData(null); setDay(value); }} />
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
          <p className="mt-3 text-sm">Espèces de ce jour, calculées comme la clôture de caisse. La clôture couvre la période depuis la précédente.</p>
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
  const [voiding, setVoiding] = useState<number | null>(null);
  const [day, setDay] = useState(() => beninDateKey());

  const load = useCallback(async () => {
    try {
      setRows(await apiFetch<SoldTicket[]>(`/staff/sales/today/${dayQuery(day)}`));
      setNotice(null);
    } catch {
      setRows([]);
      setNotice({ text: "La liste des billets vendus n’a pas pu être chargée. Réessayez.", tone: "error" });
    }
  }, [day]);

  useEffect(() => { void load(); }, [load, refreshKey]);

  // Vente faite par erreur (espèces) : billet annulé, place libérée, montant retiré des espèces à remettre.
  async function voidSale(row: SoldTicket) {
    const note = window.prompt(`Annuler le billet ${row.reference} (${row.passenger_name}) vendu par erreur ? La place sera libérée et le montant retiré de vos espèces. Indiquez le motif :`)?.trim();
    if (!note) return;
    setVoiding(row.id);
    try {
      await apiFetch("/staff/sales/void/", { method: "POST", body: JSON.stringify({ ticket: row.id, note }) });
      setNotice({ text: `Billet ${row.reference} annulé. La place est de nouveau en vente.`, tone: "ok" });
      window.dispatchEvent(new Event(SALES_CHANGED));
      await load();
    } catch (reason) {
      setNotice({ text: actionErrorText(reason, "Le billet n’a pas été annulé."), tone: "error" });
    } finally { setVoiding(null); }
  }

  const origin = typeof window === "undefined" ? "" : window.location.origin;
  return (
    <section className="card mt-5">
      <SectionHeading eyebrow="Mes ventes" title={`Billets vendus ${dayLabel(day)}`} />
      <DayPicker day={day} onChange={(value) => { setRows(null); setDay(value); }} />
      <p className="mb-3 text-sm text-slate-600">Vente faite par erreur, payée en espèces : « Annuler (erreur) » reste possible quelques minutes après la vente. Ensuite, seul l’administrateur peut l’annuler.</p>
      <button className="secondary-button mb-3" onClick={() => void load()}>Actualiser</button>
      {rows === null ? <Loading /> : rows.length === 0 ? <EmptyState title="Aucun billet vendu" text={`Aucun billet vendu ${dayLabel(day)}.`} /> : (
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
                  <b>{money(row.amount_fcfa)}{row.payment ? ` · ${row.payment}` : ""}</b> · vendu à {new Date(row.sold_at).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", timeZone: "Africa/Porto-Novo" })}
                  {row.sold_by_name ? ` · ${row.sold_by_name}` : ""}
                </p>
                <div className="mt-2 flex flex-wrap gap-2">
                  <a className="secondary-button" href={link} target="_blank" rel="noreferrer">Ouvrir le billet</a>
                  <a className="primary-button" href={soldTicketWhatsappHref(row, link)} target="_blank" rel="noopener noreferrer">Envoyer par WhatsApp</a>
                  {row.can_void && <button type="button" className="secondary-button text-red-700" disabled={voiding !== null} onClick={() => void voidSale(row)}>{voiding === row.id ? "Annulation…" : "Annuler (erreur)"}</button>}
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

type AgentPoint = DaySummary & { agent: number; agent_name: string; role: string };

// Point journalier de tous les agents (administrateur) : chiffres du serveur, un jour au choix.
export function AgentsDayPoints() {
  const [day, setDay] = useState(() => beninDateKey());
  const [rows, setRows] = useState<AgentPoint[] | null>(null);
  const [agent, setAgent] = useState<number | null>(null);
  const chosen = rows?.find((row) => row.agent === agent);
  const [failed, setFailed] = useState(false);
  const load = useCallback(async () => {
    try { setRows((await apiFetch<{ agents: AgentPoint[] }>(`/staff/sales/points/${dayQuery(day)}`)).agents); setFailed(false); }
    catch { setFailed(true); }
  }, [day]);
  useEffect(() => { void load(); }, [load]);
  const total = (key: keyof DaySummary) => (rows ?? []).reduce((sum, row) => sum + Number(row[key] || 0), 0);
  return (
    <section className="card mb-5">
      <SectionHeading eyebrow={`Point ${dayLabel(day)}`} title="Point des agents" />
      <DayPicker day={day} onChange={(value) => { setRows(null); setDay(value); }} />
      {failed ? <Notice notice={{ text: "Le point des agents n’a pas pu être chargé. Réessayez.", tone: "error" }} /> : rows === null ? <Loading /> : rows.length === 0 ? (
        <p className="text-sm text-slate-600">Aucune vente, aucun colis ni contrôle ce jour-là.</p>
      ) : (
        <div className="table-scroll">
          <table className="staff-table min-w-[640px]">
            <thead><tr><th>Agent</th><th>Billets</th><th>Colis</th><th>Espèces à remettre</th><th>Mobile Money</th><th>Scannés</th></tr></thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.agent}>
                  <td className="strong"><button type="button" className="text-button" aria-expanded={agent === row.agent} onClick={() => setAgent(agent === row.agent ? null : row.agent)}>{row.agent_name} · {agent === row.agent ? "Fermer" : "Voir le détail"}</button></td>
                  <td>{row.sold_tickets}</td>
                  <td>{row.parcels}</td>
                  <td>{money(row.cash_fcfa)}</td>
                  <td>{money(row.mobile_money_fcfa)}</td>
                  <td>{row.scanned_tickets}</td>
                </tr>
              ))}
              <tr className="font-bold">
                <td>Total</td><td>{total("sold_tickets")}</td><td>{total("parcels")}</td>
                <td>{money(total("cash_fcfa"))}</td><td>{money(total("mobile_money_fcfa"))}</td><td>{total("scanned_tickets")}</td>
              </tr>
            </tbody>
          </table>
        </div>
      )}
      {chosen && <AgentDayDetail key={`${chosen.agent}-${day}`} point={chosen} day={day} />}
      <div className="mt-3 flex flex-wrap gap-2">
        <button className="secondary-button" onClick={() => void load()}>Actualiser</button>
        {rows && rows.length > 0 && <button className="secondary-button" onClick={() => downloadPoints(day, rows)}>Télécharger (tableur)</button>}
      </div>
    </section>
  );
}

type AgentParcel = { id: number; paid: boolean; tracking_number: string; route: string; status: string; amount: number | string | null };

// Journée d'un seul agent, vue par l'administrateur : espèces par origine, Mobile Money, chaque billet et chaque colis.
function AgentDayDetail({ point, day }: { point: AgentPoint; day: string }) {
  const [tickets, setTickets] = useState<SoldTicket[] | null>(null);
  const [parcels, setParcels] = useState<AgentParcel[]>([]);
  const [failed, setFailed] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const query = `?agent=${point.agent}&date=${encodeURIComponent(day)}`;
    Promise.all([apiFetch<SoldTicket[]>(`/staff/sales/today/${query}`), apiFetch<AgentParcel[]>(`/staff/sales/parcels/${query}`)])
      .then(([sold, sent]) => { setTickets(sold); setParcels(sent); }, () => setFailed(true));
    box.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [point.agent, day]);
  return (
    <div ref={box} className="mt-4 min-w-0 scroll-mt-40 rounded-lg border border-slate-200 p-3">
      <h3 className="font-bold">{point.agent_name}, {dayLabel(day)}</h3>
      <p className="mt-1 text-sm">Espèces à remettre : <b>{money(point.cash_fcfa)}</b> (billets {money(point.ticket_cash_fcfa)}, reports {money(point.report_cash_fcfa)}, colis {money(point.parcel_cash_fcfa)})</p>
      <p className="text-sm">Billets en Mobile Money : <b>{money(point.mobile_money_fcfa)}</b></p>
      {failed ? <Notice notice={{ text: "Le détail n’a pas pu être chargé. Réessayez.", tone: "error" }} className="mt-3" /> : tickets === null ? <Loading /> : (
        <>
          <h4 className="mt-4 mb-1 text-sm font-bold">Billets ({tickets.length})</h4>
          {tickets.length === 0 ? <p className="text-sm text-slate-500">Aucun billet.</p> : (
            <ul className="divide-y divide-slate-100 text-sm">
              {tickets.map((row) => (
                <li key={row.id} className="py-2">
                  <p><a className="font-semibold underline" href={`/t/${encodeURIComponent(row.reference)}`} target="_blank" rel="noreferrer">{row.passenger_name}</a> · {row.route} · Siège {row.seat}</p>
                  <p className="text-slate-600">{money(row.amount_fcfa)} · {row.payment || "paiement non précisé"} · {row.status_display}</p>
                </li>
              ))}
            </ul>
          )}
          <h4 className="mt-4 mb-1 text-sm font-bold">Colis ({parcels.length})</h4>
          {parcels.length === 0 ? <p className="text-sm text-slate-500">Aucun colis.</p> : (
            <ul className="divide-y divide-slate-100 text-sm">
              {parcels.map((row) => (
                <li key={row.id} className="py-2">
                  <p className="break-all font-semibold">{row.paid ? row.tracking_number : "Colis non payé"}</p>
                  <p className="text-slate-600">{row.route} · {row.amount === null ? "Prix à fixer" : money(row.amount)} · {row.status}</p>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}

// Fichier CSV du point (ouvert par Excel ou Google Sheets), à envoyer chaque soir.
function downloadPoints(day: string, rows: AgentPoint[]) {
  const header = ["Agent", "Billets", "Colis", "Espèces à remettre (FCFA)", "Mobile Money (FCFA)", "Scannés"];
  const lines = rows.map((row) => [row.agent_name, row.sold_tickets, row.parcels, row.cash_fcfa, row.mobile_money_fcfa, row.scanned_tickets]);
  const cell = (value: string | number) => `"${String(value).replace(/"/g, '""')}"`;
  const csv = "\ufeff" + [header, ...lines].map((line) => line.map(cell).join(";")).join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  link.download = `point-agents-${day}.csv`;
  link.click();
  URL.revokeObjectURL(link.href);
}
