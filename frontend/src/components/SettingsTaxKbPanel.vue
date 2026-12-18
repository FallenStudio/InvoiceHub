<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { ApiError } from "../api/client";
import { errorText } from "../format";
import {
  AUTHORITY_LABELS,
  normalizeTaxKbProvinceCode,
  regionLabel,
  taxKbOfficialStation,
  taxKbQueryRegion,
  SOURCE_STATUS_LABELS,
  TAX_KB_QUERY_REGIONS,
  TAX_KB_SPECIALIZED_SOURCES,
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
const queryRegion = computed(() => taxKbQueryRegion(defaultRegionCode.value));
const previousDefault = computed(() => normalizeTaxKbProvinceCode(defaultRegionCode.value) !== queryRegion.value);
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

const officialSources = computed(() => {
  const s = store.status;
  const offline = s?.mode === "offline_only";
  const fgkOn = !offline && (s?.fgk_search_enabled ?? Boolean(s?.online_search_configured));
  const znhdOn = !offline && (s?.znhd_search_enabled ?? Boolean(s?.online_search_configured));
  const station = taxKbOfficialStation(queryRegion.value);
  const calOn = !offline && (s?.calendar_enabled ?? true);
  return [
    {
      id: "fgk",
      title: "总局政策法规库",
      url: "https://fgk.chinatax.gov.cn/",
      desc: "免登录在线检索 A 级政策法规并提取纯净原文",
      active: fgkOn,
      badge: offline ? "本地缓存" : fgkOn ? "已接入" : "未开启",
    },
    {
      id: "znhd",
      title: "统一税费知识库",
      url: station.url,
      linkLabel: `${station.label} ↗`,
      desc: queryRegion.value === "320000" ? "查询使用江苏数据节点。江苏网页入口受限，提供北京站供参考。"
        : `已开放总局和 ${TAX_KB_QUERY_REGIONS.length - 1} 个地方范围，可检索法规、问答、指南与资料。`,
      active: znhdOn,
      badge: offline ? "本地缓存" : znhdOn ? "已接入" : "未开启",
    },
    {
      id: "calendar",
      title: "12366 月度办税日历",
      url: "https://12366.chinatax.gov.cn/bsfw/calendar/main",
      desc: "起始页与知识库按月展示全国及省级征期",
      active: calOn,
      badge: offline ? "本地缓存" : calOn ? "已接入" : "未开启",
    },
    ...Object.entries(TAX_KB_SPECIALIZED_SOURCES).map(([id, source]) => ({
      id, title: source.label, url: source.url,
      desc: "免登录查询并按需读取官方正文",
      active: !offline,
      badge: offline ? "本地缓存" : "已接入",
    })),
  ];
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
  const region = queryRegion.value;
  const updated = await store.loadStatus(true, region);
  if (updated?.mode === "online_first" && region === queryRegion.value) {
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
        <p>免登录查询官方法规库、统一税费知识库与 12366 办税日历。阅读过的政策会自动缓存在本机。</p>
      </div>
      <button type="button" class="primary" @click="emit('openReader')">打开知识库阅读器</button>
    </div>

    <p v-if="store.statusError" class="banner banner--error" role="alert">读取知识库状态失败：{{ store.statusError }}</p>
    <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>
    <p v-else-if="actionNotice" class="banner banner--ok" role="status">{{ actionNotice }}</p>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>联网方式与默认设置</h4>
          <p>「联网查询」按需搜索官方公开来源。「本地缓存」查阅已保存的政策和问答。</p>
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
            >联网查询</button>
            <button
              type="button"
              :aria-pressed="!onlineEnabled"
              :disabled="store.settingsSaving"
              @click="onlineEnabled = false; dirty = true"
            >本地缓存</button>
          </div>
        </div>

        <label class="field">
          <span>默认政策与办税日历地区</span>
          <select :value="previousDefault ? '' : queryRegion" :disabled="store.settingsSaving"
            @change="defaultRegionCode = ($event.target as HTMLSelectElement).value; dirty = true; actionNotice = ''; store.loadStatus(false, defaultRegionCode)">
            <option v-if="previousDefault" disabled value="">政策用总局，日历沿用原地区</option>
            <option v-for="reg in TAX_KB_QUERY_REGIONS" :key="reg.code" :value="reg.code">{{ reg.label }}</option>
          </select>
          <span v-if="previousDefault" class="muted">原默认地区{{ regionLabel(defaultRegionCode) }}暂未开放检索。选择新地区并保存后，办税日历也会更新。</span>
        </label>
      </div>

      <div class="settings-form-grid">
        <label class="field">
          <span>本机缓存空间上限（16–256 MiB，超出时自动淘汰最久未读的非钉选文档）</span>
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
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>免登录官方来源状态</h4>
          <p>所有联网请求仅限国家税务总局、财政部与 12366 官方 HTTPS 白名单；搜索前自动拦截公司名、税号和金额。</p>
        </div>
        <button
          type="button"
          :disabled="store.statusLoading || !onlineEnabled || store.status?.mode !== 'online_first'"
          :aria-busy="store.statusLoading"
          @click="probeSources"
        >{{ store.statusLoading ? "探测中…" : "探测官方源状态" }}</button>
      </div>

      <div class="tax-kb-three-sources" aria-label="免登录官方来源">
        <div v-for="item in officialSources" :key="item.id" class="tax-kb-three-sources__item">
          <div class="tax-kb-three-sources__top">
            <strong>{{ item.title }}</strong>
            <span class="tag" :class="item.active ? 'pill-ok' : 'pill-warn'">{{ item.badge }}</span>
          </div>
          <p class="muted">{{ item.desc }}</p>
          <a class="tax-cal-card__ext" :href="item.url" target="_blank" rel="noopener noreferrer">{{ "linkLabel" in item ? item.linkLabel : "查看官网 ↗" }}</a>
        </div>
      </div>

      <p
        v-if="store.status && !store.status.online_search_configured"
        class="overview-notice overview-notice--warn"
        role="status"
      >
        综合联网检索暂不可用。可选择 12366 专项来源，或切到本地缓存查阅已存文档。
      </p>

      <p v-if="!onlineEnabled || store.status?.mode === 'offline_only'" class="muted">本地缓存模式不探测官网，表中仅显示历史记录。</p>
      <div v-if="store.status?.sources?.length && (!store.status.region_code || store.status.region_code === queryRegion)" class="tax-kb-sources-table-wrap">
        <table class="tax-kb-sources-table">
          <thead>
            <tr>
              <th>官方来源</th>
              <th>域名</th>
              <th>权威等级</th>
              <th>连通状态</th>
              <th>最近检查 / 诊断</th>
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
              <td class="muted">{{ src.last_checked_at || src.last_online_ok_at || "尚未探测" }}
                <span v-if="src.last_error"> · {{ src.last_error }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </article>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>本机缓存与离线政策包</h4>
          <p>
            已存 {{ store.status?.cache?.document_count ?? 0 }} 篇政策（已用
            {{ formatKbBytes(store.status?.cache?.used_bytes ?? 0) }} /
            {{ formatKbBytes(store.status?.cache?.budget_bytes ?? 64 * 1024 ** 2) }}，占 {{ usagePercent }}%），其中已钉选常驻
            {{ store.status?.cache?.pinned_count ?? 0 }} 篇（{{ formatKbBytes(store.status?.cache?.pinned_bytes ?? 0) }}）；全局解读笔记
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
      subtitle="此操作将删除包括「已钉选常驻」在内的全部本机缓存政策全文与搜索缓存；不会删除已保存的解读笔记，清零后可重新联网读取或导入种子包。"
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
