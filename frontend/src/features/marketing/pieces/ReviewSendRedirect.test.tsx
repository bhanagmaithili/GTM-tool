import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { ContentPiecesRedirect, PublishRedirect, ResearchRedirect } from "./redirects";
import ReviewSendRedirect, { targetFor } from "./ReviewSendRedirect";

const h = vi.hoisted(() => ({ piece: { isLoading: false, data: undefined as undefined | { status: string } } }));
vi.mock("@/shared/api/generated/content/content", () => ({ useGetContentPiece: () => h.piece }));

const Where = () => { const l = useLocation(); return <p data-testid="where">{l.pathname}{l.search}</p>; };
const go = (entry: string) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[entry]}><Routes><Route path="/marketing/review-send" element={<ReviewSendRedirect />} /><Route path="*" element={<Where />} /></Routes></MemoryRouter></QueryClientProvider>);

describe("the old review-send address redirects by the action the piece needs", () => {
  it("an approved piece goes to Publish, anything else to its piece page, and no piece to the Review tab", () => {
    expect(targetFor("p1", "approved")).toBe("/marketing/pieces?tab=ready&piece=p1");
    for (const status of ["draft", "sent_back", "in_review", undefined]) expect(targetFor("p1", status)).toBe("/marketing/pieces?tab=review&piece=p1");
    expect(targetFor("p1", "posted")).toBe("/marketing/pieces?tab=published&piece=p1");
    expect(targetFor("p1", "in_review", false)).toBe("/marketing/pieces?tab=pending&piece=p1"); // with another reviewer
    expect(targetFor("p1", "in_review", true)).toBe("/marketing/pieces?tab=review&piece=p1"); // the reviewer acts on its page
    expect(targetFor(null)).toBe("/marketing/pieces?tab=review");
  });

  it("follows the link: ?piece=ID lands where its status says; no ?piece lands on the Review tab", () => {
    h.piece = { isLoading: false, data: { status: "approved" } };
    const first = go("/marketing/review-send?piece=p7");
    expect(screen.getByTestId("where").textContent).toBe("/marketing/pieces?tab=ready&piece=p7");
    first.unmount();
    h.piece = { isLoading: false, data: { status: "in_review" } };
    const second = go("/marketing/review-send?piece=p8&scope=approving");
    expect(screen.getByTestId("where").textContent).toBe("/marketing/pieces?tab=review&piece=p8");
    second.unmount();
    go("/marketing/review-send");
    expect(screen.getByTestId("where").textContent).toBe("/marketing/pieces?tab=review");
  });

  it("a piece that cannot be read still opens through the Review tab (its page says why)", () => {
    h.piece = { isLoading: false, data: undefined };
    go("/marketing/review-send?piece=gone");
    expect(screen.getByTestId("where").textContent).toBe("/marketing/pieces?tab=review&piece=gone");
  });
});

describe("the addresses that moved into the two Content pages", () => {
  const at = (entry: string, path: string, element: React.ReactElement) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[entry]}><Routes><Route path={path} element={element} /><Route path="*" element={<Where />} /></Routes></MemoryRouter></QueryClientProvider>);
  it("content/pieces keeps ?tab= and ?piece=; publish goes to the Ready to publish tab keeping ?piece=; content/research goes to the Research tab keeping ?slot=", () => {
    const a = at("/marketing/content/pieces?tab=published", "/marketing/content/pieces", <ContentPiecesRedirect />);
    expect(screen.getByTestId("where").textContent).toBe("/marketing/pieces?tab=published");
    a.unmount();
    const b = at("/marketing/publish?piece=p5", "/marketing/publish", <PublishRedirect />);
    expect(screen.getByTestId("where").textContent).toBe("/marketing/pieces?tab=ready&piece=p5");
    b.unmount();
    const c = at("/marketing/publish", "/marketing/publish", <PublishRedirect />);
    expect(screen.getByTestId("where").textContent).toBe("/marketing/pieces?tab=ready");
    c.unmount();
    at("/marketing/content/research?slot=s2", "/marketing/content/research", <ResearchRedirect />);
    expect(screen.getByTestId("where").textContent).toBe("/marketing/content/plan?tab=research&slot=s2");
  });
});
