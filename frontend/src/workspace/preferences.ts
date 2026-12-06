import { computed, ref } from "vue";

export const studyModes = {
  focus: { label: "专注模式", task: "继续在线学习" },
  fragment: { label: "碎片模式", task: "查看重点笔记" },
  sprint: { label: "冲刺模式", task: "复习薄弱点" },
} as const;
export type StudyMode = keyof typeof studyModes;
const defaults = {
  mode: "focus" as StudyMode,
  theme: "blue" as "blue" | "teal" | "orange",
  appearance: "light" as "light" | "dark" | "system",
  sprintDays: 3,
  autoSprint: true,
};
function loadPreferences(): typeof defaults {
  try {
    return {
      ...defaults,
      ...JSON.parse(window.localStorage.getItem("ep-appearance") ?? "{}"),
    };
  } catch {
    return { ...defaults };
  }
}
const preferences = ref(loadPreferences());
const nearestExam = ref<number | null>(null);
const choseModeHere = ref(false);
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

export function usePreferences() {
  function update(patch: Partial<typeof defaults>) {
    if (patch.mode) choseModeHere.value = true;
    if (patch.autoSprint !== undefined || patch.sprintDays !== undefined)
      choseModeHere.value = false;
    preferences.value = { ...preferences.value, ...patch };
    try {
      window.localStorage.setItem(
        "ep-appearance",
        JSON.stringify(preferences.value),
      );
    } catch {
      // Preferences still work for the current page.
    }
  }
  return { preferences, update };
}
