// Builds the Settings search index from the code, so nobody keeps a list by hand.
//
// For every section on the Settings page (the PAGES map in SettingsPage.tsx) it follows the section's imports inside
// src/features/settings and collects each <SettingsCard title=…> (a sub-section) and <SettingRow label=…> (one setting)
// whose text is written out in the code, with the description beside it. Text built in code is skipped.
//
//   node scripts/settings-index.mjs          writes src/features/settings/settingsIndex.generated.ts
//   node scripts/settings-index.mjs --check  fails if that file is not what the code says now (the test does this too)
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const settingsDir = path.join(root, "src/features/settings");
const OUT = path.join(settingsDir, "settingsIndex.generated.ts");
const require = createRequire(import.meta.url);
const ts = require("typescript");

/** The anchor name of a card title or setting label. The page uses the same function. */
export function slug(text) {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

function parse(file) {
  return ts.createSourceFile(file, fs.readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
}

function resolveModule(from, spec) {
  let base;
  if (spec.startsWith("@/features/settings/")) base = path.join(settingsDir, spec.slice("@/features/settings/".length));
  else if (spec.startsWith(".")) base = path.resolve(path.dirname(from), spec);
  else return null;
  if (!base.startsWith(settingsDir)) return null;
  for (const candidate of [`${base}.tsx`, `${base}.ts`, path.join(base, "index.tsx"), path.join(base, "index.ts")]) {
    if (fs.existsSync(candidate)) return candidate;
  }
  return null;
}

/** section key -> the component file the page renders for it. */
function sectionFiles() {
  const pageFile = path.join(settingsDir, "SettingsPage.tsx");
  const source = parse(pageFile);
  const imported = new Map();
  let pages = null;
  source.forEachChild((node) => {
    if (ts.isImportDeclaration(node) && node.importClause?.namedBindings && ts.isNamedImports(node.importClause.namedBindings)) {
      const file = resolveModule(pageFile, node.moduleSpecifier.text);
      if (file) for (const item of node.importClause.namedBindings.elements) imported.set(item.name.text, file);
    }
    if (ts.isVariableStatement(node)) {
      for (const declaration of node.declarationList.declarations) {
        if (declaration.name.getText() === "PAGES" && declaration.initializer && ts.isObjectLiteralExpression(declaration.initializer)) pages = declaration.initializer;
      }
    }
  });
  if (!pages) throw new Error("settings-index: PAGES not found in SettingsPage.tsx");
  const result = {};
  for (const property of pages.properties) {
    if (!ts.isPropertyAssignment(property)) continue;
    const key = ts.isStringLiteral(property.name) ? property.name.text : property.name.getText();
    const file = imported.get(property.initializer.getText());
    if (!file) throw new Error(`settings-index: no file for section ${key}`);
    result[key] = file;
  }
  return result;
}

const ADMIN_TEST = /(^|[^\w!])(me\.is_admin|isAdmin)\b/;

/** Is this JSX element only drawn when the person is an admin (`{me.is_admin ? <X /> : null}`, `{isAdmin && <X />}`)? */
function adminGated(node) {
  for (let up = node.parent, child = node; up; child = up, up = up.parent) {
    if (ts.isConditionalExpression(up) && up.whenTrue === child && ADMIN_TEST.test(up.condition.getText())) return true;
    if (ts.isBinaryExpression(up) && up.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken && up.right === child && ADMIN_TEST.test(up.left.getText())) return true;
    if (ts.isFunctionLike(up) || ts.isSourceFile(up)) return false;
  }
  return false;
}

/** The files a file imports from the settings folder, each with whether it is drawn only for admins. */
function importsOf(file) {
  const source = parse(file);
  const local = new Map();
  source.forEachChild((node) => {
    if (!ts.isImportDeclaration(node) || !node.importClause) return;
    const target = resolveModule(file, node.moduleSpecifier.text);
    if (!target || /\.test\.tsx?$/.test(target) || target.endsWith("SettingsPage.tsx") || target.endsWith("settingsIndex.generated.ts")) return;
    const names = [];
    if (node.importClause.name) names.push(node.importClause.name.text);
    const bindings = node.importClause.namedBindings;
    if (bindings && ts.isNamedImports(bindings)) for (const item of bindings.elements) names.push(item.name.text);
    for (const name of names) local.set(name, { target, uses: 0, gated: 0 });
  });
  const visit = (node) => {
    const element = ts.isJsxSelfClosingElement(node) ? node : ts.isJsxOpeningElement(node) ? node : null;
    const entry = element && local.get(element.tagName.getText());
    if (entry) {
      entry.uses += 1;
      if (adminGated(element.parent && ts.isJsxElement(element.parent) ? element.parent : element)) entry.gated += 1;
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  const edges = new Map();
  for (const { target, uses, gated } of local.values()) {
    const only = uses > 0 && gated === uses;
    edges.set(target, (edges.get(target) ?? true) && only);
  }
  return edges;
}

/** The root file and every file in the settings folder it imports, directly or not; and which of them only admins see. */
function filesFor(rootFile) {
  const reach = (ungatedOnly) => {
    const seen = new Set();
    const queue = [rootFile];
    while (queue.length) {
      const file = queue.pop();
      if (seen.has(file)) continue;
      seen.add(file);
      for (const [target, gated] of importsOf(file)) if (!(ungatedOnly && gated)) queue.push(target);
    }
    return seen;
  };
  const everyone = reach(true);
  const all = reach(false);
  return { files: [...all].sort(), adminOnly: new Set([...all].filter((file) => !everyone.has(file))) };
}

function textOf(node) {
  if (!node) return null;
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return node.text;
  if (ts.isJsxExpression(node) && node.expression) return textOf(node.expression);
  if (ts.isJsxText(node)) return node.text.replace(/\s+/g, " ").trim() || null;
  return null;
}

function attribute(element, name) {
  for (const attr of element.attributes.properties) {
    if (ts.isJsxAttribute(attr) && attr.name.getText() === name) return textOf(attr.initializer);
  }
  return null;
}

const unwrap = (node) => {
  while (node && (ts.isParenthesizedExpression(node) || ts.isAsExpression(node) || ts.isNonNullExpression(node))) node = node.expression;
  return node;
};

/** The top-level constants of a file, by name. */
function constants(source) {
  const found = new Map();
  source.forEachChild((node) => {
    if (!ts.isVariableStatement(node)) return;
    for (const declaration of node.declarationList.declarations) if (ts.isIdentifier(declaration.name) && declaration.initializer) found.set(declaration.name.text, declaration.initializer);
  });
  return found;
}

/** What a `.map` callback's parameter stands for in one element of the list: the element, a field of it, or a place in it. */
function bind(parameter, element, env) {
  const value = unwrap(element);
  if (ts.isIdentifier(parameter.name)) env.set(parameter.name.text, value);
  else if (ts.isObjectBindingPattern(parameter.name) && ts.isObjectLiteralExpression(value)) {
    for (const part of parameter.name.elements) {
      const key = (part.propertyName ?? part.name).getText();
      const property = value.properties.find((item) => ts.isPropertyAssignment(item) && item.name.getText().replace(/["']/g, "") === key);
      if (property && ts.isIdentifier(part.name)) env.set(part.name.text, property.initializer);
    }
  } else if (ts.isArrayBindingPattern(parameter.name) && ts.isArrayLiteralExpression(value)) {
    parameter.name.elements.forEach((part, index) => {
      if (ts.isBindingElement(part) && ts.isIdentifier(part.name) && value.elements[index]) env.set(part.name.text, value.elements[index]);
    });
  }
}

/** The texts an expression can be, when only fixed text goes into it: a string, a choice between two, a template over a fixed list's items. Null when anything else does. */
function evaluate(node, env, consts) {
  node = unwrap(node);
  if (!node) return null;
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return [node.text];
  if (ts.isIdentifier(node)) {
    const bound = env.get(node.text) ?? consts.get(node.text);
    return bound && bound !== node ? evaluate(bound, env, consts) : null;
  }
  if (ts.isPropertyAccessExpression(node)) {
    const owner = ts.isIdentifier(node.expression) ? unwrap(env.get(node.expression.text)) : null;
    const property = owner && ts.isObjectLiteralExpression(owner) ? owner.properties.find((item) => ts.isPropertyAssignment(item) && item.name.getText().replace(/["']/g, "") === node.name.text) : null;
    return property ? evaluate(property.initializer, env, consts) : null;
  }
  if (ts.isConditionalExpression(node)) {
    const one = evaluate(node.whenTrue, env, consts);
    const other = evaluate(node.whenFalse, env, consts);
    return one && other ? [...one, ...other] : null;
  }
  if (ts.isTemplateExpression(node)) {
    let texts = [node.head.text];
    for (const span of node.templateSpans) {
      const parts = evaluate(span.expression, env, consts);
      if (!parts) return null;
      texts = texts.flatMap((text) => parts.map((part) => text + part + span.literal.text));
    }
    return texts;
  }
  if (ts.isJsxElement(node)) {
    const texts = node.children.map((child) => (ts.isJsxText(child) ? child.text.replace(/\s+/g, " ").trim() : null));
    return texts.every((text) => text !== null) ? [texts.join(" ").trim()].filter(Boolean) : null;
  }
  return null;
}

/** Every text a label can be where it is drawn, going through the fixed lists it is mapped over. Null when it depends on data. */
function labelsOf(expression, at, consts) {
  const locals = new Map();
  for (let up = at.parent; up; up = up.parent) {
    if (!ts.isFunctionLike(up) || !up.body || !ts.isBlock(up.body)) continue;
    for (const statement of up.body.statements) {
      if (!ts.isVariableStatement(statement)) continue;
      for (const declaration of statement.declarationList.declarations) if (ts.isIdentifier(declaration.name) && declaration.initializer && !locals.has(declaration.name.text)) locals.set(declaration.name.text, declaration.initializer);
    }
  }
  let envs = [new Map(locals)];
  for (let up = at.parent; up; up = up.parent) {
    if (!ts.isCallExpression(up) || !ts.isPropertyAccessExpression(up.expression) || up.expression.name.text !== "map") continue;
    const callback = up.arguments[0];
    if (!callback || !(ts.isArrowFunction(callback) || ts.isFunctionExpression(callback)) || !callback.parameters[0]) continue;
    let list = unwrap(up.expression.expression);
    if (ts.isIdentifier(list)) list = unwrap(consts.get(list.text));
    if (!list || !ts.isArrayLiteralExpression(list)) return null;
    envs = envs.flatMap((env) => list.elements.map((element) => { const next = new Map(env); bind(callback.parameters[0], element, next); return next; }));
  }
  const found = [];
  for (const env of envs) {
    const texts = evaluate(expression, env, consts);
    if (!texts) return null;
    found.push(...texts);
  }
  return [...new Set(found.filter(Boolean))];
}

/** The expression an attribute is set to, when it is not plain text. */
function expressionOf(element, name) {
  for (const attr of element.attributes.properties) {
    if (ts.isJsxAttribute(attr) && attr.name.getText() === name && attr.initializer && ts.isJsxExpression(attr.initializer)) return attr.initializer.expression;
  }
  return null;
}

/**
 * A helper component draws the setting and takes its label from a prop (`function Num({ label }) { return <SettingRow label={label}> }`):
 * what it is called with is the setting. Name -> the props that carry the label (or card title) and the description.
 */
function discoverHelpers(file, helpers) {
  const source = parse(file);
  const visit = (node) => {
    const element = ts.isJsxSelfClosingElement(node) ? node : ts.isJsxElement(node) ? node.openingElement : null;
    const tag = element?.tagName.getText();
    if (tag === "SettingRow" || tag === "SettingsCard") {
      const prop = tag === "SettingsCard" ? "title" : "label";
      const expression = unwrap(expressionOf(element, prop));
      if (expression && ts.isIdentifier(expression)) {
        for (let up = node.parent; up; up = up.parent) {
          if (!ts.isFunctionLike(up)) continue;
          const parameter = up.parameters?.[0];
          const part = parameter && ts.isObjectBindingPattern(parameter.name) ? parameter.name.elements.find((item) => ts.isIdentifier(item.name) && item.name.text === expression.text) : null;
          const owner = ts.isFunctionDeclaration(up) ? up.name : ts.isVariableDeclaration(up.parent) ? up.parent.name : null;
          if (part && owner && /^[A-Z]/.test(owner.text ?? owner.getText())) {
            const description = unwrap(expressionOf(element, "description"));
            const described = description && ts.isIdentifier(description) ? parameter.name.elements.find((item) => ts.isIdentifier(item.name) && item.name.text === description.text) : null;
            helpers.set(owner.getText(), { tag, label: (part.propertyName ?? part.name).getText(), help: described ? (described.propertyName ?? described.name).getText() : null });
          }
          break;
        }
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
}

/** The title of the card a setting is drawn inside, when it is written out. */
function enclosingCard(node) {
  for (let up = node.parent; up; up = up.parent) {
    const outer = ts.isJsxElement(up) ? up.openingElement : null;
    if (outer && outer.tagName.getText() === "SettingsCard") {
      const card = attribute(outer, "title");
      if (card) return card;
    }
  }
  return null;
}

function collect(file, section, entries, anchors, adminOnly, helpers) {
  const source = parse(file);
  const consts = constants(source);
  const visit = (node) => {
    if (ts.isJsxAttribute(node) && node.name.getText() === "data-setting") {
      const value = textOf(node.initializer);
      if (value) anchors.add(value);
    }
    const element = ts.isJsxSelfClosingElement(node) ? node : ts.isJsxElement(node) ? node.openingElement : null;
    if (element) {
      const tag = element.tagName.getText();
      if (tag === "Field" || tag === "Dialog") {
        // A setting inside a dialog or an editor: there is nothing on the page to scroll to, so a search opens the section.
        const prop = tag === "Field" ? "label" : "title";
        const plain = attribute(element, prop);
        const built = plain ? null : expressionOf(element, prop) ? labelsOf(expressionOf(element, prop), node, consts) : null;
        let card = null;
        for (let up = node.parent; up && !card; up = up.parent) {
          const outer = ts.isJsxElement(up) ? up.openingElement : null;
          const name = outer?.tagName.getText();
          if (outer && (name === "Dialog" || name === "SettingsCard")) card = attribute(outer, name === "Dialog" ? "title" : "title");
        }
        // A dialog whose title is built ("Edit" or "Add a community", "Revoke the service token?") is a question, not a setting: only written-out titles count.
        for (const label of plain ? [plain] : tag === "Field" ? (built ?? []) : []) {
          entries.push({ section, kind: tag === "Field" ? "row" : "card", title: label, card: tag === "Field" ? card : null, help: tag === "Field" && plain ? attribute(element, "hint") : null, inside: true, adminOnly });
        }
      }
      if (tag === "SettingsCard" || tag === "SettingRow") {
        const prop = tag === "SettingsCard" ? "title" : "label";
        const plain = attribute(element, prop);
        // Text built with a little code (a choice of two, a fixed list mapped over) counts when only fixed text goes into it.
        const built = plain ? null : expressionOf(element, prop) ? labelsOf(expressionOf(element, prop), node, consts) : null;
        for (const title of plain ? [plain] : (built ?? [])) {
          const card = tag === "SettingRow" ? enclosingCard(node) : null;
          entries.push({ section, kind: tag === "SettingsCard" ? "card" : "row", title, card, cardAnchored: Boolean(card), help: plain ? attribute(element, "description") : null, adminOnly });
        }
      }
      const helper = helpers.get(tag);
      if (helper) {
        // A helper component is used here: its label prop is the setting's name.
        const title = attribute(element, helper.label);
        if (title) {
          const card = helper.tag === "SettingRow" ? enclosingCard(node) : null;
          entries.push({ section, kind: helper.tag === "SettingsCard" ? "card" : "row", title, card, cardAnchored: Boolean(card), help: helper.help ? attribute(element, helper.help) : null, adminOnly });
        }
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
}

export function buildIndex() {
  const entries = [];
  const scanned = {};
  for (const [section, rootFile] of Object.entries(sectionFiles())) {
    const { files, adminOnly } = filesFor(rootFile);
    scanned[section] = files.length;
    const found = [];
    const anchors = new Set();
    const helpers = new Map();
    for (const file of files) discoverHelpers(file, helpers);
    for (const file of files) collect(file, section, found, anchors, adminOnly.has(file), helpers);
    // A dialog whose opening button carries data-setting="<slug of its title>" is found at that button, not just by section.
    for (const entry of found) if (entry.inside && entry.kind === "card" && anchors.has(slug(entry.title))) entry.inside = false;
    // The same card or setting can sit in a file two sections share; list it once per section.
    const seen = new Set();
    for (const entry of found) {
      const id = `${entry.kind}|${entry.inside ? "in" : ""}|${entry.card ?? ""}|${entry.title}`;
      if (seen.has(id)) continue;
      seen.add(id);
      entries.push(entry);
    }
  }
  return { entries, scanned };
}

export function render(entries) {
  const lines = entries.map((entry) => {
    const fields = [`section: ${JSON.stringify(entry.section)}`, `kind: ${JSON.stringify(entry.kind)}`, `title: ${JSON.stringify(entry.title)}`, ...(entry.inside ? [] : [`anchor: ${JSON.stringify(slug(entry.title))}`])];
    if (entry.card) fields.push(`card: ${JSON.stringify(entry.card)}`);
    if (entry.cardAnchored) fields.push(`cardAnchor: ${JSON.stringify(slug(entry.card))}`);
    if (entry.inside) fields.push("inside: true");
    if (entry.adminOnly) fields.push("adminOnly: true");
    if (entry.help) fields.push(`help: ${JSON.stringify(entry.help)}`);
    return `  { ${fields.join(", ")} },`;
  });
  return `/* eslint-disable max-lines */
// Generated by scripts/settings-index.mjs from the Settings pages. Do not edit: run \`npm run settings:index\`.
export interface SettingsIndexEntry {
  section: string;
  kind: "card" | "row";
  title: string;
  /** What the page scrolls to: the data-setting value on the card or row. None inside a dialog or an editor. */
  anchor?: string;
  /** The sub-section a setting sits in. */
  card?: string;
  /** The data-setting of the sub-section card a setting sits in, so two settings with one name are told apart. */
  cardAnchor?: string;
  /** Inside a dialog or an editor: a search opens the section, with nothing on the page to scroll to. */
  inside?: boolean;
  /** Drawn only for admins (inside an admin-only part of a section everyone can open): hidden from everyone else. */
  adminOnly?: boolean;
  /** Where a search opens, when it is not /settings/<section> plus the anchor (the Fields page picks its field in the address). */
  url?: string;
  help?: string;
}

export const SETTINGS_INDEX: SettingsIndexEntry[] = [
${lines.join("\n")}
];
`;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const built = buildIndex();
  const text = render(built.entries);
  if (process.argv.includes("--scanned")) {
    // How many files each section's page reads: the test needs every section to read at least one.
    console.log(JSON.stringify(built.scanned));
  } else if (process.argv.includes("--check")) {
    if (!fs.existsSync(OUT) || fs.readFileSync(OUT, "utf8") !== text) {
      console.error("settingsIndex.generated.ts is out of date: run `npm run settings:index`.");
      process.exit(1);
    }
    console.log("Settings index is current.");
  } else {
    fs.writeFileSync(OUT, text);
    console.log(`Wrote ${OUT}`);
  }
}
