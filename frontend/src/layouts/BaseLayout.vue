<script setup lang="ts">
import {
  Aim,
  Bell,
  Calendar,
  ChatDotRound,
  Collection,
  DataAnalysis,
  Document,
  Expand,
  Files,
  Fold,
  Grid,
  Lock,
  Reading,
  Search,
  Setting,
  Timer,
  User,
} from "@element-plus/icons-vue";
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { apiClient, mockEnabled } from "../api";
import StudyModeSwitch from "../components/StudyModeSwitch.vue";
import PreferencesView from "../features/preferences/PreferencesView.vue";
import type { components } from "../types/api.generated";
import { updateExamClock, useCourses } from "../workspace/courses";
import { activeMode, usePreferences } from "../workspace/preferences";
import { workspaceRoutes } from "../workspace/routes";
import { useSession } from "../workspace/session";

const icons = {
  "/": Grid,
  "/courses": Collection,
  "/materials": Files,
  "/assessment": Aim,
  "/learning": Reading,
  "/plan": Calendar,
  "/progress": DataAnalysis,
  "/tutor": ChatDotRound,
  "/availability": Timer,
  "/consents": Lock,
  "/preferences": Setting,
};
const destinations = [
  { path: "/", label: "学习概览" },
  ...workspaceRoutes
    .filter((item) => item.path !== "/auth")
    .map((item) => ({ path: item.path, label: item.meta.label })),
];
const mainLinks = destinations.filter(
  (item) => !["/availability", "/consents", "/preferences"].includes(item.path),
);
const toolLinks = destinations.filter((item) => !mainLinks.includes(item));
const { preferences, syncPreferences } = usePreferences();
const { user, loadSession } = useSession();
const { courses, refresh, select } = useCourses();
const route = useRoute();
const router = useRouter();
const search = ref("");
const searchOpen = ref(false);
const searchActiveIndex = ref(0);
const searchBox = ref<HTMLElement | null>(null);
const searchInput = ref<HTMLInputElement | null>(null);
const preferencesDialog = ref<HTMLDialogElement | null>(null);
const preferencesOpen = ref(false);
const notifications = ref<HTMLDetailsElement | null>(null);
const SIDEBAR_STORAGE_KEY = "ep-sidebar-hidden";
const sidebarHidden = ref(false);
function toggleSidebar() {
  sidebarHidden.value = !sidebarHidden.value;
  try {
    window.localStorage.setItem(
      SIDEBAR_STORAGE_KEY,
      sidebarHidden.value ? "1" : "0",
    );
  } catch {
    /* 忽略浏览器本地存储限制 */
  }
}
type Schema = components["schemas"];
const jobs = ref<Schema["Job"][]>([]);
const jobsLoading = ref(false);
const jobsError = ref("");
const jobLinks: Record<Schema["JobKind"], { label: string; path: string }> = {
  material_processing: { label: "资料处理", path: "/materials" },
  assessment_generation: { label: "测评生成", path: "/assessment" },
  plan_generation: { label: "计划生成", path: "/plan" },
  replan: { label: "计划调整", path: "/plan" },
  course_question: { label: "资料问答", path: "/tutor" },
};
const jobStates: Record<Schema["JobStatus"], string> = {
  pending: "等待处理",
  running: "处理中",
  succeeded: "已完成",
  failed: "处理失败",
  cancelled: "已取消",
};
async function openPreferences() {
  preferencesOpen.value = true;
  await nextTick();
  const dialog = preferencesDialog.value;
  if (dialog && !dialog.open) dialog.showModal();
}
async function loadJobs() {
  if (!user.value) {
    jobs.value = [];
    jobsError.value = "";
    return;
  }
  if (!notifications.value?.open || mockEnabled || jobsLoading.value) return;
  const userId = user.value.id;
  jobsLoading.value = true;
  jobsError.value = "";
  try {
    const result = await apiClient.get<Schema["JobList"]>("/jobs?limit=5");
    if (user.value?.id !== userId) return;
    jobs.value = result.items;
  } catch (cause) {
    if (user.value?.id !== userId) return;
    jobsError.value =
      cause instanceof Error ? cause.message : "暂时无法读取任务动态。";
  } finally {
    jobsLoading.value = false;
  }
}
const accountName = computed(
  () => user.value?.nickname ?? (mockEnabled ? "Xxx" : "登录 / 注册"),
);
const matches = computed(() => {
  const term = search.value.trim().toLocaleLowerCase();
  const pages = destinations
    .filter((item) => item.label.toLocaleLowerCase().includes(term))
    .map((item) => ({ ...item, kind: "页面" as const }));
  if (!term) return pages.slice(0, 6);
  return [
    ...(mockEnabled || user.value ? courses.value : [])
      .filter((course) => course.name.toLocaleLowerCase().includes(term))
      .map((course) => ({
        path: "/courses",
        label: course.name,
        courseId: course.id,
        kind: "课程" as const,
      })),
    ...pages,
  ].slice(0, 8);
});

watch(matches, () => {
  searchActiveIndex.value = 0;
});

