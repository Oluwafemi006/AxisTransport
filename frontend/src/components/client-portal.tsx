"use client";

import { SelectField } from "./select-field";
import { DateField } from "./date-field";
import { PasswordInput } from "./password-input";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { apiFetch, apiList, changeMyPassword, clearTokens, deleteMyAccount, formatDate, getAccessToken, money, updateMyEmail, sendEmailCode, verifyEmailCode } from "@/lib/api";
import { BOARDING_POINT_HELP, CONTACT_AGENCY_MESSAGE, SALES_TERMS_VERSION, segmentPriceLines, SEGMENT_FARE_MISSING_MESSAGE, actionErrorText, beninDateKey, boardingFieldLabel, resizePassengers, segmentDepartureLabel, segmentSearchDate, type SegmentDirection, type SegmentOffer, isSegmentFareMissing, parcelBusText, needsEmailReminder, EMAIL_REMINDER_TEXT, phoneHref, placeChoices, searchDateError, searchError, whatsappHref } from "@/lib/portal-rules";
import type { Booking, Checkout, Contact, Location, NextAvailable, Parcel, ParcelTracking, PaymentMethod, RentalBooking, Seat, Ticket, Trip, User, Vehicle } from "@/lib/types";
import { LoginCard } from "./login-card";
import { ClientTabBar, type ClientTab } from "./client-tab-bar";
import { clientLocationSearch, hasCompleteSearch, readClientLocation, searchSummary, shiftDayKey } from "@/lib/search-url";
import { SwapIcon } from "./icons";
import { MissedTicket } from "./ticket-report";
import { Rentals } from "./client-rentals";
import { CarIcon, CheckCircleIcon, CheckIcon, PackageIcon, PhoneIcon, TicketIcon } from "./icons";
import { SESSION_EXPIRED_MESSAGE } from "@/lib/session";
import { useSessionGuard } from "@/lib/use-session";
import { ForcedPasswordChange } from "./forced-password-change";
import { BusSeatMap } from "./bus-seat-map";
import { PassengerForm, type PassengerItem } from "./passenger-form";
import { clearGuestBooking, loadGuestBooking, rememberGuestPayment, saveGuestBooking } from "@/lib/guest-booking";
import { FEDAPAY_PUBLIC_KEY, PAYMENT_DISMISSED_MESSAGE, PAYMENT_EMBEDDED_UNAVAILABLE_MESSAGE, embeddedPaymentAvailable, openEmbeddedPayment, shouldAutoVerify, unregisterLegacyServiceWorkers } from "@/lib/pwa";


