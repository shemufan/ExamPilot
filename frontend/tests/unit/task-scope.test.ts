import { describe, it, expect } from "vitest";
import {
  activeTopic,
  buildTaskScope,
  studyLocation,
} from "../../src/features/learning/taskScope";
import type { components } from "../../src/types/api.generated";
type S = components["schemas"];
const source = (
  materialId: string,
  page: number,
  chunkId: string,
  valid = true,
): S["SourceRef"] => ({
  fileName: materialId + ".pdf",
  materialId,
  page,
  chunkId,
  valid,
});
const a = source("a", 32, "aa"),
  b = source("a", 12, "ab"),
  c = source("b", 12, "ba"),
  d = source("a", 12, "ac"),
  invalid = source("a", 5, "ad", false);
const task = {
  courseId: "java",
  taskKey: "t",
  knowledgePointIds: ["one", "two", "three", "four"],
  executionState: "valid",
  kind: "review",
  sourceRefs: [a, b, c, d, invalid],
} as S["StudyTask"];
const point = (id: string, ...sources: S["SourceRef"][]) =>
  ({ id, title: id, courseId: "java", sources }) as S["KnowledgePoint"];
describe("task reading", () => {
  it("groups distinct PDF pages, preserves multi-page topics and orders by page", () => {
    const scope = buildTaskScope(task, [
      point("one", a, b, d),
      point("two", c),
      point("three", invalid),
      point("four"),
    ]);
    expect(scope.pages).toEqual([b, a, c]);
    expect(scope.groups[0].topics[0].pages).toEqual([b, a]);
    expect(scope.missing.map((t) => t.id)).toEqual(["three", "four"]);
    expect(scope.invalid).toEqual([invalid]);
    expect(scope.steps.map((t) => t.id)).toEqual(["one", "two"]);
    expect(
      studyLocation(task, "plan", scope.steps[1].pages[0], "two")?.query,
    ).toEqual({
      material: "b",
      page: 12,
      task: "t",
      course: "java",
      chunk: "ba",
      plan: "plan",
      point: "two",
    });
  });
  it("resolves shared pages and points with references in multiple PDFs", () => {
    const scope = buildTaskScope(task, [
      point("one", b, c),
      point("two", d),
      point("three", a),
    ]);
    expect(scope.steps).toHaveLength(3);
    expect(activeTopic(scope, "a", 12, "two", "ab")?.id).toBe("two");
    expect(activeTopic(scope, "a", 12, undefined, "ac")?.id).toBe("two");
    expect(activeTopic(scope, "b", 12, undefined, undefined)?.id).toBe("one");
    expect(activeTopic(scope, "a", 16, "one", "ab")).toBeUndefined();
  });
  it("only links valid task references and retains page access if point lookup fails", () => {
    const scope = buildTaskScope(task, [
      point("one", source("other", 7, "aa")),
      point("two", source("b", 5, "new")),
    ]);
    expect(scope.steps).toEqual([]);
    expect(scope.pages).toEqual([b, a, c]);
    expect(scope.unmatched).toBe(true);
    expect(studyLocation(task, "p", invalid)).toBeUndefined();
    expect(
      studyLocation({ ...task, executionState: "unavailable" }, "p", b),
    ).toBeUndefined();
  });
});
