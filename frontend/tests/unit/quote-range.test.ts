import { describe, it, expect } from "vitest";
import { findQuoteRange } from "../../src/features/learning/quoteRange";
describe("PDF selection and indexed note quotes", () => {
  it("keeps an exact match when the same words also appear broken", () => {
    expect(findQuoteRange("a b ab", " ab ")).toEqual({ start: 4, end: 6 });
  });
  it("maps selection across split lines back to the indexed substring", () => {
    const source = "  例：进程\n 同步  A B。";
    const range = findQuoteRange(source, "进程同步 AB");
    expect(source.slice(range?.start, range?.end)).toBe("进程\n 同步  A B");
  });
  it("does not guess on different characters or empty text", () => {
    expect(findQuoteRange("A1", "AI")).toBeNull();
    expect(findQuoteRange(" A", "  ")).toBeNull();
    expect(findQuoteRange("", "资料")).toBeNull();
  });
});
