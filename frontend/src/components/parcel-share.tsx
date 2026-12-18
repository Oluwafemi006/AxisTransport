"use client";

import { useState } from "react";
import { parcelLink, parcelWhatsappHref } from "@/lib/portal-rules";

// Partage d'un colis payé : ouvrir, envoyer par WhatsApp, copier le lien. Rien tant qu'il n'a pas de numéro (non payé).
export function ParcelShare({ parcel }: { parcel: { tracking_number?: string | null; sender_name?: string; sender_phone?: string } }) {
  const [copied, setCopied] = useState(false);
  const number = parcel.tracking_number ?? "";
  if (!number) return null;
  const link = parcelLink(typeof window === "undefined" ? "" : window.location.origin, number);
  return (
    <span className="inline-flex flex-wrap gap-2">
      <a className="secondary-button" href={link} target="_blank" rel="noreferrer">Ouvrir le colis</a>
      <a className="secondary-button" href={parcelWhatsappHref({ ...parcel, tracking_number: number }, link)} target="_blank" rel="noopener noreferrer">WhatsApp</a>
      <button
        type="button"
        className="secondary-button"
        onClick={() => { void navigator.clipboard?.writeText(link).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 2000); }); }}
      >
        {copied ? "Lien copié" : "Copier le lien"}
      </button>
    </span>
  );
}
