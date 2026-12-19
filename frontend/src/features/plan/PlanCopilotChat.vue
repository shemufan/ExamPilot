<script setup lang="ts">
import {
  ArrowDown,
  Check,
  Clock,
  Delete,
  Lock,
  MagicStick,
  Promotion,
  Refresh,
  Setting,
  Warning,
} from "@element-plus/icons-vue";
import { computed, nextTick, ref, watch } from "vue";
import type { RouteLocationRaw } from "vue-router";
import ConsentAction from "../consents/ConsentAction.vue";
import type { components } from "../../types/api.generated";
import {
  defaultPlanNameForCourses,
  describePlanningStage,
  planDisplayName,
} from "./courseScope";
import type { ProactiveSwitchRisk, SwitchGuardAction } from "./chatGuards";

type Schema = components["schemas"];

export type ChatMode = "auto" | "plan" | "qa";

export interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  createdAt: number;
  planName?: string;
  courseNames?: string[];
  scopeMode?: "continue" | "fresh";
  intent?: "plan" | "plan_inspect" | "course_question" | "chitchat";
  routedBy?: "llm" | "fallback";
  originalPrompt?: string;
  suggestedAction?:
    | "none"
    | "generate_plan"
    | "open_materials"
    | "open_availability";
  sources?: Array<{ materialId: string; fileName: string; page: number }>;
  needsQaConsentCourseId?: string;
  canRetryFresh?: boolean;
  content: string;
  displayedContent?: string;
  status?: "thinking" | "streaming" | "done" | "error";
  startedAt?: number;
  elapsedSeconds?: number;
  activeStage?: string;
  stageHistory?: Array<{
    stage: string;
    title: string;
    detail: string;
    done: boolean;
  }>;
  thinkingSteps?: string[];
  thinkingOpen?: boolean;
  draftId?: string;
  errorMessage?: string;
  canRetry?: boolean;
  canSwitchAuto?: boolean;
  guardTitle?: string;
  guardActions?: SwitchGuardAction[];
  transient?: boolean;
  restored?: boolean;
}

const props = defineProps<{
  plannableCourses: readonly Schema["Course"][];
  expiredCourses: readonly Schema["Course"][];
  unscheduledCourses: readonly Schema["Course"][];
  selectedCourseIds: readonly string[];
  planName: string;
  chatMode: ChatMode;
  scopeMode: "continue" | "fresh";
  hasActivePlan: boolean;
  activePlan: Schema["PlanVersion"] | null;
  remoteDraft: Schema["PlanDraft"] | null;
  activeDraftSelected: boolean;
  availability: Schema["Availability"] | null;
  timeIssue: { blocked: boolean; target: string; message: string } | null;
  timeError: string;
  checkingTime: boolean;
  planConsentReady: boolean | null;
  consentCheckFailed: boolean;
  alternativePlanConsent: Schema["ModelConsent"] | null;
  availabilityLink: RouteLocationRaw;
  turns: readonly ChatTurn[];
  busy: boolean;
  pendingJobId: string;
  planProgress?: string;
  cancellingPlan?: boolean;
  overdueCount: number;
  conflictCount: number;
  weeklyAvailableHours: number;
  mockEnabled: boolean;
  activeThreadLabel?: string;
  loadingHistory?: boolean;
  switchRisk?: ProactiveSwitchRisk | null;
  activePlanAllCompleted?: boolean;
}>();

const emit = defineEmits<{
  "update:planName": [value: string];
  "update:chatMode": [value: ChatMode];
  "update:scopeMode": [value: "continue" | "fresh"];
  send: [payload: { instruction: string; forcePlan?: boolean }];
  skipStream: [turnId: string];
  toggleThinking: [turnId: string];
  retryJob: [];
  cancelPlan: [];
  retryFresh: [instruction: string];
  retryAuto: [instruction: string];
  guardAction: [
    payload: { action: SwitchGuardAction; prompt: string; turnId: string },
  ];
  qaConsentGranted: [payload: { courseId: string; question: string }];
  checkTime: [];
  checkConsent: [];
  applyConsentScope: [ids: string[]];
  consentGranted: [];
  previewDraft: [draftId?: string];
  confirmDraft: [planName?: string];
  rejectDraft: [];
  openIssues: [];
  openSettings: [];
  clearChat: [];
  quickOverdueReplan: [];
}>();

const promptInput = ref("");
const threadRef = ref<HTMLElement | null>(null);
const draftConfirmName = ref("");
const editingDraftName = ref(false);
const draftNameInputRef = ref<HTMLInputElement | null>(null);

const selectedCourses = computed(() =>
  props.plannableCourses.filter((c) => props.selectedCourseIds.includes(c.id)),
);

watch(
  () => [props.remoteDraft?.draftId, props.remoteDraft?.name, props.planName],
  () => {
    if (editingDraftName.value) return;
    draftConfirmName.value =
      props.remoteDraft?.name?.trim() ||
      props.planName.trim() ||
      defaultPlanNameForCourses(selectedCourses.value);
  },
  { immediate: true },
);

const greetingHeadline = computed(() => {
  const hour = new Date().getHours();
  if (hour < 6) return "夜深了";
  if (hour < 11) return "早上好";
  if (hour < 14) return "中午好";
  if (hour < 18) return "下午好";
  return "晚上好";
});

const courseNameMap = computed(() =>
  Object.fromEntries(
    [
      ...props.plannableCourses,
      ...props.expiredCourses,
      ...props.unscheduledCourses,
    ].map((c) => [c.id, c.name]),
  ),
);

const promptPresets = [
  "制定本周复习计划，合理分配每日任务",
  "优先攻克薄弱知识点，重点课程多安排时间",
  "工作日轻松复习概念，周末集中专项练习",
] as const;

const canSend = computed(() => {
  if (props.mockEnabled) return !props.busy;
  if (props.busy || Boolean(props.pendingJobId)) return false;
  if (!selectedCourses.value.length) return false;
  if (props.chatMode === "plan") {
    return !props.timeIssue?.blocked && !props.timeError && !props.checkingTime;
  }
  return true;
});

