<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { request } from "../api/client";
import type { RenameInvoiceFilesPayload, SettingsPayload, WatchDirValidationPayload } from "../api/types";
import { errorText } from "../format";
import { macBridge } from "../settingsHelpers";
import { toast } from "../toast";
import { vTooltip } from "../tooltip";
import WsInfoTip from "./WsInfoTip.vue";

const props = defineProps<{
  settings: SettingsPayload | null;
  error?: string;
}>();
const emit = defineEmits<{ reload: []; stateChanged: [] }>();

const RENAME_REASON_LABELS: Record<string, string> = {
  invalid_invoice_date: "开票日期缺失或无效",
  invalid_seller: "销售方缺失或无效",
  invalid_buyer: "购买方缺失或无效",
  invalid_amount: "金额缺失或无效",
  duplicate_target_name: "目标文件名重复",
  target_already_exists: "目标文件已存在",
  invoice_not_in_summary: "文件未进入当前汇总",
};

const savedWatchDir = computed(() => String(props.settings?.watch_dir || props.settings?.active_target_paths?.watch_dir || "").trim());
const draftWatchDir = ref(savedWatchDir.value);
const dirty = computed(() => draftWatchDir.value.trim() !== savedWatchDir.value);
const validation = ref<WatchDirValidationPayload | null>(props.settings?.path_validation ?? null);
const busy = ref<"" | "pick" | "validate" | "save" | "rename" | string>("");
const actionError = ref("");
const actionNotice = ref("");
const actionTone = ref<"ok" | "warn" | "error">("ok");

// Background SSE refreshes must never clobber an unsaved watch_dir draft (WEB_UI.md).
watch(
  () => [savedWatchDir.value, props.settings?.path_validation] as const,
  ([nextSaved, nextValidation], prev) => {
    const prevSaved = prev?.[0] ?? "";
    const wasDirty = draftWatchDir.value.trim() !== prevSaved;
    if (!wasDirty) {
      draftWatchDir.value = nextSaved;
      validation.value = nextValidation ?? null;
    }
  },
  { immediate: true },
);

