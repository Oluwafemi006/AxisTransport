"use client";

import { FormEvent, useState } from "react";
import { apiFetch } from "@/lib/api";
import { actionErrorText } from "@/lib/portal-rules";
import type { User } from "@/lib/types";

// Compte connecté, en haut des espaces du personnel : un clic ouvre la modification du prénom, du nom et de la photo.
export function StaffName({ user }: { user: User }) {
  const [open, setOpen] = useState(false);
  const [names, setNames] = useState({ first_name: user.first_name, last_name: user.last_name });
  const [draft, setDraft] = useState(names);
  const [photo, setPhoto] = useState(user.photo_url ?? "");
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

  async function changePhoto(file: File | null) {
    setBusy(true); setError("");
    try {
      const body = new FormData();
      if (file) body.append("photo", file);
      const saved = await apiFetch<User>("/auth/me/photo/", file ? { method: "POST", body } : { method: "DELETE" });
      setPhoto(saved.photo_url ?? "");
    } catch (reason) { setError(actionErrorText(reason, "La photo n’a pas été enregistrée.")); }
    finally { setBusy(false); }
  }

  return (
    <div className="staff-user">
      <button type="button" title="Modifier mon profil" aria-expanded={open} onClick={() => { setDraft(names); setError(""); setOpen(!open); }}>
        {photo && <img src={photo} alt="" className="staff-photo" />}
        <b className="underline">{[names.first_name, names.last_name].filter(Boolean).join(" ") || user.username}</b>
      </button>
      {user.role_display}
      {open && (
        <form onSubmit={save} className="card fixed inset-x-4 top-20 z-50 mx-auto max-w-sm text-left shadow-xl">
          <p className="mb-3 text-base font-bold">Mon profil</p>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            {photo && <img src={photo} alt="Ma photo" className="h-14 w-14 rounded-full object-cover" />}
            <label className="secondary-button cursor-pointer">{photo ? "Changer la photo" : "Ajouter une photo"}
              <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" disabled={busy} onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) void changePhoto(file); }} />
            </label>
            {photo && <button type="button" className="text-button" disabled={busy} onClick={() => void changePhoto(null)}>Retirer</button>}
          </div>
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
