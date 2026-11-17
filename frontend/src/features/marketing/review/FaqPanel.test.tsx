import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { FaqPanel } from "./FaqPanel";

const piece = (extra: object, kind = "article") => ({ id: "p1", kind, events: [], ...extra }) as unknown as ContentPieceDetail;

describe("FaqPanel", () => {
  it("lists the questions and answers of an article", () => {
    render(<FaqPanel piece={piece({ faq_items: [{ question: "How long?", answer: "Six weeks." }, { question: "Who pays?", answer: "Nobody extra." }] })} />);
    expect(screen.getByRole("region", { name: "FAQ for the website" })).toBeInTheDocument();
    expect(screen.getByText("How long?")).toBeInTheDocument();
    expect(screen.getByText("Nobody extra.")).toBeInTheDocument();
  });

  it("shows nothing for an article with no FAQ or for another kind", () => {
    const { container, rerender } = render(<FaqPanel piece={piece({ faq_items: [] })} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<FaqPanel piece={piece({ faq_items: [{ question: "q?", answer: "a" }] }, "post")} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<FaqPanel piece={piece({})} />);
    expect(container).toBeEmptyDOMElement();
  });
});
