"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";

// Accueil du personnel : de gros boutons, une page par action, « Retour » vers l'accueil.
// La page ouverte est dans l'adresse (?page=…) : le bouton retour du téléphone revient à l'accueil.
export function useStaffPage<Page extends string>(pages: readonly Page[]): [Page | "", (next: Page | "") => void] {
  const [page, setPage] = useState<Page | "">("");
  const read = useCallback(() => {
    const value = new URLSearchParams(window.location.search).get("page") ?? "";
    return (pages as readonly string[]).includes(value) ? (value as Page) : "";
  }, [pages]);
  useEffect(() => {
    setPage(read());
    const onBack = () => setPage(read());
    window.addEventListener("popstate", onBack);
    return () => window.removeEventListener("popstate", onBack);
  }, [read]);
  const go = useCallback((next: Page | "") => {
    const url = new URL(window.location.href);
    if (next) url.searchParams.set("page", next); else url.searchParams.delete("page");
    window.history.pushState(null, "", url);
    setPage(next);
    window.scrollTo({ top: 0 });
  }, []);
  return [page, go];
}

export type StaffAction = { key: string; title: string; text: string; icon: ReactNode; onOpen: () => void; main?: boolean; href?: string };

// Actions principales en grandes tuiles ; les autres en boutons plus discrets dessous.
export function StaffActions({ actions }: { actions: StaffAction[] }) {
  const main = actions.filter((action) => action.main);
  const other = actions.filter((action) => !action.main);
  const tile = (action: StaffAction, className: string) => {
    const body = (
      <>
        <span className="staff-action-icon">{action.icon}</span>
        <span className="min-w-0">
          <span className="staff-action-title">{action.title}</span>
          <span className="staff-action-text">{action.text}</span>
        </span>
      </>
    );
    return action.href
      ? <a key={action.key} className={className} href={action.href}>{body}</a>
      : <button key={action.key} type="button" className={className} onClick={action.onOpen}>{body}</button>;
  };
  return (
    <div className="staff-home">
      <div className="staff-actions">{main.map((action) => tile(action, "staff-action main"))}</div>
      {other.length > 0 && (
        <>
          <p className="staff-home-more">Autres actions</p>
          <div className="staff-actions small">{other.map((action) => tile(action, "staff-action"))}</div>
        </>
      )}
    </div>
  );
}

export function StaffBack({ onBack, label = "Accueil" }: { onBack: () => void; label?: string }) {
  return <button type="button" className="secondary-button staff-back" onClick={onBack}>← {label}</button>;
}
