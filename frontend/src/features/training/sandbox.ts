import type { SandboxFile, SandboxPatch } from "./types";

/**
 * Training mode's network (spec 32.1). While it's on, nothing reaches the database, Agent Studio, Gmail, HeyReach or a phone:
 * every write is answered here, and reads come from the simulation's dummy data, filled out to the shape the API promises.
 */
type Schema = { $ref?: string; type?: string; format?: string; properties?: Record<string, Schema>; required?: string[]; items?: Schema; anyOf?: Schema[]; enum?: unknown[]; default?: unknown; additionalProperties?: unknown };
type Operation = { responses?: Record<string, { content?: Record<string, { schema?: Schema }> }> };
type OpenApi = { paths: Record<string, Record<string, Operation>>; components?: { schemas?: Record<string, Schema> } };

const UUID_ZERO = "00000000-0000-4000-8000-000000000000";
// Who you are stays real, so the pages you're allowed to see still open. Nothing else does.
const REAL_READS = [/^\/api\/v2\/me(\/.*)?$/, /^\/api\/v1\/auth\/me$/, /^\/health$/];

function resolve(openapi: OpenApi, schema: Schema | undefined): Schema {
  let current = schema ?? {};
  for (let depth = 0; current.$ref && depth < 10; depth += 1) current = openapi.components?.schemas?.[current.$ref.split("/").pop() ?? ""] ?? {};
  return current;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** A value of this schema: what's given where it's given, and something valid everywhere else. */
export function fill(openapi: OpenApi, schema: Schema | undefined, given?: unknown, depth = 0): unknown {
  const resolved = resolve(openapi, schema);
  if (resolved.anyOf) {
    const options = resolved.anyOf.map((option) => resolve(openapi, option));
    const real = options.find((option) => option.type !== "null");
    if (given === undefined) return options.some((option) => option.type === "null") ? null : fill(openapi, real, undefined, depth + 1);
    return given === null ? null : fill(openapi, real, given, depth + 1);
  }
  if (depth > 12) return given ?? null;
  if (resolved.type === "array") return Array.isArray(given) ? given.map((item) => fill(openapi, resolved.items, item, depth + 1)) : [];
  if (resolved.type === "object" || resolved.properties) {
    const partial = isObject(given) ? given : {};
    const out: Record<string, unknown> = { ...partial };
    for (const [name, property] of Object.entries(resolved.properties ?? {})) {
      if (name in partial) out[name] = fill(openapi, property, partial[name], depth + 1);
      else if ((resolved.required ?? []).includes(name)) out[name] = fill(openapi, property, undefined, depth + 1);
      else if (resolve(openapi, property).default !== undefined) out[name] = resolve(openapi, property).default;
    }
    return out;
  }
  if (given !== undefined) return given;
  if (resolved.default !== undefined) return resolved.default;
  if (resolved.enum?.length) return resolved.enum[0];
  if (resolved.type === "boolean") return false;
  if (resolved.type === "integer" || resolved.type === "number") return 0;
  if (resolved.format === "uuid") return UUID_ZERO;
  if (resolved.format === "date-time") return new Date().toISOString();
  if (resolved.format === "date") return new Date().toISOString().slice(0, 10);
  return "";
}

function matches(template: string, path: string): boolean {
  const pattern = new RegExp(`^${template.replace(/\{[^}]+\}/g, "[^/]+")}/?$`);
  return pattern.test(path);
}

function operationFor(openapi: OpenApi, method: string, path: string): Operation | null {
  // The exact one first, so /drafts/approve isn't taken for /drafts/{id}.
  const exact = openapi.paths[path]?.[method.toLowerCase()];
  if (exact) return exact;
  for (const [template, operations] of Object.entries(openapi.paths)) {
    if (template.includes("{") && matches(template, path) && operations[method.toLowerCase()]) return operations[method.toLowerCase()];
  }
  return null;
}

export interface Sandbox {
  reads: Record<string, unknown>;
  writes: Record<string, unknown>;
  original: SandboxFile;
  /** Everything a page tried to send: what would have gone, for the tests and for anyone asking. */
  intercepted: string[];
  openapi: OpenApi;
}

export function createSandbox(file: SandboxFile, openapi: OpenApi): Sandbox {
  return { reads: { ...(file.reads ?? {}) }, writes: { ...(file.writes ?? {}) }, original: file, intercepted: [], openapi };
}

export function applyPatch(sandbox: Sandbox, patch: SandboxPatch): void {
  for (const [path, value] of Object.entries(patch.set ?? {})) sandbox.reads[path] = value;
  for (const path of patch.reset ?? []) sandbox.reads[path] = sandbox.original.reads?.[path];
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

const CLASSIC_OBJECTS: Record<string, unknown> = {
  "/api/v1/performance/scorecard": { header: { period_label: "This week" }, activity: { metrics: [] }, outcomes: { metrics: [] } },
  "/api/v1/activities/me/calls-today": { total: 0, cutoff: "06:00", timezone: "America/Los_Angeles" },
};

/** What the page gets back for this request. */
export function answer(sandbox: Sandbox, method: string, path: string): Response {
  const isRead = method === "GET" || method === "HEAD";
  if (!isRead) sandbox.intercepted.push(`${method} ${path}`);
  const table = isRead ? sandbox.reads : sandbox.writes;
  const key = Object.keys(table).find((item) => {
    const [itemMethod, itemPath] = item.includes(" ") ? item.split(" ") : [isRead ? "GET" : method, item];
    return itemMethod === method && matches(itemPath, path);
  });
  const operation = operationFor(sandbox.openapi, method, path);
  const success = Object.keys(operation?.responses ?? {}).find((code) => code.startsWith("2"));
  if (success === "204") return new Response(null, { status: 204 });
  const schema = success ? operation?.responses?.[success]?.content?.["application/json"]?.schema : undefined;
  const given = key ? table[key] : undefined;
  if (schema) return json(fill(sandbox.openapi, schema, given), Number(success) || 200);
  if (given !== undefined) return json(given);
  // The classic API isn't in the schema. Its reads are nearly all lists, and these are what isn't.
  return json(isRead ? (CLASSIC_OBJECTS[path] ?? []) : {});
}

let installed: { fetch: typeof window.fetch } | null = null;

function isEventStream(path: string): boolean {
  return /\/stream$/.test(path);
}

export function installSandbox(sandbox: Sandbox, apiBase: string): void {
  if (installed) return;
  installed = { fetch: window.fetch };
  const realFetch = window.fetch.bind(window);
  window.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw = input instanceof Request ? input.url : String(input);
    const url = new URL(raw, window.location.origin);
    const method = (init?.method ?? (input instanceof Request ? input.method : "GET")).toUpperCase();
    const isApi = url.pathname.startsWith("/api/") || (apiBase !== "" && raw.startsWith(apiBase));
    if (!isApi && (method === "GET" || method === "HEAD") && url.origin === window.location.origin) return realFetch(input, init);
    if ((method === "GET" || method === "HEAD") && REAL_READS.some((pattern) => pattern.test(url.pathname))) {
      const real = await realFetch(input, init);
      // You see the pages as the person it's teaching would, whoever you really are.
      if (url.pathname === "/api/v2/me" && real.ok && sandbox.original.me) return json({ ...(await real.json()), ...sandbox.original.me });
      return real;
    }
    if (isEventStream(url.pathname)) return new Response(new ReadableStream(), { status: 200, headers: { "content-type": "text/event-stream" } });
    return answer(sandbox, method, url.pathname);
  }) as typeof window.fetch;
}

export function removeSandbox(): void {
  if (!installed) return;
  window.fetch = installed.fetch;
  installed = null;
}

export function sandboxInstalled(): boolean {
  return installed !== null;
}
