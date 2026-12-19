"use client";

import { SelectField } from "./select-field";
import { MissedTicket } from "./ticket-report";
import type { ReportState } from "@/lib/types";
import { FormEvent, ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { DaySummaryCard, SoldToday } from "./sold-today";
import { ClientsPanel } from "./clients";
import { ParcelSearch } from "./parcel-desk";
import { BoardingsToConfirm } from "./boardings";
import { ControllerTrip } from "./controller-trip";
import { ManifestPanel } from "./manifest";
import { LoginCard } from "./login-card";
import { SessionExpiredDialog } from "./session-expired";
import { SESSION_EXPIRED_MESSAGE } from "@/lib/session";
import { useSessionGuard } from "@/lib/use-session";
import { CounterPanel } from "./admin-portal";
import { ParcelRegister } from "./parcel-register";
import { StaffActions, StaffBack, useStaffPage } from "./staff-home";
import { loadPendingSale } from "@/lib/staff-sale";
import { useStaffPrefix } from "@/lib/use-staff-prefix";
import { BusIcon, CheckCircleIcon, PackageIcon, TicketIcon } from "./icons";
import { AccessDenied, EmptyState, Loading, Notice, SectionHeading, StaffLogin, StaffShell, StaffTitle, StatusBadge } from "./ui";
import { apiFetch, apiList, clearTokens, formatDate, getAccessToken } from "@/lib/api";
import { registerControllerServiceWorker } from "@/lib/pwa";
import { actionErrorText, beninDateKey, groupSeatsYutong } from "@/lib/portal-rules";
import type { Seat, Ticket, Trip, User } from "@/lib/types";

type ScanResult = { ticket: Ticket; control_id: number };

const CONTROLLER_PAGES = ["recherche-colis", "clients", "vente", "colis", "manifeste", "controle", "trajet", "montees", "jour"] as const;
type ControllerPage = (typeof CONTROLLER_PAGES)[number];

// Accueil du contrôleur : vendre un billet ou enregistrer un colis ; contrôler un billet en troisième.
function ControllerPages({ page, go, canAdmin = false }: { page: ControllerPage | ""; go: (next: ControllerPage | "") => void; canAdmin?: boolean }) {
  const prefix = useStaffPrefix();
  // Vente Mobile Money laissée en attente (retour de la page de paiement) : on la propose dès l'accueil.
  const [pendingSale, setPendingSale] = useState(false);
  useEffect(() => { setPendingSale(Boolean(loadPendingSale())); }, [page]);
  if (!page) {
    return (
      <>
        <StaffTitle eyebrow="Contrôleur" title="Que voulez-vous faire ?" />
        <ClientsPanel compact onSell={() => go("vente")} onParcel={() => go("colis")} />
        {pendingSale && (
          <div className="notice mb-4 flex flex-wrap items-center gap-3">
            <span className="min-w-0 flex-1">Une vente Mobile Money attend la confirmation du paiement.</span>
            <button type="button" className="primary-button" onClick={() => go("vente")}>Reprendre la vente</button>
          </div>
        )}
        <StaffActions actions={[
          { key: "clients", main: true, title: "Clients", text: "Retrouver un ancien client par nom ou numéro, lui vendre un billet.", icon: <TicketIcon size={30} />, onOpen: () => go("clients") },
          { key: "vente", main: true, title: "Vendre un billet", text: "Départ, arrivée, date, passager, paiement.", icon: <TicketIcon size={30} />, onOpen: () => go("vente") },
          { key: "colis", main: true, title: "Enregistrer un colis", text: "Photo, expéditeur, destinataire, prix, paiement.", icon: <PackageIcon size={30} />, onOpen: () => go("colis") },
          { key: "recherche-colis", title: "Rechercher un colis", text: "Où en est un colis ; partager son lien.", icon: <PackageIcon />, onOpen: () => go("recherche-colis") },
          { key: "manifeste", title: "Manifeste", text: "Passagers du départ, montées, places libres par tronçon.", icon: <BusIcon />, onOpen: () => go("manifeste") },
          { key: "controle", title: "Contrôler un billet", text: "Scanner le QR code ou saisir la référence.", icon: <CheckCircleIcon />, onOpen: () => go("controle") },
          { key: "trajet", title: "Trajet en cours", text: "Arrêts du bus, confirmer une arrivée.", icon: <BusIcon />, onOpen: () => go("trajet") },
          { key: "montees", title: "Montées à confirmer", text: "Places réservées en cours de ligne.", icon: <TicketIcon />, onOpen: () => go("montees") },
          { key: "jour", title: "Ma journée", text: "Billets scannés et vendus, colis, espèces.", icon: <BusIcon />, onOpen: () => go("jour") },
          // Onglets d'administration ouverts à cet agent par l'admin (le serveur revérifie chaque droit).
          ...(canAdmin ? [{ key: "administration", title: "Administration", text: "Les onglets que l’administrateur vous a ouverts.", icon: <BusIcon />, onOpen: () => undefined, href: `${prefix}/admin` }] : []),
        ]} />
      </>
    );
  }
  return (
    <>
      <StaffBack onBack={() => go("")} />
      {page === "recherche-colis" && <><StaffTitle eyebrow="Contrôleur" title="Rechercher un colis" /><ParcelSearch canStep={false} /></>}
      {page === "clients" && <ClientsPanel onSell={() => go("vente")} onParcel={() => go("colis")} />}
      {page === "vente" && <><StaffTitle eyebrow="Contrôleur" title="Vendre un billet" /><CounterPanel onChanged={async () => undefined} space="controleur" onHome={() => go("")} /></>}
      {page === "colis" && <ParcelRegister />}
      {page === "trajet" && <><StaffTitle eyebrow="Contrôleur" title="Trajet en cours" /><ControllerTrip /></>}
      {page === "montees" && <BoardingsToConfirm />}
      {page === "manifeste" && <><StaffTitle eyebrow="Contrôleur" title="Manifeste" /><ManifestPanel canCheck /></>}
      {page === "jour" && <><StaffTitle eyebrow="Contrôleur" title="Ma journée" /><DaySummaryCard /><SoldToday /></>}
    </>
  );
}

export function ControllerPortal() {
  const [page, go] = useStaffPage(CONTROLLER_PAGES);
  const [user, setUser] = useState<User | null>(null);
  const [trips, setTrips] = useState<Trip[]>([]);
  // Échec du chargement des départs : l'agent garde son écran, avec un message et « Réessayer ».
  const [tripsError, setTripsError] = useState("");
  const [tripId, setTripId] = useState("");
  const [seats, setSeats] = useState<Seat[]>([]);
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [result, setResult] = useState<ScanResult | null>(null);
  const [missed, setMissed] = useState<{ ticket: string; state: ReportState } | null>(null);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(true);
  const [accessDenied, setAccessDenied] = useState(false);
  // Session terminée (renouvellement refusé, inactivité) : reconnexion par-dessus le portail, saisies conservées.
  const [expired, setExpired] = useState(false);
  useSessionGuard(() => setExpired(true));

  // Départs d'aujourd'hui (heure du Bénin) et à venir seulement, du plus proche au plus lointain ;
  // les départs d'un itinéraire désactivé ne sont pas proposés.
  const loadTrips = useCallback(async () => {
    setTripsError("");
    try {
      const allTrips = await apiList<Trip>("/trips/?all=true");
      const today = beninDateKey();
      setTrips(allTrips
        .filter((trip) => trip.route_detail.active && !["COMPLETED", "CANCELLED"].includes(trip.status) && beninDateKey(new Date(trip.departure_at)) >= today)
        .sort((a, b) => a.departure_at.localeCompare(b.departure_at)));
    } catch (reason) {
      // Vraie session expirée : la couche API ouvre déjà la reconnexion ; sinon, message et « Réessayer ».
      if ((reason as { status?: number }).status === 401) { clearTokens(); setExpired(true); return; }
      setTripsError(actionErrorText(reason, "Les départs n’ont pas pu être chargés."));
    }
  }, []);

  const load = useCallback(async () => {
    if (!getAccessToken()) { setLoading(false); return; }
    setLoading(true); setAccessDenied(false);
    try {
      const me = await apiFetch<User>("/auth/me/");
      if (!["CONTROLLER", "ADMIN"].includes(me.role)) { setUser(me); setAccessDenied(true); return; }
      // Mot de passe provisoire : seul l'écran de changement s'affiche (le serveur refuse le reste).
      if (me.must_change_password) { setUser(me); return; }
      // Le compte est retenu avant les départs : un échec de leur chargement ne renvoie plus à la connexion.
      setUser(me);
      await loadTrips();
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "Connexion impossible."); if ((reason as { status?: number }).status === 401) { clearTokens(); setExpired(true); } }
    finally { setLoading(false); }
  }, [loadTrips]);

  const loadTrip = useCallback(async (id: string) => {
    if (!id) { setSeats([]); setTickets([]); return; }
    const [seatData, ticketData] = await Promise.all([apiList<Seat>(`/seats/?trip=${id}`), apiList<Ticket>(`/tickets/?trip=${id}`)]);
    setSeats(seatData); setTickets(ticketData);
  }, []);

  useEffect(() => { void load(); void registerControllerServiceWorker(); }, [load]);
  useEffect(() => { void loadTrip(tripId); }, [tripId, loadTrip]);

  async function validate(value: string, method: "QR" | "MANUAL") {
    setMessage(""); setResult(null); setMissed(null);
    try {
      const isReference = value.toUpperCase().startsWith("AX-");
      const response = await apiFetch<ScanResult>("/tickets/validate-qr/", { method: "POST", body: JSON.stringify({ [isReference ? "reference" : "qr_token"]: value.trim(), trip: tripId ? Number(tripId) : null, method }) });
      setResult(response); setMessage("Contrôle enregistré."); await loadTrip(tripId);
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Ticket refusé.");
      const payload = (reason as { details?: { report?: ReportState } }).details;
      if (payload?.report?.can_report) setMissed({ ticket: value.trim(), state: payload.report });
    }
  }

  // Verdict du contrôle juste sous l'image de la caméra (et ramené à l'écran) : sur un téléphone, le contrôleur
  // voit tout de suite si le billet est valide ou refusé, sans faire défiler la page (demande d'Eddy, 04/12/2026).
  const verdictRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (message) verdictRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [message, result, missed]);
  const verdict = message ? (
    <div ref={verdictRef} className="mt-4 grid gap-3" aria-live="polite">
      <Notice notice={{ text: `${result ? "✓ Billet valide" : "✕ Billet refusé"} — ${message}`, tone: result ? "ok" : "error" }} className="mt-0 text-base font-bold" />
      {missed && <MissedTicket ticket={missed.ticket} state={missed.state} staff space="controleur" />}
      {result && (
        <article className="rounded-xl border border-green-200 bg-white p-4">
          <div className="flex items-start justify-between gap-4">
            <div>
              <p className="eyebrow">{result.ticket.reference}</p>
              <h2 className="mt-1">{result.ticket.passenger_name}</h2>
              <p className="text-sm text-slate-500">Siège {result.ticket.seat_detail.number} · {result.ticket.segment_label || result.ticket.trip_detail.route_detail.label}</p>
              <p className="text-sm text-slate-500">
                {result.ticket.trip_detail.boarding_at && <>Embarquement : {formatDate(result.ticket.trip_detail.boarding_at)} · </>}
                {result.ticket.departure_label || "Départ"} : {formatDate(result.ticket.effective_departure_at || result.ticket.trip_detail.departure_at)}
              </p>
            </div>
            <StatusBadge tone="green">Contrôlé</StatusBadge>
          </div>
        </article>
      )}
    </div>
  ) : null;

  if (accessDenied) return <AccessDenied area="l’équipe de contrôle" />;
  // Aucun compte chargé : page de connexion. Un compte déjà chargé dont la session expire garde l'écran (boîte ci-dessous).
  if (!user && (!getAccessToken() || !loading)) {
    return (
      <StaffLogin error={expired ? SESSION_EXPIRED_MESSAGE : message}>
        <LoginCard title="Interface contrôleur" onSuccess={() => { setExpired(false); void load(); }} />
      </StaffLogin>
    );
  }

  return (
    <>
    {expired && <SessionExpiredDialog title="Interface contrôleur" onSuccess={() => { setExpired(false); void load(); }} />}
    <StaffShell user={user}>
      {!user ? <Loading /> : page !== "controle" ? (
        <ControllerPages page={page} go={go} canAdmin={Boolean(user.grants?.tabs.length)} />
      ) : (
        <>
          <StaffBack onBack={() => go("")} />
          <StaffTitle eyebrow="Contrôle embarquement / à bord" title="Vérifier un billet" />
          <section className="card">
            <label className="field-label" htmlFor="controlledTrip">Voyage contrôlé</label>
            <SelectField id="controlledTrip" className="field" value={tripId} onChange={(e) => setTripId(e.target.value)}>
              <option value="">Choisir le voyage</option>
              {trips.map((trip) => <option key={trip.id} value={trip.id}>{trip.route_detail.label} · {formatDate(trip.departure_at)}</option>)}
            </SelectField>
            {tripsError && (
              <div className="mt-3">
                <Notice notice={{ text: tripsError, tone: "error" }} className="mt-0" />
                <button type="button" className="btn s mt-3" onClick={() => void loadTrips()}>Réessayer</button>
              </div>
            )}
          </section>
          <div className="mt-5 grid gap-5 md:grid-cols-2">
            <Scanner disabled={!tripId} onValue={(value) => void validate(extractToken(value), "QR")}>{verdict}</Scanner>
            <ManualValidation disabled={!tripId} onSubmit={(value) => void validate(value, "MANUAL")} />
          </div>
          <SeatOverview seats={seats} tickets={tickets} enabled={Boolean(tripId)} />
        </>
      )}
    </StaffShell>
    </>
  );
}

