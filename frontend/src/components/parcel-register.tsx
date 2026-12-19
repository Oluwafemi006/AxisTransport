"use client";

import { ParcelShare } from "./parcel-share";
import { SelectField } from "./select-field";
import { useEffect, useState } from "react";
import { takeClientPrefill } from "@/lib/client-prefill";

import { apiFetch, apiList, money } from "@/lib/api";
import { parcelFormError, reservePaymentTab, sendPaymentTab, type ParcelDraft } from "@/lib/portal-rules";
import type { Location, PaymentMethod } from "@/lib/types";
import { SectionHeading, useActionFeedback } from "./ui";

type Receipt = { tracking_number: string; origin: string; destination: string; amount: number | null; currency: string; paid: boolean; payment_mode: string };
type Created = { id: number; tracking_number: string; amount: string | number | null };

// Réduction des photos avant l'envoi (comme l'application) : une photo de téléphone dépasse souvent 5 Mo,
// limite du serveur. Plus grand côté 1600 px, JPEG ; en cas d'échec du navigateur, le fichier part tel quel.
const MAX_SIDE_PX = 1600;
async function shrinkPhoto(file: File): Promise<File> {
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, MAX_SIDE_PX / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d")?.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.82));
    return blob ? new File([blob], "colis.jpg", { type: "image/jpeg" }) : file;
  } catch { return file; }
}

// Moyen de paiement en ligne : même règle que la liste des colis du guichet.
function isOnlineMethod(method: PaymentMethod) {
  return method.online === true || ["FEDAPAY", "KKIAPAY"].includes(method.code.toUpperCase());
}

const emptyDraft: ParcelDraft = { sender_name: "", sender_phone: "", recipient_name: "", recipient_phone: "", origin: "", destination: "", description: "", amount: "" };

