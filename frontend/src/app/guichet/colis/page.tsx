import type { Metadata } from "next";
import { SpaceManifest } from "@/components/space-manifest";
import { ParcelDesk } from "@/components/parcel-desk";

// manifest: null : pas le manifeste du site client (hérité) ; celui de l'espace est ajouté par <SpaceManifest>.
export const metadata: Metadata = { manifest: null, title: "Rechercher un colis", robots: { index: false } };

export default function ParcelDeskPage() {
  return <><SpaceManifest space="guichet" /><ParcelDesk /></>;
}