function Scanner({ disabled, onValue, children }: { disabled: boolean; onValue: (value: string) => void; children?: ReactNode }) {
  const video = useRef<HTMLVideoElement>(null); const stream = useRef<MediaStream | null>(null); const frame = useRef<number | null>(null); const [active, setActive] = useState(false); const [error, setError] = useState("");
  async function start() {
    setError("");
    const Detector = (window as unknown as { BarcodeDetector?: new (config: { formats: string[] }) => { detect: (source: HTMLVideoElement) => Promise<Array<{ rawValue: string }>> } }).BarcodeDetector;
    if (!Detector) { setError("Lecture caméra QR indisponible sur ce navigateur. Utilisez la validation manuelle."); return; }
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
      if (!video.current) return;
      video.current.srcObject = stream.current; await video.current.play(); setActive(true);
      const detector = new Detector({ formats: ["qr_code"] });
      const scan = async () => { if (!video.current || !stream.current) return; const codes = await detector.detect(video.current).catch(() => []); if (codes[0]?.rawValue) { stop(); onValue(codes[0].rawValue); return; } frame.current = requestAnimationFrame(scan); };
      frame.current = requestAnimationFrame(scan);
    } catch { setError("Accès caméra refusé ou indisponible."); }
  }
  function stop() { if (frame.current) cancelAnimationFrame(frame.current); stream.current?.getTracks().forEach((track) => track.stop()); stream.current = null; setActive(false); }
  useEffect(() => stop, []);
  return (
    <section className="card">
      <SectionHeading title="Scan QR" />
      <div className="relative aspect-[4/3] overflow-hidden rounded-xl bg-axis-950">
        <video ref={video} className="h-full w-full object-cover" muted playsInline />
        {!active && <div className="absolute inset-0 grid place-items-center px-6 text-center text-sm text-axis-200">Cadrez le QR code du ticket dans la caméra.</div>}
      </div>
      {children}
      <button disabled={disabled} onClick={active ? stop : () => void start()} className="primary-button mt-4 w-full">{active ? "Arrêter la caméra" : "Démarrer le scan"}</button>
      {error && <Notice notice={{ text: error, tone: "error" }} className="mt-3" />}
    </section>
  );
}

