import type { Metadata } from "next";
import { SpaceManifest } from "@/components/space-manifest";
import { CounterPortal } from "@/components/counter-portal";

// Installable séparément : manifeste et portée propres à cet espace, sous son adresse (voir src/lib/staff-path.ts).
// manifest: null : pas le manifeste du site client (hérité) ; celui de l'espace est ajouté par <SpaceManifest>.
export const metadata: Metadata = { manifest: null, title: "Guichet", appleWebApp: { capable: true, title: "Axis Guichet", statusBarStyle: "default" } };

export default function CounterPage() {
  return <><SpaceManifest space="guichet" /><CounterPortal /></>;
}
