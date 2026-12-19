"use client";

import { useStaffPrefix } from "@/lib/use-staff-prefix";
import { useCallback, useEffect, useState } from "react";
import { CounterPanel, TomorrowAlert } from "./admin-portal";
import { TicketFinder } from "./ticket-finder";
import { CounterRentals } from "./counter-rentals";
import { BoardingsToConfirm } from "./boardings";
import { ParcelRegister } from "./parcel-register";
import { DaySummaryCard, SoldToday } from "./sold-today";
import { ClientsPanel } from "./clients";
import { LoginCard } from "./login-card";
import { SessionExpiredDialog } from "./session-expired";
import { SESSION_EXPIRED_MESSAGE } from "@/lib/session";
import { useSessionGuard } from "@/lib/use-session";
import { AccessDenied, Loading, Notice, SectionHeading, StaffLogin, StaffShell, StaffTitle } from "./ui";
import type { NoticeState } from "./ui";
import { apiFetch, apiList, clearTokens, getAccessToken, money } from "@/lib/api";
import { unregisterLegacyServiceWorkers } from "@/lib/pwa";
import { actionErrorText, parcelNumber, reservePaymentTab, sendPaymentTab } from "@/lib/portal-rules";
import { loadPendingSale } from "@/lib/staff-sale";
import { StaffActions, StaffBack, useStaffPage } from "./staff-home";
import { ManifestPanel } from "./manifest";
import { BusIcon, CarIcon, PackageIcon, TicketIcon } from "./icons";
import type { Parcel, PaymentMethod, User } from "@/lib/types";

export function CounterPortal() {
  const [user, setUser] = useState<User | null>(null);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(true);
  const [accessDenied, setAccessDenied] = useState(false);
  // Session terminée (renouvellement refusé, inactivité) : reconnexion par-dessus le portail, saisies conservées.
  const [expired, setExpired] = useState(false);
  useSessionGuard(() => setExpired(true));

  const load = useCallback(async () => {
    if (!getAccessToken()) { setLoading(false); return; }
    setLoading(true); setMessage(""); setAccessDenied(false);
    try {
      const me = await apiFetch<User>("/auth/me/");
      if (!["COUNTER", "ADMIN"].includes(me.role)) { setUser(me); setAccessDenied(true); return; }
      // Mot de passe provisoire : seul l'écran de changement s'affiche (le serveur refuse le reste).
      if (me.must_change_password) { setUser(me); return; }
      // Départs et moyens de paiement sont chargés par CounterPanel lui-même.
      setUser(me);
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Chargement impossible.");
      if ((reason as { status?: number }).status === 401) { clearTokens(); setExpired(true); }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); void unregisterLegacyServiceWorkers(); }, [load]);

  if (accessDenied) return <AccessDenied area="l’équipe du guichet" />;
  // Aucun compte chargé : page de connexion. Un compte déjà chargé dont la session expire garde l'écran (boîte ci-dessous).
  if (!user && (!getAccessToken() || !loading)) {
    return (
      <StaffLogin error={expired ? SESSION_EXPIRED_MESSAGE : message}>
        <LoginCard title="Interface guichet" onSuccess={() => { setExpired(false); void load(); }} />
      </StaffLogin>
    );
  }

  // Le panneau reste affiché pendant une actualisation : le démonter ferait perdre la vente en cours.
  return (
    <>
    {expired && <SessionExpiredDialog title="Interface guichet" onSuccess={() => { setExpired(false); void load(); }} />}
    <StaffShell user={user}>
      {message && <Notice notice={{ text: message, tone: "error" }} className="mb-5" />}
      {user ? <CounterPages onChanged={load} canAdmin={Boolean(user.grants?.tabs.length)} /> : <Loading />}
    </StaffShell>
    </>
  );
}

const COUNTER_PAGES = ["clients", "vente", "colis", "manifeste", "billet", "colis-enregistres", "jour", "location"] as const;
const COUNTER_TITLES: Record<(typeof COUNTER_PAGES)[number], string> = {
  clients: "Clients", vente: "Vendre un billet", colis: "Enregistrer un colis", manifeste: "Manifeste", billet: "Retrouver un billet",
  "colis-enregistres": "Colis enregistrés", jour: "Ventes du jour", location: "Location",
};