export function ClientPortal() {
  const [tab, setTab] = useState<ClientTab>("accueil");
  const [user, setUser] = useState<User | null>(null);
  const [trips, setTrips] = useState<Trip[]>([]);
  const [locations, setLocations] = useState<Location[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [parcels, setParcels] = useState<Parcel[]>([]);
  const [rentals, setRentals] = useState<RentalBooking[]>([]);
  const [paymentMethods, setPaymentMethods] = useState<PaymentMethod[]>([]);
  const [nextAvailable, setNextAvailable] = useState<NextAvailable | null>(null);
  // Coordonnées lues dans les réglages admin ; vides tant qu'elles ne sont pas renseignées.
  const [contact, setContact] = useState<Contact>({ contact_phone: "", contact_whatsapp: "" });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  // Session terminée (renouvellement refusé, inactivité) : espace déconnecté, message, réservation en cours conservée dans le navigateur.
  useSessionGuard(() => { setUser(null); setTickets([]); setBookings([]); setParcels([]); setRentals([]); setError(SESSION_EXPIRED_MESSAGE); });

  const loadPrivate = useCallback(async () => {
    if (!getAccessToken()) return setUser(null);
    try {
      const me = await apiFetch<User>("/auth/me/");
      if (me.role !== "CLIENT") {
        setUser(null);
        setTickets([]);
        setBookings([]);
        setParcels([]);
        setRentals([]);
        return;
      }
      // Compte créé par l'agence avec un mot de passe provisoire : changement obligatoire d'abord.
      if (me.must_change_password) { setUser(me); return; }
      const [myTickets, myBookings, myParcels, myRentals] = await Promise.all([
        apiList<Ticket>("/client/tickets/"),
        apiList<Booking>("/client/bookings/mine/").catch(() => []),
        apiList<Parcel>("/client/parcels/"),
        apiList<RentalBooking>("/client/rentals/"),
      ]);
      setUser(me);
      setTickets(myTickets);
      setBookings(myBookings);
      setParcels(myParcels);
      setRentals(myRentals);
    } catch {
      clearTokens();
      setUser(null);
    }
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [availableTrips, activeLocations, rentalVehicles, methods] = await Promise.all([
        apiList<Trip>("/client/trips/", false),
        apiList<Location>("/client/locations/", false),
        apiList<Vehicle>("/client/vehicles/", false),
        apiList<PaymentMethod>("/client/payment-methods/", false),
      ]);
      setTrips(availableTrips);
      setLocations(activeLocations);
      setVehicles(rentalVehicles);
      setPaymentMethods(methods);
      apiFetch<Contact>("/client/contact/", {}, false).then(setContact).catch(() => undefined);
      await loadPrivate();
    } catch (reason) {
      // Jamais le texte technique du navigateur (« Failed to fetch ») : message de l'application (home_screen.dart:54).
      setError(actionErrorText(reason, "Impossible de récupérer les trajets pour le moment."));
    } finally {
      setLoading(false);
    }
  }, [loadPrivate]);

  useEffect(() => { void load(); void unregisterLegacyServiceWorkers(); }, [load]);

  function logout() {
    clearTokens();
    setUser(null);
    setTickets([]);
    setBookings([]);
    setParcels([]);
    setRentals([]);
    setTab("accueil");
  }

  // --- Search Form State ---
  const [searchOrigin, setSearchOrigin] = useState("");
  const [searchDestination, setSearchDestination] = useState("");
  const [searchDate, setSearchDate] = useState("");
  const [searchPassengers, setSearchPassengers] = useState(1);
  const [searchMessage, setSearchMessage] = useState("");
  const [preselectedTripId, setPreselectedTripId] = useState("");
  // Recherche validée (celle écrite dans l'adresse) et départs de ce jour : null tant qu'aucune recherche n'est faite.
  const [committedSearch, setCommittedSearch] = useState<{ origin: string; destination: string; date: string; passengers: number } | null>(null);
  const [dayTrips, setDayTrips] = useState<Trip[] | null>(null);
  // Faux pendant la lecture de l'adresse (chargement, bouton retour) : l'état restauré n'est pas réécrit dans l'historique.
  const urlReady = useRef(false);

  // Aujourd'hui au Bénin : date minimale du calendrier (les jours passés sont grisés).
  const beninToday = beninDateKey();

  // Rechercher sans les deux villes, sans date, ou avec une date passée : message, et rien n'est lancé.
  const searchOriginValue = searchOrigin;
  const searchDestinationValue = searchDestination;
  const searchDateValue = searchDate;

  // « Nos trajets » : tronçons d'un sens, comme dans l'app ; un clic préremplit et lance la recherche.
  const [segments, setSegments] = useState<SegmentOffer[]>([]);
  const [segmentsState, setSegmentsState] = useState<"loading" | "ready" | "error">("loading");
  const [segmentsRetry, setSegmentsRetry] = useState(0);
  useEffect(() => {
    let cancelled = false;
    setSegmentsState("loading");
    // Les deux sens, sans onglet : le client voit tous les trajets et leur prix d'un coup d'œil.
    const read = (direction: SegmentDirection) =>
      apiFetch<{ segments: SegmentOffer[] }>(`/client/segments/?direction=${direction}&scope=all`, {}, false).then((payload) => payload.segments || []);
    Promise.all([read("aller"), read("retour")])
      .then(([outward, back]) => { if (!cancelled) { setSegments([...outward, ...back]); setSegmentsState("ready"); } })
      .catch(() => { if (!cancelled) { setSegments([]); setSegmentsState("error"); } });
    return () => { cancelled = true; };
  }, [segmentsRetry]);

  function pickSegment(segment: SegmentOffer) {
    const origin = String(segment.origin_id);
    const destination = String(segment.destination_id);
    const date = segmentSearchDate(segment);
    setSearchOrigin(origin);
    setSearchDestination(destination);
    setSearchDate(date);
    void runSearch(origin, destination, date);
    document.getElementById("prochains-departs")?.scrollIntoView({ behavior: "smooth" });
  }

  async function runSearch(searchOrigin = searchOriginValue, searchDestination = searchDestinationValue, searchDate = searchDateValue, passengers = searchPassengers, targetTab: ClientTab = "billets") {
    const problem = searchError(searchOrigin, searchDestination) ?? searchDateError(searchDate, beninDateKey());
    setSearchMessage(problem ?? "");
    setNextAvailable(null);
    if (!problem) {
      try {
        const query = new URLSearchParams({
          origin: searchOrigin,
          destination: searchDestination,
          ...(searchDate ? { date: searchDate } : {}),
        });
        const payload = await apiFetch<Trip[] | { results: Trip[]; next_available?: NextAvailable | null }>(
          `/client/trips/?${query.toString()}`,
          {},
          false
        );
        const serverTrips = Array.isArray(payload) ? payload : (payload.results || []);
        const nextAvail = !Array.isArray(payload) && payload.next_available ? payload.next_available : null;
        setNextAvailable(nextAvail);
        if (serverTrips.length > 0) {
          setTrips(current => {
            const serverIds = new Set(serverTrips.map(t => t.id));
            return [...serverTrips, ...current.filter(t => !serverIds.has(t.id))];
          });
          setPreselectedTripId(String(serverTrips[0].id));
        } else {
          setPreselectedTripId("");
        }
        // Départs de ce jour et recherche validée : l'onglet Billets affiche un résumé, jamais le formulaire à refaire.
        setDayTrips(serverTrips);
        setCommittedSearch({ origin: searchOrigin, destination: searchDestination, date: searchDate, passengers });
      } catch (reason) {
        // Tronçon sans tarif : on reste sur le formulaire, sa saisie est gardée.
        if (isSegmentFareMissing(reason)) { setSearchMessage(SEGMENT_FARE_MISSING_MESSAGE); return; }
        // Autre erreur (réseau, serveur) : message en français, la saisie reste sur l'accueil.
        setSearchMessage(actionErrorText(reason, "La recherche n’a pas abouti."));
        return;
      }
      setTab(targetTab);
    }
  }

  // Adresse de la page = onglet + recherche validée : rechargement et bouton retour ramènent au même endroit.
  useEffect(() => {
    if (!urlReady.current) return;
    const next = window.location.pathname + clientLocationSearch({
      tab,
      origin: committedSearch?.origin ?? "",
      destination: committedSearch?.destination ?? "",
      date: committedSearch?.date ?? "",
      passengers: committedSearch?.passengers ?? 1,
    });
    if (next !== window.location.pathname + window.location.search) window.history.pushState(null, "", next);
  }, [tab, committedSearch]);

  // Lecture de l'adresse au chargement et à chaque retour arrière ou avant du navigateur.
  useEffect(() => {
    const apply = async () => {
      urlReady.current = false;
      const location = readClientLocation(window.location.search);
      setSearchOrigin(location.origin);
      setSearchDestination(location.destination);
      setSearchDate(location.date);
      setSearchPassengers(location.passengers);
      if (hasCompleteSearch(location)) {
        await runSearch(location.origin, location.destination, location.date, location.passengers, location.tab);
      } else {
        setCommittedSearch(null);
        setDayTrips(null);
        setTab(location.tab);
      }
      window.requestAnimationFrame(() => { urlReady.current = true; });
    };
    void apply();
    const onPop = () => { void apply(); };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // « Modifier » depuis l'onglet Billets : retour à la recherche de l'accueil, saisie gardée.
  function editSearch() {
    setTab("accueil");
    window.setTimeout(() => document.querySelector(".search")?.scrollIntoView({ behavior: "smooth", block: "center" }), 50);
  }
  
  // Derived state: Filtered Trips based on Search
  const filteredTrips = trips.filter(trip => {
    let match = true;
    const stops = trip.route_detail?.stops || [];

    if (searchOrigin && searchDestination) {
      const origId = Number(searchOrigin);
      const destId = Number(searchDestination);
      const originIdx = stops.findIndex(s => s.id === origId || s.location_id === origId);
      const destIdx = stops.findIndex(s => s.id === destId || s.location_id === destId);
      if (originIdx !== -1 && destIdx !== -1) {
        if (originIdx >= destIdx) match = false;
      } else if (trip.route_detail.origin !== origId || trip.route_detail.destination !== destId) {
        match = false;
      }
    } else if (searchOrigin) {
      const origId = Number(searchOrigin);
      const originIdx = stops.findIndex(s => s.id === origId || s.location_id === origId);
      if (originIdx !== -1) {
        if (originIdx === stops.length - 1) match = false;
      } else if (trip.route_detail.origin !== origId) {
        match = false;
      }
    } else if (searchDestination) {
      const destId = Number(searchDestination);
      const destIdx = stops.findIndex(s => s.id === destId || s.location_id === destId);
      if (destIdx !== -1) {
        if (destIdx === 0) match = false;
      } else if (trip.route_detail.destination !== destId) {
        match = false;
      }
    }

    // Date du départ au Bénin (et non en UTC : un départ à 00 h 30 tombe le bon jour).
    // Sans date recherchée, l'accueil ne montre que les départs du jour : les autres jours passent par la recherche.
    const tripDate = beninDateKey(new Date(trip.departure_at));
    if (tripDate !== (searchDate || beninDateKey())) match = false;
    return match;
  });

  if (user?.must_change_password) return <ForcedPasswordChange onDone={() => window.location.reload()} />;

  return (
    <div className="client-site">
      <div className="top">
        <div className="wrap">
          <span>Voyages interurbains au Bénin</span>
          {contact.contact_phone && <span>Téléphone : <PhoneText value={contact.contact_phone} /></span>}
          <WhatsAppIcon value={contact.contact_whatsapp} />
          <span>Voyagez en toute confiance</span>
        </div>
      </div>
      
      <header>
        <div className="wrap nav">
          <a className="logo" href="#" onClick={(e) => { e.preventDefault(); setTab("accueil"); }}>
            <img src="/images/axis-logo.png" alt="AXIS Transport" width={570} height={176} />
          </a>
          <nav className="menu">
            <button className={tab === "accueil" ? "on" : ""} onClick={() => setTab("accueil")}>Accueil</button>
            <button className={tab === "billets" ? "on" : ""} onClick={() => setTab("billets")}>Billets</button>
            <button className={tab === "colis" ? "on" : ""} onClick={() => setTab("colis")}>Colis</button>
            <button className={tab === "location" ? "on" : ""} onClick={() => setTab("location")}>Location</button>
            <button className={tab === "profil" ? "on" : ""} onClick={() => setTab("profil")}>Profil</button>
          </nav>
          <div className="sp"></div>
          {user ? (
            <button className="btn s" onClick={() => setTab("profil")}>Mon compte</button>
          ) : (
            <button className="btn s" onClick={() => setTab("profil")}>Se connecter</button>
          )}
          <button className="btn p s" onClick={() => setTab("billets")}>Réserver</button>
        </div>
      </header>

      {error && (
        <div className="wrap" style={{ marginTop: '20px' }}>
          <div style={{ background: 'var(--warnbg)', color: 'var(--warn)', padding: '12px 20px', borderRadius: '10px' }}>
            {error}
          </div>
        </div>
      )}

      {loading ? (
        <div className="wrap" style={{ padding: '60px 0', textAlign: 'center', color: 'var(--mute)' }}>
          Chargement des données AXIS...
        </div>
      ) : (
        <>
          {tab === "accueil" && (
            <>
              {user && <div className="wrap" style={{ paddingTop: '16px' }}><EmailReminder user={user} onOpenProfile={() => setTab("profil")} /></div>}
              <div className="hero has-bg">
                <div className="wrap">
                  <small>AXIS TRANSPORT</small>
                  <h1>Voyagez simplement avec AXIS Transport</h1>
                  <p>Réservez votre place en ligne, payez par Mobile Money et voyagez avec un billet électronique.</p>
                </div>
              </div>

              <main className="wrap">
                <div className="search">
                  <div className="f">
                    <label>Départ</label>
                    <SelectField value={searchOrigin} onChange={(e) => { setSearchOrigin(e.target.value); setSearchMessage(""); }}>
                      <option value="">Choisir…</option>
                      {placeChoices(locations, searchDestination).map(loc => <option key={loc.id} value={loc.id}>{loc.name}</option>)}
                    </SelectField>
                  </div>
                  <div className="f">
                    <div className="search-label-row">
                      <label>Destination</label>
                      <button type="button" className="swap-btn" aria-label="Inverser le départ et l’arrivée" title="Inverser le départ et l’arrivée"
                        onClick={() => { setSearchOrigin(searchDestination); setSearchDestination(searchOrigin); setSearchMessage(""); }}>
                        <SwapIcon size={16} /> Inverser
                      </button>
                    </div>
                    <SelectField value={searchDestination} onChange={(e) => { setSearchDestination(e.target.value); setSearchMessage(""); }}>
                      <option value="">Choisir…</option>
                      {placeChoices(locations, searchOrigin).map(loc => <option key={loc.id} value={loc.id}>{loc.name}</option>)}
                    </SelectField>
                  </div>
                  <div className="f">
                    <label htmlFor="search-date">Date de départ</label>
                    <DateField id="search-date" label="Date de départ" min={beninToday} value={searchDate} clearable onChange={(day) => { setSearchDate(day); setSearchMessage(""); }} />
                  </div>
                  <div className="f">
                    <label>Passagers</label>
                    <SelectField value={searchPassengers} onChange={(e) => setSearchPassengers(Number(e.target.value) || 1)}>
                      {/* Même limite que le serveur et l'application : 8 passagers par achat. */}
                      {Array.from({ length: 8 }, (_, index) => index + 1).map((count) => <option key={count} value={count}>{count} passager{count > 1 ? "s" : ""}</option>)}
                    </SelectField>
                  </div>
                  <button className="btn p" onClick={() => void runSearch()}>Rechercher</button>
                </div>
                {searchMessage && <p role="alert" style={{ color: 'var(--warn)', marginTop: '10px', fontWeight: 600 }}>{searchMessage}</p>}

                <section className="section-margin" aria-labelledby="nos-trajets">
                  <div className="head">
                    <div>
                      <h2 id="nos-trajets">Nos trajets</h2>
                    </div>
                  </div>
                  <p className="sub" style={{ marginBottom: '14px' }}>Touchez un trajet pour voir ses départs.</p>
                  {segmentsState === "loading" && segments.length === 0 ? (
                    <p style={{ color: 'var(--mute)' }}>Chargement des trajets…</p>
                  ) : segmentsState === "error" ? (
                    <div style={{ textAlign: 'center', padding: '28px 20px', background: '#fff', borderRadius: '16px', border: '1px dashed var(--line)', color: 'var(--mute)' }}>
                      <p style={{ color: 'var(--ink)', fontWeight: 700 }}>Connexion indisponible</p>
                      <p>Impossible de récupérer les trajets pour le moment.</p>
                      <button type="button" className="btn s" style={{ marginTop: '10px' }} onClick={() => setSegmentsRetry((n) => n + 1)}>Réessayer</button>
                    </div>
                  ) : segments.length === 0 ? (
                    <div style={{ textAlign: 'center', padding: '28px 20px', background: '#fff', borderRadius: '16px', border: '1px dashed var(--line)', color: 'var(--mute)' }}>
                      <p style={{ color: 'var(--ink)', fontWeight: 700 }}>Aucun trajet disponible</p>
                      <p>Aucun trajet n’est proposé pour le moment.</p>
                    </div>
                  ) : (
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: '14px' }}>
                      {segments.map((segment) => (
                        <button
                          key={`${segment.origin_id}-${segment.destination_id}`}
                          type="button"
                          onClick={() => pickSegment(segment)}
                          style={{ textAlign: 'left', background: '#fff', border: '1px solid var(--line)', borderRadius: '18px', padding: '18px 20px', cursor: 'pointer', font: 'inherit' }}
                        >
                          <span style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: '12px' }}>
                            <strong style={{ fontSize: '18px', color: 'var(--ink)' }}>{segment.origin} → {segment.destination}</strong>
                            <strong style={{ fontSize: '18px', color: 'var(--navy)', whiteSpace: 'nowrap' }}>{money(segment.price_fcfa)}</strong>
                          </span>
                          <span style={{ display: 'block', marginTop: '6px', color: 'var(--mute)', fontSize: '14px' }}>
                            {/* Montée intermédiaire : pas d'heure de passage connue, vente à bord seulement. */}
                            {segment.online_boarding === false ? "Contactez l’agence" : segmentDepartureLabel(segment)}
                            {segmentPriceLines(segment, money).length > 0 && segment.online_boarding !== false && segmentPriceLines(segment, money).map((line) => <span key={line} style={{ display: 'block' }}>{line}</span>)}
                          </span>
                        </button>
                      ))}
                    </div>
                  )}
                </section>

                <section className="section-margin" id="prochains-departs">
                  <div className="head">
                    <div>
                      <h2>{searchDate ? "Départs trouvés" : "Départs du jour"}</h2>
                      <p className="sub">{searchDate ? "Départs de la date recherchée." : "Pour un autre jour, choisissez une date dans la recherche."}</p>
                    </div>
                    <button style={{ background: 'none', border: 'none', color: 'var(--blue)', fontWeight: 600, fontSize: '14px', cursor: 'pointer', marginBottom: '18px' }} onClick={() => setTab("billets")}>
                      Voir tous les départs →
                    </button>
                  </div>
                  
                  {filteredTrips.length === 0 ? (
                    <div style={{ textAlign: 'center', padding: '36px 20px', background: '#fff', borderRadius: '16px', border: '1px dashed var(--line)', color: 'var(--mute)' }}>
                      {nextAvailable ? (
                        <div>
                          <p style={{ color: 'var(--text)', fontWeight: 700, fontSize: '16px', marginBottom: '8px' }}>
                            Aucun départ ce jour. Prochain départ pour ce trajet : {nextAvailable.formatted_date} à {nextAvailable.formatted_time}
                          </p>
                          <button
                            type="button"
                            className="btn p"
                            style={{ marginTop: '10px' }}
                            onClick={() => {
                              setSearchDate(nextAvailable.date);
                              setSearchMessage("");
                              const query = new URLSearchParams({
                                origin: searchOrigin,
                                destination: searchDestination,
                                date: nextAvailable.date,
                              });
                              apiFetch<Trip[] | { results: Trip[]; next_available?: NextAvailable | null }>(`/client/trips/?${query.toString()}`, {}, false)
                                .then(payload => {
                                  const resTrips = Array.isArray(payload) ? payload : (payload.results || []);
                                  if (resTrips.length > 0) {
                                    setTrips(current => {
                                      const ids = new Set(resTrips.map(t => t.id));
                                      return [...resTrips, ...current.filter(t => !ids.has(t.id))];
                                    });
                                    setPreselectedTripId(String(resTrips[0].id));
                                  }
                                  setNextAvailable(null);
                                })
                                .catch(() => undefined);
                            }}
                          >
                            Voir le départ du {nextAvailable.formatted_date} à {nextAvailable.formatted_time} →
                          </button>
                        </div>
                      ) : (
                        <p>{searchDate ? "Aucun départ publié pour ces critères." : "Aucun départ aujourd’hui. Choisissez une date dans la recherche."}</p>
                      )}
                    </div>
                  ) : (
                    <div className="grid3">
                      {filteredTrips.slice(0, 6).map((trip) => (
                        <div key={trip.id} className="card dep">
                          <div className="r">
                            <h3>{trip.route_detail.label}</h3>
                            <span className={trip.available_seats > 0 ? "pill" : "pill ex"}>
                              {trip.available_seats > 0 ? "Places disponibles" : "Bientôt complet"}
                            </span>
                          </div>
                          <div className="d">Date : {formatDate(trip.departure_at)}</div>
                          <div className="times">
                            <span>Départ <b>{new Date(trip.departure_at).toLocaleTimeString('fr-FR', {hour: '2-digit', minute:'2-digit', timeZone: 'Africa/Porto-Novo'})}</b></span>
                            {trip.arrival_at && (
                              <span>Arrivée <b>{new Date(trip.arrival_at).toLocaleTimeString('fr-FR', {hour: '2-digit', minute:'2-digit', timeZone: 'Africa/Porto-Novo'})}</b></span>
                            )}
                          </div>
                          <div className="b">
                            <span className="price">{trip.current_fare ? money(trip.current_fare.amount, trip.current_fare.currency) : "Sur devis"}</span>
                            <button className="btn p s" onClick={() => { setPreselectedTripId(String(trip.id)); setTab("billets"); }}>Réserver</button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              </main>

              <div className="why">
                <div className="wrap whyg">
                  <div>
                    <h2>Pourquoi voyager avec AXIS ?</h2>
                    <p>Un parcours simple, de la réservation au contrôle du billet.</p>
                  </div>
                  <div>
                    <div className="ic"><TicketIcon /></div>
                    <h3>Billet électronique</h3>
                    <p>Recevez votre billet avec QR code sur votre téléphone.</p>
                  </div>
                  <div>
                    <div className="ic"><PhoneIcon /></div>
                    <h3>Paiement Mobile Money</h3>
                    <p>Payez en ligne, votre place est confirmée aussitôt.</p>
                  </div>
                  <div>
                    <div className="ic"><PackageIcon /></div>
                    <h3>Suivi de colis</h3>
                    <p>Suivez votre colis étape par étape jusqu'au retrait.</p>
                  </div>
                </div>
              </div>

              <main className="wrap">
                <section className="section-margin" style={{ paddingBottom: '60px' }}>
                  <h2>Nos services</h2>
                  <p className="sub">Voyage, colis et location depuis un seul compte.</p>
                  <div className="svc">
                    <div className="card" onClick={() => setTab("billets")}>
                      <div className="pic" style={ { backgroundImage: "url('/images/service-passenger.jpg')" } }></div>
                      <div>
                        <h3>Transport de voyageurs</h3>
                        <p>Réservez votre place pour vos voyages interurbains.</p>
                      </div>
                    </div>
                    <div className="card" onClick={() => setTab("colis")}>
                      <div className="pic" style={ { backgroundImage: "url('/images/service-parcel.jpg')" } }></div>
                      <div>
                        <h3>Suivi de colis</h3>
                        <p>Déposez à l'agence et suivez votre colis en ligne.</p>
                      </div>
                    </div>
                    <div className="card" onClick={() => setTab("location")}>
                      <div className="pic" style={{ display: 'grid', placeItems: 'center', color: 'var(--navy)' }}><CarIcon size={40} /></div>
                      <div>
                        <h3>Location de véhicules</h3>
                        <p>Véhicules et tarifs à confirmer avec Axis.</p>
                      </div>
                    </div>
                  </div>
                </section>
              </main>
            </>
          )}

          {tab === "billets" && (
            <main className="wrap section-margin" style={{ paddingBottom: '60px' }}>
              <h2>Billetterie & Réservation</h2>

              <p className="sub">Trouvez un départ, choisissez votre siège (facultatif) et recevez votre billet électronique.</p>
              <p className="sub"><a href="/billet/retrouver" style={{ color: 'var(--blue)', fontWeight: 600 }}>Vous avez déjà un billet ? Retrouvez-le avec sa référence et votre téléphone →</a></p>
              <Tickets user={user} trips={trips} locations={locations} tickets={tickets} bookings={bookings} paymentMethods={paymentMethods} onAuthenticated={loadPrivate} onChanged={loadPrivate} preselectedTripId={preselectedTripId} searchOrigin={searchOrigin} searchDestination={searchDestination} searchPassengers={committedSearch?.passengers ?? searchPassengers}
                dayTrips={dayTrips} nextAvailable={nextAvailable} onEditSearch={editSearch}
                searchLabel={committedSearch ? searchSummary(locations.find((l) => String(l.id) === committedSearch.origin)?.name ?? "", locations.find((l) => String(l.id) === committedSearch.destination)?.name ?? "", committedSearch.date, committedSearch.passengers) : ""}
                searchDate={committedSearch?.date ?? ""}
                onPickDay={(day) => committedSearch && void runSearch(committedSearch.origin, committedSearch.destination, day, committedSearch.passengers)} />

            </main>
          )}
          
          {tab === "colis" && (
            <main className="wrap section-margin" style={{ paddingBottom: '60px' }}>
              <h2>Suivi de colis</h2>
              <p className="sub">Suivez l'acheminement de votre colis avec son code de suivi.</p>
              <Parcels />
            </main>
          )}

          {tab === "location" && (
            <main className="wrap section-margin" style={{ paddingBottom: '60px' }}>
              <h2>Location de véhicules</h2>
              <p className="sub">Découvrez notre flotte et effectuez une demande de réservation.</p>
              <Rentals user={user} vehicles={vehicles} rentals={rentals} onAuthenticated={loadPrivate} onChanged={loadPrivate} />
            </main>
          )}

          {tab === "profil" && (
            <main className="wrap section-margin" style={{ paddingBottom: '60px' }}>
              <h2>Espace personnel</h2>
              <p className="sub">Gérez votre compte, vos réservations et vos préférences.</p>
              <Profile user={user} tickets={tickets} parcels={parcels} rentals={rentals} onAuthenticated={loadPrivate} onLogout={logout} />
            </main>
          )}
        </>
      )}

      <footer>
        <div className="wrap">
          <div className="fg">
            <div>
              <a className="logo" style={{ color: '#fff' }} href="#">
                <img src="/images/axis-emblem.png" alt="" width={192} height={192} />AXIS Transport
              </a>
              <p style={{ marginTop: '10px', opacity: '.8' }}>Voyager, expédier, louer.</p>
            </div>
            <div>
              <h4>Navigation</h4>
              <button style={{ display: 'block', margin: '0 0 6px 0', background: 'none', border: 'none', color: 'inherit', cursor: 'pointer', textAlign: 'left', opacity: 0.8 }} onClick={() => setTab("accueil")}>Accueil</button>
              <button style={{ display: 'block', margin: '0 0 6px 0', background: 'none', border: 'none', color: 'inherit', cursor: 'pointer', textAlign: 'left', opacity: 0.8 }} onClick={() => setTab("billets")}>Billets</button>
              <button style={{ display: 'block', margin: '0 0 6px 0', background: 'none', border: 'none', color: 'inherit', cursor: 'pointer', textAlign: 'left', opacity: 0.8 }} onClick={() => setTab("colis")}>Colis</button>
              <button style={{ display: 'block', margin: '0 0 6px 0', background: 'none', border: 'none', color: 'inherit', cursor: 'pointer', textAlign: 'left', opacity: 0.8 }} onClick={() => setTab("location")}>Location</button>
            </div>
            <div>
              <h4>À propos</h4>
              <a href="#">Notre histoire</a>
              <a href="#">Notre axe</a>
            </div>
            <div>
              <h4>Assistance</h4>
              <a href="#">FAQ</a>
              <a href="#">Suivi de colis</a>
            </div>
            <div>
              <h4>Contact</h4>
              {contact.contact_phone && <p style={{ opacity: '.8', marginBottom: '6px' }}>Téléphone : <PhoneText value={contact.contact_phone} /></p>}
              {contact.contact_whatsapp && <p style={{ opacity: '.8', marginBottom: '10px', display: 'flex', alignItems: 'center', gap: '8px' }}>WhatsApp : {contact.contact_whatsapp} <WhatsAppIcon value={contact.contact_whatsapp} /></p>}
              {phoneHref(contact.contact_phone) && <a className="btn s" href={phoneHref(contact.contact_phone)!}>Appeler</a>}
            </div>
          </div>
          <div className="copy">© {new Date().getFullYear()} AXIS Transport · <a href="/privacy">Politique de confidentialité</a> · <a href="/suppression-compte">Suppression de compte</a> · <a href="/conditions-de-vente">Conditions de vente</a></div>
        </div>
      </footer>
      <ClientTabBar current={tab} onSelect={setTab} />
    </div>
  );
}

// ==============================================
// SUB-COMPONENTS FOR TABS (Billets, Colis, Location, Profil)
// Using standard tailwind / inline styles to match the template UI within cards.
// ==============================================

type Quote = Omit<Checkout, "transaction_id" | "payment_url" | "simulated">;
type BookingPayload = Booking & { guest_access_token?: string };

function Tickets({
  user,
  trips,
  locations,
  tickets,
  bookings = [],
  paymentMethods,
  onAuthenticated,
  onChanged,
  preselectedTripId = "",
  searchOrigin = "",
  searchDestination = "",
  searchPassengers = 0,
  dayTrips = null,
  nextAvailable = null,
  onEditSearch,
  searchLabel = "",
  searchDate = "",
  onPickDay,
}: {
  user: User | null;
  trips: Trip[];
  locations: Location[];
  tickets: Ticket[];
  bookings?: Booking[];
  paymentMethods: PaymentMethod[];
  onAuthenticated: () => Promise<void>;
  onChanged: () => Promise<void>;
  preselectedTripId?: string;
  searchOrigin?: string;
  searchDestination?: string;
  /** Nombre choisi dans la recherche (0 : aucun) ; prioritaire sur le formulaire. */
  searchPassengers?: number;
  /** Départs du jour recherché sur l'accueil (null : aucune recherche validée). */
  dayTrips?: Trip[] | null;
  nextAvailable?: NextAvailable | null;
  onEditSearch?: () => void;
  /** Résumé « Parakou → Savè · 19/11 · 1 passager » de la recherche validée. */
  searchLabel?: string;
  searchDate?: string;
  onPickDay?: (day: string) => void;
}) {
  const [tripId, setTripId] = useState(preselectedTripId || "");
  const [originId, setOriginId] = useState(searchOrigin || "");
  const [destinationId, setDestinationId] = useState(searchDestination || "");
  // Tronçons de la page de réservation : tous ceux qui ont un tarif (scope=all), montée intermédiaire signalée.
  const [routeSegments, setRouteSegments] = useState<SegmentOffer[]>([]);
  const [segmentKey, setSegmentKey] = useState("");
  const [segmentTrips, setSegmentTrips] = useState<Trip[]>([]);
  const [segmentTripsLoading, setSegmentTripsLoading] = useState(false);
  const [pickedDay, setPickedDay] = useState("");
  // Étapes du formulaire, comme les sites de car : 1 départ, 2 passagers, 3 récapitulatif (puis paiement).
  const [formStep, setFormStep] = useState<1 | 2 | 3>(1);
  const [showSeatMap, setShowSeatMap] = useState(false);
  // Plus de départ choisi (nouveau trajet, nouvelle réservation) : retour à la première étape.
  useEffect(() => { if (!tripId) setFormStep(1); }, [tripId]);
  const keyOf = (segment: SegmentOffer) => `${segment.origin_id}-${segment.destination_id}`;
  const chosenSegment = routeSegments.find((segment) => keyOf(segment) === segmentKey) || null;

  useEffect(() => {
    let cancelled = false;
    // Les deux sens d'un coup : le client choisit seulement sa ville de départ et sa ville d'arrivée.
    const read = (direction: SegmentDirection) =>
      apiFetch<{ segments: SegmentOffer[] }>(`/client/segments/?direction=${direction}&scope=all`, {}, false).then((payload) => payload.segments || []);
    Promise.all([read("aller"), read("retour")])
      .then(([outward, back]) => { if (!cancelled) setRouteSegments([...outward, ...back]); })
      .catch(() => { if (!cancelled) setRouteSegments([]); });
    return () => { cancelled = true; };
  }, []);
  // Villes de départ (ordre de la ligne), puis arrivées possibles depuis la ville choisie.
  const departureCities = routeSegments.reduce<{ id: number; name: string }[]>((list, segment) => (
    list.some((city) => city.id === segment.origin_id) ? list : [...list, { id: segment.origin_id, name: segment.origin }]
  ), []);
  const arrivalSegments = routeSegments.filter((segment) => String(segment.origin_id) === originId);
  function pickCities(origin: string, destination: string) {
    setOriginId(origin);
    setDestinationId(destination);
    const segment = routeSegments.find((item) => String(item.origin_id) === origin && String(item.destination_id) === destination);
    if (segment) chooseSegment(keyOf(segment));
    else { setSegmentKey(""); setTripId(""); setSegmentTrips([]); }
  }

  // Choix d'un tronçon : ses départs viennent du serveur ; une montée intermédiaire ne se vend pas en ligne.
  function chooseSegment(key: string) {
    setSegmentKey(key);
    setTripId("");
    setSegmentTrips([]);
    setPickedDay("");
    const segment = routeSegments.find((item) => keyOf(item) === key);
    if (!segment) return;
    setOriginId(String(segment.origin_id));
    setDestinationId(String(segment.destination_id));
    if (!segment.online_boarding) return;
    setSegmentTripsLoading(true);
    const query = new URLSearchParams({ origin: String(segment.origin_id), destination: String(segment.destination_id) });
    apiFetch<Trip[] | { results: Trip[] }>(`/client/trips/?${query.toString()}`, {}, false)
      .then((payload) => setSegmentTrips(Array.isArray(payload) ? payload : payload.results || []))
      .catch(() => setSegmentTrips([]))
      .finally(() => setSegmentTripsLoading(false));
  }

  // Arrivée depuis l'accueil (départ déjà choisi) : le tronçon et la date correspondants sont présélectionnés.
  useEffect(() => {
    if (!preselectedTripId || segmentKey || routeSegments.length === 0) return;
    const trip = trips.find((item) => String(item.id) === preselectedTripId);
    if (!trip) return;
    const origin = searchOrigin || String(trip.route_detail.origin);
    const destination = searchDestination || String(trip.route_detail.destination);
    const segment = routeSegments.find((item) => String(item.origin_id) === origin && String(item.destination_id) === destination);
    if (segment) {
      chooseSegment(keyOf(segment));
      setTripId(preselectedTripId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preselectedTripId, routeSegments]);

  const [boardingPointId, setBoardingPointId] = useState("");
  const [alightingPointId, setAlightingPointId] = useState("");

  const defaultUserFullName = user
    ? [user.first_name, user.last_name].filter(Boolean).join(" ") || user.username
    : "";

  useEffect(() => {
    if (preselectedTripId) setTripId(preselectedTripId);
  }, [preselectedTripId]);

  useEffect(() => {
    if (searchOrigin) setOriginId(searchOrigin);
    if (searchDestination) setDestinationId(searchDestination);
  }, [searchOrigin, searchDestination]);
  const [paymentCheck, setPaymentCheck] = useState<{ ticketId: number; busy: boolean; text: string } | null>(null);
  const [seats, setSeats] = useState<Seat[]>([]);
  const [passengers, setPassengers] = useState<PassengerItem[]>(() => [
    { seatId: null, seatNumber: null, fullName: defaultUserFullName, phone: user?.phone || "" },
  ]);
  const selectedSeatIds = passengers.map((p) => p.seatId).filter((id): id is number => id !== null);
  const [contactPhone, setContactPhone] = useState("");
  const [emergencyContact, setEmergencyContact] = useState("");
  const [termsAccepted, setTermsAccepted] = useState(false);
  const [pendingBooking, setPendingBooking] = useState<BookingPayload | null>(null);
  const [pendingTickets, setPendingTickets] = useState<Ticket[]>([]);
  const [checkout, setCheckout] = useState<Checkout | null>(null);
  // Réservation en cours. Sans compte, le serveur renvoie un jeton qui autorise le paiement.
  const [booking, setBooking] = useState<{ id: number; token: string | null } | null>(null);
  // Montants calculés par le serveur : avant la réservation (par trajet), puis pour la réservation en cours.
  const [tripQuotes, setTripQuotes] = useState<Quote[]>([]);
  const [bookingQuotes, setBookingQuotes] = useState<Quote[]>([]);
  const [paymentFailed, setPaymentFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  // Verrou immédiat contre le double clic : l'état « busy » n'est visible qu'au rendu suivant.
  const locked = useRef(false);
  // Dernière vérification automatique du paiement (retour au premier plan) ; voir shouldAutoVerify.
  const lastAutoVerify = useRef<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [message, setMessage] = useState("");
  // Le même départ peut être connu pour un autre trajet : la réponse du trajet demandé passe avant la liste générale.
  const selectedTrip = segmentTrips.find((trip) => String(trip.id) === tripId) || dayTrips?.find((trip) => String(trip.id) === tripId) || trips.find((trip) => String(trip.id) === tripId);
  const effectiveOriginId = originId || searchOrigin || (selectedTrip ? String(selectedTrip.route_detail.origin) : "");
  // Le serveur dit si ce départ s'achète en ligne pour ce trajet (règles, heure limite, montée en cours de ligne).
  const onboardOnly = !!selectedTrip && selectedTrip.online_sale?.allowed === false;
  // Vente fermée : on ne fait pas saisir les passagers pour refuser à la fin.
  useEffect(() => { if (onboardOnly) setFormStep(1); }, [onboardOnly, formStep]);
  const refusalMessage = selectedTrip?.online_sale?.message || CONTACT_AGENCY_MESSAGE;
  const effectiveDestId = destinationId || searchDestination || (selectedTrip ? String(selectedTrip.route_detail.destination) : "");

  const getActivePointsForCity = useCallback((cityIdStr: string) => {
    if (!cityIdStr) return [];
    const numId = Number(cityIdStr);
    const fromStop = selectedTrip?.route_detail?.stops?.find((s) => s.id === numId || s.location_id === numId);
    if (fromStop?.boarding_points) return fromStop.boarding_points.filter((p) => p.active);
    if (selectedTrip?.route_detail?.origin === numId && selectedTrip.route_detail.origin_detail?.boarding_points) {
      return selectedTrip.route_detail.origin_detail.boarding_points.filter((p) => p.active);
    }
    if (selectedTrip?.route_detail?.destination === numId && selectedTrip.route_detail.destination_detail?.boarding_points) {
      return selectedTrip.route_detail.destination_detail.boarding_points.filter((p) => p.active);
    }
    const fromLoc = locations.find((l) => l.id === numId);
    return (fromLoc?.boarding_points || []).filter((p) => p.active);
  }, [selectedTrip, locations]);

  const activeBoardingPoints = getActivePointsForCity(effectiveOriginId);
  const activeAlightingPoints = getActivePointsForCity(effectiveDestId);

  useEffect(() => {
    if (activeBoardingPoints.length === 1) {
      setBoardingPointId(String(activeBoardingPoints[0].id));
    } else if (activeBoardingPoints.length === 0) {
      setBoardingPointId("");
    } else if (!activeBoardingPoints.some((p) => String(p.id) === boardingPointId)) {
      setBoardingPointId("");
    }
  }, [effectiveOriginId, activeBoardingPoints, boardingPointId]);

  useEffect(() => {
    if (activeAlightingPoints.length === 1) {
      setAlightingPointId(String(activeAlightingPoints[0].id));
    } else if (activeAlightingPoints.length === 0) {
      setAlightingPointId("");
    } else if (!activeAlightingPoints.some((p) => String(p.id) === alightingPointId)) {
      setAlightingPointId("");
    }
  }, [effectiveDestId, activeAlightingPoints, alightingPointId]);
  // Le nombre choisi dans la recherche prime ; il reste modifiable ensuite dans le formulaire.
  useEffect(() => {
    if (!searchPassengers) return;
    setPassengers((prev) => resizePassengers(prev, searchPassengers, (index) => ({
      seatId: null,
      seatNumber: null,
      fullName: index === 0 ? defaultUserFullName : "",
      phone: index === 0 ? (user?.phone || "") : "",
    })));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchPassengers, preselectedTripId]);
  const boardingCity = locations.find((l) => String(l.id) === effectiveOriginId)?.name || "";
  const alightingCity = locations.find((l) => String(l.id) === effectiveDestId)?.name || "";
  const onlineMethods = paymentMethods.filter((method) => method.online);
  // Un seul moyen de paiement en ligne : une seule action « Payer [total] ». Plusieurs : le choix reste à l'écran.
  const singleQuote = tripQuotes.length === 1 ? tripQuotes[0] : null;
  const pending = pendingTickets[0] ?? null;
  const held = pending?.status === "HELD";
  // Un billet vient d'être émis : le formulaire ne propose plus de payer tant que l'on n'a pas choisi « Acheter un autre billet ».
  const issued = pending?.status === "ISSUED";
  const access = (current: { token: string | null }): Record<string, string> => (current.token ? { "X-Booking-Token": current.token } : {});

  useEffect(() => {
    if (user) {
      setContactPhone((current) => current || user.phone || "");
      setPassengers((prev) => {
        if (prev.length === 0) {
          return [{ seatId: null, seatNumber: null, fullName: defaultUserFullName, phone: user.phone || "" }];
        }
        if (prev.length === 1 && !prev[0].fullName.trim()) {
          return [{ ...prev[0], fullName: defaultUserFullName, phone: prev[0].phone || user.phone || "" }];
        }
        return prev;
      });
    }
  }, [user, defaultUserFullName]);

  // Au chargement, reprend la réservation conservée dans le navigateur (retour de la page de paiement,
  // onglet fermé, page rechargée). Un invité y accède par son jeton, un client connecté par son compte.
  useEffect(() => {
    const stored = loadGuestBooking();
    if (!stored || (!stored.token && !user)) return;
    let cancelled = false;
    apiFetch<BookingPayload>(`/client/bookings/${stored.id}/`, { headers: access(stored) }, !stored.token)
      .then((found) => {
        if (cancelled || !found.tickets.length) return;
        const first = found.tickets[0];
        if (first.status !== "HELD" && first.status !== "ISSUED") { clearGuestBooking(); return; }
        setBooking({ id: stored.id, token: stored.token });
        setPendingBooking(found);
        setPendingTickets(found.tickets);
        setBookingQuotes(found.payment_quotes);
        const quote = found.payment_quotes.find((item) => item.payment_method === stored.paymentMethod);
        const restored = first.status === "HELD" && quote && stored.transactionId
          ? { ...quote, transaction_id: stored.transactionId, payment_url: stored.paymentUrl ?? null, simulated: false }
          : null;
        if (restored) setCheckout(restored);
        setMessage(first.status === "ISSUED" ? "Vos billets sont prêts." : "Réservation retrouvée. Finalisez le paiement avant l’expiration.");
        // Paiement déjà lancé (retour de la page de paiement) : le serveur le vérifie tout de suite.
        if (restored) { lastAutoVerify.current = Date.now(); void confirmPayment(restored, { id: stored.id, token: stored.token }); }
      })
      .catch((reason) => { if ((reason as { status?: number }).status === 403 || (reason as { status?: number }).status === 404) clearGuestBooking(); });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user]);

  // Retour au premier plan avec un paiement en cours : le serveur vérifie le paiement, sans clic.
  // Pas pendant une action en cours (dialogue de paiement ouvert), ni plus d'une fois toutes les 5 s.
  useEffect(() => {
    if (!held || !checkout || !booking || paymentFailed) return;
    const check = () => {
      if (document.visibilityState !== "visible" || locked.current) return;
      if (!shouldAutoVerify(lastAutoVerify.current, Date.now())) return;
      lastAutoVerify.current = Date.now();
      void confirmPayment(checkout, booking);
    };
    document.addEventListener("visibilitychange", check);
    window.addEventListener("focus", check);
    return () => { document.removeEventListener("visibilitychange", check); window.removeEventListener("focus", check); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [held, checkout, booking, paymentFailed]);

  // Revenu par le bouton « retour » du navigateur depuis la page de paiement : la page peut être restaurée telle quelle.
  useEffect(() => {
    const restore = (event: PageTransitionEvent) => { if (event.persisted) { locked.current = false; setBusy(false); setMessage(""); } };
    window.addEventListener("pageshow", restore);
    return () => window.removeEventListener("pageshow", restore);
  }, []);

  // Plan de sièges relu auprès du serveur : après une réservation ou un paiement, un siège pris n'est plus proposé.
  const loadSeats = useCallback(async () => {
    if (!tripId) { setSeats([]); return; }
    try { setSeats(await apiList<Seat>(`/client/seats/?trip=${tripId}`, false)); } catch (reason) { setMessage(reason instanceof Error ? reason.message : "Plan de sièges indisponible."); }
  }, [tripId]);

  useEffect(() => { void loadSeats(); }, [loadSeats]);

  // Total à payer pour le trajet choisi et le nombre de passagers, demandé au serveur avant toute réservation.
  useEffect(() => {
    setTripQuotes([]);
    if (!tripId) return;
    const count = Math.max(1, passengers.length);
    let cancelled = false;
    const params = new URLSearchParams({ passengers: String(count) });
    const orig = originId || searchOrigin;
    const dest = destinationId || searchDestination;
    if (orig) params.set("origin", orig);
    if (dest) params.set("destination", dest);
    apiFetch<Quote[]>(`/client/trips/${tripId}/payment-quotes/?${params.toString()}`, {}, false).then((quotes) => { if (!cancelled) setTripQuotes(quotes); }).catch((reason) => { if (!cancelled && isSegmentFareMissing(reason)) setMessage(SEGMENT_FARE_MISSING_MESSAGE); });
    return () => { cancelled = true; };
  }, [tripId, passengers.length, originId, destinationId, searchOrigin, searchDestination]);

  function handleToggleSeat(seat: Seat) {
    setPassengers((prev) => {
      const existingIdx = prev.findIndex((p) => p.seatId === seat.id);
      if (existingIdx !== -1) {
        const updated = [...prev];
        updated[existingIdx] = { ...updated[existingIdx], seatId: null, seatNumber: null };
        return updated;
      }
      const emptySeatIdx = prev.findIndex((p) => p.seatId === null);
      if (emptySeatIdx !== -1) {
        const updated = [...prev];
        updated[emptySeatIdx] = { ...updated[emptySeatIdx], seatId: seat.id, seatNumber: seat.number };
        return updated;
      }
      if (prev.length >= 8) return prev;
      return [
        ...prev,
        {
          seatId: seat.id,
          seatNumber: seat.number,
          fullName: prev.length === 0 ? defaultUserFullName : "",
          phone: prev.length === 0 ? (user?.phone || contactPhone) : "",
        },
      ];
    });
  }

  function handleAddPassenger() {
    setPassengers((prev) => {
      if (prev.length >= 8) return prev;
      return [
        ...prev,
        {
          seatId: null,
          seatNumber: null,
          fullName: prev.length === 0 ? defaultUserFullName : "",
          phone: prev.length === 0 ? (user?.phone || contactPhone) : "",
        },
      ];
    });
  }

  function handleRemovePassenger(index: number) {
    setPassengers((prev) => {
      if (prev.length <= 1) return prev;
      return prev.filter((_, idx) => idx !== index);
    });
  }

  function handleClearSeat(index: number) {
    setPassengers((prev) => {
      const updated = [...prev];
      if (updated[index]) {
        updated[index] = { ...updated[index], seatId: null, seatNumber: null };
      }
      return updated;
    });
  }

  function handlePassengerChange(index: number, field: "fullName" | "phone", value: string) {
    setPassengers((prev) => {
      const updated = [...prev];
      if (updated[index]) {
        updated[index] = { ...updated[index], [field]: value };
      }
      return updated;
    });
  }

  // Compte à rebours de la tenue du siège (et pour « Mes réservations »).
  const hasHeldBookings = bookings.some((b) => b.status === "HELD");
  const expiresAt = held && pending?.reservation_expires_at ? new Date(pending.reservation_expires_at).getTime() : null;
  useEffect(() => {
    if (!expiresAt && !hasHeldBookings) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [expiresAt, hasHeldBookings]);
  const remainingSeconds = expiresAt ? Math.max(0, Math.floor((expiresAt - now) / 1000)) : null;
  const expired = remainingSeconds === 0;
  useEffect(() => { if (expired) void loadSeats(); }, [expired, loadSeats]);

  function forget() {
    clearGuestBooking();
    setBooking(null); setPendingBooking(null); setPendingTickets([]); setCheckout(null); setBookingQuotes([]); setPaymentFailed(false); setMessage("");
    setPassengers([{ seatId: null, seatNumber: null, fullName: defaultUserFullName, phone: user?.phone || "" }]);
    void loadSeats();
  }

  // Repart d'un formulaire vierge après un achat. Sans compte, le billet n'est gardé nulle part sur le site :
  // on demande confirmation avant de ne plus le proposer.
  function buyAnother() {
    if (!user && !window.confirm("Avez-vous téléchargé vos billets ? Sans compte, ils ne seront plus proposés sur cette page.")) return;
    forget();
  }

  // Annulation d'une réservation non payée : le serveur libère le siège tout de suite.
  async function cancelBooking(targetBooking?: { id: number; token: string | null }) {
    const target = targetBooking ?? booking;
    if (locked.current || !target) return;
    if (!window.confirm("Annuler cette réservation ? Les sièges seront libérés.")) return;
    locked.current = true;
    setBusy(true);
    try {
      await apiFetch(`/client/bookings/${target.id}/cancel/`, { method: "POST", headers: access(target) }, !target.token);
      if (!targetBooking || (booking && booking.id === target.id)) {
        forget();
      }
      setMessage("Réservation annulée. Les sièges sont libérés.");
      await Promise.all([onChanged(), loadSeats()]);
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "Annulation impossible."); }
    finally { locked.current = false; setBusy(false); }
  }

  async function resumeBookingFromList(b: Booking) {
    setBooking({ id: b.id, token: null });
    setPendingBooking(b);
    setPendingTickets(b.tickets);
    setBookingQuotes(b.payment_quotes);
    setCheckout(null);
    const onlineMethod = onlineMethods[0];
    if (onlineMethod) {
      locked.current = true;
      setBusy(true);
      setMessage("");
      const redirecting = await openPayment({ id: b.id, token: null }, onlineMethod.id);
      if (!redirecting) {
        locked.current = false;
        setBusy(false);
      }
    }
  }

  async function createBooking() {
    if (passengers.length === 0) throw new Error("Veuillez renseigner au moins un passager.");
    for (let i = 0; i < passengers.length; i++) {
      if (!passengers[i].fullName.trim()) {
        throw new Error(`Veuillez renseigner le nom du passager ${i + 1}.`);
      }
    }
    if (activeBoardingPoints.length > 1 && !boardingPointId) {
      throw new Error("Veuillez choisir un point d’embarquement.");
    }
    if (activeAlightingPoints.length > 1 && !alightingPointId) {
      throw new Error("Veuillez choisir un point de débarquement.");
    }
    const orig = originId || searchOrigin;
    const dest = destinationId || searchDestination;
    const payload = {
      trip: Number(tripId),
      contact_phone: contactPhone || passengers[0]?.phone || "",
      emergency_contact: emergencyContact.trim(),
      terms_version: termsAccepted ? SALES_TERMS_VERSION : "",
      // Montant affiché : le serveur refuse si le prix a changé entre-temps (minuit, réglage).
      expected_amount: tripQuotes[0] ? Math.round(Number(tripQuotes[0].amount)) : undefined,
      origin: orig || undefined,
      destination: dest || undefined,
      boarding_point_id: boardingPointId ? Number(boardingPointId) : undefined,
      alighting_point_id: alightingPointId ? Number(alightingPointId) : undefined,
      passengers: passengers.map((p) => ({
        full_name: p.fullName.trim(),
        phone: p.phone.trim() || contactPhone,
        ...(p.seatId !== null ? { seat: p.seatId } : {}),
      })),
    };
    const created = await apiFetch<BookingPayload>("/client/bookings/", { method: "POST", body: JSON.stringify(payload) }, !!user);
    const current = { id: created.id, token: created.guest_access_token ?? null };
    saveGuestBooking(current.id, current.token);
    setBooking(current);
    setPendingBooking(created);
    setPendingTickets(created.tickets);
    setBookingQuotes(created.payment_quotes);
    setCheckout(null);
    setPassengers([{ seatId: null, seatNumber: null, fullName: defaultUserFullName, phone: user?.phone || "" }]);
    void Promise.all([onChanged(), loadSeats()]);
    return current;
  }

  // Paiement dans la page (PWA comprise) sur la transaction créée par le serveur ; rien n'est émis ici.
  // Renvoie true si la page de paiement a été ouverte par redirection (la page courante est quittée).
  async function startPayment(created: Checkout, current: { id: number; token: string | null }) {
    if (embeddedPaymentAvailable(FEDAPAY_PUBLIC_KEY, created)) {
      setMessage("Ouverture du paiement Mobile Money…");
      const outcome = await openEmbeddedPayment(FEDAPAY_PUBLIC_KEY, created.transaction_id);
      if (outcome === "completed") { await confirmPayment(created, current); return false; }
      if (outcome === "dismissed") { lastAutoVerify.current = Date.now(); setMessage(PAYMENT_DISMISSED_MESSAGE); return false; }
      // Script indisponible : repli par redirection, comme sans clé publique.
    }
    if (created.payment_url) {
      setMessage(PAYMENT_EMBEDDED_UNAVAILABLE_MESSAGE);
      window.location.assign(created.payment_url);
      return true;
    }
    await confirmPayment(created, current);
    return false;
  }

  // Reprise du paiement en cours (même transaction) : dans la page si possible, sinon la page de paiement.
  async function resumePayment() {
    if (locked.current || !booking || !checkout) return;
    locked.current = true;
    setBusy(true); setMessage("");
    const redirecting = await startPayment(checkout, booking);
    if (!redirecting) { locked.current = false; setBusy(false); }
  }

  // Le serveur crée la transaction et fixe le montant ; le site ouvre ensuite le paiement.
  async function openPayment(current: { id: number; token: string | null }, methodId: number) {
    setPaymentFailed(false);
    try {
      const created = await apiFetch<Checkout>(`/client/bookings/${current.id}/checkout/`, { method: "POST", headers: access(current), body: JSON.stringify({ payment_method: methodId }) }, !current.token);
      setCheckout(created);
      rememberGuestPayment(created.payment_method, created.transaction_id, created.payment_url);
      return await startPayment(created, current);
    } catch (reason) {
      // La réservation existe toujours : le client réessaie le paiement sur la même réservation.
      setPaymentFailed(true);
      setMessage(reason instanceof Error ? `Le paiement n’a pas pu démarrer : ${reason.message}` : "Le paiement n’a pas pu démarrer.");
    }
    return false;
  }

  // Action unique : réserver les sièges puis ouvrir le paiement, dans un seul enchaînement.
  async function payNow(event: FormEvent) {
    if (onboardOnly) { event.preventDefault(); return; }
    event.preventDefault();
    if (locked.current || held || !singleQuote) return;
    locked.current = true;
    setBusy(true); setMessage("");
    let redirecting = false;
    try {
      const current = await createBooking();
      redirecting = await openPayment(current, singleQuote.payment_method);
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Réservation impossible.");
      void loadSeats();
    } finally {
      if (!redirecting) { locked.current = false; setBusy(false); }
    }
  }

  // Plusieurs moyens de paiement en ligne (ou aucun) : la réservation d'abord, le choix du moyen ensuite.
  async function reserveOnly(event: FormEvent) {
    if (onboardOnly) { event.preventDefault(); return; }
    event.preventDefault();
    if (locked.current || held) return;
    locked.current = true;
    setBusy(true); setMessage("");
    try {
      await createBooking();
      setMessage("Sièges réservés temporairement. Finalisez le paiement avant l’expiration.");
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Réservation impossible.");
      void loadSeats();
    }
    finally { locked.current = false; setBusy(false); }
  }

  // Payer, réessayer ou reprendre le paiement de la réservation en cours : jamais de seconde réservation.
  async function payHeld(methodId: number) {
    if (locked.current || !booking) return;
    locked.current = true;
    setBusy(true); setMessage("");
    const redirecting = await openPayment(booking, methodId);
    if (!redirecting) { locked.current = false; setBusy(false); }
  }

  // « Vérifier mon paiement » depuis la liste : le serveur relit la transaction chez FedaPay, rien n'est décidé ici.
  async function checkTicketPayment(ticket: Ticket) {
    if (!ticket.booking) return;
    setPaymentCheck({ ticketId: ticket.id, busy: true, text: "Vérification du paiement…" });
    try {
      const found = await apiFetch<BookingPayload>(`/client/bookings/${ticket.booking}/refresh-payment/`, { method: "POST", body: "{}" });
      const confirmed = found.tickets.some((item) => item.id === ticket.id && item.status === "ISSUED");
      setPaymentCheck({ ticketId: ticket.id, busy: false, text: confirmed ? "Paiement confirmé : votre billet est prêt." : "Paiement pas encore confirmé. Réessayez dans un instant." });
      if (confirmed) await onChanged();
    } catch (reason) {
      setPaymentCheck({ ticketId: ticket.id, busy: false, text: reason instanceof Error ? reason.message : "Vérification impossible. Réessayez." });
    }
  }

  async function confirmPayment(current: Checkout | null = checkout, target: { id: number; token: string | null } | null = booking) {
    if (!current || !target) return;
    // La vérification interroge le prestataire : elle peut prendre plusieurs secondes.
    setBusy(true);
    setMessage("Vérification du paiement…");
    try {
      const response = await apiFetch<{ booking: BookingPayload }>(`/client/bookings/${target.id}/pay/`, { method: "POST", headers: access(target), body: JSON.stringify({ payment_method: current.payment_method, external_reference: current.transaction_id }) }, !target.token);
      setPendingBooking(response.booking);
      setPendingTickets(response.booking.tickets);
      setCheckout(null);
      setMessage("Paiement confirmé, billet(s) émis.");
      setPassengers([{ seatId: null, seatNumber: null, fullName: defaultUserFullName, phone: user?.phone || "" }]);
      await Promise.all([onChanged(), loadSeats()]);
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "Paiement non confirmé."); }
    finally { locked.current = false; setBusy(false); }
  }

  // Le serveur chiffre tous les moyens actifs ; seuls ceux payables en ligne sont proposés ici.
  const payableQuotes = bookingQuotes.filter((item) => onlineMethods.some((method) => method.id === item.payment_method));
  const heldQuote = payableQuotes.find((item) => item.payment_method === checkout?.payment_method) ?? (payableQuotes.length === 1 ? payableQuotes[0] : null);
  const countdown = remainingSeconds === null ? "—" : `${Math.floor(remainingSeconds / 60)} min ${String(remainingSeconds % 60).padStart(2, "0")} s`;

  const currentStep = issued ? 5 : held ? 4 : formStep;
  const stepLabels = ["Départ", "Passagers", "Récapitulatif", "Paiement", "Billet"];
  // Recherche venue de l'accueil : résumé à la place des choix de sens, trajet et date (jamais à ressaisir).
  const summaryMode = Boolean(searchLabel) && dayTrips !== null;
  const noDeparture = summaryMode && (dayTrips?.length ?? 0) === 0 && !held && !issued;

  return (
    <div className="booking-layout">
      <div className="card">
        <h3>Réserver un billet</h3>
        {/* Indicateur d'étapes */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(5, minmax(0, 1fr))",
            gap: "8px",
            marginTop: "12px",
            marginBottom: "16px",
            fontSize: "12px",
            fontWeight: 700,
          }}
        >
          {stepLabels.map((label, index) => [index + 1, `${index + 1}. ${label}`] as const).map(([stepNum, stepLabel]) => {
            const active = currentStep === stepNum;
            const done = currentStep > (stepNum as number);
            return (
              <div
                key={stepNum}
                style={{
                  padding: "8px 10px",
                  borderRadius: "8px",
                  textAlign: "center",
                  background: active ? "var(--blue)" : done ? "var(--okbg)" : "var(--bg)",
                  color: active ? "#fff" : done ? "var(--ok)" : "var(--mute)",
                  border: active ? "1px solid var(--blue)" : "1px solid var(--line)",
                }}
              >
                {stepLabel}
              </div>
            );
          })}
        </div>
        <hr style={{ border: 0, borderBottom: '1px solid var(--line)', margin: '16px 0' }} />
        {summaryMode && (
          <div className="search-summary" role="status">
            <b>{searchLabel}</b>
            <button type="button" className="btn s" onClick={onEditSearch}>Modifier</button>
          </div>
        )}
        {noDeparture ? (
          <div className="no-departure">
            <p className="no-departure-title">Aucun départ ce jour pour ce trajet.</p>
            {nextAvailable && (
              <button type="button" className="btn p" onClick={() => onPickDay?.(nextAvailable.date)}>
                Voir le départ du {nextAvailable.formatted_date} à {nextAvailable.formatted_time}
              </button>
            )}
            {!nextAvailable && <p>Aucun autre départ n’est programmé pour le moment.</p>}
            <div className="day-nav">
              <button type="button" className="btn" disabled={!searchDate || shiftDayKey(searchDate, -1) < beninDateKey()} onClick={() => onPickDay?.(shiftDayKey(searchDate, -1))}>← Jour précédent</button>
              <button type="button" className="btn" disabled={!searchDate} onClick={() => onPickDay?.(shiftDayKey(searchDate, 1))}>Jour suivant →</button>
            </div>
          </div>
        ) : trips.length === 0 ? <p>Aucun trajet disponible.</p> : (
          <form onSubmit={singleQuote ? payNow : reserveOnly} className="f">
            {formStep === 1 && <>
            {summaryMode && (dayTrips?.length ?? 0) > 1 && (
              <>
                <label style={{ marginTop: '10px' }}>Heure du départ</label>
                <div className="day-trips">
                  {(dayTrips ?? []).map((trip) => (
                    <button key={trip.id} type="button" className={String(trip.id) === tripId ? "btn p" : "btn"} onClick={() => { setTripId(String(trip.id)); setFormStep(2); }}>
                      {formatDate(trip.departure_at)}
                    </button>
                  ))}
                </div>
              </>
            )}
            {!summaryMode && (<>
            {/* Départ, arrivée, puis les départs disponibles en cartes (heure, places, prix). */}
            <div className="trip-picker">
              <div>
                <label htmlFor="pick-origin">Départ</label>
                <SelectField id="pick-origin" value={originId} onChange={(e) => pickCities(e.target.value, "")} required>
                  <option value="">{routeSegments.length ? "Ville de départ" : "Chargement…"}</option>
                  {departureCities.map((city) => <option key={city.id} value={city.id}>{city.name}</option>)}
                </SelectField>
              </div>
              <button type="button" className="swap-btn" aria-label="Inverser le départ et l’arrivée" disabled={!originId || !destinationId}
                onClick={() => pickCities(destinationId, originId)}>
                <SwapIcon size={16} />
              </button>
              <div>
                <label htmlFor="pick-destination">Arrivée</label>
                <SelectField id="pick-destination" value={destinationId} onChange={(e) => pickCities(originId, e.target.value)} disabled={!originId} required>
                  <option value="">{originId ? "Ville d’arrivée" : "Choisissez d’abord le départ"}</option>
                  {arrivalSegments.map((segment) => <option key={segment.destination_id} value={segment.destination_id}>{segment.destination} · {money(segment.price_fcfa)}</option>)}
                </SelectField>
              </div>
            </div>

            {chosenSegment && !chosenSegment.online_boarding && (
              <p role="status" style={{ marginTop: '10px', padding: '12px 14px', borderRadius: '12px', background: 'var(--warnbg)', color: 'var(--warn)', fontWeight: 600 }}>
                {chosenSegment.origin} → {chosenSegment.destination} : {money(chosenSegment.price_fcfa)}. {CONTACT_AGENCY_MESSAGE} <AgencyLinks />
              </p>
            )}

            {chosenSegment?.online_boarding && (
              <>
                <p style={{ marginTop: '10px', fontSize: '14px' }}>{segmentPriceLines(chosenSegment, money).map((line) => <span key={line} style={{ display: 'block' }}>{line}</span>)}</p>
                <label style={{ marginTop: '14px' }}>Départs disponibles</label>
                {segmentTripsLoading ? (
                  <p style={{ color: 'var(--mute)' }}>Recherche des départs…</p>
                ) : segmentTrips.length === 0 ? (
                  <p style={{ color: 'var(--mute)' }}>Aucun départ programmé pour ce trajet.</p>
                ) : (
                  (() => {
                    // Jours qui ont au moins un départ (heure du Bénin), puis les heures du jour choisi.
                    const dayOf = (iso: string) => beninDateKey(new Date(iso));
                    const days = Array.from(new Set(segmentTrips.map((trip) => dayOf(trip.departure_at))));
                    const selectedDay = selectedTrip ? dayOf(selectedTrip.departure_at) : (pickedDay && days.includes(pickedDay) ? pickedDay : days[0]);
                    const today = beninDateKey();
                    const tomorrow = shiftDayKey(today, 1);
                    const dayLabel = (key: string) => {
                      const date = new Date(`${key}T12:00:00Z`);
                      const top = key === today ? "Aujourd’hui" : key === tomorrow ? "Demain" : date.toLocaleDateString("fr-FR", { weekday: "short", timeZone: "UTC" });
                      return { top, day: date.toLocaleDateString("fr-FR", { day: "numeric", timeZone: "UTC" }), month: date.toLocaleDateString("fr-FR", { month: "short", timeZone: "UTC" }) };
                    };
                    const time = (iso: string) => new Date(iso).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", timeZone: "Africa/Porto-Novo" });
                    return (
                      <>
                        <div className="day-strip" role="tablist" aria-label="Jour du départ">
                          {days.map((key) => {
                            const label = dayLabel(key);
                            return (
                              <button key={key} type="button" role="tab" aria-selected={key === selectedDay} className={key === selectedDay ? "day-chip on" : "day-chip"}
                                onClick={() => { setPickedDay(key); setTripId(""); }}>
                                <span className="day-chip-top">{label.top}</span>
                                <span className="day-chip-day">{label.day}</span>
                                <span className="day-chip-month">{label.month}</span>
                              </button>
                            );
                          })}
                        </div>
                        <div className="trip-cards">
                          {segmentTrips.filter((trip) => dayOf(trip.departure_at) === selectedDay).map((trip) => {
                            const full = trip.available_seats <= 0 || trip.online_sale?.allowed === false;
                            const chosen = String(trip.id) === tripId;
                            return (
                              <button key={trip.id} type="button" disabled={full} aria-pressed={chosen} className={chosen ? "trip-card on" : "trip-card"}
                                onClick={() => {
                                  setTripId(String(trip.id));
                                  setPassengers([{ seatId: null, seatNumber: null, fullName: defaultUserFullName, phone: user?.phone || "" }]);
                                  setFormStep(2);
                                }}>
                                <span className="trip-card-when">Départ {time(trip.departure_at)}</span>
                                <span className="trip-card-seats">{trip.online_sale?.allowed === false ? "Contactez l’agence" : full ? "Plus de place disponible, essayez une autre date" : `${trip.available_seats} place${trip.available_seats > 1 ? "s" : ""}`}</span>
                                <span className="trip-card-price">{trip.current_fare ? money(trip.current_fare.amount) : ""}</span>
                              </button>
                            );
                          })}
                        </div>
                      </>
                    );
                  })()
                )}
              </>
            )}

            </>)}
            {onboardOnly && selectedTrip && (
              <div className="agency-trip" role="status">
                {selectedTrip.current_fare && <strong className="agency-price">{money(selectedTrip.current_fare.amount)}</strong>}
                <span className="agency-badge">En agence</span>
                <p>Départ : <b>{formatDate(selectedTrip.departure_at)}</b></p>
                <p>{refusalMessage} <AgencyLinks /></p>
              </div>
            )}
            {tripId && !onboardOnly && (
              <button type="button" className="btn p" style={{ marginTop: '16px', width: '100%' }} onClick={() => setFormStep(2)}>Continuer</button>
            )}
            </>}

            {formStep === 2 && <>
            {selectedTrip && (
              <p className="step-recall">{formatDate(selectedTrip.departure_at)} · <button type="button" className="text-button" onClick={() => setFormStep(1)}>Changer de départ</button></p>
            )}
            {selectedTrip && (activeBoardingPoints.length > 0 || activeAlightingPoints.length > 0) && (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '12px', marginTop: '10px' }}>
                {activeBoardingPoints.length > 0 && (
                  <div>
                    <label htmlFor="boarding-point" style={{ fontSize: '13px' }}>{boardingFieldLabel("boarding", boardingCity)}</label>
                    {activeBoardingPoints.length === 1 ? (
                      <p id="boarding-point" style={{ margin: '4px 0 0', fontWeight: 600 }}>{activeBoardingPoints[0].name}</p>
                    ) : (
                      <>
                        <SelectField id="boarding-point" value={boardingPointId} onChange={(e) => setBoardingPointId(e.target.value)} required>
                          <option value="">Choisir un point…</option>
                          {activeBoardingPoints.map((pt) => (
                            <option key={pt.id} value={pt.id}>{pt.name}</option>
                          ))}
                        </SelectField>
                        <small style={{ color: 'var(--mute)', display: 'block', marginTop: '4px' }}>{BOARDING_POINT_HELP}</small>
                      </>
                    )}
                    {(() => {
                      // Itinéraire du point choisi (lien saisi dans /admin) ; nouvel onglet.
                      const chosen = activeBoardingPoints.length === 1 ? activeBoardingPoints[0] : activeBoardingPoints.find((p) => String(p.id) === boardingPointId);
                      return chosen?.map_url ? (
                        <a href={chosen.map_url} target="_blank" rel="noopener noreferrer" style={{ display: 'inline-block', marginTop: '6px', fontSize: '13px', fontWeight: 700 }}>Itinéraire</a>
                      ) : null;
                    })()}
                  </div>
                )}
                {activeAlightingPoints.length > 0 && (
                  <div>
                    <label htmlFor="alighting-point" style={{ fontSize: '13px' }}>{boardingFieldLabel("alighting", alightingCity)}</label>
                    {activeAlightingPoints.length === 1 ? (
                      <p id="alighting-point" style={{ margin: '4px 0 0', fontWeight: 600 }}>{activeAlightingPoints[0].name}</p>
                    ) : (
                      <>
                        <SelectField id="alighting-point" value={alightingPointId} onChange={(e) => setAlightingPointId(e.target.value)} required>
                          <option value="">Choisir un point…</option>
                          {activeAlightingPoints.map((pt) => (
                            <option key={pt.id} value={pt.id}>{pt.name}</option>
                          ))}
                        </SelectField>
                        <small style={{ color: 'var(--mute)', display: 'block', marginTop: '4px' }}>{BOARDING_POINT_HELP}</small>
                      </>
                    )}
                  </div>
                )}
              </div>
            )}
            
            {/* Place attribuée automatiquement ; le plan reste au choix de celui qui le veut. */}
            {seats.length > 0 && (
              <div className="seat-choice">
                <button type="button" className="text-button" aria-expanded={showSeatMap} onClick={() => setShowSeatMap(!showSeatMap)}>
                  {showSeatMap ? "Masquer le plan des places" : "Choisir ma place (facultatif)"}
                </button>
                {!showSeatMap && <small>Sans choix, la place est attribuée automatiquement.</small>}
                {showSeatMap && (
                  <div className="seat-map-compact">
                    <BusSeatMap seats={seats} selectedSeatIds={selectedSeatIds} onToggleSeat={handleToggleSeat} disabled={busy} />
                  </div>
                )}
              </div>
            )}

            <PassengerForm
              passengers={passengers}
              onPassengerChange={handlePassengerChange}
              onAddPassenger={handleAddPassenger}
              onRemovePassenger={handleRemovePassenger}
              onClearSeat={handleClearSeat}
              contactPhone={contactPhone}
              onContactPhoneChange={setContactPhone}
              emergencyContact={emergencyContact}
              onEmergencyContactChange={setEmergencyContact}
              isUserLoggedIn={Boolean(user)}
            />
            <div className="step-actions">
              <button type="button" className="btn" onClick={() => setFormStep(1)}>Retour</button>
              <button type="button" className="btn p" onClick={(event) => {
                // Champs obligatoires de cette étape (points de montée et de descente, contact) : contrôle du navigateur.
                if (!event.currentTarget.form?.reportValidity()) return;
                if (passengers.some((p) => !p.fullName.trim())) { setMessage("Indiquez le nom et le prénom de chaque passager."); return; }
                setMessage("");
                setFormStep(3);
              }}>Continuer</button>
            </div>
            </>}

            {formStep === 3 && <>

            {singleQuote && !held && !issued && (
              <div
                style={{
                  marginTop: "20px",
                  padding: "14px",
                  borderRadius: "10px",
                  background: "var(--bg)",
                  border: "1px solid var(--line)",
                  fontSize: "13px",
                }}
              >
                <div style={{ fontWeight: 700, color: "var(--navy)", marginBottom: "6px" }}>
                  Récapitulatif avant paiement
                </div>
                <div>
                  Trajet :{" "}
                  <b>
                    {(() => {
                      const stops = selectedTrip?.route_detail?.stops || [];
                      const origName = stops.find((s) => String(s.id) === originId)?.name || selectedTrip?.route_detail?.origin_detail?.name;
                      const destName = stops.find((s) => String(s.id) === destinationId)?.name || selectedTrip?.route_detail?.destination_detail?.name;
                      return origName && destName ? `${origName} → ${destName}` : selectedTrip?.route_detail?.label;
                    })()}
                  </b>
                </div>
                {selectedTrip && (
                  <div>
                    Date et passage : <b>{formatDate(selectedTrip.departure_at)}</b>
                  </div>
                )}
                <div style={{ marginTop: "6px" }}>
                  Passagers ({passengers.length}) :{" "}
                  {passengers
                    .map(
                      (p, idx) =>
                        `${p.fullName.trim() || `Passager ${idx + 1}`} (${
                          p.seatNumber ? `Siège ${p.seatNumber} — préférence` : "places attribuées après paiement"
                        })`
                    )
                    .join(" · ")}
                </div>
                <div style={{ marginTop: "6px", fontSize: "14px" }}>
                  Total à payer : <b>{money(singleQuote.total, singleQuote.currency)}</b>
                  {passengers.length > 1 && ` (${passengers.length} billets)`}
                </div>
              </div>
            )}
            {onboardOnly && !held && !issued && (
              <p role="status" style={{ marginTop: '16px', padding: '12px 14px', borderRadius: '12px', background: 'var(--warnbg)', color: 'var(--warn)', fontWeight: 600 }}>
                {refusalMessage} <AgencyLinks />
              </p>
            )}
            {!held && !issued && !onboardOnly && selectedTrip?.online_sale?.notice && <p role="status" style={{ marginTop: '12px', fontWeight: 600 }}>{selectedTrip.online_sale.notice}</p>}
            {!held && !issued && !onboardOnly && (
              <label style={{ display: 'flex', gap: '8px', alignItems: 'flex-start', marginTop: '14px', textTransform: 'none' }}>
                <input type="checkbox" required checked={termsAccepted} onChange={(e) => setTermsAccepted(e.target.checked)} style={{ width: 'auto', marginTop: '4px' }} />
                <span>J’accepte les <a href="/conditions-de-vente" target="_blank" rel="noopener">conditions de vente</a> : aucun remboursement, billet valable 15 jours, report à {money(1000)}.</span>
              </label>
            )}
            {!held && !issued && !onboardOnly && (singleQuote ? (
              <button className="btn p" style={{ marginTop: '16px', width: '100%' }} disabled={busy || !tripId || passengers.length === 0}>
                {busy ? "Patientez…" : !tripId ? "Choisissez un départ" : `Payer ${money(singleQuote.total, singleQuote.currency)}${passengers.length > 1 ? ` (${passengers.length} billets)` : ""}`}
              </button>
            ) : (
              <button className="btn p" style={{ marginTop: '24px', width: '100%' }} disabled={busy || !tripId || passengers.length === 0 || !selectedTrip?.current_fare}>
                {busy ? "Patientez…" : !tripId ? "Choisissez un départ" : <>Réserver {selectedTrip?.current_fare ? ` · ${passengers.length} place(s)` : ""}</>}
              </button>
            ))}
            {!held && !issued && <button type="button" className="text-button" style={{ marginTop: '10px' }} onClick={() => setFormStep(2)}>← Retour aux passagers</button>}
            </>}
          </form>
        )}
        
        {message && <div role="status" style={{ background: 'var(--tint)', color: 'var(--navy)', padding: '16px', borderRadius: '10px', marginTop: '20px' }}>{message}</div>}
        
        {held && pending && booking && (
          <div style={{ background: 'var(--warnbg)', color: 'var(--warn)', padding: '20px', borderRadius: '12px', marginTop: '20px', border: '1px solid #f2dfb6' }}>
            <p style={{ fontWeight: 'bold', marginBottom: '8px' }}>Récapitulatif de la réservation · {pendingBooking?.reference || pending.reference}</p>
            <div style={{ fontSize: '13px', display: 'grid', gap: '4px', marginBottom: '10px' }}>
              <div>Trajet : <b>{pending.segment_label || pending.trip_detail.route_detail.label}</b></div>
              <div>{pendingBooking?.departure_label || pending.departure_label || "Heure de passage"} : <b>{formatDate(pendingBooking?.effective_departure_at || pending.effective_departure_at || pending.trip_detail.departure_at)}</b></div>
              <div>Embarquement : <b>{pendingBooking?.origin_name || pending.origin_name || pending.trip_detail.route_detail.origin_detail.name}</b> · Débarquement : <b>{pendingBooking?.destination_name || pending.destination_name || pending.trip_detail.route_detail.destination_detail.name}</b></div>
              <div>
                Passagers & places :
                <ul style={{ margin: '4px 0 0 18px', padding: 0 }}>
                  {pendingTickets.map((t) => (
                    <li key={t.id}>
                      <b>{t.passenger_name}</b> —{" "}
                      {t.seat_preference === false
                        ? "places attribuées après paiement"
                        : `Siège N° ${t.seat_detail?.number ?? t.seat} (préférence)`}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
            {expired ? (
              <>
                <p style={{ fontSize: '14px', margin: '8px 0 16px' }}>Le délai de réservation est écoulé : les sièges ne sont plus tenus.</p>
                <button type="button" className="btn" onClick={forget}>Nouvelle réservation</button>
                {checkout && <button type="button" className="btn" style={{ marginLeft: '10px' }} disabled={busy} onClick={() => void confirmPayment()}>J’ai payé · vérifier</button>}
              </>
            ) : (
              <>
                <p style={{ fontSize: '14px', margin: '8px 0 16px' }}>Temps restant : <b>{countdown}</b></p>
                {heldQuote && (
                  <p style={{ fontSize: '14px', marginBottom: '12px' }}>
                    Total à payer : <b>{money(heldQuote.total, heldQuote.currency)}</b>
                    {pendingTickets.length > 1 && ` (${pendingTickets.length} billets)`}
                  </p>
                )}
                <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                  {checkout?.payment_url && !paymentFailed && (
                    embeddedPaymentAvailable(FEDAPAY_PUBLIC_KEY, checkout)
                      ? <button type="button" className="btn p" disabled={busy} onClick={() => void resumePayment()}>{busy ? "Patientez…" : "Reprendre le paiement"}</button>
                      : <a className="btn p" href={checkout.payment_url}>Reprendre le paiement</a>
                  )}
                  {(!checkout?.payment_url || paymentFailed) && payableQuotes.length === 1 && (
                    <button type="button" className="btn p" disabled={busy} onClick={() => void payHeld(payableQuotes[0].payment_method)}>
                      {busy ? "Patientez…" : paymentFailed ? "Réessayer le paiement" : `Payer ${money(payableQuotes[0].total, payableQuotes[0].currency)}`}
                    </button>
                  )}
                  {payableQuotes.length > 1 && onlineMethods.map((method) => (
                    <button key={method.id} type="button" className="btn" disabled={busy} onClick={() => void payHeld(method.id)}>Payer avec {method.label}</button>
                  ))}
                  {checkout && <button type="button" className="btn" disabled={busy} onClick={() => void confirmPayment()}>J’ai payé · vérifier</button>}
                  <button type="button" className="btn" disabled={busy} onClick={() => void cancelBooking()} style={{ borderColor: '#B42318', color: '#B42318' }}>Annuler la réservation</button>
                </div>
                {payableQuotes.length === 0 && <p style={{ fontSize: '14px' }}>Aucun paiement en ligne n’est disponible. Réglez votre billet au guichet.</p>}
              </>
            )}
          </div>
        )}
        
        {issued && pending && (
           <div style={{ background: 'var(--okbg)', color: 'var(--ok)', padding: '20px', borderRadius: '12px', marginTop: '20px', border: '1px solid #c3e6d3', textAlign: 'center' }}>
             <p style={{ fontWeight: 'bold', fontSize: '18px', marginBottom: '10px', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px' }}><CheckCircleIcon size={22} /> Voyage confirmé !</p>
             <p style={{ marginBottom: '16px' }}>
               {pendingTickets.length > 1
                 ? `${pendingTickets.length} billets ont été émis avec succès.`
                 : `Votre billet ${pending.reference} a été émis avec succès.`}
             </p>
             <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginBottom: '16px' }}>
               {pendingTickets.map((ticket) => (
                 <div
                   key={ticket.id}
                   style={{
                     display: 'flex',
                     justifyContent: 'space-between',
                     alignItems: 'center',
                     background: '#fff',
                     padding: '12px 16px',
                     borderRadius: '10px',
                     border: '1px solid #c3e6d3',
                     textAlign: 'left',
                   }}
                 >
                   <div>
                     <div style={{ fontWeight: 700, color: 'var(--ink)' }}>{ticket.passenger_name}</div>
                     <div style={{ fontSize: '12px', color: 'var(--mute)' }}>
                       Siège N° {ticket.seat_detail?.number ?? ticket.seat} · {ticket.segment_label || ticket.trip_detail.route_detail.label} · Réf. {ticket.reference}
                     </div>
                   </div>
                   <a
                     href={`/t/${ticket.reference}`}
                     target="_blank"
                     rel="noreferrer"
                     onClick={clearGuestBooking}
                     className="btn p"
                     style={{
                       display: 'inline-flex',
                       background: 'var(--ok)',
                       borderColor: 'var(--ok)',
                       padding: '6px 14px',
                       fontSize: '13px',
                     }}
                   >
                     Télécharger le billet
                   </a>
                 </div>
               ))}
             </div>
             {!user && <p style={{ marginTop: '12px', fontSize: '13px' }}>Sans compte, ces billets ne sont pas conservés sur le site : téléchargez-les maintenant.</p>}
             <p style={{ marginTop: '16px' }}>
               <button type="button" className="btn" onClick={buyAnother}>Acheter d’autres billets</button>
             </p>
           </div>
        )}
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
        {user && (
          <div className="card">
            <h3>Mes réservations</h3>
            <hr style={{ border: 0, borderBottom: '1px solid var(--line)', margin: '16px 0' }} />
            {bookings.length === 0 ? (
              <p style={{ color: 'var(--mute)' }}>Vos réservations apparaîtront ici.</p>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                {bookings.map((b) => {
                  const bExpiresMs = b.status === "HELD" && b.reservation_expires_at ? new Date(b.reservation_expires_at).getTime() : null;
                  const bRemSec = bExpiresMs ? Math.max(0, Math.floor((bExpiresMs - now) / 1000)) : 0;
                  const isHoldValid = b.status === "HELD" && bRemSec > 0;
                  const statusLabel =
                    b.status === "HELD" && bRemSec === 0
                      ? "Expirée"
                      : b.client_status_display ||
                        (b.status === "HELD"
                          ? "En attente de paiement"
                          : b.status === "CONFIRMED"
                          ? "Payée"
                          : b.status === "EXPIRED"
                          ? "Expirée"
                          : b.status === "CANCELLED"
                          ? "Annulée"
                          : b.status === "REFUND_DUE"
                          ? "Payée, places indisponibles"
                          : b.status_display);
                  const bCountdown = `${Math.floor(bRemSec / 60)} min ${String(bRemSec % 60).padStart(2, "0")} s`;
                  return (
                    <div
                      key={b.id}
                      style={{
                        border: '1px solid var(--line)',
                        borderRadius: '12px',
                        padding: '16px',
                        background: 'var(--bg)',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '8px', marginBottom: '8px' }}>
                        <div>
                          <div style={{ fontWeight: 700, color: 'var(--navy)' }}>
                            {b.segment_label || b.trip_detail.route_detail.label}
                          </div>
                          <div style={{ fontSize: '12px', color: 'var(--mute)' }}>
                            Réf. {b.reference} · {b.departure_label || "Départ"} : {formatDate(b.effective_departure_at || b.trip_detail.departure_at)}
                          </div>
                        </div>
                        <span className={b.status === "CONFIRMED" ? "pill" : "pill ex"}>{statusLabel}</span>
                      </div>

                      <div style={{ fontSize: '13px', marginBottom: '8px' }}>
                        <div>
                          Passagers ({b.tickets.length}) :{" "}
                          {b.tickets
                            .map((t) =>
                              b.status === "CONFIRMED"
                                ? `${t.passenger_name} (Siège N° ${t.seat_detail?.number ?? t.seat})`
                                : t.seat_preference === false
                                ? `${t.passenger_name} (places attribuées après paiement)`
                                : `${t.passenger_name} (Siège N° ${t.seat_detail?.number ?? t.seat} — préférence)`
                            )
                            .join(" · ")}
                        </div>
                        <div style={{ marginTop: '4px' }}>
                          Total : <b>{money(b.amount, b.currency)}</b>
                        </div>
                        {isHoldValid && (
                          <div style={{ marginTop: '4px', color: 'var(--warn)', fontWeight: 700 }}>
                            Temps restant : {bCountdown}
                          </div>
                        )}
                      </div>

                      {isHoldValid && (
                        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', marginTop: '10px' }}>
                          <button
                            type="button"
                            className="btn p"
                            disabled={busy}
                            onClick={() => void resumeBookingFromList(b)}
                            style={{ fontSize: '13px', padding: '6px 14px' }}
                          >
                            Payer
                          </button>
                          <button
                            type="button"
                            className="btn"
                            disabled={busy}
                            onClick={() => void cancelBooking({ id: b.id, token: null })}
                            style={{ fontSize: '13px', padding: '6px 14px', borderColor: '#B42318', color: '#B42318' }}
                          >
                            Annuler
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

      <div className="card">
        <h3>Vos Billets</h3>
        <hr style={{ border: 0, borderBottom: '1px solid var(--line)', margin: '16px 0' }} />
        {tickets.length === 0 ? <p style={{ color: 'var(--mute)' }}>Vos billets apparaîtront ici.</p> : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
            {tickets.map((ticket) => (
              <div key={ticket.id} style={{ border: '1px solid var(--line)', borderRadius: '12px', padding: '16px', background: 'var(--bg)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '16px' }}>
                  <div>
                    <h4 style={{ color: 'var(--navy)', marginBottom: '4px' }}>{ticket.segment_label || ticket.trip_detail.route_detail.label}</h4>
                    {ticket.boarding_display && <p style={{ fontSize: '13px', color: 'var(--mute)' }}>Embarquement : {ticket.boarding_display}</p>}
                    {ticket.alighting_display && <p style={{ fontSize: '13px', color: 'var(--mute)' }}>Débarquement : {ticket.alighting_display}</p>}
                    <p style={{ fontSize: '13px', color: 'var(--mute)' }}>{ticket.departure_label || "Départ"} : {formatDate(ticket.effective_departure_at || ticket.trip_detail.departure_at)}</p>
                    {ticket.trip_detail.boarding_at && <p style={{ fontSize: '13px', color: 'var(--mute)' }}>Heure d’embarquement : {formatDate(ticket.trip_detail.boarding_at)}</p>}
                  </div>
                  <span className={ticket.status === "ISSUED" ? "pill" : "pill ex"} style={{ alignSelf: 'flex-start' }}>{ticket.status_display}</span>
                </div>
                
                <MissedTicket ticket={String(ticket.id)} state={ticket.report_state} onDone={() => void onChanged()} />
                {["ISSUED", "CHECKED"].includes(ticket.status) && (
                  <div style={{ display: 'flex', justifyContent: 'center', padding: '20px', background: '#fff', borderRadius: '10px', marginBottom: '16px' }}>
                    <QRCodeSVG value={ticket.qr_token} size={140} fgColor="var(--navy)" level="M" />
                  </div>
                )}
                
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px', fontSize: '13px' }}>
                  <div><span style={{ color: 'var(--mute)', display: 'block', fontSize: '11px', textTransform: 'uppercase' }}>Réf.</span> {ticket.reference}</div>
                  <div><span style={{ color: 'var(--mute)', display: 'block', fontSize: '11px', textTransform: 'uppercase' }}>Siège</span> N°{ticket.seat_detail.number}</div>
                  <div><span style={{ color: 'var(--mute)', display: 'block', fontSize: '11px', textTransform: 'uppercase' }}>Passager</span> {ticket.passenger_name}</div>
                  <div><span style={{ color: 'var(--mute)', display: 'block', fontSize: '11px', textTransform: 'uppercase' }}>Prix du billet</span> {money(ticket.amount, ticket.currency)}</div>
                </div>
                {ticket.status === "HELD" && ticket.booking && (
                  <div style={{ marginTop: '14px' }}>
                    <p style={{ fontSize: '13px', color: 'var(--mute)', marginBottom: '8px' }}>Vous avez payé ? La confirmation peut prendre une minute.</p>
                    <button type="button" className="btn" disabled={paymentCheck?.ticketId === ticket.id && paymentCheck.busy} onClick={() => void checkTicketPayment(ticket)}>
                      {paymentCheck?.ticketId === ticket.id && paymentCheck.busy ? "Vérification…" : "Vérifier mon paiement"}
                    </button>
                    {paymentCheck?.ticketId === ticket.id && !paymentCheck.busy && <p role="status" style={{ fontSize: '13px', marginTop: '8px' }}>{paymentCheck.text}</p>}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
      </div>
      <style>{`
        @media(max-width: 800px) {
          .responsive-grid { grid-template-columns: 1fr !important; }
        }
      `}</style>
    </div>
  );
}

// Le client ne crée jamais de colis : l'agence l'enregistre et remet un code de suivi.
function Parcels() {
  const [code, setCode] = useState("");
  const [result, setResult] = useState<ParcelTracking | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function track(event: FormEvent) {
    event.preventDefault();
    setMessage(""); setResult(null); setBusy(true);
    try {
      setResult(await apiFetch<ParcelTracking>(`/client/parcels/track/?code=${encodeURIComponent(code.trim())}`, {}, false));
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "Suivi indisponible."); }
    finally { setBusy(false); }
  }

  return (
    <div className="card" style={{ maxWidth: '640px' }}>
      <h3>Suivre un colis</h3>
      <hr style={{ border: 0, borderBottom: '1px solid var(--line)', margin: '16px 0' }} />
      <p style={{ color: 'var(--mute)', marginBottom: '16px' }}>Votre colis est enregistré en agence. Saisissez le code de suivi qui vous a été remis.</p>
      <form onSubmit={track} className="f">
        <label>Code de suivi</label>
        <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="AX-COL-…" required />
        <button className="btn p" style={{ width: '100%', marginTop: '16px' }} disabled={busy}>{busy ? "Recherche…" : "Suivre mon colis"}</button>
      </form>
      {message && <div style={{ background: 'var(--tint)', color: 'var(--navy)', padding: '16px', borderRadius: '10px', marginTop: '20px' }}>{message}</div>}
      {result && (
        <div style={{ marginTop: '24px' }}>
          <div style={{ fontSize: '12px', fontWeight: 'bold', color: 'var(--mute)' }}>{result.tracking_number}</div>
          <div style={{ fontWeight: 'bold', color: 'var(--navy)', margin: '4px 0 16px' }}>{result.origin} → {result.destination}</div>
          {result.bus && (
            <div data-testid="parcel-bus" style={{ background: 'var(--bg)', borderRadius: '12px', padding: '14px', marginBottom: '16px' }}>
              <div style={{ fontWeight: 'bold', color: 'var(--navy)', marginBottom: '10px' }}>Position du bus</div>
              <ol style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexWrap: 'wrap', gap: '6px', alignItems: 'center' }}>
                {result.bus.stops.map((stop, index) => {
                  const here = stop === result.bus?.last_stop;
                  return (
                    <li key={`${stop}-${index}`} style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      {index > 0 && <span aria-hidden style={{ color: 'var(--mute)' }}>→</span>}
                      <span aria-current={here ? "location" : undefined} style={{ padding: '4px 10px', borderRadius: '999px', fontSize: '13px', fontWeight: here ? 'bold' : 'normal', background: here ? 'var(--navy)' : '#fff', color: here ? '#fff' : 'var(--navy)', border: '1px solid var(--line)' }}>{stop}</span>
                    </li>
                  );
                })}
              </ol>
              <p style={{ margin: '10px 0 0', fontSize: '14px' }}>{parcelBusText(result.bus)}</p>
            </div>
          )}
          {(result.photos ?? []).length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginBottom: '12px' }}>
              {(result.photos ?? []).map((url) => (
                <a key={url} href={url} target="_blank" rel="noopener noreferrer" title="Agrandir la photo">
                  <img src={url} alt="Photo du colis (toucher pour agrandir)" style={{ width: '120px', height: '120px', objectFit: 'cover', borderRadius: '8px' }} />
                </a>
              ))}
            </div>
          )}
          <ol style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {result.steps.map((step) => (
              <li key={step.key} style={{ display: 'flex', alignItems: 'center', gap: '12px', opacity: step.done ? 1 : 0.45 }}>
                <span style={{ width: '22px', height: '22px', borderRadius: '50%', display: 'inline-grid', placeItems: 'center', fontSize: '12px', color: '#fff', background: step.done ? 'var(--ok)' : 'var(--line)' }}>{step.done ? <CheckIcon size={14} /> : ""}</span>
                <span style={{ fontWeight: step.current ? 'bold' : 'normal' }}>{step.label}</span>
                {step.reached_at && <span style={{ marginLeft: 'auto', fontSize: '12px', color: 'var(--mute)' }}>{formatDate(step.reached_at)}</span>}
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}

function Profile({ user, tickets, parcels, rentals, onAuthenticated, onLogout }: { user: User | null; tickets: Ticket[]; parcels: Parcel[]; rentals: RentalBooking[]; onAuthenticated: () => Promise<void>; onLogout: () => void }) {
  if (!user) return <div style={{ maxWidth: '400px', margin: '0 auto' }}><LoginCard title="Connexion" allowRegistration onSuccess={() => void onAuthenticated()} /></div>;
  
  return (
    <div style={{ maxWidth: '600px', margin: '0 auto' }} className="card">
      <div style={{ display: 'flex', alignItems: 'center', gap: '20px', marginBottom: '30px' }}>
        <div style={{ width: '80px', height: '80px', background: 'var(--navy)', color: '#fff', borderRadius: '20px', display: 'grid', placeItems: 'center', fontSize: '28px', fontWeight: 'bold' }}>
          {(user.first_name[0] || user.username[0]).toUpperCase()}
        </div>
        <div>
          <h3 style={{ fontSize: '22px' }}>{[user.first_name, user.last_name].filter(Boolean).join(" ") || user.username}</h3>
          <p style={{ color: 'var(--mute)' }}>{user.phone || user.email || user.role_display}</p>
        </div>
      </div>
      
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '16px', marginBottom: '40px' }}>
        <div style={{ background: 'var(--bg)', padding: '20px', borderRadius: '16px', textAlign: 'center' }}>
          <div style={{ fontSize: '28px', fontWeight: 'bold', color: 'var(--navy)' }}>{tickets.length}</div>
          <div style={{ fontSize: '13px', color: 'var(--mute)' }}>Billets</div>
        </div>
        <div style={{ background: 'var(--bg)', padding: '20px', borderRadius: '16px', textAlign: 'center' }}>
          <div style={{ fontSize: '28px', fontWeight: 'bold', color: 'var(--navy)' }}>{parcels.length}</div>
          <div style={{ fontSize: '13px', color: 'var(--mute)' }}>Colis</div>
        </div>
        <div style={{ background: 'var(--bg)', padding: '20px', borderRadius: '16px', textAlign: 'center' }}>
          <div style={{ fontSize: '28px', fontWeight: 'bold', color: 'var(--navy)' }}>{rentals.length}</div>
          <div style={{ fontSize: '13px', color: 'var(--mute)' }}>Locations</div>
        </div>
      </div>
      
      <Notifications />
      <EmailReminder user={user} />
      <AccountSettings user={user} onSaved={onAuthenticated} />

      <button className="btn" style={{ width: '100%', borderColor: 'var(--warn)', color: 'var(--warn)' }} onClick={onLogout}>Se déconnecter</button>
      {user.role === "CLIENT" && <DeleteAccount onDeleted={onLogout} />}
    </div>
  );
}

// Suppression du compte : mêmes règles que l'application (mot de passe, refus tant qu'un service est en cours).
// Notifications enregistrées par le serveur (voyage raté).
function Notifications() {
  const [rows, setRows] = useState<Array<{ id: number; text: string; read: boolean }>>([]);
  useEffect(() => { apiFetch<Array<{ id: number; text: string; read: boolean }>>("/client/notifications/").then(setRows).catch(() => undefined); }, []);
  if (rows.length === 0) return null;
  return (
    <section aria-label="Notifications" style={{ marginBottom: '24px' }}>
      <h4 style={{ marginBottom: '8px' }}>Notifications</h4>
      {rows.map((row) => (
        <p key={row.id} style={{ fontWeight: row.read ? 400 : 700, marginBottom: '8px' }}>{row.text}{" "}
          {!row.read && <button type="button" className="text-button" onClick={() => { void apiFetch(`/client/notifications/${row.id}/read/`, { method: "POST", body: "{}" }).then(() => setRows((all) => all.map((item) => (item.id === row.id ? { ...item, read: true } : item)))).catch(() => undefined); }}>Marquer comme lu</button>}
        </p>
      ))}
    </section>
  );
}

// Numéro et WhatsApp de l'agence, saisis dans /admin ; rien n'est affiché tant qu'ils sont vides.
function AgencyLinks() {
  const [contact, setContact] = useState<Contact>({ contact_phone: "", contact_whatsapp: "" });
  useEffect(() => { apiFetch<Contact>("/client/contact/", {}, false).then(setContact).catch(() => undefined); }, []);
  return (
    <>
      {contact.contact_phone && <a href={phoneHref(contact.contact_phone) ?? undefined} style={{ marginRight: '12px' }}>{contact.contact_phone}</a>}
      {contact.contact_whatsapp && <a href={whatsappHref(contact.contact_whatsapp) ?? undefined} target="_blank" rel="noopener noreferrer">WhatsApp</a>}
    </>
  );
}

function DeleteAccount({ onDeleted }: { onDeleted: () => void }) {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  async function confirm(event: FormEvent) {
    event.preventDefault();
    if (!password) { setError("Saisissez votre mot de passe."); return; }
    setBusy(true); setError("");
    try {
      await deleteMyAccount(password);
      setDone(true);
      window.setTimeout(onDeleted, 2500);
    } catch (reason) { setError(actionErrorText(reason, "La suppression n’a pas abouti.")); }
    finally { setBusy(false); }
  }

  if (done) return <p role="status" style={{ marginTop: "16px", fontWeight: 600 }}>Votre compte est supprimé. Vous allez être déconnecté.</p>;
  if (!open) return <button type="button" className="text-button danger" style={{ marginTop: "16px" }} onClick={() => setOpen(true)}>Supprimer mon compte</button>;
  return (
    <form onSubmit={confirm} style={{ marginTop: '20px', borderTop: '1px solid var(--line, #e5e7eb)', paddingTop: '16px' }}>
      <h4 style={{ fontSize: '17px', marginBottom: '8px' }}>Supprimer mon compte</h4>
      <p style={{ fontSize: '14px', color: 'var(--mute)', marginBottom: '8px' }}>
        Votre nom, votre téléphone, votre e-mail et votre identifiant sont effacés, et la connexion devient impossible.
        Les billets, paiements, colis et locations restent pour la comptabilité de l’agence, sans votre nom ni vos coordonnées.
        Cette action est définitive. <a href="/suppression-compte" target="_blank" rel="noopener">En savoir plus</a>
      </p>
      <p style={{ fontSize: '14px', color: 'var(--mute)', marginBottom: '12px' }}>
        Elle est refusée tant que vous avez un billet payé pour un voyage pas encore parti, un colis pas encore retiré,
        une location en cours ou un paiement Mobile Money en attente.
      </p>
      <label className="block"><span className="field-label">Mot de passe</span>
        <PasswordInput className="field" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      </label>
      {error && <p role="alert" style={{ color: 'var(--warn)', fontSize: '14px', marginTop: '8px' }}>{error}</p>}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginTop: '12px' }}>
        <button className="btn" style={{ borderColor: 'var(--warn)', color: 'var(--warn)' }} disabled={busy}>{busy ? "Suppression…" : "Supprimer définitivement"}</button>
        <button type="button" className="text-button" onClick={() => { setOpen(false); setPassword(""); setError(""); }}>Annuler</button>
      </div>
    </form>
  );
}

// E-mail (pour le mot de passe oublié) et changement de mot de passe du titulaire.
// Rappel fermable (mémorisé dans ce navigateur) tant que l'e-mail du client n'est pas vérifié.
function EmailReminder({ user, onOpenProfile }: { user: User | null; onOpenProfile?: () => void }) {
  const key = user ? `axis_email_reminder_closed_${user.id}` : "";
  const [closed, setClosed] = useState(true);
  useEffect(() => {
    try { setClosed(Boolean(key) && window.localStorage.getItem(key) === "1"); } catch { setClosed(false); }
  }, [key]);
  if (!needsEmailReminder(user) || closed) return null;
  return (
    <div role="status" data-testid="email-reminder" style={{ display: 'flex', gap: '12px', alignItems: 'flex-start', background: 'var(--tint)', color: 'var(--navy)', padding: '14px 16px', borderRadius: '12px', margin: '0 0 20px' }}>
      <p style={{ margin: 0, flex: 1, fontSize: '14px' }}>
        {EMAIL_REMINDER_TEXT}
        {onOpenProfile && <> <button type="button" className="text-button" style={{ padding: 0 }} onClick={onOpenProfile}>Ajouter mon e-mail</button></>}
      </p>
      <button type="button" aria-label="Fermer le rappel" style={{ background: 'none', border: 0, fontSize: '20px', lineHeight: 1, cursor: 'pointer', color: 'inherit' }} onClick={() => { setClosed(true); try { window.localStorage.setItem(key, "1"); } catch { /* stockage indisponible */ } }}>×</button>
    </div>
  );
}

function AccountSettings({ user, onSaved }: { user: User; onSaved: () => Promise<void> }) {
  const [email, setEmail] = useState(user.email || "");
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [emailNotice, setEmailNotice] = useState({ ok: "", error: "" });
  const [code, setCode] = useState("");
  const [codeSent, setCodeSent] = useState(false);
  const [passwordNotice, setPasswordNotice] = useState({ ok: "", error: "" });
  const [busy, setBusy] = useState(false);

  async function saveEmail(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const saved = await updateMyEmail(email.trim());
      await onSaved();
      if (saved.email && !saved.email_verified) await askCode();
      else setEmailNotice({ ok: "E-mail enregistré.", error: "" });
    } catch (reason) {
      setEmailNotice({ ok: "", error: reason instanceof Error ? reason.message : "Enregistrement impossible." });
    } finally {
      setBusy(false);
    }
  }

  // Le message vient du serveur : « Code envoyé à … » ou la raison exacte s'il n'est pas parti.
  async function askCode() {
    setBusy(true);
    try {
      const result = await sendEmailCode();
      setCodeSent(true);
      setEmailNotice({ ok: result.detail, error: "" });
    } catch (reason) {
      setEmailNotice({ ok: "", error: reason instanceof Error ? reason.message : "L’e-mail n’a pas pu être envoyé." });
    } finally {
      setBusy(false);
    }
  }

  async function confirmCode(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await verifyEmailCode(code.trim());
      setCode(""); setCodeSent(false);
      setEmailNotice({ ok: "E-mail vérifié : il servira si vous oubliez votre mot de passe.", error: "" });
      await onSaved();
    } catch (reason) {
      setEmailNotice({ ok: "", error: reason instanceof Error ? reason.message : "Code incorrect." });
    } finally {
      setBusy(false);
    }
  }

  async function savePassword(event: FormEvent) {
    event.preventDefault();
    if (password !== confirmation) {
      setPasswordNotice({ ok: "", error: "Les deux mots de passe ne correspondent pas." });
      return;
    }
    setBusy(true);
    try {
      await changeMyPassword(current, password);
      setCurrent(""); setPassword(""); setConfirmation("");
      setPasswordNotice({ ok: "Mot de passe modifié. Vos autres appareils sont déconnectés.", error: "" });
    } catch (reason) {
      setPasswordNotice({ ok: "", error: reason instanceof Error ? reason.message : "Modification impossible." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: 'grid', gap: '24px', marginBottom: '32px' }}>
      {user.role === "CLIENT" && (
        <form onSubmit={saveEmail}>
          <h4 style={{ fontSize: '17px', marginBottom: '4px' }}>E-mail {user.email && <span data-testid="email-state" style={{ fontSize: '12px', fontWeight: 'normal', color: user.email_verified ? 'var(--ok)' : 'var(--warn)' }}>{user.email_verified ? "· vérifié" : "· non vérifié"}</span>}</h4>
          <p style={{ color: 'var(--mute)', fontSize: '13px', marginBottom: '8px' }}>Une fois vérifié, il sert à recevoir un lien si vous oubliez votre mot de passe.</p>
          <input type="email" className="field" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
          {emailNotice.error && <p className="notice notice-error mt-2" role="alert">{emailNotice.error}</p>}
          {emailNotice.ok && <p className="notice mt-2" role="status">{emailNotice.ok}</p>}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
            <button className="btn mt-2" disabled={busy}>Enregistrer l’e-mail</button>
            {user.email && !user.email_verified && email.trim() === user.email && (
              <button type="button" className="btn mt-2" disabled={busy} onClick={() => void askCode()}>{codeSent ? "Renvoyer le code" : "Recevoir un code de vérification"}</button>
            )}
          </div>
        </form>
      )}
      {user.role === "CLIENT" && codeSent && !user.email_verified && (
        <form onSubmit={confirmCode}>
          <label className="field-label" htmlFor="emailCode">Code reçu par e-mail (6 chiffres)</label>
          <input id="emailCode" className="field" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} required />
          <button className="primary-button mt-2 w-full" disabled={busy}>Vérifier mon e-mail</button>
        </form>
      )}
      <form onSubmit={savePassword}>
        <h4 style={{ fontSize: '17px', marginBottom: '8px' }}>Changer le mot de passe</h4>
        <label className="field-label" htmlFor="currentPassword">Mot de passe actuel</label>
        <PasswordInput id="currentPassword" className="field" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
        <label className="field-label mt-2" htmlFor="newPassword">Nouveau mot de passe</label>
        <PasswordInput id="newPassword" className="field" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        <label className="field-label mt-2" htmlFor="newPasswordConfirmation">Confirmer le mot de passe</label>
        <PasswordInput id="newPasswordConfirmation" className="field" autoComplete="new-password" value={confirmation} onChange={(e) => setConfirmation(e.target.value)} required />
        {passwordNotice.error && <p className="notice notice-error mt-2" role="alert">{passwordNotice.error}</p>}
        {passwordNotice.ok && <p className="notice mt-2" role="status">{passwordNotice.ok}</p>}
        <button className="primary-button mt-2 w-full" disabled={busy}>Changer le mot de passe</button>
      </form>
    </div>
  );
}

// Téléphone de contact : lien d'appel seulement si le numéro est valide ; sinon le texte seul.
function PhoneText({ value }: { value: string }) {
  const href = phoneHref(value);
  return href ? <a href={href} style={{ color: 'inherit', textDecoration: 'underline' }}>{value}</a> : <>{value}</>;
}

// Icône WhatsApp : seulement si un numéro international est renseigné (sinon rien).
function WhatsAppIcon({ value }: { value: string }) {
  const href = whatsappHref(value);
  if (!href) return null;
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" aria-label="Écrire sur WhatsApp" title="WhatsApp" style={{ display: 'inline-flex', color: 'inherit' }}>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2zm0 18.2a8.2 8.2 0 0 1-4.2-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8s-.4-.1-.6.1-.7.8-.8 1-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.2-.4.2-.4.7-1.3.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2 5.2 5.2 0 0 0 1.1 2.7 11.8 11.8 0 0 0 4.5 4c1.7.7 2.3.8 3.2.6a2.7 2.7 0 0 0 1.8-1.3 2.2 2.2 0 0 0 .2-1.3c-.1-.1-.3-.2-.5-.3z" />
      </svg>
    </a>
  );
}
