import { computed, ref, watch } from "vue";
import { apiClient, mockEnabled } from "../api";
import { ApiError } from "../api/errors";
import type { components } from "../types/api.generated";
import { ensureCsrfToken, useSession } from "./session";

type Schema = components["schemas"];

export const studyModes = {
  focus: { label: "专注模式", task: "继续在线学习" },
  fragment: { label: "碎片模式", task: "查看重点笔记" },
  sprint: { label: "冲刺模式", task: "复习薄弱点" },
} as const;
export type StudyMode = keyof typeof studyModes;

export type LocalPreferences = {
  mode: StudyMode;
  theme: "blue" | "teal" | "orange";
  appearance: "light" | "dark" | "system";
  sprintDays: number;
  autoSprint: boolean;
  preferredTaskMinutes: number;
  fontSize: number;
};

const defaults: LocalPreferences = {
  mode: "focus",
  theme: "blue",
  appearance: "light",
  sprintDays: 3,
  autoSprint: true,
  preferredTaskMinutes: 45,
  fontSize: 14,
};

function clampInt(value: number, min: number, max: number, fallback: number) {
  if (!Number.isFinite(value)) return fallback;
  return Math.min(max, Math.max(min, Math.round(value)));
}

function loadPreferences(): LocalPreferences {
  try {
    const raw = JSON.parse(
      window.localStorage.getItem("ep-appearance") ?? "{}",
    ) as Partial<LocalPreferences>;
    return {
      ...defaults,
      ...raw,
      sprintDays: clampInt(raw.sprintDays ?? defaults.sprintDays, 1, 30, 3),
      preferredTaskMinutes: clampInt(
        raw.preferredTaskMinutes ?? defaults.preferredTaskMinutes,
        15,
        120,
        45,
      ),
      fontSize: clampInt(raw.fontSize ?? defaults.fontSize, 12, 24, 14),
    };
  } catch {
    return { ...defaults };
  }
}

function persistLocal(next: LocalPreferences) {
  try {
    window.localStorage.setItem("ep-appearance", JSON.stringify(next));
  } catch {
    // Preferences still work for the current page.
  }
}

const preferences = ref<LocalPreferences>(loadPreferences());
const nearestExam = ref<number | null>(null);
const choseModeHere = ref(false);
const revision = ref(0);
const syncedUserId = ref<string | null>(null);
const syncing = ref(false);
const saving = ref(false);
const syncError = ref("");

const { user } = useSession();

export const activeMode = computed(() =>
  preferences.value.autoSprint &&
  !choseModeHere.value &&
  nearestExam.value !== null &&
  nearestExam.value >= 0 &&
  nearestExam.value <= preferences.value.sprintDays
    ? "sprint"
    : preferences.value.mode,
);

export function setNearestExam(days: number | null) {
  nearestExam.value = days;
}

export function getAccountPreferences() {
  return apiClient.get<Schema["Preferences"]>("/preferences");
}

export async function putAccountPreferences(
  payload: Schema["PreferencesPutRequest"],
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.putJson<Schema["Preferences"]>(
    "/preferences",
    payload,
    csrfToken,
  );
}

function applyRemote(remote: Schema["Preferences"]) {
  revision.value = remote.revision;
  const autoSprint = remote.autoSprintDays > 0;
  preferences.value = {
    ...preferences.value,
    mode: remote.learningMode,
    appearance: remote.theme,
    autoSprint,
    sprintDays: autoSprint
      ? clampInt(remote.autoSprintDays, 1, 30, 3)
      : preferences.value.sprintDays || 3,
    preferredTaskMinutes: clampInt(remote.preferredTaskMinutes, 15, 120, 45),
    fontSize: clampInt(remote.fontSize, 12, 24, 14),
  };
  persistLocal(preferences.value);
}

