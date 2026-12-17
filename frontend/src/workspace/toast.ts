import { readonly, ref } from "vue";

export type ToastTone = "success" | "info" | "warning" | "error";

export interface ToastItem {
  id: number;
  message: string;
  tone: ToastTone;
  durationMs: number;
}

const currentToast = ref<ToastItem | null>(null);
let nextToastId = 1;

export function showToast(
  message: string,
  tone: ToastTone = "success",
  durationMs = 3400,
): number {
  const text = message.trim();
  if (!text) return 0;
  const id = nextToastId++;
  currentToast.value = {
    id,
    message: text,
    tone,
    durationMs: Math.max(1200, durationMs),
  };
  return id;
}

export function dismissToast(id?: number): void {
  if (id === undefined || currentToast.value?.id === id) {
    currentToast.value = null;
  }
}

export function useToast() {
  return {
    currentToast: readonly(currentToast),
    showToast,
    dismissToast,
  };
}