const needsBlockerBar = computed(() => {
  if (props.mockEnabled) return false;
  if (!selectedCourses.value.length) return true;
  if (props.chatMode === "qa") return false;
  return (
    Boolean(props.timeIssue?.blocked) ||
    Boolean(props.timeError) ||
    props.planConsentReady === false ||
    props.consentCheckFailed
  );
});

const composerPlaceholder = computed(() => {
  if (props.chatMode === "plan")
    return "描述你的排程要求（如：周末多练题、薄弱点放前面）…";
  if (props.chatMode === "qa") return "问问当前复习范围、课件章节或知识点概念…";
  return "安排这周复习，或询问当前计划与课件内容…";
});

function submitPrompt(preset?: string) {
  const text = (preset ?? promptInput.value).trim();
  if (!canSend.value) return;
  if (!preset) promptInput.value = "";
  emit("send", {
    instruction: text || "结合所选课程考期与当前学情，帮我制定合理的复习计划",
    forcePlan: Boolean(preset),
  });
}

function courseForConsent(courseId?: string) {
  if (!courseId) return selectedCourses.value;
  const matched = props.plannableCourses.find((c) => c.id === courseId);
  return matched ? [matched] : selectedCourses.value;
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    submitPrompt();
  }
}

async function beginEditDraftName() {
  if (props.busy) return;
  editingDraftName.value = true;
  await nextTick();
  draftNameInputRef.value?.focus();
  draftNameInputRef.value?.select();
}

function finishEditDraftName() {
  editingDraftName.value = false;
  const trimmed = draftConfirmName.value.trim();
  if (trimmed) {
    draftConfirmName.value = trimmed;
    emit("update:planName", trimmed);
  } else {
    draftConfirmName.value =
      props.remoteDraft?.name?.trim() ||
      defaultPlanNameForCourses(selectedCourses.value);
  }
}

function parseRichLine(text: string): Array<{ text: string; bold: boolean }> {
  const segments: Array<{ text: string; bold: boolean }> = [];
  const regex = /\*\*(.+?)\*\*/g;
  let last = 0;
  let match: RegExpExecArray | null;
  while ((match = regex.exec(text)) !== null) {
    if (match.index > last) {
      segments.push({ text: text.slice(last, match.index), bold: false });
    }
    segments.push({ text: match[1], bold: true });
    last = match.index + match[0].length;
  }
  if (last < text.length) {
    segments.push({ text: text.slice(last), bold: false });
  }
  return segments.length ? segments : [{ text, bold: false }];
}

function splitMarkdownBlocks(content: string) {
  return content
    .split(/\n{2,}/)
    .map((block) => block.trim())
    .filter(Boolean)
    .map((block) => {
      const lines = block.split("\n").map((line) => line.trim());
      if (lines.every((line) => /^[-•]\s+/.test(line))) {
        return {
          type: "list" as const,
          items: lines.map((line) =>
            parseRichLine(line.replace(/^[-•]\s+/, "")),
          ),
        };
      }
      if (lines.length > 1 && lines.slice(1).every((l) => /^[-•]\s+/.test(l))) {
        return {
          type: "titled-list" as const,
          heading: parseRichLine(lines[0]),
          items: lines
            .slice(1)
            .map((line) => parseRichLine(line.replace(/^[-•]\s+/, ""))),
        };
      }
      return {
        type: "paragraph" as const,
        segments: parseRichLine(block.replace(/\n+/g, " ")),
      };
    });
}

function formatConsentCourses(ids: readonly string[]) {
  return ids.map((id) => courseNameMap.value[id] ?? id.slice(0, 8)).join("、");
}

watch(
  () => [
    props.turns.length,
    props.turns[props.turns.length - 1]?.displayedContent?.length ?? 0,
    props.turns[props.turns.length - 1]?.stageHistory?.length ?? 0,
    props.turns[props.turns.length - 1]?.status,
  ],
  async () => {
    await nextTick();
    if (threadRef.value) {
      threadRef.value.scrollTop = threadRef.value.scrollHeight;
    }
  },
);
</script>

