// Tests des règles de src/lib/portal-rules.ts, sans dépendance de plus :
// le fichier est compilé ici avec le TypeScript du projet, puis importé.
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import ts from "typescript";

const here = path.dirname(fileURLToPath(import.meta.url));
const source = readFileSync(path.join(here, "../src/lib/portal-rules.ts"), "utf8");
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 } });
const compiled = path.join(mkdtempSync(path.join(tmpdir(), "axis-portal-rules-")), "portal-rules.mjs");
writeFileSync(compiled, outputText);
const { internationalNumber, PHONE_COUNTRY_CODES, staffSpaceHome, beninDateTimeToIso, rentalPeriodError, rentalDays, rentalFormulas, rentalDailyRate, rentalStatusTone, offlinePaymentConfigured, placeChoices, segmentDepartureLabel, segmentSearchDate, searchError, holdMinutesConfigured, counterTripLabel, actionErrorText, nextPagePath, isSegmentFareMissing, SEGMENT_FARE_MISSING_MESSAGE, writeKey, shareInFlight,
  segmentPriceLines, tomorrowAlert, duplicatesAlert, parcelNumber, parcelLink, parcelWhatsappHref,
} = await import(pathToFileURL(compiled).href);

const places = [{ id: 1, name: "Cotonou" }, { id: 2, name: "Parakou" }];

test("aucune ville n'est retirée tant que l'autre liste est vide", () => {
  assert.deepEqual(placeChoices(places, "").map((place) => place.name), ["Cotonou", "Parakou"]);
});

test("la destination exclut le départ choisi, et inversement", () => {
  assert.deepEqual(placeChoices(places, "1").map((place) => place.name), ["Parakou"]);
  assert.deepEqual(placeChoices(places, "2").map((place) => place.name), ["Cotonou"]);
});

test("recherche refusée sans les deux villes, ou avec la même ville", () => {
  assert.equal(searchError("", ""), "Choisissez une ville de départ et une destination.");
  assert.equal(searchError("1", ""), "Choisissez une ville de départ et une destination.");
  assert.equal(searchError("", "2"), "Choisissez une ville de départ et une destination.");
  assert.equal(searchError("1", "1"), "La destination doit être différente de la ville de départ.");
  assert.equal(searchError("1", "2"), null);
});

test("durée de blocage : absente, vide, nulle ou invalide = non configurée", () => {
  assert.equal(holdMinutesConfigured([]), false);
  for (const value of [null, "", 0, -5, "abc", 1.5]) {
    assert.equal(holdMinutesConfigured([{ key: "ticket_hold_minutes", value }]), false, String(value));
  }
  assert.equal(holdMinutesConfigured([{ key: "ticket_hold_minutes", value: 15 }]), true);
  assert.equal(holdMinutesConfigured([{ key: "ticket_hold_minutes", value: "10" }]), true);
});

test("le départ au guichet affiche parcours, date et prix, ou son absence", () => {
  assert.equal(counterTripLabel("Parakou → Cotonou", "18 oct. 2026, 07:00", "7 500 FCFA"), "Parakou → Cotonou · 18 oct. 2026, 07:00 · 7 500 FCFA");
  assert.equal(counterTripLabel("Parakou → Cotonou", "18 oct. 2026, 07:00", null), "Parakou → Cotonou · 18 oct. 2026, 07:00 · sans prix (non vendable)");
});

test("erreur d'action : toujours en français, sans texte technique, jamais comme un succès", () => {
  const failed = "La règle n’a pas été enregistrée.";
  const network = Object.assign(new TypeError("Failed to fetch"), {});
  assert.equal(actionErrorText(network, failed), `${failed} Le serveur ne répond pas : vérifiez la connexion et réessayez.`);
  assert.equal(actionErrorText({ status: 401, message: "Given token not valid for any token type" }, failed), `${failed} Votre session a expiré : reconnectez-vous, puis recommencez.`);
  assert.equal(actionErrorText({ status: 403, message: "You do not have permission" }, failed), `${failed} Votre compte n’a pas le droit de faire cette action.`);
  assert.equal(actionErrorText({ status: 502, message: "Bad Gateway" }, failed), `${failed} Le serveur a rencontré un problème : réessayez dans quelques minutes.`);
  assert.equal(actionErrorText({ status: 400, message: "Ce champ est obligatoire." }, failed), `${failed} Ce champ est obligatoire.`);
  assert.equal(actionErrorText({ status: 400, message: "Une erreur est survenue." }, failed), `${failed} Vérifiez les valeurs saisies et réessayez.`);
  assert.equal(actionErrorText(null, failed), `${failed} Vérifiez les valeurs saisies et réessayez.`);
  assert.equal(actionErrorText(new SyntaxError("Unexpected token } in JSON"), failed), `${failed} Vérifiez les valeurs saisies et réessayez.`);
  for (const reason of [network, { status: 401 }, { status: 500 }, { status: 400, message: "x" }]) {
    const text = actionErrorText(reason, failed);
    assert.ok(text.startsWith(failed));
    assert.doesNotMatch(text, /Failed to fetch|token|permission|Gateway|JSON|enregistrée\.$/i);
  }
});

