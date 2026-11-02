// Spec 32.7: the build fails if a simulation points at a data-tour target that isn't on any page, or its steps don't join up.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

function filesIn(folder, wanted) {
  return readdirSync(folder).flatMap((name) => {
    const path = join(folder, name);
    if (statSync(path).isDirectory()) return filesIn(path, wanted);
    return wanted.test(name) ? [path] : [];
  });
}

const source = filesIn(join(root, "src"), /\.tsx?$/).filter((path) => !/\.test\.tsx?$/.test(path)).map((path) => readFileSync(path, "utf8")).join("\n");
const exact = new Set([...source.matchAll(/(?:data-tour|tour|tourInner)(?:=|: )"([^"]+)"/g)].map((match) => match[1]));
// Rows number their targets, like `draft-row-${index}`, and some pass them through a helper.
const prefixes = [...source.matchAll(/`([a-z][a-z-]*-)\$\{/g)].map((match) => match[1]);
const hasTarget = (name) => exact.has(name) || prefixes.some((prefix) => name.startsWith(prefix) && /^[a-z0-9_-]+$/.test(name.slice(prefix.length)));

const problems = [];
const sandboxes = new Set(readdirSync(join(root, "training/sandboxes")).map((name) => name.replace(/\.json$/, "")));
for (const path of filesIn(join(root, "training/simulations"), /\.json$/)) {
  const simulation = JSON.parse(readFileSync(path, "utf8"));
  const name = simulation.id;
  if (!sandboxes.has(simulation.sandbox)) problems.push(`${name}: there's no sandbox called ${simulation.sandbox}.`);
  const ids = new Set(simulation.steps.map((step) => step.id));
  for (const step of simulation.steps) {
    if (step.target && !hasTarget(step.target)) problems.push(`${name} ${step.id}: no page has data-tour="${step.target}".`);
    const outcomes = [step.after, ...Object.values(step.choices ?? {})].filter(Boolean);
    for (const outcome of outcomes) if (outcome.type_text && !hasTarget(outcome.type_text.target)) problems.push(`${name} ${step.id}: no page has data-tour="${outcome.type_text.target}".`);
    for (const goes of [step.next, ...outcomes.map((outcome) => outcome.then)]) if (goes && goes !== "end" && !ids.has(goes)) problems.push(`${name} ${step.id}: there's no step ${goes}.`);
  }
}

if (problems.length) {
  console.error(`Training simulations have problems:\n${problems.map((line) => `  ${line}`).join("\n")}`);
  process.exit(1);
}
console.log("Training simulations check out.");