function ManualValidation({ disabled, onSubmit }: { disabled: boolean; onSubmit: (value: string) => void }) {
  const [value, setValue] = useState("");
  function submit(event: FormEvent) { event.preventDefault(); if (value.trim()) onSubmit(value.trim()); }
  return (
    <form onSubmit={submit} className="card">
      <SectionHeading eyebrow="Validation manuelle" title="Référence ou jeton" />
      <p className="text-sm leading-6 text-slate-500">À utiliser en cas de caméra indisponible. Le serveur applique les mêmes contrôles anti-fraude.</p>
      <label className="field-label mt-5" htmlFor="manualReference">Référence du ticket</label>
      <input id="manualReference" className="field" placeholder="AX-… ou UUID" value={value} onChange={(e) => setValue(e.target.value)} required />
      <button disabled={disabled} className="primary-button mt-4 w-full">Valider manuellement</button>
    </form>
  );
}

function SeatOverview({ seats, tickets, enabled }: { seats: Seat[]; tickets: Ticket[]; enabled: boolean }) {
  if (!enabled) return null;
  const ticketBySeat = new Map(tickets.map((ticket) => [ticket.seat, ticket]));
  const cell = (seat: Seat) => {
    const ticket = ticketBySeat.get(seat.id);
    const checked = ticket && ["CHECKED", "COMPLETED"].includes(ticket.status);
    return (
      <div key={seat.id} className={`grid aspect-square place-items-center rounded-[10px] text-sm font-bold ${checked ? "bg-[var(--ok)] text-white" : seat.status === "PAID" ? "bg-[var(--navy)] text-white" : seat.status === "HELD" ? "bg-[var(--warnbg)] text-[var(--warn)]" : "border border-[var(--line)] bg-[var(--bg)] text-slate-400"}`} title={ticket?.passenger_name}>
        {seat.number}
      </div>
    );
  };
  return (
    <section className="card mt-5">
      <SectionHeading
        eyebrow="Vue consolidée"
        title="Sièges du voyage"
        action={<StatusBadge tone="green">{tickets.filter((t) => ["CHECKED", "COMPLETED"].includes(t.status)).length} contrôlé(s)</StatusBadge>}
      />
      {seats.length === 0 ? (
        <EmptyState title="Plan non configuré" text="La capacité et la disposition doivent être renseignées par l’administrateur." />
      ) : (
        // Même plan que l'écran de vente : rangées de 2 sièges, allée, 2 sièges, en ordre numérique depuis l'avant
        // (avant : tri en texte 1, 10, 11… 2, signalé par Eddy le 04/12/2026).
        <div className="mx-auto grid max-w-[460px] gap-2">
          <div className="rounded-[10px] bg-[var(--tint)] px-3 py-2 text-xs font-bold tracking-wide text-[var(--navy)]">AVANT DU CAR · CHAUFFEUR</div>
          {groupSeatsYutong(seats).map((row) => (
            <div key={row.rowNumber} className="grid grid-cols-[1fr_1fr_24px_1fr_1fr] gap-2">
              {row.left.map(cell)}
              {Array.from({ length: 2 - row.left.length }).map((_, i) => <div key={`g${i}`} />)}
              {row.aisleExtra ? cell(row.aisleExtra) : <div aria-hidden="true" />}
              {row.right.map(cell)}
              {Array.from({ length: 2 - row.right.length }).map((_, i) => <div key={`d${i}`} />)}
            </div>
          ))}
        </div>
      )}
      <div className="mt-4 flex flex-wrap gap-4 text-xs text-slate-500">
        <Legend color="border border-[var(--line)] bg-[var(--bg)]" text="Libre" />
        <Legend color="bg-[var(--warnbg)]" text="Réservé" />
        <Legend color="bg-[var(--navy)]" text="Vendu" />
        <Legend color="bg-[var(--ok)]" text="Contrôlé" />
      </div>
    </section>
  );
}

function Legend({ color, text }: { color: string; text: string }) { return <span className="flex items-center gap-1.5"><i className={`h-3 w-3 rounded ${color}`} />{text}</span>; }

function extractToken(value: string) {
  try { const parsed = JSON.parse(value) as { qr_token?: string }; if (parsed.qr_token) return parsed.qr_token; } catch { /* raw token */ }
  const parts = value.split("/").filter(Boolean); return parts[parts.length - 1] || value;
}
