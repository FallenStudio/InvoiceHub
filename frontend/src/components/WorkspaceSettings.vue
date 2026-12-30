<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { request } from "../api/client";
import type {
  AboutPayload,
  AppIconsPayload,
  BridgeStatusPayload,
  DiagnosticSummaryPayload,
  DocumentsStatePayload,
  HealthPayload,
  OcrServiceStatusPayload,
  OcrSettingsPayload,
  PreferencesData,
  PreferencesPayload,
  SettingsPayload,
  SkinsPayload,
} from "../api/types";
import { errorText } from "../format";
import {
  monitorLabel,
  monitorTone,
  normalizeSettingsPreferences,
  parseSettingsSection,
  pathDisplayName,
  SETTINGS_SECTIONS,
  type SettingsSectionId,
} from "../settingsHelpers";
import { filterSettingsGroups, SETTINGS_REGISTRY_SECTIONS } from "../settingsRegistry";
import { agentGatewayStatusLabel, useAgentsStore } from "../stores/agents";
import { useCompaniesStore } from "../stores/companies";
import { useModulesStore } from "../stores/modules";
import { useSourcesStore } from "../stores/sources";
import { useSystemStore } from "../stores/system";
import { TEMPORARY_API, type TemporarySettings } from "../temporary";
import { toast } from "../toast";
import InvoiceTagsEditor from "./InvoiceTagsEditor.vue";
import SettingsAboutPanel from "./SettingsAboutPanel.vue";
import SettingsAgentPanel from "./SettingsAgentPanel.vue";
import SettingsAppearancePanel from "./SettingsAppearancePanel.vue";
import SettingsCompaniesPanel from "./SettingsCompaniesPanel.vue";
import SettingsDiagnosticsPanel from "./SettingsDiagnosticsPanel.vue";
import SettingsDocumentsPanel from "./SettingsDocumentsPanel.vue";
import SettingsOcrPanel from "./SettingsOcrPanel.vue";
import SettingsPathsPanel from "./SettingsPathsPanel.vue";
import SettingsPreferencesPanel from "./SettingsPreferencesPanel.vue";
import SettingsRuntimePanel from "./SettingsRuntimePanel.vue";
import SettingsSourcesPanel from "./SettingsSourcesPanel.vue";
import SettingsTaxKbPanel from "./SettingsTaxKbPanel.vue";
import SettingsTemporaryPanel from "./SettingsTemporaryPanel.vue";
import WorkspaceIcon from "./WorkspaceIcon.vue";

const props = defineProps<{ active: boolean; recovery: boolean }>();
const emit = defineEmits<{
  openFeedback: [kind?: "bug" | "feature"];
  appearance: [];
  stateChanged: [];
  navigate: [path: string];
  openServerConnect: [];
  openServerPanel: [sourceId: string];
}>();

const route = useRoute();
const router = useRouter();
const modules = useModulesStore();
const system = useSystemStore();
const companiesStore = useCompaniesStore();
const sourcesStore = useSourcesStore();
const agentsStore = useAgentsStore();

const activeSection = ref<SettingsSectionId>(parseSettingsSection(route.hash));
const filterQuery = ref("");
const tabRefs = ref<Record<string, HTMLButtonElement>>({});

const filteredGroups = computed(() => filterSettingsGroups(filterQuery.value));
const visibleSections = computed(() => filteredGroups.value.flatMap((group) => group.items));
const SCOPE_LABELS: Record<string, string> = {
  global: "本机全局",
  device_ui: "此设备界面偏好",
  company_index: "公司配置清单（只读汇总）",
};
const activeSectionMeta = computed(() => SETTINGS_REGISTRY_SECTIONS.find((item) => item.id === activeSection.value));
const activeScopeLabel = computed(() => {
  const meta = activeSectionMeta.value;
  if (!meta) return "";
  if (meta.id === "paths" || meta.id === "documents") return "活动监控目录 · 本机全局";
  return SCOPE_LABELS[meta.scope] ?? "";
});
const activeTargetId = computed(() => String(settings.value?.active_target_id || health.value?.target_id || "").trim());
const agentGatewayStatus = computed(() => agentsStore.state?.status ?? "stopped");
const agentGatewayTone = computed(() =>
  agentGatewayStatus.value === "running"
    ? "pill-ok"
    : agentGatewayStatus.value === "unavailable"
      ? "pill-danger"
      : "pill-warn",
);

