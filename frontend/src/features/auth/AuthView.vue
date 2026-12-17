<script setup lang="ts">
import { ArrowLeft, Lock } from "@element-plus/icons-vue";
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { mockEnabled } from "../../api";
import GuestAuth from "./GuestAuth.vue";
import { formatUserError } from "../../workspace/jobPresentation";
import { accountReturnPath } from "../../workspace/routes";
import { useSession } from "../../workspace/session";
import { showToast } from "../../workspace/toast";

const route = useRoute();
const router = useRouter();

const {
  user,
  loading,
  loadSession,
  logoutAccount,
  updateNickname,
  changePassword,
} = useSession();

const newNickname = ref("");
const currentPassword = ref("");
const newPassword = ref("");
const confirmNewPassword = ref("");
const busy = ref(false);
const error = ref("");
const notice = ref("");
const returnPath = computed(() => accountReturnPath(route.query.redirect));

const isPasswordView = computed(
  () =>
    !mockEnabled && Boolean(user.value) && route.query.section === "password",
);

function openPasswordView() {
  error.value = "";
  notice.value = "";
  void router.push({ path: "/auth", query: { section: "password" } });
}

function backToAccount() {
  error.value = "";
  notice.value = "";
  currentPassword.value = "";
  newPassword.value = "";
  confirmNewPassword.value = "";
  void router.push({ path: "/auth" });
}

function formatError(cause: unknown, fallback: string) {
  return formatUserError(cause, fallback);
}

async function refreshSession() {
  if (mockEnabled) return;
  error.value = "";
  try {
    const current = await loadSession();
    newNickname.value = current?.nickname ?? "";
    if (current && returnPath.value) await router.replace(returnPath.value);
  } catch (cause) {
    error.value = formatError(cause, "暂时无法读取账号会话。");
  }
}

onMounted(refreshSession);

async function submitNickname() {
  if (busy.value || !newNickname.value.trim()) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const updated = await updateNickname(newNickname.value.trim());
    newNickname.value = updated.nickname;
    notice.value = "昵称已更新。";
    showToast("昵称已更新");
  } catch (cause) {
    error.value = formatError(cause, "昵称更新失败。");
  } finally {
    busy.value = false;
  }
}

async function submitPasswordChange() {
  if (busy.value) return;
  if (newPassword.value !== confirmNewPassword.value) {
    error.value = "两次输入的新密码不一致。";
    return;
  }
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    await changePassword({
      currentPassword: currentPassword.value,
      newPassword: newPassword.value,
      confirmPassword: confirmNewPassword.value,
    });
    currentPassword.value = "";
    newPassword.value = "";
    confirmNewPassword.value = "";

    await router.replace({ path: "/auth" });
    notice.value = "密码已修改，请重新登录。";
  } catch (cause) {
    error.value = formatError(cause, "密码修改失败。");
  } finally {
    busy.value = false;
  }
}

