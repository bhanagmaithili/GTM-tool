import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import AiAnswersPage from "./AiAnswersPage";
import SiteAuditPage from "./SiteAuditPage";
import { aiAnswers, show, signedIn, siteAudit, stubApi } from "./testKit";

afterEach(() => {
  vi.restoreAllMocks();
  signedIn.as = "admin";
});
const WORDS = "Only a marketing admin can run this";
const button = async (name: string) => (await screen.findByRole("button", { name })) as HTMLButtonElement;

describe("Run now is for marketing admins", () => {
  it.each([["monitor", <AiAnswersPage key="a" />, "Run the monitor now", aiAnswers()], ["audit", <SiteAuditPage key="s" />, "Run the audit now", siteAudit()]])("%s: a member sees it disabled with the plain words; an admin can press it", async (_n, page, name, data) => {
    signedIn.as = "member";
    stubApi(data);
    const { unmount } = show(page);
    await screen.findByText(WORDS);
    expect((await button(name)).disabled).toBe(true);
    unmount();
    vi.restoreAllMocks();
    signedIn.as = "admin";
    stubApi(data);
    show(page);
    expect((await button(name)).disabled).toBe(false);
    expect(screen.queryByText(WORDS)).toBeNull();
  });
  it("when the page cannot tell who is signed in, the button stays as it was (enabled)", async () => {
    signedIn.as = "unknown";
    stubApi(aiAnswers());
    show(<AiAnswersPage />);
    expect((await button("Run the monitor now")).disabled).toBe(false);
    expect(screen.queryByText(WORDS)).toBeNull();
  });
});

describe("a banner kind the screen does not know still shows its words", () => {
  it("AI answers: kind 'critical' renders the text", async () => {
    stubApi(aiAnswers({ banner: { kind: "critical" as never, text: "A banner kind this screen has never seen." } }));
    show(<AiAnswersPage />);
    expect(await screen.findByText("A banner kind this screen has never seen.")).toBeTruthy();
  });
});