const recentSavedDirs = computed(() => {
  const list = Array.isArray(props.settings?.recent_watch_dirs) ? props.settings!.recent_watch_dirs! : [];
  const seen = new Set<string>();
  return list
    .map((item) => String(item || "").trim())
    .filter((item) => {
      if (!item || item === savedWatchDir.value) return false;
      const key = item.toLowerCase();
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
});

const summary = computed(() => props.settings?.active_summary ?? {});
const cost = computed(() => props.settings?.active_cost_analysis ?? {});
const activePaths = computed(() => props.settings?.active_target_paths ?? {});

function setFeedback(tone: "ok" | "warn" | "error", message: string): void {
  actionTone.value = tone;
  if (tone === "error") {
    actionError.value = message;
    actionNotice.value = "";
  } else {
    actionNotice.value = message;
    actionError.value = "";
  }
}

async function pickWatchDir(): Promise<void> {
  if (busy.value) return;
  busy.value = "pick";
  actionError.value = "";
  try {
    const bridge = macBridge();
    // Native folder dialogs wait on user input; use a 125s timeout instead of the 15s API default.
    const payload = bridge?.pickWatchDir
      ? await bridge.pickWatchDir()
      : await request<{ selected?: boolean; watch_dir?: string; validation?: WatchDirValidationPayload }>(
          "/api/v1/settings/pick-watch-dir",
          { method: "POST", body: {}, timeoutMs: 125_000 },
        );
    if (payload?.selected) {
      draftWatchDir.value = String(payload.watch_dir || "");
      validation.value = (payload.validation as WatchDirValidationPayload | undefined) ?? null;
      setFeedback("ok", "目录已选择，请点击「保存目录」生效。");
      toast("目录已选择，请点击保存目录生效");
    } else {
      setFeedback("warn", "已取消选择，当前目录未变更。");
    }
  } catch (cause) {
    setFeedback("error", errorText(cause) || "选择目录失败");
  } finally {
    busy.value = "";
  }
}

async function validateWatchDir(): Promise<void> {
  if (busy.value) return;
  busy.value = "validate";
  actionError.value = "";
  try {
    const payload = await request<WatchDirValidationPayload>("/api/v1/settings/validate-watch-dir", {
      method: "POST",
      body: { watch_dir: draftWatchDir.value },
      acceptPartial: true,
    });
    validation.value = payload;
    const msg = payload.summary || payload.message || "目录检查完成。";
    setFeedback(payload.can_monitor !== false && payload.ok !== false ? "ok" : "warn", msg);
  } catch (cause) {
    setFeedback("error", errorText(cause) || "目录检查失败");
  } finally {
    busy.value = "";
  }
}

async function saveWatchDir(): Promise<void> {
  if (busy.value || !dirty.value || !draftWatchDir.value.trim()) return;
  busy.value = "save";
  actionError.value = "";
  try {
    const target = draftWatchDir.value.trim();
    const payload = await request<SettingsPayload>("/api/v1/settings", {
      method: "PUT",
      body: { watch_dir: target },
      acceptPartial: true,
    });
    if (payload.ok === false) {
      validation.value = payload.path_validation ?? validation.value;
      setFeedback("warn", payload.message || "目录不可用，未保存。");
      return;
    }
    draftWatchDir.value = String(payload.watch_dir || target);
    validation.value = payload.path_validation ?? null;
    setFeedback("ok", "发票目录已保存。");
    toast("发票目录已保存");
    emit("reload");
    emit("stateChanged");
  } catch (cause) {
    setFeedback("error", errorText(cause) || "保存目录失败");
  } finally {
    busy.value = "";
  }
}

function chooseHistoryDir(path: string): void {
  draftWatchDir.value = path;
  actionError.value = "";
}

async function removeRecentDir(path: string): Promise<void> {
  if (busy.value || !path) return;
  busy.value = `remove:${path}`;
  actionError.value = "";
  try {
    await request<SettingsPayload>("/api/v1/settings/recent-watch-dirs/remove", {
      method: "POST",
      body: { watch_dir: path },
    });
    toast("已从过去保存中移除该目录");
    emit("reload");
  } catch (cause) {
    setFeedback("error", errorText(cause) || "删除目录失败");
  } finally {
    busy.value = "";
  }
}

async function renameInvoiceFiles(): Promise<void> {
  if (busy.value) return;
  busy.value = "rename";
  actionError.value = "";
  try {
    const payload = await request<RenameInvoiceFilesPayload>("/api/v1/settings/rename-invoice-files", {
      method: "POST",
      body: {},
      timeoutMs: 120_000,
      acceptPartial: true,
    });
    const reasons = Object.entries(payload.skipped_by_reason ?? {})
      .filter(([, count]) => Number(count) > 0)
      .map(([reason, count]) => `${RENAME_REASON_LABELS[reason] || reason} ${count}`)
      .join("；");
    const message = [String(payload.message || "").trim() || "重命名已完成。", reasons ? `跳过原因：${reasons}` : ""]
      .filter(Boolean)
      .join(" ");
    const renamed = Number(payload.renamed || 0);
    const skipped = Number(payload.skipped || 0);
    if (payload.ok === false) {
      setFeedback("error", message);
      return;
    }
    setFeedback(renamed > 0 && skipped === 0 ? "ok" : "warn", message);
    toast(renamed > 0 ? `已重命名 ${renamed} 个发票文件` : "没有可修改的发票文件");
    emit("reload");
    emit("stateChanged");
  } catch (cause) {
    setFeedback("error", errorText(cause) || "发票文件重命名失败");
  } finally {
    busy.value = "";
  }
}
</script>

<template>
  <section class="settings-panel" aria-label="发票目录">
    <div class="settings-panel__head">
      <h3>发票目录 <WsInfoTip text="配置当前自动监控与汇总的发票文件夹，并按需规范化发票文件名。" label="发票目录设置说明" /></h3>
    </div>

    <p v-if="error" class="banner banner--error" role="alert">读取目录信息失败：{{ error }}</p>
    <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>
    <p v-else-if="actionNotice" class="banner" :class="actionTone === 'ok' ? 'banner--ok' : 'banner--note'" role="status">{{ actionNotice }}</p>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>当前活动发票目录 <WsInfoTip text="选择新目录后先作为待保存草稿，点击「保存目录」后才正式切换监控目标。" label="活动目录切换说明" /></h4>
        </div>
      </div>

      <div class="settings-field-row">
        <label class="field settings-field-row__grow">
          <span>发票目录路径</span>
          <input v-model="draftWatchDir" type="text" autocomplete="off" placeholder="选择要汇总的发票文件夹" :title="draftWatchDir">
        </label>
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'pick'" @click="pickWatchDir">
          {{ busy === "pick" ? "选择中…" : "选择文件夹" }}
        </button>
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'validate'" @click="validateWatchDir">
          {{ busy === "validate" ? "检查中…" : "检查目录" }}
        </button>
        <button type="button" class="primary" :disabled="Boolean(busy) || !dirty || !draftWatchDir.trim()" :aria-busy="busy === 'save'" @click="saveWatchDir">
          {{ busy === "save" ? "保存中…" : "保存目录" }}
        </button>
      </div>

      <p v-if="dirty && draftWatchDir.trim()" class="overview-notice overview-notice--warn" role="status">
        <span>待保存目录：<strong>{{ draftWatchDir.trim() }}</strong>（尚未生效，点击「保存目录」应用）</span>
      </p>

      <p v-if="validation" class="banner" :class="validation.can_monitor !== false && validation.ok !== false ? 'banner--ok' : 'banner--note'" role="status">
        {{ validation.summary || validation.message || "目录检查完成。" }}
      </p>

      <div v-if="savedWatchDir || recentSavedDirs.length" class="settings-history">
        <div class="settings-history__group">
          <span class="settings-history__label">当前使用</span>
          <div class="settings-chip-list">
            <button v-if="savedWatchDir" type="button" class="settings-chip settings-chip--active" :title="savedWatchDir" @click="chooseHistoryDir(savedWatchDir)">
              <span>{{ savedWatchDir }}</span>
            </button>
            <span v-else class="muted">尚未保存当前目录</span>
          </div>
        </div>
        <div v-if="recentSavedDirs.length" class="settings-history__group">
          <span class="settings-history__label">最近使用</span>
          <div class="settings-chip-list">
            <span v-for="item in recentSavedDirs" :key="item" class="settings-chip-shell">
              <button type="button" class="settings-chip" :title="item" @click="chooseHistoryDir(item)">
                <span>{{ item }}</span>
              </button>
              <button
                type="button"
                class="settings-chip__remove"
                :disabled="Boolean(busy)"
                :aria-busy="busy === `remove:${item}`"
                :aria-label="`删除过去保存路径：${item}`"
                v-tooltip="'从历史中移除'"
                @click="removeRecentDir(item)"
              >×</button>
            </span>
          </div>
        </div>
      </div>
    </article>

    <article class="settings-card">
      <div class="settings-rename-box" aria-label="发票文件一键重命名">
        <div>
          <span class="tag">文件整理</span>
          <strong>一键规范化发票文件名 <WsInfoTip text="按「开票日期_销售方&购买方_金额元」批量重命名当前目录内的发票文件；信息不全或重名文件会自动跳过并提示原因。" label="文件重命名规则说明" /></strong>
        </div>
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'rename'" @click="renameInvoiceFiles">
          {{ busy === "rename" ? "修改中…" : "一键修改" }}
        </button>
      </div>
    </article>

    <!-- Generated projection file paths stay collapsed by default so primary settings remain uncluttered. -->
    <details class="settings-card settings-details">
      <summary>查看汇总产物与文件位置</summary>
      <div class="settings-details__body">
        <dl class="settings-kv settings-kv--inner">
          <div class="settings-kv__row">
            <dt>汇总工作区</dt>
            <dd><span class="settings-path" :title="activePaths.workspace_dir">{{ activePaths.workspace_dir || "尚未生成" }}</span></dd>
          </div>
          <div class="settings-kv__row">
            <dt>普通汇总表格</dt>
            <dd>
              <span class="tag" :class="summary.source_exists ? 'pill-ok' : 'pill-warn'">CSV {{ summary.source_exists ? "已生成" : "未生成" }}</span>
              <span class="tag" :class="summary.summary_xlsx_exists ? 'pill-ok' : 'pill-warn'">Excel {{ summary.summary_xlsx_exists ? "已生成" : "未生成" }}</span>
            </dd>
          </div>
          <div class="settings-kv__row">
            <dt>成本分析产物</dt>
            <dd>
              <span class="tag" :class="cost.output_detail_csv_exists ? 'pill-ok' : 'pill-warn'">成本明细 {{ cost.output_detail_csv_exists ? "已生成" : "未生成" }}</span>
              <span class="tag" :class="cost.output_summary_xlsx_exists ? 'pill-ok' : 'pill-warn'">成本汇总 {{ cost.output_summary_xlsx_exists ? "已生成" : "未生成" }}</span>
              <span class="tag" :class="cost.reference_status_exists ? 'pill-ok' : 'pill-warn'">开票状态 {{ cost.reference_status_exists ? "已生成" : "未生成" }}</span>
            </dd>
          </div>
          <div v-if="summary.summary_xlsx_path" class="settings-kv__row">
            <dt>普通汇总位置</dt>
            <dd><span class="settings-path" :title="summary.summary_xlsx_path">{{ summary.summary_xlsx_path }}</span></dd>
          </div>
          <div v-if="cost.output_summary_xlsx_path" class="settings-kv__row">
            <dt>成本汇总位置</dt>
            <dd><span class="settings-path" :title="cost.output_summary_xlsx_path">{{ cost.output_summary_xlsx_path }}</span></dd>
          </div>
        </dl>
      </div>
    </details>
  </section>
</template>
