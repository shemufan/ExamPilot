<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";
import { mockEnabled } from "../api";
import { updateExamClock } from "../workspace/courses";
import {
  activeMode,
  studyModes,
  usePreferences,
} from "../workspace/preferences";
import { workspaceRoutes } from "../workspace/routes";
import { useSession } from "../workspace/session";

const { preferences, update } = usePreferences();
const { user, loadSession } = useSession();
let clockTimer: ReturnType<typeof setInterval> | undefined;
onMounted(() => {
  clockTimer = setInterval(updateExamClock, 30000);
  void loadSession().catch(() => {
    /* 首页和账号页会各自展示会话/服务状态 */
  });
});
onUnmounted(() => clearInterval(clockTimer));
</script>

<template>
  <div
    class="ep-shell"
    :data-theme="preferences.theme"
    :data-appearance="preferences.appearance"
  >
    <aside class="ep-sidebar">
      <RouterLink class="ep-brand" to="/"
        >ExamPilot <small>备考智驾</small></RouterLink
      >
      <nav aria-label="学习空间">
        <RouterLink to="/">学习概览</RouterLink>
        <RouterLink
          v-for="feature in workspaceRoutes"
          :key="feature.path"
          :to="feature.path"
        >
          {{ feature.meta.label }}
        </RouterLink>
        <RouterLink to="/health">服务状态</RouterLink>
      </nav>
    </aside>
    <div class="ep-workspace">
      <header class="ep-topbar">
        <div class="ep-mode" role="group" aria-label="学习模式">
          <button
            v-for="(mode, id) in studyModes"
            :key="id"
            type="button"
            :aria-pressed="activeMode === id"
            @click="update({ mode: id })"
          >
            {{ mode.label }}
          </button>
        </div>
        <span v-if="mockEnabled" class="ep-badge">本地 Mock</span>
        <RouterLink v-else class="ep-button" to="/auth">
          {{ user ? `账号 · ${user.nickname}` : "登录 / 注册" }}
        </RouterLink>
        <details class="ep-preferences">
          <summary>偏好设置</summary>
          <div class="ep-card ep-fields">
            <label
              ><input
                type="checkbox"
                :checked="preferences.autoSprint"
                @change="
                  update({
                    autoSprint: ($event.target as HTMLInputElement).checked,
                  })
                "
              />考前自动进入冲刺模式</label
            >
            <label
              >提前天数<select
                :value="preferences.sprintDays"
                @change="
                  update({
                    sprintDays: Number(
                      ($event.target as HTMLSelectElement).value,
                    ),
                  })
                "
              >
                <option :value="3">3 天</option>
                <option :value="5">5 天</option>
                <option :value="7">7 天</option>
              </select></label
            >
            <label
              >主题颜色<select
                :value="preferences.theme"
                @change="
                  update({
                    theme: ($event.target as HTMLSelectElement)
                      .value as typeof preferences.theme,
                  })
                "
              >
                <option value="blue">学习蓝</option>
                <option value="teal">沉静青</option>
                <option value="orange">暖橙</option>
              </select></label
            >
            <label
              >界面明暗<select
                :value="preferences.appearance"
                @change="
                  update({
                    appearance: ($event.target as HTMLSelectElement)
                      .value as typeof preferences.appearance,
                  })
                "
              >
                <option value="light">浅色</option>
                <option value="dark">夜间</option>
                <option value="system">跟随系统</option>
              </select></label
            >
          </div>
        </details>
      </header>
      <main id="main-content" class="ep-content"><slot /></main>
    </div>
  </div>
</template>
