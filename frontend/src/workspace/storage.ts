import { ref, watch, type Ref } from "vue";

export function browserState<T>(
  key: string,
  initial: T,
  kind?: "localStorage" | "sessionStorage",
) {
  let value = initial;
  let storage: Storage | undefined;
  if (kind) {
    try {
      storage = window[kind];
      const stored = storage.getItem(key);
      if (stored !== null) value = JSON.parse(stored) as T;
    } catch {
      // Fall back to the initial state when storage is unavailable.
    }
  }
  const state = ref(value) as Ref<T>;
  if (storage) {
    const availableStorage = storage;
    watch(
      state,
      (next) => {
        try {
          availableStorage.setItem(key, JSON.stringify(next));
        } catch {
          /* keep the in-memory state */
        }
      },
      { deep: true, flush: "sync" },
    );
  }
  return state;
}
