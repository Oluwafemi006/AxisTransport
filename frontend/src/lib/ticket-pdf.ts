// Billet en PDF, fabriqué sur le téléphone à partir de l'image du billet (JPEG) : une page A4, image centrée.
// Aucun service extérieur ni bibliothèque ajoutée ; testé par tests/ticket-pdf.test.mjs.

const A4 = { width: 595, height: 842 };
const MARGIN = 28;

export function jpegToPdf(jpeg: Uint8Array, widthPx: number, heightPx: number): Uint8Array {
  const scale = Math.min((A4.width - 2 * MARGIN) / widthPx, (A4.height - 2 * MARGIN) / heightPx);
  const w = Math.round(widthPx * scale * 100) / 100;
  const h = Math.round(heightPx * scale * 100) / 100;
  const x = Math.round(((A4.width - w) / 2) * 100) / 100;
  const y = Math.round((A4.height - MARGIN - h) * 100) / 100;
  const content = `q ${w} 0 0 ${h} ${x} ${y} cm /Im0 Do Q`;
  const encoder = new TextEncoder();
  const parts: Uint8Array[] = [];
  const offsets: number[] = [];
  let length = 0;
  const push = (chunk: string | Uint8Array) => {
    const bytes = typeof chunk === "string" ? encoder.encode(chunk) : chunk;
    parts.push(bytes);
    length += bytes.length;
  };
  const object = (body: string | Array<string | Uint8Array>) => {
    offsets.push(length);
    push(`${offsets.length} 0 obj\n`);
    for (const piece of Array.isArray(body) ? body : [body]) push(piece);
    push("\nendobj\n");
  };
  push("%PDF-1.4\n%âãÏÓ\n");
  object("<< /Type /Catalog /Pages 2 0 R >>");
  object("<< /Type /Pages /Kids [3 0 R] /Count 1 >>");
  object(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${A4.width} ${A4.height}] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>`);
  object([`<< /Type /XObject /Subtype /Image /Width ${widthPx} /Height ${heightPx} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length} >>\nstream\n`, jpeg, "\nendstream"]);
  object(`<< /Length ${encoder.encode(content).length} >>\nstream\n${content}\nendstream`);
  const xref = length;
  push(`xref\n0 ${offsets.length + 1}\n0000000000 65535 f \n`);
  for (const offset of offsets) push(`${String(offset).padStart(10, "0")} 00000 n \n`);
  push(`trailer\n<< /Size ${offsets.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
  const out = new Uint8Array(length);
  let at = 0;
  for (const part of parts) { out.set(part, at); at += part.length; }
  return out;
}
