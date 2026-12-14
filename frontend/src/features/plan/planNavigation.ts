import type { components } from "../../types/api.generated";
type Schema = components["schemas"];
type Summary = Pick<
  Schema["PlanDraftSummary"],
  | "draftId"
  | "createdAt"
  | "basePlanVersionId"
  | "status"
  | "stale"
  | "mode"
  | "revision"
  | "canConfirm"
  | "feasibility"
>;
export function chooseDraft<T extends Summary>(
  items: T[],
  current: string | null,
  requested?: string,
) {
  const drafts = items
    .filter((d) => d.status === "draft")
    .sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt));
  // Revision one is the unedited copy created before the first manual PATCH.
  // A feasible draft that cannot be confirmed has already missed a start time.
  const valid = drafts.filter(
    (d) =>
      !d.stale &&
      d.basePlanVersionId === current &&
      !(d.mode === "manual_adjustment" && d.revision === 1) &&
      !(d.feasibility === "feasible" && !d.canConfirm),
  );
  return (
    valid.find((d) => d.draftId === requested) ??
    valid[0] ??
    (current === null ? drafts.find((d) => d.stale) : undefined)
  );
}
export function pastVersions<
  T extends Pick<
    Schema["PlanVersionSummary"],
    "id" | "versionNumber" | "status"
  >,
>(versions: T[], current?: string) {
  return versions
    .filter((v) => v.id !== current && v.status === "superseded")
    .sort((a, b) => b.versionNumber - a.versionNumber);
}
export function nextView(
  current: string | null,
  draft: Summary | undefined,
  requested?: string,
) {
  return draft &&
    (!current ||
      (!draft.stale &&
        draft.basePlanVersionId === current &&
        draft.draftId === requested))
    ? "draft"
    : "current";
}
export function moveStart(day: string, time: string) {
  return day + "T" + time.slice(0, 5) + ":00+08:00";
}
