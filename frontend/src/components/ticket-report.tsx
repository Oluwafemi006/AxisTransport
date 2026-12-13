"use client";

import { SelectField } from "./select-field";
import { useCallback, useEffect, useState } from "react";

import { apiFetch, formatDate, money } from "@/lib/api";
import { reservePaymentTab, sendPaymentTab } from "@/lib/portal-rules";
import type { ReportState } from "@/lib/types";

type Option = { trip: number; departure_at: string; available_seats: number; controller_seats: Array<{ id: number; number: string }> };
type Method = { id: number; label: string; online: boolean };
type Options = { state: ReportState; trips: Option[]; payment_methods: Method[] };
type Result = { id: number; status: string; payment_url: string; new_departure_at: string; new_seat: string };

const FULL = "Plus de place disponible, essayez une autre date";

function newKey() {
  return typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID().replace(/-/g, "") : `${Date.now()}${Math.random().toString(36).slice(2)}`;
}

// Report payant d'un billet raté, pour le client ou le personnel. Départs, places, montant et issue viennent du serveur.
export function TicketReport({ ticket, staff = false, space, onDone }: { ticket: string; staff?: boolean; space?: string; onDone?: () => void }) {
  const base = staff ? "/staff/reports/" : "/client/reports/";
  const [options, setOptions] = useState<Options | null>(null);
  const [trip, setTrip] = useState("");
  const [seat, setSeat] = useState("");
  const [method, setMethod] = useState("");
  const [phone, setPhone] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [key, setKey] = useState(newKey);

  const load = useCallback(async () => {
    try {
      const data = await apiFetch<Options>(`${base}options/?ticket=${encodeURIComponent(ticket)}`);
      setOptions(data);
      if (data.payment_methods.length === 1) setMethod(String(data.payment_methods[0].id));
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "Report indisponible."); }
  }, [base, ticket]);
  useEffect(() => { void load(); }, [load]);

  const chosenTrip = options?.trips.find((row) => String(row.trip) === trip);
  const chosenMethod = options?.payment_methods.find((row) => String(row.id) === method);

  async function start() {
    if (!options || busy) return;
    if (!chosenTrip) { setMessage("Choisissez un départ."); return; }
    if (!chosenMethod) { setMessage("Choisissez le paiement."); return; }
    if (chosenTrip.available_seats <= 0 && !seat) { setMessage(FULL); return; }
    if (staff && chosenMethod.online && !phone.trim()) { setMessage("Saisissez le numéro Mobile Money du client."); return; }
    if (!chosenMethod.online && !window.confirm(`Espèces reçues ? Confirmez avoir reçu ${money(options.state.fee_fcfa)} du passager.`)) return;
    // Mobile Money : onglet ouvert dès le clic, la page de paiement s'y affiche dès la réponse du serveur.
    const tab = chosenMethod.online ? reservePaymentTab() : null;
    setBusy(true); setMessage("");
    try {
      const done = await apiFetch<Result>(base, {
        method: "POST",
        body: JSON.stringify({ ticket, trip: chosenTrip.trip, payment_method: chosenMethod.id, idempotency_key: key, seat: seat || undefined, ...(staff ? { payer_phone: phone.trim(), espace: space } : {}) }),
      });
      setResult(done);
      sendPaymentTab(tab, done.status === "DONE" ? null : done.payment_url);
      if (done.status === "DONE") onDone?.();
    } catch (reason) {
      sendPaymentTab(tab, null);
      // Refus net du serveur : nouvelle clé. Erreur réseau ou 5xx : la même clé reprend la même demande.
      const status = (reason as { status?: number }).status;
      if (status && status >= 400 && status < 500) setKey(newKey());
      setMessage(reason instanceof Error ? reason.message : "Le report n’a pas abouti.");
    } finally { setBusy(false); }
  }

  async function verify() {
    if (!result) return;
    setBusy(true); setMessage("");
    try {
      const done = await apiFetch<Result>(`${base}${result.id}/verify/`, { method: "POST", body: "{}" });
      setResult(done);
      if (done.status === "DONE") onDone?.();
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "Paiement pas encore reçu."); }
    finally { setBusy(false); }
  }

  return (
    <div style={{ marginTop: 12, display: "grid", gap: 8, minWidth: 0 }}>
      {result?.status === "DONE" ? <p role="status">Report effectué : {formatDate(result.new_departure_at)}, siège {result.new_seat}.</p>
        : result?.status === "REFUND_DUE" ? <p role="status">Paiement reçu, mais le report n’a pas pu être fait. Contactez l’agence.</p>
        : result ? (
          <>
            <p role="status">En attente du paiement Mobile Money.</p>
            {result.payment_url && <a href={result.payment_url} target="_blank" rel="noopener noreferrer">Ouvrir la page de paiement</a>}
            <button type="button" className="btn p primary-button" disabled={busy} onClick={() => void verify()}>{busy ? "Vérification…" : "Vérifier le paiement"}</button>
          </>
        ) : options && (
          <>
            <p><b>{options.state.message}</b> · Frais : {money(options.state.fee_fcfa)}</p>
            {options.trips.length === 0 && <p>Aucun départ possible dans la durée de validité du billet.</p>}
            <label>Nouveau départ
              <SelectField className="field" value={trip} onChange={(e) => { setTrip(e.target.value); setSeat(""); }}>
                <option value="">Choisir</option>
                {options.trips.map((row) => <option key={row.trip} value={row.trip} disabled={row.available_seats <= 0 && row.controller_seats.length === 0}>{formatDate(row.departure_at)} · {row.available_seats > 0 ? `${row.available_seats} place(s)` : FULL}</option>)}
              </SelectField>
            </label>
            {chosenTrip && chosenTrip.controller_seats.length > 0 && (
              <label>Place d’imprévu (décision du contrôleur)
                <SelectField className="field" value={seat} onChange={(e) => setSeat(e.target.value)}>
                  <option value="">Non : place ordinaire</option>
                  {chosenTrip.controller_seats.map((row) => <option key={row.id} value={row.id}>Place {row.number}</option>)}
                </SelectField>
              </label>
            )}
            <label>Paiement
              <SelectField className="field" value={method} onChange={(e) => setMethod(e.target.value)}>
                <option value="">Choisir</option>
                {options.payment_methods.map((row) => <option key={row.id} value={row.id}>{row.label}</option>)}
              </SelectField>
            </label>
            {staff && chosenMethod?.online && <label>Numéro Mobile Money du client<input className="field" type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} /></label>}
            <button type="button" className="btn p primary-button" disabled={busy || options.trips.length === 0} onClick={() => void start()}>{busy ? "Patientez…" : `Reporter (${money(options.state.fee_fcfa)})`}</button>
          </>
        )}
      {message && <p role="alert">{message}</p>}
    </div>
  );
}