test("lien d'appel : chiffres et « + » seulement, rien si vide ou invalide", async () => {
  const { phoneHref } = await import(pathToFileURL(compiled).href);
  assert.equal(phoneHref("+229 01 97 00 00 00"), "tel:+2290197000000");
  assert.equal(phoneHref("01 97 00 00 00"), "tel:0197000000");
  assert.equal(phoneHref("(+229) 97-00.00.00"), "tel:+22997000000");
  assert.equal(phoneHref(""), null);
  assert.equal(phoneHref("   "), null);
  assert.equal(phoneHref(null), null);
  assert.equal(phoneHref("À renseigner"), null);
  assert.equal(phoneHref("229+97"), null);
  assert.equal(phoneHref("+1234567890123456"), null);
});

test("lien WhatsApp : numéro international sans « + » ni espaces, rien sinon", async () => {
  const { whatsappHref } = await import(pathToFileURL(compiled).href);
  assert.equal(whatsappHref("+229 01 97 00 00 00"), "https://wa.me/2290197000000");
  assert.equal(whatsappHref("00229 97-00-00-00"), "https://wa.me/22997000000");
  assert.equal(whatsappHref(""), null);
  assert.equal(whatsappHref(null), null);
  assert.equal(whatsappHref("01 97 00 00 00"), null);
  assert.equal(whatsappHref("+229 abc"), null);
  assert.equal(whatsappHref("https://evil.example/+229"), null);
  assert.equal(whatsappHref("+1234567890123456"), null);
});

test("aujourd'hui = jour du Bénin (UTC+1), pas celui du navigateur ni UTC", async () => {
  const { beninDateKey } = await import(pathToFileURL(compiled).href);
  assert.equal(beninDateKey(new Date("2026-10-17T22:59:59Z")), "2026-10-17"); // 23 h 59 au Bénin
  assert.equal(beninDateKey(new Date("2026-10-17T23:00:00Z")), "2026-10-18"); // minuit au Bénin
  assert.equal(beninDateKey(new Date("2026-10-17T23:30:00Z")), "2026-10-18"); // départ à 00 h 30 : bon jour
  assert.equal(beninDateKey(new Date("2026-12-31T23:00:00Z")), "2027-01-01"); // changement d'année
});

test("date de recherche : vide, tapée à la main, passée ou invalide = message, sinon rien", async () => {
  const { searchDateError } = await import(pathToFileURL(compiled).href);
  const today = "2026-10-18";
  assert.equal(searchDateError("", today), "Choisissez une date de départ.");
  assert.equal(searchDateError("2026-10-17", today), "Choisissez une date à partir d’aujourd’hui.");
  assert.equal(searchDateError("2025-12-31", today), "Choisissez une date à partir d’aujourd’hui.");
  assert.equal(searchDateError("18/10/2026", today), "Date de départ invalide : choisissez-la dans le calendrier.");
  assert.equal(searchDateError("2026-13-45", today), "Date de départ invalide : choisissez-la dans le calendrier.");
  assert.equal(searchDateError("2026-10-18", today), null);
  assert.equal(searchDateError("2026-10-19", today), null);
});

test("guichet : seuls les départs à venir et vendables, du plus proche au plus lointain", async () => {
  const { upcomingSellableTrips } = await import(pathToFileURL(compiled).href);
  const now = new Date("2026-10-19T10:00:00Z");
  const trip = (id, departure_at, status = "SCHEDULED", active = true) => ({ id, departure_at, status, route_detail: { active } });
  const trips = [
    trip(1, "2026-10-21T08:00:00Z"),
    trip(2, "2026-10-19T08:00:00Z"), // déjà parti
    trip(3, "2026-10-20T08:00:00Z"),
    trip(4, "2026-10-22T08:00:00Z", "CANCELLED"),
    trip(5, "2026-10-23T08:00:00Z", "SCHEDULED", false),
    trip(6, "2026-10-19T10:30:00Z", "BOARDING"),
  ];
  assert.deepEqual(upcomingSellableTrips(trips, now).map((item) => item.id), [6, 3, 1]);
});

test("activation mot de passe : obligatoire, 8 caractères min, confirmation identique", async () => {
  const { activationPasswordError } = await import(pathToFileURL(compiled).href);
  assert.equal(activationPasswordError("", ""), "Saisissez un mot de passe.");
  assert.equal(activationPasswordError("court", "court"), "Le mot de passe doit comporter au moins 8 caractères.");
  assert.equal(activationPasswordError("motdepasse123", "motdepasse456"), "Les deux mots de passe ne correspondent pas.");
  assert.equal(activationPasswordError("motdepasse123", "motdepasse123"), null);
});

