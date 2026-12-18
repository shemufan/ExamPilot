<script setup lang="ts">
import {
  Check,
  Edit,
  FolderOpened,
  VideoPlay,
  View,
} from "@element-plus/icons-vue";
import { ref } from "vue";
import type { components } from "../../types/api.generated";
import { planDisplayName } from "./courseScope";

type Schema = components["schemas"];

const props = defineProps<{
  activePlan: Schema["PlanVersion"] | null;
  versions: readonly Schema["PlanVersionSummary"][];
  drafts: readonly Schema["PlanDraftSummary"][];
  viewingVersionId: string | null;
  viewingDraftId: string | null;
  courseNameMap: Readonly<Record<string, string>>;
  busy: boolean;
}>();

const emit = defineEmits<{
  viewActive: [];
  inspectVersion: [versionId: string];
  activateVersion: [versionId: string];
  renameVersion: [payload: { id: string; name: string }];
  openDraft: [draftId: string];
  openChat: [];
}>();

const editingId = ref("");
const editingName = ref("");

function startRename(item: {
  id: string;
  name?: string | null;
  versionNumber: number;
}) {
  editingId.value = item.id;
  editingName.value = planDisplayName(item);
}

function cancelRename() {
  editingId.value = "";
  editingName.value = "";
}

function submitRename(id: string) {
  const trimmed = editingName.value.trim();
  if (!trimmed) return;
  emit("renameVersion", { id, name: trimmed });
  editingId.value = "";
  editingName.value = "";
}

function formatDate(iso: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));
}

function courseLabels(ids: readonly string[]) {
  return ids.map((id) => props.courseNameMap[id] ?? id.slice(0, 6));
}
</script>

<template>
  <section class="plan-library" aria-label="命名方案库">
    <header class="library-head">
      <div>
        <h2>我的计划方案</h2>
        <small class="ep-muted"
          >支持自定义名称管理多套方案，随时参考预览或切换执行</small
        >
      </div>
      <button
        type="button"
        class="ep-btn-sm tone-teal"
        @click="emit('openChat')"
      >
        + 新建方案
      </button>
    </header>

    <div class="library-body">
      <div v-if="drafts.length" class="library-section">
        <span class="library-kicker">待确认草案（{{ drafts.length }}）</span>
        <article
          v-for="item in drafts"
          :key="item.draftId"
          class="scheme-card"
          :data-selected="viewingDraftId === item.draftId"
        >
          <div class="scheme-top">
            <strong>{{ item.name || "未命名计划草案" }}</strong>
            <span
              class="ep-badge"
              :data-state="item.canConfirm ? 'ready' : 'pending'"
            >
              {{
                item.stale ? "需更新" : item.canConfirm ? "可确认" : "有冲突"
              }}
            </span>
          </div>
          <div class="scheme-courses">
            <span
              v-for="label in courseLabels(item.courseIds)"
              :key="label"
              class="scheme-course-tag"
            >
              {{ label }}
            </span>
          </div>
          <p v-if="item.strategySummary" class="scheme-summary">
            {{ item.strategySummary }}
          </p>
          <div class="scheme-foot">
            <small class="ep-muted">{{ formatDate(item.createdAt) }}</small>
            <button
              type="button"
              class="ep-btn-sm primary"
              :disabled="busy"
              @click="emit('openDraft', item.draftId)"
            >
              预览草案
            </button>
          </div>
        </article>
      </div>

      <div class="library-section">
        <span class="library-kicker">已保存方案（{{ versions.length }}）</span>
        <p v-if="!versions.length" class="ep-empty">
          还没有已发布的计划方案，去右侧「AI 对话」定制你的第一个方案吧。
        </p>
        <article
          v-for="item in versions"
          :key="item.id"
          class="scheme-card"
          :data-active="item.status === 'active'"
          :data-selected="
            (!viewingDraftId &&
              ((viewingVersionId && viewingVersionId === item.id) ||
                (!viewingVersionId && activePlan?.id === item.id))) ||
            undefined
          "
        >
          <form
            v-if="editingId === item.id"
            class="rename-form"
            @submit.prevent="submitRename(item.id)"
          >
            <input
              v-model="editingName"
              type="text"
              maxlength="120"
              class="ep-control rename-input"
              aria-label="修改方案名称"
              required
            />
            <button type="submit" class="ep-btn-sm primary" :disabled="busy">
              <Check class="ep-icon" aria-hidden="true" />保存
            </button>
            <button type="button" class="ep-btn-sm" @click="cancelRename">
              取消
            </button>
          </form>
          <div v-else class="scheme-top">
            <div class="scheme-title-wrap">
              <FolderOpened class="ep-icon scheme-icon" aria-hidden="true" />
              <strong
                class="scheme-title-text"
                title="双击可修改方案名称"
                @dblclick="startRename(item)"
                >{{ planDisplayName(item) }}</strong
              >
              <button
                type="button"
                class="rename-trigger"
                aria-label="重命名方案"
                title="重命名方案"
                :disabled="busy"
                @click="startRename(item)"
              >
                <Edit class="ep-icon" aria-hidden="true" />
              </button>
            </div>
            <span
              class="ep-badge"
              :data-state="item.status === 'active' ? 'ready' : undefined"
            >
              {{
                item.status === "active" ? "执行中" : `V${item.versionNumber}`
              }}
            </span>
          </div>

          <div class="scheme-courses">
            <span
              v-for="label in courseLabels(item.courseIds)"
              :key="label"
              class="scheme-course-tag"
            >
              {{ label }}
            </span>
          </div>

          <p v-if="item.userInstruction" class="scheme-prompt">
            诉求：{{ item.userInstruction }}
          </p>
          <p v-if="item.strategySummary" class="scheme-summary">
            {{ item.strategySummary }}
          </p>

          <div class="scheme-foot">
            <small class="ep-muted"
              >确认于 {{ formatDate(item.confirmedAt) }}</small
            >
            <div class="scheme-actions">
              <button
                v-if="item.status === 'active'"
                type="button"
                class="ep-btn-sm"
                :disabled="busy"
                @click="emit('viewActive')"
              >
                <View class="ep-icon" aria-hidden="true" />查看当前
              </button>
              <template v-else>
                <button
                  type="button"
                  class="ep-btn-sm"
                  :disabled="busy"
                  @click="emit('inspectVersion', item.id)"
                >
                  <View class="ep-icon" aria-hidden="true" />参考预览
                </button>
                <button
                  type="button"
                  class="ep-btn-sm tone-teal"
                  :disabled="busy"
                  @click="emit('activateVersion', item.id)"
                >
                  <VideoPlay class="ep-icon" aria-hidden="true" />切换执行
                </button>
              </template>
            </div>
          </div>
        </article>
      </div>
    </div>
  </section>