<template>
  <section class="copilot-chat" aria-label="AI 规划对话助手">
    <!-- Minimalist Reclaim-style Top Header -->
    <header class="chat-topbar">
      <div class="chat-brand">
        <MagicStick class="ep-icon brand-icon" aria-hidden="true" />
        <strong>ExamPilot 助手</strong>
        <span
          v-if="activeThreadLabel"
          class="chat-thread-tag"
          :title="activeThreadLabel"
        >
          {{ activeThreadLabel }}
        </span>
      </div>
      <div class="chat-top-actions">
        <button
          v-if="turns.length > 0 && !pendingJobId"
          type="button"
          class="icon-ghost-btn"
          title="清空当前对话"
          aria-label="清空当前对话"
          @click="emit('clearChat')"
        >
          <Delete class="ep-icon" aria-hidden="true" />
        </button>
        <button
          v-if="!mockEnabled"
          type="button"
          class="icon-ghost-btn"
          title="计划设置（课程范围与可用时间）"
          aria-label="打开计划设置"
          @click="emit('openSettings')"
        >
          <Setting class="ep-icon" aria-hidden="true" />
        </button>
      </div>
    </header>

    <slot name="review" />
    <!-- Main Chat Thread -->
    <div
      ref="threadRef"
      class="chat-thread"
      :class="{ 'is-empty': turns.length === 0 }"
      aria-live="polite"
    >
      <!-- Reclaim-style Conflict Alert & Recommendation Card (shown only when issues exist) -->
      <div
        v-if="overdueCount > 0 || conflictCount > 0"
        class="reclaim-alert-card"
      >
        <div class="reclaim-alert-top">
          <div class="reclaim-alert-title">
            <i class="alert-dot" aria-hidden="true"></i>
            <strong>
              {{
                overdueCount
                  ? `有 ${overdueCount} 项逾期复习任务`
                  : `有 ${conflictCount} 项排程冲突`
              }}
            </strong>
          </div>
          <span class="reclaim-pill-danger">排程预警</span>
        </div>
        <div class="reclaim-rec-box">
          <span class="reclaim-rec-label">AI 建议 · RECOMMENDATION</span>
          <p>
            {{
              overdueCount
                ? "可将逾期任务顺延至本周空闲时段，或在下方输入你的安排偏好重新规划。"
                : "建议检查可用学习时段，或让我按最新时间重新规划。"
            }}
          </p>
          <div class="reclaim-rec-actions">
            <button
              v-if="overdueCount && hasActivePlan && !mockEnabled"
              type="button"
              class="reclaim-rec-btn"
              :disabled="busy || !!pendingJobId"
              @click="emit('quickOverdueReplan')"
            >
              一键顺延逾期
            </button>
            <button
              type="button"
              class="reclaim-rec-ghost"
              @click="emit('openIssues')"
            >
              查看详情
            </button>
          </div>
        </div>
      </div>

      <!-- Centered Minimalist Empty State (Reclaim "Good morning!" Style) -->
      <div v-if="turns.length === 0 && loadingHistory" class="chat-hero-empty">
        <p class="hero-subtitle">正在加载该方案的历史对话…</p>
      </div>
      <div v-else-if="turns.length === 0" class="chat-hero-empty">
        <h2 class="hero-greeting">{{ greetingHeadline }}</h2>
        <p class="hero-subtitle">
          <template v-if="activePlan">
            当前执行「{{
              planDisplayName(activePlan)
            }}」，告诉我这周的备考重点，直接为你调整排程。
          </template>
          <template v-else-if="selectedCourses.length">
            告诉我这周的备考重点和节奏偏好，我来为你生成无冲突的复习排程。
          </template>
          <template v-else>
            先在计划设置中选好未考课程，再告诉我你的复习节奏偏好。
          </template>
        </p>

        <div class="hero-presets" role="group" aria-label="快捷规划诉求">
          <button
            v-for="(preset, idx) in promptPresets"
            :key="preset"
            type="button"
            class="hero-preset-btn"
            :style="{ '--delay': `${420 + idx * 200}ms` }"
            :disabled="!canSend"
            @click="submitPrompt(preset)"
          >
            {{ preset }}
          </button>
        </div>
      </div>

      <!-- Conversation Turns -->
      <article
        v-for="turn in turns"
        :key="turn.id"
        class="chat-turn"
        :data-role="turn.role"
        :data-restored="turn.restored ? 'true' : undefined"
      >
        <template v-if="turn.role === 'user'">
          <div class="user-bubble">
            <p class="user-text">{{ turn.content }}</p>
            <div v-if="turn.courseNames?.length" class="user-meta">
              <span
                v-for="cname in turn.courseNames"
                :key="cname"
                class="user-meta-pill"
              >
                {{ cname }}
              </span>
            </div>
          </div>
        </template>

        <template v-else>
          <div class="assistant-bubble">
            <div class="assistant-head">
              <span class="assistant-avatar" aria-hidden="true">
                <MagicStick class="ep-icon" />
              </span>
              <strong>规划助手</strong>
              <span v-if="turn.status === 'thinking'" class="thinking-live-tag">
                <span class="pulse-dot" aria-hidden="true"></span>
                {{ planProgress || "处理中" }}
                {{
                  turn.elapsedSeconds != null
                    ? `${turn.elapsedSeconds.toFixed(1)}s`
                    : ""
                }}
              </span>
              <span
                v-else-if="turn.status === 'streaming'"
                class="thinking-live-tag"
              >
                生成中…
              </span>
            </div>

            <div
              v-if="
                planProgress &&
                turn.status === 'thinking' &&
                (turn.elapsedSeconds ?? 0) >= 30
              "
              class="ep-actions"
            >
              <small>可以离开页面，返回后继续查看进度。</small>
              <button
                type="button"
                class="ep-btn-sm"
                :disabled="cancellingPlan"
                @click="emit('cancelPlan')"
              >
                取消排程
              </button>
            </div>
            <!-- Collapsible Real Thinking Process -->
            <div
              v-if="turn.stageHistory?.length || turn.thinkingSteps?.length"
              class="thinking-box"
              :data-open="Boolean(turn.thinkingOpen)"
            >
              <button
                type="button"
                class="thinking-toggle"
                :aria-expanded="Boolean(turn.thinkingOpen)"
                @click="emit('toggleThinking', turn.id)"
              >
                <span class="thinking-toggle-left">
                  <Clock class="ep-icon" aria-hidden="true" />
                  <span>
                    {{
                      turn.status === "thinking"
                        ? (turn.stageHistory?.find(
                            (entry) => entry.stage === turn.activeStage,
                          )?.title ??
                          describePlanningStage(
                            turn.activeStage || "load_snapshot",
                            turn.courseNames ?? [],
                          ).title)
                        : turn.status === "error"
                          ? "处理已停止"
                          : `处理完成（${
                              (turn.thinkingSteps?.length || 0) +
                              (turn.stageHistory?.length || 0)
                            } 步${
                              turn.elapsedSeconds != null
                                ? ` · 用时 ${turn.elapsedSeconds.toFixed(1)}s`
                                : ""
                            }）`
                    }}
                  </span>
                </span>
                <ArrowDown
                  class="ep-icon thinking-caret"
                  :class="{ rotated: turn.thinkingOpen }"
                  aria-hidden="true"
                />
              </button>

              <div v-show="turn.thinkingOpen" class="thinking-body">
                <ol v-if="turn.stageHistory?.length" class="thinking-stages">
                  <li
                    v-for="item in turn.stageHistory"
                    :key="item.stage"
                    :data-done="item.done"
                    :data-active="
                      turn.status === 'thinking' &&
                      turn.activeStage === item.stage
                    "
                  >
                    <span class="stage-dot" aria-hidden="true">
                      <Check v-if="item.done" class="ep-icon" />
                    </span>
                    <div class="stage-copy">
                      <strong>{{ item.title }}</strong>
                      <small>{{ item.detail }}</small>
                    </div>
                  </li>
                </ol>
                <div
                  v-if="turn.thinkingSteps?.length"
                  class="model-reasoning-block"
                >
                  <span class="reasoning-kicker">模型推理要点</span>
                  <ul class="reasoning-list">
                    <li v-for="(step, idx) in turn.thinkingSteps" :key="idx">
                      {{ step }}
                    </li>
                  </ul>
                </div>
              </div>
            </div>

            <!-- Error State -->
            <div
              v-if="turn.status === 'error'"
              class="chat-error-card"
              role="alert"
            >
              <Warning class="ep-icon" aria-hidden="true" />
              <div class="chat-error-body">
                <p>{{ turn.errorMessage || "计划生成失败，请重试。" }}</p>
                <div class="chat-error-actions">
                  <button
                    v-if="turn.canRetry"
                    type="button"
                    class="ep-btn-sm"
                    :disabled="busy || !!pendingJobId"
                    @click="emit('retryJob')"
                  >
                    <Refresh class="ep-icon" aria-hidden="true" />重试生成
                  </button>
                  <button
                    v-if="turn.canRetryFresh && turn.originalPrompt"
                    type="button"
                    class="ep-btn-sm tone-teal"
                    :disabled="busy || !!pendingJobId"
                    @click="emit('retryFresh', turn.originalPrompt)"
                  >
                    改用「新方案」生成
                  </button>
                  <button
                    v-if="turn.canSwitchAuto && turn.originalPrompt"
                    type="button"
                    class="ep-btn-sm"
                    :disabled="busy || !!pendingJobId"
                    @click="emit('retryAuto', turn.originalPrompt)"
                  >
                    切回「智能」模式重试
                  </button>
                </div>
              </div>
            </div>

            <!-- Switch-Mismatch Guard Header -->
            <div v-if="turn.guardTitle" class="chat-guard-badge">
              <Warning class="ep-icon" aria-hidden="true" />
              <strong>开关提示 · {{ turn.guardTitle }}</strong>
            </div>

            <!-- Streaming / Completed Markdown Output -->
            <div
              v-else-if="turn.displayedContent || turn.content"
              class="assistant-content"
            >
              <template
                v-for="(block, bIdx) in splitMarkdownBlocks(
                  turn.displayedContent ?? turn.content,
                )"
                :key="bIdx"
              >
                <p v-if="block.type === 'paragraph'">
                  <template v-for="(seg, sIdx) in block.segments" :key="sIdx">
                    <strong v-if="seg.bold">{{ seg.text }}</strong>
                    <template v-else>{{ seg.text }}</template>
                  </template>
                </p>
                <ul v-else-if="block.type === 'list'" class="chat-md-list">
                  <li v-for="(item, iIdx) in block.items" :key="iIdx">
                    <template v-for="(seg, sIdx) in item" :key="sIdx">
                      <strong v-if="seg.bold">{{ seg.text }}</strong>
                      <template v-else>{{ seg.text }}</template>
                    </template>
                  </li>
                </ul>
                <div v-else class="chat-md-titled">
                  <p>
                    <template v-for="(seg, sIdx) in block.heading" :key="sIdx">
                      <strong v-if="seg.bold">{{ seg.text }}</strong>
                      <template v-else>{{ seg.text }}</template>
                    </template>
                  </p>
                  <ul class="chat-md-list">
                    <li v-for="(item, iIdx) in block.items" :key="iIdx">
                      <template v-for="(seg, sIdx) in item" :key="sIdx">
                        <strong v-if="seg.bold">{{ seg.text }}</strong>
                        <template v-else>{{ seg.text }}</template>
                      </template>
                    </li>
                  </ul>
                </div>
              </template>
              <span
                v-if="turn.status === 'streaming'"
                class="stream-cursor"
                aria-hidden="true"
                >▍</span
              >
              <button
                v-if="turn.status === 'streaming'"
                type="button"
                class="skip-stream-btn"
                @click="emit('skipStream', turn.id)"
              >
                直接显示全部
              </button>
            </div>

            <!-- Course QA Source Citations -->
            <div
              v-if="turn.status === 'done' && turn.sources?.length"
              class="qa-sources-row"
            >
              <RouterLink
                v-for="src in turn.sources"
                :key="src.materialId + ':' + src.page"
                class="qa-source-chip"
                :to="{
                  path: '/learning',
                  query: { material: src.materialId, page: String(src.page) },
                }"
              >
                {{ src.fileName }} · P.{{ src.page }}
              </RouterLink>
            </div>

            <!-- Inline Course QA Consent Recovery -->
            <div
              v-if="
                turn.status === 'done' &&
                turn.needsQaConsentCourseId &&
                turn.originalPrompt
              "
              class="qa-followup-row"
            >
              <ConsentAction
                class="ep-btn-sm tone-amber"
                purpose="course_question"
                :auto-open="turn.id === turns.at(-1)?.id"
                action="发送问题"
                :request-key="turn.id"
                :courses="courseForConsent(turn.needsQaConsentCourseId)"
                @proceed="
                  emit('qaConsentGranted', {
                    courseId: turn.needsQaConsentCourseId!,
                    question: turn.originalPrompt!,
                  })
                "
              >
                <Lock class="ep-icon" aria-hidden="true" />开启 AI 服务并提问
              </ConsentAction>
            </div>

            <!-- Switch-Mismatch Guard Recovery Actions -->
            <div
              v-if="
                turn.status === 'done' &&
                turn.guardActions?.length &&
                turn.originalPrompt
              "
              class="qa-followup-row"
            >
              <button
                v-for="act in turn.guardActions"
                :key="act.kind + ':' + act.label"
                type="button"
                class="ep-btn-sm"
                :class="act.primary ? 'primary' : ''"
                :disabled="busy || !!pendingJobId"
                @click="
                  emit('guardAction', {
                    action: act,
                    prompt: turn.originalPrompt!,
                    turnId: turn.id,
                  })
                "
              >
                {{ act.label }}
              </button>
            </div>

            <!-- Helpful Contextual Actions for Non-Plan Replies -->
            <div
              v-else-if="
                turn.status === 'done' &&
                !turn.draftId &&
                !turn.guardActions?.length &&
                turn.intent &&
                turn.intent !== 'plan'
              "
              class="qa-followup-row"
            >
              <RouterLink
                v-if="turn.suggestedAction === 'open_materials'"
                class="ep-button ep-btn-sm"
                to="/materials"
              >
                前往课程资料
              </RouterLink>
              <RouterLink
                v-else-if="turn.suggestedAction === 'open_availability'"
                class="ep-button ep-btn-sm"
                :to="availabilityLink"
              >
                配置可用时段
              </RouterLink>
              <button
                v-if="
                  turn.originalPrompt &&
                  (turn.intent !== 'chitchat' ||
                    turn.suggestedAction === 'generate_plan')
                "
                type="button"
                class="ep-btn-sm"
                :disabled="busy || !!pendingJobId"
                @click="
                  emit('send', {
                    instruction: turn.originalPrompt,
                    forcePlan: true,
                  })
                "
              >
                改为按此生成计划
              </button>
            </div>

            <!-- Streamlined Draft Confirm Card (double-click name to edit) -->
            <div
              v-if="
                turn.status === 'done' &&
                turn.draftId &&
                remoteDraft &&
                remoteDraft.draftId === turn.draftId &&
                remoteDraft.status === 'draft'
              "
              class="chat-draft-card"
            >
              <div class="chat-draft-head">
                <input
                  v-if="editingDraftName"
                  ref="draftNameInputRef"
                  v-model="draftConfirmName"
                  type="text"
                  maxlength="120"
                  class="ep-control draft-inline-input"
                  aria-label="修改方案名称"
                  @blur="finishEditDraftName"
                  @keydown.enter.prevent="finishEditDraftName"
                  @keydown.esc.prevent="editingDraftName = false"
                />
                <strong
                  v-else
                  class="draft-editable-title"
                  title="双击可修改方案名称"
                  @dblclick="beginEditDraftName"
                >
                  {{ draftConfirmName }}
                </strong>
                <span
                  class="ep-badge"
                  :data-state="
                    remoteDraft.feasibility === 'feasible' ? 'ready' : 'pending'
                  "
                >
                  {{
                    remoteDraft.feasibility === "feasible"
                      ? "已通过校验"
                      : remoteDraft.feasibility === "proven_insufficient"
                        ? `缺 ${remoteDraft.gapMinutes ?? 0} 分钟`
                        : "有冲突"
                  }}
                </span>
              </div>
              <small class="ep-muted draft-sub-tip">
                {{ remoteDraft.tasks.length }} 项任务 ·
                {{
                  (
                    remoteDraft.tasks.reduce(
                      (sum, item) => sum + item.estimatedMinutes,
                      0,
                    ) / 60
                  ).toFixed(1)
                }}h · 双击方案名可重命名
              </small>
              <div class="chat-draft-actions">
                <button
                  type="button"
                  class="primary ep-btn-sm"
                  :disabled="
                    busy || !remoteDraft.canConfirm || remoteDraft.stale
                  "
                  @click="emit('confirmDraft', draftConfirmName)"
                >
                  确认并执行
                </button>
                <button
                  type="button"
                  class="ep-btn-sm"
                  :aria-pressed="activeDraftSelected"
                  @click="emit('previewDraft', remoteDraft.draftId)"
                >
                  {{ activeDraftSelected ? "预览中" : "日历预览" }}
                </button>
                <button
                  type="button"
                  class="ep-btn-sm tone-danger"
                  :disabled="busy"
                  @click="emit('rejectDraft')"
                >
                  放弃
                </button>
              </div>
            </div>
          </div>
        </template>
      </article>
    </div>

    <!-- Clean Minimalist Bottom Composer -->
    <footer class="chat-composer">
      <!-- Shown ONLY when blocked by missing course / consent / availability -->
      <div v-if="needsBlockerBar" class="composer-blocker" role="status">
        <template v-if="!selectedCourses.length">
          <span>请先在计划设置中选择尚未结束考试的课程</span>
          <button type="button" class="ep-btn-sm" @click="emit('openSettings')">
            选择课程
          </button>
        </template>
        <template v-else-if="timeError || timeIssue?.blocked">
          <span>{{ timeError || timeIssue?.message }}</span>
          <RouterLink
            v-if="timeIssue"
            class="ep-button ep-btn-sm"
            :to="
              timeIssue.target === '/courses' ? '/courses' : availabilityLink
            "
          >
            {{ timeIssue.target === "/courses" ? "设考期" : "设时段" }}
          </RouterLink>
          <button
            v-else
            type="button"
            class="ep-btn-sm"
            :disabled="checkingTime || busy"
            @click="emit('checkTime')"
          >
            重试
          </button>
        </template>
        <template v-else-if="consentCheckFailed">
          <span>模型授权状态读取失败</span>
          <button type="button" class="ep-btn-sm" @click="emit('checkConsent')">
            重试
          </button>
        </template>
        <template v-else-if="planConsentReady === false">
          <span>排程需要开启 AI 智能学习服务</span>
          <div class="blocker-actions">
            <ConsentAction
              class="ep-btn-sm tone-amber"
              purpose="plan_generation"
              :courses="selectedCourses"
              @granted="emit('consentGranted')"
            >
              <Lock class="ep-icon" aria-hidden="true" />去授权
            </ConsentAction>
            <button
              v-if="alternativePlanConsent"
              type="button"
              class="ep-btn-sm"
              @click="
                emit('applyConsentScope', alternativePlanConsent.courseIds)
              "
            >
              改用{{ formatConsentCourses(alternativePlanConsent.courseIds) }}
            </button>
          </div>
        </template>
      </div>

      <div
        v-if="!needsBlockerBar && switchRisk && !mockEnabled"
        class="switch-risk-bar"
        role="status"
      >
        <span class="switch-risk-text">
          <Warning class="ep-icon" aria-hidden="true" />
          {{ switchRisk.message }}
        </span>
        <button
          type="button"
          class="ep-btn-sm tone-teal"
          :disabled="busy || !!pendingJobId"
          @click="emit('update:scopeMode', 'fresh')"
        >
          {{ switchRisk.actionLabel }}
        </button>
      </div>

      <form class="composer-box" @submit.prevent="submitPrompt()">
        <textarea
          v-model="promptInput"
          rows="2"
          maxlength="1000"
          class="composer-input"
          :placeholder="composerPlaceholder"
          aria-label="输入备考规划诉求或提问"
          :disabled="busy || !!pendingJobId"
          @keydown="handleKeydown"
        />
        <button
          type="submit"
          class="primary composer-send"
          :disabled="!canSend"
          title="发送（Enter）"
          aria-label="发送消息"
        >
          <Promotion class="ep-icon" aria-hidden="true" />
        </button>
      </form>

      <div class="composer-foot">
        <div class="composer-switches">
          <div class="mini-pill-group" role="group" aria-label="对话模式">
            <button
              type="button"
              :aria-pressed="chatMode === 'auto'"
              :disabled="busy || !!pendingJobId"
              title="AI 自动识别排程规划、课表查询或课件问答"
              @click="emit('update:chatMode', 'auto')"
            >
              智能
            </button>
            <button
              type="button"
              :aria-pressed="chatMode === 'plan'"
              :disabled="busy || !!pendingJobId"
              title="直接生成或调整复习计划草案"
              @click="emit('update:chatMode', 'plan')"
            >
              排程
            </button>
            <button
              type="button"
              :aria-pressed="chatMode === 'qa'"
              :disabled="busy || !!pendingJobId"
              title="仅查询计划范围或解答课程知识，不改动排程"
              @click="emit('update:chatMode', 'qa')"
            >
              问答
            </button>
          </div>

          <div
            v-if="hasActivePlan && !mockEnabled && chatMode !== 'qa'"
            class="mini-pill-group"
            role="group"
            aria-label="重排方式"
          >
            <button
              type="button"
              :aria-pressed="scopeMode === 'fresh'"
              :disabled="busy || !!pendingJobId"
              title="基于当前课程独立重新排程，保留已完成记录且成功率更高"
              @click="emit('update:scopeMode', 'fresh')"
            >
              新方案
            </button>
            <button
              type="button"
              :aria-pressed="scopeMode === 'continue'"
              :disabled="busy || !!pendingJobId"
              :title="
                activePlanAllCompleted
                  ? '当前方案任务已全部完成，如需新一轮排程建议选择「新方案」'
                  : '在严格保留全部未完成旧任务拆分的基础上重排'
              "
              @click="emit('update:scopeMode', 'continue')"
            >
              延续重排
            </button>
          </div>
        </div>
        <small class="ep-muted">Enter 发送</small>
      </div>
    </footer>
  </section>
