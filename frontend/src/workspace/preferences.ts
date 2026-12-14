import { computed, ref, watch } from "vue";
import { apiClient, mockEnabled } from "../api";
import { ApiError } from "../api/errors";
import type { components } from "../types/api.generated";
import { formatUserError } from "./jobPresentation";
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

export const defaults: LocalPreferences = {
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
const pendingSync = ref(false);
type PreferencePatch = Partial<LocalPreferences>;
let confirmed: Schema["Preferences"] | undefined;
let saveQueue: Promise<Schema["Preferences"] | null> = Promise.resolve(null);
let requestedSave = 0;
let accountGeneration = 0;
let unsaved: PreferencePatch = {};
let readSequence = 0;

const { user } = useSession();

export const autoSprintActive = computed(
  () =>
    preferences.value.autoSprint &&
    !choseModeHere.value &&
    nearestExam.value !== null &&
    nearestExam.value >= 0 &&
    nearestExam.value <= preferences.value.sprintDays &&
    preferences.value.mode !== "sprint",
);
export const activeMode = computed(() =>
  autoSprintActive.value ? "sprint" : preferences.value.mode,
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

function withRemote(remote: Schema["Preferences"]): LocalPreferences {
  const autoSprint = remote.autoSprintDays > 0;
  return {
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
}

function rememberRemote(remote: Schema["Preferences"], userId: string) {
  confirmed = remote;
  syncedUserId.value = userId;
  revision.value = remote.revision;
}

function showPreferences(next: LocalPreferences) {
  preferences.value = next;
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
  if (pendingSync.value) return confirmed ?? null;
  const userId = user.value.id;
  const generation = accountGeneration;
  const read = ++readSequence;
  const saveAtStart = requestedSave;
  syncing.value = true;
  syncError.value = "";
  try {
    const remote = await getAccountPreferences();
    if (generation !== accountGeneration || read !== readSequence) return null;
    if (!pendingSync.value && saveAtStart === requestedSave) {
      rememberRemote(remote, userId);
      showPreferences(withRemote(remote));
    }
    return remote;
  } catch (cause) {
    if (
      generation !== accountGeneration ||
      read !== readSequence ||
      saveAtStart !== requestedSave
    )
      return null;
    syncError.value = formatUserError(cause, "暂时无法读取云端偏好设置。");
    throw cause;
  } finally {
    if (read === readSequence) syncing.value = false;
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
  // Keep account edits optimistic in this tab until the server confirms them.
  if (mockEnabled || !user.value) {
    showPreferences(next);
    return null;
  }
  preferences.value = next;
  if (patch.theme) persistLocal({ ...loadPreferences(), theme: patch.theme });
  const userId = user.value.id;
  const generation = accountGeneration;
  const ticket = ++requestedSave;
  unsaved = { ...unsaved, ...patch };
  pendingSync.value = true;
  saving.value = true;
  syncError.value = "";
  const request = saveQueue
    .catch(() => null)
    .then(async () => {
      if (generation !== accountGeneration || ticket !== requestedSave)
        return null;
      try {
        if (!confirmed) {
          const current = await getAccountPreferences();
          if (generation !== accountGeneration) return null;
          rememberRemote(current, userId);
        }
        if (ticket !== requestedSave) return null;
        const changes = unsaved;
        const write = () =>
          putAccountPreferences(
            toPutRequest(
              { ...withRemote(confirmed!), ...changes },
              revision.value,
            ),
          );
        let saved: Schema["Preferences"];
        try {
          saved = await write();
        } catch (cause) {
          if (!(cause instanceof ApiError && cause.code === "VERSION_CONFLICT"))
            throw cause;
          const current = await getAccountPreferences();
          if (generation !== accountGeneration) return null;
          rememberRemote(current, userId);
          if (ticket !== requestedSave) return null;
          saved = await write();
        }
        if (generation !== accountGeneration) return null;
        rememberRemote(saved, userId);
        if (ticket === requestedSave) {
          unsaved = {};
          pendingSync.value = false;
          showPreferences(withRemote(saved));
        }
        return saved;
      } catch (cause) {
        if (generation !== accountGeneration || ticket !== requestedSave)
          return null;
        syncError.value = "设置尚未同步，请重试。";
        throw cause;
      } finally {
        if (generation === accountGeneration && ticket === requestedSave)
          saving.value = false;
      }
    });
  saveQueue = request;
  return request;
}

export function retryPreferences() {
  if (pendingSync.value && !saving.value)
    void savePreferencesRemote(unsaved).catch(() => {});
}

watch(
  () => user.value?.id,
  (nextId, prevId) => {
    accountGeneration++;
    readSequence++;
    confirmed = undefined;
    unsaved = {};
    saveQueue = Promise.resolve(null);
    pendingSync.value = false;
    syncing.value = false;
    saving.value = false;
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
    pendingSync,
    syncError,
    syncedUserId,
    update,
    syncPreferences,
    savePreferencesRemote,
  };
}
