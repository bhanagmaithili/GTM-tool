import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AskOutcomes } from "./AskOutcomes";

const api = vi.hoisted(() => ({ fetch: vi.fn(), csv: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));
vi.mock("@/shared/lib/csv", () => ({ downloadCsv: api.csv, datedFilename: (n: string) => `${n}.csv` }));

const counts = (asked: number, over = {}) => ({ asked, answered: 2, agreed: 1, published: 1, declined: 1, no_response: 0, still_open: asked - 2, ...over });
const report = { since: "2026-06-01", until: "2026-11-17", totals: counts(3), months: [{ month: "2026-11-01", ...counts(3) }], clients: [{ account: { id: "a1", name: "Encore Co" }, last_asked_on: "2026-11-02", ...counts(3) }] };

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <AskOutcomes />
    </QueryClientProvider>,
  );
}

describe("AskOutcomes", () => {
  beforeEach(() => {
    api.fetch.mockReset();
    api.csv.mockReset();
  });

  it("shows each month and each client, and downloads the server's CSV without its byte-order mark", async () => {
    api.fetch.mockImplementation(async (url: string) => (url.endsWith("/export") ? "﻿Month,Client\r\n2026-11,Encore Co\r\n" : report));
    show();
    expect(await screen.findByText("Encore Co")).toBeInTheDocument();
    expect(screen.getByText("Nov 2026")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Download CSV" }));
    expect(api.csv).toHaveBeenCalledWith("review-ask-outcomes.csv", "Month,Client\r\n2026-11,Encore Co\r\n");
  });

  it("says so when there were no review asks", async () => {
    api.fetch.mockResolvedValue({ ...report, totals: counts(0), months: [], clients: [] });
    show();
    expect(await screen.findByText("No review asks in the last six months.")).toBeInTheDocument();
  });
});
