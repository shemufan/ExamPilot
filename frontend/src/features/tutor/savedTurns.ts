import { computed, ref, watch } from "vue";
import type { components } from "../../types/api.generated";
type Schema = components["schemas"];
export type Evidence = {
  score?: number;
  key: string;
  text: string;
  materialId: string;
  fileName: string;
  page: number;
  valid: boolean;
};

export type AnswerSection = {
  type: Schema["AnswerPart"]["type"];
  text: string;
  highlights: string[];
  sources: Evidence[];
};

export type HistoryTurn = {
  id: string;
  mode: "search" | "qa";
  question: string;
  evidence: Evidence[];
  answerParts: AnswerSection[];
  limitations: string[];
};

export type SavedTurn = HistoryTurn & { savedAt: number };

export function useSavedTurns(
  identity: () => string | undefined,
  course: () => string | undefined,
) {
  const key = computed(() =>
    identity() && course()
      ? "ep-tutor-v1:" + JSON.stringify([identity(), course()])
      : "",
  );
  const autoKey = computed(() =>
    identity() ? "ep-tutor-auto-v1:" + identity() : "",
  );
  const autoSave = ref(false);
  function readPreference() {
    autoSave.value = false;
    try {
      autoSave.value =
        !!autoKey.value && localStorage.getItem(autoKey.value) === "1";
    } catch {
      /* Opt in only when the preference can be read. */
    }
  }
  watch(autoKey, readPreference, { immediate: true, flush: "sync" });
  function toggleAutoSave() {
    if (!autoKey.value) return;
    try {
      localStorage.setItem(autoKey.value, autoSave.value ? "0" : "1");
      autoSave.value = !autoSave.value;
      warning.value = "";
    } catch {
      autoSave.value = false;
      warning.value = "无法保存自动保存设置，请检查浏览器存储权限。";
    }
  }
  function saveResult(turn: HistoryTurn) {
    if (autoSave.value) change(turn.id, turn);
  }
  const saved = ref<SavedTurn[]>([]);
  const warning = ref("");
  function read(): SavedTurn[] {
    const data: unknown = JSON.parse(localStorage.getItem(key.value) ?? "[]");
    if (
      !Array.isArray(data) ||
      !data.every(
        (t) =>
          t &&
          typeof t.question === "string" &&
          typeof t.id === "string" &&
          Number.isFinite(t.savedAt) &&
          (t.mode === "qa" || t.mode === "search") &&
          Array.isArray(t.evidence) &&
          Array.isArray(t.answerParts) &&
          Array.isArray(t.limitations),
      )
    )
      throw new Error("invalid saved turns");
    return data;
  }
  function refresh() {
    warning.value = "";
    saved.value = [];
    if (!key.value) return;
    try {
      saved.value = read();
    } catch {
      warning.value = "无法读取本机记录，请检查浏览器存储。";
    }
  }
  watch(key, refresh, { immediate: true, flush: "sync" });
  function change(id: string, turn?: HistoryTurn) {
    if (!key.value) return false;
    try {
      const next = read().filter((t) => t.id !== id);
      if (turn) next.unshift({ ...turn, savedAt: Date.now() });
      if (next.length) localStorage.setItem(key.value, JSON.stringify(next));
      else localStorage.removeItem(key.value);
      saved.value = next;
      warning.value = "";
      return true;
    } catch {
      warning.value = "无法更新本机记录，请检查浏览器存储权限和剩余空间。";
      return false;
    }
  }
  function savedLabel(turn: HistoryTurn) {
    const old = saved.value.find((t) => t.id === turn.id);
    return !old
      ? "保存"
      : old.evidence.length === turn.evidence.length
        ? "已保存"
        : "更新保存";
  }
  return {
    saved,
    warning,
    refresh,
    change,
    savedLabel,
    autoSave,
    toggleAutoSave,
    saveResult,
  };
}

export function mapSourceRefs(refs: Schema["SourceRef"][]): Evidence[] {
  return refs.map((item) => ({
    key: item.chunkId,
    text: "",
    materialId: item.materialId,
    fileName: item.fileName,
    page: item.page,
    valid: item.valid,
  }));
}

export function collectSourcesFromAnswer(parts: AnswerSection[]): Evidence[] {
  const seen = new Set<string>();
  const collected: Evidence[] = [];
  for (const part of parts) {
    for (const item of part.sources) {
      if (seen.has(item.key)) continue;
      seen.add(item.key);
      collected.push(item);
    }
  }
  return collected;
}
