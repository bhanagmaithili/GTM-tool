import { describe, expect, it } from "vitest";

import { imagesAsWords, plainText } from "./copyText";

const ID = "11111111-2222-3333-4444-555555555555";
const files = [{ id: ID, name: "cover.png" }];

describe("an image in copied or plain text", () => {
  it("a piece's own file becomes [image: <file name>], never the raw reference", () => {
    expect(imagesAsWords(`Intro\n\n![A chart](crm-file:${ID})\n\nEnd`, files)).toBe("Intro\n\n[image: cover.png]\n\nEnd");
    expect(imagesAsWords(`![](crm-file:${ID})`, files)).toBe("[image: cover.png]");
  });
  it("a file that is not in the list falls back to its description, then to 'image'", () => {
    expect(imagesAsWords("![Lost chart](crm-file:99999999-2222-3333-4444-555555555555)", files)).toBe("[image: Lost chart]");
    expect(imagesAsWords("![](crm-file:99999999-2222-3333-4444-555555555555)", [])).toBe("[image: image]");
  });
  it("an https image stays Markdown in the markdown copy and becomes words in plain text", () => {
    expect(imagesAsWords("![Logo](https://example.com/l.png)", files)).toBe("![Logo](https://example.com/l.png)");
    expect(plainText("![Logo](https://example.com/l.png)", files)).toBe("[image: Logo]");
  });
  it("plain text copy: the other marks still go and no crm-file reference or stray ! remains", () => {
    const out = plainText(`## Title\n\nSome **bold** words.\n\n![Cover](crm-file:${ID})\n\nSee [the guide](https://beacon.li/g).`, files);
    expect(out).toBe("Title\n\nSome bold words.\n\n[image: cover.png]\n\nSee the guide.");
    expect(out).not.toContain("crm-file");
  });
});