</template>

<style scoped>
.copilot-chat {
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

/* Minimalist Topbar */
.chat-topbar {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  height: 48px;
  padding: 0 14px;
  border-bottom: 1px solid var(--line-soft);
  background: var(--surface);
}
.chat-brand {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  font-size: 14.5px;
  color: var(--ink);
}
.chat-brand strong {
  flex: none;
}
.chat-thread-tag {
  min-width: 0;
  max-width: 150px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--surface-alt);
  border: 1px solid var(--line-soft);
  font-size: 11px;
  font-weight: 500;
  color: var(--muted);
}
.brand-icon {
  color: var(--accent);
}
.chat-top-actions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.icon-ghost-btn {
  width: 30px;
  height: 30px;
  min-height: 30px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 8px;
  background: transparent;
  box-shadow: none;
  color: var(--muted);
}
.icon-ghost-btn:hover {
  background: var(--surface-alt);
  color: var(--ink);
}

/* Thread */
.chat-thread {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  scrollbar-width: thin;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.chat-thread.is-empty {
  justify-content: center;
}

/* Centered Reclaim-style Empty State with Staggered Float-In */
.chat-hero-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 12px;
  padding: 12px 8px 20px;
  margin-block: auto;
}
.hero-greeting {
  margin: 0;
  font-size: 28px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--ink);
  line-height: 1.2;
  animation: ep-float-in 1150ms cubic-bezier(0.22, 1, 0.36, 1) both;
}
.hero-subtitle {
  margin: 0;
  max-width: 290px;
  font-size: 13.5px;
  line-height: 1.65;
  color: var(--muted);
  animation: ep-float-in 1200ms cubic-bezier(0.22, 1, 0.36, 1) 240ms both;
}
.hero-presets {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
  max-width: 312px;
  margin-top: 10px;
}
.hero-preset-btn {
  width: 100%;
  min-height: 36px;
  padding: 8px 13px;
  border-radius: 12px;
  border: 1px solid var(--line-soft);
  background: var(--surface);
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.045);
  color: var(--ink);
  font-size: 12.5px;
  font-weight: 450;
  text-align: left;
  justify-content: flex-start;
  animation: ep-float-in 1100ms cubic-bezier(0.22, 1, 0.36, 1)
    var(--delay, 420ms) both;
  transition:
    transform 360ms cubic-bezier(0.22, 1, 0.36, 1),
    box-shadow 360ms ease,
    border-color 320ms ease,
    background 320ms ease,
    color 320ms ease;
}
.hero-preset-btn:hover:not(:disabled) {
  transform: translateY(-2px);
  border-color: var(--soft-line);
  background: var(--soft);
  color: var(--accent);
  box-shadow: 0 8px 20px rgba(37, 99, 235, 0.1);
}
.hero-preset-btn:active:not(:disabled) {
  transform: translateY(0) scale(0.985);
}

