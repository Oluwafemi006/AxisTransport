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

test("plan des sièges du contrôleur : même plan que la vente, ordre numérique (plus de 1, 10, 11… 2)", () => {
  const overview = portal.slice(portal.indexOf("function SeatOverview("), portal.indexOf("function Legend("));
  assert.match(overview, /groupSeatsYutong\(seats\)/);
  assert.doesNotMatch(overview, /seats\.map\(/);
  assert.match(overview, /AVANT DU CAR/);
});

test("tarifs : un seul bouton Enregistrer par tronçon, qui envoie le prix et le prix du jour du voyage", () => {
  const admin = readFileSync(path.join(here, "../src/components/admin-portal.tsx"), "utf8");
  const grid = admin.slice(admin.indexOf("async function save(fare: SegmentFare)"), admin.indexOf("</tbody>", admin.indexOf("async function save(fare: SegmentFare)")));
  assert.doesNotMatch(grid, /same_day_amount: \(dayDrafts/);
  assert.match(grid, /patch\.same_day_amount = day/);
  assert.match(grid, /patch\.amount = amount/);
  assert.match(grid, /rien n’a changé/);
  const row = grid.slice(grid.indexOf("<tr key={fare.id}"));
  assert.equal((row.match(/>\{busy === fare\.id \? "Enregistrement…" : "Enregistrer"\}</g) ?? []).length, 1);
  assert.equal((row.match(/>Enregistrer</g) ?? []).length, 0);
});

test("vente sur un départ déjà parti : information bleue « la vente reste possible », jamais un message d'erreur", () => {
  const admin = readFileSync(path.join(here, "../src/components/admin-portal.tsx"), "utf8");
  const line = admin.slice(admin.indexOf("{selectedTrip?.departed &&"), admin.indexOf("</p>}", admin.indexOf("{selectedTrip?.departed &&")));
  assert.match(line, /notice-info/);
  assert.doesNotMatch(line, /notice-error|role="alert"/);
  assert.match(line, /la vente reste possible/);
});

test("colis : les photos choisies sont copiées avant que le champ soit vidé (sinon aucune photo n'est gardée)", () => {
  const register = readFileSync(path.join(here, "../src/components/parcel-register.tsx"), "utf8");
  const fn = register.slice(register.indexOf("function addPhotos("), register.indexOf("// Un bouton par mode"));
  assert.match(fn, /const picked = Array\.from\(files \?\? \[\]\);/);
  assert.match(fn, /setPhotos\(\(current\) => \[\.\.\.current, \.\.\.picked\]/);
  assert.doesNotMatch(fn, /Array\.from\(files\)\]/);
  assert.match(register, /addPhotos\(e\.target\.files\); e\.target\.value = "";/);
});
