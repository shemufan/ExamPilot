<script setup lang="ts">
import {
  Aim,
  Bell,
  Calendar,
  Collection,
  DataAnalysis,
  Document,
  Expand,
  Files,
  Fold,
  Grid,
  ArrowRight,
  Reading,
  Search,
  Setting,
  User,
} from "@element-plus/icons-vue";
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import TutorAssistant from "../features/tutor/TutorAssistant.vue";
import { useRoute, useRouter } from "vue-router";
import { apiClient, mockEnabled } from "../api";
import brandLogo from "../assets/logo.png";
import StudyModeSwitch from "../components/StudyModeSwitch.vue";
import LinkedJobStatus from "../components/LinkedJobStatus.vue";
import { navigationGroups, settingsSections } from "../workspace/navigation";
import type { components } from "../types/api.generated";
import { updateExamClock, useCourses } from "../workspace/courses";
import { findDraft } from "../features/assessment/answerDrafts";
import { activeMode, usePreferences } from "../workspace/preferences";
import {
  describeJob,
  jobDestinations,
  jobStatusRoute,
} from "../workspace/jobPresentation";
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
};
const destinations = [
  { path: "/", label: "学习概览" },
  ...workspaceRoutes.map((item) => ({
    path: item.path,
    label: item.meta.label,
  })),
];
const navGroups = navigationGroups.map((group) => ({
  title: group.title,
  links: group.paths.map((path) => ({
    ...destinations.find((item) => item.path === path)!,
    icon: icons[path],
  })),
}));
const { preferences, syncPreferences } = usePreferences();
const { user, loadSession } = useSession();
const { courses, selected, refresh, select } = useCourses();
const route = useRoute();
const showWorkspace = computed(
  () =>
    route.matched.length > 0 &&
    (route.name !== "auth" || mockEnabled || Boolean(user.value)),
);
const router = useRouter();
const settingsSection = computed(() =>
  settingsSections.find((item) => item.path === route.path),
);
const inSettings = computed(
  () => route.path === "/settings" || !!settingsSection.value,
);
watch(
  [() => route.query.course, courses],
  ([id, available]) => {
    if (typeof id === "string" && available.some((course) => course.id === id))
      select(id);
  },
  { immediate: true, flush: "sync" },
);
const search = ref("");
const searchOpen = ref(false);
const searchActiveIndex = ref(0);
const searchBox = ref<HTMLElement | null>(null);
const searchInput = ref<HTMLInputElement | null>(null);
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
function jobCourseNames(ids: string[]) {
  return ids
    .map((id) => courses.value.find((course) => course.id === id)?.name)
    .filter(Boolean)
    .join("、");
}
const jobActive = (job: Schema["Job"]) =>
  job.status === "running" || job.status === "pending";
