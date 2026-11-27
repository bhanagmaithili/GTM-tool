import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { BriefCheckPanel, type BriefCheckView } from "./BriefCheckPanel";

const h = vi.hoisted(() => ({ result: null as unknown }));
vi.mock("@/shared/api/http", () => ({ apiFetch: vi.fn(async () => h.result) }));

const piece = { id: "p1", title: "A post", body: "Text" } as unknown as ContentPieceDetail;
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><BriefCheckPanel piece={piece} /></QueryClientProvider>);

describe("BriefCheckPanel", () => {
  beforeEach(() => { h.result = null; });
  it("lists each check with its status and words, says nothing is blocked, and keeps the Keyword Inclusion Guide one click away", async () => {
    h.result = { has_brief: true, summary: "2 of 3 checks met the brief.", guide: ["The first keyword in the brief's set is the primary keyword."], rows: [
      { key: "length", label: "Length", status: "pass", detail: "1,240 characters; the allowed range is 800 to 6,000." },
      { key: "primary", label: "Primary keyword", status: "warn", detail: "“go-live” is missing from a subheading." },
      { key: "cta", label: "Call to action", status: "na", detail: "The brief names no call to action." }] } satisfies BriefCheckView;
    show();
    expect(await screen.findByText(/2 of 3 checks met the brief/)).toBeTruthy();
    expect(screen.getByText(/Warnings only: nothing is blocked/)).toBeTruthy();
    expect(screen.getByText("Met")).toBeTruthy();
    expect(screen.getByText("Check")).toBeTruthy();
    expect(screen.getByText("“go-live” is missing from a subheading.")).toBeTruthy();
    expect(screen.getByText("Keyword Inclusion Guide")).toBeTruthy();
    expect(screen.getByText(/primary keyword\./)).toBeTruthy();
  });
  it("shows only the one-line reason when there is nothing to check, and nothing while loading", async () => {
    h.result = { has_brief: false, summary: "This piece was not made from a Plan slot, so there is no brief to check it against.", rows: [], guide: [] };
    const shown = show();
    expect(await screen.findByText(/not made from a Plan slot/)).toBeTruthy();
    expect(screen.queryByLabelText("Brief check")).toBeNull();
    shown.unmount();
  });
});
