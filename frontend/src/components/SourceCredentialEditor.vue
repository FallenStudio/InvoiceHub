<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { ApiError } from "../api/client";
import { errorText } from "../format";
import {
  AUTH_MODE_LABELS,
  fetchSourceById,
  isCredentialStoreSupported,
  isSourceRunning,
  revokeSourceCredential,
  saveSourceCredential,
  type ServerSource,
  type ServerSourceCapabilities,
  type SourceAuthMode,
  validateCredentialInput,
} from "../stores/sources";
import { toast } from "../toast";

// Write-only SFTP credential management shared by SettingsSourcesPanel and ServerSourcesPanel.
// Secrets never enter Pinia/localStorage, are wiped immediately after submit/switch/unmount,
// and unknown responses trigger read-only source state verification instead of replaying writes.
const props = withDefaults(
  defineProps<{
    source: ServerSource;
    capabilities: ServerSourceCapabilities | null;
    disabled?: boolean;
    compact?: boolean;
  }>(),
  { disabled: false, compact: false },
);

const emit = defineEmits<{ updated: [source: ServerSource] }>();

const selectedMode = ref<SourceAuthMode>(props.source.auth_mode ?? "ssh_agent");
const secretInput = ref("");
const busy = ref(false);
const checking = ref(false);
const unknownOutcome = ref(false);
const error = ref("");
const notice = ref("");
const storeUnavailableHint = ref(false);

const currentMode = computed<SourceAuthMode>(() => props.source.auth_mode ?? "ssh_agent");
const running = computed(() => isSourceRunning(props.source));
const storeSupported = computed(() => isCredentialStoreSupported(props.capabilities, selectedMode.value));
const needsCredentialBanner = computed(
  () => props.source.connection === "auth_required" || props.source.error_code === "auth_required",
);
const locked = computed(() => Boolean(props.disabled || running.value || busy.value || checking.value));

watch(
  () => `${props.source.id}:${props.source.revision}:${props.source.auth_mode ?? "ssh_agent"}`,
  () => {
    selectedMode.value = props.source.auth_mode ?? "ssh_agent";
    secretInput.value = "";
    unknownOutcome.value = false;
    storeUnavailableHint.value = false;
    error.value = "";
  },
);

watch(selectedMode, () => {
  secretInput.value = "";
  error.value = "";
  storeUnavailableHint.value = false;
});

onBeforeUnmount(() => {
  secretInput.value = "";
});

async function recheckSourceState(): Promise<void> {
  if (checking.value) return;
  checking.value = true;
  error.value = "";
  try {
    const fresh = await fetchSourceById(props.source.id);
    unknownOutcome.value = false;
    emit("updated", fresh);
    notice.value = "已重新核对来源认证状态。";
  } catch (cause) {
    error.value = errorText(cause) || "重查来源状态失败，请稍后重试。";
  } finally {
    checking.value = false;
  }
}

async function submitCredential(): Promise<void> {
  if (locked.value || unknownOutcome.value) return;
  error.value = "";
  notice.value = "";
  storeUnavailableHint.value = false;

  const validationError = validateCredentialInput(selectedMode.value, secretInput.value);
  if (validationError) {
    error.value = validationError;
    return;
  }

  const secretToSend = selectedMode.value === "ssh_agent" ? undefined : secretInput.value;
  const targetRevision = props.source.revision;
  const targetMode = selectedMode.value;
  // Clear plaintext input from reactive memory immediately as submission starts.
  secretInput.value = "";
  busy.value = true;

  try {
    const updated = await saveSourceCredential(props.source.id, targetRevision, targetMode, secretToSend);
    emit("updated", updated);
    notice.value =
      targetMode === "ssh_agent"
        ? `已将「${props.source.name}」切换为 SSH Agent（系统旧凭据已清除）。`
        : `已将「${props.source.name}」的凭据存入系统凭据库（不回显、不写入配置文件）。`;
    toast(targetMode === "ssh_agent" ? "已切换为 SSH Agent" : "已保存系统凭据");
  } catch (cause) {
    if (cause instanceof ApiError && cause.code === "credential_store_unavailable") {
      storeUnavailableHint.value = true;
      error.value = cause.message;
      return;
    }
    if (cause instanceof ApiError && cause.status >= 400 && cause.status < 500) {
      error.value = cause.message;
      if (cause.status === 409) {
        try {
          const fresh = await fetchSourceById(props.source.id);
          emit("updated", fresh);
        } catch {
          // Keep conflict error message visible when immediate reload fails.
        }
      }
      return;
    }
    // Unknown write outcome (network drop / 5xx): lock writes and query read-only state without replaying.
    unknownOutcome.value = true;
    error.value = `${errorText(cause)}（结果待核对，已锁定重发并正在查询当前来源状态。）`;
    await recheckSourceState();
  } finally {
    secretInput.value = "";
    busy.value = false;
  }
}

