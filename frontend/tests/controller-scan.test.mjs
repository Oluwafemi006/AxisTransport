// Contrôle d'un billet sur le site : le verdict s'affiche sous l'image de la caméra, sans défiler (04/12/2026).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const portal = readFileSync(path.join(here, "../src/components/controller-portal.tsx"), "utf8");

test("le verdict (valide ou refusé, report possible) est dans la carte de la caméra", () => {
  assert.match(portal, /<Scanner [\s\S]*?>\{verdict\}<\/Scanner>/);
  const scanner = portal.slice(portal.indexOf("function Scanner("), portal.indexOf("function ManualValidation("));
  const video = scanner.indexOf("<video"), slot = scanner.indexOf("{children}"), button = scanner.indexOf("Démarrer le scan");
  assert.ok(video > 0 && video < slot && slot < button, "verdict entre l'image et le bouton de scan");
  const verdict = portal.slice(portal.indexOf("const verdict = message ?"), portal.indexOf("if (accessDenied)"));
  assert.match(verdict, /Billet valide/);
  assert.match(verdict, /Billet refusé/);
  assert.match(verdict, /<MissedTicket /);
  assert.match(verdict, /result\.ticket\.passenger_name/);
});

test("le verdict est ramené à l'écran, et n'est plus affiché en bas de page", () => {
  assert.match(portal, /verdictRef\.current\?\.scrollIntoView\(/);
  const page = portal.slice(portal.indexOf("title=\"Vérifier un billet\""), portal.indexOf("function Scanner("));
  assert.equal((page.match(/<MissedTicket /g) ?? []).length, 0);
  assert.equal((page.match(/<Notice notice=\{\{ text: message/g) ?? []).length, 0);
});
