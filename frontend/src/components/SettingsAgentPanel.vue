<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ApiError } from "../api/client";
import { copyTextToClipboard } from "../settingsHelpers";
import {
  AGENT_DETAIL_LEVELS,
  AGENT_MODULE_OPTIONS,
  AGENT_RULE_ACTIONS,
  AGENT_SOURCES,
  agentActionLabel,
  agentAdapterStateLabel,
  agentDetailLabel,
  agentGatewayStatusLabel,
  agentModuleLabel,
  agentSourceLabel,
  formatAgentError,
  shortAgentId,
  useAgentsStore,
  type AgentAdapterPreview,
  type AgentDetailLevel,
  type AgentPreviewPlan,
  type AgentRule,
  type AgentRuleAction,
  type AgentSimulateResult,
  type AgentSource,
} from "../stores/agents";
import { useCompaniesStore } from "../stores/companies";
import { toast } from "../toast";
import AgentClientIcon from "./AgentClientIcon.vue";
import AgentPresetTasks from "./AgentPresetTasks.vue";
import TaxAgentPromptExamples from "./TaxAgentPromptExamples.vue";
import WsModal from "./WsModal.vue";

// Native Settings panel for Local Agent & MCP Gateway (AGENT-01 / N1-2).
// Strictly adheres to SETTINGS_ARCHITECTURE_DESIGN de-noising rules:
// ZERO <code> elements, ZERO <dl class="settings-kv"> or <pre> outside collapsed <details>,
// and NEVER displays raw agent tokens.
const props = defineProps<{ active: boolean; activeTargetId?: string }>();
const emit = defineEmits<{ openActivity: [] }>();

const store = useAgentsStore();
const companies = useCompaniesStore();

const actionError = ref("");
const actionNotice = ref("");
const busy = ref(false);

// --- 1. Two-step Pairing Wizard ---
const pairModalOpen = ref(false);
const pairSource = ref<AgentSource>("workbuddy");
const pairDetailLevel = ref<AgentDetailLevel>("redacted");
const pairCode = ref("");
const pairRemainingSeconds = ref(0);
const pairStep = ref<"configure" | "confirm">("configure");
const pairError = ref("");
let pairTimer: ReturnType<typeof setInterval> | undefined;

// --- 2. Two-step Revoke Modal ---
const revokeModalOpen = ref(false);
const revokeTargetId = ref("");
const revokeTargetLabel = ref("");
const revokePlan = ref<AgentPreviewPlan | null>(null);
const revokeError = ref("");

// --- 3. One-click Adapter Dry-Run Diff Modal ---
const installSkill = ref(true);
const adapterModalOpen = ref(false);
const adapterPreview = ref<AgentAdapterPreview | null>(null);
const adapterBusy = ref(false);
const adapterError = ref("");
const restartBannerClient = ref("");

// --- 4. Rule Editor Modal ---
const ruleModalOpen = ref(false);
const editingRuleIndex = ref<number | null>(null);
const ruleDraft = ref<{
  agent_id: string;
  target_id: string;
  company_id: string;
  period: string;
  module: string;
  detail_level: AgentDetailLevel;
  action: AgentRuleAction;
  denied_fields_text: string;
  max_rows: number;
  daily_calls: number;
  expires_at: number | null;
}>({
  agent_id: "*",
  target_id: "*",
  company_id: "*",
  period: "*",
  module: "*",
  detail_level: "redacted",
  action: "ask",
  denied_fields_text: "",
  max_rows: 200,
  daily_calls: 1000,
  expires_at: null,
});
const ruleError = ref("");

// --- 5. Permission Simulator ---
const simAgentId = ref("");
const simCompanyId = ref("");
const simPeriod = ref("");
const simModule = ref("invoices");
const simDetailLevel = ref<AgentDetailLevel>("redacted");
const simLoading = ref(false);
const simError = ref("");
const simResult = ref<AgentSimulateResult | null>(null);

const effectiveTargetId = computed(() => String(props.activeTargetId || "").trim());
const gatewayStatus = computed(() => store.state?.status ?? "stopped");
const gatewayStatusTone = computed(() =>
  gatewayStatus.value === "running" ? "pill-ok" : gatewayStatus.value === "unavailable" ? "pill-danger" : "pill-warn",
);
const activeUnrevokedAgents = computed(() => store.activeAgents.filter((item) => !item.revoked));
const monitoredCompanies = computed(() => companies.companies.filter((item) => item.monitored));
const simModuleOptions = computed(() => AGENT_MODULE_OPTIONS.filter((item) => item.value !== "*"));

const bindingLabels = {
  missing: "尚未配置 InvoiceHub", current: "InvoiceHub 入口与当前版本一致",
  manual: "手动配置的入口一致", outdated: "启动入口或配套 Skill 待更新",
  external: "已存在其他 InvoiceHub 配置", conflict: "托管配置已被更改，请核对", invalid: "无法安全读取配置",
};
const adapterActions = { install: "写入", refresh: "更新", remove: "移除" };
const orderedAdapters = computed(() =>
  AGENT_SOURCES.map((meta) => {
    const live = store.adapters.find((item) => item.source === meta.id);
    return {
      ...meta,
      detected: live?.detected ?? false,
      binding: live?.binding,
      transport: live?.transport ?? "stdio",
      state: live?.state ?? "idle",
    };
  }),
);