test("redirection portail personnel : adapté selon le rôle assigné", async () => {
  const { staffPortalLoginUrl } = await import(pathToFileURL(compiled).href);
  assert.equal(staffPortalLoginUrl("COUNTER"), "/guichet");
  assert.equal(staffPortalLoginUrl("CONTROLLER"), "/controleur");
  assert.equal(staffPortalLoginUrl("ADMIN"), "/admin");
  assert.equal(staffPortalLoginUrl(null), "/");
  assert.equal(staffPortalLoginUrl("CLIENT"), "/");
});

test("alignement car Yutong : 2 sièges à gauche, couloir central, 2 sièges à droite", async () => {
  const { groupSeatsYutong } = await import(pathToFileURL(compiled).href);
  const seats = [
    { id: 1, number: "1", status: "AVAILABLE" },
    { id: 2, number: "2", status: "AVAILABLE" },
    { id: 3, number: "3", status: "AVAILABLE" },
    { id: 4, number: "4", status: "AVAILABLE" },
    { id: 5, number: "5", status: "AVAILABLE" },
    { id: 6, number: "6", status: "AVAILABLE" },
    { id: 7, number: "7", status: "AVAILABLE" },
    { id: 8, number: "8", status: "AVAILABLE" },
  ];
  const rows = groupSeatsYutong(seats);
  assert.equal(rows.length, 2);
  assert.deepEqual(rows[0].left.map((s) => s.number), ["1", "2"]);
  assert.deepEqual(rows[0].right.map((s) => s.number), ["3", "4"]);
  assert.deepEqual(rows[1].left.map((s) => s.number), ["5", "6"]);
  assert.deepEqual(rows[1].right.map((s) => s.number), ["7", "8"]);
});

test("alignement car Yutong : tri naturel des numéros sans décalage 10 après 1", async () => {
  const { groupSeatsYutong } = await import(pathToFileURL(compiled).href);
  const seats = [
    { id: 10, number: "10", status: "AVAILABLE" },
    { id: 2, number: "2", status: "AVAILABLE" },
    { id: 1, number: "1", status: "AVAILABLE" },
    { id: 3, number: "3", status: "AVAILABLE" },
    { id: 4, number: "4", status: "AVAILABLE" },
  ];
  const rows = groupSeatsYutong(seats);
  assert.equal(rows[0].left[0].number, "1");
  assert.equal(rows[0].left[1].number, "2");
  assert.equal(rows[0].right[0].number, "3");
  assert.equal(rows[0].right[1].number, "4");
  assert.equal(rows[1].left[0].number, "10");
});



test("une liste paginée suit `next` jusqu'à la fin, plus de 50 résultats compris", () => {
  assert.equal(nextPagePath("/trips/?all=true", "https://api.test/api/v1/trips/?all=true&page=2"), "/trips/?all=true&page=2");
  assert.equal(nextPagePath("/trips/?all=true&page=2", "https://api.test/api/v1/trips/?all=true&page=3"), "/trips/?all=true&page=3");
  assert.equal(nextPagePath("/trips/?all=true&page=3", null), null);
});

test("tarif manquant : message clair pour le client et le guichet, sans texte technique", () => {
  const refused = { status: 400, message: "détail serveur", details: { code: "segment_fare_missing", detail: "détail serveur" } };
  assert.equal(isSegmentFareMissing(refused), true);
  assert.equal(actionErrorText(refused, "Vente impossible."), SEGMENT_FARE_MISSING_MESSAGE);
  assert.equal(isSegmentFareMissing({ status: 400, details: { detail: "Autre refus." } }), false);
  assert.equal(isSegmentFareMissing(null), false);
});

test("libellé du prochain départ d'un tronçon, à l'heure du Bénin, comme dans l'app", () => {
  assert.equal(
    segmentDepartureLabel({ next_departure: "2026-11-05T07:00:00Z", line_origin: "Parakou" }),
    "Prochain départ : jeu. 5 nov., départ de Parakou à 08:00",
  );
  assert.equal(segmentDepartureLabel({ next_departure: null, line_origin: "Parakou" }), "Aucun départ programmé");
});

test("recherche préremplie : jour du Bénin du prochain départ, sinon aujourd'hui", () => {
  assert.equal(segmentSearchDate({ next_departure: "2026-11-05T23:30:00Z" }), "2026-11-06");
  assert.equal(segmentSearchDate({ next_departure: null }, new Date("2026-11-03T10:00:00Z")), "2026-11-03");
});

test("double clic : une écriture identique en cours n'est envoyée qu'une fois", async () => {
  const pending = new Map();
  let sent = 0;
  let release;
  const start = () => { sent += 1; return new Promise((resolve) => { release = resolve; }); };
  const key = writeKey("POST", "/vehicles/", JSON.stringify({ name: "TEST" }));
  const first = shareInFlight(pending, key, start);
  const second = shareInFlight(pending, key, start);
  release({ id: 1 });
  assert.deepEqual(await first, { id: 1 });
  assert.deepEqual(await second, { id: 1 });
  assert.equal(sent, 1);
  // Une fois la réponse reçue, un nouvel ajout repart vers le serveur.
  const third = shareInFlight(pending, key, start);
  release({ id: 2 });
  assert.deepEqual(await third, { id: 2 });
  assert.equal(sent, 2);
});

