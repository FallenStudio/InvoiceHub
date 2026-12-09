<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { ApiError } from "../api/client";
import { errorText } from "../format";
import {
  AUTHORITY_LABELS,
  SOURCE_STATUS_LABELS,
  TAX_KB_REGIONS,
  formatKbBytes,
  useTaxKbStore,
} from "../stores/taxKb";
import { toast } from "../toast";
import WsModal from "./WsModal.vue";

// Native Settings panel for Tax Knowledge Base (TAX-01):
// Follows SETTINGS_ARCHITECTURE_DESIGN de-noising rules: ZERO <code> tags,
// ZERO <dl class="settings-kv"> or <pre> outside collapsed <details>.
const emit = defineEmits<{ openReader: [] }>();

const store = useTaxKbStore();

const onlineEnabled = ref(true);
const budgetMib = ref(64);
const defaultRegionCode = ref("000000");
const dirty = ref(false);
const actionError = ref("");
const actionNotice = ref("");
const clearAllModalOpen = ref(false);
const seedInput = ref<HTMLInputElement | null>(null);

const BUDGET_PRESETS = [
  { label: "16 MiB", value: 16 },
  { label: "64 MiB（默认）", value: 64 },
  { label: "128 MiB", value: 128 },
  { label: "256 MiB", value: 256 },
] as const;

const usagePercent = computed(() => {
  const cache = store.status?.cache;
  if (!cache || !cache.budget_bytes) return 0;
  return Math.min(100, Math.round((cache.used_bytes / cache.budget_bytes) * 100));
});

function syncForm(): void {
  const settings = store.status?.settings;
  if (!settings || dirty.value) return;
  onlineEnabled.value = settings.online_enabled;
  budgetMib.value = settings.cache_budget_mib;
  defaultRegionCode.value = settings.default_region_code;
}

watch(() => store.status?.settings, () => syncForm(), { immediate: true, deep: true });

onMounted(() => {
  if (!store.status) void store.loadStatus(false);
});

async function saveSettings(): Promise<void> {
  if (store.settingsSaving || !store.status) return;
  const mb = Math.round(Number(budgetMib.value));
  if (!Number.isFinite(mb) || mb < 16 || mb > 256) {
    actionError.value = "缓存上限须在 16 MiB 至 256 MiB 之间。";
    return;
  }
  actionError.value = "";
  actionNotice.value = "";
  try {
    const res = await store.updateSettings({
      revision: store.status.settings.revision,
      cache_budget_mib: mb,
      online_enabled: onlineEnabled.value,
      default_region_code: defaultRegionCode.value,
    });
    dirty.value = false;
    syncForm();
    actionNotice.value = res.evicted
      ? `已保存税务知识库设置，并按上限清理 ${res.evicted} 篇未钉选缓存文档。`
      : "已保存税务知识库设置。";
    toast("已保存税务知识库设置");
  } catch (cause) {
    actionError.value = cause instanceof ApiError ? cause.message : errorText(cause);
    if (cause instanceof ApiError && cause.status === 409) {
      dirty.value = false;
      await store.loadStatus(false);
    }
  }
}

async function probeSources(): Promise<void> {
  actionError.value = "";
  actionNotice.value = "";
  const updated = await store.loadStatus(true);
  if (updated) {
    actionNotice.value = "已完成官方白名单源连通状态探测。";
  }
}

async function clearCache(keepPinned: boolean): Promise<void> {
  actionError.value = "";
  actionNotice.value = "";
  try {
    const res = await store.clearCache(keepPinned);
    clearAllModalOpen.value = false;
    actionNotice.value = keepPinned
      ? `已清理 ${res.removed} 篇未钉选缓存（已钉选常驻文档保留）。`
      : `已清空全部 ${res.removed} 篇本机政策缓存。`;
    toast(keepPinned ? "已清理未钉选缓存" : "已清空全部政策缓存");
  } catch (cause) {
    actionError.value = cause instanceof ApiError ? cause.message : errorText(cause);
  }
}

function triggerSeedPick(): void {
  seedInput.value?.click();
}

