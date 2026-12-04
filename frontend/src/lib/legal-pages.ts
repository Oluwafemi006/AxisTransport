// Pages publiques /privacy et /suppression-compte : HTML simple produit sur le serveur, sans aucun script,
// lisible sans connexion. Contenu fondé uniquement sur ce que fait le code ; les points ouverts sont marqués « À valider ».

export interface PrivacyContact {
  legal_name: string;
  email: string;
  contact_phone: string;
  contact_whatsapp: string;
}

export const EMPTY_CONTACT: PrivacyContact = { legal_name: "", email: "", contact_phone: "", contact_whatsapp: "" };

function escape(value: string): string {
  return value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

// Coordonnées saisies dans /admin (adresse publique /client/privacy-contact/) ; vides si l'API ne répond pas.
export function readPrivacyContact(payload: unknown): PrivacyContact {
  const source = (payload && typeof payload === "object" ? payload : {}) as Record<string, unknown>;
  const text = (key: keyof PrivacyContact) => (typeof source[key] === "string" ? (source[key] as string).trim() : "");
  return { legal_name: text("legal_name"), email: text("email"), contact_phone: text("contact_phone"), contact_whatsapp: text("contact_whatsapp") };
}

const toValidate = (what: string) => ` <span class="v">À valider : ${escape(what)}</span>`;

function companyName(contact: PrivacyContact) {
  return escape(contact.legal_name || "Axis Transport");
}

function contactBlock(contact: PrivacyContact) {
  const lines = [["E-mail", contact.email], ["Téléphone", contact.contact_phone], ["WhatsApp", contact.contact_whatsapp]].filter(([, value]) => value);
  if (lines.length === 0) return "<p>Coordonnées : À renseigner.</p>";
  return `<ul>${lines.map(([label, value]) => `<li>${label} : ${escape(value)}</li>`).join("")}</ul>`;
}

function page(title: string, body: string) {
  return `<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${escape(title)} · Axis Transport</title>
<style>
body{margin:0;background:#fff;color:#1f2937;font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:760px;margin:0 auto;padding:24px 16px 48px}
h1{font-size:1.6rem;margin:12px 0 16px;color:#0b3c74}
h2{font-size:1.15rem;margin:24px 0 8px}
ul{padding-left:20px}li{margin:4px 0}
a{color:#0b3c74}
.v{display:inline-block;padding:0 6px;border-radius:4px;background:#fef3c7;color:#92400e;font-weight:600;font-size:.9em}
.links{margin-top:32px;font-size:.9rem}
.btn{display:inline-block;margin:8px 0 4px;padding:12px 18px;border-radius:10px;background:#b91c1c;color:#fff;font-weight:700;text-decoration:none}
.c{display:inline-block;padding:2px 8px;border:2px solid #b91c1c;border-radius:4px;background:#fee2e2;color:#b91c1c;font-weight:800}
</style>
</head>
<body>
<main>
<p><a href="/">← Axis Transport</a></p>
<h1>${escape(title)}</h1>
${body}
<p class="links"><a href="/privacy">Politique de confidentialité</a> · <a href="/suppression-compte">Suppression de compte</a> · <a href="/conditions-de-vente">Conditions de vente</a></p>
</main>
</body>
</html>`;
}

export function privacyPage(contact: PrivacyContact): string {
  const name = companyName(contact);
  return page("Politique de confidentialité", `
<p>Dernière mise à jour : 29 novembre 2026.</p>
<p>Cette politique explique quelles données ${name} utilise sur son site et dans son application (billets de car, colis, location de véhicules), pourquoi, avec qui elles sont partagées, combien de temps elles sont gardées et comment exercer vos droits.</p>

<h2>1. Responsable et contact</h2>
<p>Le responsable des données est ${name}.${toValidate("personne responsable des données personnelles")}</p>
${contactBlock(contact)}

<h2>2. Données que nous utilisons et pourquoi</h2>
<ul>
<li><strong>Votre compte</strong> : identifiant, prénom, nom, téléphone, e-mail et mot de passe (gardé sous forme chiffrée, jamais lisible). Pour vous connecter, retrouver vos billets et vous envoyer les codes et liens de sécurité (vérification de l’e-mail, mot de passe oublié).</li>
<li><strong>Billets</strong> : nom et téléphone de chaque passager, téléphone et e-mail de contact, trajet, date, siège, points de montée et de descente, montant. Pour émettre le billet, le contrôler à la montée et vous joindre en cas de changement.</li>
<li><strong>Contact d’urgence</strong> : le numéro d’un proche, demandé à chaque achat de billet. Pour le prévenir en cas d’urgence ; le personnel peut le corriger. Il est effacé à la suppression du compte.</li>
<li><strong>Report d’un voyage</strong> : ancien et nouveau départ, sièges, paiement, agent, et le numéro Mobile Money donné à l’agent. Pour tracer le report.</li>
<li><strong>Conditions de vente</strong> : la date, la version du texte accepté et le canal (site ou application) sont enregistrés avec l’achat.</li>
<li><strong>Réservation sans compte</strong> : les mêmes informations ; votre navigateur garde un lien vers la réservation pendant le paiement.</li>
<li><strong>Colis</strong> : nom et téléphone de l’expéditeur et du destinataire, description, 1 à 3 photos prises au dépôt, départ et arrivée, identité de la personne qui retire le colis. Pour suivre le colis et le remettre à la bonne personne.</li>
<li><strong>Locations</strong> : véhicule, dates, option chauffeur, nom et prénoms du conducteur, numéros du CIP et du permis de conduire, et le cas échéant une photo de ces pièces enregistrée par l’agence, zone de circulation, montant et caution. Pour vérifier l’identité du conducteur et suivre le véhicule loué.</li>
<li><strong>Paiements</strong> : montant, mode de paiement, numéro de la transaction Mobile Money et statut. Pour n’émettre un billet qu’après un paiement vérifié et pour la comptabilité.</li>
<li><strong>Contrôle et historique</strong> : heure du contrôle d’un billet et agent qui l’a fait ; date et auteur des modifications d’un compte, d’un billet, d’un colis ou d’une location. Pour la sécurité et le règlement des litiges.</li>
<li><strong>Protection contre les abus</strong> : l’adresse IP et le numéro de téléphone utilisés pour réserver ou se connecter sont gardés en mémoire le temps de limiter les essais répétés.</li>
</ul>

<h2>3. Ce que nous n’utilisons pas</h2>
<ul>
<li>Aucune localisation de votre téléphone.</li>
<li>Aucune notification envoyée sur votre téléphone.</li>
<li>Aucun outil de mesure d’audience ni de publicité, aucun cookie publicitaire.</li>
<li>Aucun enregistrement du son.</li>
<li>Nous ne vendons pas vos données.</li>
</ul>

<h2>4. Sur votre téléphone ou votre navigateur</h2>
<ul>
<li>Votre session de connexion et une copie de vos billets confirmés (pour les montrer sans réseau) restent sur votre appareil.</li>
<li>Le verrouillage par empreinte ou visage est vérifié par votre téléphone : l’application ne reçoit jamais votre empreinte ni votre visage.</li>
<li>La caméra sert seulement au personnel, pour scanner les billets et photographier les colis.</li>
<li>Les boutons WhatsApp, appel et itinéraire ouvrent WhatsApp, votre téléphone ou Google Maps seulement quand vous les touchez ; ces services appliquent alors leurs propres règles.</li>
</ul>

<h2>5. Qui y a accès</h2>
<ul>
<li>Vous, depuis votre compte.</li>
<li>Le personnel de l’agence, selon son rôle : le guichet et le contrôle voient ce qui est utile à leur service ; les numéros de CIP et de permis sont masqués au guichet.</li>
<li>Toute personne qui connaît la référence d’un billet (ou scanne son code) peut voir la page publique du billet : nom du passager, trajet et siège. Ne partagez votre billet qu’avec le voyageur.</li>
</ul>

<h2>6. Prestataires</h2>
<p>Ils traitent les données seulement pour le service indiqué :</p>
<ul>
<li><strong>Le prestataire de paiement Mobile Money</strong> : nous lui transmettons le montant et la référence de la réservation, du billet ou du colis, jamais votre nom ni votre téléphone. Vous saisissez votre numéro de paiement directement sur sa page.</li>
<li><strong>Cloudinary</strong>, pour conserver les photos des colis et des véhicules.</li>
<li><strong>Un service d’envoi d’e-mails</strong>, pour les e-mails de vérification et de mot de passe oublié.${toValidate("nom du service")}</li>
<li><strong>L’hébergeur du serveur.</strong>${toValidate("nom et pays de l’hébergeur")}</li>
</ul>
<p>Certains de ces prestataires peuvent conserver les données hors du Bénin.${toValidate("pays de conservation des données")}</p>

<h2>7. Sécurité</h2>
<p>Les échanges entre l’application, le site et le serveur sont chiffrés (HTTPS). Les mots de passe sont chiffrés. L’accès du personnel dépend de son rôle et les actions sensibles sont enregistrées. Un lien « mot de passe oublié » ne sert qu’une fois et expire après une durée limitée.</p>

<h2>8. Durée de conservation</h2>
<ul>
<li>Sauvegardes de la base de données : 14 jours.</li>
<li>Compte : tant que vous ne le supprimez pas.</li>
<li>Billets, colis, locations et paiements : gardés pour la comptabilité, sans nom ni coordonnées après la suppression du compte. Aucune durée de conservation n’est fixée pour l’instant ; cette page sera mise à jour si une durée est fixée.</li>
</ul>

<h2>9. Vos droits</h2>
<ul>
<li><strong>Accès et correction</strong> : vous corrigez votre prénom, votre nom, votre téléphone et votre e-mail dans votre profil, sur le site ou dans l’application.</li>
<li><strong>Suppression</strong> : sur le site ou dans l’application, « Profil », puis « Supprimer mon compte ». Voir la page <a href="/suppression-compte">Suppression de compte</a>.</li>
<li><strong>Autres demandes</strong> (copie de vos données, opposition) : écrivez-nous avec les coordonnées ci-dessus.</li>
<li><strong>Réclamation</strong> : vous pouvez saisir l’Autorité de Protection des Données à caractère Personnel (APDP) du Bénin.${toValidate("texte de loi applicable (Code du numérique, loi n° 2017-20) et coordonnées de l’APDP")}</li>
</ul>

<h2>10. Modifications</h2>
<p>Nous mettons cette page à jour quand le service change ; la date en haut de page indique la dernière version.</p>`);
}

// Emplacement de l'e-mail de l'agence tant qu'il n'est pas saisi dans /admin : aucune adresse n'est inventée.
const TO_CONFIRM = `<span class="c">À CONFIRMER</span>`;

export function accountDeletionPage(contact: PrivacyContact): string {
  const email = contact.email
    ? `par e-mail à <strong>${escape(contact.email)}</strong>`
    : `par e-mail à l’adresse de contact de l’agence (${TO_CONFIRM} : adresse non encore saisie)`;
  return page("Suppression de compte", `
<p><strong>Axis Transport</strong> : suppression d’un compte client créé dans l’application ou sur le site.</p>
<p><a class="btn" href="/supprimer-mon-compte">Supprimer mon compte maintenant</a></p>
<h2>Comment supprimer votre compte</h2>
<ul>
<li><strong>Sur cette page, sans l’application</strong> : « Supprimer mon compte maintenant », saisissez votre téléphone (ou identifiant) et votre mot de passe, puis confirmez.</li>
<li><strong>Dans l’application ou sur le site</strong> : ouvrez « Profil », puis « Supprimer mon compte », lisez ce qui est supprimé et conservé, saisissez votre mot de passe et confirmez.</li>
<li><strong>Si vous ne pouvez plus vous connecter</strong> : écrivez ${email}, depuis l’adresse ou avec le numéro de téléphone de votre compte, en indiquant votre identifiant.</li>
</ul>
<h2>Quand la suppression est refusée</h2>
<p>La suppression attend la fin du service en cours si vous avez :</p>
<ul>
<li>un billet payé pour un voyage qui n’est pas encore parti ;</li>
<li>un colis qui n’est pas encore retiré (ni annulé) ;</li>
<li>une location demandée, confirmée ou en cours ;</li>
<li>un paiement Mobile Money encore en attente.</li>
</ul>
<h2>Données supprimées</h2>
<ul>
<li>Votre prénom, votre nom, votre numéro de téléphone, votre adresse e-mail et votre identifiant.</li>
<li>Votre mot de passe : la connexion devient impossible et vos sessions ouvertes sont fermées.</li>
<li>Les noms et numéros de téléphone inscrits sur vos billets, réservations et colis.</li>
<li>Sur votre téléphone : la copie de vos billets et votre session.</li>
</ul>
<h2>Données conservées sous forme anonymisée</h2>
<ul>
<li>Les billets (trajet, siège, date, montant, statut) et les réservations.</li>
<li>Les paiements (montant, date, numéro de transaction Mobile Money).</li>
<li>Les colis et les locations déjà enregistrés, sans nom, téléphone ni numéro de CIP ou de permis.</li>
</ul>
<p>Ces données ne permettent plus de vous identifier par votre nom ou vos coordonnées. Elles sont gardées pour la comptabilité de l’agence.</p>
<p>Limite : les photos du CIP ou du permis éventuellement enregistrées par l’agence pour une location ne sont pas encore effacées automatiquement.${toValidate("effacement de ces photos")}</p>
<p>Limite : les notes libres écrites par le personnel dans l’historique d’un billet ou d’un colis ne sont pas modifiées.</p>
<h2>Durée de conservation</h2>
<p>Données anonymisées (billets, paiements, colis, locations) : aucune durée de conservation n’est fixée pour l’instant. Elles ne permettent plus de vous identifier et sont gardées pour la comptabilité de l’agence. Cette page sera mise à jour si une durée est fixée.</p>
<p>Sauvegardes de la base de données : 14 jours. Les données d’un compte supprimé peuvent y rester jusqu’à cette échéance.</p>
<p>Plus de détails : <a href="/privacy">Politique de confidentialité</a>.</p>`);
}

export function salesTermsPage(contact: PrivacyContact): string {
  return page("Conditions de vente", `
<p>Version du 29 novembre 2026 (n° 2).</p>
<p>Ces conditions s’appliquent aux billets de car vendus par ${companyName(contact)}, en ligne, au guichet ou à bord.</p>
<h2>Prix</h2>
<p>Le prix affiché est le prix payé. Le prix d’une réservation et celui du jour du voyage peuvent être différents ; le jour du voyage commence à minuit, heure du Bénin.</p>
<h2>Remboursement</h2>
<p>Aucun remboursement : un billet payé n’est ni repris ni remboursé.</p>
<h2>Validité et report</h2>
<ul>
<li>Le billet est valable 15 jours.</li>
<li>Un billet non utilisé peut être reporté une seule fois, contre 1 000 FCFA, pendant ces 15 jours et selon les places disponibles.</li>
<li>Un voyage est raté quand le billet n’a pas été scanné à la fin du voyage, ou au plus tard à minuit (heure du Bénin).</li>
<li>Le report se fait sur le même trajet, vers un départ situé dans ces 15 jours. Il ne prolonge pas la validité.</li>
<li>Après 15 jours à partir de la date du voyage, le billet est expiré.</li>
</ul>
<h2>Montée dans une ville intermédiaire</h2>
<p>Elle se réserve en ligne jusqu’à la veille du voyage. L’agence appelle le voyageur pour convenir du lieu de montée. Le jour du voyage, contactez l’agence.</p>
<h2>Contact d’urgence</h2>
<p>Le numéro d’un proche est demandé à chaque achat, pour le prévenir en cas d’urgence pendant le voyage.</p>
<h2>Contact</h2>
${contactBlock(contact)}`);
}

export async function loadPrivacyContact(apiUrl: string | undefined): Promise<PrivacyContact> {
  const base = (apiUrl ?? "").replace(/\/$/, "");
  if (!base) return EMPTY_CONTACT;
  try {
    const response = await fetch(`${base}/client/privacy-contact/`, { cache: "no-store", signal: AbortSignal.timeout(5000) });
    return response.ok ? readPrivacyContact(await response.json()) : EMPTY_CONTACT;
  } catch {
    return EMPTY_CONTACT;
  }
}

export function htmlResponse(html: string): Response {
  return new Response(html, { headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } });
}
