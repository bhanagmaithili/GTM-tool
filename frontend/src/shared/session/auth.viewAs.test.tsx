import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SESSION_EXPIRED_EVENT } from "@/shared/api/http";
import { AuthProvider, useAuth } from "./auth";
import type { SessionUser as User } from "./session";

const rep = { id: "rep", name: "Rep", email: "rep@beacon.li", role: "sdr" } as User;
const admin = { id: "admin", name: "Admin", email: "admin@beacon.li", role: "admin" } as User;

let meByToken: Record<string, User | number>;

async function answerMe(init?: RequestInit) {
  const auth = (init?.headers as Record<string, string> | undefined)?.Authorization ?? "";
  const answer = meByToken[auth.replace("Bearer ", "")] ?? 401;
  return typeof answer === "number" ? new Response(JSON.stringify({ detail: "x" }), { status: answer }) : new Response(JSON.stringify(answer), { status: 200 });
}

let latest: ReturnType<typeof useAuth>;
function Probe() {
  latest = useAuth();
  const { user, loading, isImpersonating, realUser } = latest;
  return <div data-testid="probe">{loading ? "loading" : `user:${user?.id}${isImpersonating ? ` viewed-by:${realUser?.id}` : ""}`}</div>;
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
  vi.stubGlobal("fetch", vi.fn((_: string, init?: RequestInit) => answerMe(init)));
});

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("moving between views", () => {
  const reload = vi.fn();
  const original = window.location;

  beforeEach(() => {
    reload.mockClear();
    window.history.replaceState(null, "", "/deals?view=table&person=rep");
    // jsdom can't reload; everything else about the address stays real.
    Object.defineProperty(window, "location", { configurable: true, value: new Proxy({}, { get: (_, key) => (key === "reload" ? reload : Reflect.get(original, key)) }) });
  });

  afterEach(() => {
    Object.defineProperty(window, "location", { configurable: true, value: original });
    window.history.replaceState(null, "", "/");
  });

  function answerImpersonate(token: string) {
    const seen: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (!String(url).endsWith("/api/v1/auth/impersonate")) return answerMe(init);
        seen.push(new Headers(init?.headers).get("Authorization") ?? "");
        return new Response(JSON.stringify({ token, user: rep }), { status: 200, headers: { "content-type": "application/json" } });
      }),
    );
    return seen;
  }

  it("starts a view from your own token and stays on the page you were on", async () => {
    localStorage.setItem("beacon_token", "admin-own");
    meByToken["admin-own"] = admin;
    const seen = answerImpersonate("view-as");
    renderAuth();
    await waitFor(() => expect(probe()).toBe("user:admin"));

    await act(() => latest.impersonate("rep", ""));

    expect(seen).toEqual(["Bearer admin-own"]);
    expect(localStorage.getItem("beacon_token")).toBe("view-as");
    expect(localStorage.getItem("beacon_impersonator_token")).toBe("admin-own");
    expect(reload).toHaveBeenCalledTimes(1);
    expect(`${window.location.pathname}${window.location.search}`).toBe("/deals?view=table");
  });

  it("goes straight from one teammate to another on the admin's own token, which the server requires", async () => {
    localStorage.setItem("beacon_token", "view-as");
    localStorage.setItem("beacon_impersonator_token", "admin-own");
    meByToken["view-as"] = rep;
    meByToken["admin-own"] = admin;
    const seen = answerImpersonate("view-as-next");
    renderAuth();
    await waitFor(() => expect(probe()).toBe("user:rep viewed-by:admin"));

    await act(() => latest.impersonate("other", ""));

    expect(seen).toEqual(["Bearer admin-own"]);
    expect(localStorage.getItem("beacon_token")).toBe("view-as-next");
    expect(localStorage.getItem("beacon_impersonator_token")).toBe("admin-own");
  });

  it("goes back to your own token on the same page", async () => {
    localStorage.setItem("beacon_token", "view-as");
    localStorage.setItem("beacon_impersonator_token", "admin-own");
    meByToken["view-as"] = rep;
    meByToken["admin-own"] = admin;
    renderAuth();
    await waitFor(() => expect(probe()).toBe("user:rep viewed-by:admin"));

    act(() => latest.stopImpersonating());

    expect(localStorage.getItem("beacon_token")).toBe("admin-own");
    expect(localStorage.getItem("beacon_impersonator_token")).toBeNull();
    expect(reload).toHaveBeenCalledTimes(1);
    expect(window.location.pathname).toBe("/deals");
  });

  it("reloads the page when a view runs out mid-session, and leaves the tokens for the startup check", async () => {
    localStorage.setItem("beacon_token", "view-as");
    localStorage.setItem("beacon_impersonator_token", "admin-own");
    meByToken["view-as"] = rep;
    meByToken["admin-own"] = admin;
    renderAuth();
    await waitFor(() => expect(probe()).toBe("user:rep viewed-by:admin"));

    meByToken["view-as"] = 401;
    act(() => {
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    });

    await waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
    expect(window.location.pathname).toBe("/deals");
    expect(localStorage.getItem("beacon_token")).toBe("view-as");
    expect(localStorage.getItem("beacon_impersonator_token")).toBe("admin-own");
  });
});
