/** Ordered word navigation: focus moves without changing the selected cut. */
export function nextWordIndex(length: number, current: number, key: string): number | null {
  if (length < 1) return null;
  if (key === "Home") return 0;
  if (key === "End") return length - 1;
  if (key === "ArrowRight" || key === "ArrowDown") return Math.min(length - 1, current + 1);
  if (key === "ArrowLeft" || key === "ArrowUp") return Math.max(0, current - 1);
  return null;
}
