import { act, configure, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SESSION_EXPIRED_EVENT } from "@/shared/api/http";
import { AuthProvider, useAuth } from "./auth";
import type { SessionUser as User } from "./session";

// Under heavy box load (several suites at once) the default 1 s wait is too short; test timing only.
configure({ asyncUtilTimeout: 5000 });
vi.setConfig({ testTimeout: 15_000 });

/**
 * F10 session handling:
 * - only a 401/403 from /me clears the session (not offline / a 5xx mid-deploy);
 * - a dead view-as token never strands the admin behind it;
 * - login() stays "loading" until /me answers;
 * - a 401 while working shows an inline prompt instead of unmounting the page,
 *   and a sign-in from another tab resumes this one.
 */

const rep = { id: "rep", name: "Rep", email: "rep@beacon.li", role: "sdr" } as User;
const admin = { id: "admin", name: "Admin", email: "admin@beacon.li", role: "admin" } as User;

type MeAnswer = User | number | "network";
let meByToken: Record<string, MeAnswer>;

function installFetch() {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (!String(url).endsWith("/api/v1/auth/me")) throw new Error(`unexpected fetch ${url}`);
    const auth = (init?.headers as Record<string, string> | undefined)?.Authorization ?? "";
    const answer = meByToken[auth.replace("Bearer ", "")] ?? 401;
    if (answer === "network") throw new TypeError("Failed to fetch");
    if (typeof answer === "number") return new Response(JSON.stringify({ detail: "x" }), { status: answer });
    return new Response(JSON.stringify(answer), { status: 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

let latest: ReturnType<typeof useAuth>;
function Probe() {
  latest = useAuth();
  const { user, loading, isImpersonating, realUser } = latest;
  const text = loading
    ? "loading"
    : user
      ? `user:${user.id}${isImpersonating ? ` viewed-by:${realUser?.id}` : ""}`
      : "anon";
  return <div data-testid="probe">{text}</div>;
}

const probe = () => screen.getByTestId("probe").textContent;

function renderAuth() {
  return render(
    <AuthProvider>
      <Probe />
    </AuthProvider>,
  );
}

beforeEach(() => {
  meByToken = {};
  installFetch();
});

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("startup check", () => {
  it("signs in with a good token", async () => {
    localStorage.setItem("beacon_token", "good");
    meByToken.good = rep;
    renderAuth();
    await waitFor(() => expect(probe()).toBe("user:rep"));
  });

  it("signs out and clears the token on a 401", async () => {
    localStorage.setItem("beacon_token", "stale");
    meByToken.stale = 401;
    renderAuth();
    await waitFor(() => expect(probe()).toBe("anon"));
    expect(localStorage.getItem("beacon_token")).toBeNull();
  });

  it("keeps the token and retries while the backend is unreachable", async () => {
    localStorage.setItem("beacon_token", "good");
    meByToken.good = 502;
    renderAuth();
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    expect(probe()).toBe("loading");
    expect(localStorage.getItem("beacon_token")).toBe("good");
    meByToken.good = rep; // deploy finished
    await waitFor(() => expect(probe()).toBe("user:rep"), { timeout: 3000 });
  });

  it("drops a dead view-as token back to the admin's own account", async () => {
    localStorage.setItem("beacon_token", "view-as");
    localStorage.setItem("beacon_impersonator_token", "admin-own");
    meByToken["view-as"] = 401;
    meByToken["admin-own"] = admin;
    renderAuth();
    await waitFor(() => expect(probe()).toBe("user:admin"));
    expect(localStorage.getItem("beacon_token")).toBe("admin-own");
    expect(localStorage.getItem("beacon_impersonator_token")).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("Your view as a teammate ended");
  });

  it("signs out completely when the admin's own token is gone", async () => {
    localStorage.setItem("beacon_token", "view-as");
    localStorage.setItem("beacon_impersonator_token", "admin-own");
    meByToken["view-as"] = rep;
    meByToken["admin-own"] = 401;
    renderAuth();
    await waitFor(() => expect(probe()).toBe("anon"));
    expect(localStorage.getItem("beacon_token")).toBeNull();
    expect(localStorage.getItem("beacon_impersonator_token")).toBeNull();
  });

  it("keeps a working view-as session", async () => {
    localStorage.setItem("beacon_token", "view-as");
    localStorage.setItem("beacon_impersonator_token", "admin-own");
    meByToken["view-as"] = rep;
    meByToken["admin-own"] = admin;
    renderAuth();
    await waitFor(() => expect(probe()).toBe("user:rep viewed-by:admin"));
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
});

describe("login()", () => {
  it("stays loading until /me answers, then resolves with the user", async () => {
    renderAuth();
    await waitFor(() => expect(probe()).toBe("anon"));

    let answer!: (r: Response) => void;
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>((resolve) => { answer = resolve; })),
    );
    let loginResult: Promise<User | null>;
    act(() => {
      loginResult = latest.login("fresh");
    });
    expect(probe()).toBe("loading");
    expect(localStorage.getItem("beacon_token")).toBe("fresh");

    await act(async () => {
      answer(new Response(JSON.stringify(rep), { status: 200 }));
      await expect(loginResult).resolves.toMatchObject({ id: "rep" });
    });
    expect(probe()).toBe("user:rep");
  });

  it("resolves null and signs out when /me rejects the new token", async () => {
    renderAuth();
    await waitFor(() => expect(probe()).toBe("anon"));
    meByToken.bad = 401;
    let result: User | null = rep;
    await act(async () => {
      result = await latest.login("bad");
    });
    expect(result).toBeNull();
    expect(probe()).toBe("anon");
  });
});

describe("expired session while working", () => {
  async function signedInAsRep() {
    localStorage.setItem("beacon_token", "old");
    meByToken.old = rep;
    renderAuth();
    await waitFor(() => expect(probe()).toBe("user:rep"));
  }

  it("shows an inline prompt and keeps the page mounted", async () => {
    await signedInAsRep();
    meByToken.old = 401; // the token expired
    act(() => {
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    });
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/session expired/i);
    const link = screen.getByRole("link", { name: /sign in again/i });
    expect(link.getAttribute("href")).toContain("/api/v1/auth/google/login");
    expect(link.getAttribute("target")).toBe("_blank");
    // Still rendering the signed-in page — nothing typed is lost.
    expect(probe()).toBe("user:rep");
  });

  it("ignores a 401 that the session survives (e.g. one bad call)", async () => {
    await signedInAsRep();
    act(() => {
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("resumes when another tab signs in again", async () => {
    await signedInAsRep();
    meByToken.old = 401;
    act(() => {
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    });
    await screen.findByRole("alert");

    meByToken.fresh = rep;
    localStorage.setItem("beacon_token", "fresh");
    act(() => {
      window.dispatchEvent(new StorageEvent("storage", { key: "beacon_token", oldValue: "old", newValue: "fresh" }));
    });
    const status = await screen.findByRole("status");
    expect(status.textContent).toMatch(/signed in again/i);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(probe()).toBe("user:rep");
  });

  it("can be dismissed", async () => {
    await signedInAsRep();
    meByToken.old = 401;
    act(() => {
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    });
    await screen.findByRole("alert");
    act(() => {
      screen.getByRole("button", { name: /dismiss/i }).click();
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
