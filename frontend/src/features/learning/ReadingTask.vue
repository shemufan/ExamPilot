<script setup lang="ts">
import { canStudy } from "../../workspace/studyLinks";
import { ref, watch } from "vue";
import { getCurrentPlan, updateTaskProgress } from "../plan/api";
import type { components } from "../../types/api.generated";
import { formatUserError } from "../../workspace/jobPresentation";
import TaskUndoToast from "../../components/TaskUndoToast.vue";
import LearningQuiz from "../assessment/LearningQuiz.vue";
const quiz = ref<InstanceType<typeof LearningQuiz>>();
const props = defineProps<{
  plan: string;
  taskKey: string;
  course: string;
  material: string;
}>();
const emit = defineEmits<{
  loaded: [task: components["schemas"]["StudyTask"] | undefined];
}>();
const clock = new Intl.DateTimeFormat("zh-CN", {
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: "Asia/Shanghai",
});
const task = ref<components["schemas"]["StudyTask"]>();
watch(task, (value) => emit("loaded", value));
const message = ref("");
const busy = ref(false);
const editing = ref(false);
const remaining = ref(1);
const undoToastMsg = ref("");
let seq = 0;
async function load() {
  const token = ++seq;
  message.value = "正在核对当前任务…";
  task.value = undefined;
  editing.value = false;
  try {
    const { plan } = await getCurrentPlan();
    if (seq !== token) return;
    const row = plan?.tasks.find(
      (t) => t.taskKey === props.taskKey && t.courseId === props.course,
    );
    if (
      !plan ||
      plan.id !== props.plan ||
      !row ||
      !canStudy(row) ||
      row.kind === "optional_diagnostic" ||
      !row.sourceRefs.some((s) => s.valid && s.materialId === props.material)
    ) {
      message.value = "任务或来源已变更，请返回计划核对。";
      return;
    }
    task.value = row;
    remaining.value = row.remainingMinutes || row.estimatedMinutes;
    message.value =
      row.status === "completed"
        ? "已完成"
        : row.status === "in_progress"
          ? "剩余 " + row.remainingMinutes + " 分钟"
          : "";
  } catch (e) {
    if (seq === token) message.value = formatUserError(e, "任务读取失败。");
  }
}
watch(
  () => ({ ...props }),
  () => {
    quiz.value?.close();
    undoToastMsg.value = "";
    void load();
  },
  { immediate: true },
);
async function save(status: "completed" | "in_progress" | "not_started") {
  if (!task.value || busy.value) return;
  const token = seq;
  const currentTitle = task.value.title;
  busy.value = true;
  if (status !== "completed") undoToastMsg.value = "";
  try {
    const result = await updateTaskProgress(
      props.plan,
      task.value,
      status,
      crypto.randomUUID(),
      remaining.value,
    );
    if (token !== seq) return;
    await load();
    if (task.value) {
      message.value =
        status !== "completed"
          ? "进度已保存，剩余 " + result.task.remainingMinutes + " 分钟。"
          : result.planImpact.reviewSuggested
            ? "进度已保存，建议核对计划。"
            : "已完成";
      if (status === "completed") {
        undoToastMsg.value = "已完成「" + currentTitle + "」";
        void quiz.value?.open(result.task);
      }
    }
  } catch (e) {
    if (token === seq) {
      editing.value = false;
      task.value = undefined;
      message.value = formatUserError(e, "更新失败，请刷新任务。");
    }
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="ep-banner ep-card-head">
    <div>
      <strong v-if="task"
        >{{ clock.format(new Date(task.startAt)) }}–{{
          clock.format(new Date(task.endAt))
        }}
        {{ task.title }} · {{ task.estimatedMinutes }} 分钟</strong
      >
      <span role="status">{{ message }}</span>
    </div>
    <div class="ep-actions">
      <RouterLink
        :to="{ path: '/plan', query: { task: taskKey, details: '1' } }"
        >返回任务详情</RouterLink
      >
      <button v-if="!task" :disabled="busy" @click="load">刷新任务</button>
      <template v-else-if="task.status !== 'completed'">
        <button v-if="!editing" :disabled="busy" @click="editing = true">
          更新进度
        </button>
        <form v-else class="ep-actions" @submit.prevent="save('in_progress')">
          <label
            >剩余分钟
            <input
              class="ep-control"
              type="number"
              required
              min="1"
              max="1440"
              v-model.number="remaining"
          /></label>
          <button :disabled="busy">保存进度</button
          ><button type="button" :disabled="busy" @click="editing = false">
            取消
          </button>
        </form>
        <button class="primary" :disabled="busy" @click="save('completed')">
          {{ busy ? "保存中…" : "标记完成" }}
        </button> </template
      ><button
        v-else-if="task.undoCompletion"
        :disabled="busy"
        @click="save(task.undoCompletion.status)"
      >
        撤销完成
      </button>
    </div>
    <LearningQuiz ref="quiz" />
    <TaskUndoToast
      :message="undoToastMsg"
      :can-undo="Boolean(task?.undoCompletion)"
      :busy="busy"
      @undo="task?.undoCompletion && save(task.undoCompletion.status)"
      @dismiss="undoToastMsg = ''"
    />
  </div>
</template>
<style scoped>
input {
  width: 6em;
}
.ep-banner {
  margin-bottom: 12px;
}
</style>
