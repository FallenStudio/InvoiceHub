<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { request } from "../api/client";
import type { OcrServiceStatusPayload, OcrSettingsPayload, PreferencesData, PreferencesPayload } from "../api/types";
import { errorText } from "../format";
import { macBridge } from "../settingsHelpers";
import { useCompaniesStore } from "../stores/companies";
import { toast } from "../toast";

const props = defineProps<{
  ocrSettings: OcrSettingsPayload | null;
  ocrStatus: OcrServiceStatusPayload | null;
  preferences: PreferencesData;
  error?: string;
}>();
const emit = defineEmits<{
  ocrUpdated: [payload: OcrSettingsPayload];
  preferencesUpdated: [payload: PreferencesPayload];
  navigate: [path: string];
}>();

const companiesStore = useCompaniesStore();

type ProviderMode = "disabled" | "paddle_api" | "paddle_self_hosted";

const savedMode = computed<ProviderMode>(() => {
  const mode = props.ocrSettings?.provider_mode;
  return mode === "paddle_api" || mode === "paddle_self_hosted" ? mode : "disabled";
});
const savedEndpoint = computed(() => String(props.ocrSettings?.endpoint_url ?? "").trim());
const savedTimeout = computed(() => Number(props.ocrSettings?.timeout_seconds ?? 30));
const savedConsent = computed(() => Boolean(props.ocrSettings?.cloud_consent_acknowledged));
const savedCompanies = computed(() => [...(props.ocrSettings?.enabled_companies ?? [])]);
const tokenConfigured = computed(() => Boolean(props.ocrSettings?.token_configured));
const defaultApiUrl = computed(() => props.ocrSettings?.default_paddle_api_url || "https://paddleocr.aistudio-app.com/ocr");
const ready = computed(() => Boolean(props.ocrStatus?.running || props.ocrSettings?.ready));

const draftMode = ref<ProviderMode>(savedMode.value);
const draftEndpoint = ref(savedEndpoint.value);
const draftTimeout = ref(savedTimeout.value);
const draftConsent = ref(savedConsent.value);
const draftCompanies = ref<string[]>([...savedCompanies.value]);
const draftToken = ref("");
const clearToken = ref(false);

const draftOcrDir = ref(props.preferences.ocr_candidate_dir);
const ocrDirDirty = computed(() => draftOcrDir.value.trim() !== props.preferences.ocr_candidate_dir);

const busy = ref<"" | "saveOcr" | "pickDir" | "saveDir" | "resetDir" | "openLog">("");
const ocrError = ref("");
const ocrNotice = ref("");
const dirError = ref("");
const dirNotice = ref("");

function sameStringList(a: readonly string[], b: readonly string[]): boolean {
  if (a.length !== b.length) return false;
  const setB = new Set(b);
  return a.every((item) => setB.has(item));
}

const ocrDirty = computed(
  () =>
    draftMode.value !== savedMode.value
    || draftEndpoint.value.trim() !== savedEndpoint.value
    || Number(draftTimeout.value) !== savedTimeout.value
    || draftConsent.value !== savedConsent.value
    || !sameStringList(draftCompanies.value, savedCompanies.value)
    || draftToken.value.trim().length > 0
    || clearToken.value,
);

// Preserve unsaved OCR form edits across background SSE refreshes.
watch(
  () => [savedMode.value, savedEndpoint.value, savedTimeout.value, savedConsent.value, savedCompanies.value.join(",")] as const,
  ([nextMode, nextEndpoint, nextTimeout, nextConsent], prev) => {
    const prevMode = prev?.[0] ?? "disabled";
    const prevEndpoint = prev?.[1] ?? "";
    const prevTimeout = prev?.[2] ?? 30;
    const prevConsent = prev?.[3] ?? false;
    const prevCompanies = prev?.[4] ? prev[4].split(",").filter(Boolean) : [];
    const wasDirty =
      draftMode.value !== prevMode
      || draftEndpoint.value.trim() !== prevEndpoint
      || Number(draftTimeout.value) !== prevTimeout
      || draftConsent.value !== prevConsent
      || !sameStringList(draftCompanies.value, prevCompanies)
      || draftToken.value.trim().length > 0
      || clearToken.value;
    if (!wasDirty) {
      draftMode.value = nextMode;
      draftEndpoint.value = nextEndpoint;
      draftTimeout.value = nextTimeout;
      draftConsent.value = nextConsent;
      draftCompanies.value = [...savedCompanies.value];
    }
  },
  { immediate: true },
);