async function handleLogout() {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    await logoutAccount();
    await router.replace({ path: "/auth" });
    notice.value = "已退出登录。";
  } catch (cause) {
    error.value = formatError(cause, "退出登录失败。");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <GuestAuth
    v-if="!mockEnabled && !user"
    :return-path="returnPath"
    :expired="route.query.expired === '1'"
    :notice="notice"
    :session-error="error"
    @retry="refreshSession"
    @clear-notice="notice = ''"
  />
  <section v-else class="auth-page" aria-labelledby="auth-title">
    <header class="ep-page-head">
      <div>
        <h1 id="auth-title">
          {{ isPasswordView ? "修改密码" : "个人中心" }}
        </h1>
      </div>
      <div v-if="isPasswordView" class="ep-actions">
        <button type="button" @click="backToAccount">
          <ArrowLeft class="ep-icon" aria-hidden="true" />返回账号
        </button>
      </div>
      <div v-else-if="!mockEnabled && user" class="ep-actions">
        <RouterLink class="ep-button primary" to="/">学习概览</RouterLink>
        <RouterLink class="ep-button tone-teal" to="/courses"
          >我的课程</RouterLink
        >
      </div>
    </header>
    <p v-if="mockEnabled" class="ep-banner">
      当前为本地演示模式，已跳过登录校验。
    </p>
    <p v-if="loading" class="ep-banner" role="status">正在检查会话…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }}
      <button v-if="!mockEnabled" type="button" @click="refreshSession">
        刷新会话
      </button>
    </p>
    <p v-if="notice" class="ep-banner" role="status">{{ notice }}</p>

    <form
      v-if="isPasswordView"
      class="ep-card ep-fields auth-card"
      @submit.prevent="submitPasswordChange"
    >
      <label
        >当前密码<input
          v-model="currentPassword"
          type="password"
          autocomplete="current-password"
          maxlength="128"
          required
      /></label>
      <label
        >新密码（至少 8 位）<input
          v-model="newPassword"
          type="password"
          autocomplete="new-password"
          minlength="8"
          maxlength="128"
          required
      /></label>
      <label
        >确认新密码<input
          v-model="confirmNewPassword"
          type="password"
          autocomplete="new-password"
          minlength="8"
          maxlength="128"
          required
      /></label>
      <div class="ep-actions auth-password-actions">
        <button class="primary" type="submit" :disabled="busy">
          {{ busy ? "提交中…" : "确认修改" }}
        </button>
        <button type="button" :disabled="busy" @click="backToAccount">
          取消
        </button>
      </div>
    </form>

    <article
      v-else-if="!mockEnabled && user"
      class="ep-card ep-fields auth-profile-card"
    >
      <header class="auth-account-head">
        <span class="auth-avatar" aria-hidden="true">{{
          user.nickname.slice(0, 1)
        }}</span>
        <div>
          <h2>{{ user.nickname }}</h2>
          <small class="ep-muted">@{{ user.username }}</small>
        </div>
      </header>
      <form class="ep-fields" @submit.prevent="submitNickname">
        <label
          >显示昵称<input v-model="newNickname" maxlength="50" required
        /></label>
        <div class="ep-actions">
          <button
            class="primary"
            type="submit"
            :disabled="busy || !newNickname.trim()"
          >
            保存昵称
          </button>
        </div>
      </form>
      <div class="auth-security-row">
        <button
          type="button"
          class="tone-indigo"
          :disabled="busy"
          @click="openPasswordView"
        >
          <Lock class="ep-icon" aria-hidden="true" />修改密码
        </button>
        <button
          type="button"
          class="tone-danger"
          :disabled="busy"
          @click="handleLogout"
        >
          退出登录
        </button>
      </div>
      <div class="auth-quick-links">
        <RouterLink class="ep-button tone-indigo" to="/courses"
          >我的课程</RouterLink
        >
        <RouterLink class="ep-button tone-teal" to="/availability?from=auth"
          >可用时间</RouterLink
        >
        <RouterLink class="ep-button tone-amber" to="/consents"
          >模型授权</RouterLink
        >
      </div>
    </article>
  </section>
</template>

<style scoped>
.auth-page {
  max-width: 680px;
  margin: 0 auto;
}
.auth-card,
.auth-profile-card {
  width: 100%;
  padding: var(--space-6);
}

.auth-account-head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line-soft);
}
.auth-avatar {
  width: 44px;
  height: 44px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: var(--soft);
  border: 1px solid var(--soft-line);
  color: var(--accent);
  font-size: var(--text-heading);
  font-weight: 700;
}
.auth-security-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 14px;
  border-top: 1px solid var(--line-soft);
}
.auth-password-actions {
  padding-top: 4px;
}
.auth-quick-links {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space-2);
  padding-top: 14px;
  border-top: 1px solid var(--line-soft);
}
.auth-quick-links .ep-button {
  width: 100%;
  padding-inline: 8px;
}
.auth-card {
  gap: 18px;
  padding: clamp(20px, 2.4vw, 32px);
}
.auth-card input {
  min-height: 42px;
}
</style>
