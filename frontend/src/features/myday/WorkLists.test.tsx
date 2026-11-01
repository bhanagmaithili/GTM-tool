import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { Reply } from "@/shared/api/generated/model";
import { Replies } from "./WorkLists";

const reply = (over: Partial<Reply>): Reply => ({
  activity_id: "a1",
  prospect: { id: "p1", name: "Dana Lee", title: null, account: null, phone: null, email: "dana@acme.example", linkedin_url: null, timezone: null, status: null, sequence_status: null, linkedin_status: null, last_disposition: null },
  subject: "Re: Hello",
  snippet: "Tell me more",
  at: "2026-11-01T10:00:00Z",
  category: null,
  summary: null,
  on_review_send: false,
  ...over,
});

function show(item: Reply) {
  render(
    <MemoryRouter>
      <Replies replies={[item]} now={new Date("2026-11-01T12:00:00Z")} onCall={() => undefined} />
    </MemoryRouter>,
  );
}

describe("Replies waiting on you", () => {
  it("shows the Reply Agent's reading and sends you to Review & send, not a blank email", () => {
    show(reply({ category: "Interested", summary: "Wants pricing", on_review_send: true }));
    expect(screen.getByText("Interested")).toBeTruthy();
    expect(screen.getByText("Wants pricing")).toBeTruthy();
    expect(screen.queryByText("Tell me more")).toBeNull();
    expect(screen.getByRole("link", { name: /Open Review & send/ }).getAttribute("href")).toBe("/review-send");
    expect(screen.queryByRole("link", { name: /^Reply$/ })).toBeNull();
  });

  it("keeps the email link for a reply with nothing waiting on Review & send", () => {
    show(reply({}));
    expect(screen.getByText("Tell me more")).toBeTruthy();
    expect(screen.getByRole("link", { name: /^Reply$/ }).getAttribute("href")).toContain("dana%40acme.example");
    expect(screen.queryByRole("link", { name: /Open Review & send/ })).toBeNull();
  });
});
