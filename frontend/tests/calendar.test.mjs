// Calendrier du site : semaine commençant lundi, changements de mois, bornes.
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

const read = (file) => readFileSync(new URL(`../src/${file}`, import.meta.url), "utf8");
const { outputText } = ts.transpileModule(read("lib/calendar.ts"), { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 } });
const cal = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("décembre 2026 commence un mardi et le 4 tombe un vendredi", () => {
  const cells = cal.monthCells("2026-12-04");
  assert.deepEqual(cells.slice(0, 2), [null, "2026-12-01"]);
  assert.equal(cells.indexOf("2026-12-04") % 7, 4);
  assert.equal(cells.at(-1), "2026-12-31");
});
test("changements de mois et d'année", () => {
  assert.equal(cal.addMonths("2026-01-31", 1), "2026-02-28");
  assert.equal(cal.addMonths("2026-12-31", 1), "2027-01-31");
  assert.equal(cal.addMonths("2027-01-31", -1), "2026-12-31");
  assert.equal(cal.addDays("2026-12-31", 1), "2027-01-01");
});
test("bornes respectées", () => {
  assert.equal(cal.dayAllowed("2026-11-30", "2026-12-01"), false);
  assert.equal(cal.dayAllowed("2026-12-01", "2026-12-01", "2026-12-01"), true);
  assert.equal(cal.clampDay("2026-12-05", "", "2026-12-04"), "2026-12-04");
});
test("plus aucun calendrier du navigateur dans le site", () => {
  for (const file of readdirSync(new URL("../src/components", import.meta.url)).filter((name) => name.endsWith(".tsx")))
    assert.doesNotMatch(read(`components/${file}`), /<input[^>]*type="(date|datetime-local)"/, file);
});
test("plus aucune liste du navigateur hors du composant commun", () => {
  for (const file of readdirSync(new URL("../src/components", import.meta.url)).filter((name) => name.endsWith(".tsx") && name !== "select-field.tsx"))
    assert.doesNotMatch(read(`components/${file}`), /<select[\s>]/, file);
  assert.match(read("components/select-field.tsx"), /<select ref=\{native\}[^>]*required=\{required\}/);
});
