<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { request } from "../api/client";
import type {
  Company,
  CompanyListPayload,
  OcrExtractResult,
  OcrFileItem,
  OcrListFilesPayload,
  OcrServiceStatusPayload,
  OcrSettingsPayload,
  PreferencesPayload,
} from "../api/types";
import { errorText } from "../format";
import { useModulesStore } from "../stores/modules";
import { toast } from "../toast";

const props = defineProps<{ active: boolean }>();
const emit = defineEmits<{ navigate: [path: string] }>();
const modules = useModulesStore();

const providerMode = ref("disabled");
const endpointUrl = ref("");
const accessToken = ref("");
const tokenConfigured = ref(false);
const cloudConsent = ref(false);
const companies = ref<Company[]>([]);
const enabledCompanies = ref<string[]>([]);
const statusPayload = ref<OcrServiceStatusPayload | null>(null);
const candidateFolder = ref("");
const candidateFiles = ref<OcrFileItem[]>([]);
const selectedFile = ref("");
const extractedText = ref("");
const extractSummary = ref("");
const banner = ref<{ tone: "ok" | "note" | "error"; text: string } | null>(null);
const busy = ref<"" | "load" | "save" | "clear" | "pick-file" | "extract" | "pick-folder" | "log-dir">("");

const isCloud = computed(() => providerMode.value === "paddle_api");
const statusTone = computed(() => {
  const status = String(statusPayload.value?.status || "disabled");
  if (status === "running" || status === "ready") return "pill-ok";
  if (status === "disabled") return "pill-warn";
  return "pill-danger";
});

let loadGeneration = 0;

async function loadStatus(): Promise<void> {
  const status = await request<OcrServiceStatusPayload>("/api/v1/ocr/service-status");
  statusPayload.value = status;
}

async function loadFiles(): Promise<void> {
  const payload = await request<OcrListFilesPayload>("/api/v1/ocr/list-files", {
    method: "POST",
    body: { folder: candidateFolder.value },
  });
  candidateFiles.value = Array.isArray(payload.items) ? payload.items : [];
  if (payload.ok === false && payload.message) {
    banner.value = { tone: "note", text: payload.message };
  }
}

async function loadAll(): Promise<void> {
  const mine = ++loadGeneration;
  busy.value = "load";
  try {
    const [prefsResp, settingsResp, companiesResp, statusResp] = await Promise.all([
      request<PreferencesPayload>("/api/v1/preferences"),
      request<OcrSettingsPayload>("/api/v1/ocr/settings"),
      request<CompanyListPayload>("/api/v1/companies").catch(() => ({ ok: true, revision: 0, companies: [] as Company[], monitored_company_id: null, target_id: "", watch_dir: "" })),
      request<OcrServiceStatusPayload>("/api/v1/ocr/service-status"),
    ]);
    if (mine !== loadGeneration) return;
    const prefs = prefsResp.preferences ?? (prefsResp as unknown as { ocr_candidate_dir?: string });
    candidateFolder.value = String(prefs.ocr_candidate_dir ?? "").trim();
    providerMode.value = settingsResp.provider_mode || "disabled";
    endpointUrl.value = settingsResp.endpoint_url || "";
    accessToken.value = "";
    tokenConfigured.value = Boolean(settingsResp.token_configured);
    cloudConsent.value = Boolean(settingsResp.cloud_consent_acknowledged);
    companies.value = Array.isArray(companiesResp.companies) ? companiesResp.companies : [];
    enabledCompanies.value = Array.isArray(settingsResp.enabled_companies) ? settingsResp.enabled_companies : [];
    statusPayload.value = statusResp;
    await loadFiles();
  } catch (cause) {
    if (mine === loadGeneration) {
      banner.value = { tone: "error", text: errorText(cause) || "读取 OCR 状态失败" };
    }
  } finally {
    if (mine === loadGeneration) busy.value = "";
  }
}

function toggleCompanyOptIn(companyId: string, checked: boolean): void {
  const next = new Set(enabledCompanies.value);
  if (checked) next.add(companyId);
  else next.delete(companyId);
  enabledCompanies.value = Array.from(next);
}

async function saveSettings(clearToken = false): Promise<void> {
  if (busy.value) return;
  busy.value = clearToken ? "clear" : "save";
  banner.value = null;
  try {
    const body: Record<string, unknown> = {
      provider_mode: providerMode.value || "disabled",
      endpoint_url: endpointUrl.value || "",
      cloud_consent_acknowledged: cloudConsent.value,
      enabled_companies: enabledCompanies.value,
    };
    if (clearToken) body.clear_token = true;
    else if (accessToken.value.trim()) body.access_token = accessToken.value.trim();

    const saved = await request<OcrSettingsPayload>("/api/v1/ocr/settings", { method: "PUT", body });
    accessToken.value = "";
    tokenConfigured.value = Boolean(saved.token_configured);
    enabledCompanies.value = Array.isArray(saved.enabled_companies) ? saved.enabled_companies : [];
    await loadStatus();
    const message = saved.message || "OCR 设置已保存。";
    banner.value = { tone: saved.ready ? "ok" : "note", text: message };
    if (saved.ready) toast(message);
  } catch (cause) {
    banner.value = { tone: "error", text: errorText(cause) || "OCR 设置保存失败。" };
  } finally {
    busy.value = "";
  }
}