async function revokeCredential(): Promise<void> {
  if (locked.value || unknownOutcome.value || !props.source.has_credential) return;
  error.value = "";
  notice.value = "";
  secretInput.value = "";
  busy.value = true;
  try {
    const updated = await revokeSourceCredential(props.source.id, props.source.revision);
    emit("updated", updated);
    notice.value = `已从系统凭据库撤销「${props.source.name}」的 SFTP 凭据。`;
    toast("已撤销系统凭据");
  } catch (cause) {
    if (cause instanceof ApiError && cause.code === "credential_store_unavailable") {
      storeUnavailableHint.value = true;
      error.value = cause.message;
      return;
    }
    if (cause instanceof ApiError && cause.status >= 400 && cause.status < 500) {
      error.value = cause.message;
      if (cause.status === 409) {
        try {
          const fresh = await fetchSourceById(props.source.id);
          emit("updated", fresh);
        } catch {
          // Keep existing error banner.
        }
      }
      return;
    }
    unknownOutcome.value = true;
    error.value = `${errorText(cause)}（撤销结果待核对，已锁定重发并正在查询当前来源状态。）`;
    await recheckSourceState();
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section class="source-cred" :class="{ 'source-cred--compact': compact }" aria-label="SFTP 认证与系统凭据">
    <div class="source-cred__head">
      <strong>SFTP 认证方式</strong>
      <div class="source-cred__tags">
        <span class="tag">{{ AUTH_MODE_LABELS[currentMode] }}</span>
        <span
          v-if="currentMode !== 'ssh_agent'"
          class="tag"
          :class="source.has_credential ? 'pill-ok' : 'pill-warn'"
        >{{ source.has_credential ? "已存系统凭据" : "尚未保存凭据" }}</span>
        <span v-else class="tag">使用 SSH Agent</span>
      </div>
    </div>

    <p v-if="needsCredentialBanner" class="overview-notice overview-notice--warn" role="status">
      当前需要配置或重新保存 SFTP 认证凭据（例如未保存凭据、已撤销，或确认了新的主机指纹），完成认证后才可继续连接读取。
    </p>

    <div class="period-segment" role="group" :aria-label="`${source.name} SFTP 认证方式`">
      <button
        type="button"
        :aria-pressed="selectedMode === 'ssh_agent'"
        :disabled="locked || unknownOutcome"
        @click="selectedMode = 'ssh_agent'"
      >SSH Agent</button>
      <button
        type="button"
        :aria-pressed="selectedMode === 'credential_password'"
        :disabled="locked || unknownOutcome"
        @click="selectedMode = 'credential_password'"
      >系统凭据 · 密码</button>
      <button
        type="button"
        :aria-pressed="selectedMode === 'credential_key'"
        :disabled="locked || unknownOutcome"
        @click="selectedMode = 'credential_key'"
      >系统凭据 · 私钥</button>
    </div>

    <p v-if="!storeSupported || storeUnavailableHint" class="overview-notice overview-notice--warn" role="status">
      当前未检测到桌面宿主系统凭据库（macOS Keychain / Windows Credential Manager）；系统不会把明文密码或私钥写入配置文件或浏览器存储，请在桌面端保存凭据或改用 SSH Agent。
    </p>

    <label v-if="selectedMode === 'credential_password'" class="field">
      <span>SFTP 登录密码（只写不回显）</span>
      <input
        v-model="secretInput"
        type="password"
        autocomplete="new-password"
        maxlength="1023"
        :disabled="locked || unknownOutcome"
        placeholder="输入新密码；提交后立即清空且不回显旧值"
      >
    </label>

    <label v-else-if="selectedMode === 'credential_key'" class="field">
      <span>SFTP OpenSSH / PEM 私钥（只写不回显；带口令私钥请改用 SSH Agent）</span>
      <textarea
        v-model="secretInput"
        rows="4"
        autocomplete="off"
        spellcheck="false"
        :disabled="locked || unknownOutcome"
        placeholder="粘贴 -----BEGIN OPENSSH PRIVATE KEY----- 至 -----END OPENSSH PRIVATE KEY-----"
      />
    </label>

    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
    <p v-else-if="notice" class="banner banner--ok" role="status">{{ notice }}</p>

    <div class="actions">
      <button
        type="button"
        class="primary"
        :disabled="locked || unknownOutcome || (selectedMode === 'ssh_agent' && currentMode === 'ssh_agent' && !source.has_credential)"
        :aria-busy="busy"
        @click="submitCredential"
      >{{ busy ? "提交中…" : selectedMode === "ssh_agent" ? "切回 SSH Agent" : "保存系统凭据" }}</button>
      <button
        v-if="source.has_credential"
        type="button"
        class="ghost danger"
        :disabled="locked || unknownOutcome"
        @click="revokeCredential"
      >撤销已存凭据</button>
      <button
        v-if="unknownOutcome"
        type="button"
        :disabled="checking"
        :aria-busy="checking"
        @click="recheckSourceState"
      >{{ checking ? "查询中…" : "重查来源状态" }}</button>
    </div>
  </section>
</template>

<style scoped>
.source-cred {
  display: grid;
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface-2);
  min-width: 0;
}
.source-cred--compact {
  padding: 10px;
}
.source-cred__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.source-cred__head strong {
  font-size: 13.5px;
}
.source-cred__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.source-cred > .period-segment {
  justify-self: start;
  flex-wrap: wrap;
}
.source-cred textarea {
  width: 100%;
  font-family: Consolas, "SFMono-Regular", monospace;
  font-size: 12px;
  padding: 8px 10px;
  resize: vertical;
}
</style>
