import { describe, expect, it } from "vitest";

import type { DealCard } from "@/shared/api/generated/model";
import { bestMatch } from "./useSearchOpen";

const deal = (name: string) => ({ id: name, name }) as DealCard;

describe("bestMatch", () => {
  it("prefers the exact name, then a name that starts with the search, then the first deal", () => {
    expect(bestMatch([deal("Acme - Civic"), deal("Civic"), deal("Civica")], "civic")?.name).toBe("Civic");
    expect(bestMatch([deal("Acme - Civic"), deal("Civica UK")], "Civic")?.name).toBe("Civica UK");
    expect(bestMatch([deal("Acme - Civic")], "civic")?.name).toBe("Acme - Civic");
    expect(bestMatch([], "civic")).toBeUndefined();
  });
});
