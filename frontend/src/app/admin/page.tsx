import type { Metadata } from "next";
import { SpaceManifest } from "@/components/space-manifest";
import { AdminPortal } from "@/components/admin-portal";

// Installable séparément : manifeste et portée propres à cet espace, sous son adresse (voir src/lib/staff-path.ts).
// manifest: null : pas le manifeste du site client (hérité) ; celui de l'espace est ajouté par <SpaceManifest>.
export const metadata: Metadata = { manifest: null, title: "Administration", appleWebApp: { capable: true, title: "Axis Admin", statusBarStyle: "default" } };

export default function AdminPage() {
  return <><SpaceManifest space="admin" /><AdminPortal /></>;
}