async function pickFile(): Promise<void> {
  if (busy.value) return;
  busy.value = "pick-file";
  try {
    const payload = await request<{ selected?: boolean; path?: string }>("/api/v1/ocr/pick-file", {
      method: "POST",
      body: {},
    });
    if (payload.selected && payload.path) {
      selectedFile.value = payload.path;
    }
  } catch (cause) {
    banner.value = { tone: "error", text: errorText(cause) || "选择文件失败" };
  } finally {
    busy.value = "";
  }
}

function formatSummary(payload: OcrExtractResult): string {
  if (!payload.ok || !payload.invoice_fields) return "";
  const f = payload.invoice_fields;
  const parts: string[] = [];
  if (f.invoice_number) parts.push(`号码：${f.invoice_number}`);
  if (f.seller) parts.push(`销售方：${f.seller}`);
  if (f.buyer) parts.push(`购买方：${f.buyer}`);
  if (f.amount) parts.push(`价税合计：${f.amount}`);
  if (f.pretax_amount) parts.push(`除税：${f.pretax_amount}`);
  if (f.tax_amount) parts.push(`税额：${f.tax_amount}`);
  if (payload.confidence != null) parts.push(`平均置信度：${(payload.confidence * 100).toFixed(1)}%`);
  if (payload.validation_issues?.length) parts.push(`待核项：${payload.validation_issues.join("；")}`);
  return parts.join(" · ");
}

async function extractText(): Promise<void> {
  if (busy.value) return;
  busy.value = "extract";
  banner.value = null;
  try {
    const payload = await request<OcrExtractResult>("/api/v1/ocr/extract-text", {
      method: "POST",
      body: { path: selectedFile.value },
    });
    extractedText.value = payload.text || "";
    extractSummary.value = formatSummary(payload);
    banner.value = { tone: payload.ok ? "ok" : "note", text: payload.message || "识别完成" };
  } catch (cause) {
    banner.value = { tone: "error", text: errorText(cause) || "识别失败" };
  } finally {
    busy.value = "";
  }
}

async function copyResult(): Promise<void> {
  try {
    await navigator.clipboard.writeText(extractedText.value || "");
    toast("已复制识别结果");
  } catch {
    banner.value = { tone: "error", text: "复制失败，请手动选中文本框内容复制" };
  }
}

async function pickFolder(): Promise<void> {
  if (busy.value) return;
  busy.value = "pick-folder";
  try {
    const payload = await request<{ selected?: boolean; path?: string }>("/api/v1/ocr/pick-folder", {
      method: "POST",
      body: {},
    });
    if (payload.selected && payload.path) {
      candidateFolder.value = payload.path;
      try {
        await request("/api/v1/preferences", {
          method: "PUT",
          body: { ocr_candidate_dir: candidateFolder.value },
        });
      } catch (cause) {
        banner.value = { tone: "note", text: errorText(cause) || "OCR 候选目录偏好保存失败，本次仅临时使用所选目录。" };
      }
      await loadFiles();
    }
  } catch (cause) {
    banner.value = { tone: "error", text: errorText(cause) || "选择文件夹失败" };
  } finally {
    busy.value = "";
  }
}

async function openLogDir(): Promise<void> {
  if (busy.value) return;
  busy.value = "log-dir";
  try {
    await request("/api/v1/ocr/open-log-dir", { method: "POST", body: {} });
  } catch (cause) {
    banner.value = { tone: "error", text: errorText(cause) || "打开日志目录失败" };
  } finally {
    busy.value = "";
  }
}

watch(() => modules.refresh.ocr ?? 0, () => {
  void loadAll();
});

onMounted(() => {
  void loadAll();
});
</script>

