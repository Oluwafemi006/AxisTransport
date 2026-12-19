"use client";

import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { apiFetch, formatDate } from "@/lib/api";
import { actionErrorText, beninDateKey, formatBeninDateTime, soldTicketWhatsappHref } from "@/lib/portal-rules";
import { SelectField } from "./select-field";
import { EmptyState, Loading, Notice, type NoticeState, SectionHeading, StatusBadge } from "./ui";

type ManifestTrip = { id: number; label: string; departure_at: string; status_display: string };
type Passenger = { order: number; seat: string; controller_seat: boolean; name: string; phone: string; whatsapp_number?: string; reference: string; from: string; to: string; boarding: string; alighting: string; status: string; status_display: string; paid: boolean; channel: string; sold_by: string };
type Place = { city: string; point: string; count: number };
type Manifest = {
  trip: ManifestTrip & { bus: string; status: string; registration: string; company: string };
  seats: { capacity: number; controller: number; sellable: number; occupied: number; paid: number; held: number; checked: number; free_sellable: number; free_controller: number };
  legs: Array<{ from: string; to: string; on_board: number; free: number }>;
  boarding: Place[];
  alighting: Place[];
  passengers: Passenger[];
};

// Manifeste d'un départ (guichet, contrôleur, admin) : qui voyage, où chacun monte et descend, places libres.
// Tout est calculé par le serveur ; aucun montant n'y figure.
// `canCheck` : contrôleur et admin valident un billet depuis la liste (le serveur revérifie le droit).
export function ManifestPanel({ canCheck = false }: { canCheck?: boolean }) {
  const [trips, setTrips] = useState<ManifestTrip[] | null>(null);
  const [tripId, setTripId] = useState("");
  const [data, setData] = useState<Manifest | null>(null);
  const [notice, setNotice] = useState<NoticeState>(null);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [onlyWaiting, setOnlyWaiting] = useState(false);
  const [opened, setOpened] = useState("");

  useEffect(() => {
    apiFetch<ManifestTrip[]>("/staff/manifest/").then((rows) => {
      setTrips(rows);
      // Par défaut : le premier départ d'aujourd'hui, sinon le prochain, sinon le dernier passé.
      const today = beninDateKey();
      const first = rows.find((row) => beninDateKey(new Date(row.departure_at)) >= today) ?? rows[rows.length - 1];
      if (first) setTripId(String(first.id));
    }).catch((reason) => { setTrips([]); setNotice({ text: actionErrorText(reason, "Les départs n’ont pas pu être chargés."), tone: "error" }); });
  }, []);

  const load = useCallback(async () => {
    if (!tripId) return;
    setBusy(true);
    try { setData(await apiFetch<Manifest>(`/staff/manifest/?trip=${tripId}`)); setNotice(null); }
    catch (reason) { setData(null); setNotice({ text: actionErrorText(reason, "Le manifeste n’a pas pu être chargé."), tone: "error" }); }
    finally { setBusy(false); }
  }, [tripId]);
  useEffect(() => { void load(); }, [load]);

  if (trips === null) return <Loading />;
  if (trips.length === 0) return <EmptyState title="Aucun départ" text="Aucun départ dans les 14 jours passés ni dans les 14 prochains." />;
  const term = query.trim().toLowerCase();
  // Reste à contrôler : billets payés jamais scannés.
  const waiting = (row: Passenger) => row.paid && !["CHECKED", "COMPLETED"].includes(row.status);
  const waitingCount = (data?.passengers ?? []).filter(waiting).length;
  const shown = (data?.passengers ?? []).filter((row) => (!onlyWaiting || waiting(row))).filter((row) => !term || [String(row.order), row.name, row.phone, row.seat, row.reference, row.boarding, row.from, row.to].some((value) => value.toLowerCase().includes(term)));

  return (
    <div className="grid min-w-0 gap-4 manifest">
      {data && <ManifestSheet data={data} />}
      <section className="card min-w-0 print:hidden">
        <label className="block min-w-0"><span className="field-label">Départ</span>
          <SelectField className="field" value={tripId} onChange={(e) => setTripId(e.target.value)}>
            {trips.map((trip) => <option key={trip.id} value={trip.id}>{formatDate(trip.departure_at)} · {trip.label}</option>)}
          </SelectField>
        </label>
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" className="secondary-button" disabled={busy} onClick={() => void load()}>{busy ? "Actualisation…" : "Actualiser"}</button>
          <button type="button" className="secondary-button" disabled={!data} onClick={() => window.print()}>Imprimer / PDF</button>
        </div>
      </section>
      <Notice notice={notice} />
      {!data ? <Loading /> : (
        <>
          <section className="card min-w-0">
            <SectionHeading eyebrow={`${formatDate(data.trip.departure_at)} · ${data.trip.bus}`} title={data.trip.label} />
            <div className="manifest-stats">
              <p><b>{data.seats.occupied}</b><span>passagers sur {data.seats.capacity} places</span></p>
              <p><b>{data.seats.free_sellable}</b><span>places encore ouvertes à tous</span></p>
              <p><b>{data.seats.free_controller}</b><span>places de l’agence (devant) libres, non vendues (sur {data.seats.controller})</span></p>
              <p><b>{data.seats.checked}</b><span>billets contrôlés</span></p>
            </div>
            {data.seats.held > 0 && <p className="mt-3 text-sm text-amber-800">{data.seats.held} réservation(s) en attente de paiement, comptée(s) dans les places occupées.</p>}
          </section>

          <section className="card min-w-0">
            <SectionHeading eyebrow={`${data.passengers.length} passager(s) · n° = ordre de réservation`} title="Liste des passagers" />
            <input className="field mb-3 print:hidden" type="search" placeholder="Rechercher : nom, téléphone, siège, lieu" value={query} onChange={(e) => setQuery(e.target.value)} />
            <label className="mb-3 flex items-center gap-2 text-sm print:hidden"><input type="checkbox" checked={onlyWaiting} onChange={(e) => setOnlyWaiting(e.target.checked)} />Seulement les billets pas encore contrôlés ({waitingCount})</label>
            {shown.length === 0 ? <p className="text-sm text-slate-500">Aucun passager{term ? " pour cette recherche" : ""}.</p> : (
              <ul className="grid gap-2">
                {shown.map((row) => (
                  <li key={row.reference} className="min-w-0">
                    <button type="button" className="manifest-row w-full text-left" aria-expanded={opened === row.reference} onClick={() => setOpened(opened === row.reference ? "" : row.reference)}>
                      <span className="manifest-seat" aria-label={`Passager n° ${row.order}`}>{row.order}</span>
                      <span className="min-w-0">
                        <span className="block break-words font-bold">{row.name} <span className="font-semibold text-slate-500">· Siège {row.seat || "—"}</span></span>
                        <span className="block text-sm">{row.from}{row.boarding ? ` (${row.boarding})` : ""} → {row.to}{row.alighting ? ` (${row.alighting})` : ""}</span>
                        <span className="block text-xs text-slate-500">{row.phone || "Sans téléphone"} · {row.channel}{row.sold_by ? ` · ${row.sold_by}` : ""}</span>
                      </span>
                      <StatusBadge tone={row.status === "CHECKED" || row.status === "COMPLETED" ? "green" : row.paid ? "blue" : "amber"}>{row.paid ? row.status_display : "Non payé"}</StatusBadge>
                    </button>
                    {opened === row.reference && data && <PassengerDetail row={row} tripId={data.trip.id} canCheck={canCheck && waiting(row)} onChecked={load} />}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="card min-w-0">
            <SectionHeading eyebrow="Entre deux arrêts" title="Passagers à bord par tronçon" />
            <p className="mb-3 text-xs text-slate-500">Une place vendue en agence se libère à l’arrêt de descente et peut se revendre ensuite ; une place vendue en ligne reste prise jusqu’au terminus.</p>
            <ul className="grid gap-2">
              {data.legs.map((leg) => (
                <li key={`${leg.from}-${leg.to}`} className="min-w-0">
                  <div className="flex flex-wrap justify-between gap-2 text-sm"><span className="font-semibold">{leg.from} → {leg.to}</span><span><b>{leg.on_board}</b> à bord</span></div>
                  <div className="manifest-bar"><i style={{ width: `${Math.min(100, (leg.on_board / Math.max(1, data.seats.capacity)) * 100)}%` }} /></div>
                </li>
              ))}
            </ul>
          </section>

          <div className="grid min-w-0 gap-4 md:grid-cols-2">
            <PlaceList title="Montées" eyebrow="Par lieu" rows={data.boarding} />
            <PlaceList title="Descentes" eyebrow="Par lieu" rows={data.alighting} />
          </div>
        </>
      )}
    </div>
  );
}

// Passager choisi dans la liste : ses informations et son billet, même vendu par un collègue ou perdu par le client.
function PassengerDetail({ row, tripId, canCheck, onChecked }: { row: Passenger; tripId: number; canCheck: boolean; onChecked: () => Promise<void> }) {
  const [notice, setNotice] = useState<NoticeState>(null);
  const [busy, setBusy] = useState(false);
  const path = `/t/${encodeURIComponent(row.reference)}`;

  async function copy() {
    try { await navigator.clipboard.writeText(row.reference); setNotice({ text: "Code copié.", tone: "ok" }); }
    catch { setNotice({ text: "Copie impossible : sélectionnez le code à la main.", tone: "error" }); }
  }

  async function check() {
    if (!window.confirm(`Valider le billet de ${row.name} (siège ${row.seat || "—"}) ? Le passager est bien présent.`)) return;
    setBusy(true); setNotice(null);
    try {
      await apiFetch("/tickets/validate-qr/", { method: "POST", body: JSON.stringify({ reference: row.reference, trip: tripId, method: "MANUAL" }) });
      await onChecked();
    } catch (reason) { setNotice({ text: actionErrorText(reason, "Le billet n’a pas été validé."), tone: "error" }); }
    finally { setBusy(false); }
  }

  return (
    <div className="rounded-b-lg border border-t-0 border-[var(--line)] p-3 text-sm">
      <dl className="grid gap-2 break-words sm:grid-cols-2">
        <div><dt className="field-label">Nom et prénom</dt><dd className="font-bold">{row.name}</dd></div>
        <div><dt className="field-label">Téléphone</dt><dd>{row.phone ? <a className="underline" href={`tel:${row.phone}`}>{row.phone}</a> : "Non renseigné"}</dd></div>
        <div><dt className="field-label">Siège</dt><dd>{row.seat || "—"}</dd></div>
        <div><dt className="field-label">Vendu par</dt><dd>{row.sold_by || row.channel}</dd></div>
        {row.paid && <div className="sm:col-span-2"><dt className="field-label">Code du billet</dt><dd className="select-all break-all font-mono text-base font-bold">{row.reference}</dd></div>}
      </dl>
      {row.paid ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {canCheck && <button type="button" className="primary-button" disabled={busy} onClick={() => void check()}>{busy ? "Validation…" : "Valider ce billet"}</button>}
          <button type="button" className="secondary-button" onClick={() => void copy()}>Copier le code</button>
          <a className="secondary-button" href={path} target="_blank" rel="noreferrer">Ouvrir le billet</a>
          <a className="secondary-button" href={soldTicketWhatsappHref({ reference: row.reference, passenger_name: row.name, passenger_phone: row.phone, whatsapp_number: row.whatsapp_number }, `${window.location.origin}${path}`)} target="_blank" rel="noopener noreferrer">Envoyer par WhatsApp</a>
        </div>
      ) : <p className="mt-3 text-amber-800">Réservation en attente de paiement : pas encore de billet.</p>}
      <Notice notice={notice} className="mt-3" />
    </div>
  );
}

function PlaceList({ title, eyebrow, rows }: { title: string; eyebrow: string; rows: Place[] }) {
  return (
    <section className="card min-w-0">
      <SectionHeading eyebrow={eyebrow} title={title} />
      {rows.length === 0 ? <p className="text-sm text-slate-500">Personne pour l’instant.</p> : (
        <ul className="grid gap-1">
          {rows.map((row) => (
            <li key={`${row.city}-${row.point}`} className="flex min-w-0 justify-between gap-3 border-b border-[var(--line)] py-1 text-sm">
              <span className="min-w-0 break-words">{row.city}{row.point ? ` · ${row.point}` : ""}</span><b>{row.count}</b>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

// Feuille imprimée au format du manifeste papier de l'agence (paysage A4) : n° d'ordre de réservation, siège,
// passager, téléphone, embarquement, destination, puis lignes vides jusqu'à la capacité du car, à remplir à la main.
// Rendue sous <body> pour que l'impression n'emporte qu'elle (voir globals.css).
function ManifestSheet({ data }: { data: Manifest }) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  if (!mounted) return null;
  const blanks = Math.max(0, data.seats.capacity - data.passengers.length);
  const dots = "………………………………………";
  const place = (city: string, point: string) => (point ? `${city} · ${point}` : city);
  return createPortal(
    <section className="manifest-sheet" aria-hidden="true">
      <h1>Manifeste des passagers</h1>
      <p className="manifest-sheet-head">
        <span><b>Compagnie :</b> {data.trip.company || dots}</span>
        <span><b>Trajet :</b> {data.trip.label}</span>
        <span><b>Date du voyage :</b> {formatBeninDateTime(data.trip.departure_at, { dateStyle: "short" })} · départ {formatBeninDateTime(data.trip.departure_at, { timeStyle: "short" })}</span>
        <span><b>Immatriculation du bus :</b> {data.trip.registration || dots}</span>
      </p>
      <table>
        <thead>
          <tr><th>N°</th><th>Siège</th><th>Nom et prénoms du passager</th><th>Téléphone</th><th>Embarquement</th><th>Destination</th></tr>
        </thead>
        <tbody>
          {data.passengers.map((row) => (
            <tr key={row.reference}>
              <td>{row.order}</td><td>{row.seat}</td><td>{row.name}{row.paid ? "" : " (non payé)"}</td><td>{row.phone}</td>
              <td>{place(row.from, row.boarding)}</td><td>{place(row.to, row.alighting)}</td>
            </tr>
          ))}
          {Array.from({ length: blanks }, (_, index) => (
            <tr key={`vide-${index}`}><td>{data.passengers.length + index + 1}</td><td /><td /><td /><td /><td /></tr>
          ))}
        </tbody>
      </table>
      <p className="manifest-sheet-foot">
        <span><b>Nombre total de passagers :</b> {data.passengers.length}</span>
        <span><b>Nom et signature du responsable :</b> {dots}</span>
      </p>
      <p className="manifest-sheet-foot"><span><b>Observations :</b> {dots}{dots}{dots}</span></p>
    </section>,
    document.body,
  );
}
