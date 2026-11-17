import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { StageNote, webLink } from "./StageNote";

const piece = (extra: Record<string, unknown>) => ({ id: "p1", kind: "video", stage: 1, link: null, ...extra }) as never;

describe("StageNote", () => {
  it("says a video is in its script stage", () => {
    render(<StageNote piece={piece({})} />);
    expect(screen.getByText("Stage 1 of 2: the script")).toBeInTheDocument();
  });

  it("asks for the final file's link in stage two and then shows it", () => {
    const view = render(<StageNote piece={piece({ stage: 2 })} />);
    expect(screen.getByText("Stage 2 of 2: the final file")).toBeInTheDocument();
    expect(screen.getByText(/Add the final file's link/)).toBeInTheDocument();
    view.unmount();
    render(<StageNote piece={piece({ stage: 2, link: "https://drive.example/final.mp4" })} />);
    expect(screen.getByRole("link", { name: "Open the final file" })).toHaveAttribute("href", "https://drive.example/final.mp4");
  });

  it("shows nothing for another kind, and never opens a link that is not http(s)", () => {
    const { container } = render(<StageNote piece={piece({ kind: "post" })} />);
    expect(container).toBeEmptyDOMElement();
    expect(webLink("javascript:alert(1)")).toBeNull();
    expect(webLink("https://a.example/x")).toBe("https://a.example/x");
    render(<StageNote piece={piece({ stage: 2, link: "javascript:alert(1)" })} />);
    expect(screen.queryByRole("link")).toBeNull();
  });
});
