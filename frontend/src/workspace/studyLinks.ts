import type { components } from "../types/api.generated";
type Task = components["schemas"]["StudyTask"];
export function taskReading(
  task: Pick<
    Task,
    "sourceRefs" | "executionState" | "kind" | "courseId" | "taskKey"
  >,
  plan?: string,
) {
  const source = task.sourceRefs?.find((ref) => ref.valid);
  if (
    !source ||
    task.executionState !== "valid" ||
    task.kind === "optional_diagnostic"
  )
    return;
  return {
    path: "/learning",
    query: {
      course: task.courseId,
      material: source.materialId,
      page: source.page,
      chunk: source.chunkId,
      ...(plan ? { task: task.taskKey, plan } : {}),
    },
  };
}
export function nearestExam<T extends { examAt: string | null }>(
  courses: T[],
  now = Date.now(),
) {
  return courses
    .filter((c) => c.examAt && Date.parse(c.examAt) > now)
    .sort((a, b) => Date.parse(a.examAt!) - Date.parse(b.examAt!))[0];
}
export function fragmentChoice(
  hasQuiz: boolean,
  hasNotes: boolean,
  hasCards: boolean,
  canTest: boolean,
) {
  if (hasQuiz) return "quiz";
  if (hasNotes) return "notes";
  if (hasCards) return "cards";
  return canTest ? "test" : "prepare";
}
