// Adresses masquées des espaces du personnel (décision d'Eddy, 05/12/2026).
// Avec un code secret réglé sur le serveur (AXIS_STAFF_PATH), /admin, /guichet et /controleur répondent
// « page introuvable » ; les espaces s'ouvrent à /<code>/admin, /<code>/guichet, /<code>/controleur.
// Le code n'est jamais écrit dans le dépôt ni dans le code envoyé aux navigateurs : il est lu dans l'adresse.
// Sans code réglé, rien ne change. La sécurité reste celle du serveur (compte, rôle) : ceci cache seulement.

export const STAFF_ROOTS = ["admin", "guichet", "controleur"] as const;
const SECRET_PATTERN = /^[A-Za-z0-9_-]{16,64}$/;
const PREFIX_PATTERN = /^(\/[A-Za-z0-9_-]{16,64})\/(?:admin|guichet|controleur)(?:\/|$)/;

// Code secret accepté : 16 à 64 lettres, chiffres, « - » ou « _ ». Une valeur trop courte ou mal formée est ignorée.
export function validStaffSecret(value?: string | null): string {
  const secret = (value ?? "").trim();
  return SECRET_PATTERN.test(secret) ? secret : "";
}

function inStaffRoot(pathname: string, prefix = ""): boolean {
  return STAFF_ROOTS.some((root) => pathname === `${prefix}/${root}` || pathname.startsWith(`${prefix}/${root}/`));
}

export type StaffProxyDecision = { kind: "pass" } | { kind: "rewrite"; to: string } | { kind: "hide" };

// Décision du serveur du site pour une adresse demandée.
export function staffProxyDecision(pathname: string, secret?: string | null): StaffProxyDecision {
  const code = validStaffSecret(secret);
  if (!code) return { kind: "pass" };
  if (inStaffRoot(pathname, `/${code}`)) return { kind: "rewrite", to: pathname.slice(code.length + 1) };
  if (inStaffRoot(pathname)) return { kind: "hide" };
  return { kind: "pass" };
}

// Préfixe secret de l'adresse en cours (« » sans masque), pour construire les liens internes du personnel.
export function staffPrefixOf(pathname: string): string {
  return PREFIX_PATTERN.exec(pathname)?.[1] ?? "";
}

// Lien vers une page du personnel (« /guichet/colis/5 ») avec le préfixe de l'adresse en cours.
export function staffHref(path: string, pathname: string): string {
  return `${staffPrefixOf(pathname)}${path}`;
}

// Préfixe gardé dans le navigateur de l'agent, pour revenir à son espace après un paiement Mobile Money.
export const STAFF_PREFIX_KEY = "axis_staff_prefix";

export function rememberStaffPrefix(pathname: string): void {
  try {
    const prefix = staffPrefixOf(pathname);
    if (prefix) window.localStorage.setItem(STAFF_PREFIX_KEY, prefix); else window.localStorage.removeItem(STAFF_PREFIX_KEY);
  } catch { /* stockage indisponible : retour par l'adresse simple */ }
}

export function storedStaffPrefix(): string {
  try {
    const value = window.localStorage.getItem(STAFF_PREFIX_KEY) ?? "";
    return PREFIX_PATTERN.test(`${value}/admin`) ? value : "";
  } catch { return ""; }
}
