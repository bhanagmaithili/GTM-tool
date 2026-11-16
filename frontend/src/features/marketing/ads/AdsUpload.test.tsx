import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/shared/api/http";
import { AdsUpload, spendLines } from "./AdsUpload";

const state = vi.hoisted(() => ({ list: {} as Record<string, unknown>, detail: {} as Record<string, unknown>, uploads: [] as File[] }));
vi.mock("./adsApi", () => ({
  useAdExports: () => state.list,
  useAdExport: () => state.detail,
  useUploadAdExport: () => ({ isPending: false, mutate: (file: File) => state.uploads.push(file) }),
}));

const totals = { by_currency: { USD: { spend: "1484.75", impressions: 129000, clicks: 945, conversions: 12 }, GBP: { spend: "100", impressions: 5000, clicks: 50, conversions: 1 } }, errors: [{ line: 5, reason: "'lots' is not a number" }] };
const item = { id: "e1", platform: "linkedin", period_from: "2026-10-01", period_to: "2026-10-30", file_name: "li.csv", status: "stored", totals, created_at: "2026-11-01T00:00:00Z", has_review: false };

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AdsUpload />
    </QueryClientProvider>,
  );
}

describe("AdsUpload", () => {
  beforeEach(() => {
    state.uploads = [];
    state.detail = { data: undefined };
  });

  it("lists exports with the period, platform and spend, one line per currency", () => {
    state.list = { isError: false, data: [item] };
    show();
    expect(screen.getByText("LinkedIn")).toBeInTheDocument();
    expect(screen.getByText("USD 1,484.75")).toBeInTheDocument();
    expect(screen.getByText("GBP 100.00")).toBeInTheDocument();
    expect(spendLines(totals)).toHaveLength(2);
  });

  it("shows the result card with the rows that could not be read, by line", () => {
    state.list = { isError: false, data: [item] };
    state.detail = { data: { ...item, review: null } };
    show();
    expect(screen.getByText(/Line 5: 'lots' is not a number/)).toBeInTheDocument();
    expect(screen.getByText("Review not started for this export.")).toBeInTheDocument();
  });

  it("sends the chosen file", () => {
    state.list = { isError: false, data: [] };
    show();
    expect(screen.getByText("No ads exports yet")).toBeInTheDocument();
    const file = new File(["a"], "x.csv", { type: "text/csv" });
    fireEvent.change(screen.getByLabelText("Ads export file"), { target: { files: [file] } });
    expect(state.uploads).toEqual([file]);
  });

  it("shows nothing at all when the server says this role may not use it", () => {
    state.list = { isError: true, error: new ApiError(403, "Forbidden"), data: undefined };
    show();
    expect(screen.queryByText("Ads exports")).not.toBeInTheDocument();
  });
});
