/** How many people answered and how they split: the one wording every figure and panel uses ("5 answered: 2 positive, 0 negative, 3 other"). Other is everyone whose latest outcome is neither. */
export function answeredParts(responded: number, positive: number, negative: number): { positive: number; negative: number; other: number } {
  return { positive, negative, other: Math.max(responded - positive - negative, 0) };
}

export function answeredSplit(responded: number, positive: number, negative: number): string {
  const { other } = answeredParts(responded, positive, negative);
  return `${positive} positive, ${negative} negative, ${other} other`;
}

export function answeredLabel(responded: number, positive: number, negative: number): string {
  return `${responded} answered: ${answeredSplit(responded, positive, negative)}`;
}