function toPutRequest(
  source: LocalPreferences,
  expectedRevision: number,
): Schema["PreferencesPutRequest"] {
  return {
    revision: expectedRevision,
    learningMode: source.mode,
    autoSprintDays: source.autoSprint
      ? clampInt(source.sprintDays, 1, 30, 3)
      : 0,
    preferredTaskMinutes: clampInt(source.preferredTaskMinutes, 15, 120, 45),
    theme: source.appearance,
    fontSize: clampInt(source.fontSize, 12, 24, 14),
  };
}

export async function syncPreferences(): Promise<Schema["Preferences"] | null> {
  if (mockEnabled || !user.value) return null;
  const userId = user.value.id;
  syncing.value = true;
  syncError.value = "";
  try {
    const remote = await getAccountPreferences();
    if (user.value?.id !== userId) return null;
    syncedUserId.value = userId;
    applyRemote(remote);
    return remote;
  } catch (cause) {
    if (user.value?.id !== userId) return null;
    syncError.value =
      cause instanceof ApiError
        ? `${cause.code} · ${cause.message}`
        : cause instanceof Error
          ? cause.message
          : "暂时无法读取云端偏好设置。";
    throw cause;
  } finally {
    syncing.value = false;
  }
}

export async function savePreferencesRemote(
  patch: Partial<LocalPreferences>,
): Promise<Schema["Preferences"] | null> {
  if (patch.mode) choseModeHere.value = true;
  if (patch.autoSprint !== undefined || patch.sprintDays !== undefined)
    choseModeHere.value = false;
  const next: LocalPreferences = {
    ...preferences.value,
    ...patch,
    sprintDays: clampInt(
      patch.sprintDays ?? preferences.value.sprintDays,
      1,
      30,
      3,
    ),
    preferredTaskMinutes: clampInt(
      patch.preferredTaskMinutes ?? preferences.value.preferredTaskMinutes,
      15,
      120,
      45,
    ),
    fontSize: clampInt(
      patch.fontSize ?? preferences.value.fontSize,
      12,
      24,
      14,
    ),
  };
  preferences.value = next;
  persistLocal(next);

  if (mockEnabled || !user.value) return null;
  const userId = user.value.id;
  saving.value = true;
  syncError.value = "";
  try {
    if (syncedUserId.value !== userId) {
      const current = await getAccountPreferences();
      if (user.value?.id !== userId) return null;
      revision.value = current.revision;
      syncedUserId.value = userId;
    }
    const saved = await putAccountPreferences(
      toPutRequest(next, revision.value),
    );
    if (user.value?.id !== userId) return null;
    applyRemote(saved);
    return saved;
  } catch (cause) {
    if (user.value?.id !== userId) return null;
    syncError.value =
      cause instanceof ApiError
        ? `${cause.code} · ${cause.message}`
        : cause instanceof Error
          ? cause.message
          : "保存云端偏好设置失败。";
    throw cause;
  } finally {
    saving.value = false;
  }
}

watch(
  () => user.value?.id,
  (nextId, prevId) => {
    if (!nextId) {
      revision.value = 0;
      syncedUserId.value = null;
      syncError.value = "";
      choseModeHere.value = false;
      if (prevId) {
        preferences.value = { ...defaults, theme: preferences.value.theme };
      }
      return;
    }
    if (prevId && prevId !== nextId) {
      revision.value = 0;
      syncedUserId.value = null;
      syncError.value = "";
      choseModeHere.value = false;
    }
  },
  { flush: "sync" },
);

export function usePreferences() {
  function update(patch: Partial<LocalPreferences>) {
    if (!mockEnabled && user.value) {
      void savePreferencesRemote(patch).catch(() => {
        /* 错误保留在 syncError 中供偏好页查看。 */
      });
      return;
    }
    if (patch.mode) choseModeHere.value = true;
    if (patch.autoSprint !== undefined || patch.sprintDays !== undefined)
      choseModeHere.value = false;
    preferences.value = { ...preferences.value, ...patch };
    persistLocal(preferences.value);
  }
  return {
    preferences,
    revision,
    syncing,
    saving,
    syncError,
    syncedUserId,
    update,
    syncPreferences,
    savePreferencesRemote,
  };
}
