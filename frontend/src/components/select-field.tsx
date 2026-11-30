"use client";

import { Children, Fragment, isValidElement, useEffect, useLayoutEffect, useRef, useState, type ChangeEvent, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";

type Option = { value: string; label: ReactNode; disabled: boolean };
type Props = {
  id?: string; className?: string; value: string | number; onChange: (event: ChangeEvent<HTMLSelectElement>) => void;
  children: ReactNode; required?: boolean; disabled?: boolean; "aria-label"?: string;
};

function readOptions(children: ReactNode): Option[] {
  return Children.toArray(children).flatMap((child): Option[] => {
    if (!isValidElement<{ value?: string | number; disabled?: boolean; children?: ReactNode }>(child)) return [];
    if (child.type === Fragment) return readOptions(child.props.children);
    return [{ value: String(child.props.value ?? ""), label: child.props.children, disabled: Boolean(child.props.disabled) }];
  });
}

// Liste commune au site, écrite comme un <select> : le navigateur ne permet pas d'habiller la sienne.
// Le <select> reste dans la page, invisible, pour la validation des formulaires.
export function SelectField({ id, className, value, onChange, children, required, disabled, "aria-label": label }: Props) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const native = useRef<HTMLSelectElement>(null);
  const options = readOptions(children);

  // Une fois la liste fermée seulement : tant qu'elle est ouverte, le reste de la page ne prend pas le focus.
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open) button.current?.focus();
    wasOpen.current = open;
  }, [open]);
  const current = options.find((item) => item.value === String(value));

  function pick(next: string) {
    setOpen(false);
    const select = native.current;
    if (!select || next === String(value)) return;
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value")?.set?.call(select, next);
    select.dispatchEvent(new Event("change", { bubbles: true }));
  }

  return (
    <span className={`select-field ${(className ?? "").replace(/\bfield\b/, "")}`}>
      <button ref={button} id={id} type="button" className="field date-field" disabled={disabled} aria-haspopup="listbox" aria-expanded={open} aria-label={label && typeof current?.label === "string" ? `${label} : ${current.label}` : label} onClick={() => setOpen(true)}
        onKeyDown={(event) => { if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); setOpen(true); } }}>
        <span className={`select-text${current?.value ? "" : " date-empty"}`}>{current?.label ?? "Choisir"}</span>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
      </button>
      <select ref={native} className="select-native" tabIndex={-1} aria-hidden="true" value={value} onChange={onChange} required={required} disabled={disabled} onFocus={() => button.current?.focus()}>{children}</select>
      {open && createPortal(
        <SelectList anchor={button.current} options={required ? options.filter((item) => item.value !== "") : options} value={String(value)} onPick={pick} onClose={() => setOpen(false)} />,
        document.body,
      )}
    </span>
  );
}

function SelectList({ anchor, options, value, onPick, onClose }: { anchor: HTMLElement | null; options: Option[]; value: string; onPick: (value: string) => void; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const typed = useRef({ text: "", at: 0 });
  const [place, setPlace] = useState<CSSProperties>({});

  // Sous le champ, ou au-dessus s'il manque de la place ; au téléphone, la feuille du bas vient du style.
  useLayoutEffect(() => {
    if (!anchor) return;
    const box = anchor.getBoundingClientRect();
    const below = window.innerHeight - box.bottom - 16;
    const up = below < 240 && box.top > below;
    const width = Math.min(Math.max(box.width, 220), window.innerWidth - 24);
    setPlace({
      left: Math.max(12, Math.min(box.left, window.innerWidth - width - 12)), width,
      maxHeight: Math.min(360, up ? box.top - 16 : below),
      ...(up ? { bottom: window.innerHeight - box.top + 6, top: "auto" } : { top: box.bottom + 6, bottom: "auto" }),
    });
  }, [anchor]);

  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    const target = node?.querySelector<HTMLElement>('[aria-selected="true"]') ?? node?.querySelector<HTMLElement>("button:not(:disabled)");
    target?.focus();
    target?.scrollIntoView({ block: "nearest" });
    // La liste suit un champ fixe : si la fenêtre change, elle se ferme au lieu de flotter ailleurs.
    const width = window.innerWidth;
    const resized = () => { if (window.innerWidth !== width) onClose(); };
    window.addEventListener("resize", resized);
    return () => window.removeEventListener("resize", resized);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function onKey(event: KeyboardEvent) {
    const items = Array.from(dialog.current?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)") ?? []);
    const at = items.indexOf(document.activeElement as HTMLButtonElement);
    const go = (index: number) => { event.preventDefault(); items[Math.max(0, Math.min(index, items.length - 1))]?.focus(); };
    if (event.key === "ArrowDown") go(at + 1);
    else if (event.key === "ArrowUp") go(at - 1);
    else if (event.key === "Home") go(0);
    else if (event.key === "End") go(items.length - 1);
    else if (event.key === "Tab") { event.preventDefault(); onClose(); }
    else if (event.key.length === 1 && event.key !== " ") {
      const now = Date.now();
      typed.current = { text: (now - typed.current.at < 800 ? typed.current.text : "") + event.key.toLowerCase(), at: now };
      const found = items.find((item) => (item.textContent ?? "").toLowerCase().startsWith(typed.current.text));
      if (found) { event.preventDefault(); found.focus(); }
    }
  }

  return (
    <dialog ref={dialog} className="select-list" style={place} onClose={onClose} onKeyDown={onKey} onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div role="listbox">
        {options.map((item) => (
          <button key={item.value} type="button" role="option" aria-selected={item.value === value} disabled={item.disabled} className={item.value === value ? "on" : undefined} onClick={() => onPick(item.value)}>
            <span>{item.label}</span>
            {item.value === value && <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m5 13 4 4L19 7" /></svg>}
          </button>
        ))}
      </div>
    </dialog>
  );
}
