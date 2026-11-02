import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch, traceparent } from "./http";

function jsonResponse(status: number, body: unknown, contentType = "application/json") {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": contentType } });
}

describe("apiFetch", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    window.localStorage.setItem("beacon_token", "session-token");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    fetchMock.mockReset();
    window.localStorage.clear();
  });

  it("sends the session token and a traceparent, and returns the JSON body", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { id: "1" }));

    const body = await apiFetch<{ id: string }>("/api/v2/me", { method: "GET" });

    expect(body).toEqual({ id: "1" });
    const headers = fetchMock.mock.calls[0][1].headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer session-token");
    expect(headers.get("traceparent")).toMatch(/^00-[0-9a-f]{32}-[0-9a-f]{16}-01$/);
  });

  it("returns a recording as a file that can be played", async () => {
    fetchMock.mockResolvedValue(new Response("sound", { status: 200, headers: { "content-type": "audio/webm" } }));

    const body = await apiFetch<Blob>("/api/v2/deals/stage-notes/1/audio");

    // A file has a size and a type. Text read from it has neither.
    expect(body.type).toBe("audio/webm");
    expect(body.size).toBe(5);
  });

  it("turns problem details into an ApiError with field errors", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(
        422,
        { title: "Invalid request", status: 422, detail: "Some fields are missing", errors: [{ loc: ["body", "name"], msg: "Required" }] },
        "application/problem+json",
      ),
    );

    const error = await apiFetch("/api/v2/accounts", { method: "PATCH", body: "{}" }).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422, title: "Invalid request", detail: "Some fields are missing" });
    expect((error as ApiError).fieldErrors[0].loc).toEqual(["body", "name"]);
  });

  it("announces an expired session so the app can prompt to sign in again", async () => {
    fetchMock.mockResolvedValue(jsonResponse(401, { title: "Not signed in", status: 401 }, "application/problem+json"));
    const listener = vi.fn();
    window.addEventListener("beacon:session-expired", listener);

    await apiFetch("/api/v2/me").catch(() => undefined);

    window.removeEventListener("beacon:session-expired", listener);
    expect(listener).toHaveBeenCalledOnce();
  });

  it("returns undefined for 204 No Content", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    await expect(apiFetch("/api/v2/thing", { method: "DELETE" })).resolves.toBeUndefined();
  });
});

describe("traceparent", () => {
  it("creates a fresh trace id per request", () => {
    expect(traceparent()).not.toBe(traceparent());
  });
});