function navigate(target: { path: string; courseId?: string }) {
  if (target.courseId) select(target.courseId);
  searchOpen.value = false;
  search.value = "";
  searchActiveIndex.value = 0;
  if (target.path === "/preferences") {
    void openPreferences();
    return;
  }
  void router
    .push(target.path)
    .then(() => document.getElementById("main-content")?.focus());
}
function moveSearchSelection(step: number) {
  if (!matches.value.length) return;
  searchOpen.value = true;
  searchActiveIndex.value =
    (searchActiveIndex.value + step + matches.value.length) %
    matches.value.length;
}
function submitSearch() {
  const target = matches.value[searchActiveIndex.value] ?? matches.value[0];
  if (target) navigate(target);
}
function closeSearch(event: FocusEvent) {
  if (
    event.relatedTarget instanceof Node &&
    searchBox.value?.contains(event.relatedTarget)
  )
    return;
  searchOpen.value = false;
}
function keyboardSearch(event: KeyboardEvent) {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    searchOpen.value = true;
    searchInput.value?.focus();
  }
}
function closeNotificationsOnOutsideClick(event: MouseEvent) {
  if (
    notifications.value?.open &&
    event.target instanceof Node &&
    !notifications.value.contains(event.target)
  ) {
    notifications.value.open = false;
  }
}
watch(
  () => [preferences.value.appearance, preferences.value.theme] as const,
  ([appearance, theme]) => {
    document.documentElement.dataset.appearance = appearance;
    document.documentElement.dataset.theme = theme;
  },
  { immediate: true },
);
watch(
  () => user.value?.id,
  (userId) => {
    jobs.value = [];
    jobsError.value = "";
    if (notifications.value) notifications.value.open = false;
    if (userId && !mockEnabled) {
      void syncPreferences().catch(() => {
        /* 偏好弹窗或偏好页展示同步错误。 */
      });
    }
  },
);
watch(
  () => route.fullPath,
  () => {
    searchOpen.value = false;
    search.value = "";
    if (notifications.value) notifications.value.open = false;
  },
);
let clockTimer: ReturnType<typeof setInterval> | undefined;
onMounted(() => {
  try {
    sidebarHidden.value =
      window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1";
  } catch {
    sidebarHidden.value = false;
  }
  clockTimer = setInterval(updateExamClock, 30000);
  window.addEventListener("keydown", keyboardSearch);
  document.addEventListener("click", closeNotificationsOnOutsideClick);
  void loadSession().catch(() => {
    /* 账号页显示会话错误。 */
  });
});
onUnmounted(() => {
  clearInterval(clockTimer);
  window.removeEventListener("keydown", keyboardSearch);
  document.removeEventListener("click", closeNotificationsOnOutsideClick);
});
</script>

