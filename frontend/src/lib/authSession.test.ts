import { afterEach, describe, expect, it, vi } from "vitest";

import {
  LoginExchangeError,
  decideSession,
  exchangeLoginCode,
  fetchMe,
  loginErrorMessage,
  readLoginCode,
  type MeResult,
} from "./authSession";
import type { User } from "../types";

/**
 * F10 / S5: what counts as "signed out", how a dead view-as token is handled,
 * and the one-time code hand-off after Google sign-in.
 */

const rep = { id: "rep", name: "Rep", email: "rep@beacon.li", role: "sdr" } as User;
const admin = { id: "admin", name: "Admin", email: "admin@beacon.li", role: "admin" } as User;
const ok = (user: User): MeResult => ({ kind: "ok", user });
const unauthorized: MeResult = { kind: "unauthorized" };
const unavailable: MeResult = { kind: "unavailable" };

const json = (status: number, body: unknown = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("decideSession", () => {
  it("signs in on a good token", () => {
    expect(decideSession(ok(rep), null)).toEqual({ kind: "signed-in", user: rep });
  });

  it("signs out only on 401/403, never on an unreachable backend", () => {
    expect(decideSession(unauthorized, null)).toEqual({ kind: "signed-out" });
    expect(decideSession(unavailable, null)).toEqual({ kind: "unavailable" });
  });

  it("keeps a working view-as session", () => {
    expect(decideSession(ok(rep), ok(admin))).toEqual({ kind: "impersonating", user: rep, realUser: admin });
  });

  it("drops a dead view-as token back to the admin's own account", () => {
    expect(decideSession(unauthorized, ok(admin))).toEqual({ kind: "impersonation-ended", realUser: admin });
  });

  it("never strands an admin on a view-as token once their own token is gone", () => {
    expect(decideSession(ok(rep), unauthorized)).toEqual({ kind: "signed-out" });
    expect(decideSession(unauthorized, unauthorized)).toEqual({ kind: "signed-out" });
  });

  it("waits instead of guessing when either check couldn't reach the backend", () => {
    expect(decideSession(ok(rep), unavailable)).toEqual({ kind: "unavailable" });
    expect(decideSession(unavailable, ok(admin))).toEqual({ kind: "unavailable" });
    expect(decideSession(unauthorized, unavailable)).toEqual({ kind: "unavailable" });
  });
});

describe("fetchMe", () => {
  it.each([
    [401, "unauthorized"],
    [403, "unauthorized"],
    [500, "unavailable"],
    [502, "unavailable"],
    [503, "unavailable"],
  ])("classifies HTTP %i as %s", async (status, kind) => {
    vi.stubGlobal("fetch", vi.fn(async () => json(status, { detail: "x" })));
    expect((await fetchMe("t")).kind).toBe(kind);
  });

  it("treats a network failure as unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    expect(await fetchMe("t")).toEqual({ kind: "unavailable" });
  });

  it("returns the user and sends the given token", async () => {
    const fetchMock = vi.fn(async () => json(200, { ...rep, created_at: "2026-10-01T10:00:00" }));
    vi.stubGlobal("fetch", fetchMock);
    const result = await fetchMe("abc");
    expect(result.kind).toBe("ok");
    expect(result.kind === "ok" && result.user.id).toBe("rep");
    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer abc");
  });
});

describe("readLoginCode", () => {
  it("reads the code from the fragment", () => {
    expect(readLoginCode("#code=abc-123_x")).toBe("abc-123_x");
    expect(readLoginCode("code=abc")).toBe("abc");
  });

  it("returns null when there is no code", () => {
    expect(readLoginCode("")).toBeNull();
    expect(readLoginCode("#")).toBeNull();
    expect(readLoginCode("#code=")).toBeNull();
    expect(readLoginCode("#token=legacy-jwt")).toBeNull();
  });
});

describe("exchangeLoginCode", () => {
  it("posts the code with credentials and returns the token", async () => {
    const fetchMock = vi.fn(async () => json(200, { token: "jwt" }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(exchangeLoginCode("code-ok")).resolves.toBe("jwt");
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/api/v1/auth/exchange");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(JSON.parse(String(init.body))).toEqual({ code: "code-ok" });
  });

  it("exchanges each code only once even when asked twice (StrictMode)", async () => {
    const fetchMock = vi.fn(async () => json(200, { token: "jwt" }));
    vi.stubGlobal("fetch", fetchMock);
    const [a, b] = await Promise.all([exchangeLoginCode("code-twice"), exchangeLoginCode("code-twice")]);
    expect(a).toBe("jwt");
    expect(b).toBe("jwt");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("reports an expired or reused code", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(401, { detail: "expired" })));
    await expect(exchangeLoginCode("code-401")).rejects.toMatchObject({ reason: "login_link_expired" });
  });

  it("reports an outage separately", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(503, { detail: "down" })));
    const err = await exchangeLoginCode("code-503").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(LoginExchangeError);
    expect((err as LoginExchangeError).reason).toBe("signin_unavailable");

    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("offline"))));
    await expect(exchangeLoginCode("code-offline")).rejects.toMatchObject({ reason: "signin_unavailable" });
  });
});

describe("loginErrorMessage", () => {
  it("explains every reason the backend and callback send", () => {
    for (const reason of [
      "domain_not_allowed",
      "login_expired",
      "login_link_expired",
      "google_failed",
      "account_disabled",
      "signin_unavailable",
      "session_check_failed",
    ]) {
      expect(loginErrorMessage(reason)).toBeTruthy();
    }
  });

  it("has a generic fallback and nothing for no error", () => {
    expect(loginErrorMessage("something_new")).toMatch(/try again/i);
    expect(loginErrorMessage(null)).toBeNull();
  });
});
