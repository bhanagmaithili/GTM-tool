import { afterEach, describe, expect, it, vi } from "vitest";
import { copyText, plainText, stripUtmToken } from "./copyText";

afterEach(() => vi.restoreAllMocks());

describe("copy never carries the link placeholder", () => {
  it("copyText strips the token and the space before it", async () => {
    const write = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText: write } });
    expect(await copyText("Read more {UTM_LINK}")).toBe(true);
    expect(write).toHaveBeenCalledWith("Read more");
  });
  it("plainText strips it too", () => {
    expect(plainText("**Hi** there {UTM_LINK}\nBye")).toBe("Hi there\nBye");
  });
  it("text without a token is unchanged", async () => {
    const write = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText: write } });
    await copyText("Plain words, a {brace} stays.");
    expect(write).toHaveBeenCalledWith("Plain words, a {brace} stays.");
    expect(stripUtmToken("a b")).toBe("a b");
  });
});
