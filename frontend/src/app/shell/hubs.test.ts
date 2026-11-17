import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { FINANCE_HUB, MARKETING_HUBS, hubFor, pageExists, tabActive, tabPath, tabsHere } from "./hubs";
import { navFor } from "./nav";
import { marketingRedirect } from "./marketingFence";

const appSource = readFileSync(resolve(__dirname, "../../App.tsx"), "utf8");
const routePaths = [...appSource.matchAll(/<Route\s+path="([^"]+)"/g), ...appSource.matchAll(/\n\s+path="([^"]+)"/g)].map((match) => `/${match[1]}`);
const hasRoute = (to: string) => routePaths.some((path) => path === to || (path.includes(":") && new RegExp(`^${path.replace(/:[^/]+/g, "[^/]+")}$`).test(to)));

const redirects = [...appSource.matchAll(/<Navigate to="([^"]+)"/g)].map((match) => match[1]);

describe("Marketing hubs", () => {
  it("never show a tab or item that a marketing person is bounced from: every one passes the Marketing fence", () => {
    const paths = [...MARKETING_HUBS, FINANCE_HUB].flatMap((hub) => tabsHere(hub).flatMap((tab) => [tab.to, ...(tab.also ?? [])]));
    const items = navFor(() => true, "marketing").flatMap((group) => group.items.flatMap((item) => [item.to, ...(item.also ?? [])]));
    for (const path of [...paths, ...items]) expect(marketingRedirect(path), `${path} is redirected for a marketing person`).toBeNull();
  });


  it("send every redirect to an address that has a Route", () => {
    for (const to of redirects) expect(hasRoute(to) || hasRoute(to.replace(/\/[^/]*$/, "/:tab")) || /^\/settings/.test(to), `${to} has no <Route>`).toBe(true);
    expect(redirects).toContain("/marketing/replies");
  });

  it("keep Replies and Community in the Leads strip whatever their feeds hold, and Replies answers its old addresses", () => {
    const leads = MARKETING_HUBS.find((hub) => hub.key === "leads")!;
    expect(tabsHere(leads).map((tab) => tab.label)).toEqual(["Inbox", "Replies", "Community"]);
    expect(hubFor("/marketing/newsletter-replies")?.key).toBe("leads");
  });

  it("never link a page this build has no route for", () => {
    const links = [...MARKETING_HUBS, FINANCE_HUB].flatMap((hub) => tabsHere(hub).map((tab) => tabPath(tab.to)));
    for (const to of links) expect(hasRoute(to), `${to} has no <Route> in App.tsx`).toBe(true);
    for (const to of navFor(() => true, "marketing").flatMap((group) => group.items.map((item) => item.to))) expect(hasRoute(to), `${to} has no <Route>`).toBe(true);
  });

  it("show a tab for a page that is not on main yet only once its file exists", () => {
    expect(pageExists(undefined)).toBe(true);
    expect(pageExists("nowhere/NoSuchPage")).toBe(false);
    const plan = MARKETING_HUBS.find((hub) => hub.key === "plan")!;
    expect(tabsHere(plan).map((tab) => tab.label)).toContain("Calendar");
    for (const tab of plan.tabs.filter((tab) => tab.page)) expect(tabsHere(plan).some((shown) => shown.to === tab.to)).toBe(pageExists(tab.page));
  });

  it("find the hub of a page by its longest path, and none for a one-page item", () => {
    expect(hubFor("/marketing/permissions")?.key).toBe("customers");
    expect(hubFor("/marketing/my-day")?.key).toBe("my-day");
    expect(hubFor("/events/spend")?.key).toBe("events");
    expect(hubFor("/events/12000000-0000-4000-8000-000000000301")?.key).toBe("events");
    expect(hubFor("/marketing/sequences")).toBeNull();
    expect(hubFor("/marketing")).toBeNull();
    expect(hubFor("/deals")).toBeNull();
  });

  it("puts Competitor claims under Plan, which it feeds, and not under Customers & advocacy", () => {
    const labels = (key: string) => MARKETING_HUBS.find((hub) => hub.key === key)!.tabs.map((tab) => tab.label);
    expect(labels("plan")).toContain("Competitor claims");
    expect(labels("customers")).not.toContain("Competitor claims");
    expect(hubFor("/marketing/competitor-claims")?.key).toBe("plan");
  });

  it("gives each kind of person the menu their capabilities earn", () => {
    const menu = (...caps: string[]) => navFor((capability) => caps.includes(capability), "marketing").flatMap((group) => group.items.map((item) => item.label));
    // Events people: the Events item (its Booth capture and Spend are tabs), no Control panel, no Finance group.
    expect(menu("manage_events", "work_event_leads")).toEqual(expect.arrayContaining(["My day", "Events", "Leads"]));
    expect(menu("manage_events", "work_event_leads")).not.toContain("Control panel");
    expect(menu("manage_events", "work_event_leads")).not.toContain("Approvals");
    // Content and ABM people with no special capability: everything that has no gate, nothing that does.
    expect(menu()).toEqual(["My day", "Plan", "Sequences", "Review & send", "Leads", "Events", "ABM", "Customers & advocacy", "Funnel & pipeline"]);
    // Marketing admins and admins: the Control panel too; Finance capability: the Finance group.
    expect(menu("marketing_admin")).toContain("Control panel");
    expect(menu("view_event_finance")).toEqual(expect.arrayContaining(["Approvals", "Event spend"]));
  });

  it("has a My day strip of My day, Upcoming, Done, Team, with no Tasks tab; Team is for leaders", () => {
    const myDay = MARKETING_HUBS.find((hub) => hub.key === "my-day")!;
    expect(myDay.tabs.map((tab) => tab.label)).toEqual(["My day", "Upcoming", "Done", "Team"]);
    expect(myDay.tabs.filter((tab) => tab.leader).map((tab) => tab.label)).toEqual(["Team"]);
    expect(MARKETING_HUBS.flatMap((hub) => hub.tabs.map((tab) => tab.label))).not.toContain("Tasks");
    expect(hasRoute("/marketing/tasks")).toBe(true); // the old URL stays, as a redirect
    expect(navFor(() => true, "marketing").flatMap((group) => group.items.map((item) => item.label))).not.toContain("Tasks");
  });

  it("lights the My day tab named in ?tab=, My day for none or an unknown one", () => {
    const tabs = MARKETING_HUBS.find((hub) => hub.key === "my-day")!.tabs;
    const lit = (search: string, shown = tabs) => shown.filter((tab) => tabActive(tab, "/marketing/my-day", search, shown)).map((tab) => tab.label);
    expect(lit("")).toEqual(["My day"]);
    expect(lit("?tab=upcoming")).toEqual(["Upcoming"]);
    expect(lit("?tab=done&task=t1")).toEqual(["Done"]);
    expect(lit("?tab=team")).toEqual(["Team"]);
    expect(lit("?tab=team", tabs.filter((tab) => !tab.leader))).toEqual(["My day"]); // Team falls back to My day for everyone else
    expect(tabActive(tabs[0], "/marketing/sequences", "", tabs)).toBe(false);
  });
});
