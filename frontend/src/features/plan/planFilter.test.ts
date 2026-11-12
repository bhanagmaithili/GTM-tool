import { describe, expect, it } from "vitest";

import { dealsLink, describePlanFilter, DEAL_LISTS, meetingsLink, planQuery, readPlanFilter, writePlanFilter } from "./planFilter";

describe("a Quota figure's link", () => {
  it("round-trips through the address and the list endpoints' query", () => {
    const url = new URL(meetingsLink("qualified", "u1", "quarter"), "https://crm.test");
    const filter = readPlanFilter(url.searchParams);
    expect(filter).toEqual({ plan: "qualified", user: "u1", period: "quarter", on: "" });
    expect(planQuery(filter)).toEqual({ plan: "qualified", plan_user: "u1", plan_period: "quarter" });
    expect(url.searchParams.get("scope")).toBe("team");
    expect(url.searchParams.get("view")).toBe("past");
  });

  it("opens deals across the team, as a table, and leaves the user out for the team's own queue", () => {
    const deals = new URL(dealsLink("won", "u1", "quarter"), "https://crm.test").searchParams;
    expect([deals.get("mine"), deals.get("view"), deals.get("plan")]).toEqual(["0", "table", "won"]);
    expect(new URL(meetingsLink("waiting_all", "", "month"), "https://crm.test").searchParams.has("plan_user")).toBe(false);
  });

  it("clears every plan parameter and says what the list is", () => {
    const params = writePlanFilter(new URLSearchParams("plan=won&plan_user=u1&plan_period=quarter&q=x"), null);
    expect(params.toString()).toBe("q=x");
    expect(describePlanFilter({ plan: "won", user: "u1", period: "quarter", on: "" }, DEAL_LISTS, "Ada")).toBe("Deals won that count toward quota · Ada · this quarter");
  });
});
