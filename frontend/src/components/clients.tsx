"use client";

import { ParcelShare } from "./parcel-share";
import { useEffect, useState } from "react";
import { EmptyState, Loading, Notice, SectionHeading, StatusBadge, ticketTone } from "./ui";
import { apiFetch, formatDate, money } from "@/lib/api";
import { setClientPrefill, whatsappThanksLink } from "@/lib/client-prefill";

type ClientRow = { phone: string; name: string; tickets: number; parcels: number; last_visit: string };
type ClientFile = {
  phone: string;
  name: string;
  tickets: Array<{ id: number; reference: string; passenger_name: string; route: string; departure_at: string | null; seat: string; amount: number; status: string; status_display: string }>;
  parcels: Array<{ id: number; tracking_number: string; recipient_name: string; route: string; status_display: string; created_at: string }>;
};

/** Numéro lisible par paires : « 0197022606 » → « 01 97 02 26 06 ». */
function spaced(phone: string) {
  return phone.replace(/(\d{2})(?=\d)/g, "$1 ");
}

// Clients passés par l'agence (tous les agents) : recherche par nom ou numéro, fiche, vente préremplie, WhatsApp.
// `compact` : simple barre de recherche sur les accueils et au guichet ; la liste n'apparaît qu'en tapant.
export function ClientsPanel({ onSell, onParcel, compact = false }: { onSell: () => void; onParcel?: () => void; compact?: boolean }) {
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<ClientRow[] | null>(null);
  const [count, setCount] = useState(0);
  const [failed, setFailed] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);

  const idle = compact && query.trim().length < 2;
  useEffect(() => {
    if (idle) { setRows(null); setFailed(false); return; }
    const timer = window.setTimeout(async () => {
      try {
        const data = await apiFetch<{ count: number; results: ClientRow[] }>(`/staff/clients/?q=${encodeURIComponent(query.trim())}`);
        setRows(data.results); setCount(data.count); setFailed(false);
      } catch {
        setFailed(true);
      }
    }, 300);
    return () => window.clearTimeout(timer);
  }, [query, idle]);

  if (selected) return <ClientFileCard phone={selected} className={compact ? "mb-5" : ""} onBack={() => setSelected(null)} onSell={() => { setSelected(null); setQuery(""); onSell(); }} onParcel={onParcel} />;

  return (
    <section className={compact ? "card mb-5" : "card"}>
      <SectionHeading eyebrow="Clients" title="Rechercher un client" />
      <input
        className="field w-full"
        type="search"
        inputMode="search"
        aria-label="Rechercher un client par nom ou numéro"
        placeholder="Nom ou numéro de téléphone"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        autoFocus={!compact}
      />
      {idle ? null : failed ? <Notice notice={{ text: "La liste des clients n’a pas pu être chargée. Réessayez.", tone: "error" }} className="mt-3" />
        : rows === null ? <Loading />
        : rows.length === 0 ? <EmptyState title="Aucun client" text={query ? "Aucun client ne correspond à cette recherche." : "Aucun client enregistré pour l’instant."} />
        : (
          <>
            <p className="mt-3 text-xs text-slate-500">{count > rows.length ? `${rows.length} premiers sur ${count} : précisez la recherche.` : `${count} client(s).`}</p>
            <ul className="mt-2 divide-y divide-slate-100">
              {rows.map((row) => (
                <li key={row.phone}>
                  <button type="button" className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 py-3 text-left hover:bg-slate-50" onClick={() => setSelected(row.phone)}>
                    <span className="min-w-0 flex-1 font-bold break-words">{row.name || "Nom inconnu"}</span>
                    <span className="font-mono text-sm">{spaced(row.phone)}</span>
                    <span className="w-full text-xs text-slate-500">
                      {row.tickets} billet(s) · {row.parcels} colis · dernier passage {formatDate(row.last_visit)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
    </section>
  );
}

function ClientFileCard({ phone, className = "", onBack, onSell, onParcel }: { phone: string; className?: string; onBack: () => void; onSell: () => void; onParcel?: () => void }) {
  const [data, setData] = useState<ClientFile | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    apiFetch<ClientFile>(`/staff/clients/${phone}/`).then(setData, () => setFailed(true));
  }, [phone]);

  const prefill = () => setClientPrefill({ name: data?.name ?? "", phone });
  return (
    <section className={`card ${className}`}>
      <button type="button" className="text-button mb-3" onClick={onBack}>← Retour à la liste</button>
      {failed ? <Notice notice={{ text: "La fiche du client n’a pas pu être chargée.", tone: "error" }} /> : data === null ? <Loading /> : (
        <>
          <SectionHeading eyebrow="Fiche client" title={data.name || "Nom inconnu"} />
          <p className="font-mono text-lg font-bold">{spaced(data.phone)}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button type="button" className="primary-button" onClick={() => { prefill(); onSell(); }}>Vendre un billet</button>
            {onParcel && <button type="button" className="secondary-button" onClick={() => { prefill(); onParcel(); }}>Enregistrer un colis</button>}
            <a className="secondary-button" href={whatsappThanksLink(data.phone, data.name)} target="_blank" rel="noopener noreferrer">WhatsApp : remercier</a>
          </div>

          <h3 className="mt-6 mb-2 font-bold">Billets ({data.tickets.length})</h3>
          {data.tickets.length === 0 ? <p className="text-sm text-slate-500">Aucun billet.</p> : (
            <div className="table-scroll">
              <table className="staff-table min-w-[560px]">
                <thead><tr><th>Départ</th><th>Trajet</th><th>Siège</th><th>Montant</th><th>Statut</th><th>Référence</th></tr></thead>
                <tbody>
                  {data.tickets.map((t) => (
                    <tr key={t.id}>
                      <td>{t.departure_at ? formatDate(t.departure_at) : "—"}</td>
                      <td>{t.route}</td>
                      <td>{t.seat || "—"}</td>
                      <td>{money(t.amount)}</td>
                      <td><StatusBadge tone={ticketTone(t.status)}>{t.status_display}</StatusBadge></td>
                      <td className="font-mono text-xs">{t.reference}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <h3 className="mt-6 mb-2 font-bold">Colis envoyés ({data.parcels.length})</h3>
          {data.parcels.length === 0 ? <p className="text-sm text-slate-500">Aucun colis.</p> : (
            <div className="table-scroll">
              <table className="staff-table min-w-[480px]">
                <thead><tr><th>Date</th><th>Trajet</th><th>Destinataire</th><th>Statut</th><th>N° de suivi</th></tr></thead>
                <tbody>
                  {data.parcels.map((p) => (
                    <tr key={p.id}>
                      <td>{formatDate(p.created_at)}</td>
                      <td>{p.route}</td>
                      <td>{p.recipient_name}</td>
                      <td>{p.status_display}</td>
                      <td className="font-mono text-xs">{p.tracking_number}<div className="mt-1"><ParcelShare parcel={{ tracking_number: p.tracking_number, sender_name: data.name, sender_phone: `+229${data.phone}` }} /></div></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}
