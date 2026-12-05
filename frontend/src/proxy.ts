import { NextResponse, type NextRequest } from "next/server";
import { staffProxyDecision } from "@/lib/staff-path";

// Espaces du personnel derrière un code secret (AXIS_STAFF_PATH, lu au démarrage du serveur du site, jamais dans le dépôt).
// Adresse simple (/admin, /guichet, /controleur) : page introuvable, comme une adresse qui n'existe pas.
export function proxy(request: NextRequest) {
  const decision = staffProxyDecision(request.nextUrl.pathname, process.env.AXIS_STAFF_PATH);
  if (decision.kind === "pass") return NextResponse.next();
  const url = request.nextUrl.clone();
  url.pathname = decision.kind === "rewrite" ? decision.to : "/page-introuvable";
  return NextResponse.rewrite(url);
}

export const config = {
  matcher: ["/((?!_next/|favicon\\.ico|icon-|sw\\.js|robots\\.txt).*)"],
};