<template>
  <div class="ws-native-stack" aria-label="OCR 工作台">
    <div class="ws-row-actions">
      <span class="tag" :class="statusTone">{{ statusPayload?.status || "disabled" }}</span>
      <span class="muted">{{ statusPayload?.message || "正在读取 OCR 状态…" }}</span>
      <button type="button" class="ghost" @click="emit('navigate', '/settings#ocr')">前往设置中管理</button>
    </div>

    <p v-if="banner" class="banner" :class="`banner--${banner.tone}`" :role="banner.tone === 'error' ? 'alert' : 'status'">
      {{ banner.text }}
    </p>

    <section class="panel" aria-label="OCR 提供方设置">
      <div class="panel__head">
        <div>
          <h3>OCR 提供方设置（PaddleOCR 官方 API / 自建服务）</h3>
          <p class="muted">{{ tokenConfigured ? "已保存 Access Token" : "未保存令牌" }}</p>
        </div>
      </div>
      <div class="ws-form-grid">
        <label class="field">
          提供方
          <select v-model="providerMode" aria-label="OCR 提供方" :disabled="Boolean(busy)">
            <option value="disabled">关闭（默认）</option>
            <option value="paddle_api">PaddleOCR 官方 API（星河社区）</option>
            <option value="paddle_self_hosted">自建 PaddleOCR 服务（本机/内网）</option>
          </select>
        </label>
        <label class="field">
          服务地址
          <input
            v-model="endpointUrl"
            type="url"
            placeholder="自建填 http://127.0.0.1:8866/ocr；官方 API 留空用默认地址"
            aria-label="OCR 服务地址"
            :disabled="Boolean(busy)"
          >
        </label>
        <label class="field">
          Access Token（仅存本机受保护密钥文件）
          <input
            v-model="accessToken"
            type="password"
            autocomplete="off"
            placeholder="留空保持不变"
            aria-label="Access Token"
            :disabled="Boolean(busy)"
          >
        </label>
      </div>
      <div v-if="isCloud" class="ws-native-stack" style="margin-top:10px">
        <label class="checkbox-inline">
          <input v-model="cloudConsent" type="checkbox" :disabled="Boolean(busy)">
          我已知晓：启用 PaddleOCR 官方 API 会将所选图片发送至云端识别（按文件哈希缓存避免重复计费，令牌不进明文配置与诊断包）。
        </label>
        <div v-if="companies.length" class="ws-row-actions">
          <span class="muted">允许自动调用云端 OCR 的公司（如社保截图识别）：</span>
          <label v-for="company in companies" :key="company.id" class="checkbox-inline">
            <input
              type="checkbox"
              :checked="enabledCompanies.includes(company.id)"
              :disabled="Boolean(busy)"
              @change="toggleCompanyOptIn(company.id, ($event.target as HTMLInputElement).checked)"
            >
            {{ company.name }}
          </label>
        </div>
      </div>
      <div class="actions" style="margin-top:12px">
        <button type="button" class="primary" :disabled="Boolean(busy)" :aria-busy="busy === 'save'" @click="saveSettings(false)">
          {{ busy === "save" ? "保存中…" : "保存设置" }}
        </button>
        <button type="button" class="ghost" :disabled="Boolean(busy)" :aria-busy="busy === 'clear'" @click="saveSettings(true)">
          {{ busy === "clear" ? "清除中…" : "清除令牌" }}
        </button>
      </div>
    </section>

    <div class="ws-native-grid">
      <article class="panel" aria-label="单文件识别">
        <div class="panel__head">
          <div>
            <h3>单文件识别</h3>
            <p class="path">{{ selectedFile || "未选择文件" }}</p>
          </div>
        </div>
        <div class="actions">
          <button type="button" class="primary" :disabled="Boolean(busy)" :aria-busy="busy === 'pick-file'" @click="pickFile">
            {{ busy === "pick-file" ? "选择中…" : "选择文件" }}
          </button>
          <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'extract'" @click="extractText">
            {{ busy === "extract" ? "识别中…" : "识别" }}
          </button>
          <button type="button" class="ghost" :disabled="!extractedText" @click="copyResult">复制结果</button>
        </div>
        <textarea
          v-model="extractedText"
          class="ws-ocr-textarea"
          spellcheck="false"
          placeholder="OCR 结果"
          aria-label="OCR 识别文本结果"
        />
        <p v-if="extractSummary" class="muted" role="status">{{ extractSummary }}</p>
      </article>

      <article class="panel" aria-label="候选文件">
        <div class="panel__head">
          <div>
            <h3>候选文件</h3>
            <p class="path" :title="candidateFolder || '当前发票目录'">{{ candidateFolder || "当前发票目录" }}</p>
          </div>
        </div>
        <div class="actions">
          <button type="button" class="ghost" :disabled="Boolean(busy)" :aria-busy="busy === 'pick-folder'" @click="pickFolder">
            {{ busy === "pick-folder" ? "选择中…" : "选择文件夹" }}
          </button>
          <button type="button" class="ghost" :disabled="Boolean(busy)" :aria-busy="busy === 'log-dir'" @click="openLogDir">
            打开日志目录
          </button>
        </div>
        <div class="ws-table-scroll">
          <table class="grid" aria-label="OCR 候选文件列表">
            <thead>
              <tr><th>文件名</th><th>类型</th><th>大小</th></tr>
            </thead>
            <tbody>
              <tr
                v-for="item in candidateFiles"
                :key="item.path"
                class="ws-row-selectable"
                :class="{ 'is-active': selectedFile === item.path }"
                @click="selectedFile = item.path"
              >
                <td :title="item.path">{{ item.name }}</td>
                <td class="nowrap">{{ item.suffix }}</td>
                <td class="num nowrap">{{ item.size }}</td>
              </tr>
              <tr v-if="!candidateFiles.length">
                <td colspan="3" class="muted">暂无候选文件</td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>
    </div>
  </div>
</template>
