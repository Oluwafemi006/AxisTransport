// Client choisi dans la fiche « Clients » : son nom et son numéro remplissent la vente suivante (billet ou colis).
const KEY = "axis-client-prefill";
// Prévient un formulaire de vente déjà ouvert sur la même page (il a lu le stockage à son ouverture).
export const CLIENT_PREFILL = "axis-client-prefill-changed";

export type ClientPrefill = { name: string; phone: string };

export function setClientPrefill(value: ClientPrefill) {
  try { window.sessionStorage.setItem(KEY, JSON.stringify(value)); } catch { /* stockage indisponible : saisie à la main */ }
  window.dispatchEvent(new Event(CLIENT_PREFILL));
}

/** Lu une seule fois : la vente suivante repart d'un formulaire vide. */
export function takeClientPrefill(): ClientPrefill | null {
  try {
    const raw = window.sessionStorage.getItem(KEY);
    window.sessionStorage.removeItem(KEY);
    const value = raw ? JSON.parse(raw) : null;
    return value && typeof value.name === "string" && typeof value.phone === "string" ? value : null;
  } catch {
    return null;
  }
}

/** Lien WhatsApp vers le client, message prêt à envoyer (l'agent appuie lui-même sur « Envoyer »). */
export function whatsappThanksLink(phone: string, name: string) {
  const digits = phone.replace(/\D/g, "");
  const international = digits.length <= 10 ? `229${digits}` : digits;
  const text = `Bonjour ${name}, merci d'être passé dans notre agence pour votre transport. Nous espérons que vous avez passé un très bon voyage.`;
  return `https://wa.me/${international}?text=${encodeURIComponent(text)}`;
}