</template>

<style scoped>
.plan-library {
  display: flex;
  flex-direction: column;
  height: calc(100dvh - 126px);
  min-height: 600px;
  max-height: 920px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  box-shadow: var(--shadow);
  overflow: hidden;
}
.library-head {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 14px;
  border-bottom: 1px solid var(--line);
  background: var(--surface-alt);
}
.library-head h2 {
  font-size: 15px;
  margin: 0;
}
.library-head small {
  font-size: 12px;
}
.library-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  scrollbar-width: thin;
  padding: 14px;
  display: grid;
  align-content: start;
  gap: 16px;
}
.library-section {
  display: grid;
  gap: 10px;
}
.library-kicker {
  font-size: var(--text-caption);
  font-weight: 650;
  color: var(--muted);
}
.scheme-card {
  display: grid;
  gap: 8px;
  padding: 12px;
  border-radius: 12px;
  border: 1px solid var(--line);
  background: var(--surface-alt);
  transition:
    border-color var(--ease),
    background var(--ease);
}
.scheme-card[data-active="true"] {
  border-inline-start: 3px solid var(--positive);
}
.scheme-card[data-selected="true"] {
  border-color: var(--accent);
  background: var(--soft);
}
.scheme-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.scheme-title-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.scheme-title-text {
  cursor: text;
  border-radius: 5px;
  padding: 1px 3px;
  margin: -1px -3px;
}
.scheme-title-text:hover {
  background: color-mix(in srgb, var(--accent) 10%, transparent);
}
.scheme-icon {
  color: var(--accent);
}
.rename-trigger {
  min-height: 24px;
  width: 24px;
  padding: 0;
  border-color: transparent;
  background: transparent;
  color: var(--muted);
}
.rename-trigger:hover {
  color: var(--accent);
  background: var(--surface);
}
.rename-form {
  display: flex;
  align-items: center;
  gap: 6px;
}
.rename-input {
  flex: 1;
  min-height: 30px;
  padding: 4px 8px;
  font-size: var(--text-ui);
}
.scheme-courses {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.scheme-course-tag {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--surface);
  border: 1px solid var(--line-soft);
  font-size: 11.5px;
  color: var(--muted);
}
.scheme-prompt {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--accent);
}
.scheme-summary {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--muted);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.scheme-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 6px;
  border-top: 1px solid var(--line-soft);
}
.scheme-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
@media (max-width: 1120px) {
  .plan-library {
    height: auto;
    min-height: 400px;
    max-height: none;
  }
}
</style>