const health = ref<HealthPayload | null>(null);
const settings = ref<SettingsPayload | null>(null);
const bridge = ref<BridgeStatusPayload | null>(null);
const documents = ref<DocumentsStatePayload | null>(null);
const skins = ref<SkinsPayload | null>(null);
const appIcons = ref<AppIconsPayload | null>(null);
const preferencesPayload = ref<PreferencesPayload | null>(null);
const ocrSettings = ref<OcrSettingsPayload | null>(null);
const ocrStatus = ref<OcrServiceStatusPayload | null>(null);
const diagnosticSummary = ref<DiagnosticSummaryPayload | null>(null);
const about = ref<AboutPayload | null>(null);
const temporarySettings = ref<TemporarySettings | null>(null);

const errors = ref<Record<string, string>>({});
const loading = ref(false);
let loadGeneration = 0;

const currentBridge = computed(() => bridge.value ?? settings.value?.bridge ?? null);
const normalizedPreferences = computed<PreferencesData>(() =>
  normalizeSettingsPreferences(preferencesPayload.value?.preferences ?? settings.value?.preferences),
);
const updateAvailable = computed(() => (about.value?.update?.status ?? system.about?.update?.status) === "available");

const watchDir = computed(() => String(settings.value?.watch_dir || health.value?.watch_dir || "").trim());
const ocrMode = computed(() => ocrSettings.value?.provider_mode || "disabled");
const ocrReady = computed(() => Boolean(ocrStatus.value?.running || ocrSettings.value?.ready));
const ocrStatusLabel = computed(() =>
  ocrReady.value ? "已就绪" : ocrMode.value === "disabled" ? "未启用" : "待完善配置",
);

const failedKeys = computed(() =>
  Object.entries(errors.value)
    .filter(([, message]) => Boolean(message))
    .map(([key]) => key),
);

function selectSection(id: SettingsSectionId, updateUrl = true): void {
  activeSection.value = id;
  if (updateUrl && route.name === "settings" && route.hash !== `#${id}`) {
    void router.replace({ name: "settings", hash: `#${id}`, query: route.query });
  }
}

