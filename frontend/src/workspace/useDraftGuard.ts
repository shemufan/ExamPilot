import { onBeforeUnmount, onMounted } from "vue";
import { onBeforeRouteLeave, onBeforeRouteUpdate } from "vue-router";
export function useDraftGuard(dirty: () => boolean, message: string) {
  const allow = () => !dirty() || window.confirm(message);
  onBeforeRouteLeave(
    (to) => (to.path === "/auth" && to.query.expired === "1") || allow(),
  );
  onBeforeRouteUpdate((to, from) => to.fullPath === from.fullPath || allow());
  function unload(event: BeforeUnloadEvent) {
    if (dirty()) {
      event.preventDefault();
      event.returnValue = true;
    }
  }
  onMounted(() => window.addEventListener("beforeunload", unload));
  onBeforeUnmount(() => window.removeEventListener("beforeunload", unload));
  return allow;
}