async function onSeedFileChange(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  actionError.value = "";
  actionNotice.value = "";
  try {
    const rawText = await file.text();
    const parsed = JSON.parse(rawText) as Record<string, unknown>;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      actionError.value = "种子文件必须是 JSON 对象。";
      return;
    }
    const res = await store.importSeed(parsed);
    actionNotice.value = `已导入 ${res.imported} 篇离线策展政策文档（整包 SHA-256 校验通过）。`;
    toast(`已导入 ${res.imported} 篇政策种子`);
  } catch (cause) {
    actionError.value = cause instanceof ApiError ? cause.message : errorText(cause) || "导入策展种子失败";
  }
}
</script>

<template>
  <section class="settings-panel" aria-label="税务知识库">
    <div class="settings-panel__head settings-panel__head--split">
      <div>
        <h3>税务知识库</h3>
        <p>配置公开税务政策与 12366 实务问答的联网优先级、本机有界 LRU 缓存上限与官方白名单源探测。</p>
      </div>
      <button type="button" class="primary" @click="emit('openReader')">打开知识库阅读器</button>
    </div>

    <p v-if="store.statusError" class="banner banner--error" role="alert">读取知识库状态失败：{{ store.statusError }}</p>
    <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>
    <p v-else-if="actionNotice" class="banner banner--ok" role="status">{{ actionNotice }}</p>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>运行模式与有界缓存配额</h4>
          <p>默认采用联网优先访问官方原文与按需本机缓存；关闭联网后仅检索本机已缓存与导入种子文档。</p>
        </div>
      </div>

      <div class="settings-form-grid">
        <div class="field">
          <span>访问模式</span>
          <div class="period-segment" role="group" aria-label="税务知识库访问模式">
            <button
              type="button"
              :aria-pressed="onlineEnabled"
              :disabled="store.settingsSaving"
              @click="onlineEnabled = true; dirty = true"
            >联网优先 + 本机缓存</button>
            <button
              type="button"
              :aria-pressed="!onlineEnabled"
              :disabled="store.settingsSaving"
              @click="onlineEnabled = false; dirty = true"
            >仅离线缓存</button>
          </div>
        </div>

        <label class="field">
          <span>默认政策适用地区</span>
          <select v-model="defaultRegionCode" :disabled="store.settingsSaving" @change="dirty = true">
            <option v-for="reg in TAX_KB_REGIONS" :key="reg.code" :value="reg.code">{{ reg.label }}</option>
          </select>
        </label>
      </div>

      <div class="settings-form-grid">
        <label class="field">
          <span>本机缓存上限（16–256 MiB）</span>
          <div class="settings-budget-row">
            <input
              v-model.number="budgetMib"
              type="number"
              min="16"
              max="256"
              :disabled="store.settingsSaving"
              @input="dirty = true"
            >
            <div class="period-segment" role="group" aria-label="缓存上限快捷档位">
              <button
                v-for="preset in BUDGET_PRESETS"
                :key="preset.value"
                type="button"
                :aria-pressed="budgetMib === preset.value"
                :disabled="store.settingsSaving"
                @click="budgetMib = preset.value; dirty = true"
              >{{ preset.label }}</button>
            </div>
          </div>
        </label>
      </div>

      <div class="actions">
        <button
          type="button"
          class="primary"
          :disabled="store.settingsSaving || !dirty || !store.status"
          :aria-busy="store.settingsSaving"
          @click="saveSettings"
        >{{ store.settingsSaving ? "保存中…" : "保存知识库设置" }}</button>
      </div>
    </article>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>本机缓存管理与离线种子导入</h4>
          <p>
            当前已用 {{ formatKbBytes(store.status?.cache?.used_bytes ?? 0) }} /
            {{ formatKbBytes(store.status?.cache?.budget_bytes ?? 64 * 1024 ** 2) }}
            （{{ usagePercent }}% · 共 {{ store.status?.cache?.document_count ?? 0 }} 篇，其中已钉选常驻
            {{ store.status?.cache?.pinned_count ?? 0 }} 篇，占用
            {{ formatKbBytes(store.status?.cache?.pinned_bytes ?? 0) }}）；全局解读笔记
            {{ store.status?.notes?.count ?? 0 }} 篇独立存放，清理缓存不会删除笔记。
          </p>
        </div>
      </div>

      <progress :value="usagePercent" max="100" aria-label="本机税务知识库缓存占用比例" />

      <div class="actions">
        <button
          type="button"
          :disabled="store.clearBusy"
          @click="clearCache(true)"
        >{{ store.clearBusy ? "清理中…" : "清理未钉选缓存" }}</button>
        <button
          type="button"
          class="ghost danger"
          :disabled="store.clearBusy"
          @click="clearAllModalOpen = true"
        >清空全部缓存…</button>
        <button
          type="button"
          :disabled="store.seedBusy"
          :aria-busy="store.seedBusy"
          @click="triggerSeedPick"
        >{{ store.seedBusy ? "导入中…" : "导入离线策展种子包 (.json)" }}</button>
        <input
          ref="seedInput"
          type="file"
          accept="application/json,.json"
          class="sr-only"
          aria-label="选择税务知识库种子 JSON 文件"
          @change="onSeedFileChange"
        >
      </div>
    </article>

    <article class="settings-card">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>官方白名单来源状态</h4>
          <p>仅通过 HTTPS 白名单访问国家税务总局、财政部及省市税务局官方网站；搜索前自动拦截公司名、税号等业务隐私。</p>
        </div>
        <button
          type="button"
          :disabled="store.statusLoading"
          :aria-busy="store.statusLoading"
          @click="probeSources"
        >{{ store.statusLoading ? "探测中…" : "探测官方源状态" }}</button>
      </div>

      <p
        v-if="store.status && !store.status.online_search_configured"
        class="overview-notice overview-notice--warn"
        role="status"
      >
        当前官方站点在线全文搜索端点尚未配置，关键词检索将在本机已缓存与种子文档内执行；已获官方链接的按需打开与钉选不受影响。
      </p>
      <p
        v-else-if="store.status"
        class="overview-notice"
        role="status"
      >
        已接入免登录官方公开知识源（涵盖全国及 {{ store.status.znhd_province_count ?? 36 }} 省统一税费知识库与 12366 办税日历），无需登录电子税务局或启用浏览器桥接。
      </p>

      <div v-if="store.status?.sources?.length" class="tax-kb-sources-table-wrap">
        <table class="tax-kb-sources-table">
          <thead>
            <tr>
              <th>官方来源</th>
              <th>域名</th>
              <th>权威等级</th>
              <th>连通状态</th>
              <th>最近成功 / 诊断</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="src in store.status.sources" :key="src.source_id">
              <td>{{ src.name }}</td>
              <td>{{ src.host }}</td>
              <td>{{ AUTHORITY_LABELS[src.authority_level] ?? src.authority_level }}</td>
              <td>
                <span
                  class="tag"
                  :class="src.status === 'online' ? 'pill-ok' : src.status === 'offline' ? 'pill-danger' : ''"
                >{{ SOURCE_STATUS_LABELS[src.status] ?? src.status }}</span>
              </td>
              <td class="muted">{{ src.last_error || src.last_online_ok_at || "尚未探测" }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <details class="settings-details">
        <summary>技术详情</summary>
        <dl class="settings-kv">
          <dt>提供方引擎</dt>
          <dd>{{ store.status?.provider || "--" }}</dd>
          <dt>设置修订号</dt>
          <dd>r{{ store.status?.settings?.revision ?? 1 }}</dd>
          <dt>缓存库相对路径</dt>
          <dd>{{ store.status?.cache?.path_hint || "runtime/local_state/tax_kb/cache.sqlite" }}</dd>
          <dt>全局笔记目录</dt>
          <dd>{{ store.status?.notes?.path_hint || "runtime/local_state/tax_kb/notes/" }}</dd>
        </dl>
      </details>
    </article>

    <WsModal
      :open="clearAllModalOpen"
      title="清空全部税务知识库缓存"
      subtitle="此操作将删除包括「已钉选常驻」在内的全部本机缓存政策全文与搜索缓存；清零后可重新导入种子包或联网打开原文。"
      :closable="!store.clearBusy"
      @close="clearAllModalOpen = false"
    >
      <div class="actions">
        <button
          type="button"
          class="danger-fill"
          :disabled="store.clearBusy"
          :aria-busy="store.clearBusy"
          @click="clearCache(false)"
        >{{ store.clearBusy ? "清空中…" : "确认清空全部" }}</button>
        <button type="button" class="ghost" :disabled="store.clearBusy" @click="clearAllModalOpen = false">取消</button>
      </div>
    </WsModal>
  </section>
</template>
