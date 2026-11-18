import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DraftTabs } from "./DraftTabs";
import { dropRouteLinks, isRouteName } from "./routeLinks";

const BODY = JSON.stringify({
  h1: "Blog", answer_first: "A short answer.",
  sections: [{ h2: "Next", body_md: "Interested in seeing Beacon? [Request a demo](/demo_request). Confirm the migration plan first. Read the [guide](https://www.beacon.li/guide)." }],
  faq: [{ q: "How?", a: "Just [request a demo](#demo_request) today." }],
  cta_blocks: [{ position: "End of page", text: "Request a demo to see how Beacon fits.", route: "/demo_request" }],
});

describe("a link to a route name", () => {
  it("is read in every spelling and nothing else is", () => {
    for (const target of ["/demo_request", "demo_request", "#demo_request", "/Demo_Request/", "/demo_request?utm=x", "/demo-request", " /demo_request ", "<demo_request>"]) expect(isRouteName(target), target).toBe(true);
    for (const target of ["https://www.beacon.li/demo_request", "/pricing", "https://www.beacon.li/contact-us", "", "demo_request_guide"]) expect(isRouteName(target), target).toBe(false);
  });

  it("goes and the words stay; any other link is left exactly as it was", () => {
    expect(dropRouteLinks("See [Request a demo](/demo_request) now.")).toBe("See Request a demo now.");
    expect(dropRouteLinks('See <a href="#demo_request">Request a demo</a> now.')).toBe("See Request a demo now.");
    for (const keep of ["A [guide](https://www.beacon.li/guide) stays.", "A [page](/pricing) stays.", "Plain demo_request word", ""]) expect(dropRouteLinks(keep)).toBe(keep);
  });

  it("is not drawn in the Preview as a link that goes nowhere: not in a section, a question, or a call to action", () => {
    render(<DraftTabs kind="article" value={BODY} onChange={() => undefined} canEdit={false} />);
    const page = screen.getByLabelText("Draft preview");
    expect(page).toHaveTextContent("Interested in seeing Beacon? Request a demo. Confirm the migration plan first.");
    expect(page).toHaveTextContent("Just request a demo today.");
    expect(page).not.toHaveTextContent("demo_request");
    expect(page.querySelector('a[href*="demo_request"]')).toBeNull();
    expect(screen.getByRole("link", { name: "guide" })).toHaveAttribute("href", "https://www.beacon.li/guide"); // a real link stays
    expect(screen.getByLabelText("Call to action")).toHaveTextContent("Request a demo to see how Beacon fits."); // words only, no link
    expect(screen.getByLabelText("Call to action").querySelector("a")).toBeNull();
  });
});

describe("a link with a title", () => {
  const TITLED = '[Rocketlane vs X guide](https://www.beacon.li/blog/some-post "asset_id: 1234abcd")';

  it("is drawn as the plain link: the title is dropped, the words and the address stay", () => {
    expect(dropRouteLinks(`Read ${TITLED} first.`)).toBe("Read [Rocketlane vs X guide](https://www.beacon.li/blog/some-post) first.");
    expect(dropRouteLinks("Read [a](/pricing 'asset_id: 9') now.")).toBe("Read [a](/pricing) now.");
    expect(dropRouteLinks('See [Request a demo](/demo_request "asset_id: 7") now.')).toBe("See Request a demo now.");
  });

  it("never shows the title in the Preview, in a section, a question or a call to action", () => {
    const body = JSON.stringify({
      h1: "Blog", answer_first: `Start with ${TITLED}.`,
      sections: [{ h2: "Next", body_md: `Also read ${TITLED}.` }],
      faq: [{ q: "Where?", a: `In ${TITLED}.` }],
    });
    render(<DraftTabs kind="article" value={body} onChange={() => undefined} canEdit={false} />);
    const page = screen.getByLabelText("Draft preview");
    expect(page).not.toHaveTextContent("asset_id");
    expect(page).not.toHaveTextContent("](");
    expect(screen.getAllByRole("link", { name: "Rocketlane vs X guide" }).length).toBeGreaterThanOrEqual(3);
  });
});
