// Builds the Chrome extension for one target: node extension/build.mjs [local|staging|production]
// Output: dist-extension/<target>, ready for "Load unpacked", plus a .zip for the Chrome Web Store.
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { build as bundle } from "esbuild";
import { build as vite } from "vite";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const TARGETS = {
  local: { crm: "http://localhost:18080", api: "http://localhost:18000", name: "Beacon CRM (local)" },
  staging: { crm: "https://gtm.staging2.beacon.li", api: "https://gtm.staging2.beacon.li", name: "Beacon CRM (staging)" },
  production: { crm: "https://gtm.beacon.li", api: "https://gtm.beacon.li", name: "Beacon CRM" },
};
const target = process.argv[2] ?? "local";
const config = TARGETS[target];
if (!config) throw new Error(`Unknown target "${target}": use ${Object.keys(TARGETS).join(", ")}`);
const out = resolve(root, "dist-extension", target);
const version = JSON.parse(readFileSync(resolve(root, "extension/manifest.json"), "utf8")).version;

process.env.VITE_API_URL = config.api;
process.env.VITE_CRM_URL = config.crm;
process.env.VITE_CLIENT = "extension";
process.env.EXTENSION_OUT = out;
await vite({ root, configFile: resolve(root, "vite.extension.config.ts"), logLevel: "warn" });

const env = { VITE_API_URL: config.api, VITE_CRM_URL: config.crm, VITE_CLIENT: "extension" };
await bundle({
  absWorkingDir: root,
  entryPoints: { background: "src/extension/background.ts", "content/crm": "src/extension/content/crm.ts", "content/linkedin": "src/extension/content/linkedin.ts" },
  bundle: true,
  format: "iife",
  target: "chrome120",
  outdir: out,
  alias: { "@": resolve(root, "src") },
  define: Object.fromEntries(Object.entries(env).map(([key, value]) => [`import.meta.env.${key}`, JSON.stringify(value)])),
  logLevel: "warning",
});

const origin = (url) => `${new URL(url).origin}/*`;
const manifest = JSON.parse(readFileSync(resolve(root, "extension/manifest.json"), "utf8"));
manifest.name = config.name;
manifest.host_permissions = [...new Set([origin(config.api), origin(config.crm), "https://www.linkedin.com/*"])];
manifest.content_scripts = [
  { matches: [origin(config.crm)], js: ["content/crm.js"], run_at: "document_idle" },
  { matches: ["https://www.linkedin.com/*"], js: ["content/linkedin.js"], run_at: "document_idle" },
];
writeFileSync(resolve(out, "manifest.json"), JSON.stringify(manifest, null, 2));
mkdirSync(resolve(out, "icons"), { recursive: true });
cpSync(resolve(root, "extension/icons"), resolve(out, "icons"), { recursive: true });
const zip = resolve(root, "dist-extension", `beacon-crm-${target}-${version}.zip`);
rmSync(zip, { force: true }); // zip adds to an existing archive, which would keep files a build no longer makes
execFileSync("zip", ["-qr", zip, "."], { cwd: out });
console.log(`Built ${config.name} ${version} in dist-extension/${target}`);
