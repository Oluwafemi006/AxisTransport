// Calendrier du site : jours AAAA-MM-JJ, calculés en UTC pour ne jamais glisser d'un jour selon l'appareil.
export const WEEK_DAYS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."];

const key = (at: Date) => at.toISOString().slice(0, 10);

export function addDays(day: string, delta: number): string {
  const at = new Date(`${day}T12:00:00Z`);
  at.setUTCDate(at.getUTCDate() + delta);
  return key(at);
}

// Même jour un autre mois, ramené au dernier jour si le mois est plus court (31 janvier → 28 février).
export function addMonths(day: string, delta: number): string {
  const [year, month, date] = day.split("-").map(Number);
  const last = new Date(Date.UTC(year, month + delta, 0)).getUTCDate();
  return key(new Date(Date.UTC(year, month - 1 + delta, Math.min(date, last), 12)));
}

// Jours du mois, précédés de cases vides pour que la première colonne soit le lundi.
export function monthCells(day: string): Array<string | null> {
  const [year, month] = day.split("-").map(Number);
  const blanks = (new Date(Date.UTC(year, month - 1, 1)).getUTCDay() + 6) % 7;
  const count = new Date(Date.UTC(year, month, 0)).getUTCDate();
  return [
    ...Array<null>(blanks).fill(null),
    ...Array.from({ length: count }, (_, i) => `${day.slice(0, 7)}-${String(i + 1).padStart(2, "0")}`),
  ];
}

export function dayAllowed(day: string, min = "", max = ""): boolean {
  return (!min || day >= min) && (!max || day <= max);
}

export function clampDay(day: string, min = "", max = ""): string {
  if (min && day < min) return min;
  return max && day > max ? max : day;
}
