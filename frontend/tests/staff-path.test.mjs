// Adresses masquées des espaces du personnel (décision d'Eddy, 05/12/2026) : règles de src/lib/staff-path.ts.
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import ts from "typescript";

const here = path.dirname(fileURLToPath(import.meta.url));
const read = (file) => readFileSync(path.join(here, "../src", file), "utf8");
const compiled = path.join(mkdtempSync(path.join(tmpdir(), "axis-staff-path-")), "staff-path.mjs");
writeFileSync(compiled, ts.transpileModule(read("lib/staff-path.ts"), { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 } }).outputText);
const { staffProxyDecision, staffPrefixOf, staffHref, validStaffSecret } = await import(pathToFileURL(compiled).href);

const CODE = "TEST-code-secret-0123";

test("sans code réglé (ou code trop court) : rien ne change", () => {
  for (const secret of [undefined, "", "  ", "court", "avec espace dedans 1234"]) {
    assert.deepEqual(staffProxyDecision("/guichet", secret), { kind: "pass" }, String(secret));
  }
  assert.equal(validStaffSecret(` ${CODE} `), CODE);
});

test("avec un code : les adresses simples sont introuvables, partout dans l'espace", () => {
  for (const p of ["/admin", "/guichet", "/controleur", "/guichet/colis/5", "/controleur/manifest.webmanifest", "/admin/"]) {
    assert.deepEqual(staffProxyDecision(p, CODE), { kind: "hide" }, p);
  }
});

test("avec un code : /<code>/espace ouvre l'espace, sous-pages comprises", () => {
  assert.deepEqual(staffProxyDecision(`/${CODE}/guichet`, CODE), { kind: "rewrite", to: "/guichet" });
  assert.deepEqual(staffProxyDecision(`/${CODE}/guichet/colis/12`, CODE), { kind: "rewrite", to: "/guichet/colis/12" });
  assert.deepEqual(staffProxyDecision(`/${CODE}/admin/manifest.webmanifest`, CODE), { kind: "rewrite", to: "/admin/manifest.webmanifest" });
  assert.deepEqual(staffProxyDecision("/AUTRE-code-faux-012345/guichet", CODE), { kind: "pass" }, "mauvais code : page introuvable normale");
});

test("les pages publiques ne sont jamais touchées", () => {
  for (const p of ["/", "/billet/retrouver", "/paiement/retour/guichet", "/t/AX-TEST", "/administration", "/guichets"]) {
    assert.deepEqual(staffProxyDecision(p, CODE), { kind: "pass" }, p);
  }
});

test("liens internes : le code est repris de l'adresse en cours, jamais écrit dans le code", () => {
  assert.equal(staffPrefixOf(`/${CODE}/guichet`), `/${CODE}`);
  assert.equal(staffPrefixOf(`/${CODE}/controleur/x`), `/${CODE}`);
  assert.equal(staffPrefixOf("/guichet"), "");
  assert.equal(staffPrefixOf("/billet/guichet"), "");
  assert.equal(staffHref("/guichet/colis/5", `/${CODE}/guichet`), `/${CODE}/guichet/colis/5`);
  assert.equal(staffHref("/guichet", "/guichet"), "/guichet");
  for (const file of ["components/parcel-desk.tsx", "components/counter-portal.tsx", "app/guichet/colis/[id]/parcel-ticket.tsx"]) {
    assert.doesNotMatch(read(file), /href(=|: )"\/guichet/, file);
  }
  assert.match(read("proxy.ts"), /process\.env\.AXIS_STAFF_PATH/);
  assert.doesNotMatch(read("proxy.ts"), /NEXT_PUBLIC/, "le code ne part pas dans le code des navigateurs");
});

test("pages du personnel : manifeste sous l'adresse de l'espace ; retour de paiement avec le code gardé", () => {
  for (const [file, space] of [["app/admin/page.tsx", "admin"], ["app/guichet/page.tsx", "guichet"], ["app/controleur/page.tsx", "controleur"]]) {
    const page = read(file);
    assert.match(page, new RegExp(`<SpaceManifest space="${space}" />`), file);
    assert.doesNotMatch(page, /manifest: "/, file);
  }
  assert.match(read("components/staff-payment-return.tsx"), /staffSpaceHomePath\(space, storedPrefix\)/);
});