watch(
  () => props.preferences.ocr_candidate_dir,
  (nextDir, prevDir) => {
    const wasDirty = draftOcrDir.value.trim() !== (prevDir ?? "");
    if (!wasDirty) draftOcrDir.value = nextDir;
  },
  { immediate: true },
);

const statusLabel = computed(() =>
  ready.value ? "已就绪" : savedMode.value === "disabled" ? "未启用" : "待完善配置",
);

function toggleCompany(companyId: string, checked: boolean): void {
  if (checked) {
    if (!draftCompanies.value.includes(companyId)) {
      draftCompanies.value = [...draftCompanies.value, companyId];
    }
  } else {
    draftCompanies.value = draftCompanies.value.filter((id) => id !== companyId);
  }
}

async function saveOcrSettings(): Promise<void> {
  if (busy.value) return;
  const timeout = Number(draftTimeout.value);
  if (!Number.isInteger(timeout) || timeout < 3 || timeout > 120) {
    ocrError.value = "请求超时须为 3 到 120 之间的整数秒。";
    return;
  }
  if (draftMode.value === "paddle_self_hosted" && !draftEndpoint.value.trim()) {
    ocrError.value = "自建 PaddleOCR 模式须填写服务地址。";
    return;
  }
  busy.value = "saveOcr";
  ocrError.value = "";
  ocrNotice.value = "";
  try {
    const body: Record<string, unknown> = {
      provider_mode: draftMode.value,
      endpoint_url: draftEndpoint.value.trim(),
      timeout_seconds: timeout,
      cloud_consent_acknowledged: draftConsent.value,
      enabled_companies: draftCompanies.value,
    };
    if (clearToken.value) {
      body.clear_token = true;
    } else if (draftToken.value.trim()) {
      body.access_token = draftToken.value.trim();
    }
    const payload = await request<OcrSettingsPayload>("/api/v1/ocr/settings", {
      method: "PUT",
      body,
    });
    draftToken.value = "";
    clearToken.value = false;
    draftMode.value = (payload.provider_mode === "paddle_api" || payload.provider_mode === "paddle_self_hosted")
      ? payload.provider_mode
      : "disabled";
    draftEndpoint.value = String(payload.endpoint_url ?? "").trim();
    draftTimeout.value = Number(payload.timeout_seconds ?? timeout);
    draftConsent.value = Boolean(payload.cloud_consent_acknowledged);
    draftCompanies.value = [...(payload.enabled_companies ?? [])];
    emit("ocrUpdated", payload);
    ocrNotice.value = payload.message || "OCR 配置已保存。";
    toast("OCR 配置已保存");
  } catch (cause) {
    ocrError.value = errorText(cause) || "保存 OCR 配置失败";
  } finally {
    busy.value = "";
  }
}

async function pickOcrCandidateDir(): Promise<void> {
  if (busy.value) return;
  busy.value = "pickDir";
  dirError.value = "";
  try {
    const bridge = macBridge();
    const payload = bridge?.pickOcrCandidateDir
      ? await bridge.pickOcrCandidateDir()
      : await request<{ selected?: boolean; path?: string }>("/api/v1/ocr/pick-folder", {
          method: "POST",
          body: {},
          timeoutMs: 125_000,
        });
    if (payload?.selected) {
      draftOcrDir.value = String(payload.path || "");
      dirNotice.value = "已选择候选目录，请点击「保存目录」生效。";
      toast("已选择 OCR 候选目录，请保存生效");
    }
  } catch (cause) {
    dirError.value = errorText(cause) || "选择 OCR 候选目录失败";
  } finally {
    busy.value = "";
  }
}