// Bannière d'un billet raté : message du serveur, et report s'il est possible.
export function MissedTicket({ ticket, state, staff, space, onDone }: { ticket: string; state?: ReportState | null; staff?: boolean; space?: string; onDone?: () => void }) {
  const [open, setOpen] = useState(false);
  if (!state) return null;
  return (
    <div role="status" style={{ width: "100%", padding: 12, borderRadius: 12, background: "#fef3c7", color: "#92400e", margin: "8px 0" }}>
      <b>{state.message}</b>
      {state.can_report && !open && <button type="button" className="btn secondary-button" style={{ marginLeft: 8 }} onClick={() => setOpen(true)}>{staff ? "Procéder au report" : `Reporter (${money(state.fee_fcfa)})`}</button>}
      {open && <TicketReport ticket={ticket} staff={staff} space={space} onDone={onDone} />}
    </div>
  );
}

type ChangeOption = { trip: number; departure_at: string; available_seats: number };

// Changement de date gratuit avant le départ (2 fois au plus, dans la validité du billet) : aucun paiement.
// Départs, places et nombre restant viennent du serveur, qui revérifie tout.
export function DateChange({ ticket, state, staff = false, onDone }: { ticket: string; state?: { can_change: boolean; remaining: number; valid_until: string } | null; staff?: boolean; onDone?: () => void }) {
  const base = staff ? "/staff/reports/" : "/client/reports/";
  const [open, setOpen] = useState(false);
  const [trips, setTrips] = useState<ChangeOption[] | null>(null);
  const [trip, setTrip] = useState("");
  const [message, setMessage] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  if (!state?.can_change) return null;
  async function show() {
    setOpen(true); setMessage("");
    try { setTrips((await apiFetch<{ trips: ChangeOption[] }>(`${base}change-options/?ticket=${encodeURIComponent(ticket)}`)).trips); }
    catch (reason) { setMessage(reason instanceof Error ? reason.message : "Changement indisponible."); }
  }
  async function change() {
    if (!trip || busy) { setMessage("Choisissez le nouveau départ."); return; }
    setBusy(true); setMessage("");
    try {
      const result = await apiFetch<{ departure_at: string; seat: string }>(`${base}change/`, { method: "POST", body: JSON.stringify({ ticket, trip: Number(trip) }) });
      setDone(`Date changée : départ ${formatDate(result.departure_at)}, siège ${result.seat}. Le billet reste le même.`);
      onDone?.();
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "Le changement n’a pas abouti."); }
    finally { setBusy(false); }
  }
  if (done) return <p className="notice mt-3" role="status">{done}</p>;
  return (
    <div className="mt-3">
      {!open ? (
        <button type="button" className="secondary-button" onClick={() => void show()}>Changer de date (gratuit, encore {state.remaining} fois)</button>
      ) : (
        <div className="rounded-lg border border-slate-200 p-3 text-sm">
          <p className="font-semibold">Changer de date : gratuit jusqu’à l’heure du départ, au plus tard le {formatDate(`${state.valid_until}T12:00:00`).split(" à ")[0]}</p>
          {trips === null ? <p className="mt-2">Chargement…</p> : trips.length === 0 ? <p className="mt-2">Aucun autre départ possible dans la validité du billet.</p> : (
            <div className="mt-2">
              <SelectField className="field" aria-label="Nouveau départ" value={trip} onChange={(e) => setTrip(e.target.value)}>
                <option value="">Choisir le nouveau départ</option>
                {trips.map((row) => <option key={row.trip} value={row.trip} disabled={row.available_seats <= 0}>{formatDate(row.departure_at)} · {row.available_seats > 0 ? `${row.available_seats} place(s) libre(s)` : FULL}</option>)}
              </SelectField>
              <button type="button" className="primary-button mt-2" disabled={busy} onClick={() => void change()}>{busy ? "Patientez…" : "Confirmer le changement"}</button>
            </div>
          )}
          {message && <p className="notice notice-error mt-2">{message}</p>}
        </div>
      )}
    </div>
  );
}