const running = computed(() => jobs.value.filter(jobActive));
const unread = ref(0);
let lastJobRead = 0;
let loadedJobs = false;
// Job reads refresh session expiry on the server. Only refresh while the student is active.
let lastInteraction = 0;
function activity() {
  lastInteraction = Date.now();
  backgroundJobs();
}
function jobSubmitted() {
  lastJobRead = 0;
  activity();
}
function backgroundJobs() {
  if (
    !document.hidden &&
    user.value &&
    !mockEnabled &&
    Date.now() - lastInteraction < 30000 &&
    Date.now() - lastJobRead >
      (running.value.length || notifications.value?.open ? 4500 : 24000)
  )
    void loadJobs();
}
async function loadJobs() {
  if (!user.value) {
    jobs.value = [];
    jobsError.value = "";
    return;
  }
  if (mockEnabled || jobsLoading.value || document.hidden) return;
  lastJobRead = Date.now();
  if (notifications.value?.open) unread.value = 0;
  const userId = user.value.id;
  jobsLoading.value = true;
  jobsError.value = "";
  try {
    const result = await apiClient.get<Schema["JobList"]>("/jobs?limit=20");
    if (user.value?.id !== userId) return;
    const old = jobs.value;
    if (!notifications.value?.open && loadedJobs) {
      const completed = new Set(
        old.filter((j) => !jobActive(j)).map((j) => j.jobId),
      );
      unread.value += result.items.filter(
        (j) => !jobActive(j) && !completed.has(j.jobId),
      ).length;
    }
    loadedJobs = true;
    jobs.value = [...result.items].sort(
      (a, b) => Number(jobActive(b)) - Number(jobActive(a)),
    );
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
const actions = computed(() => {
  const id = selected.value?.id,
    quiz = findDraft(id);
  const target = (
    label: string,
    path: string,
    terms: string,
    params: Record<string, string> = {},
    hash = "",
  ) => ({
    label,
    terms,
    kind: "操作",
    path: router.resolve({ path, query: { course: id, ...params }, hash })
      .fullPath,
  });
  return [
    target("上传课程资料", "/materials", "上传 PDF", {}, "#upload-material"),
    target(
      quiz ? "继续未完成测验" : "按需诊断测验",
      "/assessment",
      "诊断 测验 测评 试题",
      quiz ? { assessment: quiz.assessment } : {},
    ),
    target("继续阅读", "/learning", "继续 阅读 讲义"),
    target("配置学习时间", "/availability", "时间 时段 排程"),
    target("查看复习计划", "/plan", "计划 日历"),
    target("回顾重点笔记", "/learning", "笔记 标注", {
      mode: "fragment",
      view: "notes",
    }),
  ];
});
const matches = computed(() => {
  const term = search.value.trim().toLocaleLowerCase();
  const pages = destinations
    .filter((item) => item.label.toLocaleLowerCase().includes(term))
    .map((item) => ({ ...item, kind: "页面" as const }));
  if (!term) return pages.slice(0, 6);
  return [
    ...(mockEnabled || user.value
      ? actions.value.filter((a) =>
          (a.terms + a.label).toLowerCase().includes(term),
        )
      : []),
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
  searchBox.value?.querySelector(".ep-search-results")?.scrollTo(0, 0);
});

function navigate(target: { path: string; courseId?: string }) {
  searchOpen.value = false;
  search.value = "";
  searchActiveIndex.value = 0;
  void router
    .push(
      target.courseId
        ? { path: target.path, query: { course: target.courseId } }
        : target.path,
    )
    .then((failure) => {
      if (!failure) document.getElementById("main-content")?.focus();
    });
}
function moveSearchSelection(step: number) {
  if (!matches.value.length) return;
  searchOpen.value = true;
  searchActiveIndex.value =
    (searchActiveIndex.value + step + matches.value.length) %
    matches.value.length;
  void nextTick(() =>
    searchBox.value
      ?.querySelector('[data-active="true"]')
      ?.scrollIntoView({ block: "nearest" }),
  );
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
  if (!showWorkspace.value) return;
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
    unread.value = 0;
    lastJobRead = 0;
    loadedJobs = false;
    jobsError.value = "";
    if (notifications.value) notifications.value.open = false;
    if (userId && !mockEnabled) {
      void loadJobs();
      void refresh();
      void syncPreferences().catch(() => {
        /* 偏好页展示同步错误。 */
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
let jobsTimer: ReturnType<typeof setInterval> | undefined;
let clockTimer: ReturnType<typeof setInterval> | undefined;
onMounted(() => {
  try {
    sidebarHidden.value =
      window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1";
  } catch {
    sidebarHidden.value = false;
  }
  activity();
  window.addEventListener("ep-job-submitted", jobSubmitted);
  window.addEventListener("pointerdown", activity);
  window.addEventListener("keydown", activity);
  jobsTimer = setInterval(backgroundJobs, 5000);
  document.addEventListener("visibilitychange", activity);
  clockTimer = setInterval(updateExamClock, 30000);
  window.addEventListener("keydown", keyboardSearch);
  document.addEventListener("click", closeNotificationsOnOutsideClick);
  void loadSession().catch(() => {
    /* 账号页显示会话错误。 */
  });
});
onUnmounted(() => {
  clearInterval(clockTimer);
  clearInterval(jobsTimer);
  window.removeEventListener("ep-job-submitted", jobSubmitted);
  window.removeEventListener("pointerdown", activity);
  window.removeEventListener("keydown", activity);
  document.removeEventListener("visibilitychange", activity);
  window.removeEventListener("keydown", keyboardSearch);
  document.removeEventListener("click", closeNotificationsOnOutsideClick);
});
</script>

<template>
  <div
    class="ep-shell"
    :class="{ 'ep-standalone': !showWorkspace }"
    :data-theme="preferences.theme"
    :data-appearance="preferences.appearance"
    :data-mode="activeMode"
    :data-sidebar="sidebarHidden ? 'hidden' : 'open'"
  >
    <a href="#main-content" class="ep-skip">跳到主要内容</a>
    <aside v-if="showWorkspace" class="ep-sidebar" :aria-hidden="sidebarHidden">
      <RouterLink class="ep-brand" to="/">
        <span class="ep-brand-mark">
          <img
            :src="brandLogo"
            alt=""
            class="ep-brand-logo"
            aria-hidden="true"
          />
        </span>
        <span class="ep-brand-title">ExamPilot</span>
      </RouterLink>
      <div class="ep-sidebar-main">
        <nav
          v-for="group in navGroups"
          :key="group.title"
          :aria-label="group.title"
        >
          <span class="ep-nav-label">{{ group.title }}</span>
          <RouterLink
            v-for="item in group.links"
            :key="item.path"
            :to="item.path"
          >
            <component :is="item.icon" class="ep-icon" aria-hidden="true" />
            <span>{{ item.label }}</span>
          </RouterLink>
        </nav>
      </div>
      <nav aria-label="工作区设置" class="ep-sidebar-tools">
        <RouterLink to="/settings" :class="{ 'is-section': inSettings }">
          <Setting class="ep-icon" aria-hidden="true" />设置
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
          ><strong>{{ user || mockEnabled ? "个人中心" : accountName }}</strong
          ><small>{{
            user || mockEnabled ? accountName : "未登录"
          }}</small></span
        >
        <ArrowRight class="ep-icon" aria-hidden="true" />
      </RouterLink>
    </aside>
    <div class="ep-workspace">
      <header
        v-if="showWorkspace"
        class="ep-topbar"
        :class="{ 'availability-topbar': route.path === '/availability' }"
      >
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
            <img
              :src="brandLogo"
              alt=""
              class="ep-brand-logo"
              aria-hidden="true"
            />
          </span>
          <span>ExamPilot</span>
        </RouterLink>
        <nav
          v-if="
            inSettings &&
            !['/availability', '/preferences'].includes(route.path)
          "
          class="ep-crumb"
          aria-label="面包屑"
        >
          <RouterLink v-if="settingsSection" to="/settings"
            >设置中心</RouterLink
          >
          <span v-else>设置</span><span aria-hidden="true">/</span>
          <strong aria-current="page">{{
            settingsSection?.label ?? "设置中心"
          }}</strong>
        </nav>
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
              aria-label="搜索课程、页面或操作"
              placeholder="搜索课程、页面或操作…"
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
            <p v-if="!matches.length" role="status">
              没有匹配的课程、页面或操作
            </p>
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
        <span class="ep-sync-state"
          ><i></i
          >{{ mockEnabled ? "本地演示" : user ? "已登录" : "访客模式" }}</span
        >
        <details
          ref="notifications"
          class="ep-notifications"
          @toggle="notifications?.open && loadJobs()"
          @keydown.esc.stop="notifications && (notifications.open = false)"
        >
          <summary
            aria-label="任务动态"
            :title="
              running.length
                ? '处理中 ' + running.length + ' 项'
                : unread
                  ? '有新的任务结果'
                  : '任务动态'
            "
          >
            <Bell class="ep-icon" aria-hidden="true" /><span
              v-if="running.length || unread"
              class="job-count"
              aria-live="polite"
              >{{ running.length || unread }}</span
            >
          </summary>
          <section class="ep-card ep-notification-panel" aria-label="最近任务">
            <h2>任务动态</h2>
            <p v-if="running.length" role="status">
              {{ running.length }} 项处理中，可离开当前页面
            </p>
            <button v-if="jobsError" @click="loadJobs">重新读取</button>
            <p v-if="jobsLoading && !jobs.length" role="status">
              正在加载任务…
            </p>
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
                  :to="jobStatusRoute(job)"
                  @click="notifications && (notifications.open = false)"
                  >{{ jobDestinations[job.kind].label }}</RouterLink
                >
                <div class="ep-job-details">
                  <span class="ep-badge" :data-state="job.status">{{
                    describeJob(job)
                  }}</span>
                  <small class="ep-muted">
                    {{ jobCourseNames(job.courseIds) || "课程范围" }} ·
                    {{
                      new Date(job.createdAt).toLocaleString("zh-CN", {
                        timeZone: "Asia/Shanghai",
                      })
                    }}
                  </small>
                </div>
              </li>
            </ul>
          </section>
        </details>
      </header>
      <main
        id="main-content"
        :class="{ 'ep-content': showWorkspace }"
        tabindex="-1"
      >
        <LinkedJobStatus v-if="showWorkspace" /><slot />
      </main>
    </div>
    <TutorAssistant v-if="showWorkspace" :key="user?.id ?? 'demo'" />
  </div>
</template>

<style scoped>
.job-count {
  position: absolute;
  right: -3px;
  top: -3px;
  background: var(--primary, #2456c3);
  color: white;
  font-size: 11px;
  min-width: 17px;
  padding: 0 4px;
  line-height: 17px;
  border-radius: 9px;
  text-align: center;
}
.ep-notification-panel {
  max-height: min(65vh, 540px);
  overflow: auto;
}

.ep-shell.ep-standalone {
  display: block;
}

.availability-topbar {
  height: 64px;
  flex-wrap: nowrap;
}
@media (max-width: 920px) {
  .availability-topbar .ep-topbar-brand,
  .availability-topbar .ep-sync-state {
    display: none;
  }
  .availability-topbar .ep-search {
    flex: 1;
    min-width: 44px;
  }
  .availability-topbar :deep(.ep-mode button) {
    padding-inline: 6px;
  }
}
@media (max-width: 540px) {
  .availability-topbar {
    padding-inline: 8px;
    gap: 4px;
  }
  .availability-topbar :deep(.ep-mode button[aria-pressed]) {
    font-size: 0;
    gap: 0;
    min-width: 32px;
    padding: 6px;
  }
  .availability-topbar :deep(.ep-mode button svg) {
    display: block;
    width: 16px;
    height: 16px;
  }
  .availability-topbar .ep-search-results {
    position: fixed;
    top: 60px;
    left: 10px;
    right: 10px;
    width: auto;
  }
  .availability-topbar .ep-search form {
    padding-inline: 6px;
    gap: 4px;
  }
}
</style>
