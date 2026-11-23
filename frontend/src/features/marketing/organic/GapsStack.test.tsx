import { screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import AiAnswersPage from "./AiAnswersPage";
import { aiAnswers, show, stubApi } from "./testKit";

afterEach(() => vi.restoreAllMocks());

it("the gaps table is stacked cards under 640px and a table from sm up, with Add to Plan and Ignore in the same rows", async () => {
  stubApi(aiAnswers({ gaps: [{ id: "g1", prompt: "How do I speed it up?", engine: "ChatGPT", cited_instead: ["A"], seen_weeks: 2, status: "open" }] }));
  show(<AiAnswersPage />);
  const table = (await screen.findByText("How do I speed it up?")).closest("table")!;
  expect(table.className).toContain("sm:table");
  expect(table.querySelector("thead")!.className).toContain("hidden");
  expect([...table.querySelectorAll("tbody td")].map((td) => td.getAttribute("data-label"))).toEqual(["Question", "Engine", "Cited instead", "Seen", "Status", ""]);
  expect(screen.getByRole("button", { name: "Add to Plan" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Ignore" })).toBeTruthy();
});