/* Reclaim Conflict Alert + Recommendation Card */
.reclaim-alert-card {
  border-radius: 14px;
  border: 1px solid var(--line);
  background: var(--surface);
  overflow: hidden;
  box-shadow: 0 6px 20px rgba(15, 23, 42, 0.07);
  animation: ep-card-pop 1050ms cubic-bezier(0.22, 1.12, 0.36, 1) both;
  transition:
    transform 360ms cubic-bezier(0.22, 1, 0.36, 1),
    box-shadow 360ms ease;
}
.reclaim-alert-card:hover {
  transform: translateY(-2px);
  box-shadow: 0 10px 26px rgba(15, 23, 42, 0.1);
}
.reclaim-alert-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  background: var(--surface);
}
.reclaim-alert-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: var(--text-ui);
}
.alert-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #ef4444;
  flex: none;
}
.reclaim-pill-danger {
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 650;
  background: light-dark(#ffe4e6, #4a1c24);
  color: light-dark(#c81e3a, #fda4af);
}
.reclaim-rec-box {
  padding: 10px 12px;
  background: light-dark(#e9ecff, #1e2444);
  display: grid;
  gap: 6px;
}
.reclaim-rec-label {
  font-size: 10.5px;
  font-weight: 750;
  letter-spacing: 0.05em;
  color: light-dark(#4338ca, #a5b4fc);
}
.reclaim-rec-box p {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--ink);
  line-height: 1.55;
}
.reclaim-rec-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 2px;
}
.reclaim-rec-btn {
  min-height: 28px;
  padding: 3px 10px;
  font-size: var(--text-caption);
  background: light-dark(#4f46e5, #6366f1);
  color: #ffffff;
  border-color: transparent;
}
.reclaim-rec-btn:hover:not(:disabled) {
  background: light-dark(#4338ca, #4f46e5);
}
.reclaim-rec-ghost {
  min-height: 28px;
  padding: 3px 10px;
  font-size: var(--text-caption);
  background: transparent;
}

/* Conversation Turns with Pop-in Spring Motion */
.chat-turn {
  display: flex;
  flex-direction: column;
}
.chat-turn[data-role="user"] {
  align-items: flex-end;
}
.user-bubble {
  max-width: 88%;
  padding: 10px 14px;
  border-radius: 16px 16px 5px 16px;
  background: var(--accent-fill);
  color: #ffffff;
  display: grid;
  gap: 5px;
  box-shadow: 0 6px 16px color-mix(in srgb, var(--accent-fill) 24%, transparent);
  transform-origin: bottom right;
  animation: ep-pop-user 920ms cubic-bezier(0.22, 1.25, 0.36, 1) both;
}
.user-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.user-meta-pill {
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.2);
  font-size: 10.5px;
  font-weight: 600;
}
.user-text {
  margin: 0;
  font-size: var(--text-ui);
  line-height: 1.55;
  white-space: pre-wrap;
}
.assistant-bubble {
  width: 100%;
  display: grid;
  gap: 10px;
  transform-origin: top left;
  animation: ep-pop-ai 1050ms cubic-bezier(0.22, 1.12, 0.36, 1) both;
}
.assistant-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--text-caption);
}
.assistant-avatar {
  width: 22px;
  height: 22px;
  border-radius: 7px;
  display: inline-grid;
  place-items: center;
  background: var(--soft);
  color: var(--accent);
}
.thinking-live-tag {
  margin-inline-start: auto;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--accent);
  font-weight: 600;
}
.pulse-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent);
  animation: ep-pulse 1.2s ease-in-out infinite;
}
@keyframes ep-pulse {
  0%,
  100% {
    opacity: 0.35;
    transform: scale(0.85);
  }
  50% {
    opacity: 1;
    transform: scale(1.15);
  }
}

