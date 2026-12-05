"use client";

import { useStaffPrefix } from "@/lib/use-staff-prefix";

// Manifeste de l'espace (installation sur le téléphone), servi sous l'adresse de l'espace, masquée ou non.
export function SpaceManifest({ space }: { space: "admin" | "guichet" | "controleur" }) {
  const prefix = useStaffPrefix();
  return <link rel="manifest" href={`${prefix}/${space}/manifest.webmanifest`} />;
}
