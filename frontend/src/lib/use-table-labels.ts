import { useEffect, type RefObject } from "react";

/**
 * Sur téléphone, chaque ligne d'un tableau du personnel devient une fiche (globals.css, `.staff-table`).
 * Le titre de la colonne est recopié sur chaque case (`data-label`) : un seul endroit pour tous les tableaux.
 */
export function useTableLabels(root: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const node = root.current;
    if (!node) return;
    const label = () => node.querySelectorAll<HTMLTableElement>("table.staff-table").forEach((table) => {
      const titles = Array.from(table.querySelectorAll("thead th"), (cell) => cell.textContent?.trim() ?? "");
      table.querySelectorAll<HTMLTableRowElement>("tbody tr").forEach((row) => {
        let column = 0;
        for (const cell of Array.from(row.cells)) {
          const title = cell.colSpan > 1 ? "" : titles[column] ?? "";
          if (cell.dataset.label !== title) cell.dataset.label = title;
          // Case sans information : masquée sur téléphone, pour des fiches courtes.
          cell.toggleAttribute("data-blank", cell.childElementCount === 0 && cell.textContent?.trim() === "—");
          column += cell.colSpan;
        }
      });
    });
    label();
    // Lignes ajoutées ou remplacées ; les attributs ne sont pas observés, donc aucune boucle.
    const observer = new MutationObserver(label);
    observer.observe(node, { childList: true, characterData: true, subtree: true });
    return () => observer.disconnect();
  }, [root]);
}
