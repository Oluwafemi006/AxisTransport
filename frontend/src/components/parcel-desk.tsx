"use client";

import { ParcelShare } from "./parcel-share";
import { useStaffPrefix } from "@/lib/use-staff-prefix";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { LoginCard } from "./login-card";
import { SelectField } from "./select-field";
import { SessionExpiredDialog } from "./session-expired";
import { AccessDenied, EmptyState, Loading, Notice, type NoticeState, StaffLogin, StaffShell, StaffTitle, StatusBadge } from "./ui";
import { apiFetch, clearTokens, formatDate, getAccessToken, money } from "@/lib/api";
import { actionErrorText, parcelNumber, parcelSearchError } from "@/lib/portal-rules";
import { SESSION_EXPIRED_MESSAGE } from "@/lib/session";
import { useSessionGuard } from "@/lib/use-session";
import type { DeskParcel, User } from "@/lib/types";

const tones = { waiting: "grey", loaded: "blue", road: "amber", arrived: "green", delivered: "grey", cancelled: "red" } as const;

// Guichet : où en est un colis, et noter son chargement, son arrivée ou sa remise.
export function ParcelDesk() {
  const prefix = useStaffPrefix();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  const [expired, setExpired] = useState(false);
  useSessionGuard(() => setExpired(true));

  const load = useCallback(async () => {
    if (!getAccessToken()) { setLoading(false); return; }
    setLoading(true); setMessage("");
    try { setUser(await apiFetch<User>("/auth/me/")); }
    catch (reason) {
      setMessage(actionErrorText(reason, "Chargement impossible."));
      if ((reason as { status?: number }).status === 401) { clearTokens(); setExpired(true); }
    } finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const signedIn = () => { setExpired(false); void load(); };
  if (user && !["COUNTER", "ADMIN"].includes(user.role)) return <AccessDenied area="l’équipe du guichet" />;
  if (!user && (!getAccessToken() || !loading)) {
    return <StaffLogin error={expired ? SESSION_EXPIRED_MESSAGE : message}><LoginCard title="Interface guichet" onSuccess={signedIn} /></StaffLogin>;
  }
  return (
    <>
      {expired && <SessionExpiredDialog title="Interface guichet" onSuccess={signedIn} />}
      <StaffShell user={user}>
        <StaffTitle eyebrow="Guichet" title="Rechercher un colis" action={<a className="secondary-button" href={`${prefix}/guichet`}>Retour au guichet</a>} />
        {user ? <ParcelSearch /> : <Loading />}
      </StaffShell>
    </>
  );
}

// `canStep` : noter chargé, arrivé ou remis (guichet et admin) ; le contrôleur consulte et partage.
export function ParcelSearch({ canStep = true }: { canStep?: boolean }) {
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<DeskParcel[] | null>(null);
  const [notice, setNotice] = useState<NoticeState>(null);
  const [busy, setBusy] = useState(false);

  async function search(event: FormEvent) {
    event.preventDefault();
    const problem = parcelSearchError(query);
    if (problem) { setNotice({ text: problem, tone: "error" }); return; }
    setBusy(true); setNotice(null);
    try { setRows(await apiFetch<DeskParcel[]>(`/parcels/counter-search/?q=${encodeURIComponent(query.trim())}`)); }
    catch (reason) { setRows(null); setNotice({ text: actionErrorText(reason, "La recherche n’a pas abouti."), tone: "error" }); }
    finally { setBusy(false); }
  }

  return (
    <section className="card min-w-0">
      <form onSubmit={search} className="grid gap-2 sm:grid-cols-[1fr_auto]">
        <input className="field min-w-0" type="search" aria-label="Code, téléphone ou nom" placeholder="Code, téléphone ou nom" value={query} onChange={(e) => setQuery(e.target.value)} />
        <button className="primary-button" disabled={busy || !query.trim()}>{busy ? "Recherche…" : "Rechercher"}</button>
      </form>
      <p className="mt-2 text-sm text-slate-500">Code AX-COL-…, téléphone ou nom de l’expéditeur ou du destinataire. Toutes les villes, colis retirés compris.</p>
      <Notice notice={notice} className="mt-3" />
      {rows !== null && (rows.length === 0 ? <EmptyState title="Aucun colis" text="Vérifiez le code, le téléphone ou le nom." /> : (
        <ul className="mt-4 space-y-4">
          {rows.map((row) => <ParcelCard key={row.id} parcel={row} canStep={canStep} onChange={(next) => setRows((list) => (list ?? []).map((item) => (item.id === next.id ? next : item)))} />)}
        </ul>
      ))}
      {rows !== null && rows.length >= 20 && <p className="mt-3 text-sm text-slate-500">20 colis les plus récents affichés. Précisez la recherche.</p>}
    </section>
  );
}

function ParcelCard({ parcel, canStep, onChange }: { parcel: DeskParcel; canStep: boolean; onChange: (next: DeskParcel) => void }) {
  const [trip, setTrip] = useState(String(parcel.trip?.id ?? ""));
  const [identity, setIdentity] = useState("");
  const [notice, setNotice] = useState<NoticeState>(null);
  const [busy, setBusy] = useState(false);

  async function step(event: FormEvent) {
    event.preventDefault();
    if (parcel.action === "load" && !trip) { setNotice({ text: "Choisissez le départ du colis.", tone: "error" }); return; }
    if (parcel.action === "deliver" && !identity.trim()) { setNotice({ text: "Saisissez la pièce d’identité ou le code de retrait.", tone: "error" }); return; }
    const question = { load: "a bien été chargé dans le car", arrive: `est bien arrivé à ${parcel.destination}`, deliver: "a bien été remis au client" }[parcel.action ?? "load"];
    if (!window.confirm(`Le colis ${parcelNumber(parcel.tracking_number)} ${question} ? Cette étape ne s’annule pas.`)) return;
    setBusy(true); setNotice(null);
    try {
      const body = { action: parcel.action, ...(parcel.action === "load" ? { trip } : {}), ...(parcel.action === "deliver" ? { identity: identity.trim() } : {}) };
      onChange(await apiFetch<DeskParcel>(`/parcels/${parcel.id}/counter-step/`, { method: "POST", body: JSON.stringify(body) }));
      setNotice({ text: "Enregistré.", tone: "ok" });
    } catch (reason) { setNotice({ text: actionErrorText(reason, "L’étape n’a pas été enregistrée."), tone: "error" }); }
    finally { setBusy(false); }
  }

  return (
    <li className="min-w-0 rounded-lg border border-slate-200 p-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge tone={tones[parcel.state]}>{parcel.state_label}</StatusBadge>
        <StatusBadge tone={parcel.paid ? "green" : "red"}>{parcel.paid ? "Payé" : "Non payé"}</StatusBadge>
        {parcel.kind === "EXCESS_BAGGAGE" && <StatusBadge tone="amber">Excédent de bagage</StatusBadge>}
      </div>
      <p className="mt-2 text-base font-bold">{parcel.origin} → {parcel.destination}</p>
      <p className="break-all text-slate-500">{parcelNumber(parcel.tracking_number)} · {parcel.amount === null ? "Prix à fixer" : money(parcel.amount)}</p>
      <dl className="mt-2 grid gap-1 break-words sm:grid-cols-2">
        <div><dt className="field-label">Expéditeur</dt><dd>{parcel.sender_name} · {parcel.sender_phone}</dd></div>
        <div><dt className="field-label">Destinataire</dt><dd>{parcel.recipient_name} · {parcel.recipient_phone}</dd></div>
        {parcel.paid && <div className="sm:col-span-2"><ParcelShare parcel={parcel} /></div>}
        <div><dt className="field-label">Contenu</dt><dd>{parcel.description}</dd></div>
        <div><dt className="field-label">Car</dt><dd>{parcel.trip ? `${parcel.trip.bus} · ${parcel.trip.label} · ${formatDate(parcel.trip.departure_at)}` : "Aucun départ choisi"}</dd></div>
      </dl>
      {parcel.history.length > 0 && (
        <details className="mt-2"><summary className="cursor-pointer font-semibold">Étapes</summary>
          <ul className="mt-1 space-y-1">{parcel.history.map((row, index) => <li key={index}>{row.label} · {formatDate(row.at)}{row.by ? ` · ${row.by}` : ""}</li>)}</ul>
        </details>
      )}
      {canStep && parcel.action === "load" && parcel.trips.length === 0 && <p className="mt-3 text-slate-500">Aucun départ ne dessert ce colis pour l’instant.</p>}
      {canStep && parcel.action && (parcel.action !== "load" || parcel.trips.length > 0) && (
        <form onSubmit={step} className="mt-3 grid gap-2 sm:grid-cols-[1fr_auto]">
          {parcel.action === "load" && (
            <SelectField className="field" aria-label="Départ du colis" value={trip} onChange={(e) => setTrip(e.target.value)}>
              <option value="">Choisir le départ</option>
              {parcel.trips.map((row) => <option key={row.id} value={row.id}>{formatDate(row.departure_at)} · {row.label}</option>)}
            </SelectField>
          )}
          {parcel.action === "deliver" && <input className="field min-w-0" aria-label="Pièce d’identité ou code de retrait" placeholder="Pièce d’identité ou code de retrait" maxLength={255} value={identity} onChange={(e) => setIdentity(e.target.value)} />}
          <button className="primary-button" disabled={busy || (parcel.action === "arrive" && parcel.state === "loaded")}>
            {busy ? "Enregistrement…" : { load: "Chargé dans le car", arrive: "Colis arrivé", deliver: "Remis au client" }[parcel.action]}
          </button>
        </form>
      )}
      {parcel.state === "arrived" && !parcel.paid && <p className="mt-2 font-semibold text-red-700">Ce colis n’est pas payé.</p>}
      <Notice notice={notice} className="mt-3" />
    </li>
  );
}
