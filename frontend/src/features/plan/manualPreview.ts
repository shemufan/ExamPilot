import { createManualAdjustmentDraft, patchPlanDraft } from "./api";
import type { components } from "../../types/api.generated";
type Plan = components["schemas"]["PlanVersion"];

// One session per open dialog. Retrying a lost response must replay the same request.
export function manualPreview(plan: Pick<Plan, "id" | "courseIds">) {
  const createKey = crypto.randomUUID();
  let base: Awaited<ReturnType<typeof createManualAdjustmentDraft>> | undefined;
  const editKeys = new Map<string, string>();
  return async (taskKey: string, fixedStartAt: string) => {
    base ??= await createManualAdjustmentDraft(
      plan.courseIds,
      plan.id,
      createKey,
    );
    if (base.stale) throw new Error("当前计划已变化，请刷新计划后重试。");
    const fingerprint = JSON.stringify([taskKey, fixedStartAt]);
    const editKey = editKeys.get(fingerprint) ?? crypto.randomUUID();
    editKeys.set(fingerprint, editKey);
    const updated = await patchPlanDraft(
      base.draftId,
      base.revision,
      [{ taskKey, fixedStartAt }],
      editKey,
    );
    if (updated.stale) throw new Error("当前计划已变化，请刷新后重试。");
    return updated;
  };
}
