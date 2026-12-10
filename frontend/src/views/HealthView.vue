<script setup lang="ts">
import { ref } from "vue";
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
    <header class="ep-page-head">
      <div>
        <h1 id="page-title">服务状态</h1>
      </div>
    </header>
    <article class="ep-card ep-fields">
      <div class="ep-card-head">
        <h2>连接检查</h2>
        <span class="ep-badge" :data-state="mockEnabled ? 'pending' : 'ready'">
          {{ mockEnabled ? "Mock 模式" : "真实 API" }}
        </span>
      </div>
      <div class="ep-actions">
        <button
          type="button"
          class="primary"
          :disabled="loading"
          @click="runCheck('api')"
        >
          {{ loading ? "检查中…" : "检查 API" }}
        </button>
        <button
          type="button"
          class="tone-teal"
          :disabled="loading || mockEnabled"
          @click="runCheck('database')"
        >
          检查 PostgreSQL + pgvector
        </button>
      </div>
      <div aria-live="polite">
        <p v-if="errorMessage" class="ep-error" role="alert">
          {{ errorMessage }}
        </p>
        <pre v-if="result">{{ result }}</pre>
      </div>
    </article>
  </section>
</template>
