import type { Metadata } from "next";
import { ParcelDesk } from "@/components/parcel-desk";

export const metadata: Metadata = { title: "Rechercher un colis", robots: { index: false }, manifest: "/manifest-guichet.webmanifest" };

export default function ParcelDeskPage() {
  return <ParcelDesk />;
}
