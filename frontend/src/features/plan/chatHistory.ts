import type { components } from "../../types/api.generated";
import type { ChatTurn } from "./PlanCopilotChat.vue";

type Schema = components["schemas"];

export interface InFlightPlanJob {
  kind: "plan" | "qa";
  jobId: string;
  turnId: string;
  targetPlanVersionId: string | null;
  instruction: string;
  courseNames: string[];
  startedAt: number;
}

const cacheByUserAndThread = new Map<string, ChatTurn[]>();
const lastThreadByUser = new Map<string, string | null>();
const inFlightJobByUser = new Map<string, InFlightPlanJob>();
const clearedThreads = new Set<string>();

export function chatThreadKey(
  planVersionId: string | null | undefined,
): string {
  return planVersionId ? `version:${planVersionId}` : "workspace";
}

function cacheKey(
  userId: string | undefined,
  planVersionId: string | null | undefined,
): string | null {
  if (!userId) return null;
  return `${userId}::${chatThreadKey(planVersionId)}`;
}

function clampString(value: string, maxLength: number): string {
  return value.length > maxLength ? value.slice(0, maxLength) : value;
}

function cloneTurnsForCache(turns: readonly ChatTurn[]): ChatTurn[] {
  return turns.map((turn) => ({
    ...turn,
    courseNames: turn.courseNames ? [...turn.courseNames] : undefined,
    sources: turn.sources ? turn.sources.map((s) => ({ ...s })) : undefined,
    stageHistory: turn.stageHistory
      ? turn.stageHistory.map((s) => ({ ...s }))
      : undefined,
    thinkingSteps: turn.thinkingSteps ? [...turn.thinkingSteps] : undefined,
    displayedContent:
      turn.status === "streaming"
        ? turn.content
        : (turn.displayedContent ?? turn.content),
    status: turn.status === "streaming" ? "done" : turn.status,
    thinkingOpen: false,
    restored: true,
  }));
}

export function getCachedPlanChat(
  userId: string | undefined,
  planVersionId: string | null | undefined,
): ChatTurn[] | undefined {
  const key = cacheKey(userId, planVersionId);
  if (!key) return undefined;
  const cached = cacheByUserAndThread.get(key);
  return cached ? cloneTurnsForCache(cached) : undefined;
}

export function setCachedPlanChat(
  userId: string | undefined,
  planVersionId: string | null | undefined,
  turns: readonly ChatTurn[],
): void {
  const key = cacheKey(userId, planVersionId);
  if (!key) return;
  const normalizedId = planVersionId ?? null;
  cacheByUserAndThread.set(key, cloneTurnsForCache(turns));
  lastThreadByUser.set(userId!, normalizedId);
  if (turns.length > 0) {
    clearedThreads.delete(key);
  }
}

export function getLastPlanChatVersionId(
  userId: string | undefined,
): string | null | undefined {
  if (!userId) return undefined;
  return lastThreadByUser.get(userId);
}

export function setLastPlanChatVersionId(
  userId: string | undefined,
  planVersionId: string | null,
): void {
  if (!userId) return;
  lastThreadByUser.set(userId, planVersionId);
}

export function markThreadCleared(
  userId: string | undefined,
  planVersionId: string | null | undefined,
): void {
  const key = cacheKey(userId, planVersionId);
  if (!key) return;
  cacheByUserAndThread.set(key, []);
  clearedThreads.add(key);
}

export function isThreadCleared(
  userId: string | undefined,
  planVersionId: string | null | undefined,
): boolean {
  const key = cacheKey(userId, planVersionId);
  return key ? clearedThreads.has(key) : false;
}

export function invalidateCachedPlanChat(
  userId: string | undefined,
  planVersionId: string | null | undefined,
): void {
  const key = cacheKey(userId, planVersionId);
  if (!key) return;
  cacheByUserAndThread.delete(key);
  clearedThreads.delete(key);
}

export function getInFlightPlanJob(
  userId: string | undefined,
): InFlightPlanJob | undefined {
  if (!userId) return undefined;
  return inFlightJobByUser.get(userId);
}

export function setInFlightPlanJob(
  userId: string | undefined,
  job: InFlightPlanJob,
): void {
  if (!userId) return;
  inFlightJobByUser.set(userId, { ...job, courseNames: [...job.courseNames] });
}

export function clearInFlightPlanJob(userId: string | undefined): void {
  if (!userId) return;
  inFlightJobByUser.delete(userId);
}

export function clearAllCachedPlanChats(): void {
  cacheByUserAndThread.clear();
  lastThreadByUser.clear();
  inFlightJobByUser.clear();
  clearedThreads.clear();
}