/* Collapsible Thinking Box */
.thinking-box {
  border-radius: 12px;
  border: 1px solid var(--line-soft);
  background: var(--surface-alt);
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
  overflow: hidden;
  animation: ep-card-pop 950ms cubic-bezier(0.22, 1.08, 0.36, 1) both;
}
.thinking-toggle {
  width: 100%;
  min-height: 36px;
  padding: 6px 10px;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  justify-content: space-between;
  font-size: var(--text-caption);
  color: var(--muted);
}
.thinking-toggle-left {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  text-align: left;
}
.thinking-caret {
  transition: transform 150ms ease;
  flex: none;
}
.thinking-caret.rotated {
  transform: rotate(180deg);
}
.thinking-body {
  padding: 4px 12px 10px;
  border-top: 1px solid var(--line-soft);
  display: grid;
  gap: 10px;
}
.thinking-stages {
  list-style: none;
  margin: 4px 0 0;
  padding: 0;
  display: grid;
  gap: 8px;
}
.thinking-stages li {
  display: grid;
  grid-template-columns: 18px minmax(0, 1fr);
  gap: 8px;
  align-items: start;
  animation: ep-step-in 440ms cubic-bezier(0.22, 1, 0.36, 1) both;
}
.stage-dot {
  width: 16px;
  height: 16px;
  margin-top: 2px;
  border-radius: 50%;
  border: 1.5px solid var(--line);
  display: inline-grid;
  place-items: center;
  background: var(--surface);
  color: var(--positive);
}
.stage-dot .ep-icon {
  width: 11px;
  height: 11px;
}
.thinking-stages li[data-done="true"] .stage-dot {
  border-color: var(--positive);
  background: var(--positive-soft);
}
.thinking-stages li[data-active="true"] .stage-dot {
  border-color: var(--accent);
  background: var(--soft);
  animation: ep-pulse 1.2s ease-in-out infinite;
}
.stage-copy {
  display: grid;
  gap: 2px;
}
.stage-copy strong {
  font-size: var(--text-caption);
  color: var(--ink);
}
.stage-copy small {
  font-size: 11.5px;
  color: var(--muted);
  line-height: 1.45;
}
.model-reasoning-block {
  padding-top: 8px;
  border-top: 1px dashed var(--line);
  display: grid;
  gap: 4px;
}
.reasoning-kicker {
  font-size: 11px;
  font-weight: 650;
  color: var(--accent);
}
.reasoning-list {
  margin: 0;
  padding-inline-start: 16px;
  display: grid;
  gap: 6px;
  font-size: var(--text-caption);
  color: var(--muted);
  line-height: 1.55;
}
.reasoning-list li {
  animation: ep-step-in 440ms cubic-bezier(0.22, 1, 0.36, 1) both;
}
.chat-turn[data-restored="true"] .user-bubble,
.chat-turn[data-restored="true"] .assistant-bubble,
.chat-turn[data-restored="true"] .thinking-box,
.chat-turn[data-restored="true"] .thinking-stages li,
.chat-turn[data-restored="true"] .reasoning-list li,
.chat-turn[data-restored="true"] .chat-draft-card {
  animation: none;
}