async function saveOcrDir(nextDir: string, mode: "saveDir" | "resetDir"): Promise<void> {
  if (busy.value) return;
  busy.value = mode;
  dirError.value = "";
  dirNotice.value = "";
  try {
    const payload = await request<PreferencesPayload>("/api/v1/preferences", {
      method: "PUT",
      body: { ocr_candidate_dir: nextDir },
    });
    draftOcrDir.value = String(payload.preferences?.ocr_candidate_dir ?? nextDir).trim();
    emit("preferencesUpdated", payload);
    const msg = nextDir ? "OCR 默认候选目录已保存。" : "已恢复默认：跟随当前活动发票目录。";
    dirNotice.value = msg;
    toast(msg);
  } catch (cause) {
    dirError.value = errorText(cause) || "保存 OCR 候选目录失败";
  } finally {
    busy.value = "";
  }
}

async function openOcrLogDir(): Promise<void> {
  if (busy.value) return;
  busy.value = "openLog";
  ocrError.value = "";
  try {
    await request("/api/v1/ocr/open-log-dir", { method: "POST", body: {} });
    toast("已打开 OCR 日志目录");
  } catch (cause) {
    ocrError.value = errorText(cause) || "打开 OCR 日志目录失败";
  } finally {
    busy.value = "";
  }
}
</script>