<template>
  <div
    class="ep-shell"
    :data-theme="preferences.theme"
    :data-appearance="preferences.appearance"
    :data-mode="activeMode"
    :data-sidebar="sidebarHidden ? 'hidden' : 'open'"
  >
    <a href="#main-content" class="ep-skip">跳到主要内容</a>
    <aside class="ep-sidebar" :aria-hidden="sidebarHidden">
      <RouterLink class="ep-brand" to="/">
        <span class="ep-brand-mark">
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path
              d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"
            />
            <path d="M20 3v4" />
            <path d="M22 5h-4" />
            <path d="M4 17v2" />
            <path d="M5 18H3" />
          </svg>
        </span>
        <span class="ep-brand-title">ExamPilot</span>
      </RouterLink>
      <nav aria-label="学习工作区" class="ep-sidebar-main">
        <span class="ep-nav-label">学习空间</span>
        <RouterLink v-for="item in mainLinks" :key="item.path" :to="item.path">
          <component
            :is="icons[item.path as keyof typeof icons]"
            class="ep-icon"
            aria-hidden="true"
          />
          <span>{{ item.label }}</span>
        </RouterLink>
      </nav>
      <nav aria-label="工作区设置" class="ep-sidebar-tools">
        <span class="ep-nav-label">管理与设置</span>
        <RouterLink
          v-for="item in toolLinks.filter(
            (link) => link.path !== '/preferences',
          )"
          :key="item.path"
          :to="item.path"
        >
          <component
            :is="icons[item.path as keyof typeof icons]"
            class="ep-icon"
            aria-hidden="true"
          />
          <span>{{ item.label }}</span>
        </RouterLink>
        <RouterLink to="/preferences" custom v-slot="{ href }">
          <a
            :href="href"
            aria-haspopup="dialog"
            @click.exact.prevent="openPreferences"
          >
            <Setting class="ep-icon" aria-hidden="true" />偏好设置
          </a>
        </RouterLink>
      </nav>
      <RouterLink class="ep-account" to="/auth">
        <span class="ep-avatar"
          ><template v-if="user || mockEnabled">{{
            accountName.slice(0, 1)
          }}</template
          ><User v-else aria-hidden="true"
        /></span>
        <span
          ><strong>{{ accountName }}</strong
          ><small>{{ user || mockEnabled ? "已登录" : "未登录" }}</small></span
        >
      </RouterLink>
    </aside>
    <div class="ep-workspace">
      <header class="ep-topbar">
        <button
          type="button"
          class="ep-sidebar-toggle"
          :aria-expanded="!sidebarHidden"
          :aria-label="sidebarHidden ? '展开侧边栏' : '隐藏侧边栏'"
          :title="sidebarHidden ? '展开侧边栏' : '隐藏侧边栏'"
          @click="toggleSidebar"
        >
          <Expand v-if="sidebarHidden" class="ep-icon" aria-hidden="true" />
          <Fold v-else class="ep-icon" aria-hidden="true" />
        </button>
        <RouterLink v-if="sidebarHidden" class="ep-topbar-brand" to="/">
          <span class="ep-brand-mark ep-brand-mark-sm">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path
                d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"
              />
              <path d="M20 3v4" />
              <path d="M22 5h-4" />
              <path d="M4 17v2" />
              <path d="M5 18H3" />
            </svg>
          </span>
          <span>ExamPilot</span>
        </RouterLink>
        <div
          ref="searchBox"
          class="ep-search"
          @focusout="closeSearch"
          @keydown.esc.stop="
            searchOpen = false;
            searchInput?.focus();
          "
        >
          <form role="search" @submit.prevent="submitSearch">
            <Search class="ep-icon" aria-hidden="true" />
            <input
              ref="searchInput"
              v-model="search"
              type="search"
              aria-label="搜索课程或页面"
              placeholder="搜索课程或页面…"
              aria-controls="workspace-search-results"
              @focus="
                searchOpen = true;
                if (user && !courses.length) void refresh();
              "
              @input="searchOpen = true"
              @keydown.down.prevent="moveSearchSelection(1)"
              @keydown.up.prevent="moveSearchSelection(-1)"
            />
            <kbd>Ctrl K</kbd>
          </form>
          <div
            v-show="searchOpen"
            id="workspace-search-results"
            class="ep-search-results"
          >
            <p v-if="!matches.length" role="status">没有匹配的页面或课程</p>
            <button
              v-for="(item, index) in matches"
              :key="('courseId' in item ? item.courseId : '') + item.path"
              type="button"
              :data-active="index === searchActiveIndex"
              @mouseenter="searchActiveIndex = index"
              @click="navigate(item)"
            >
              <Document class="ep-icon" aria-hidden="true" />
              <span class="ep-search-label">{{ item.label }}</span>
              <span class="ep-badge">{{ item.kind }}</span>
            </button>
          </div>
        </div>
        <StudyModeSwitch class="ep-mode-top" label="学习模式" />
        <RouterLink
          v-if="mockEnabled"
          to="/health"
          class="ep-button ep-btn-sm tone-amber"
          aria-label="本地演示服务状态"
          ><Files class="ep-icon" aria-hidden="true" />本地原型</RouterLink
        >
        <RouterLink
          v-else
          to="/health"
          class="ep-button ep-btn-sm tone-indigo ep-service-link"
          >服务状态</RouterLink
        >
        <span class="ep-sync-state"
          ><i></i
          >{{ mockEnabled ? "本地演示" : user ? "已登录" : "访客模式" }}</span
        >
        <details
          ref="notifications"
          class="ep-notifications"
          @toggle="loadJobs"
          @keydown.esc.stop="notifications && (notifications.open = false)"
        >
          <summary aria-label="任务动态">
            <Bell class="ep-icon" aria-hidden="true" />
          </summary>
          <section class="ep-card ep-notification-panel" aria-label="最近任务">
            <h2>任务动态</h2>
            <p v-if="jobsLoading" role="status">正在加载任务…</p>
            <p v-else-if="jobsError" role="alert">{{ jobsError }}</p>
            <p v-else-if="!jobs.length" class="ep-muted">
              {{ mockEnabled || user ? "暂无后台任务" : "登录后查看任务动态" }}
            </p>
            <ul v-else class="ep-list">
              <li
                v-for="job in jobs"
                :key="job.jobId"
                class="ep-row-card ep-card-head"
              >
                <RouterLink
                  class="ep-button ep-btn-sm tone-teal"
                  :to="jobLinks[job.kind].path"
                  @click="notifications && (notifications.open = false)"
                  >{{ jobLinks[job.kind].label }}</RouterLink
                >
                <span class="ep-badge" :data-state="job.status">{{
                  jobStates[job.status]
                }}</span>
              </li>
            </ul>
          </section>
        </details>
      </header>
      <main id="main-content" class="ep-content" tabindex="-1"><slot /></main>
    </div>
    <dialog
      ref="preferencesDialog"
      class="ep-dialog"
      aria-labelledby="dialog-preferences-title"
      @close="preferencesOpen = false"
      @click.self="preferencesDialog?.close()"
    >
      <PreferencesView
        v-if="preferencesOpen"
        embedded
        @close="preferencesDialog?.close()"
      />
    </dialog>
  </div>
</template>