// Enregistrement d'un colis au guichet (et dans l'admin) : même route et mêmes règles que l'application
// (POST /staff/sales/parcel/ avec 1 à 3 photos, puis encaissement /parcels/<id>/pay/). Le prix vient du serveur.
export function ParcelRegister() {
  const feedback = useActionFeedback();
  const [places, setPlaces] = useState<Location[]>([]);
  const [methods, setMethods] = useState<PaymentMethod[]>([]);
  const [draft, setDraft] = useState<ParcelDraft>(emptyDraft);
  // Client choisi dans « Clients » : expéditeur déjà rempli.
  useEffect(() => {
    const client = takeClientPrefill();
    if (client) setDraft((current) => ({ ...current, sender_name: client.name, sender_phone: client.phone }));
  }, []);
  // Prix de base de l'agence (/admin), proposé dans le champ prix ; l'agent le change si besoin.
  const [basePrice, setBasePrice] = useState("");
  const [photos, setPhotos] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<Created | null>(null);
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [paymentUrl, setPaymentUrl] = useState<string | null>(null);

  useEffect(() => {
    apiList<Location>("/client/locations/", false).then((rows) => setPlaces(rows.filter((row) => row.active))).catch(() => undefined);
    apiList<PaymentMethod>("/payment-methods/").then((rows) => setMethods(rows.filter((row) => row.active))).catch(() => undefined);
    apiFetch<{ parcel_base_fcfa: number | string | null }>("/staff/sales/options/").then((options) => {
      const base = options.parcel_base_fcfa === null || options.parcel_base_fcfa === undefined ? "" : String(Math.round(Number(options.parcel_base_fcfa)));
      setBasePrice(base);
      setDraft((current) => (current.amount ? current : { ...current, amount: base }));
    }).catch(() => undefined);
  }, []);

  // Aperçus des photos choisies (libérés quand la liste change).
  const [previews, setPreviews] = useState<string[]>([]);
  useEffect(() => {
    const urls = photos.map((photo) => URL.createObjectURL(photo));
    setPreviews(urls);
    return () => urls.forEach((url) => URL.revokeObjectURL(url));
  }, [photos]);
  function addPhotos(files: FileList | null) {
    // Copie immédiate : le champ est vidé juste après (pour reprendre la même photo), ce qui vide aussi cette
    // liste ; lue plus tard par setPhotos, elle était vide et la photo disparaissait (constaté le 05/12/2026).
    const picked = Array.from(files ?? []);
    if (!picked.length) return;
    setPhotos((current) => [...current, ...picked].slice(0, 3));
  }

  // Un bouton par mode : le premier moyen en ligne actif, et le premier moyen hors ligne (espèces).
  const onlineMethod = methods.find(isOnlineMethod) ?? null;
  const cashMethod = methods.find((method) => !isOnlineMethod(method)) ?? null;

  const set = (key: keyof ParcelDraft) => (value: string) => setDraft({ ...draft, [key]: value });
  // Colis envoyé, ou excédent de bagage d'un voyageur (prix toujours saisi par l'agent).
  const [excess, setExcess] = useState(false);
  function chooseKind(value: boolean) {
    setExcess(value);
    setDraft((current) => ({ ...current, amount: value ? "" : basePrice, recipient_name: "", recipient_phone: "" }));
  }

  // Un seul clic : le colis est enregistré puis encaissé. Mobile Money : l'onglet de paiement est ouvert dès le
  // clic (un navigateur bloque une ouverture faite après la réponse du serveur). Espèces : l'agent atteste les avoir reçues.
  async function registerAndPay(method: PaymentMethod) {
    if (busy) return;
    const problem = parcelFormError(draft, photos.length, excess);
    if (problem) { feedback.failure(null, problem); return; }
    const online = isOnlineMethod(method);
    if (!online && !window.confirm(`Espèces reçues ? Confirmez avoir reçu ${money(draft.amount.replace(/[\s\u202f\u00a0]/g, ""))} de l’expéditeur.`)) return;
    const tab = online ? reservePaymentTab() : null;
    const body = new FormData();
    Object.entries(draft).forEach(([key, value]) => body.append(key, value.trim()));
    body.append("kind", excess ? "EXCESS_BAGGAGE" : "SHIPMENT");
    setBusy(true);
    let parcel: Created | null = null;
    try {
      (await Promise.all(photos.map(shrinkPhoto))).forEach((photo) => body.append("photos", photo));
      parcel = await apiFetch<Created>("/staff/sales/parcel/", { method: "POST", body });
      setCreated(parcel);
    } catch (reason) {
      sendPaymentTab(tab, null);
      feedback.failure(reason, "Le colis n’a pas été enregistré.");
      setBusy(false);
      return;
    }
    await pay(method, parcel, tab);
  }

  async function pay(method: PaymentMethod, parcel: Created | null = created, reserved?: ReturnType<typeof reservePaymentTab>) {
    if (!parcel) return;
    // Relance depuis l'écran suivant : l'agent atteste encore les espèces reçues.
    if (reserved === undefined && !isOnlineMethod(method) && !window.confirm(`Espèces reçues ? Confirmez avoir reçu ${money(parcel.amount)} de l’expéditeur.`)) return;
    const tab = reserved !== undefined ? reserved : isOnlineMethod(method) ? reservePaymentTab() : null;
    setBusy(true);
    try {
      const result = await apiFetch<{ checkout: { payment_url?: string | null } | null; receipt: Receipt }>(`/parcels/${parcel.id}/pay/`, { method: "POST", body: JSON.stringify({ payment_method: method.id }) });
      setReceipt(result.receipt);
      setPaymentUrl(result.checkout?.payment_url ?? null);
      const opened = sendPaymentTab(tab, result.receipt.paid ? null : result.checkout?.payment_url);
      if (result.receipt.paid) feedback.success(`Colis ${result.receipt.tracking_number} enregistré et encaissé.`);
      else if (result.checkout?.payment_url) feedback.info(opened ? "Colis enregistré. Page de paiement ouverte : après le paiement, cliquez sur « Vérifier le paiement ». Le numéro de suivi s’affiche après le paiement." : "Colis enregistré. Cliquez sur « Ouvrir la page de paiement », puis sur « Vérifier le paiement ». Le numéro de suivi s’affiche après le paiement.");
    } catch (reason) {
      sendPaymentTab(tab, null);
      // Le colis est enregistré : l'agent relance l'encaissement depuis l'écran suivant, sans le ressaisir.
      feedback.failure(reason, "Colis enregistré, mais l’encaissement n’a pas abouti : pas de numéro de suivi tant qu’il n’est pas payé. Réessayez ci-dessous.");
    } finally { setBusy(false); }
  }

  async function verify() {
    if (!created) return;
    setBusy(true);
    try {
      const result = await apiFetch<{ receipt: Receipt }>(`/parcels/${created.id}/verify/`, { method: "POST", body: "{}" });
      setReceipt(result.receipt);
      if (result.receipt.paid) feedback.success("Paiement reçu.");
      else feedback.failure(null, "Paiement pas encore reçu. Réessayez dans un instant.");
    } catch (reason) { feedback.failure(reason, "La vérification n’a pas abouti."); }
    finally { setBusy(false); }
  }

  function restart() { setDraft({ ...emptyDraft, amount: basePrice }); setExcess(false); setPhotos([]); setCreated(null); setReceipt(null); setPaymentUrl(null); }

  const field = (key: keyof ParcelDraft, label: string, type = "text") => (
    <label className="block"><span className="field-label">{label}</span>
      <input className="field" type={type} inputMode={type === "tel" ? "tel" : undefined} value={draft[key]} onChange={(e) => set(key)(e.target.value)} />
    </label>
  );
  const city = (key: "origin" | "destination", label: string, other: string) => (
    <label className="block"><span className="field-label">{label}</span>
      <SelectField className="field" value={draft[key]} onChange={(e) => set(key)(e.target.value)}>
        <option value="">Choisir</option>
        {places.filter((place) => String(place.id) !== other).map((place) => <option key={place.id} value={place.id}>{place.name}</option>)}
      </SelectField>
    </label>
  );

  return (
    <section className="card mt-5 min-w-0">
      <SectionHeading eyebrow="Colis déposé au guichet" title="Enregistrer un colis" />
      {!created ? (
        <form onSubmit={(event) => event.preventDefault()} className="grid gap-3 sm:grid-cols-2">
          <div className="flex flex-wrap gap-2 sm:col-span-2" role="group" aria-label="Type de colis">
            <button type="button" className={excess ? "secondary-button" : "primary-button"} aria-pressed={!excess} onClick={() => chooseKind(false)}>Colis envoyé</button>
            <button type="button" className={excess ? "primary-button" : "secondary-button"} aria-pressed={excess} onClick={() => chooseKind(true)}>Excédent de bagage</button>
          </div>
          {excess && <p className="text-sm text-slate-600 sm:col-span-2">Bagage d’un voyageur au-delà de la norme : il voyage avec. Saisissez le prix à payer.</p>}
          {/* Deux boutons : la caméra du téléphone, ou une image déjà prise (ordinateur, galerie). Les photos s'ajoutent (3 au plus). */}
          <div className="block sm:col-span-2">
            <span className="field-label">Photos du colis (1 à 3)</span>
            <div className="mt-1 flex flex-wrap gap-2">
              <label className={`secondary-button cursor-pointer ${photos.length >= 3 ? "pointer-events-none opacity-50" : ""}`}>
                Prendre une photo
                <input className="sr-only" type="file" accept="image/*" capture="environment" disabled={photos.length >= 3} onChange={(e) => { addPhotos(e.target.files); e.target.value = ""; }} />
              </label>
              <label className={`secondary-button cursor-pointer ${photos.length >= 3 ? "pointer-events-none opacity-50" : ""}`}>
                Choisir une image
                <input className="sr-only" type="file" accept="image/*" multiple disabled={photos.length >= 3} onChange={(e) => { addPhotos(e.target.files); e.target.value = ""; }} />
              </label>
            </div>
            {photos.length > 0 ? (
              <div className="mt-2 flex flex-wrap gap-2">
                {photos.map((photo, index) => (
                  <div key={`${photo.name}-${index}`} className="relative">
                    <img src={previews[index]} alt={`Photo ${index + 1} du colis`} className="h-20 w-20 rounded object-cover" />
                    <button type="button" aria-label={`Retirer la photo ${index + 1}`} className="absolute -right-2 -top-2 h-6 w-6 rounded-full bg-red-600 text-xs font-bold text-white" onClick={() => setPhotos(photos.filter((_, i) => i !== index))}>×</button>
                  </div>
                ))}
              </div>
            ) : <span className="mt-1 block text-xs text-slate-500">{excess ? "Photo facultative pour un excédent de bagage." : "Prenez ou choisissez au moins une photo."}</span>}
          </div>
          {field("sender_name", excess ? "Nom du voyageur" : "Nom de l’expéditeur")}
          {field("sender_phone", excess ? "Téléphone du voyageur" : "Téléphone de l’expéditeur", "tel")}
          {!excess && field("recipient_name", "Nom du destinataire")}
          {!excess && field("recipient_phone", "Téléphone du destinataire", "tel")}
          {city("origin", "Ville de départ", draft.destination)}
          {city("destination", "Ville d’arrivée", draft.origin)}
          <label className="block sm:col-span-2"><span className="field-label">Description du colis</span>
            <input className="field" value={draft.description} onChange={(e) => set("description")(e.target.value)} placeholder="Ex. : carton de vêtements, 8 kg" />
          </label>
          <label className="block sm:col-span-2"><span className="field-label">{excess ? "Prix de l’excédent (FCFA)" : "Prix du colis (FCFA)"}</span>
            <input className="field" inputMode="numeric" value={draft.amount} onChange={(e) => set("amount")(e.target.value)} placeholder="Ex. 1500" />
          </label>
          <div className="grid gap-2 sm:col-span-2 sm:grid-cols-2">
            {onlineMethod && <button type="button" className="primary-button" disabled={busy} onClick={() => void registerAndPay(onlineMethod)}>{busy ? "Patientez…" : "Demander le paiement Mobile Money"}</button>}
            {cashMethod && <button type="button" className="secondary-button" disabled={busy} onClick={() => void registerAndPay(cashMethod)}>{busy ? "Patientez…" : "Payé en espèces"}</button>}
          </div>
          {!onlineMethod && !cashMethod && <p className="text-sm text-slate-500 sm:col-span-2">Aucun moyen de paiement actif : ajoutez-en un dans « Tarifs & règles ».</p>}
        </form>
      ) : (
        <div className="space-y-3">
          {/* Numéro de suivi : seulement après un paiement confirmé (règle de l'agence, appliquée par le serveur). */}
          {receipt?.paid && receipt.tracking_number
            ? <><p className="text-lg font-extrabold break-all">{receipt.tracking_number}</p><ParcelShare parcel={{ tracking_number: receipt.tracking_number }} /></>
            : <p className="notice notice-info" role="status">Paiement en attente : le numéro de suivi s’affiche après le paiement.</p>}
          <p className="text-sm">Prix : <b>{created.amount !== null && created.amount !== "" ? money(created.amount) : "À renseigner par l’agence"}</b></p>
          {!receipt?.paid && (
            <div className="flex flex-wrap gap-2">
              {onlineMethod && <button type="button" className="primary-button" disabled={busy || created.amount === null} onClick={() => void pay(onlineMethod)}>Demander le paiement Mobile Money</button>}
              {cashMethod && <button type="button" className="secondary-button" disabled={busy || created.amount === null} onClick={() => void pay(cashMethod)}>Payé en espèces</button>}
              {paymentUrl && <a className="secondary-button" href={paymentUrl} target="_blank" rel="noopener noreferrer">Ouvrir la page de paiement</a>}
              {paymentUrl && <button type="button" className="secondary-button" disabled={busy} onClick={() => void verify()}>Vérifier le paiement</button>}
            </div>
          )}
          {receipt?.paid && <p className="notice">Encaissé ({receipt.payment_mode}) · {receipt.origin} → {receipt.destination}</p>}
          <button type="button" className="text-button" onClick={restart}>Nouveau colis</button>
        </div>
      )}
    </section>
  );
}