watch(
  activeUnrevokedAgents,
  (list) => {
    if (!simAgentId.value && list.length) {
      simAgentId.value = list[0]!.id;
    } else if (simAgentId.value && !list.some((item) => item.id === simAgentId.value)) {
      simAgentId.value = list[0]?.id ?? "";
    }
  },
  { immediate: true },
);

watch(
  () => props.active,
  (isActive) => {
    if (isActive) {
      void store.loadState(true);
      void store.loadAdapters(true);
    }
  },
);

function stopPairCountdown(): void {
  if (pairTimer) {
    clearInterval(pairTimer);
    pairTimer = undefined;
  }
}

function formatEpoch(epochSeconds: number | null | undefined): string {
  if (!epochSeconds || !Number.isFinite(epochSeconds)) return "--";
  try {
    return new Date(epochSeconds * 1000).toLocaleString("zh-CN", { hour12: false });
  } catch {
    return String(epochSeconds);
  }
}

function formatCountdown(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const m = Math.floor(safe / 60);
  const s = safe % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

async function refreshAll(): Promise<void> {
  actionError.value = "";
  actionNotice.value = "";
  await Promise.all([store.loadState(false), store.loadAdapters(false), store.loadApprovals(true)]);
  toast("Agent 与 MCP 状态已刷新");
}

// --- Pairing Flow ---
function openPairWizard(): void {
  pairError.value = "";
  pairCode.value = "";
  pairRemainingSeconds.value = 0;
  pairStep.value = "configure";
  stopPairCountdown();
  pairModalOpen.value = true;
}

function closePairWizard(): void {
  stopPairCountdown();
  pairModalOpen.value = false;
  pairCode.value = "";
  pairStep.value = "configure";
  pairError.value = "";
}

async function startPairing(): Promise<void> {
  if (busy.value) return;
  if (!effectiveTargetId.value) {
    pairError.value = "当前尚未就绪活动目标目录（target_id），请先确认发票目录有效。";
    return;
  }
  busy.value = true;
  pairError.value = "";
  try {
    const plan = await store.previewAction("pair", {
      source: pairSource.value,
      target_id: effectiveTargetId.value,
      detail_level: pairDetailLevel.value,
    });
    const ticket = await store.beginPairing(plan);
    pairCode.value = ticket.pair_code;
    pairRemainingSeconds.value = ticket.expires_in || 300;
    pairStep.value = "confirm";
    stopPairCountdown();
    pairTimer = setInterval(() => {
      pairRemainingSeconds.value = Math.max(0, pairRemainingSeconds.value - 1);
      if (pairRemainingSeconds.value <= 0) stopPairCountdown();
    }, 1000);
  } catch (cause) {
    pairError.value = formatAgentError(cause);
    if (cause instanceof ApiError && cause.status === 409) {
      await store.loadState(true);
    }
  } finally {
    busy.value = false;
  }
}

async function copyPairCode(): Promise<void> {
  if (!pairCode.value) return;
  try {
    await copyTextToClipboard(pairCode.value);
    toast("已复制一次性配对码");
  } catch {
    pairError.value = "无法写入剪贴板，请手动选中复制。";
  }
}

async function confirmPairing(): Promise<void> {
  if (busy.value || !pairCode.value) return;
  busy.value = true;
  pairError.value = "";
  try {
    await store.confirmPairing(pairCode.value);
    const label = agentSourceLabel(pairSource.value);
    closePairWizard();
    actionError.value = "";
    actionNotice.value = `已完成 ${label} 本机 L0 只读配对，凭据已写入本机私有权限目录（浏览器不显示原始令牌）。`;
    toast(`已完成 ${label} 配对`);
  } catch (cause) {
    pairError.value = formatAgentError(cause);
    if (cause instanceof ApiError && cause.status === 409) {
      await store.loadState(true);
    }
  } finally {
    busy.value = false;
  }
}

// --- Revoke Flow ---
async function openRevokeConfirm(agentId: string, source: AgentSource): Promise<void> {
  if (busy.value) return;
  busy.value = true;
  revokeError.value = "";
  actionError.value = "";
  try {
    const plan = await store.previewAction("revoke", { agent_id: agentId });
    revokeTargetId.value = agentId;
    revokeTargetLabel.value = `${agentSourceLabel(source)}（${shortAgentId(agentId)}）`;
    revokePlan.value = plan;
    revokeModalOpen.value = true;
  } catch (cause) {
    actionError.value = formatAgentError(cause);
    if (cause instanceof ApiError && cause.status === 409) {
      await store.loadState(true);
    }
  } finally {
    busy.value = false;
  }
}

async function confirmRevoke(): Promise<void> {
  if (busy.value || !revokePlan.value) return;
  busy.value = true;
  revokeError.value = "";
  try {
    await store.applyPlan(revokePlan.value);
    const label = revokeTargetLabel.value;
    revokeModalOpen.value = false;
    revokePlan.value = null;
    actionNotice.value = `已吊销 ${label} 的访问授权，活跃会话已立即断开。`;
    toast("已吊销该 Agent 授权");
  } catch (cause) {
    revokeError.value = formatAgentError(cause);
    if (cause instanceof ApiError && cause.status === 409) {
      await store.loadState(true);
    }
  } finally {
    busy.value = false;
  }
}

// --- One-Click Client Adapters ---
async function runAdapterPreview(source: AgentSource, operation: AgentAdapterPreview["operation"]): Promise<void> {
  if (adapterBusy.value) return;
  adapterBusy.value = true;
  adapterError.value = "";
  actionError.value = "";
  actionNotice.value = "";
  try {
    adapterPreview.value = await store.previewAdapter(source, operation, installSkill.value);
    adapterModalOpen.value = true;
  } catch (cause) {
    actionError.value = formatAgentError(cause);
    await store.loadAdapters(true);
  } finally {
    adapterBusy.value = false;
  }
}

async function confirmAdapterApply(): Promise<void> {
  if (adapterBusy.value || !adapterPreview.value) return;
  adapterBusy.value = true;
  adapterError.value = "";
  try {
    const res = await store.applyAdapter(adapterPreview.value);
    const clientLabel = agentSourceLabel(res.source);
    const opLabel = adapterActions[res.operation];
    adapterModalOpen.value = false;
    adapterPreview.value = null;
    restartBannerClient.value = res.restart_client ? clientLabel : "";
    actionNotice.value = `已完成 ${clientLabel} 配置${opLabel}（原配置已自动留存私有备份）。请重启 ${clientLabel} 使 MCP 配置生效。`;
    toast(`已${opLabel} ${clientLabel} 配置`);
  } catch (cause) {
    adapterError.value = formatAgentError(cause);
    await store.loadAdapters(true);
  } finally {
    adapterBusy.value = false;
  }
}

// --- Policy Rules CRUD & Presets ---
async function commitRules(nextRules: AgentRule[], successMsg: string): Promise<boolean> {
  if (busy.value) return false;
  busy.value = true;
  actionError.value = "";
  actionNotice.value = "";
  try {
    const plan = await store.previewAction("rules", { rules: nextRules });
    await store.applyPlan(plan);
    actionNotice.value = successMsg;
    toast(successMsg);
    return true;
  } catch (cause) {
    const message = formatAgentError(cause);
    actionError.value = message;
    ruleError.value = message;
    if (cause instanceof ApiError && cause.status === 409) {
      await store.loadState(true);
    }
    return false;
  } finally {
    busy.value = false;
  }
}

async function applyPreset(kind: "ask_redacted" | "allow_redacted" | "allow_summary"): Promise<void> {
  const presets: Record<typeof kind, { rule: AgentRule; msg: string }> = {
    ask_redacted: {
      rule: {
        agent_id: "*",
        target_id: "*",
        company_id: "*",
        period: "*",
        module: "*",
        detail_level: "redacted",
        action: "ask",
        denied_fields: [],
        max_rows: 200,
        daily_calls: 1000,
        expires_at: null,
      },
      msg: "已应用预设：全部模块默认脱敏并每次询问。",
    },
    allow_redacted: {
      rule: {
        agent_id: "*",
        target_id: "*",
        company_id: "*",
        period: "*",
        module: "*",
        detail_level: "redacted",
        action: "allow",
        denied_fields: [],
        max_rows: 200,
        daily_calls: 1000,
        expires_at: null,
      },
      msg: "已应用预设：允许脱敏只读（单次最多 200 行，每日 1000 次）。",
    },
    allow_summary: {
      rule: {
        agent_id: "*",
        target_id: "*",
        company_id: "*",
        period: "*",
        module: "*",
        detail_level: "summary_only",
        action: "allow",
        denied_fields: [],
        max_rows: 100,
        daily_calls: 500,
        expires_at: null,
      },
      msg: "已应用预设：仅允许摘要级只读（单次最多 100 行，每日 500 次）。",
    },
  };
  const chosen = presets[kind];
  await commitRules([chosen.rule], chosen.msg);
}

function openRuleEditor(index: number | null): void {
  ruleError.value = "";
  editingRuleIndex.value = index;
  if (index !== null && store.state?.rules[index]) {
    const existing = store.state.rules[index]!;
    ruleDraft.value = {
      agent_id: existing.agent_id,
      target_id: existing.target_id,
      company_id: existing.company_id,
      period: existing.period,
      module: existing.module,
      detail_level: existing.detail_level,
      action: existing.action,
      denied_fields_text: existing.denied_fields.join(", "),
      max_rows: existing.max_rows,
      daily_calls: existing.daily_calls,
      expires_at: existing.expires_at,
    };
  } else {
    ruleDraft.value = {
      agent_id: "*",
      target_id: "*",
      company_id: "*",
      period: "*",
      module: "*",
      detail_level: "redacted",
      action: "ask",
      denied_fields_text: "",
      max_rows: 200,
      daily_calls: 1000,
      expires_at: null,
    };
  }
  ruleModalOpen.value = true;
}

async function saveRuleDraft(): Promise<void> {
  ruleError.value = "";
  const period = ruleDraft.value.period.trim() || "*";
  if (period !== "*" && !/^[1-9]\d{3}-(?:0[1-9]|1[0-2])$/.test(period)) {
    ruleError.value = "所属期须为 * 或 YYYY-MM 格式（例如 2026-06）。";
    return;
  }
  const maxRows = Math.round(Number(ruleDraft.value.max_rows));
  const dailyCalls = Math.round(Number(ruleDraft.value.daily_calls));
  if (!Number.isFinite(maxRows) || maxRows < 1 || maxRows > 200) {
    ruleError.value = "单次行数上限须在 1 到 200 之间。";
    return;
  }
  if (!Number.isFinite(dailyCalls) || dailyCalls < 1 || dailyCalls > 100000) {
    ruleError.value = "每日调用上限须在 1 到 100000 之间。";
    return;
  }
  const deniedFields = ruleDraft.value.denied_fields_text
    .split(/[,，\s]+/)
    .map((item) => item.trim())
    .filter(Boolean);
  const built: AgentRule = {
    agent_id: ruleDraft.value.agent_id.trim() || "*",
    target_id: ruleDraft.value.target_id.trim() || "*",
    company_id: ruleDraft.value.company_id.trim() || "*",
    period,
    module: ruleDraft.value.module.trim() || "*",
    detail_level: ruleDraft.value.detail_level,
    action: ruleDraft.value.action,
    denied_fields: deniedFields,
    max_rows: maxRows,
    daily_calls: dailyCalls,
    expires_at: ruleDraft.value.expires_at,
  };
  const current = [...(store.state?.rules ?? [])];
  if (editingRuleIndex.value !== null && editingRuleIndex.value >= 0 && editingRuleIndex.value < current.length) {
    current[editingRuleIndex.value] = built;
  } else {
    current.push(built);
  }
  const ok = await commitRules(current, editingRuleIndex.value !== null ? "已更新授权规则。" : "已新增授权规则。");
  if (ok) ruleModalOpen.value = false;
}

async function deleteRule(index: number): Promise<void> {
  const current = [...(store.state?.rules ?? [])];
  if (index < 0 || index >= current.length) return;
  current.splice(index, 1);
  await commitRules(current, "已删除授权规则。");
}

// --- Permission Simulator ---
async function runSimulation(): Promise<void> {
  if (simLoading.value) return;
  simError.value = "";
  simResult.value = null;
  if (!simAgentId.value) {
    simError.value = "请先配对至少一个有效的外部 Agent 再运行权限模拟。";
    return;
  }
  const period = simPeriod.value.trim();
  if (period && !/^[1-9]\d{3}-(?:0[1-9]|1[0-2])$/.test(period)) {
    simError.value = "测试期间留空或填写 YYYY-MM 格式（例如 2026-06）。";
    return;
  }
  const selectedAgent = store.activeAgents.find((item) => item.id === simAgentId.value);
  const targetId = selectedAgent?.target_id || effectiveTargetId.value;
  if (!targetId) {
    simError.value = "当前缺少有效 target_id，无法模拟。";
    return;
  }
  simLoading.value = true;
  try {
    simResult.value = await store.simulate(simAgentId.value, {
      target_id: targetId,
      company_id: simCompanyId.value,
      period,
      module: simModule.value,
      detail_level: simDetailLevel.value,
    });
  } catch (cause) {
    simError.value = formatAgentError(cause);
  } finally {
    simLoading.value = false;
  }
}

onMounted(() => {
  void store.loadState(true);
  void store.loadAdapters(true);
});

onBeforeUnmount(() => {
  stopPairCountdown();
});
</script>

<template>
  <section class="settings-panel" aria-label="Agent 与 MCP">
    <div class="settings-panel__head settings-panel__head--split">
      <div>
        <h3>Agent 与 MCP</h3>
        <p>管理本机配对的外部只读 Agent（L0）、客户端一键配置适配器、分层授权规则与权限模拟器。</p>
      </div>
      <div class="ws-row-actions">
        <button type="button" class="ghost" @click="emit('openActivity')">查看活动审计</button>
        <button type="button" class="ghost" :disabled="store.stateLoading || store.adaptersLoading" @click="refreshAll">
          {{ store.stateLoading ? "刷新中…" : "刷新状态" }}
        </button>
        <button type="button" class="primary" :disabled="busy" @click="openPairWizard">新建 Agent 配对</button>
      </div>
    </div>

    <p v-if="store.stateError" class="banner banner--error" role="alert">{{ store.stateError }}</p>
    <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>
    <p v-else-if="actionNotice" class="banner banner--ok" role="status">{{ actionNotice }}</p>
    <p v-if="restartBannerClient" class="overview-notice overview-notice--warn" role="status">
      <span>已更新 {{ restartBannerClient }} 的 MCP 配置文件，请重启 {{ restartBannerClient }} 客户端以加载新配置。</span>
      <button type="button" class="ghost" @click="restartBannerClient = ''">知道了</button>
    </p>

    <!-- Card 1: Gateway status & Paired Agents -->
    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>本机网关状态与已配对 Agent</h4>
          <p>仅向本机当前用户开放 L0 只读通道，不含多用户与写账套权限；浏览器绝不展示原始访问令牌。</p>
        </div>
        <div class="settings-title-line">
          <span class="tag" :class="gatewayStatusTone">网关：{{ agentGatewayStatusLabel(gatewayStatus) }}</span>
          <span class="tag">生效中 {{ store.activePairedCount }} 个</span>
          <span v-if="store.pendingApprovalCount" class="tag pill-warn">待审批 {{ store.pendingApprovalCount }} 条</span>
        </div>
      </div>

      <div v-if="!store.activeAgents.length" class="agent-empty-box">
        <p class="muted">尚未配对任何外部 Agent。点击右上角「新建 Agent 配对」生成一次性配对码，仅授权当前活动目标目录的只读访问。</p>
      </div>
      <div v-else class="ws-table-scroll">
        <table class="tax-kb-sources-table" aria-label="已配对 Agent 列表">
          <thead>
            <tr>
              <th>客户端</th>
              <th>权限级别</th>
              <th>状态</th>
              <th>配对时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="agent in store.activeAgents" :key="agent.id">
              <td>
                <div class="agent-client-title">
                  <AgentClientIcon :source="agent.source" :size="20" />
                  <strong>{{ agentSourceLabel(agent.source) }}</strong>
                  <span class="muted">（{{ shortAgentId(agent.id) }}）</span>
                </div>
              </td>
              <td><span class="tag">{{ agent.level }} 只读</span></td>
              <td>
                <span class="tag" :class="agent.revoked ? 'pill-danger' : 'pill-ok'">
                  {{ agent.revoked ? "已吊销" : "生效中" }}
                </span>
              </td>
              <td>{{ formatEpoch(agent.created_at) }}</td>
              <td>
                <button
                  v-if="!agent.revoked"
                  type="button"
                  class="ghost"
                  :disabled="busy"
                  @click="openRevokeConfirm(agent.id, agent.source)"
                >吊销</button>
                <span v-else class="muted">已失效</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </article>

    <!-- Card 2: One-click Client Adapters -->
    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>一键配置外部客户端</h4>
          <p>按固定安全路径执行差异预演（dry-run）、自动私有备份与原子替换；若配置被外部并发改动将拒绝盲写。</p>
        </div>
      </div>

      <p v-if="store.adaptersError" class="banner banner--error" role="alert">{{ store.adaptersError }}</p>

      <label class="agent-inline-check">
        <input v-model="installSkill" type="checkbox">
        <span>同时写入 InvoiceHub 配套只读 Skill 说明文件（移除时仅清理本工具写入的条目）</span>
      </label>

      <div class="agent-adapter-grid">
        <div v-for="item in orderedAdapters" :key="item.id" class="agent-adapter-card">
          <div class="agent-adapter-card__head">
            <div class="agent-client-title">
              <AgentClientIcon :source="item.id" :size="30" />
              <strong>{{ item.label }}</strong>
            </div>
            <span
              class="tag"
              :class="item.state === 'recovery_required' || item.state === 'pending' ? 'pill-danger' : item.state === 'completed' ? 'pill-ok' : ''"
            >{{ agentAdapterStateLabel(item.state) }}</span>
          </div>
          <p class="muted">{{ item.summary }}</p>
          <div class="settings-title-line">
            <span class="tag">{{ item.binding ? bindingLabels[item.binding] : item.detected ? "检测到配置文件" : "未检测到配置文件" }}</span>
            <span class="tag">传输：{{ item.transport }}</span>
          </div>
          <p v-if="item.state === 'recovery_required' || item.state === 'pending'" class="overview-notice overview-notice--warn">
            检测到未收束的配置变更，已暂停盲写；请先核查备份与客户端配置后再继续。
          </p>
          <div class="ws-row-actions">
            <button
              type="button"
              class="primary"
              :disabled="adapterBusy || item.state === 'recovery_required' || item.state === 'pending'"
              v-if="!item.binding || item.binding === 'missing' || item.binding === 'outdated'"
              @click="runAdapterPreview(item.id, item.binding === 'outdated' ? 'refresh' : 'install')"
            >{{ item.binding === "outdated" ? "预览更新" : "预览并配置" }}</button>
            <button
              type="button"
              class="ghost"
              :disabled="adapterBusy || item.state === 'recovery_required' || item.state === 'pending'"
              v-if="!item.binding || item.binding === 'current' || item.binding === 'outdated'"
              @click="runAdapterPreview(item.id, 'remove')"
            >预览移除</button>
          </div>
        </div>
      </div>
    </article>

    <AgentPresetTasks :active="props.active" :target="effectiveTargetId" />

    <TaxAgentPromptExamples />

    <!-- Card 3: Policy Rules & Presets -->
    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>授权规则与脱敏控制</h4>
          <p>按精确度优先匹配，同级冲突遵循「拒绝 &gt; 询问 &gt; 允许」；任何规则改动均通过预览校验与版本号 CAS 提交。</p>
        </div>
        <button type="button" class="primary" :disabled="busy" @click="openRuleEditor(null)">新增规则</button>
      </div>

      <div class="agent-presets-bar">
        <span class="muted">快捷预设：</span>
        <button type="button" class="ghost" :disabled="busy" @click="applyPreset('ask_redacted')">默认脱敏询问（最稳妥）</button>
        <button type="button" class="ghost" :disabled="busy" @click="applyPreset('allow_redacted')">脱敏只读放行</button>
        <button type="button" class="ghost" :disabled="busy" @click="applyPreset('allow_summary')">仅摘要只读</button>
      </div>

      <div v-if="!(store.state?.rules?.length)" class="agent-empty-box">
        <p class="muted">当前未配置自定义规则；系统默认对所有未命中请求执行「每次询问」。</p>
      </div>
      <div v-else class="ws-table-scroll">
        <table class="tax-kb-sources-table" aria-label="Agent 授权规则列表">
          <thead>
            <tr>
              <th>范围（Agent / 公司 / 期间）</th>
              <th>模块</th>
              <th>脱敏上限</th>
              <th>动作</th>
              <th>限额与禁用字段</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(rule, idx) in store.state.rules" :key="`${rule.agent_id}-${rule.module}-${idx}`">
              <td>
                <div>{{ shortAgentId(rule.agent_id) }}</div>
                <small class="muted">公司：{{ rule.company_id === "*" ? "全部" : rule.company_id }} · 期间：{{ rule.period }}</small>
              </td>
              <td>{{ agentModuleLabel(rule.module) }}</td>
              <td>{{ agentDetailLabel(rule.detail_level) }}</td>
              <td>
                <span
                  class="tag"
                  :class="rule.action === 'allow' ? 'pill-ok' : rule.action === 'deny' ? 'pill-danger' : 'pill-warn'"
                >{{ agentActionLabel(rule.action) }}</span>
              </td>
              <td>
                <div>≤ {{ rule.max_rows }} 行 · {{ rule.daily_calls }} 次/日</div>
                <small v-if="rule.denied_fields.length" class="muted">屏蔽：{{ rule.denied_fields.join("、") }}</small>
              </td>
              <td>
                <div class="ws-row-actions">
                  <button type="button" class="ghost" :disabled="busy" @click="openRuleEditor(idx)">编辑</button>
                  <button type="button" class="ghost" :disabled="busy" @click="deleteRule(idx)">删除</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </article>

    <!-- Card 4: Permission Simulator -->
    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>权限模拟器（只读预演）</h4>
          <p>模拟指定已配对 Agent 在目标模块、公司、期间与脱敏级别下的最终判定结果，不触发任何实际读取或写入。</p>
        </div>
      </div>

      <div class="settings-form-grid">
        <label class="field">
          <span>测试 Agent</span>
          <select v-model="simAgentId" :disabled="!activeUnrevokedAgents.length || simLoading">
            <option v-if="!activeUnrevokedAgents.length" value="">暂无生效中的 Agent</option>
            <option v-for="agent in activeUnrevokedAgents" :key="agent.id" :value="agent.id">
              {{ agentSourceLabel(agent.source) }}（{{ shortAgentId(agent.id) }}）
            </option>
          </select>
        </label>
        <label class="field">
          <span>目标模块</span>
          <select v-model="simModule" :disabled="simLoading">
            <option v-for="mod in simModuleOptions" :key="mod.value" :value="mod.value">{{ mod.label }}</option>
          </select>
        </label>
        <label class="field">
          <span>请求脱敏级别</span>
          <select v-model="simDetailLevel" :disabled="simLoading">
            <option v-for="lvl in AGENT_DETAIL_LEVELS" :key="lvl.value" :value="lvl.value">{{ lvl.label }}</option>
          </select>
        </label>
        <label class="field">
          <span>公司范围（可选，须已监控）</span>
          <select v-model="simCompanyId" :disabled="simLoading">
            <option value="">不限定单公司（当前活动目录）</option>
            <option v-for="co in monitoredCompanies" :key="co.id" :value="co.id">{{ co.name }}</option>
          </select>
        </label>
        <label class="field">
          <span>所属期（可选，YYYY-MM）</span>
          <input v-model="simPeriod" type="text" placeholder="留空或如 2026-06" :disabled="simLoading">
        </label>
      </div>

      <div class="settings-actions">
        <button type="button" class="primary" :disabled="simLoading || !activeUnrevokedAgents.length" @click="runSimulation">
          {{ simLoading ? "模拟中…" : "运行权限模拟" }}
        </button>
      </div>

      <p v-if="simError" class="banner banner--error" role="alert">{{ simError }}</p>
      <div v-if="simResult" class="agent-sim-result" role="status">
        <div class="settings-title-line">
          <span
            class="tag"
            :class="simResult.action === 'allow' ? 'pill-ok' : simResult.action === 'deny' ? 'pill-danger' : 'pill-warn'"
          >判定结果：{{ agentActionLabel(simResult.action) }}</span>
          <span class="tag">视图级别：{{ agentDetailLabel(simResult.detail_level) }}</span>
          <span class="tag">行数上限：{{ simResult.max_rows }}</span>
          <span class="tag">日调用上限：{{ simResult.daily_calls }}</span>
        </div>
        <p class="muted">
          {{ simResult.denied_fields.length ? `屏蔽字段：${simResult.denied_fields.join("、")}` : "无额外字段屏蔽（仍受 L0 脱敏与只读边界保护）。" }}
        </p>
      </div>
    </article>

    <!-- Collapsed technical details (strictly inside <details> per zero-noise contract) -->
    <details class="settings-details">
      <summary>技术与网关详情（供排障对照）</summary>
      <dl class="settings-kv">
        <dt>网关运行态</dt>
        <dd>{{ gatewayStatus }}</dd>
        <dt>策略版本号</dt>
        <dd>{{ store.state?.revision ?? 0 }}</dd>
        <dt>活动目标 ID</dt>
        <dd>{{ effectiveTargetId || "未就绪" }}</dd>
        <dt>已配对记录数</dt>
        <dd>{{ store.activeAgents.length }}（生效 {{ store.activePairedCount }}）</dd>
      </dl>
    </details>

    <!-- Modal 1: Two-Step Pairing Wizard -->
    <WsModal
      v-if="pairModalOpen"
      title="新建本机 Agent 配对"
      subtitle="配对仅开放当前活动目录的 L0 只读权限，一次性配对码 5 分钟内有效。"
      @close="closePairWizard"
    >
      <div class="tax-kb-modal-form">
        <p v-if="pairError" class="banner banner--error" role="alert">{{ pairError }}</p>
        <template v-if="pairStep === 'configure'">
          <label class="field">
            <span>选择外部客户端</span>
            <select v-model="pairSource" :disabled="busy">
              <option v-for="item in AGENT_SOURCES" :key="item.id" :value="item.id">{{ item.label }}</option>
            </select>
          </label>
          <label class="field">
            <span>默认数据脱敏级别</span>
            <select v-model="pairDetailLevel" :disabled="busy">
              <option v-for="lvl in AGENT_DETAIL_LEVELS" :key="lvl.value" :value="lvl.value">{{ lvl.label }}</option>
            </select>
          </label>
          <p class="muted">
            配对确认后，访问令牌将直接写入本机受限私有目录（权限 0600），绝不返回到浏览器页面或日志中。
          </p>
          <div class="settings-actions">
            <button type="button" class="primary" :disabled="busy" @click="startPairing">
              {{ busy ? "生成中…" : "生成一次性配对码" }}
            </button>
            <button type="button" class="ghost" @click="closePairWizard">取消</button>
          </div>
        </template>
        <template v-else>
          <div class="agent-pair-code-box">
            <span class="muted">一次性配对码（剩余 {{ formatCountdown(pairRemainingSeconds) }}）</span>
            <strong class="agent-pair-code-value">{{ pairCode }}</strong>
            <div class="ws-row-actions">
              <button type="button" class="ghost" @click="copyPairCode">复制配对码</button>
            </div>
          </div>
          <p class="muted">核对客户端类型（{{ agentSourceLabel(pairSource) }}）与默认级别（{{ agentDetailLabel(pairDetailLevel) }}）无误后，点击下方确认完成配对。</p>
          <div class="settings-actions">
            <button type="button" class="primary" :disabled="busy || pairRemainingSeconds <= 0" @click="confirmPairing">
              {{ busy ? "确认中…" : "确认完成配对" }}
            </button>
            <button type="button" class="ghost" @click="closePairWizard">取消</button>
          </div>
        </template>
      </div>
    </WsModal>

    <!-- Modal 2: Two-Step Revoke Confirmation -->
    <WsModal
      v-if="revokeModalOpen"
      title="确认吊销 Agent 授权"
      subtitle="吊销后该 Agent 令牌立即失效，所有活跃 MCP 会话将立刻断开。"
      @close="revokeModalOpen = false"
    >
      <div class="tax-kb-modal-form">
        <p v-if="revokeError" class="banner banner--error" role="alert">{{ revokeError }}</p>
        <p>确认要吊销 <strong>{{ revokeTargetLabel }}</strong> 的访问权限吗？此操作不可撤销，如需恢复须重新配对。</p>
        <div class="settings-actions">
          <button type="button" class="primary" :disabled="busy" @click="confirmRevoke">
            {{ busy ? "吊销中…" : "确认吊销" }}
          </button>
          <button type="button" class="ghost" @click="revokeModalOpen = false">取消</button>
        </div>
      </div>
    </WsModal>

    <!-- Modal 3: Adapter Dry-Run Diff Preview & Apply -->
    <WsModal
      v-if="adapterModalOpen && adapterPreview"
      :title="`${agentSourceLabel(adapterPreview.source)} 配置${adapterActions[adapterPreview.operation]}预演`"
      subtitle="请核对以下配置差异（纯文本预览）；确认后将自动备份原配置并原子写入。"
      :wide="true"
      @close="adapterModalOpen = false"
    >
      <div class="tax-kb-modal-form">
        <p v-if="adapterError" class="banner banner--error" role="alert">{{ adapterError }}</p>
        <div class="settings-title-line">
          <span class="tag">操作：{{ adapterActions[adapterPreview.operation] + " MCP 条目" }}</span>
          <span class="tag">配套 Skill：{{ adapterPreview.install_skill ? "同步处理" : "不改动" }}</span>
        </div>
        <div class="agent-diff-box" role="region" aria-label="配置变更差异">{{ adapterPreview.diff || "（配置无差异变更）" }}</div>
        <div class="settings-actions">
          <button type="button" class="primary" :disabled="adapterBusy" @click="confirmAdapterApply">
            {{ adapterBusy ? "写入中…" : "确认应用变更" }}
          </button>
          <button type="button" class="ghost" @click="adapterModalOpen = false">取消</button>
        </div>
      </div>
    </WsModal>

    <!-- Modal 4: Rule Editor -->
    <WsModal
      v-if="ruleModalOpen"
      :title="editingRuleIndex !== null ? '编辑授权规则' : '新增授权规则'"
      subtitle="保存前自动走预览与版本号 CAS 校验，防止并发覆盖。"
      @close="ruleModalOpen = false"
    >
      <div class="tax-kb-modal-form">
        <p v-if="ruleError" class="banner banner--error" role="alert">{{ ruleError }}</p>
        <div class="tax-kb-form-grid">
          <label class="field">
            <span>适用 Agent</span>
            <select v-model="ruleDraft.agent_id">
              <option value="*">全部 Agent（*）</option>
              <option v-for="agent in activeUnrevokedAgents" :key="agent.id" :value="agent.id">
                {{ agentSourceLabel(agent.source) }}（{{ shortAgentId(agent.id) }}）
              </option>
            </select>
          </label>
          <label class="field">
            <span>目标模块</span>
            <select v-model="ruleDraft.module">
              <option v-for="mod in AGENT_MODULE_OPTIONS" :key="mod.value" :value="mod.value">{{ mod.label }}</option>
            </select>
          </label>
          <label class="field">
            <span>授权动作</span>
            <select v-model="ruleDraft.action">
              <option v-for="act in AGENT_RULE_ACTIONS" :key="act.value" :value="act.value">{{ act.label }}</option>
            </select>
          </label>
          <label class="field">
            <span>最高脱敏级别</span>
            <select v-model="ruleDraft.detail_level">
              <option v-for="lvl in AGENT_DETAIL_LEVELS" :key="lvl.value" :value="lvl.value">{{ lvl.label }}</option>
            </select>
          </label>
          <label class="field">
            <span>公司范围</span>
            <select v-model="ruleDraft.company_id">
              <option value="*">全部公司（*）</option>
              <option v-for="co in companies.companies" :key="co.id" :value="co.id">{{ co.name }}</option>
            </select>
          </label>
          <label class="field">
            <span>所属期（* 或 YYYY-MM）</span>
            <input v-model="ruleDraft.period" type="text" placeholder="*">
          </label>
          <label class="field">
            <span>单次行数上限（1–200）</span>
            <input v-model.number="ruleDraft.max_rows" type="number" min="1" max="200">
          </label>
          <label class="field">
            <span>每日调用上限（1–100000）</span>
            <input v-model.number="ruleDraft.daily_calls" type="number" min="1" max="100000">
          </label>
        </div>
        <label class="field">
          <span>屏蔽字段（逗号分隔，可选）</span>
          <input v-model="ruleDraft.denied_fields_text" type="text" placeholder="例如：buyer_tax_id, bank_account">
        </label>
        <div class="settings-actions">
          <button type="button" class="primary" :disabled="busy" @click="saveRuleDraft">
            {{ busy ? "保存中…" : "保存授权规则" }}
          </button>
          <button type="button" class="ghost" @click="ruleModalOpen = false">取消</button>
        </div>
      </div>
    </WsModal>
  </section>
</template>
