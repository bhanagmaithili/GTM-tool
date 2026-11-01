import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { Meeting } from "@/shared/api/generated/model";
import { MeetingsToLink } from "./MeetingsToLink";

const meeting = { id: "m1", title: "Acme intro", at: "2026-11-03T15:00:00Z", status: "scheduled", account: null, deal: null } as unknown as Meeting;
const show = (canAct: boolean) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <MeetingsToLink meetings={[meeting]} now={new Date("2026-11-02T15:00:00Z")} canAct={canAct} />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("meetings to link", () => {
  it("asks to link it or ignore it, and doesn't ask what happened", () => {
    show(true);
    expect(screen.getByRole("link", { name: /Link account/ }).getAttribute("href")).toBe("/meetings/m1?link=1");
    expect(screen.getByRole("button", { name: /Ignore/ })).toBeInTheDocument();
    expect(screen.queryByText(/Held/)).toBeNull();
  });

  it("only shows it to someone viewing another person's day", () => {
    show(false);
    expect(screen.getByText("Acme intro")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Link account/ })).toBeNull();
  });
});
