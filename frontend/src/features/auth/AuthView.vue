<script setup lang="ts">
import { ArrowLeft, Lock } from "@element-plus/icons-vue";
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { mockEnabled } from "../../api";
import { useCourses } from "../../workspace/courses";
import { formatUserError } from "../../workspace/jobPresentation";
import { accountReturnPath } from "../../workspace/routes";
import { useSession } from "../../workspace/session";

const route = useRoute();
const router = useRouter();
const { refresh: refreshCourses } = useCourses();

const {
  user,
  loading,
  loadSession,
  loginAccount,
  registerAccount,
  logoutAccount,
  updateNickname,
  changePassword,
} = useSession();

const tab = ref<"login" | "register">("login");
const username = ref("");
const password = ref("");
const confirmPassword = ref("");
const nickname = ref("");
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

async function submitLogin() {
  if (busy.value || mockEnabled) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const res = await loginAccount({
      username: username.value.trim(),
      password: password.value,
    });
    password.value = "";
    newNickname.value = res.user.nickname;
    if (returnPath.value) {
      await router.replace(returnPath.value);
      return;
    }
    void refreshCourses();
    notice.value = `已登录为 ${res.user.nickname}。`;
  } catch (cause) {
    error.value = formatError(cause, "登录失败。");
  } finally {
    busy.value = false;
  }
}

async function submitRegister() {
  if (busy.value || mockEnabled) return;
  if (password.value !== confirmPassword.value) {
    error.value = "两次输入的密码不一致。";
    return;
  }
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const created = await registerAccount({
      username: username.value.trim(),
      password: password.value,
      confirmPassword: confirmPassword.value,
      nickname: nickname.value.trim(),
    });
    password.value = "";
    confirmPassword.value = "";
    tab.value = "login";
    notice.value = `账号 ${created.username} 已创建，请登录。`;
  } catch (cause) {
    error.value = formatError(cause, "注册失败。");
  } finally {
    busy.value = false;
  }
}

async function submitNickname() {
  if (busy.value || !newNickname.value.trim()) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const updated = await updateNickname(newNickname.value.trim());
    newNickname.value = updated.nickname;
    notice.value = "昵称已更新。";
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
    tab.value = "login";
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
  <section aria-labelledby="auth-title">
    <header class="ep-page-head">
      <div>
        <h1 id="auth-title">
          {{
            isPasswordView
              ? "修改密码"
              : user || mockEnabled
                ? "个人中心"
                : "登录 / 注册"
          }}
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
    <p v-if="returnPath && !user && !loading" class="ep-banner" role="status">
      {{
        route.query.expired === "1"
          ? "会话已过期，请重新登录后继续。"
          : "请先登录，随后会返回刚才的页面。"
      }}
    </p>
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

    <article v-else-if="!mockEnabled" class="ep-card ep-fields auth-card">
      <div class="ep-tabs" role="tablist" aria-label="认证方式">
        <button
          type="button"
          :aria-pressed="tab === 'login'"
          @click="tab = 'login'"
        >
          登录
        </button>
        <button
          type="button"
          :aria-pressed="tab === 'register'"
          @click="tab = 'register'"
        >
          注册
        </button>
      </div>
      <form
        v-if="tab === 'login'"
        class="ep-fields"
        @submit.prevent="submitLogin"
      >
        <label
          >用户名<input
            v-model="username"
            autocomplete="username"
            placeholder="3–32 位字母、数字或下划线"
            minlength="3"
            maxlength="32"
            pattern="[A-Za-z0-9_]+"
            required
        /></label>
        <label
          >密码<input
            v-model="password"
            type="password"
            autocomplete="current-password"
            placeholder="请输入密码"
            maxlength="128"
            required
        /></label>
        <button
          class="primary auth-submit"
          type="submit"
          :disabled="busy || !username.trim() || !password"
        >
          {{ busy ? "登录中…" : "登录" }}
        </button>
      </form>
      <form v-else class="ep-fields" @submit.prevent="submitRegister">
        <label
          >用户名<input
            v-model="username"
            autocomplete="username"
            placeholder="3–32 位字母、数字或下划线"
            minlength="3"
            maxlength="32"
            pattern="[A-Za-z0-9_]+"
            required
        /></label>
        <label
          >昵称<input
            v-model="nickname"
            placeholder="显示昵称"
            maxlength="50"
            required
        /></label>
        <label
          >密码<input
            v-model="password"
            type="password"
            autocomplete="new-password"
            placeholder="至少 8 位"
            minlength="8"
            maxlength="128"
            required
        /></label>
        <label
          >确认密码<input
            v-model="confirmPassword"
            type="password"
            autocomplete="new-password"
            placeholder="再次输入密码"
            minlength="8"
            maxlength="128"
            required
        /></label>
        <button
          class="primary auth-submit"
          type="submit"
          :disabled="
            busy ||
            !username.trim() ||
            !nickname.trim() ||
            !password ||
            !confirmPassword
          "
        >
          {{ busy ? "提交中…" : "创建账号" }}
        </button>
      </form>
    </article>
  </section>
</template>

<style scoped>
.auth-card,
.auth-profile-card {
  max-width: 560px;
  padding: var(--space-6);
}
.auth-submit {
  width: 100%;
  justify-self: stretch;
  min-height: 40px;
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
section:has(article.auth-card) {
  width: min(100%, 448px);
  margin: clamp(24px, 6vh, 72px) auto;
}
section:has(article.auth-card) .ep-page-head {
  justify-content: center;
  text-align: center;
}
.auth-card {
  gap: 18px;
  padding: clamp(20px, 2.4vw, 32px);
}
.auth-card input {
  min-height: 42px;
}
</style>
