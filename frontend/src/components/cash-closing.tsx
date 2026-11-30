"use client";

import { SelectField } from "./select-field";
import { FormEvent, useCallback, useEffect, useState } from "react";

import { apiFetch, formatDate, money } from "@/lib/api";
import { EmptyState, Loading, SectionHeading, useActionFeedback } from "./ui";

type Agent = { id: number; name: string; role_display: string; period_start: string };
type Breakdown = { tickets_fcfa: number; reports_fcfa: number; parcels_fcfa: number; other_fcfa: number; total_fcfa: number };
type Handover = { id: number; agent: number; agent_name: string; period_start: string; period_end: string; expected_fcfa: number; declared_fcfa: number; difference_fcfa: number; received_by_name: string; corrects: number | null; note: string; created_at: string; breakdown: Breakdown };

// Clôture de caisse : l'agent déclare, l'admin saisit ; le montant attendu vient du serveur, après la déclaration.
// Jamais de modification : une erreur se rattrape par une correction motivée.
export function CashClosing() {
  const feedback = useActionFeedback();
  const [agents, setAgents] = useState<Agent[]>([]);
  const [rows, setRows] = useState<Handover[] | null>(null);
  const [agent, setAgent] = useState("");
  const [declared, setDeclared] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [people, list] = await Promise.all([
        apiFetch<Agent[]>("/cash-handovers/agents/"),
        apiFetch<Handover[]>(`/cash-handovers/${agent ? `?agent=${agent}` : ""}`),
      ]);
      setAgents(people); setRows(list);
    } catch (reason) { setRows([]); feedback.failure(reason, "Les clôtures n’ont pas pu être chargées."); }
  }, [agent, feedback]);
  useEffect(() => { void load(); }, [load]);

  const amountOf = (text: string) => text.replace(/[\s\u202f\u00a0]/g, "");

  async function close(event: FormEvent) {
    event.preventDefault();
    const amount = amountOf(declared);
    const person = agents.find((row) => String(row.id) === agent);
    if (!person) { feedback.failure(null, "Choisissez l’agent."); return; }
    if (!/^\d+$/.test(amount)) { feedback.failure(null, "Saisissez le montant remis, en francs CFA entiers (0 possible)."); return; }
    if (!window.confirm(`Clôturer la caisse de ${person.name} : ${money(amount)} remis ? Une clôture ne se modifie pas.`)) return;
    setBusy(true);
    try {
      const row = await apiFetch<Handover>("/cash-handovers/", { method: "POST", body: JSON.stringify({ agent: person.id, declared_fcfa: Number(amount), note: note.trim() }) });
      feedback.success(`Clôture enregistrée : attendu ${money(row.expected_fcfa)}, remis ${money(row.declared_fcfa)}, écart ${money(row.difference_fcfa)}.`);
      setDeclared(""); setNote("");
      await load();
    } catch (reason) { feedback.failure(reason, "La clôture n’a pas été enregistrée."); }
    finally { setBusy(false); }
  }

  async function correct(row: Handover) {
    const amount = window.prompt(`Montant remis corrigé pour ${row.agent_name} (FCFA) :`);
    if (amount === null) return;
    if (!/^\d+$/.test(amountOf(amount))) { feedback.failure(null, "Montant invalide : correction non enregistrée."); return; }
    const reason = window.prompt("Motif de la correction :")?.trim();
    if (!reason) { feedback.failure(null, "Indiquez le motif : correction non enregistrée."); return; }
    setBusy(true);
    try {
      await apiFetch(`/cash-handovers/${row.id}/correct/`, { method: "POST", body: JSON.stringify({ declared_fcfa: Number(amountOf(amount)), note: reason }) });
      feedback.success("Correction enregistrée ; la ligne d’origine est gardée.");
      await load();
    } catch (error) { feedback.failure(error, "La correction n’a pas été enregistrée."); }
    finally { setBusy(false); }
  }

  const chosen = agents.find((row) => String(row.id) === agent);
  return (
    <div className="space-y-5">
      <section className="card min-w-0">
        <SectionHeading eyebrow="Espèces : billets, reports et colis" title="Clôturer une caisse" />
        <form onSubmit={close} className="grid gap-3 sm:grid-cols-2">
          <label className="block"><span className="field-label">Agent</span>
            <SelectField className="field" value={agent} onChange={(e) => setAgent(e.target.value)}>
              <option value="">Tous (historique)</option>
              {agents.map((row) => <option key={row.id} value={row.id}>{row.name} · {row.role_display}</option>)}
            </SelectField>
          </label>
          <label className="block"><span className="field-label">Montant remis (FCFA)</span>
            <input className="field" inputMode="numeric" value={declared} onChange={(e) => setDeclared(e.target.value)} />
          </label>
          <label className="block sm:col-span-2"><span className="field-label">Note (facultative)</span>
            <input className="field" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          {chosen && <p className="text-sm text-slate-500 sm:col-span-2">Période : depuis le {formatDate(chosen.period_start)}. Le montant attendu s’affiche après l’enregistrement.</p>}
          <button className="primary-button sm:col-span-2" disabled={busy}>{busy ? "Enregistrement…" : "Enregistrer la clôture"}</button>
        </form>
      </section>
      <section className="card min-w-0">
        <SectionHeading eyebrow="Jamais modifiées ; corrections ajoutées" title="Clôtures" />
        {rows === null ? <Loading /> : rows.length === 0 ? <EmptyState title="Aucune clôture" text="Les clôtures enregistrées apparaîtront ici." /> : (
          <ul className="space-y-3">
            {rows.map((row) => (
              <li key={row.id} className="rounded-lg border border-slate-200 p-3 text-sm">
                <p className="font-semibold">{row.agent_name}{row.corrects ? " · Correction" : ""}</p>
                <p className="text-slate-500">Du {formatDate(row.period_start)} au {formatDate(row.period_end)}</p>
                <p>Attendu : <b>{money(row.expected_fcfa)}</b> · Remis : <b>{money(row.declared_fcfa)}</b> · Écart : <b>{money(row.difference_fcfa)}</b></p>
                <p className="text-slate-500">Billets {money(row.breakdown.tickets_fcfa)} · Reports {money(row.breakdown.reports_fcfa)} · Colis {money(row.breakdown.parcels_fcfa)}{row.breakdown.other_fcfa ? ` · Autres ${money(row.breakdown.other_fcfa)}` : ""}</p>
                {row.breakdown.total_fcfa !== row.expected_fcfa && <p role="alert">Le calcul d’aujourd’hui donne {money(row.breakdown.total_fcfa)} : des encaissements n’étaient pas comptés lors de cette clôture.</p>}
                <p className="text-slate-500">Reçu par {row.received_by_name}{row.note ? ` · ${row.note}` : ""}</p>
                {!row.corrects && <button className="text-button" disabled={busy} onClick={() => void correct(row)}>Corriger</button>}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
