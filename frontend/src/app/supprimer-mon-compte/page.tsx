"use client";

import { FormEvent, useState } from "react";
import { PasswordInput } from "@/components/password-input";
import { clearTokens, deleteMyAccount, login } from "@/lib/api";
import { actionErrorText } from "@/lib/portal-rules";

// Suppression du compte sans l'application, depuis le lien donné au magasin d'applications (/suppression-compte).
// Même chemin que « Profil → Supprimer mon compte » : le serveur vérifie le mot de passe et décide (refus éventuels).
export default function DeleteMyAccountPage() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [understood, setUnderstood] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!username.trim() || !password) { setError("Saisissez votre téléphone (ou identifiant) et votre mot de passe."); return; }
    if (!understood) { setError("Cochez la case pour confirmer que la suppression est définitive."); return; }
    setBusy(true); setError("");
    try {
      await login(username.trim(), password);
      await deleteMyAccount(password);
      setDone(true);
    } catch (reason) {
      setError(actionErrorText(reason, "La suppression n’a pas abouti. Vérifiez votre téléphone et votre mot de passe."));
    } finally {
      // Aucune session ne reste ouverte sur cet appareil, que la suppression ait abouti ou non.
      clearTokens();
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto w-full max-w-xl px-4 py-8">
      <p><a className="underline" href="/suppression-compte">← Suppression de compte</a></p>
      <h1 className="mt-3 text-2xl font-extrabold text-[var(--navy)]">Supprimer mon compte Axis Transport</h1>
      {done ? (
        <p role="status" className="card mt-5 font-semibold">Votre compte est supprimé. La connexion avec ce téléphone et ce mot de passe n’est plus possible.</p>
      ) : (
        <form onSubmit={submit} className="card mt-5 grid gap-3">
          <p className="text-sm">
            Votre nom, votre téléphone, votre e-mail et votre identifiant sont effacés, et la connexion devient impossible.
            Les billets, paiements, colis et locations restent pour la comptabilité de l’agence, sans votre nom ni vos coordonnées.
          </p>
          <p className="text-sm">
            La suppression est refusée tant que vous avez un billet payé pour un voyage pas encore parti, un colis pas encore retiré,
            une location en cours ou un paiement Mobile Money en attente.
          </p>
          <label className="block"><span className="field-label">Téléphone ou identifiant</span>
            <input className="field" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="01 97 00 00 00" />
          </label>
          <label className="block"><span className="field-label">Mot de passe</span>
            <PasswordInput className="field" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1" checked={understood} onChange={(e) => setUnderstood(e.target.checked)} />
            <span>Je comprends que la suppression est définitive.</span>
          </label>
          {error && <p role="alert" className="text-sm font-semibold text-red-700">{error}</p>}
          <button className="primary-button" disabled={busy}>{busy ? "Suppression…" : "Supprimer définitivement mon compte"}</button>
          <p className="text-xs text-slate-500">Mot de passe oublié : utilisez « Mot de passe oublié » sur la page de connexion, puis revenez ici.</p>
        </form>
      )}
    </main>
  );
}