// Accueil du guichet : vendre un billet ou enregistrer un colis ; le reste en actions secondaires.
function CounterPages({ onChanged, canAdmin = false }: { onChanged: () => Promise<void>; canAdmin?: boolean }) {
  const [page, go] = useStaffPage(COUNTER_PAGES);
  const prefix = useStaffPrefix();
  // Vente Mobile Money laissée en attente (retour de la page de paiement) : on la propose dès l'accueil.
  const [pendingSale, setPendingSale] = useState(false);
  useEffect(() => { setPendingSale(Boolean(loadPendingSale())); }, [page]);
  if (!page) {
    return (
      <>
        <StaffTitle eyebrow="Guichet" title="Que voulez-vous faire ?" />
        <TomorrowAlert refresh={[]} staff />
        <ClientsPanel compact onSell={() => go("vente")} onParcel={() => go("colis")} />
        {pendingSale && (
          <div className="notice mb-4 flex flex-wrap items-center gap-3">
            <span className="min-w-0 flex-1">Une vente Mobile Money attend la confirmation du paiement.</span>
            <button type="button" className="primary-button" onClick={() => go("vente")}>Reprendre la vente</button>
          </div>
        )}
        <StaffActions actions={[
          { key: "vente", main: true, title: "Vendre un billet", text: "Trajet, départ, passager, paiement.", icon: <TicketIcon size={30} />, onOpen: () => go("vente") },
          { key: "colis", main: true, title: "Enregistrer un colis", text: "Photo, expéditeur, destinataire, prix, paiement.", icon: <PackageIcon size={30} />, onOpen: () => go("colis") },
          { key: "clients", main: true, title: "Clients", text: "Retrouver un ancien client par nom ou numéro, lui vendre un billet.", icon: <TicketIcon size={30} />, onOpen: () => go("clients") },
          { key: "manifeste", title: "Manifeste", text: "Passagers de chaque départ, montées, places libres.", icon: <BusIcon />, onOpen: () => go("manifeste") },
          { key: "recherche", title: "Rechercher un colis", text: "Où en est un colis : arrivé, retiré…", icon: <PackageIcon />, onOpen: () => undefined, href: `${prefix}/guichet/colis` },
          { key: "billet", title: "Retrouver un billet", text: "Par référence ou téléphone.", icon: <TicketIcon />, onOpen: () => go("billet") },
          { key: "colis-enregistres", title: "Colis enregistrés", text: "Prix, encaissement, ticket colis.", icon: <PackageIcon />, onOpen: () => go("colis-enregistres") },
          { key: "jour", title: "Ventes du jour", text: "Total encaissé, billets vendus, montées.", icon: <BusIcon />, onOpen: () => go("jour") },
          { key: "location", title: "Location", text: "Demande de location d’un véhicule.", icon: <CarIcon />, onOpen: () => go("location") },
          // Onglets d'administration ouverts à cet agent par l'admin (le serveur revérifie chaque droit).
          ...(canAdmin ? [{ key: "administration", title: "Administration", text: "Les onglets que l’administrateur vous a ouverts.", icon: <BusIcon />, onOpen: () => undefined, href: `${prefix}/admin` }] : []),
        ]} />
      </>
    );
  }
  return (
    <>
      <StaffBack onBack={() => go("")} />
      {(page === "vente" || page === "jour" || page === "manifeste") && <StaffTitle eyebrow="Guichet" title={COUNTER_TITLES[page]} />}
      {page === "vente" && <CounterPanel onChanged={onChanged} space="guichet" onHome={() => go("")} />}
      {page === "clients" && <ClientsPanel onSell={() => go("vente")} onParcel={() => go("colis")} />}
      {page === "colis" && <ParcelRegister />}
      {page === "billet" && <TicketFinder />}
      {page === "colis-enregistres" && <ParcelPrices />}
      {page === "jour" && <><DaySummaryCard /><SoldToday /><BoardingsToConfirm /></>}
      {page === "location" && <CounterRentals />}
      {page === "manifeste" && <ManifestPanel />}
    </>
  );
}

