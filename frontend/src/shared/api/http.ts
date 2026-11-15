/**
 * The HTTP client behind every generated /api/v2 hook (see orval.config.ts).
 *
 * It adds the API base URL, the session token and a W3C `traceparent`, and
 * turns RFC 9457 problem responses into `ApiError`. A 401 fires the same
 * window event as the legacy client, so the app shows its "sign in again"
 * prompt instead of losing typed work.
 */

import { requestWorkspace, WORKSPACE_HEADER } from "@/shared/session/workspace";

export const API_BASE = import.meta.env.VITE_API_URL ?? "";
// The legacy session token. Cookie sessions replace it later (PLAN §4.8).
const TOKEN_KEY = "beacon_token";
/** Fired on `window` on any 401; the session provider re-checks and, if it really ended, asks to sign in again. */
export const SESSION_EXPIRED_EVENT = "beacon:session-expired";
// The Chrome extension's build marks every request, so its edits read "Chrome extension" in the history.
const CLIENT = import.meta.env.VITE_CLIENT === "extension" ? "extension" : null;

function baseHeaders(url: string, init?: HeadersInit): Headers {
  const headers = new Headers(init);
  const token = readToken();
  // Starting a view-as session names the admin's own token, whichever one is active.
  if (token && !headers.has("Authorization")) headers.set("Authorization", `Bearer ${token}`);
  headers.set("traceparent", traceparent());
  if (CLIENT) headers.set("X-Beacon-Client", CLIENT);
  // A page under a workspace's root (/partners/, /marketing/) works in that workspace (spec 46.2). Sales requests stay exactly as they were, with no header.
  if (!headers.has(WORKSPACE_HEADER)) {
    const workspace = requestWorkspace(url);
    if (workspace !== "sales") headers.set(WORKSPACE_HEADER, workspace);
  }
  return headers;
}

export interface FieldError {
  loc: (string | number)[];
  msg: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly title: string;
  readonly detail?: string;
  readonly fieldErrors: FieldError[];
  /** The response body as sent, for endpoints that add context (a duplicate's id, say). */
  readonly body?: unknown;

  constructor(status: number, title: string, detail?: string, fieldErrors: FieldError[] = [], body?: unknown) {
    super(detail || title);
    this.name = "ApiError";
    this.status = status;
    this.title = title;
    this.detail = detail;
    this.fieldErrors = fieldErrors;
    this.body = body;
  }

  static fromBody(status: number, body: unknown): ApiError {
    if (body && typeof body === "object") {
      const problem = body as { title?: unknown; detail?: unknown; errors?: unknown };
      const title = typeof problem.title === "string" ? problem.title : `Request failed (${status})`;
      const detail = typeof problem.detail === "string" ? problem.detail : undefined;
      const errors = Array.isArray(problem.errors) ? (problem.errors as FieldError[]) : [];
      return new ApiError(status, title, detail, errors, body);
    }
    return new ApiError(status, `Request failed (${status})`, typeof body === "string" ? body : undefined);
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

function readToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

function randomHex(bytes: number): string {
  const values = crypto.getRandomValues(new Uint8Array(bytes));
  return Array.from(values, (value) => value.toString(16).padStart(2, "0")).join("");
}

export function traceparent(): string {
  return `00-${randomHex(16)}-${randomHex(8)}-01`;
}

export async function apiFetch<T>(url: string, options: RequestInit = {}): Promise<T> {
  const headers = baseHeaders(url, options.headers);
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE}${url}`, { ...options, headers });
  if (response.status === 401) window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
  if (response.status === 204) return undefined as T;

  const contentType = response.headers.get("content-type") ?? "";
  // A recording arrives as a file. Read as text, it can't be played back.
  if (response.ok && contentType.startsWith("audio/")) return (await response.blob()) as T;
  const isJson = contentType.includes("json");
  const body: unknown = isJson ? await response.json() : await response.text();
  if (!response.ok) throw ApiError.fromBody(response.status, body);
  return body as T;
}

/** A file download (a PDF, an image) with the session attached, as a Blob. */
export async function apiBlob(url: string): Promise<Blob> {
  const headers = baseHeaders(url);
  const response = await fetch(`${API_BASE}${url}`, { headers });
  if (response.status === 401) window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
  if (!response.ok) throw ApiError.fromBody(response.status, await response.text());
  return response.blob();
}

export default apiFetch;

/**
 * POST and read a server-sent event stream: each `data:` line is parsed as JSON
 * and handed to `onEvent` as it arrives. Errors before the stream starts throw
 * `ApiError` like `apiFetch`; `signal` stops reading (the server finishes and saves).
 */
export async function apiStream(url: string, body: unknown, onEvent: (event: unknown) => void, signal?: AbortSignal): Promise<void> {
  const headers = baseHeaders(url, { "Content-Type": "application/json", Accept: "text/event-stream" });
  const response = await fetch(`${API_BASE}${url}`, { method: "POST", headers, body: JSON.stringify(body), signal });
  if (response.status === 401) window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
  if (!response.ok || !response.body) {
    const isJson = (response.headers.get("content-type") ?? "").includes("json");
    throw ApiError.fromBody(response.status, isJson ? await response.json() : await response.text());
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    let end = buffer.indexOf("\n\n");
    while (end >= 0) {
      const chunk = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      for (const line of chunk.split("\n")) {
        if (line.startsWith("data: ")) onEvent(JSON.parse(line.slice(6)));
      }
      end = buffer.indexOf("\n\n");
    }
  }
}
