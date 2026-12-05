<script setup lang="ts">
import { ref } from "vue";
import { ElAlert, ElButton, ElCard, ElTag } from "element-plus";
import { checkApiHealth, checkDatabaseHealth, mockEnabled } from "../api";
import { ApiError } from "../api/client";

const loading = ref(false);
const result = ref("");
const errorMessage = ref("");

async function runCheck(target: "api" | "database") {
  loading.value = true;
  result.value = "";
  errorMessage.value = "";
  try {
    const response =
      target === "api" ? await checkApiHealth() : await checkDatabaseHealth();
    result.value = JSON.stringify(response, null, 2);
  } catch (error) {
    errorMessage.value =
      error instanceof ApiError
        ? `${error.code} · ${error.message} · requestId: ${error.requestId}`
        : "连接失败，请检查本地服务与代理配置。";
  } finally {
    loading.value = false;
  }
}
</script>

<template>
  <section aria-labelledby="page-title">
    <div class="eyebrow">EXAMPILOT / W1-01</div>
    <h1 id="page-title">工程连接检查</h1>
    <p class="intro">
      验证前端、API 与数据库的基础连接。课程、诊断和计划功能将在后续任务中接入。
    </p>
    <ElCard shadow="never">
      <div class="card-heading">
        <h2>服务状态</h2>
        <ElTag :type="mockEnabled ? 'warning' : 'info'">
          {{ mockEnabled ? "Mock · 不代表真实连通" : "真实 API" }}
        </ElTag>
      </div>
      <p>点击按钮发起检查；API 存活检查不依赖数据库。</p>
      <div class="actions">
        <ElButton type="primary" :loading="loading" @click="runCheck('api')"
          >检查 API</ElButton
        >
        <ElButton
          :disabled="loading || mockEnabled"
          @click="runCheck('database')"
        >
          检查 PostgreSQL + pgvector
        </ElButton>
      </div>
      <div aria-live="polite">
        <ElAlert
          v-if="errorMessage"
          :title="errorMessage"
          type="error"
          :closable="false"
        />
        <pre v-if="result">{{ result }}</pre>
      </div>
    </ElCard>
  </section>
</template>
