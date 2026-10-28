import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SESSION_EXPIRED_EVENT, request } from "./core";

/**
 * F10: a 401 from any API call used to wipe the token and hard-navigate to
 * /login, throwing away whatever the rep had typed. Now it only announces the
 * expiry; AuthContext decides what to show and the page stays mounted.
 */

beforeEach(() => {
  localStorage.setItem("beacon_token", "expired-token");
});

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("request() on 401", () => {
  it("announces the expiry instead of navigating away", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "expired" }), { status: 401 })));
    const listener = vi.fn();
    window.addEventListener(SESSION_EXPIRED_EVENT, listener);
    const before = window.location.href;

    await expect(request("/api/v1/contacts/")).rejects.toThrow("expired");

    window.removeEventListener(SESSION_EXPIRED_EVENT, listener);
    expect(listener).toHaveBeenCalledTimes(1);
    expect(window.location.href).toBe(before);
    // The token is left for AuthContext to judge (a view-as token may be the one that died).
    expect(localStorage.getItem("beacon_token")).toBe("expired-token");
  });

  it("passes the server's message through (some 401s are config errors)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail: "Gmail OAuth is not configured." }), { status: 401 })),
    );
    await expect(request("/api/v1/settings/report-sender/google/connect-url")).rejects.toThrow(
      "Gmail OAuth is not configured.",
    );
  });

  it("falls back to a generic message when the body isn't JSON", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<html>401</html>", { status: 401 })));
    await expect(request("/api/v1/contacts/")).rejects.toThrow("Session expired");
  });

  it("does not announce anything for other errors", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "nope" }), { status: 403 })));
    const listener = vi.fn();
    window.addEventListener(SESSION_EXPIRED_EVENT, listener);
    await expect(request("/api/v1/contacts/")).rejects.toThrow("nope");
    window.removeEventListener(SESSION_EXPIRED_EVENT, listener);
    expect(listener).not.toHaveBeenCalled();
  });
});
