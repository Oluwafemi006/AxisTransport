"use client";

import { useParams } from "next/navigation";
import { Parcels } from "@/components/client-portal";

// Lien partagé d'un colis payé (WhatsApp, copie) : suivi public, sans nom ni téléphone (décidé par le serveur).
export default function PublicParcelPage() {
  const params = useParams();
  const code = decodeURIComponent(String(params?.code ?? ""));
  return (
    <main style={{ padding: "24px 16px", display: "flex", justifyContent: "center" }}>
      <Parcels initialCode={code} />
    </main>
  );
}
