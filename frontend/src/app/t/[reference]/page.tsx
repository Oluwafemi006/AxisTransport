"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { QRCodeCanvas, QRCodeSVG } from "qrcode.react";
import { CloseIcon } from "@/components/icons";
import { API_URL } from "@/lib/api";
import { ticketFooter, ticketRows } from "@/lib/ticket-print";
import { jpegToPdf } from "@/lib/ticket-pdf";
import type { TicketPrintInfo } from "@/lib/types";

interface PublicTicketData {
  reference: string;
  status: string;
  status_display: string;
  passenger_name: string;
  seat_label: string;
  origin: string;
  destination: string;
  departure_at: string | null;
  boarding_at: string | null;
  arrival_at: string | null;
  print_info?: TicketPrintInfo;
  amount: number;
  currency: string;
  formatted_amount: string;
  qr_token: string;
  company_name: string;
  boarding_point_name?: string;
  boarding_map_url?: string;
  created_at: string;
}

export default function PublicTicketPage() {
  const params = useParams();
  const reference = params?.reference as string;

  const [ticket, setTicket] = useState<PublicTicketData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // Fichier préparé (PDF ou image) : lien de secours si le navigateur bloque le téléchargement.
  const [savedUrl, setSavedUrl] = useState<{ href: string; name: string } | null>(null);
  const [fileBusy, setFileBusy] = useState(false);
  const [canShare, setCanShare] = useState(false);
  useEffect(() => { setCanShare(typeof navigator !== "undefined" && typeof navigator.share === "function"); }, []);

  useEffect(() => {
    if (!reference) return;

    const endpoint = `${API_URL}/client/tickets/public/${encodeURIComponent(reference)}/`;

    fetch(endpoint)
      .then((res) => {
        if (!res.ok) {
          if (res.status === 404) {
            throw new Error("Billet introuvable ou invalide.");
          }
          throw new Error("Impossible de charger les informations du billet.");
        }
        return res.json();
      })
      .then((data) => {
        setTicket(data);
        setLoading(false);
      })
      .catch((err) => {
        setError(err.message || "Erreur lors du chargement du billet.");
        setLoading(false);
      });
  }, [reference]);

  const formatDate = (isoString: string | null) => {
    if (!isoString) return "Non précisée";
    try {
      const date = new Date(isoString);
      return new Intl.DateTimeFormat("fr-FR", {
        weekday: "long",
        day: "numeric",
        month: "long",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        // Heure du Bénin sur le billet, quel que soit le réglage du téléphone.
        timeZone: "Africa/Porto-Novo",
      }).format(date);
    } catch {
      return isoString;
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
        <div className="text-center">
          <div className="w-12 h-12 border-4 border-indigo-600 border-t-transparent rounded-full animate-spin mx-auto mb-4"></div>
          <p className="text-slate-600 font-medium">Chargement du billet...</p>
        </div>
      </div>
    );
  }

  if (error || !ticket) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
        <div className="bg-white rounded-2xl shadow-xl max-w-md w-full p-6 text-center border border-slate-100">
          <div className="w-16 h-16 bg-red-100 text-red-600 rounded-full flex items-center justify-center mx-auto mb-4">
            <CloseIcon size={30} strokeWidth={2.4} />
          </div>
          <h1 className="text-xl font-bold text-slate-800 mb-2">Billet non disponible</h1>
          <p className="text-slate-600 mb-6">{error || "Le billet demandé n'existe pas."}</p>
          <div className="text-xs text-slate-400 border-t pt-4">AXIS Transport - Service Client</div>
        </div>
      </div>
    );
  }

  const paid = ticket.print_info?.paid ?? false;
  const rows = ticketRows(ticket, formatDate);
  const footer = ticketFooter(ticket.print_info);

  // Compose le billet en image avec exactement les mêmes lignes que la page ; une valeur longue passe à la ligne.
  const ticketCanvas = async (): Promise<HTMLCanvasElement | null> => {
    // Logo du site ; s'il ne se charge pas, le nom est écrit en texte.
    const logo = await new Promise<HTMLImageElement | null>((resolve) => {
      const image = new Image();
      image.onload = () => resolve(image);
      image.onerror = () => resolve(null);
      image.src = "/images/axis-logo.png";
    });
    const qr = document.getElementById("ticket-qr-canvas") as HTMLCanvasElement | null;
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    const wrap = (text: string, width: number, font: string) => {
      ctx.font = font;
      const lines: string[] = [];
      let line = "";
      for (const word of String(text).split(/\s+/)) {
        const next = line ? `${line} ${word}` : word;
        if (line && ctx.measureText(next).width > width) { lines.push(line); line = word; } else line = next;
      }
      return lines.concat(line ? [line] : []);
    };
    const valueLines = rows.map(([, value]) => wrap(value, 420, "22px sans-serif"));
    const footerLines = footer.flatMap((line) => wrap(line, 700, "16px sans-serif"));
    canvas.width = 800;
    canvas.height = 720 + valueLines.reduce((total, lines) => total + Math.max(1, lines.length) * 32 + 14, 0) + footerLines.length * 26;
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#0f172a";
    if (logo) {
      ctx.drawImage(logo, 50, 28, Math.round((logo.width * 84) / logo.height), 84);
    } else {
      ctx.font = "bold 44px sans-serif";
      ctx.fillText(ticket.company_name || "AXIS Transport", 50, 80);
    }
    ctx.font = "24px sans-serif";
    ctx.fillText(`Billet de transport · ${ticket.reference}`, 50, 144);
    if (qr) ctx.drawImage(qr, 200, 160, 400, 400);
    let y = 628;
    rows.forEach(([label], index) => {
      ctx.font = "bold 22px sans-serif";
      ctx.fillText(label, 50, y);
      ctx.font = "22px sans-serif";
      for (const line of valueLines[index]) { ctx.fillText(line, 335, y); y += 32; }
      y += 14;
    });
    ctx.font = "20px sans-serif";
    ctx.fillText("Présentez ce QR code à l'embarquement.", 50, y + 10);
    y += 50;
    ctx.font = "16px sans-serif";
    footerLines.forEach((line) => { ctx.fillText(line, 50, y); y += 26; });
    return canvas;
  };

  const blobOf = (canvas: HTMLCanvasElement, type: string) => new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, type, 0.92));

  // Téléchargement : un lien vers le fichier, cliqué aussitôt ; il reste affiché si le navigateur l'a bloqué
  // (navigateur intégré de WhatsApp, par exemple).
  const deliver = (blob: Blob, name: string) => {
    if (savedUrl) URL.revokeObjectURL(savedUrl.href);
    const href = URL.createObjectURL(blob);
    setSavedUrl({ href, name });
    const link = document.createElement("a");
    link.href = href;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  const pdfOf = async () => {
    const canvas = await ticketCanvas();
    const jpeg = canvas && (await blobOf(canvas, "image/jpeg"));
    if (!canvas || !jpeg) return null;
    const bytes = jpegToPdf(new Uint8Array(await jpeg.arrayBuffer()), canvas.width, canvas.height);
    return new Blob([bytes as BlobPart], { type: "application/pdf" });
  };

  const downloadPdf = async () => {
    setFileBusy(true);
    try { const pdf = await pdfOf(); if (pdf) deliver(pdf, `billet-axis-${ticket.reference}.pdf`); }
    finally { setFileBusy(false); }
  };

  const downloadImage = async () => {
    setFileBusy(true);
    try {
      const canvas = await ticketCanvas();
      const png = canvas && (await blobOf(canvas, "image/png"));
      if (png) deliver(png, `billet-axis-${ticket.reference}.png`);
    } finally { setFileBusy(false); }
  };

  // Partage : le PDF lui-même si le téléphone le permet (WhatsApp, Enregistrer…), sinon le lien du billet.
  const shareTicket = async () => {
    setFileBusy(true);
    try {
      const pdf = await pdfOf();
      const file = pdf ? new File([pdf], `billet-axis-${ticket.reference}.pdf`, { type: "application/pdf" }) : null;
      if (file && navigator.canShare?.({ files: [file] })) await navigator.share({ files: [file], title: `Billet AXIS Transport ${ticket.reference}` });
      else if (navigator.share) await navigator.share({ title: `Billet AXIS Transport ${ticket.reference}`, url: window.location.href });
    } catch { /* partage annulé */ }
    finally { setFileBusy(false); }
  };

  return (
    <div className="min-h-screen bg-slate-100 py-8 px-4 font-sans antialiased text-slate-900">
      <div className="max-w-lg mx-auto bg-white rounded-3xl shadow-2xl overflow-hidden border border-slate-200">
        
        {/* Header Branding */}
        <div className="bg-white border-b border-slate-200 p-6 text-center relative">
          <div className="inline-block bg-axis-100 text-axis-900 px-3 py-1 rounded-full text-xs font-semibold tracking-wider uppercase mb-3">
            Billet de transport
          </div>
          <h1>
            <img src="/images/axis-logo.png" alt={ticket.company_name || "AXIS Transport"} width={570} height={176} className="mx-auto h-16 w-auto" />
          </h1>
          <p className="text-slate-500 text-xs mt-2">Votre réseau de transport fiable</p>
        </div>

        {/* Status Badge */}
        <div className="px-6 pt-6 flex items-center justify-between">
          <span className="text-xs text-slate-400 font-medium">RÉFÉRENCE</span>
          {paid && (
            <span className="px-3 py-1 rounded-full text-xs font-bold tracking-wide bg-emerald-100 text-emerald-800 border border-emerald-200">
              Payé
            </span>
          )}
        </div>
        <div className="px-6 text-xl font-mono font-bold text-slate-900 mt-1">
          {ticket.reference}
        </div>

        {/* QR Code Section */}
        <div className="p-6 text-center border-b border-slate-100">
          {ticket.qr_token ? (
            <div className="inline-block p-4 bg-white rounded-2xl shadow-md border border-slate-200">
              <QRCodeSVG value={ticket.qr_token} size={180} level="H" includeMargin={true} />
            </div>
          ) : (
            <div className="p-8 bg-slate-50 rounded-2xl text-slate-400 text-sm">
              QR Code disponible après validation
            </div>
          )}
          <p className="text-xs text-slate-500 mt-3 font-medium">
            Présentez ce QR Code au contrôleur lors de l'embarquement.
          </p>
          {ticket.qr_token && (
            <>
              <div className="hidden">
                <QRCodeCanvas id="ticket-qr-canvas" value={ticket.qr_token} size={400} level="H" includeMargin={true} />
              </div>
              <div className="mt-4 grid gap-2">
                <button type="button" onClick={() => void downloadPdf()} disabled={fileBusy} className="w-full rounded-xl bg-slate-900 px-4 py-3 text-sm font-bold text-white">
                  {fileBusy ? "Préparation…" : "Télécharger le billet (PDF)"}
                </button>
                <div className="grid grid-cols-2 gap-2">
                  <button type="button" onClick={() => void downloadImage()} disabled={fileBusy} className="rounded-xl border border-slate-300 px-3 py-3 text-sm font-bold text-slate-900">Image</button>
                  {canShare && <button type="button" onClick={() => void shareTicket()} disabled={fileBusy} className="rounded-xl border border-slate-300 px-3 py-3 text-sm font-bold text-slate-900">Partager</button>}
                </div>
                {savedUrl && (
                  <p className="text-xs text-slate-500">
                    Le téléchargement ne démarre pas ? <a className="font-bold text-slate-900 underline" href={savedUrl.href} download={savedUrl.name} target="_blank" rel="noopener">Ouvrir le fichier</a>, ou ouvrez ce lien dans Chrome (menu ⋮ → « Ouvrir dans Chrome »).
                  </p>
                )}
              </div>
            </>
          )}
          {/* Lien saisi par l'agence dans /admin (vérifié par le serveur) ; aucun lien dans le code. */}
          {ticket.boarding_map_url && (
            <a
              href={ticket.boarding_map_url}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-3 block w-full rounded-xl border border-slate-300 px-4 py-3 text-center text-sm font-bold text-slate-900"
            >
              Itinéraire{ticket.boarding_point_name ? ` vers ${ticket.boarding_point_name}` : ""}
            </a>
          )}
        </div>

        {/* Informations du billet : mêmes lignes que l'image téléchargée */}
        <div className="p-6 bg-slate-50/50">
          <dl className="bg-white rounded-2xl border border-slate-200/80 shadow-sm divide-y divide-slate-100">
            {rows.map(([label, value]) => (
              <div key={label} className="flex items-start justify-between gap-4 px-4 py-2.5 text-sm">
                <dt className="text-slate-500">{label}</dt>
                <dd className="font-semibold text-slate-900 text-right">{value}</dd>
              </div>
            ))}
          </dl>
        </div>

        {/* Facture normalisée DGI : affichée seulement quand la DGI l'a confirmée */}
        {ticket.print_info?.normalized_invoice && (() => {
          const invoice = ticket.print_info.normalized_invoice;
          const lines: Array<[string, string]> = [
            ["Client", invoice.client_name],
            ["IFU client", invoice.client_ifu],
            ["Code MECeF/DGI", invoice.code_mecef],
            ["MECeF NIM", invoice.nim],
            ["MECeF Compteurs", invoice.counters],
            ["MECeF Heure", invoice.date_time],
          ].filter(([, value]) => Boolean(value)) as Array<[string, string]>;
          return (
            <div className="p-6 border-t border-slate-200">
              <p className="text-xs font-bold uppercase tracking-wide text-slate-500">Facture normalisée (DGI)</p>
              {invoice.qr_code && <div className="my-3 flex justify-center"><QRCodeSVG value={invoice.qr_code} size={140} level="M" includeMargin={true} /></div>}
              <dl className="bg-white rounded-2xl border border-slate-200/80 divide-y divide-slate-100">
                {lines.map(([label, value]) => (
                  <div key={label} className="flex items-start justify-between gap-4 px-4 py-2 text-sm">
                    <dt className="text-slate-500">{label}</dt>
                    <dd className="font-semibold text-slate-900 text-right break-all">{value}</dd>
                  </div>
                ))}
              </dl>
            </div>
          );
        })()}

        {/* Bas du billet : agence (jamais les comptes bancaires) et conditions */}
        <div className="p-4 bg-slate-100 text-[11px] text-slate-500 border-t border-slate-200 space-y-1">
          {footer.map((line) => <p key={line}>{line}</p>)}
        </div>

      </div>
    </div>
  );
}
