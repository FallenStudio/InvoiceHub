<script setup lang="ts">
import { computed, ref } from "vue";
import { request } from "../api/client";
import type {
  BridgeStatusPayload,
  DiagnosticConfigHealthPayload,
  DiagnosticSummaryPayload,
  SettingsPayload,
  SupportPackagePayload,
} from "../api/types";
import { errorText } from "../format";
import { copyTextToClipboard } from "../settingsHelpers";
import { toast } from "../toast";

const props = defineProps<{
  settings: SettingsPayload | null;
  bridge: BridgeStatusPayload | null;
  summary: DiagnosticSummaryPayload | null;
  error?: string;
}>();
const emit = defineEmits<{ reloadSummary: [] }>();

const diagnostics = computed(() => props.settings?.diagnostics ?? {});
const activePaths = computed(() => props.settings?.active_target_paths ?? {});
const currentBridge = computed(() => props.bridge ?? props.settings?.bridge ?? null);

const healthReport = ref<DiagnosticConfigHealthPayload | null>(null);
const exportedPath = ref("");
const busy = ref<"" | "backend" | "copy" | "health" | "export">("");
const statusMessage = ref("包含系统信息和诊断日志。部分路径和已识别的敏感字段会被遮盖；仍可能保留少量事件或命令片段。分享前请检查内容。");
const statusTone = ref<"note" | "ok" | "warn" | "error">("note");

function severityClass(value?: string): string {
  const normalized = String(value || "info").toLowerCase();
  if (normalized === "danger") return "tag--danger";
  if (normalized === "warning") return "pill-warn";
  if (normalized === "ok") return "pill-ok";
  return "";
}

function severityLabel(value?: string): string {
  const normalized = String(value || "info").toLowerCase();
  if (normalized === "danger") return "错误";
  if (normalized === "warning") return "警告";
  if (normalized === "ok") return "正常";
  return "提示";
}

async function openBackendInBrowser(): Promise<void> {
  if (busy.value) return;
  busy.value = "backend";
  try {
    // Open /backend in the OS default browser via fixed allowlisted endpoint so workspace never nests classic shells.
    await request("/api/v1/settings/open-local-page", { method: "POST", body: { page: "backend" } });
    statusTone.value = "ok";
    statusMessage.value = "高级诊断页面已交由系统默认浏览器打开。";
    toast("高级诊断已交由系统默认浏览器打开");
  } catch (cause) {
    statusTone.value = "error";
    statusMessage.value = errorText(cause) || "无法打开系统默认浏览器。";
  } finally {
    busy.value = "";
  }
}

async function copySummary(): Promise<void> {
  if (busy.value) return;
  busy.value = "copy";
  try {
    const payload = props.summary ?? (await request<DiagnosticSummaryPayload>("/api/v1/diagnostics/summary"));
    await copyTextToClipboard(payload.text || JSON.stringify(payload, null, 2));
    statusTone.value = "ok";
    statusMessage.value = "诊断摘要已复制。";
    toast("诊断摘要已复制");
  } catch (cause) {
    statusTone.value = "error";
    statusMessage.value = errorText(cause) || "复制诊断摘要失败。";
  } finally {
    busy.value = "";
  }
}

async function runConfigHealth(): Promise<void> {
  if (busy.value) return;
  busy.value = "health";
  try {
    const payload = await request<DiagnosticConfigHealthPayload>("/api/v1/diagnostics/config-health");
    healthReport.value = payload;
    const counts = payload.counts ?? {};
    const overall = payload.overall || "ok";
    statusTone.value = overall === "danger" ? "error" : overall === "warning" ? "warn" : "ok";
    statusMessage.value = `配置健康检查完成：${overall}，警告 ${counts.warning || 0}，错误 ${counts.danger || 0}。`;
    toast("配置健康检查完成");
  } catch (cause) {
    statusTone.value = "error";
    statusMessage.value = errorText(cause) || "配置健康检查失败。";
  } finally {
    busy.value = "";
  }
}

async function exportSupportPackage(): Promise<void> {
  if (busy.value) return;
  busy.value = "export";
  try {
    const payload = await request<SupportPackagePayload>("/api/v1/diagnostics/support-package", {
      method: "POST",
      body: {},
    });
    exportedPath.value = payload.package_path || payload.package?.path || "";
    const safePackage =
      payload.manifest?.contains_source_invoices === false && payload.manifest?.contains_projection_files === false;
    statusTone.value = "ok";
    statusMessage.value = safePackage
      ? "支持包已导出（已排除源发票并遮盖路径与已识别敏感字段，分享前请自行检查内容）。"
      : "支持包已导出，请复核 manifest 安全标记。";
    toast("支持包已导出");
    emit("reloadSummary");
  } catch (cause) {
    statusTone.value = "error";
    statusMessage.value = errorText(cause) || "导出支持包失败。";
  } finally {
    busy.value = "";
  }
}
</script>

