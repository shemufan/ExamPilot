import { computed, ref, watch, type Ref } from "vue";
import { useSession } from "../../workspace/session";
import type { components } from "../../types/api.generated";
import type { Region } from "./regions";
type Note = components["schemas"]["Note"];
type Data = { areas: Record<string, Region[]>; localNotes: Note[] };
function empty(): Data {
  return { areas: {}, localNotes: [] };
}
export function useReadingMarks(material: Ref<string>) {
  const { user } = useSession();
  const data = ref<Data>(empty());
  const warning = ref("");
  const key = computed(() =>
    user.value && material.value
      ? "ep-regions-v1:" + JSON.stringify([user.value.id, material.value])
      : "",
  );
  const scaleKey = computed(() =>
    user.value ? "ep-reader-scale:" + user.value.id : "ep-reader-scale:demo",
  );
  const scale = ref(100);
  watch(
    scaleKey,
    (k) => {
      try {
        const value = Number(localStorage.getItem(k));
        scale.value = [90, 100, 110, 120, 130, 140].includes(value)
          ? value
          : 100;
      } catch {
        scale.value = 100;
      }
    },
    { immediate: true, flush: "sync" },
  );
  watch(
    scale,
    (n) => {
      try {
        localStorage.setItem(scaleKey.value, String(n));
      } catch {
        warning.value = "浏览器未允许保存缩放设置。";
      }
    },
    { flush: "sync" },
  );
  watch(
    key,
    (k) => {
      warning.value = "";
      data.value = empty();
      if (!k) return;
      try {
        const saved = JSON.parse(
          localStorage.getItem(k) ?? "null",
        ) as Data | null;
        if (saved?.areas && Array.isArray(saved.localNotes)) data.value = saved;
      } catch {
        warning.value = "暂时无法读取标注。";
      }
    },
    { immediate: true, flush: "sync" },
  );
  function write(next: Data) {
    if (!key.value) return false;
    try {
      localStorage.setItem(key.value, JSON.stringify(next));
      data.value = next;
      return true;
    } catch {
      warning.value = "标注保存失败，请检查浏览器存储空间。";
      return false;
    }
  }
  function saveRegions(id: string, regions: Region[], local?: Note) {
    const areas = { ...data.value.areas };
    if (regions.length) areas[id] = regions;
    else delete areas[id];
    const localNotes = data.value.localNotes.filter((n) => n.id !== id);
    if (local) localNotes.unshift(local);
    return write({ areas, localNotes });
  }
  return {
    scale,
    warning,
    saveRegions,
    regionsFor: (id: string) => data.value.areas[id] ?? [],
    localNotes: computed(() => data.value.localNotes),
  };
}
