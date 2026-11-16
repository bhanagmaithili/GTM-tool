import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MeasureCard as Card } from "@/shared/api/generated/model";
import { MeasureCard } from "./MeasureCard";

const api = vi.hoisted(() => ({ card: vi.fn() }));
vi.mock("@/shared/api/generated/content/content", () => ({ useGetContentPieceMeasure: () => ({ data: api.card(), isLoading: false, error: null }) }));

const base: Card = { piece_id: "p1", state: "ready", message: null, posted_at: "2026-11-02T05:00:00", window_from: "2026-11-02", window_to: "2026-11-16", source: "Search Console upload", metrics: [], site: [] };

describe("MeasureCard", () => {
  beforeEach(() => api.card.mockReset());

  it("shows an uploaded number and says 'No data yet' for one nobody uploaded, never a zero", () => {
    api.card.mockReturnValue({
      ...base,
      metrics: [
        { metric: "clicks", label: "Clicks", value: "1250.0000", weeks: 2, note: null },
        { metric: "impressions", label: "Impressions", value: null, weeks: 0, note: "No data yet: upload this week's file on Assets." },
      ],
      site: [{ key: "search_console_clicks", label: "Site clicks (Search Console)", value: "5000.0000", as_of: "2026-11-15", source: "Search Console", target: "6000.0000", piece_share: "25.0", note: null }],
    });
    render(<MeasureCard pieceId="p1" />);
    expect(screen.getByText("1,250")).toBeInTheDocument();
    expect(screen.getByText(/No data yet: upload this week's file/)).toBeInTheDocument();
    expect(screen.queryByText("0")).not.toBeInTheDocument();
    expect(screen.getByText(/this piece is 25% of it/)).toBeInTheDocument();
    expect(screen.getByText(/target 6,000/)).toBeInTheDocument();
  });

  it("explains a piece that is not measured yet instead of showing numbers", () => {
    api.card.mockReturnValue({ ...base, state: "no_asset", message: "This piece has no asset yet, so there is nothing to match numbers to. Mark it as posted with its address." });
    render(<MeasureCard pieceId="p1" />);
    expect(screen.getByText(/no asset yet/)).toBeInTheDocument();
    expect(screen.queryByText("Clicks")).not.toBeInTheDocument();
  });
});