test("double clic : une erreur libère l'écriture, une écriture différente n'est pas bloquée", async () => {
  const pending = new Map();
  await assert.rejects(shareInFlight(pending, "POST /x a", () => Promise.reject(new Error("TEST"))));
  assert.equal(pending.size, 0);
  let sent = 0;
  const start = () => { sent += 1; return Promise.resolve(null); };
  await Promise.all([shareInFlight(pending, writeKey("POST", "/x", "a"), start), shareInFlight(pending, writeKey("POST", "/x", "b"), start)]);
  assert.equal(sent, 2);
});

test("lectures et envois de fichier ne sont jamais regroupés", () => {
  assert.equal(writeKey(undefined, "/trips/", undefined), null);
  assert.equal(writeKey("GET", "/trips/", undefined), null);
  assert.equal(writeKey("POST", "/vehicles/1/photo/", { fichier: "TEST" }), null);
  assert.equal(writeKey("patch", "/users/1/", "{}"), "PATCH /users/1/ {}");
});

test("admin : ajout d'un moyen de paiement confirmé, avertissement sur « Ajouter un tarif »", () => {
  const admin = readFileSync(path.join(here, "../src/components/admin-portal.tsx"), "utf8");
  const addMethod = admin.slice(admin.indexOf("async function addMethod()"), admin.indexOf("const openPolicies"));
  assert.match(addMethod, /window\.confirm\(`Ajouter « \$\{label\} » \? Il sera proposé tout de suite/);
  assert.match(addMethod, /if \(!label\)/);
  assert.match(admin, /Ce tarif ne change pas le prix de vente d’un billet/);
});

test("bilan global : période valide, fin après début, pas de date future", async () => {
  const { reportPeriodError } = await import(pathToFileURL(compiled).href);
  assert.equal(reportPeriodError("2026-11-01", "2026-11-10", "2026-11-13"), null);
  assert.equal(reportPeriodError("2026-11-01", "2026-11-13", "2026-11-13"), null);
  assert.equal(reportPeriodError("2026-11-10", "2026-11-01", "2026-11-13"), "La date de fin doit être postérieure ou égale à la date de début.");
  assert.equal(reportPeriodError("2026-11-01", "2026-11-14", "2026-11-13"), "La date de fin ne peut pas dépasser aujourd'hui.");
  assert.equal(reportPeriodError("", "2026-11-13", "2026-11-13"), "Indiquez une date de début et une date de fin.");
});

test("moyen hors ligne (espèces) : actif et non en ligne ; FedaPay seul ne suffit pas", () => {
  assert.equal(offlinePaymentConfigured([]), false);
  assert.equal(offlinePaymentConfigured([{ code: "FEDAPAY", active: true, online: true }]), false);
  assert.equal(offlinePaymentConfigured([{ code: "fedapay", active: true }]), false, "code connu, même sans drapeau");
  assert.equal(offlinePaymentConfigured([{ code: "especes", active: false }]), false, "inactif");
  assert.equal(offlinePaymentConfigured([{ code: "especes", active: true }]), true);
  assert.equal(offlinePaymentConfigured([{ code: "especes", active: true, online: false }]), true);
});

test("location : période en heure du Bénin, messages de l'application", () => {
  const today = "2026-11-16";
  assert.equal(rentalPeriodError("2026-11-17T08:00", "2026-11-19T08:00", today), null);
  assert.equal(rentalPeriodError("2026-11-16T07:00", "2026-11-16T09:00", today), null, "aujourd'hui accepté");
  assert.equal(rentalPeriodError("2026-11-15T08:00", "2026-11-19T08:00", today), "La date de début ne peut pas être dans le passé.");
  assert.equal(rentalPeriodError("2026-11-17T08:00", "2026-11-17T08:00", today), "La fin de location doit être après le début.");
  assert.equal(rentalPeriodError("", "2026-11-17T08:00", today), "Choisissez la date et l’heure de prise et de retour du véhicule.");
  assert.equal(beninDateTimeToIso("2026-11-17T08:00"), "2026-11-17T08:00:00+01:00");
  assert.equal(beninDateTimeToIso("17/11/2026"), null);
});

test("location : durée en jours entamés, au moins 1", () => {
  assert.equal(rentalDays("2026-11-17T08:00", "2026-11-19T08:00"), 2);
  assert.equal(rentalDays("2026-11-17T08:00", "2026-11-19T09:00"), 3);
  assert.equal(rentalDays("2026-11-17T08:00", "2026-11-17T10:00"), 1);
  assert.equal(rentalDays("2026-11-17T08:00", "2026-11-16T10:00"), 1);
});

test("location : formules et tarifs viennent de la Flotte, sans tarif de repli", () => {
  const both = { rental_daily_rate: "TEST-1", rental_daily_rate_with_driver: "TEST-2", driver_available: true, driver_required: false };
  assert.deepEqual(rentalFormulas(both), { selfDrive: true, withDriver: true, defaultWithDriver: false });
  assert.deepEqual(rentalFormulas({ ...both, driver_required: true }), { selfDrive: false, withDriver: true, defaultWithDriver: true });
  assert.deepEqual(rentalFormulas({ ...both, driver_available: false }), { selfDrive: true, withDriver: false, defaultWithDriver: false });
  assert.equal(rentalDailyRate(both, false), "TEST-1");
  assert.equal(rentalDailyRate(both, true), "TEST-2");
  assert.equal(rentalDailyRate({ ...both, rental_daily_rate_with_driver: null }, true), null, "pas de repli sur le tarif sans chauffeur");
});

test("location : couleur du statut comme l'application", () => {
  assert.equal(rentalStatusTone("CONFIRMED"), "ok");
  assert.equal(rentalStatusTone("ACTIVE"), "ok");
  assert.equal(rentalStatusTone("CANCELLED"), "danger");
  assert.equal(rentalStatusTone("REQUESTED"), "warn");
});

test("logo du personnel : accueil de l'espace en cours", () => {
  assert.equal(staffSpaceHome("/admin"), "/admin");
  assert.equal(staffSpaceHome("/guichet/colis/12"), "/guichet");
  assert.equal(staffSpaceHome("/controleur"), "/controleur");
  assert.equal(staffSpaceHome("/administration"), "/", "préfixe sans barre : pas un espace");
  assert.equal(staffSpaceHome("/"), "/");
});

test("points d'embarquement : libellés en question, aide courte", async () => {
  const { boardingFieldLabel, BOARDING_POINT_HELP } = await import(pathToFileURL(compiled).href);
  assert.equal(boardingFieldLabel("boarding", "Parakou"), "Où montez-vous à Parakou ?");
  assert.equal(boardingFieldLabel("alighting", "Cotonou"), "Où descendez-vous à Cotonou ?");
  assert.equal(BOARDING_POINT_HELP, "Choisissez l’arrêt exact");
});

test("nombre de passagers de la recherche : saisies gardées, bornes 1 à 8", async () => {
  const { resizePassengers } = await import(pathToFileURL(compiled).href);
  const blank = (i) => `TEST vide ${i}`;
  assert.deepEqual(resizePassengers(["TEST Un"], 3, blank), ["TEST Un", "TEST vide 1", "TEST vide 2"]);
  assert.deepEqual(resizePassengers(["TEST Un", "TEST Deux", "TEST Trois"], 2, blank), ["TEST Un", "TEST Deux"]);
  assert.equal(resizePassengers(["TEST Un"], 20, blank).length, 8);
  assert.equal(resizePassengers(["TEST Un", "TEST Deux"], 0, blank).length, 1);
  const same = ["TEST Un"];
  assert.equal(resizePassengers(same, 1, blank), same);
});

test("WhatsApp du client : indicatif choisi + numéro local, numéros étrangers acceptés (numéros fictifs)", () => {
  assert.equal(PHONE_COUNTRY_CODES[0].code, "+229", "Bénin par défaut");
  assert.equal(internationalNumber("+229", "01 00 00 00 09"), "+2290100000009", "Bénin : le 01 est gardé");
  assert.equal(internationalNumber("+228", "90 00 00 09"), "+22890000009");
  assert.equal(internationalNumber("+33", "06 00 00 00 09"), "+33600000009", "France : 0 national retiré");
  assert.equal(internationalNumber("+229", "+234 800 000 0009"), "+2348000000009", "déjà international : gardé");
  assert.equal(internationalNumber("+229", "00228 90 00 00 09"), "+22890000009");
  assert.equal(internationalNumber("+", "90000009"), null, "indicatif incomplet");
  assert.equal(internationalNumber("+229", "TEST"), null);
});

test("suivi colis : dernière ville confirmée, ou départ prévu, à l'heure du Bénin", async () => {
  const { parcelBusText } = await import(pathToFileURL(compiled).href);
  const passed = parcelBusText({ departure_at: "2026-11-18T07:00:00+01:00", last_stop: "Ville TEST", last_confirmed_at: "2026-11-18T09:30:00+01:00" });
  assert.match(passed, /^Dernier passage confirmé : Ville TEST, le .*09:30\.$/);
  const planned = parcelBusText({ departure_at: "2026-11-18T06:00:00Z", last_stop: null, last_confirmed_at: null });
  assert.match(planned, /^Aucune arrivée confirmée pour l’instant\. Départ prévu le .*07:00\.$/, "UTC 06:00 = 07:00 au Bénin");
});

test("rappel e-mail : client sans e-mail vérifié seulement", async () => {
  const { needsEmailReminder, EMAIL_REMINDER_TEXT } = await import(pathToFileURL(compiled).href);
  assert.equal(needsEmailReminder({ role: "CLIENT", email_verified: false }), true);
  assert.equal(needsEmailReminder({ role: "CLIENT" }), true);
  assert.equal(needsEmailReminder({ role: "CLIENT", email_verified: true }), false);
  assert.equal(needsEmailReminder({ role: "COUNTER", email_verified: false }), false);
  assert.equal(needsEmailReminder(null), false);
  assert.match(EMAIL_REMINDER_TEXT, /Sans e-mail, vous devrez contacter l’agence\.$/);
});

test("filtre des listes admin : jour par défaut, période, tous les jours", async () => {
  const rules = await import(pathToFileURL(compiled).href);
  const today = rules.todayPeriod("2026-11-20");
  assert.equal(rules.periodParams(today), "?start=2026-11-20");
  assert.equal(rules.periodParams({ ...today, mode: "all" }), "");
  assert.equal(rules.periodParams({ ...today, mode: "all" }, "ARRIVED"), "?status=ARRIVED");
  assert.equal(rules.periodParams({ mode: "period", day: "", start: "2026-11-01", end: "2026-11-20" }, "PAID"), "?start=2026-11-01&end=2026-11-20&status=PAID");
  assert.equal(rules.periodParams({ mode: "period", day: "", start: "2026-11-20", end: "2026-11-01" }), null);
  assert.equal(rules.periodParams({ ...today, day: "" }), null);
});

test("location : champs obligatoires, mêmes messages que le serveur", async () => {
  const rules = await import(pathToFileURL(compiled).href);
  const full = { renter_full_name: "Locataire TEST", cip_number: "CIP-TEST", licence_number: "PERMIS-TEST", zone: "1" };
  assert.equal(rules.rentalIdentityError(full), null);
  assert.equal(rules.rentalIdentityError({ ...full, renter_full_name: "  " }), "Indiquez le nom et les prénoms.");
  assert.equal(rules.rentalIdentityError({ ...full, cip_number: "" }), "Indiquez le numéro du CIP.");
  assert.equal(rules.rentalIdentityError({ ...full, licence_number: "" }), "Indiquez le numéro du permis de conduire.");
  assert.equal(rules.rentalIdentityError({ ...full, zone: "" }), "Choisissez la zone de circulation du véhicule.");
});

test("WhatsApp : numéro du serveur d'abord, repli sur le choix du contact", async () => {
  const rules = await import(pathToFileURL(compiled).href);
  const ticket = { reference: "AX-TEST", passenger_name: "Passager TEST", passenger_phone: "01 00 00 00 09" };
  assert.ok(rules.soldTicketWhatsappHref({ ...ticket, whatsapp_number: "2290100000009" }, "https://site.test/t/AX-TEST").startsWith("https://wa.me/2290100000009?text="));
  assert.ok(rules.soldTicketWhatsappHref({ ...ticket, whatsapp_number: null }, "https://site.test/t/AX-TEST").startsWith("https://wa.me/?text="));
  assert.ok(decodeURIComponent(rules.soldTicketWhatsappHref({ ...ticket, whatsapp_number: "2290100000009" }, "https://site.test/t/AX-TEST")).includes("Bonjour Passager TEST, voici votre billet AXIS Transport AX-TEST : https://site.test/t/AX-TEST"));
});

test("colis au guichet : champs, villes distinctes, 1 à 3 photos", async () => {
  const rules = await import(pathToFileURL(compiled).href);
  const ok = { sender_name: "Expéditeur TEST", sender_phone: "0100000009", recipient_name: "Destinataire TEST", recipient_phone: "0100000008", origin: "1", destination: "2", description: "Carton TEST", amount: "1500" };
  assert.equal(rules.parcelFormError({ ...ok, description: " " }, 1), "Décrivez le colis (contenu, poids estimé).");
  assert.equal(rules.parcelFormError(ok, 1), null);
  assert.equal(rules.parcelFormError({ ...ok, amount: "1 500" }, 1), null);
  // Excédent de bagage : pas de destinataire, mais le prix reste obligatoire.
  const excess = { ...ok, recipient_name: "", recipient_phone: "" };
  assert.equal(rules.parcelFormError(excess, 1, true), null);
  assert.equal(rules.parcelFormError(excess, 0, true), null);
  assert.match(rules.parcelFormError(ok, 0), /photos/);
  assert.match(rules.parcelFormError({ ...excess, amount: "" }, 1, true), /prix/);
  assert.match(rules.parcelFormError(excess, 1), /destinataire/);
  for (const amount of ["", "0", "-5", "abc", "1,5"]) assert.match(rules.parcelFormError({ ...ok, amount }, 1), /prix du colis/, amount);
  assert.equal(rules.parcelFormError({ ...ok, sender_phone: "" }, 1), "Indiquez le nom et le téléphone de l’expéditeur.");
  assert.equal(rules.parcelFormError({ ...ok, destination: "1" }, 1), "Le départ et la destination du colis doivent être différents.");
  assert.equal(rules.parcelFormError(ok, 0), "Ajoutez 1 à 3 photos du colis.");
  assert.equal(rules.parcelFormError(ok, 4), "Ajoutez 1 à 3 photos du colis.");
});

test("prix d'un trajet : deux lignes pour une montée en cours de ligne, prix visible sans réservation en ligne", () => {
  const money = (n) => `${n} FCFA`;
  const base = { origin: "Savè", destination: "Cotonou", price_fcfa: 6000, onboard_price_fcfa: 6000, same_day_price_fcfa: 6000, advance_price_fcfa: 6500, online_boarding: true, intermediate: true };
  assert.deepEqual(segmentPriceLines(base, money), [
    "Réservation la veille, place garantie : 6500 FCFA",
    "À bord le jour du voyage : 6000 FCFA, sous réserve de places",
  ]);
  assert.equal(segmentPriceLines({ ...base, onboard_price_fcfa: null, same_day_price_fcfa: null }, money).length, 1);
  const full = { ...base, intermediate: false, price_fcfa: 6500, same_day_price_fcfa: 7000 };
  assert.deepEqual(segmentPriceLines(full, money), ["Réservation avant le jour du voyage : 6500 FCFA", "Le jour du voyage : 7000 FCFA"]);
  assert.deepEqual(segmentPriceLines({ ...full, online_boarding: false, price_fcfa: 3500 }, money), ["3500 FCFA"]);
});

test("alerte de /admin : départs en double pour un même car", () => {
  const base = { date: "2026-12-18", departures: 1, without_seats: 0, planned: false };
  assert.equal(duplicatesAlert(base), "");
  assert.match(duplicatesAlert({ ...base, duplicates: [{ date: "2026-12-20", vehicle: "Yutong", count: 2 }] }), /double.*Yutong, 2 départs.*Annulez/);
});

test("alerte de /admin : aucun départ demain, départ sans siège, rien à signaler", () => {
  const base = { date: "2026-12-01", departures: 1, without_seats: 0, planned: true };
  assert.equal(tomorrowAlert(base), "");
  assert.match(tomorrowAlert({ ...base, departures: 0 }), /Aucun départ demain.*Générer/);
  assert.match(tomorrowAlert({ ...base, departures: 0, planned: false }), /n’en prévoit pas/);
  assert.match(tomorrowAlert({ ...base, without_seats: 1 }), /sans siège/);
  // Avant le premier voyage : rien. Dès qu'un voyage a eu lieu ou est prévu avant : l'alerte revient.
  const none = { ...base, date: "2026-12-01", departures: 0, planned: false };
  assert.equal(tomorrowAlert(none, ["2026-12-04T07:00:00+01:00"]), "");
  assert.match(tomorrowAlert({ ...none, date: "2026-12-04" }, ["2026-12-04T07:00:00+01:00"]), /Aucun départ demain/);
  assert.match(tomorrowAlert({ ...none, date: "2027-01-01" }, ["2026-12-31T07:00:00+01:00"]), /Générateur sens alterné/);
});

test("nombre entier positif : les frappes et collages invalides sont ignorés", async () => {
  const { wholeNumberInput, rateInput } = await import(pathToFileURL(compiled).href);
  for (const bad of ["-", "-12", "1e3", "15.5", "12,5", " 4"]) assert.equal(wholeNumberInput(bad, "4"), "4");
  assert.equal(wholeNumberInput("45", "4"), "45");
  assert.equal(wholeNumberInput("", "4"), "");
  assert.equal(rateInput("15000.00"), "15000");
  assert.equal(rateInput(null), "");
});

test("accueil : l'arrivée dépend du départ, les trajets viennent du serveur", async () => {
  const { arrivalChoices, findSegment } = await import(pathToFileURL(compiled).href);
  const places = [{ id: 1, name: "TEST A" }, { id: 2, name: "TEST B" }, { id: 3, name: "TEST C" }];
  const segments = [{ origin_id: 1, destination_id: 2 }, { origin_id: 2, destination_id: 1 }];
  assert.deepEqual(arrivalChoices(places, segments, "1").map((p) => p.id), [2]);
  assert.deepEqual(arrivalChoices(places, segments, "3"), []);
  assert.deepEqual(arrivalChoices(places, [], "1").map((p) => p.id), [2, 3]);
  assert.equal(findSegment(segments, "1", "3"), null);
  assert.equal(findSegment(segments, "2", "1"), segments[1]);
});

test("accueil : cartes pour la vente en ligne seulement, liste complète à part", async () => {
  const { onlineSegments } = await import(pathToFileURL(compiled).href);
  assert.deepEqual(onlineSegments([{ online_boarding: true, n: 1 }, { online_boarding: false, n: 2 }, { n: 3 }]).map((s) => s.n), [1]);
});

test("/admin : aucune alerte sur les trajets sans prix", async () => {
  const { readFile } = await import("node:fs/promises");
  const source = await readFile(new URL("../src/components/admin-portal.tsx", import.meta.url), "utf8");
  assert.doesNotMatch(source, /Trajets sans prix|segment-fares\/missing|MissingFaresAlert/);
});

test("recherche de colis : code, téléphone ou nom, saisies trop courtes refusées", async () => {
  const { parcelSearchError } = await import(pathToFileURL(compiled).href);
  for (const text of ["AX-COL-AB12CD34EF", "ax-col-ab12", "01 00 00 00 09", "+229 0100000009", "000009", "Élo", "Destinataire TEST"]) assert.equal(parcelSearchError(text), "", text);
  for (const text of ["", "  ", "12345", "ab", "+1 23"]) assert.notEqual(parcelSearchError(text), "", text);
});

test("paiement Mobile Money : onglet ouvert au clic, envoyé vers la page, fermé en cas d'échec", async () => {
  const { reservePaymentTab, sendPaymentTab } = await import(pathToFileURL(compiled).href);
  const fake = () => ({ opener: "portail", closed: false, location: { href: "" }, close() { this.closed = true; }, document: { title: "" } });
  const tab = reservePaymentTab(() => fake());
  assert.equal(tab.opener, null);
  assert.equal(sendPaymentTab(tab, "https://paiement.test/TEST"), true);
  assert.equal(tab.location.href, "https://paiement.test/TEST");
  const failed = reservePaymentTab(() => fake());
  assert.equal(sendPaymentTab(failed, null), false);
  assert.equal(failed.closed, true);
  // Onglet bloqué par le navigateur : rien n'est ouvert, le bouton de secours reste.
  assert.equal(reservePaymentTab(() => null), null);
  assert.equal(sendPaymentTab(null, "https://paiement.test/TEST"), false);
});

test("colis non payé : aucun numéro affiché, ni à l'écran ni sur le ticket imprimable", () => {
  assert.equal(parcelNumber("AX-COL-TEST1"), "AX-COL-TEST1");
  assert.equal(parcelNumber(""), "Colis non payé (numéro après paiement)");
  const register = readFileSync(path.join(here, "../src/components/parcel-register.tsx"), "utf8");
  assert.doesNotMatch(register, /\{created\.tracking_number\}/);
  assert.match(register, /receipt\?\.paid && receipt\.tracking_number/);
  const ticket = readFileSync(path.join(here, "../src/app/guichet/colis/[id]/parcel-ticket.tsx"), "utf8");
  assert.match(ticket, /if \(!receipt\.paid \|\| !receipt\.tracking_number\) return/);
  assert.match(ticket, /receipt\.photos/);
});

test("faire le point sur un jour passé : Ma journée et Billets vendus envoient le jour choisi au serveur", () => {
  const sold = readFileSync(path.join(here, "../src/components/sold-today.tsx"), "utf8");
  assert.match(sold, /\/staff\/sales\/summary\/\$\{dayQuery\(day\)\}/);
  assert.match(sold, /\/staff\/sales\/today\/\$\{dayQuery\(day\)\}/);
  assert.match(sold, /<DateField id=\{id\} label="Jour" value=\{day\} max=\{today\}/); // calendrier du site, jamais un jour futur
});

test("droits par agent : Équipe & rôles réservé à l'admin, onglets filtrés, bouton Droits", () => {
  const admin = readFileSync(path.join(here, "../src/components/admin-portal.tsx"), "utf8");
  assert.match(admin, /tab === "equipe" && me\?\.role === "ADMIN"/);
  assert.match(admin, /key !== "equipe" && open\.has\(key\)/);
  assert.match(admin, /\/users\/\$\{user\.id\}\/grants\//);
});

test("IFU facultatif pour la facture normalisée : vente du personnel et réservation client", () => {
  for (const file of ["../src/components/admin-portal.tsx", "../src/components/client-portal.tsx"]) {
    const source = readFileSync(path.join(here, file), "utf8");
    // Envoyé seulement s'il est saisi : sans IFU, la vente reste inchangée.
    assert.match(source, /invoiceIfu\.trim\(\) \? \{ invoice_ifu: invoiceIfu\.trim\(\), invoice_name: invoiceName\.trim\(\) \} : \{\}/);
    assert.match(source, /IFU[^"<]*facultatif/);
  }
});

test("point du car : billets du départ, scannés et non scannés, sur le tableau de bord", () => {
  const admin = readFileSync(path.join(here, "../src/components/admin-portal.tsx"), "utf8");
  assert.match(admin, /<BusCount rows=\{data\.trips\}/);
  assert.match(admin, /Math\.max\(0, row\.sold - row\.checked\)/);
  const report = readFileSync(path.join(here, "../src/components/admin-report.tsx"), "utf8");
  assert.match(report, /"Billets payés"/);
});

test("colis : lien partageable et message WhatsApp", () => {
  const link = parcelLink("https://exemple.test", "AX-COL-TEST1");
  assert.equal(link, "https://exemple.test/c/AX-COL-TEST1");
  const href = parcelWhatsappHref({ tracking_number: "AX-COL-TEST1", sender_name: "TEST Awa", sender_phone: "+229 01 66 00 00 00" }, link);
  assert.match(href, /^https:\/\/wa\.me\/2290166000000\?text=/);
  assert.match(decodeURIComponent(href), /TEST Awa.*AX-COL-TEST1.*\/c\/AX-COL-TEST1/);
});
