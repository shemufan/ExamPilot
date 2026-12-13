import { watch } from "vue";
import type { components } from "../../types/api.generated";
import { useSession } from "../../workspace/session";
import { browserState } from "../../workspace/storage";

type Schema = components["schemas"];
type Answers = Record<string, Schema["OptionId"]>;
type Draft = { course: string; assessment: string; answers: Answers };
const drafts = browserState<Record<string, Draft[]>>(
  "ep-answer-drafts",
  {},
  "sessionStorage",
);
const { user } = useSession();
watch(
  () => user.value?.id,
  (id, old) => {
    if (old && id !== old) delete drafts.value[old];
  },
  { flush: "sync" },
);

export function findDraft(course?: string, assessment?: string) {
  const id = user.value?.id;
  if (!id || !course) return;
  return drafts.value[id]?.find(
    (d) => d.course === course && (!assessment || d.assessment === assessment),
  );
}

export function saveDraft(
  course: string,
  assessment: string,
  answers: Answers,
) {
  const id = user.value?.id;
  if (!id) return;
  const rest = (drafts.value[id] ?? []).filter(
    (d) => d.course !== course || d.assessment !== assessment,
  );
  if (Object.keys(answers).length)
    rest.unshift({ course, assessment, answers: { ...answers } });
  drafts.value[id] = rest;
}

export function restoreAnswers(paper: Schema["Assessment"]): Answers {
  const saved = findDraft(paper.courseId, paper.id)?.answers;
  const valid: Answers = {};
  if (saved && paper.status === "ready")
    for (const q of paper.questions) {
      const option = saved[q.id];
      if (option && q.options.some((o) => o.id === option))
        valid[q.id] = option;
    }
  return valid;
}
