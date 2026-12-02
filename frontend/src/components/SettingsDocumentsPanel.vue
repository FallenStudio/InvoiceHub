<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { request } from "../api/client";
import type { DocumentDirValidationPayload, DocumentsStatePayload, SettingsPayload } from "../api/types";
import { errorText } from "../format";
import { macBridge } from "../settingsHelpers";
import { toast } from "../toast";

const props = defineProps<{
  settings: SettingsPayload | null;
  documents: DocumentsStatePayload | null;
  error?: string;
}>();
const emit = defineEmits<{ reload: [] }>();

const INBOUND_FIELDS = ["采购员", "负责人", "仓管员", "制表人"] as const;
const OUTBOUND_FIELDS = [
  { key: "收货单位", type: "text" },
  { key: "地址", type: "text" },
  { key: "电话", type: "tel" },
  { key: "联系人", type: "text" },
  { key: "编辑人", type: "text" },
  { key: "收货人", type: "text" },
  { key: "项目负责人", type: "text" },
] as const;

const savedOutboundDir = computed(() => String(props.documents?.outbound_invoice_dir || props.settings?.outbound_invoice_dir || "").trim());
const draftOutboundDir = ref(savedOutboundDir.value);
const outboundDirty = computed(() => draftOutboundDir.value.trim() !== savedOutboundDir.value);
const outboundValidation = ref<DocumentDirValidationPayload | null>(props.documents?.outbound_dir_validation ?? null);

const inboundForm = reactive<Record<string, string>>({ 采购员: "", 负责人: "", 仓管员: "", 制表人: "" });
const outboundForm = reactive<Record<string, string>>({ 收货单位: "", 地址: "", 电话: "", 联系人: "", 编辑人: "", 收货人: "", 项目负责人: "" });
const inboundDirty = ref(false);
const outboundFormDirty = ref(false);

const busy = ref<"" | "pick" | "saveDir" | "saveInbound" | "saveOutbound" | string>("");
const actionError = ref("");
const actionNotice = ref("");

function syncDefaults(defaults?: { inbound?: Record<string, string>; outbound?: Record<string, string> }): void {
  if (!inboundDirty.value) {
    for (const key of INBOUND_FIELDS) inboundForm[key] = String(defaults?.inbound?.[key] ?? "");
  }
  if (!outboundFormDirty.value) {
    for (const field of OUTBOUND_FIELDS) outboundForm[field.key] = String(defaults?.outbound?.[field.key] ?? "");
  }
}

// Protect unsaved outbound directory and document default drafts across SSE refreshes.
watch(
  () => [savedOutboundDir.value, props.documents?.outbound_dir_validation, props.documents?.defaults] as const,
  ([nextDir, nextValidation, nextDefaults], prev) => {
    const prevDir = prev?.[0] ?? "";
    const wasDirty = draftOutboundDir.value.trim() !== prevDir;
    if (!wasDirty) {
      draftOutboundDir.value = nextDir;
      outboundValidation.value = nextValidation ?? null;
    }
    syncDefaults(nextDefaults);
  },
  { immediate: true },
);

