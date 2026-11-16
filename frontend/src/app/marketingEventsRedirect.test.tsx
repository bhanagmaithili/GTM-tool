import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { EventRedirect } from "./redirects";

function Where() {
  return <p>{useLocation().pathname}</p>;
}

describe("a Marketing-style event path", () => {
  it("lands on the shared Events page instead of a dead end", () => {
    render(
      <MemoryRouter initialEntries={["/marketing/events/abc"]}>
        <Routes>
          <Route path="marketing/events/:id" element={<EventRedirect />} />
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("/events/abc")).toBeInTheDocument();
  });
});
