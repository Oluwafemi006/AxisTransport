import type { Metadata } from "next";

export const metadata: Metadata = { title: "Page introuvable", robots: { index: false } };

// Adresse inconnue (et adresses simples des espaces du personnel quand elles sont masquées) : même page, en français.
export default function NotFound() {
  return (
    <main className="mx-auto w-full max-w-xl px-4 py-16 text-center">
      <h1 className="text-2xl font-extrabold text-[var(--navy)]">Page introuvable</h1>
      <p className="mt-3 text-slate-600">Cette adresse n’existe pas.</p>
      <p className="mt-6"><a className="primary-button" href="/">Accueil Axis Transport</a></p>
    </main>
  );
}
