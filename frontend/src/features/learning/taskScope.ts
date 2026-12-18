import type { components } from "../../types/api.generated";
import { canStudy } from "../../workspace/studyLinks";
type Schema = components["schemas"];
type Source = Schema["SourceRef"];
type Task = Schema["StudyTask"];
type Point = Schema["KnowledgePoint"];
export type Topic = { id: string; title: string; pages: Source[] };
type FileGroup = { id: string; name: string; pages: Source[]; topics: Topic[] };

export function buildTaskScope(task: Task, points: Point[]) {
  const known = new Map(
    points.filter((p) => p.courseId === task.courseId).map((p) => [p.id, p]),
  );
  const refs = new Map(task.sourceRefs.map((s) => [s.chunkId, s]));
  const files = new Map<string, FileGroup>();
  const missing: { id: string; title: string; reason: string }[] = [];
  const ids = [...new Set(task.knowledgePointIds)];
  const matched = new Set<string>();
  function file(s: Source) {
    let group = files.get(s.materialId);
    if (!group) {
      group = { id: s.materialId, name: s.fileName, pages: [], topics: [] };
      files.set(group.id, group);
    }
    return group;
  }
  for (const [index, id] of ids.entries()) {
    const point = known.get(id);
    const title = point?.title || "知识点 " + (index + 1);
    const byFile = new Map<string, Topic>();
    for (const source of point?.sources ?? []) {
      const ref = refs.get(source.chunkId);
      if (
        !source.valid ||
        !ref?.valid ||
        source.materialId !== ref.materialId ||
        source.page !== ref.page
      )
        continue;
      matched.add(ref.chunkId);
      let topic = byFile.get(ref.materialId);
      if (!topic) {
        topic = { id, title, pages: [] };
        byFile.set(ref.materialId, topic);
        file(ref).topics.push(topic);
      }
      if (!topic.pages.some((p) => p.page === ref.page)) topic.pages.push(ref);
    }
    if (!byFile.size)
      missing.push({
        id,
        title,
        reason: !point
          ? "知识点详情不可用"
          : !point.sources.length
            ? "无关联资料"
            : "来源已失效或变更",
      });
  }
  // Keep valid task pages accessible even if the course's point list is unavailable.
  for (const ref of task.sourceRefs) {
    if (!ref.valid) continue;
    const group = file(ref);
    if (!group.pages.some((p) => p.page === ref.page)) group.pages.push(ref);
  }
  const groups = [...files.values()];
  for (const group of groups) {
    group.pages.sort((a, b) => a.page - b.page);
    for (const topic of group.topics)
      topic.pages.sort((a, b) => a.page - b.page);
    group.topics.sort((a, b) => a.pages[0].page - b.pages[0].page);
  }
  // A topic can appear in several PDFs but is a single navigation step.
  const unique = new Map<string, Topic>();
  for (const group of groups)
    for (const topic of group.topics) {
      if (!unique.has(topic.id)) unique.set(topic.id, topic);
    }
  const steps = [...unique.values()];
  const pages = groups.flatMap((g) => g.pages);
  return {
    groups,
    steps,
    missing,
    pages,
    count: ids.length,
    unmatched: pages.some((p) => !matched.has(p.chunkId)),
    invalid: task.sourceRefs.filter((s) => !s.valid),
  };
}
export type TaskScope = ReturnType<typeof buildTaskScope>;
export function activeTopic(
  scope: TaskScope,
  material: string,
  page: number,
  point: unknown,
  chunk: unknown,
) {
  const matches =
    scope.groups
      .find((g) => g.id === material)
      ?.topics.filter((t) => t.pages.some((p) => p.page === page)) ?? [];
  return (
    matches.find((t) => t.id === point) ??
    matches.find((t) => t.pages.some((p) => p.chunkId === chunk)) ??
    matches[0]
  );
}
export function studyLocation(
  task: Task,
  plan: string,
  ref: Source,
  point?: string,
) {
  if (!ref.valid || !canStudy(task) || task.kind === "optional_diagnostic")
    return;
  return {
    path: "/learning",
    query: {
      course: task.courseId,
      material: ref.materialId,
      page: ref.page,
      chunk: ref.chunkId,
      task: task.taskKey,
      plan,
      point,
    },
  };
}