<template>
  <section class="settings-panel" aria-label="诊断与支持">
    <div class="settings-panel__head">
      <h3>诊断与支持</h3>
      <p>排查配置异常或导出脱敏支持包；导出内容不包含任何源发票文件与业务明细。</p>
    </div>

    <p v-if="error" class="banner banner--error" role="alert">读取诊断信息失败：{{ error }}</p>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>排障工具与支持包</h4>
          <p>遇到运行异常时，可先做一次配置体检，或导出脱敏支持包用于问题定位。</p>
        </div>
      </div>

      <div class="actions">
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'health'" @click="runConfigHealth">
          {{ busy === "health" ? "检查中…" : "配置健康检查" }}
        </button>
        <button type="button" class="primary" :disabled="Boolean(busy)" :aria-busy="busy === 'export'" @click="exportSupportPackage">
          {{ busy === "export" ? "导出中…" : "导出支持包" }}
        </button>
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'copy'" @click="copySummary">
          {{ busy === "copy" ? "复制中…" : "复制诊断摘要" }}
        </button>
        <button type="button" class="ghost" :disabled="Boolean(busy)" :aria-busy="busy === 'backend'" @click="openBackendInBrowser">
          {{ busy === "backend" ? "打开中…" : "打开高级诊断" }}
        </button>
      </div>

      <ul v-if="healthReport" class="settings-health-list" aria-label="配置健康检查结果">
        <li v-for="(item, index) in healthReport.checks ?? []" :key="item.key || index" class="settings-health-item">
          <span class="tag" :class="severityClass(item.severity)">{{ severityLabel(item.severity) }}</span>
          <strong>{{ item.label || item.key || "检查项" }}</strong>
          <span class="muted">{{ item.summary || "--" }}</span>
        </li>
        <li v-if="!(healthReport.checks?.length)" class="muted">暂无检查结果。</li>
      </ul>

      <p v-if="exportedPath" class="banner banner--ok" role="status">
        支持包已保存至：<span class="settings-path">{{ exportedPath }}</span>
      </p>

      <p
        class="banner"
        :class="statusTone === 'error' ? 'banner--error' : statusTone === 'ok' ? 'banner--ok' : 'banner--note'"
        role="status"
      >{{ statusMessage }}</p>
    </article>

    <!-- Internal file paths and raw diagnostic dump remain collapsed for support use only. -->
    <details class="settings-card settings-details">
      <summary>查看技术路径与原始诊断详情</summary>
      <div class="settings-details__body">
        <dl class="settings-kv settings-kv--inner">
          <div class="settings-kv__row">
            <dt>本地服务地址</dt>
            <dd>{{ settings ? `http://${settings.host || "127.0.0.1"}:${settings.port || 8766}/` : "--" }}</dd>
          </div>
          <div class="settings-kv__row"><dt>当前档案</dt><dd>{{ settings?.active_target_id ? "已加载" : "未加载" }}</dd></div>
          <div class="settings-kv__row"><dt>配置文件</dt><dd><span class="settings-path">{{ settings?.config_path || "--" }}</span></dd></div>
          <div class="settings-kv__row"><dt>运行目录</dt><dd><span class="settings-path">{{ diagnostics.runtime_dir || "--" }}</span></dd></div>
          <div class="settings-kv__row"><dt>本地数据库</dt><dd><span class="settings-path">{{ diagnostics.db_path || "--" }}</span></dd></div>
          <div class="settings-kv__row"><dt>服务状态文件</dt><dd><span class="settings-path">{{ diagnostics.server_state_path || "--" }}</span></dd></div>
          <div class="settings-kv__row"><dt>监控状态目录</dt><dd><span class="settings-path">{{ activePaths.state_dir || currentBridge?.state_dir || "--" }}</span></dd></div>
          <div class="settings-kv__row"><dt>应用数据目录</dt><dd><span class="settings-path">{{ diagnostics.localappdata_dir || activePaths.localappdata_dir || "--" }}</span></dd></div>
          <div class="settings-kv__row"><dt>已处理清单</dt><dd><span class="settings-path">{{ currentBridge?.processed_path || "--" }}</span></dd></div>
          <div class="settings-kv__row"><dt>手改保护文件</dt><dd><span class="settings-path">{{ currentBridge?.manual_overrides_path || "--" }}</span></dd></div>
        </dl>
        <pre class="settings-diag-pre" aria-label="诊断摘要">{{ summary?.text || "诊断摘要暂不可用。" }}</pre>
      </div>
    </details>
  </section>
</template>
