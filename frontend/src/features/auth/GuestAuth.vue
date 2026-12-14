<script setup lang="ts">
import { Hide, Lock, Notebook, User, View } from "@element-plus/icons-vue";
import { nextTick, ref } from "vue";
import { useRouter } from "vue-router";
import { formatUserError } from "../../workspace/jobPresentation";
import { useSession } from "../../workspace/session";

const props = defineProps<{
  returnPath?: string;
  expired: boolean;
  notice: string;
  sessionError: string;
}>();
const emit = defineEmits<{ retry: []; clearNotice: [] }>();
const router = useRouter();
const { loginAccount, registerAccount, loading } = useSession();
const registering = ref(false);
const username = ref("");
const nickname = ref("");
const password = ref("");
const confirmation = ref("");
const visible = ref(false);
const showConfirmation = ref(false);
const busy = ref(false);
const error = ref("");
const created = ref("");
const passwordInput = ref<HTMLInputElement>();
const confirmInput = ref<HTMLInputElement>();

function switchMode(register: boolean) {
  if (registering.value === register) return;
  registering.value = register;
  password.value = confirmation.value = error.value = created.value = "";
  visible.value = showConfirmation.value = false;
  emit("clearNotice");
}

async function submit() {
  if (busy.value || loading.value) return;
  error.value = created.value = "";
  emit("clearNotice");
  if (registering.value && password.value !== confirmation.value) {
    error.value = "两次输入的密码不一致。";
    confirmInput.value?.focus();
    return;
  }
  busy.value = true;
  const credentials = {
    username: username.value.trim(),
    password: password.value,
  };
  try {
    if (registering.value) {
      const account = await registerAccount({
        ...credentials,
        nickname: nickname.value.trim(),
        confirmPassword: confirmation.value,
      });
      switchMode(false);
      username.value = account.username;
      created.value = "账号已创建，请输入密码登录。";
      await nextTick();
      passwordInput.value?.focus();
    } else {
      await loginAccount(credentials);
      await router.replace(props.returnPath ?? "/");
    }
  } catch (cause) {
    error.value = formatUserError(
      cause,
      registering.value ? "注册失败。" : "登录失败。",
    );
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <section class="guest" aria-labelledby="auth-title">
    <svg class="plane" aria-hidden="true" viewBox="0 0 420 260" fill="none">
      <g stroke="currentColor" stroke-width="1.6" stroke-linejoin="round">
        <path
          stroke-dasharray="6 7"
          d="M82 144C5 245 275 251 253 171C240 131 161 188 220 205Q263 224 432 145"
        />
        <path
          d="M43 91 173 46 129 130 100 114 79 139 73 106Z"
          fill="var(--paper)"
        />
        <path
          d="M73 106 173 46 89 111 79 139Z"
          fill="currentColor"
          fill-opacity=".25"
        />
        <path d="M89 111 100 114M79 139 89 111" />
      </g>
      <g fill="currentColor">
        <circle cx="259" cy="17" r="2.5" />
        <circle cx="13" cy="194" r="2.5" />
        <path
          d="M308 29Q310 48 328 49Q310 50 308 69Q306 50 288 49Q306 48 308 29"
        />
      </g>
    </svg>
    <svg class="book" aria-hidden="true" viewBox="0 0 510 300" fill="none">
      <defs>
        <linearGradient id="page-ink" x1="0" x2="0" y1="0" y2="1">
          <stop stop-color="var(--paper)" stop-opacity=".88" />
          <stop offset="1" stop-color="currentColor" stop-opacity=".1" />
        </linearGradient>
        <linearGradient id="page-edge">
          <stop stop-color="currentColor" stop-opacity=".28" />
          <stop offset=".45" stop-color="currentColor" />
          <stop offset="1" stop-color="currentColor" stop-opacity="0" />
        </linearGradient>
      </defs>
      <g stroke="url(#page-edge)" stroke-width="1.6" stroke-linecap="round">
        <path
          d="M-20 241Q168 161 231 237Q287 162 486 245"
          stroke-width="6"
          opacity=".58"
        />
        <path
          d="M-20 229Q146 144 231 237Q303 149 460 227M-20 205Q151 133 231 237Q321 129 450 207"
          fill="url(#page-ink)"
        />
        <path
          d="M-20 183Q142 115 231 237Q284 118 441 187M-20 116Q172 74 231 237Q312 100 441 187"
          fill="url(#page-ink)"
        />
        <path d="M-20 181Q157 107 231 237Q295 120 441 187" />
      </g>
      <g fill="currentColor">
        <circle cx="110" cy="17" r="2" />
        <circle cx="88" cy="53" r="2.4" />
        <circle cx="208" cy="113" r="2.4" />
        <circle cx="240" cy="100" r="2" />
        <path
          d="M147 65Q149 82 166 84Q149 85 147 103Q145 85 128 84Q145 82 147 65"
        />
      </g>
    </svg>
    <article class="entry">
      <header>
        <span class="mark"
          ><svg
            aria-hidden="true"
            viewBox="0 0 40 40"
            fill="none"
            stroke="currentColor"
            stroke-linecap="round"
            stroke-linejoin="round"
            stroke-width="2.15"
          >
            <path
              d="M20 11Q14 4 3 8V31Q13 27 20 34Q27 27 37 31V8Q26 4 20 11V34"
            /></svg
        ></span>
        <h1 id="auth-title">欢迎使用 ExamPilot</h1>
        <p>智能资料解析、精准诊断与无冲突复习规划</p>
      </header>
      <div class="switch" role="group" aria-label="认证方式">
        <button
          type="button"
          :aria-pressed="!registering"
          :disabled="busy"
          @click="switchMode(false)"
        >
          登录
        </button>
        <button
          type="button"
          :aria-pressed="registering"
          :disabled="busy"
          @click="switchMode(true)"
        >
          注册
        </button>
      </div>
      <p v-if="sessionError" class="ep-error" role="alert">
        {{ sessionError }}
        <button type="button" @click="emit('retry')">重试</button>
      </p>
      <p
        v-else-if="loading || created || notice || expired"
        role="status"
        class="message"
      >
        {{
          loading
            ? "正在检查会话…"
            : created || notice || "会话已过期，请重新登录。"
        }}
      </p>
      <form
        :key="registering ? 'register' : 'login'"
        @submit.prevent="submit"
        @input="error = ''"
      >
        <div class="field">
          <label for="entry-user">用户名</label>
          <div class="input-wrap">
            <User aria-hidden="true" /><input
              id="entry-user"
              name="username"
              v-model="username"
              autocomplete="username"
              placeholder="3–32 位字母、数字或下划线"
              aria-describedby="user-help"
              required
              minlength="3"
              maxlength="32"
              pattern="[A-Za-z0-9_]{3,32}"
              title="请输入 3–32 位英文字母、数字或下划线"
              :readonly="busy"
            />
          </div>
          <small id="user-help">仅支持英文字母、数字与下划线</small>
        </div>
        <div v-if="registering" class="field">
          <label for="entry-name">昵称</label>
          <div class="input-wrap">
            <Notebook aria-hidden="true" /><input
              id="entry-name"
              v-model="nickname"
              name="nickname"
              autocomplete="nickname"
              placeholder="请输入显示昵称"
              maxlength="50"
              pattern=".*\S.*"
              title="昵称不能全为空格"
              required
              :readonly="busy"
            />
          </div>
        </div>
        <div class="field">
          <label for="entry-password">密码</label>
          <div class="input-wrap">
            <Lock aria-hidden="true" />
            <input
              id="entry-password"
              ref="passwordInput"
              name="password"
              v-model="password"
              :type="visible ? 'text' : 'password'"
              :autocomplete="registering ? 'new-password' : 'current-password'"
              :placeholder="registering ? '至少 8 位' : '请输入密码'"
              :minlength="registering ? 8 : undefined"
              maxlength="128"
              required
              :readonly="busy"
            />
            <button
              type="button"
              :aria-label="visible ? '隐藏密码' : '显示密码'"
              @click="visible = !visible"
            >
              <component :is="visible ? Hide : View" aria-hidden="true" />
            </button>
          </div>
        </div>
        <div v-if="registering" class="field">
          <label for="entry-confirm">确认密码</label>
          <div class="input-wrap">
            <Lock aria-hidden="true" />
            <input
              id="entry-confirm"
              ref="confirmInput"
              name="confirmPassword"
              v-model="confirmation"
              :type="showConfirmation ? 'text' : 'password'"
              autocomplete="new-password"
              placeholder="请再次输入密码"
              minlength="8"
              maxlength="128"
              required
              :readonly="busy"
            />
            <button
              type="button"
              :aria-label="showConfirmation ? '隐藏确认密码' : '显示确认密码'"
              @click="showConfirmation = !showConfirmation"
            >
              <component
                :is="showConfirmation ? Hide : View"
                aria-hidden="true"
              />
            </button>
          </div>
        </div>
        <p v-if="error" role="alert" class="ep-error">{{ error }}</p>
        <button
          type="submit"
          class="primary submit"
          :disabled="busy || loading"
        >
          {{
            registering
              ? busy
                ? "提交中…"
                : "创建账号"
              : busy
                ? "登录中…"
                : "登录"
          }}
        </button>
      </form>
      <div class="other">
        {{ registering ? "已有账号？" : "还没有账号？"
        }}<button
          type="button"
          :disabled="busy"
          @click="switchMode(!registering)"
        >
          {{ registering ? "立即登录" : "立即注册" }}
        </button>
      </div>
      <footer>
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.7"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M12 2 21 6v6c0 5-5 8-9 10-4-2-9-5-9-10V6Z" />
          <path d="m8 12 3 3 5-6" />
        </svg>
        <span
          >{{
            returnPath ? "登录后将返回刚才的页面" : "登录后将自动进入学习概览"
          }}，你的课程资料与计划仅本人可见</span
        >
      </footer>
    </article>
  </section>
</template>
<style scoped>
.guest {
  --paper: light-dark(#f7faff, #1c2946);
  position: relative;
  isolation: isolate;
  overflow: clip;
  min-height: 100vh;
  min-height: 100dvh;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  place-items: center;
  padding: clamp(20px, 4vh, 48px) 20px;
  background:
    radial-gradient(ellipse at 50% 48%, var(--paper) 8%, transparent 76%),
    linear-gradient(
      115deg,
      light-dark(#e1ebfe, #111b33),
      light-dark(#eff4ff, #18233b) 48%,
      light-dark(#e4edff, #111b33)
    );
}
.plane,
.book {
  position: absolute;
  z-index: -1;
  pointer-events: none;
  color: light-dark(#8baaff, #526dac);
}
.plane {
  width: min(26vw, 460px);
  right: 0;
  top: 6%;
  opacity: 0.9;
}
.book {
  width: min(32vw, 570px);
  left: 0;
  bottom: 2%;
  opacity: 0.8;
  filter: drop-shadow(0 12px 8px #467ef328);
}
.entry {
  width: min(100%, 456px);
  min-width: 0;
  padding: 30px 26px 25px;
  border: 1px solid var(--line);
  border-radius: 19px;
  background: var(--surface);
  box-shadow:
    0 16px 36px -14px #23416a36,
    0 3px 7px #1723380d;
}
header {
  text-align: center;
}
.mark {
  display: grid;
  place-items: center;
  width: 76px;
  height: 76px;
  margin: 0 auto 16px;
  background: linear-gradient(145deg, #3978ed, #1949b6);
  color: white;
  border-radius: 18px;
  box-shadow: 0 7px 13px -5px #17357e55;
}
.mark svg {
  width: 48px;
}
h1 {
  font-size: 27px;
  font-weight: 700;
}
header p {
  margin: 5px 0 21px;
  color: var(--muted);
  font-size: 14px;
}
.switch {
  display: flex;
  border-radius: 8px;
  background: color-mix(in srgb, var(--line) 40%, var(--surface));
  padding: 4px;
  margin-bottom: 21px;
}
.switch button,
.input-wrap button,
.other button {
  background: transparent;
  min-height: 30px;
  padding: 0;
  border: none;
  color: var(--muted);
}
.switch button {
  flex: 1;
  font-weight: 500;
}
.switch button[aria-pressed="true"] {
  background: var(--surface);
  color: var(--accent);
  font-weight: 650;
  box-shadow: 0 2px 4px #1723381f;
}
form {
  display: grid;
  gap: 16px;
}
.field {
  display: grid;
  gap: 5px;
  font-size: 13px;
  min-width: 0;
}
label {
  font-weight: 600;
}
small,
.other,
footer {
  color: var(--muted);
}
small {
  font-size: 12px;
}
.input-wrap {
  display: flex;
  align-items: center;
  gap: 9px;
  background: var(--surface);
  padding: 0 4px 0 11px;
  border-radius: 7px;
  border: 1px solid var(--input-line);
  color: var(--muted);
}
.input-wrap:focus-within {
  border-color: var(--accent);
  box-shadow: var(--focus);
}
.input-wrap input {
  border: 0;
  padding: 0;
  flex: 1;
  min-width: 0;
  height: 39px;
  background: transparent;
  color: var(--ink);
  font: 400 14px var(--font-ui);
}
.guest .input-wrap input:focus-visible {
  outline: none;
  box-shadow: none;
}
.input-wrap button {
  width: 34px;
  height: 34px;
}
.input-wrap button:hover {
  color: var(--accent);
}
.input-wrap svg,
footer svg {
  width: 17px;
  flex: none;
}
form .submit {
  min-height: 42px;
  margin-top: 6px;
  width: 100%;
  font-size: 15px;
}
.other {
  text-align: center;
  font-size: 13px;
  margin: 9px 0 16px;
}
.other button {
  padding-inline: 3px;
  color: var(--accent);
}
.other button:hover {
  text-decoration: underline;
}
footer {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 10px;
  border-radius: 8px;
  border: 1px solid var(--line-soft);
  background: var(--surface-alt);
  font-size: 12px;
  line-height: 1.6;
}
.message {
  font-size: 13px;
  color: var(--accent);
  margin: 0 0 14px;
}
@media (max-width: 780px), (max-height: 720px) {
  .mark {
    width: 56px;
    height: 56px;
    border-radius: 14px;
    margin-bottom: 10px;
  }
  .mark svg {
    width: 36px;
  }
  .entry {
    padding-block: 20px;
  }
  h1 {
    font-size: 24px;
  }
  header p {
    margin-bottom: 16px;
  }
}
@media (max-width: 780px) {
  .plane,
  .book {
    display: none;
  }
}
@media (max-width: 560px) {
  .guest {
    padding: 16px 12px;
  }
  .entry {
    padding: 22px 16px;
  }
  .input-wrap input {
    font-size: 16px;
    height: 42px;
  }
  h1 {
    font-size: 21px;
  }
  header p {
    font-size: 13px;
  }
  .switch button {
    min-height: 38px;
  }
}
</style>
