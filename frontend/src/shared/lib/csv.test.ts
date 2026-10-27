import { describe, expect, it } from "vitest";

import { parseCsv } from "./csv";

describe("parseCsv", () => {
  it("reads quoted cells, doubled quotes and line breaks inside quotes", () => {
    const text = '\uFEFFName,Email,Notes\r\n"Fox, Cara",cara@harbor.example,"Said ""yes""\non the call"\r\nLin,lin@acme.example,\n\n';
    expect(parseCsv(text)).toEqual([
      ["Name", "Email", "Notes"],
      ["Fox, Cara", "cara@harbor.example", 'Said "yes"\non the call'],
      ["Lin", "lin@acme.example", ""],
    ]);
  });

  it("works out semicolon and tab files from the first line", () => {
    expect(parseCsv("Name;Email\nCara;cara@harbor.example")).toEqual([
      ["Name", "Email"],
      ["Cara", "cara@harbor.example"],
    ]);
    expect(parseCsv("Name\tEmail\nCara\tcara@harbor.example")).toEqual([
      ["Name", "Email"],
      ["Cara", "cara@harbor.example"],
    ]);
  });

  it("keeps the last row without a trailing line break", () => {
    expect(parseCsv("a,b\n1,2")).toEqual([
      ["a", "b"],
      ["1", "2"],
    ]);
  });
});