export function chatTurnToCreateRequest(
  turn: ChatTurn,
  planVersionId: string | null,
  override: {
    content?: string;
    thinkingSteps?: string[];
    status?: "done" | "error";
  } = {},
): Schema["PlanChatMessageCreateRequest"] {
  const content = clampString(override.content ?? turn.content ?? "", 8000);
  const status: "done" | "error" =
    override.status ?? (turn.status === "error" ? "error" : "done");
  const rawSteps = override.thinkingSteps ?? turn.thinkingSteps;
  const thinkingSteps = rawSteps
    ?.map((step) => clampString(step.trim(), 500))
    .filter((step) => step.length > 0)
    .slice(0, 12);
  const courseNames = turn.courseNames
    ?.map((name) => clampString(name.trim(), 120))
    .filter((name) => name.length > 0)
    .slice(0, 20);
  const stageHistory = turn.stageHistory
    ?.filter((entry) => entry.stage.trim() && entry.title.trim())
    .slice(0, 20)
    .map((entry) => ({
      stage: clampString(entry.stage.trim(), 64),
      title: clampString(entry.title.trim(), 200),
      detail: clampString(entry.detail ?? "", 500),
      done: Boolean(entry.done),
    }));
  const sources = turn.sources
    ?.filter((item) => item.materialId && item.fileName && item.page >= 1)
    .slice(0, 20)
    .map((item) => ({
      materialId: item.materialId,
      fileName: clampString(item.fileName.trim(), 255),
      page: Math.min(500, Math.max(1, Math.trunc(item.page))),
    }));

  const payload: Schema["PlanChatMessageCreateRequest"] = {
    planVersionId,
    clientTurnId: clampString(turn.id, 80),
    role: turn.role,
    content,
    status,
  };

  if (turn.planName?.trim()) {
    payload.planName = clampString(turn.planName.trim(), 120);
  }
  if (courseNames && courseNames.length > 0) {
    payload.courseNames = courseNames;
  }
  if (turn.scopeMode) {
    payload.scopeMode = turn.scopeMode;
  }
  if (turn.intent) {
    payload.intent = turn.intent;
  }
  if (turn.routedBy) {
    payload.routedBy = turn.routedBy;
  }
  if (turn.originalPrompt?.trim()) {
    payload.originalPrompt = clampString(turn.originalPrompt.trim(), 2000);
  }
  if (turn.suggestedAction) {
    payload.suggestedAction = turn.suggestedAction;
  }
  if (sources && sources.length > 0) {
    payload.sources = sources;
  }
  if (turn.needsQaConsentCourseId) {
    payload.needsQaConsentCourseId = turn.needsQaConsentCourseId;
  }
  if (turn.canRetryFresh !== undefined) {
    payload.canRetryFresh = turn.canRetryFresh;
  }
  if (
    typeof turn.elapsedSeconds === "number" &&
    Number.isFinite(turn.elapsedSeconds) &&
    turn.elapsedSeconds >= 0
  ) {
    payload.elapsedSeconds = Math.min(
      3600,
      Math.round(turn.elapsedSeconds * 10) / 10,
    );
  }
  if (stageHistory && stageHistory.length > 0) {
    payload.stageHistory = stageHistory;
  }
  if (thinkingSteps && thinkingSteps.length > 0) {
    payload.thinkingSteps = thinkingSteps;
  }
  if (turn.draftId) {
    payload.draftId = turn.draftId;
  }
  if (turn.errorMessage?.trim()) {
    payload.errorMessage = clampString(turn.errorMessage.trim(), 1000);
  }

  return payload;
}

export function planChatMessageToTurn(
  msg: Schema["PlanChatMessage"],
): ChatTurn {
  const createdAt = Date.parse(msg.createdAt);
  return {
    id: msg.clientTurnId || msg.id,
    role: msg.role,
    createdAt: Number.isFinite(createdAt) ? createdAt : Date.now(),
    planName: msg.planName ?? undefined,
    courseNames: msg.courseNames ?? undefined,
    scopeMode: msg.scopeMode ?? undefined,
    intent: msg.intent ?? undefined,
    routedBy: msg.routedBy ?? undefined,
    originalPrompt: msg.originalPrompt ?? undefined,
    suggestedAction: msg.suggestedAction ?? undefined,
    sources: msg.sources ?? undefined,
    needsQaConsentCourseId: msg.needsQaConsentCourseId ?? undefined,
    canRetryFresh: msg.canRetryFresh ?? undefined,
    content: msg.content,
    displayedContent: msg.content,
    status: msg.status ?? "done",
    elapsedSeconds: msg.elapsedSeconds ?? undefined,
    stageHistory: msg.stageHistory ?? undefined,
    thinkingSteps: msg.thinkingSteps ?? undefined,
    thinkingOpen: false,
    draftId: msg.draftId ?? undefined,
    errorMessage: msg.errorMessage ?? undefined,
    restored: true,
  };
}