// Colis enregistrés : le prix de base vient du serveur, l'agence le change pour un gros colis.
function ParcelPrices() {
  const prefix = useStaffPrefix();
  const [parcels, setParcels] = useState<Parcel[]>([]);
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [notice, setNotice] = useState<NoticeState>(null);
  const [shown, setShown] = useState(30);

  const read = useCallback(async () => {
    try { setParcels(await apiList<Parcel>("/parcels/")); }
    catch (reason) { setNotice({ text: actionErrorText(reason, "Les colis n’ont pas pu être chargés."), tone: "error" }); }
  }, []);
  useEffect(() => { void read(); }, [read]);

  const [methods, setMethods] = useState<PaymentMethod[]>([]);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [checkouts, setCheckouts] = useState<Record<number, string>>({});
  useEffect(() => { apiList<PaymentMethod>("/payment-methods/").then((rows) => setMethods(rows.filter((row) => row.active))).catch(() => undefined); }, []);

  // Encaissement : espèces (confirmation), ou Mobile Money (page de paiement ouverte, puis vérification).
  async function collect(parcel: Parcel, method: PaymentMethod) {
    if (busyId) return;
    // La liste du personnel ne porte pas « online » : le code du moyen de paiement suffit.
    const online = method.online === true || ["FEDAPAY", "KKIAPAY"].includes(method.code.toUpperCase());
    if (!online && !window.confirm(`Espèces reçues ? Confirmez avoir reçu ${money(parcel.amount, "XOF")} de l’expéditeur.`)) return;
    // Mobile Money : onglet ouvert dès le clic, la page de paiement s'y affiche dès la réponse du serveur.
    const tab = online ? reservePaymentTab() : null;
    setBusyId(parcel.id);
    try {
      const result = await apiFetch<{ checkout: { payment_url: string } | null }>(`/parcels/${parcel.id}/pay/`, { method: "POST", body: JSON.stringify({ payment_method: method.id }) });
      if (result.checkout?.payment_url) {
        setCheckouts({ ...checkouts, [parcel.id]: result.checkout.payment_url });
        const opened = sendPaymentTab(tab, result.checkout.payment_url);
        setNotice({ text: opened ? `Page de paiement ouverte pour le colis ${parcelNumber(parcel.tracking_number)}. Après le paiement, cliquez sur « Vérifier le paiement ».` : `Paiement demandé pour le colis ${parcelNumber(parcel.tracking_number)} : cliquez sur « Ouvrir la page de paiement », puis sur « Vérifier le paiement ».`, tone: "info" });
      } else {
        sendPaymentTab(tab, null);
        setNotice({ text: `Colis ${parcelNumber(parcel.tracking_number)} payé. Imprimez-le avec « Ticket colis ».`, tone: "ok" });
      }
      await read();
    } catch (reason) { sendPaymentTab(tab, null); setNotice({ text: actionErrorText(reason, "L’encaissement n’a pas été enregistré."), tone: "error" }); }
    finally { setBusyId(null); }
  }

  async function verify(parcel: Parcel) {
    setBusyId(parcel.id);
    try {
      await apiFetch(`/parcels/${parcel.id}/verify/`, { method: "POST", body: "{}" });
      setNotice({ text: `Paiement reçu : colis ${parcelNumber(parcel.tracking_number)} payé. Imprimez-le avec « Ticket colis ».`, tone: "ok" });
      await read();
    } catch (reason) { setNotice({ text: actionErrorText(reason, "Paiement pas encore reçu."), tone: "error" }); }
    finally { setBusyId(null); }
  }

  async function save(parcel: Parcel) {
    try {
      await apiFetch(`/parcels/${parcel.id}/price/`, { method: "POST", body: JSON.stringify({ amount: (drafts[parcel.id] ?? "").trim() }) });
      setNotice({ text: `Prix du colis ${parcelNumber(parcel.tracking_number)} enregistré.`, tone: "ok" });
      await read();
    } catch (reason) { setNotice({ text: actionErrorText(reason, "Le prix n’a pas été enregistré."), tone: "error" }); }
  }

  return (
    <section className="card mt-5">
      <SectionHeading eyebrow="Gros colis : prix fixé par l’agence" title="Colis" />
      <Notice notice={notice} className="mb-3" />
      {parcels.length === 0 ? <p className="text-sm text-slate-500">Aucun colis enregistré.</p> : (
        <ul className="space-y-4">
          {parcels.slice(0, shown).map((parcel) => (
            <li key={parcel.id} className="border-b pb-4">
              <p className="font-semibold">{parcelNumber(parcel.tracking_number)} : {parcel.origin_detail.name} → {parcel.destination_detail.name}</p>
              <p className="text-sm text-slate-500">{parcel.description} · De {parcel.sender_name} à {parcel.recipient_name}</p>
              {parcel.photo_urls.length > 0 && (
                <div className="mt-2 flex gap-2">
                  {parcel.photo_urls.map((url) => <a key={url} href={url} target="_blank" rel="noreferrer"><img src={url} alt={`Colis ${parcelNumber(parcel.tracking_number)}`} className="h-20 w-20 rounded object-cover" /></a>)}
                </div>
              )}
              <div className="mt-2 flex items-center gap-2">
                <span className="text-sm">{parcel.amount ? money(parcel.amount, "XOF") : "Prix à fixer"}</span>
                <input className="field max-w-32" inputMode="numeric" aria-label={`Nouveau prix ${parcelNumber(parcel.tracking_number)}`} value={drafts[parcel.id] ?? ""} onChange={(event) => setDrafts({ ...drafts, [parcel.id]: event.target.value })} />
                <button className="secondary-button" onClick={() => void save(parcel)}>Enregistrer</button>
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                {parcel.paid ? <span className="badge badge-green">Payé</span> : parcel.amount ? methods.map((method) => (
                  <button key={method.id} type="button" className="secondary-button" disabled={busyId === parcel.id} onClick={() => void collect(parcel, method)}>Encaisser · {method.label}</button>
                )) : <span className="text-sm text-slate-500">Fixez le prix avant d’encaisser.</span>}
                {!parcel.paid && checkouts[parcel.id] && <a className="secondary-button" href={checkouts[parcel.id]} target="_blank" rel="noreferrer">Ouvrir la page de paiement</a>}
                {!parcel.paid && checkouts[parcel.id] && <button type="button" className="primary-button" disabled={busyId === parcel.id} onClick={() => void verify(parcel)}>Vérifier le paiement</button>}
                <a className="text-button" href={`${prefix}/guichet/colis/${parcel.id}`} target="_blank" rel="noreferrer">Ticket colis</a>
              </div>
            </li>
          ))}
        </ul>
      )}
      {parcels.length > shown && (
        <button type="button" className="secondary-button mt-4 w-full" onClick={() => setShown(shown + 30)}>
          Afficher plus ({parcels.length - shown} colis restants)
        </button>
      )}
    </section>
  );
}