function onTabKeydown(event: KeyboardEvent, id: SettingsSectionId): void {
  if (!["ArrowDown", "ArrowRight", "ArrowUp", "ArrowLeft", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const list = visibleSections.value.length ? visibleSections.value : SETTINGS_SECTIONS;
  const index = list.findIndex((item) => item.id === id);
  if (index < 0) return;
  const total = list.length;
  let next = index;
  if (event.key === "Home") next = 0;
  else if (event.key === "End") next = total - 1;
  else if (event.key === "ArrowDown" || event.key === "ArrowRight") next = (index + 1) % total;
  else if (event.key === "ArrowUp" || event.key === "ArrowLeft") next = (index - 1 + total) % total;
  const target = list[next];
  if (!target) return;
  selectSection(target.id, true);
  tabRefs.value[target.id]?.focus();
}

function scrollContainerToTop(): void {
  void nextTick(() => {
    const container = document.querySelector<HTMLElement>(".workspace-module--settings");
    if (container && typeof container.scrollTo === "function") {
      container.scrollTo({ top: 0 });
    }
  });
}

async function loadAll(reason: "initial" | "manual" | "sse" = "initial"): Promise<void> {
  const turn = ++loadGeneration;
  if (reason !== "sse") loading.value = true;
  // Query /api/v1/documents/state?selection_only=true so loading Settings reads defaults and
  // outbound directory status without triggering an unrelated outbound document scan.
  const endpoints = [
    ["health", () => request<HealthPayload>("/api/v1/health")],
    ["settings", () => request<SettingsPayload>("/api/v1/settings")],
    ["bridge", () => request<BridgeStatusPayload>("/api/v1/bridge/status")],
    ["documents", () => request<DocumentsStatePayload>("/api/v1/documents/state?selection_only=true")],
    ["skins", () => request<SkinsPayload>("/api/v1/skins")],
    ["appIcons", () => request<AppIconsPayload>("/api/v1/app-icon")],
    ["preferences", () => request<PreferencesPayload>("/api/v1/preferences")],
    ["ocrSettings", () => request<OcrSettingsPayload>("/api/v1/ocr/settings")],
    ["ocrStatus", () => request<OcrServiceStatusPayload>("/api/v1/ocr/service-status")],
    ["diagnostics", () => request<DiagnosticSummaryPayload>("/api/v1/diagnostics/summary")],
    ["about", () => request<AboutPayload>("/api/v1/about")],
    ["temporary", () => request<{ settings?: TemporarySettings }>(`${TEMPORARY_API}/settings`)],
  ] as const;

  if (reason !== "sse" || !companiesStore.companies.length) {
    void companiesStore.load();
  }
  void sourcesStore.load();
  void agentsStore.loadState(true);
  void agentsStore.loadAdapters(true);

  const settled = await Promise.allSettled(endpoints.map(([, loader]) => loader()));
  if (turn !== loadGeneration) return;

  const nextErrors: Record<string, string> = {};
  const valueOf = <T,>(index: number, key: string): T | null => {
    const item = settled[index];
    if (item && item.status === "fulfilled") return item.value as T;
    nextErrors[key] = item?.status === "rejected" ? errorText(item.reason) : "读取失败";
    return null;
  };

  const nextHealth = valueOf<HealthPayload>(0, "health");
  const nextSettings = valueOf<SettingsPayload>(1, "settings");
  const nextBridge = valueOf<BridgeStatusPayload>(2, "bridge");
  const nextDocuments = valueOf<DocumentsStatePayload>(3, "documents");
  const nextSkins = valueOf<SkinsPayload>(4, "skins");
  const nextIcons = valueOf<AppIconsPayload>(5, "appIcons");
  const nextPreferences = valueOf<PreferencesPayload>(6, "preferences");
  const nextOcrSettings = valueOf<OcrSettingsPayload>(7, "ocrSettings");
  const nextOcrStatus = valueOf<OcrServiceStatusPayload>(8, "ocrStatus");
  const nextDiagnostics = valueOf<DiagnosticSummaryPayload>(9, "diagnostics");
  const nextAbout = valueOf<AboutPayload>(10, "about");
  const nextTemp = valueOf<{ settings?: TemporarySettings }>(11, "temporary");

  if (nextHealth) health.value = nextHealth;
  if (nextSettings) settings.value = nextSettings;
  if (nextBridge) bridge.value = nextBridge;
  if (nextDocuments) documents.value = nextDocuments;
  if (nextSkins) skins.value = nextSkins;
  if (nextIcons) appIcons.value = nextIcons;
  if (nextPreferences) {
    preferencesPayload.value = nextPreferences;
    document.documentElement.dataset.longPathDisplay = normalizeSettingsPreferences(nextPreferences.preferences).long_path_display;
  }
  if (nextOcrSettings) ocrSettings.value = nextOcrSettings;
  if (nextOcrStatus) ocrStatus.value = nextOcrStatus;
  if (nextDiagnostics) diagnosticSummary.value = nextDiagnostics;
  if (nextAbout) {
    about.value = nextAbout;
    system.about = nextAbout;
  }
  if (nextTemp?.settings) temporarySettings.value = nextTemp.settings;

  errors.value = nextErrors;
  loading.value = false;
  if (reason === "manual") {
    toast(failedKeys.value.length ? "设置中心已刷新（部分项读取失败）" : "设置中心状态已刷新");
  }
}

async function reloadSkinsOnly(): Promise<void> {
  try {
    skins.value = await request<SkinsPayload>("/api/v1/skins");
    delete errors.value.skins;
  } catch {
    // Keep existing snapshot when an ambient appearance sync races with server restart.
  }
}

async function reloadDiagnosticSummary(): Promise<void> {
  try {
    diagnosticSummary.value = await request<DiagnosticSummaryPayload>("/api/v1/diagnostics/summary");
    delete errors.value.diagnostics;
  } catch {
    // Keep existing diagnostic summary snapshot on transient reload error.
  }
}

function onOcrUpdated(payload: OcrSettingsPayload): void {
  ocrSettings.value = payload;
  ocrStatus.value = {
    ok: true,
    running: Boolean(payload.ready),
    status: payload.status,
    message: payload.message,
  };
}

function onShutdownRemembered(behavior: "keep_monitor" | "stop_monitor"): void {
  const existing = preferencesPayload.value ?? { preferences: {} };
  preferencesPayload.value = {
    ...existing,
    preferences: {
      ...(existing.preferences ?? {}),
      system_shutdown_behavior: behavior,
    },
  };
}

function onInvoicesUpdated(): void {
  if (props.active) void loadAll("sse");
}

// Route hash changes (e.g. clicking rail ↑ -> /settings#about) switch section without discarding drafts.
watch(
  () => [route.name, route.hash] as const,
  ([name, hash]) => {
    if (name !== "settings") return;
    if (hash) {
      activeSection.value = parseSettingsSection(hash);
      scrollContainerToTop();
    }
  },
);

// Handle both explicit section handoffs (repeated clicks on rail ↑ when route.fullPath is unchanged)
// and manual hi. double-click refreshes (modules.reload("settings") without a destination).
watch(
  [() => modules.refresh.settings, () => modules.intent.settings],
  () => {
    const destination = modules.destinations.settings;
    if (destination) {
      delete modules.destinations.settings;
      try {
        const parsed = new URL(destination, location.origin);
        if (parsed.hash) {
          activeSection.value = parseSettingsSection(parsed.hash);
          scrollContainerToTop();
          return;
        }
      } catch {
        // Fall through to full refresh on malformed destination.
      }
    }
    void loadAll("manual");
  },
);

watch(
  () => props.active,
  (isActive) => {
    if (isActive) void loadAll("sse");
  },
);

onMounted(() => {
  if (modules.destinations.settings) {
    try {
      const parsed = new URL(modules.destinations.settings, location.origin);
      if (parsed.hash) activeSection.value = parseSettingsSection(parsed.hash);
    } catch {
      // Ignore malformed destination and keep route hash default.
    }
    delete modules.destinations.settings;
  }
  void loadAll("initial");
  window.addEventListener("workspace:invoices-updated", onInvoicesUpdated);
  window.addEventListener("workspace:appearance-sync", reloadSkinsOnly);
});

onBeforeUnmount(() => {
  ++loadGeneration;
  window.removeEventListener("workspace:invoices-updated", onInvoicesUpdated);
  window.removeEventListener("workspace:appearance-sync", reloadSkinsOnly);
});
</script>

<template>
  <div class="workspace-settings">
    <header class="module-context module-context--tools">
      <div>
        <h2>设置</h2>
        <p>全局设置、外部连接与各公司配置总览</p>
      </div>
      <div class="module-context__tools">
        <span v-if="recovery" class="tag pill-warn">无皮肤恢复模式</span>
        <button type="button" class="ghost" :disabled="loading" :aria-busy="loading" @click="loadAll('manual')">
          {{ loading ? "刷新中…" : "刷新状态" }}
        </button>
      </div>
    </header>

    <div class="module-company-content settings-body">
      <p v-if="failedKeys.length" class="overview-notice overview-notice--warn" role="status">
        <span>部分设置状态读取失败，其余分类仍可正常操作。</span>
        <button type="button" :disabled="loading" @click="loadAll('manual')">重试</button>
      </p>

      <div class="settings-layout">
        <aside class="settings-nav" aria-label="设置分类" data-guide-anchor="settings-nav">
          <div class="settings-nav__search">
            <WorkspaceIcon name="search" />
            <input
              v-model="filterQuery"
              type="search"
              placeholder="筛选设置（MCP、字体、缓存）"
              aria-label="筛选设置分类"
            >
            <button
              v-if="filterQuery"
              type="button"
              class="settings-nav__clear"
              aria-label="清空设置筛选"
              @click="filterQuery = ''"
            >
              <WorkspaceIcon name="x" />
            </button>
          </div>
          <div v-if="filteredGroups.length" class="settings-nav__list" role="tablist" aria-orientation="vertical">
            <template v-for="group in filteredGroups" :key="group.id">
              <span class="settings-nav__group-label" role="presentation">{{ group.label }}</span>
              <button
                v-for="item in group.items"
                :id="`ws-settings-tab-${item.id}`"
                :key="item.id"
                :ref="(el) => { if (el) tabRefs[item.id] = el as HTMLButtonElement; }"
                type="button"
                role="tab"
                class="settings-nav__item"
                :aria-selected="activeSection === item.id"
                :aria-controls="`ws-settings-panel-${item.id}`"
                :tabindex="activeSection === item.id ? 0 : -1"
                @click="selectSection(item.id, true)"
                @keydown="onTabKeydown($event, item.id)"
              >
                <span>{{ item.label }}</span>
                <span v-if="item.id === 'about' && updateAvailable" class="settings-nav__badge" role="img" aria-label="发现可升级版本">
                  <WorkspaceIcon name="up" />
                </span>
                <span
                  v-else-if="item.id === 'agent' && agentsStore.pendingApprovalCount > 0"
                  class="settings-nav__count"
                  :aria-label="`${agentsStore.pendingApprovalCount} 条待审批 Agent 请求`"
                >{{ agentsStore.pendingApprovalCount }}</span>
              </button>
            </template>
          </div>
          <div v-else class="settings-nav__empty" role="status">
            <p class="muted">未找到匹配的设置分类</p>
            <button type="button" class="link" @click="filterQuery = ''">清空筛选</button>
          </div>
          <a class="link" :href="recovery ? '/?no_skin=1' : '/'">返回经典界面</a>
        </aside>

        <div class="settings-main">
          <p v-if="activeScopeLabel" class="settings-scope-bar">
            <span>作用域：<strong>{{ activeScopeLabel }}</strong></span>
            <span v-if="companiesStore.selected && (activeSection === 'companies' || activeSection === 'agent')" class="muted">
              当前选中公司：{{ companiesStore.selected.name }}
            </span>
          </p>
          <!-- Keep every settings tab mounted via v-show so unsaved drafts across Tags, Paths,
               Documents, OCR, Sources, Preferences, and Temporary Settings survive section switches. -->
          <div id="ws-settings-panel-overview" v-show="activeSection === 'overview'" role="tabpanel" aria-labelledby="ws-settings-tab-overview">
            <section class="settings-panel" aria-label="概览">
              <div class="settings-panel__head">
                <h3>概览</h3>
                <p>常用运行状态一览；点击对应卡片快捷跳转修改设置。</p>
              </div>
              <div class="settings-summary-grid">
                <article class="settings-summary-card settings-summary-card--key">
                  <div class="settings-summary-card__head">
                    <span>当前发票目录</span>
                    <button type="button" class="link" @click="selectSection('paths', true)">修改</button>
                  </div>
                  <strong :title="watchDir">{{ pathDisplayName(watchDir) }}</strong>
                  <small>{{ settings?.path_validation?.summary || "目录状态正常" }}</small>
                </article>
                <article class="settings-summary-card">
                  <div class="settings-summary-card__head">
                    <span>后台自动监控</span>
                    <button type="button" class="link" @click="selectSection('runtime', true)">管理</button>
                  </div>
                  <strong>
                    <span class="tag" :class="monitorTone(currentBridge) === 'ok' ? 'pill-ok' : monitorTone(currentBridge) === 'warn' ? 'pill-warn' : ''">
                      {{ monitorLabel(currentBridge) }}
                    </span>
                  </strong>
                  <small>
                    {{
                      currentBridge?.running
                        ? (currentBridge.observer_active === false ? "正在以定时巡检方式自动同步" : "实时监听目录变动并自动汇总")
                        : "未启动，可按需开启自动同步"
                    }}
                  </small>
                </article>
                <article class="settings-summary-card">
                  <div class="settings-summary-card__head">
                    <span>公司与服务器来源</span>
                    <button type="button" class="link" @click="selectSection('companies', true)">查看</button>
                  </div>
                  <strong>已登记 {{ companiesStore.companies.length }} 家公司 · {{ sourcesStore.sources.length }} 个服务器</strong>
                  <small>公司档案、成本定价与做账规则按公司独立保存</small>
                </article>
                <article class="settings-summary-card">
                  <div class="settings-summary-card__head">
                    <span>OCR 与软件版本</span>
                    <button type="button" class="link" @click="selectSection(updateAvailable ? 'about' : 'ocr', true)">
                      {{ updateAvailable ? "查看更新" : "配置 OCR" }}
                    </button>
                  </div>
                  <div class="settings-title-line">
                    <span class="tag" :class="ocrReady ? 'pill-ok' : ''">OCR：{{ ocrStatusLabel }}</span>
                    <span class="tag">v{{ about?.product?.version || health?.product_version || "--" }}</span>
                    <span v-if="updateAvailable" class="tag pill-ok">有新版本</span>
                  </div>
                  <small>{{ about?.update?.message || "可随时在「关于与更新」手动检查新版本" }}</small>
                </article>
                <article class="settings-summary-card">
                  <div class="settings-summary-card__head">
                    <span>Agent 与 MCP 接入</span>
                    <div class="ws-row-actions">
                      <button type="button" class="link" @click="agentsStore.openActivity()">活动审计</button>
                      <button type="button" class="link" @click="selectSection('agent', true)">管理</button>
                    </div>
                  </div>
                  <div class="settings-title-line">
                    <span class="tag" :class="agentGatewayTone">网关：{{ agentGatewayStatusLabel(agentGatewayStatus) }}</span>
                    <span class="tag">已配对 {{ agentsStore.activePairedCount }} 个</span>
                    <span v-if="agentsStore.pendingApprovalCount > 0" class="tag pill-warn">待审批 {{ agentsStore.pendingApprovalCount }}</span>
                  </div>
                  <small>本机 L0 只读 MCP 通道；支持 WorkBuddy、ChatGPT/Codex 与 Claude Code 预演配置</small>
                </article>
              </div>
            </section>
          </div>

          <div id="ws-settings-panel-appearance" v-show="activeSection === 'appearance'" role="tabpanel" aria-labelledby="ws-settings-tab-appearance">
            <SettingsAppearancePanel
              :skins="skins"
              :app-icons="appIcons"
              :recovery="recovery"
              :skins-error="errors.skins"
              :icons-error="errors.appIcons"
              @reload="loadAll('sse')"
              @appearance="emit('appearance')"
            />
          </div>

          <div id="ws-settings-panel-preferences" v-show="activeSection === 'preferences'" role="tabpanel" aria-labelledby="ws-settings-tab-preferences">
            <SettingsPreferencesPanel
              :preferences-payload="preferencesPayload"
              :settings="settings"
              :error="errors.preferences"
              @updated="preferencesPayload = $event"
            />
          </div>

          <div id="ws-settings-panel-paths" v-show="activeSection === 'paths'" role="tabpanel" aria-labelledby="ws-settings-tab-paths">
            <SettingsPathsPanel :settings="settings" :error="errors.settings" @reload="loadAll('sse')" @state-changed="emit('stateChanged')" />
          </div>

          <div id="ws-settings-panel-tags" v-show="activeSection === 'tags'" role="tabpanel" aria-labelledby="ws-settings-tab-tags">
            <InvoiceTagsEditor />
          </div>

          <div id="ws-settings-panel-documents" v-show="activeSection === 'documents'" role="tabpanel" aria-labelledby="ws-settings-tab-documents">
            <SettingsDocumentsPanel :settings="settings" :documents="documents" :error="errors.documents" @reload="loadAll('sse')" />
          </div>

          <div id="ws-settings-panel-temporary" v-show="activeSection === 'temporary'" role="tabpanel" aria-labelledby="ws-settings-tab-temporary">
            <SettingsTemporaryPanel
              :settings="temporarySettings"
              :error="errors.temporary"
              @updated="temporarySettings = $event"
            />
          </div>

          <div id="ws-settings-panel-companies" v-show="activeSection === 'companies'" role="tabpanel" aria-labelledby="ws-settings-tab-companies">
            <SettingsCompaniesPanel @navigate="emit('navigate', $event)" />
          </div>

          <div id="ws-settings-panel-ocr" v-show="activeSection === 'ocr'" role="tabpanel" aria-labelledby="ws-settings-tab-ocr">
            <SettingsOcrPanel
              :ocr-settings="ocrSettings"
              :ocr-status="ocrStatus"
              :preferences="normalizedPreferences"
              :error="errors.ocrSettings || errors.ocrStatus"
              @ocr-updated="onOcrUpdated"
              @preferences-updated="preferencesPayload = $event"
              @navigate="emit('navigate', $event)"
            />
          </div>

          <div id="ws-settings-panel-sources" v-show="activeSection === 'sources'" role="tabpanel" aria-labelledby="ws-settings-tab-sources">
            <SettingsSourcesPanel
              @open-connect="emit('openServerConnect')"
              @open-source-panel="emit('openServerPanel', $event)"
            />
          </div>

          <div id="ws-settings-panel-tax-kb" v-show="activeSection === 'tax-kb'" role="tabpanel" aria-labelledby="ws-settings-tab-tax-kb">
            <SettingsTaxKbPanel @open-reader="emit('navigate', '/tax-kb')" />
          </div>

          <div id="ws-settings-panel-agent" v-show="activeSection === 'agent'" role="tabpanel" aria-labelledby="ws-settings-tab-agent">
            <SettingsAgentPanel
              :active="active && activeSection === 'agent'"
              :active-target-id="activeTargetId"
              @open-activity="agentsStore.openActivity()"
            />
          </div>

          <div id="ws-settings-panel-runtime" v-show="activeSection === 'runtime'" role="tabpanel" aria-labelledby="ws-settings-tab-runtime">
            <SettingsRuntimePanel
              :health="health"
              :settings="settings"
              :bridge="bridge"
              :preferences="normalizedPreferences"
              :error="errors.bridge || errors.settings"
              @reload="loadAll('sse')"
              @state-changed="emit('stateChanged')"
              @shutdown-remembered="onShutdownRemembered"
            />
          </div>

          <div id="ws-settings-panel-diagnostics" v-show="activeSection === 'diagnostics'" role="tabpanel" aria-labelledby="ws-settings-tab-diagnostics">
            <SettingsDiagnosticsPanel
              :settings="settings"
              :bridge="bridge"
              :summary="diagnosticSummary"
              :error="errors.settings || errors.bridge"
              @reload-summary="reloadDiagnosticSummary"
            />
          </div>

          <div id="ws-settings-panel-about" v-show="activeSection === 'about'" role="tabpanel" aria-labelledby="ws-settings-tab-about">
            <SettingsAboutPanel
              :about="about"
              :preferences="normalizedPreferences"
              :error="errors.about"
              @open-feedback="emit('openFeedback', $event)"
              @preferences-updated="preferencesPayload = $event"
              @reload-diagnostics="reloadDiagnosticSummary"
              @updated="about = $event"
            />
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
