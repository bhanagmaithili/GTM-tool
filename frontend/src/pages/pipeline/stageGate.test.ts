import { expect, it } from "vitest";

import { mergeGateUseCases } from "./stageGate";

it("keeps the deal's existing use cases the rep left picked", () => {
  expect(mergeGateUseCases(["Presales", "Workflow Automation"], ["Presales"], ["Presales"]))
    .toEqual(["Presales", "Workflow Automation"]);
});

it("honours a use case the rep removed from the pre-filled picker", () => {
  expect(mergeGateUseCases(["Workflow Automation"], ["Presales", "Workflow Automation"], ["Presales"]))
    .toEqual(["Workflow Automation"]);
});

it("keeps a use case someone else added while the modal was open", () => {
  expect(mergeGateUseCases(["Presales"], ["Presales", "Product Agent Studio"], ["Presales"]))
    .toEqual(["Presales", "Product Agent Studio"]);
});
