import { describe, expect, it } from "vitest";
import { reviewSummary } from "../../src/features/assessment/review";

function summarize(...scores: (number | null)[]) {
  return reviewSummary(
    scores.map((_, i) => ({
      id: String(i),
      title: "JDBC",
      included: true,
      sources: [],
    })),
    scores.map((measuredScore, i) => ({
      knowledgePointId: String(i),
      measuredScore,
    })),
  );
}

describe("首页需要加强", () => {
  it("满分或刚好达标均不推荐复习", () => {
    expect(summarize(100, 100, 100, 60)).toEqual({
      measuredCount: 4,
      weak: [],
    });
  });
  it("未测评不视为已达标，忽略已排除的知识点", () => {
    expect(summarize(null)).toEqual({ measuredCount: 0, weak: [] });
    expect(
      reviewSummary(
        [{ id: "a", title: "JDBC", included: false, sources: [] }],
        [{ knowledgePointId: "a", measuredScore: 0 }],
      ),
    ).toEqual({ measuredCount: 0, weak: [] });
  });
  it("只推荐低于 60 分的知识点，不用达标项补位", () => {
    expect(summarize(60, 59, 98, null).weak.map((p) => p.score)).toEqual([59]);
    expect(summarize(56, 23, 0, 59, 13).weak.map((p) => p.score)).toEqual([
      0, 13, 23,
    ]);
  });
});
