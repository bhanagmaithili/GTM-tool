import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/shared/api/http";
import { AssetMetrics, pick } from "./AssetMetrics";
import { MetricsUpload } from "./MetricsUpload";

const state = vi.hoisted(() => ({
  summary: {} as Record<string, unknown>,
  choices: {} as Record<string, unknown>,
  uploads: [] as { file: File; preview: boolean; weekStart?: string }[],
  upload: { isPending: false } as Record<string, unknown>,
  inbound: vi.fn(),
  weekly: vi.fn(),
}));
vi.mock("./metricsApi", () => ({
  useMetricsSummary: () => state.summary,
  useAssetChoices: () => state.choices,
  useUploadMetrics: () => ({
    ...state.upload,
    mutate: (args: { file: File; preview: boolean; weekStart?: string }, opts: { onSuccess: (r: unknown) => void }) => {
      state.uploads.push(args);
      opts.onSuccess({
        id: args.preview ? null : "u1",
        source: "search_console",
        file_name: args.file.name,
        rows_total: 3,
        matched: 2,
        unmatched: [{ line: 4, url: "https://beacon.li/nope", reason: "No asset has this address.", kind: "unmatched" }],
        weeks: ["2026-11-09"],
        metrics_written: 8,
        preview: args.preview,
      });
    },
  }),
  useWriteMetrics: () => ({ weekly: { mutate: state.weekly, isPending: false }, inbound: { mutate: state.inbound, isPending: false } }),
}));

const metrics = [
  { source: "search_console", metric: "clicks", value: "1200" },
  { source: "manual", metric: "inbound_messages", value: "5" },
];
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);

describe("AssetMetrics", () => {
  beforeEach(() => {
    state.uploads = [];
    vi.clearAllMocks();
    state.summary = { isError: false, data: { weeks: [], assets: [{ asset_id: "a1", asset_key: "big-book", title: "Big Book", metrics }], authors: [] } };
    state.choices = { data: [{ id: "a1", title: "Big Book" }, { id: "a2", title: "No numbers yet" }] };
  });

  it("shows the last weeks per asset and a dash where there is nothing", () => {
    wrap(<AssetMetrics />);
    expect(screen.getByText("Big Book")).toBeInTheDocument();
    expect(screen.getByText("1,200")).toBeInTheDocument();
    expect(pick(metrics, "linkedin", "reactions")).toBe("-");
  });

  it("shows nothing for a role the server refuses", () => {
    state.summary = { isError: true, error: new ApiError(403, "Not allowed") };
    const { container } = wrap(<AssetMetrics />);
    expect(container).toBeEmptyDOMElement();
  });

  it("logs inbound messages from the row", () => {
    wrap(<AssetMetrics />);
    fireEvent.click(screen.getAllByText("Add numbers")[0]);
    fireEvent.change(screen.getByLabelText("Messages"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("Note"), { target: { value: "one DM" } });
    fireEvent.click(screen.getByText("Log"));
    expect(state.inbound).toHaveBeenCalledWith({ count: 3, note: "one DM" }, expect.anything());
  });
});

describe("MetricsUpload", () => {
  it("previews the file first, lists rows that match no asset, and saves only on the button", () => {
    wrap(<MetricsUpload />);
    const file = new File(["Page,Clicks\n"], "pages.csv", { type: "text/csv" });
    fireEvent.change(screen.getByLabelText("Metrics file"), { target: { files: [file] } });
    expect(state.uploads).toHaveLength(1);
    expect(state.uploads[0].preview).toBe(true);
    expect(screen.getByText(/2 of 3 rows match an asset/)).toBeInTheDocument();
    expect(screen.getByText(/Line 4 \(https:\/\/beacon.li\/nope\): No asset has this address\./)).toBeInTheDocument();
    fireEvent.click(screen.getByText("Save these numbers"));
    expect(state.uploads[1].preview).toBe(false);
  });
});