/* Assistant Markdown & Stream Cursor */
.assistant-content {
  font-size: var(--text-ui);
  line-height: 1.65;
  color: var(--ink);
  display: grid;
  gap: 8px;
}
.assistant-content p {
  margin: 0;
}
.chat-md-list {
  margin: 0;
  padding-inline-start: 18px;
  display: grid;
  gap: 4px;
}
.chat-md-titled {
  display: grid;
  gap: 4px;
}
.stream-cursor {
  display: inline-block;
  color: var(--accent);
  animation: ep-blink 0.9s steps(1) infinite;
}
@keyframes ep-blink {
  50% {
    opacity: 0;
  }
}
.skip-stream-btn {
  justify-self: start;
  min-height: 24px;
  padding: 2px 8px;
  font-size: 11.5px;
  color: var(--muted);
  border-color: transparent;
  background: transparent;
  box-shadow: none;
}
.chat-error-card {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--radius-control);
  background: var(--danger-soft);
  border: 1px solid var(--danger-line);
  color: var(--danger);
  font-size: var(--text-ui);
}
.chat-error-card p {
  margin: 0 0 6px;
}

/* Streamlined Draft Confirm Card */
.chat-draft-card {
  display: grid;
  gap: 8px;
  padding: 12px 14px;
  border-radius: 14px;
  border: 1px solid var(--soft-line);
  background: var(--soft);
  box-shadow: 0 6px 20px rgba(37, 99, 235, 0.08);
  animation: ep-card-pop 1050ms cubic-bezier(0.22, 1.12, 0.36, 1) both;
  transition:
    transform 360ms cubic-bezier(0.22, 1, 0.36, 1),
    box-shadow 360ms ease;
}
.chat-draft-card:hover {
  transform: translateY(-2px);
  box-shadow: 0 10px 26px rgba(37, 99, 235, 0.12);
}
.chat-draft-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.draft-editable-title {
  font-size: 14px;
  color: var(--ink);
  cursor: text;
  padding: 2px 4px;
  margin: -2px -4px;
  border-radius: 6px;
  transition: background var(--ease);
}
.draft-editable-title:hover {
  background: color-mix(in srgb, var(--accent) 10%, transparent);
}
.draft-inline-input {
  flex: 1;
  min-height: 28px;
  padding: 2px 8px;
  font-size: 13.5px;
}
.draft-sub-tip {
  font-size: 12px;
}
.chat-draft-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