const recentOutboundDirs = computed(() => {
  const list = Array.isArray(props.documents?.recent_outbound_invoice_dirs) ? props.documents!.recent_outbound_invoice_dirs! : [];
  const seen = new Set<string>();
  return list
    .map((item) => String(item || "").trim())
    .filter((item) => {
      if (!item || item === savedOutboundDir.value) return false;
      const key = item.toLowerCase();
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
});

function filledCount(values?: Record<string, string>): string {
  const count = Object.values(values ?? {}).filter((value) => String(value || "").trim()).length;
  return count ? `${count} 项已填写` : "未填写";
}

async function pickOutboundDir(): Promise<void> {
  if (busy.value) return;
  busy.value = "pick";
  actionError.value = "";
  actionNotice.value = "";
  try {
    const bridge = macBridge();
    const payload = bridge?.pickOutboundDir
      ? await bridge.pickOutboundDir()
      : await request<{ selected?: boolean; outbound_invoice_dir?: string; validation?: DocumentDirValidationPayload }>(
          "/api/v1/documents/pick-outbound-dir",
          { method: "POST", body: {}, timeoutMs: 125_000 },
        );
    if (payload?.selected) {
      draftOutboundDir.value = String(payload.outbound_invoice_dir || "");
      outboundValidation.value = (payload.validation as DocumentDirValidationPayload | undefined) ?? null;
      actionNotice.value = "出库发票目录已选择，请点击「保存目录」生效。";
      toast("出库发票目录已选择，请点击保存目录生效");
    } else {
      actionNotice.value = "已取消选择，出库发票目录未变更。";
    }
  } catch (cause) {
    actionError.value = errorText(cause) || "选择出库发票目录失败";
  } finally {
    busy.value = "";
  }
}

async function saveOutboundDir(): Promise<void> {
  const value = draftOutboundDir.value.trim();
  if (busy.value || !outboundDirty.value || !value) return;
  busy.value = "saveDir";
  actionError.value = "";
  actionNotice.value = "";
  try {
    const payload = await request<DocumentsStatePayload>("/api/v1/documents/outbound-dir", {
      method: "PUT",
      body: { outbound_invoice_dir: value },
      acceptPartial: true,
    });
    if (payload.ok === false) {
      actionError.value = payload.message || "保存出库发票目录失败。";
      return;
    }
    draftOutboundDir.value = String(payload.outbound_invoice_dir || value);
    outboundValidation.value = payload.outbound_dir_validation ?? null;
    actionNotice.value = "出库发票目录已保存。";
    toast("出库发票目录已保存");
    emit("reload");
  } catch (cause) {
    actionError.value = errorText(cause) || "保存出库发票目录失败";
  } finally {
    busy.value = "";
  }
}

async function removeRecentOutboundDir(path: string): Promise<void> {
  if (busy.value || !path) return;
  busy.value = `remove:${path}`;
  actionError.value = "";
  try {
    await request<DocumentsStatePayload>("/api/v1/documents/recent-outbound-dirs/remove", {
      method: "POST",
      body: { outbound_invoice_dir: path },
    });
    toast("已从过去保存中删除该出库目录");
    emit("reload");
  } catch (cause) {
    actionError.value = errorText(cause) || "删除出库目录失败";
  } finally {
    busy.value = "";
  }
}

async function saveDefaults(kind: "inbound" | "outbound"): Promise<void> {
  if (busy.value) return;
  busy.value = kind === "inbound" ? "saveInbound" : "saveOutbound";
  actionError.value = "";
  actionNotice.value = "";
  try {
    const payload = await request<{ ok?: boolean; defaults?: { inbound?: Record<string, string>; outbound?: Record<string, string> } }>(
      "/api/v1/documents/defaults",
      {
        method: "PUT",
        body: {
          inbound: { ...inboundForm },
          outbound: { ...outboundForm },
        },
      },
    );
    inboundDirty.value = false;
    outboundFormDirty.value = false;
    if (payload.defaults) syncDefaults(payload.defaults);
    actionNotice.value = "单据默认信息已保存。";
    toast("单据默认信息已保存");
    emit("reload");
  } catch (cause) {
    actionError.value = errorText(cause) || "保存单据默认信息失败";
  } finally {
    busy.value = "";
  }
}
</script>

<template>
  <section class="settings-panel" aria-label="单据设置">
    <div class="settings-panel__head">
      <h3>单据设置</h3>
      <p>设置出库发票来源目录，以及导出入库单、出库单时自动预填的默认人员与收货信息。</p>
    </div>

    <p v-if="error" class="banner banner--error" role="alert">读取单据状态失败：{{ error }}</p>
    <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>
    <p v-else-if="actionNotice" class="banner banner--ok" role="status">{{ actionNotice }}</p>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>出库发票目录</h4>
          <p>用于出库单发票读取。入库单默认随当前监控目录导出至「入库单」文件夹，出库单导出至此目录的「出库单」文件夹。</p>
        </div>
      </div>
      <div class="settings-field-row">
        <label class="field settings-field-row__grow">
          <span>开具发票目录路径</span>
          <input v-model="draftOutboundDir" type="text" autocomplete="off" placeholder="选择开具发票所在文件夹" :title="draftOutboundDir">
        </label>
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'pick'" @click="pickOutboundDir">
          {{ busy === "pick" ? "选择中…" : "选择文件夹" }}
        </button>
        <button type="button" class="primary" :disabled="Boolean(busy) || !outboundDirty || !draftOutboundDir.trim()" :aria-busy="busy === 'saveDir'" @click="saveOutboundDir">
          {{ busy === "saveDir" ? "保存中…" : "保存目录" }}
        </button>
      </div>
      <p v-if="outboundDirty && draftOutboundDir.trim()" class="overview-notice overview-notice--warn" role="status">
        <span>待保存目录：<strong>{{ draftOutboundDir.trim() }}</strong>（尚未生效，点击「保存目录」应用）</span>
      </p>
      <p class="banner" :class="outboundValidation?.can_use ? 'banner--ok' : 'banner--note'" role="status">
        {{ outboundValidation?.summary || outboundValidation?.message || "尚未保存开具发票目录。" }}
      </p>

      <div v-if="savedOutboundDir || recentOutboundDirs.length" class="settings-history">
        <div class="settings-history__group">
          <span class="settings-history__label">当前使用</span>
          <div class="settings-chip-list">
            <button v-if="savedOutboundDir" type="button" class="settings-chip settings-chip--active" :title="savedOutboundDir" @click="draftOutboundDir = savedOutboundDir">
              <span>{{ savedOutboundDir }}</span>
            </button>
            <span v-else class="muted">尚未保存当前目录</span>
          </div>
        </div>
        <div v-if="recentOutboundDirs.length" class="settings-history__group">
          <span class="settings-history__label">最近使用</span>
          <div class="settings-chip-list">
            <span v-for="item in recentOutboundDirs" :key="item" class="settings-chip-shell">
              <button type="button" class="settings-chip" :title="item" @click="draftOutboundDir = item">
                <span>{{ item }}</span>
              </button>
              <button
                type="button"
                class="settings-chip__remove"
                :disabled="Boolean(busy)"
                :aria-busy="busy === `remove:${item}`"
                :aria-label="`删除过去保存出库路径：${item}`"
                title="从历史中移除"
                @click="removeRecentOutboundDir(item)"
              >×</button>
            </span>
          </div>
        </div>
      </div>
    </article>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>单据默认信息</h4>
          <p>保存后继续写入单据本地默认值，不改变发票汇总和成本产物。</p>
        </div>
      </div>
      <div class="settings-defaults-grid">
        <section class="settings-defaults-block" aria-label="入库单默认信息">
          <h5>入库单默认信息</h5>
          <div class="settings-defaults-fields">
            <label v-for="field in INBOUND_FIELDS" :key="field" class="field">
              <span>{{ field }}</span>
              <input v-model="inboundForm[field]" type="text" autocomplete="off" @input="inboundDirty = true">
            </label>
          </div>
          <div class="actions">
            <button type="button" :disabled="Boolean(busy) || !inboundDirty" :aria-busy="busy === 'saveInbound'" @click="saveDefaults('inbound')">
              {{ busy === "saveInbound" ? "保存中…" : "保存入库默认信息" }}
            </button>
          </div>
        </section>

        <section class="settings-defaults-block" aria-label="出库单默认信息">
          <h5>出库单默认信息</h5>
          <div class="settings-defaults-fields">
            <label v-for="field in OUTBOUND_FIELDS" :key="field.key" class="field">
              <span>{{ field.key }}</span>
              <input v-model="outboundForm[field.key]" :type="field.type" autocomplete="off" @input="outboundFormDirty = true">
            </label>
          </div>
          <div class="actions">
            <button type="button" :disabled="Boolean(busy) || !outboundFormDirty" :aria-busy="busy === 'saveOutbound'" @click="saveDefaults('outbound')">
              {{ busy === "saveOutbound" ? "保存中…" : "保存出库默认信息" }}
            </button>
          </div>
        </section>
      </div>
    </article>
  </section>
</template>
