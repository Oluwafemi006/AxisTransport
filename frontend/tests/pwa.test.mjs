// Tests des règles de src/lib/pwa.ts (PWA par espace, paiement embarqué) et de la cohérence des manifestes.
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import ts from "typescript";

const here = path.dirname(fileURLToPath(import.meta.url));
// pwa.ts importe staff-path.ts (préfixe des adresses masquées) : les deux sont compilés côte à côte.
const dir = mkdtempSync(path.join(tmpdir(), "axis-pwa-"));
const compile = (name) => ts.transpileModule(readFileSync(path.join(here, `../src/lib/${name}.ts`), "utf8"), { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 } }).outputText;
writeFileSync(path.join(dir, "staff-path.mjs"), compile("staff-path"));
const compiled = path.join(dir, "pwa.mjs");
writeFileSync(compiled, compile("pwa").replace('from "./staff-path"', 'from "./staff-path.mjs"'));
const { SPACES, embeddedPaymentAvailable, paymentDialogOutcome, legacyServiceWorkerScopes, shouldAutoVerify } = await import(pathToFileURL(compiled).href);

const fedapay = { transaction_id: "123456", payment_url: "https://exemple.test/paiement/TEST", simulated: false };

test("paiement dans la page : clé publique, transaction FedaPay numérique, page de repli", () => {
  assert.equal(embeddedPaymentAvailable("pk_TEST", fedapay), true);
  assert.equal(embeddedPaymentAvailable("", fedapay), false, "sans clé : redirection");
  assert.equal(embeddedPaymentAvailable("   ", fedapay), false);
  assert.equal(embeddedPaymentAvailable("pk_TEST", { ...fedapay, simulated: true }), false, "paiement simulé : jamais FedaPay");
  assert.equal(embeddedPaymentAvailable("pk_TEST", { ...fedapay, payment_url: null }), false);
  assert.equal(embeddedPaymentAvailable("pk_TEST", { ...fedapay, transaction_id: "SIM-TEST" }), false);
  assert.equal(embeddedPaymentAvailable("pk_TEST", null), false);
});

test("fin du dialogue : seule la constante « terminé » du script vaut un paiement à vérifier", () => {
  assert.equal(paymentDialogOutcome(1, 1), "completed");
  assert.equal(paymentDialogOutcome(2, 1), "dismissed");
  assert.equal(paymentDialogOutcome(undefined, 1), "dismissed");
  assert.equal(paymentDialogOutcome(1, undefined), "dismissed", "constante inconnue : rien n'est supposé");
});

test("anciens service workers : seule la portée « / » du site est retirée", () => {
  const origin = "https://exemple.test";
  const scopes = [`${origin}/`, `${origin}/controleur`, "https://autre.test/"];
  assert.deepEqual(legacyServiceWorkerScopes(scopes, origin), [`${origin}/`]);
  assert.deepEqual(legacyServiceWorkerScopes(scopes, `${origin}/`), [`${origin}/`]);
  assert.deepEqual(legacyServiceWorkerScopes([`${origin}/controleur`], origin), []);
});

test("vérification automatique : la première fois, puis au plus toutes les 5 s", () => {
  assert.equal(shouldAutoVerify(null, 1000), true);
  assert.equal(shouldAutoVerify(1000, 3000), false);
  assert.equal(shouldAutoVerify(1000, 6000), true);
});

// Modifié le 05/12/2026 (adresses du personnel masquées) : les manifestes du personnel sont sous l'adresse de leur
// espace, avec une portée relative (« ../guichet ») valable avec ou sans code secret ; le client ne change pas.
test("manifestes : un par espace, portée = démarrage, mêmes icônes", () => {
  const expected = { client: ["/", "/"], admin: ["/admin", "../admin"], guichet: ["/guichet", "../guichet"], controleur: ["/controleur", "../controleur"] };
  for (const [space, [scope, relative]] of Object.entries(expected)) {
    assert.equal(SPACES[space].scope, scope);
    if (space !== "client") assert.equal(SPACES[space].manifest, `${scope}/manifest.webmanifest`, space);
    const file = path.join(here, "../public", SPACES[space].manifest.replace(/^\//, ""));
    const manifest = JSON.parse(readFileSync(file, "utf8"));
    assert.equal(manifest.scope, relative, space);
    assert.equal(manifest.start_url, relative, space);
    if (space === "client") assert.equal(manifest.id, scope, space);
    assert.equal(manifest.display, "standalone", space);
    assert.equal(manifest.lang, "fr", space);
    assert.deepEqual(manifest.icons.map((icon) => icon.src), ["/icon-192.png", "/icon-512.png"], space);
  }
});

test("service worker : portée contrôleur, aucun repli vers « / » ni vers une autre page", () => {
  const sw = readFileSync(path.join(here, "../public/sw.js"), "utf8");
  // Portée lue à l'enregistrement (« /controleur » ou « /<code>/controleur ») : modifié le 05/12/2026.
  assert.match(sw, /SCOPE_PATH = new URL\(self\.registration\.scope\)\.pathname/);
  assert.match(sw, /request\.mode === "navigate" && inControllerSpace/);
  assert.doesNotMatch(sw, /SHELL = \[[^\]]*"\/"[,\]]/, "la page d'accueil n'est plus mise en cache");
});