/* Minimalist Bottom Composer */
.chat-composer {
  flex: none;
  padding: 10px 12px 12px;
  border-top: 1px solid var(--line-soft);
  background: var(--surface);
  display: grid;
  gap: 8px;
}
.composer-blocker {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 10px;
  border-radius: 10px;
  background: var(--warning-soft);
  border: 1px solid var(--amber-line);
  color: var(--warning);
  font-size: 12px;
}
.blocker-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.composer-box {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 8px;
  align-items: end;
  padding: 8px 8px 8px 12px;
  border-radius: 14px;
  border: 1px solid var(--input-line);
  background: var(--surface-alt);
  transition:
    border-color var(--ease),
    background var(--ease);
}
.composer-box:focus-within {
  border-color: var(--accent);
  background: var(--surface);
  box-shadow: var(--focus);
}
.composer-input {
  width: 100%;
  border: 0;
  background: transparent;
  color: var(--ink);
  font: inherit;
  font-size: var(--text-ui);
  line-height: 1.5;
  resize: none;
  padding: 2px 0;
}
.composer-input:focus {
  outline: 0;
}
.composer-send {
  width: 34px;
  min-width: 34px;
  min-height: 34px;
  padding: 0;
  border-radius: 10px;
}
.composer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 8px;
  font-size: 11.5px;
}
.composer-switches {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.mini-pill-group {
  display: inline-flex;
  align-items: center;
  padding: 2px;
  border-radius: 999px;
  background: var(--surface-alt);
  border: 1px solid var(--line-soft);
  gap: 1px;
}
.mini-pill-group button {
  min-height: 22px;
  padding: 1px 8px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  box-shadow: none;
  font-size: 11px;
  font-weight: 500;
  color: var(--muted);
  transition:
    background var(--ease),
    color var(--ease);
}
.mini-pill-group button:hover:not(:disabled) {
  color: var(--ink);
}
.mini-pill-group button[aria-pressed="true"] {
  background: var(--surface);
  color: var(--accent);
  font-weight: 650;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.08);
}
.chat-error-body {
  display: grid;
  gap: 6px;
}
.chat-error-body p {
  white-space: pre-line;
}
.chat-guard-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  justify-self: start;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--warning-soft);
  border: 1px solid var(--amber-line);
  color: var(--warning);
  font-size: 11.5px;
}
.chat-guard-badge .ep-icon {
  width: 13px;
  height: 13px;
  flex: none;
}
.switch-risk-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  border-radius: 10px;
  background: var(--warning-soft);
  border: 1px solid var(--amber-line);
  color: var(--warning);
  font-size: 11.5px;
  line-height: 1.45;
}
.switch-risk-text {
  display: inline-flex;
  align-items: flex-start;
  gap: 6px;
  min-width: 0;
}
.switch-risk-text .ep-icon {
  width: 14px;
  height: 14px;
  margin-top: 1px;
  flex: none;
}
.chat-error-actions,
.qa-sources-row,
.qa-followup-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.qa-source-chip {
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid var(--soft-line);
  background: var(--soft);
  color: var(--accent);
  font-size: 11.5px;
  text-decoration: none;
  transition:
    transform 240ms ease,
    background 200ms ease;
}
.qa-source-chip:hover {
  transform: translateY(-1px);
  background: color-mix(in srgb, var(--accent) 14%, var(--surface));
}
@keyframes ep-float-in {
  from {
    opacity: 0;
    transform: translateY(14px) scale(0.985);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}
@keyframes ep-pop-user {
  0% {
    opacity: 0;
    transform: translateY(14px) scale(0.9);
  }
  70% {
    opacity: 1;
    transform: translateY(-2px) scale(1.015);
  }
  100% {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}
@keyframes ep-pop-ai {
  0% {
    opacity: 0;
    transform: translateY(16px) scale(0.96);
  }
  100% {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}
@keyframes ep-card-pop {
  0% {
    opacity: 0;
    transform: translateY(12px) scale(0.965);
  }
  100% {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}
@keyframes ep-step-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
@media (prefers-reduced-motion: reduce) {
  .hero-greeting,
  .hero-subtitle,
  .hero-preset-btn,
  .reclaim-alert-card,
  .user-bubble,
  .assistant-bubble,
  .thinking-box,
  .thinking-stages li,
  .reasoning-list li,
  .chat-draft-card {
    animation: none;
    transition: none;
  }
}
@media (max-width: 1180px) {
  .copilot-chat {
    height: auto;
    min-height: 460px;
    max-height: none;
  }
  .chat-thread {
    max-height: 440px;
  }
}
</style>