<template>
  <section class="settings-panel" aria-label="OCR 识别设置">
    <div class="settings-panel__head">
      <h3>OCR 识别</h3>
      <p>用于识别扫描件、图片发票与工资社保截图；支持 PaddleOCR 官方接口或自建服务。</p>
    </div>

    <p v-if="error" class="banner banner--error" role="alert">读取 OCR 配置失败：{{ error }}</p>
    <p v-if="ocrError" class="banner banner--error" role="alert">{{ ocrError }}</p>
    <p v-else-if="ocrNotice" class="banner banner--ok" role="status">{{ ocrNotice }}</p>

    <form class="settings-card" @submit.prevent="saveOcrSettings">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>OCR 服务配置</h4>
          <p>{{ ocrStatus?.message || ocrSettings?.message || "默认停用；按需选择云端官方接口或本机/局域网自建服务。" }}</p>
        </div>
        <span class="tag" :class="ready ? 'pill-ok' : savedMode === 'disabled' ? '' : 'pill-warn'">{{ statusLabel }}</span>
      </div>

      <div class="period-segment" role="group" aria-label="OCR 服务模式">
        <button
          type="button"
          :aria-pressed="draftMode === 'disabled'"
          :disabled="Boolean(busy)"
          @click="draftMode = 'disabled'"
        >停用</button>
        <button
          type="button"
          :aria-pressed="draftMode === 'paddle_api'"
          :disabled="Boolean(busy)"
          @click="draftMode = 'paddle_api'"
        >PaddleOCR 官方 API</button>
        <button
          type="button"
          :aria-pressed="draftMode === 'paddle_self_hosted'"
          :disabled="Boolean(busy)"
          @click="draftMode = 'paddle_self_hosted'"
        >自建服务</button>
      </div>

      <template v-if="draftMode !== 'disabled'">
        <div class="settings-form-grid">
          <label class="field">
            <span>{{ draftMode === "paddle_api" ? "接口地址（留空使用官方默认地址）" : "自建服务地址（必填）" }}</span>
            <input
              v-model="draftEndpoint"
              type="url"
              autocomplete="off"
              :required="draftMode === 'paddle_self_hosted'"
              :placeholder="draftMode === 'paddle_api' ? defaultApiUrl : '例如 http://127.0.0.1:8866/ocr'"
              :disabled="Boolean(busy)"
            >
          </label>
          <label class="field settings-field--narrow">
            <span>请求超时（秒）</span>
            <input
              v-model.number="draftTimeout"
              type="number"
              min="3"
              max="120"
              required
              :disabled="Boolean(busy)"
            >
          </label>
        </div>

        <div class="settings-form-grid">
          <label class="field">
            <span>
              Access Token
              <span class="tag" :class="tokenConfigured ? 'pill-ok' : ''">{{ tokenConfigured ? "已配置" : "未配置" }}</span>
            </span>
            <input
              v-model="draftToken"
              type="password"
              autocomplete="new-password"
              :placeholder="tokenConfigured ? '留空保持当前已保存的 Token 不变' : '填写认证 Token（仅保存于本机受保护密钥文件）'"
              :disabled="Boolean(busy) || clearToken"
            >
          </label>
          <label v-if="tokenConfigured" class="settings-checkbox settings-checkbox--inline">
            <input v-model="clearToken" type="checkbox" :disabled="Boolean(busy)">
            <span>保存时清除已存储的 Token</span>
          </label>
        </div>

        <template v-if="draftMode === 'paddle_api'">
          <label class="settings-checkbox">
            <input v-model="draftConsent" type="checkbox" :disabled="Boolean(busy)">
            <span>
              我已确认隐私说明：使用官方 API 时，待识别图片将上传至 PaddleOCR 云端接口
              <small class="muted settings-checkbox__hint">已识别结果按内容哈希缓存在本机，避免重复上传；Token 绝不写入诊断支持包。</small>
            </span>
          </label>

          <div class="settings-subblock">
            <div class="settings-subblock__head">
              <strong>允许使用云端 OCR 的公司</strong>
              <small class="muted">仅对下方勾选的公司在工资社保截图等场景自动调用云端 OCR，未勾选公司默认不上传。</small>
            </div>
            <div v-if="companiesStore.companies.length" class="settings-check-grid" aria-label="启用云端 OCR 的公司">
              <label v-for="company in companiesStore.companies" :key="company.id" class="settings-checkbox">
                <input
                  type="checkbox"
                  :checked="draftCompanies.includes(company.id)"
                  :disabled="Boolean(busy)"
                  @change="toggleCompany(company.id, ($event.target as HTMLInputElement).checked)"
                >
                <span>{{ company.name }}</span>
              </label>
            </div>
            <p v-else class="muted">尚未登记公司；添加公司后可在此按公司勾选授权。</p>
          </div>
        </template>
      </template>

      <div class="actions">
        <button type="submit" class="primary" :disabled="Boolean(busy) || !ocrDirty" :aria-busy="busy === 'saveOcr'">
          {{ busy === "saveOcr" ? "保存中…" : "保存 OCR 配置" }}
        </button>
        <button type="button" class="ghost" :disabled="Boolean(busy)" @click="emit('navigate', '/ocr')">前往单文件识别页</button>
        <button type="button" class="ghost" :disabled="Boolean(busy)" :aria-busy="busy === 'openLog'" @click="openOcrLogDir">
          {{ busy === "openLog" ? "打开中…" : "打开日志目录" }}
        </button>
      </div>
    </form>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>OCR 默认候选目录</h4>
          <p>打开 OCR 单文件识别页时默认列出的文件夹；留空则自动跟随当前活动发票目录。</p>
        </div>
      </div>

      <p v-if="dirError" class="banner banner--error" role="alert">{{ dirError }}</p>
      <p v-else-if="dirNotice" class="banner banner--ok" role="status">{{ dirNotice }}</p>

      <div class="settings-field-row">
        <label class="field settings-field-row__grow">
          <span>默认候选目录</span>
          <input v-model="draftOcrDir" type="text" autocomplete="off" placeholder="留空则跟随当前活动发票目录" :title="draftOcrDir">
        </label>
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'pickDir'" @click="pickOcrCandidateDir">
          {{ busy === "pickDir" ? "选择中…" : "选择文件夹" }}
        </button>
        <button
          type="button"
          class="primary"
          :disabled="Boolean(busy) || !ocrDirDirty"
          :aria-busy="busy === 'saveDir'"
          @click="saveOcrDir(draftOcrDir.trim(), 'saveDir')"
        >{{ busy === "saveDir" ? "保存中…" : "保存目录" }}</button>
        <button
          type="button"
          class="ghost"
          :disabled="Boolean(busy) || !preferences.ocr_candidate_dir"
          :aria-busy="busy === 'resetDir'"
          @click="saveOcrDir('', 'resetDir')"
        >恢复跟随发票目录</button>
      </div>
    </article>
  </section>
</template>
