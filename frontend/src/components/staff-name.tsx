"use client";

import { FormEvent, useState } from "react";
import { apiFetch } from "@/lib/api";
import { actionErrorText } from "@/lib/portal-rules";
import type { User } from "@/lib/types";

// Compte connecté, en haut des espaces du personnel : un clic ouvre la modification du prénom et du nom.
export function StaffName({ user }: { user: User }) {
  const [open, setOpen] = useState(false);
  const [names, setNames] = useState({ first_name: user.first_name, last_name: user.last_name });
  const [draft, setDraft] = useState(names);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      const saved = await apiFetch<User>("/auth/me/", { method: "PATCH", body: JSON.stringify(draft) });
      setNames({ first_name: saved.first_name, last_name: saved.last_name });
      setOpen(false);
    } catch (reason) { setError(actionErrorText(reason, "Le nom n’a pas été enregistré.")); }
    finally { setBusy(false); }
  }

  return (
    <div className="staff-user">
      <button type="button" title="Modifier mon nom" aria-expanded={open} onClick={() => { setDraft(names); setError(""); setOpen(!open); }}>
        <b className="underline">{[names.first_name, names.last_name].filter(Boolean).join(" ") || user.username}</b>
      </button>
      {user.role_display}
      {open && (
        <form onSubmit={save} className="card fixed inset-x-4 top-20 z-50 mx-auto max-w-sm text-left shadow-xl">
          <p className="mb-3 text-base font-bold">Modifier mon nom</p>
          <label className="block"><span className="field-label">Prénom</span><input className="field" autoComplete="given-name" value={draft.first_name} onChange={(e) => setDraft({ ...draft, first_name: e.target.value })} /></label>
          <label className="mt-3 block"><span className="field-label">Nom</span><input className="field" autoComplete="family-name" value={draft.last_name} onChange={(e) => setDraft({ ...draft, last_name: e.target.value })} /></label>
          {error && <p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}
          <div className="mt-4 flex gap-2">
            <button className="primary-button" disabled={busy}>{busy ? "Enregistrement…" : "Enregistrer"}</button>
            <button type="button" className="secondary-button" onClick={() => setOpen(false)}>Annuler</button>
          </div>
        </form>
      )}
    </div>
  );
}
