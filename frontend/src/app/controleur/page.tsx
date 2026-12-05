import type { Metadata } from "next";
import { SpaceManifest } from "@/components/space-manifest";
import { ControllerPortal } from "@/components/controller-portal";

// Installable séparément : manifeste et portée propres à cet espace, sous son adresse (voir src/lib/staff-path.ts).
// manifest: null : pas le manifeste du site client (hérité) ; celui de l'espace est ajouté par <SpaceManifest>.
export const metadata: Metadata = { manifest: null, title: "Contrôle des billets", appleWebApp: { capable: true, title: "Axis Contrôle", statusBarStyle: "default" } };

export default function ControllerPage() {
  return <><SpaceManifest space="controleur" /><ControllerPortal /></>;
}
