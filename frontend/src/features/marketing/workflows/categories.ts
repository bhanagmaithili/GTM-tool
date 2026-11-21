/** The seven categories, in the order every Marketing screen shows them. The names come from the registry (the channels list sends them); this only fixes their order, and a name it does not know is kept at the end. */
export const CATEGORY_ORDER = ["Content", "Organic and AEO", "Customer programs", "Partners and PR", "Events", "ABM", "Demand gen"] as const;

export const orderCategories = (names: readonly string[]): string[] => [...names].sort((a, b) => {
  const [x, y] = [CATEGORY_ORDER.indexOf(a as never), CATEGORY_ORDER.indexOf(b as never)];
  return (x < 0 ? 99 : x) - (y < 0 ? 99 : y);
});
