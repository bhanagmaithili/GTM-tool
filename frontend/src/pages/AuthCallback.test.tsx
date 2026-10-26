import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import AuthCallback from "./AuthCallback";
import { AuthProvider } from "../lib/AuthContext";

/**
 * S5: the sign-in redirect lands on /auth/callback#code=… (no JWT in the URL).
 * The page swaps the one-time code, waits for /me, then navigates — no fixed
 * 300 ms guess that bounced slow sign-ins back to /login.
 */

const rep = { id: "rep", name: "Rep", email: "rep@beacon.li", role: "sdr" };

function Where() {
  const location = useLocation();
  return <div data-testid="where">{location.pathname + location.search}</div>;
}

function renderCallback(hash: string) {
  window.history.replaceState(null, "", `/auth/callback${hash}`);
  return render(
    <MemoryRouter initialEntries={["/auth/callback"]}>
      <AuthProvider>
        <Routes>
          <Route path="/auth/callback" element={<AuthCallback />} />
          <Route path="*" element={<Where />} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

function backend(exchangeStatus: number, meStatus = 200) {
  const fetchMock = vi.fn(async (url: string) => {
    if (String(url).endsWith("/api/v1/auth/exchange")) {
      return exchangeStatus === 200
        ? new Response(JSON.stringify({ token: "jwt-from-code" }), { status: 200 })
        : new Response(JSON.stringify({ detail: "x" }), { status: exchangeStatus });
    }
    if (String(url).endsWith("/api/v1/auth/me")) {
      return meStatus === 200
        ? new Response(JSON.stringify(rep), { status: 200 })
        : new Response(JSON.stringify({ detail: "x" }), { status: meStatus });
    }
    throw new Error(`unexpected fetch ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("AuthCallback", () => {
  it("swaps the code for a token, waits for /me, then opens the app", async () => {
    backend(200);
    renderCallback("#code=code-success");
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/pipeline"));
    expect(localStorage.getItem("beacon_token")).toBe("jwt-from-code");
    // The code doesn't linger in the address bar or history.
    expect(window.location.hash).toBe("");
  });

  it("sends an expired or reused code back to login with a reason", async () => {
    backend(401);
    renderCallback("#code=code-expired");
    await waitFor(() =>
      expect(screen.getByTestId("where").textContent).toBe("/login?error=login_link_expired"),
    );
    expect(localStorage.getItem("beacon_token")).toBeNull();
  });

  it("reports an outage distinctly", async () => {
    backend(503);
    renderCallback("#code=code-outage");
    await waitFor(() =>
      expect(screen.getByTestId("where").textContent).toBe("/login?error=signin_unavailable"),
    );
  });

  it("does not trust a token in the query string any more", async () => {
    const fetchMock = backend(200);
    renderCallback("?token=attacker-jwt");
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/login"));
    expect(localStorage.getItem("beacon_token")).toBeNull();
    expect(fetchMock).not.toHaveBeenCalledWith(expect.stringContaining("/auth/exchange"), expect.anything());
  });

  it("falls back to login when /me rejects the fresh token", async () => {
    backend(200, 401);
    renderCallback("#code=code-me-401");
    await waitFor(() =>
      expect(screen.getByTestId("where").textContent).toBe("/login?error=session_check_failed"),
    );
  });
});
