import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { ApiError, request } from "../api/client";
import { errorText } from "../format";

export type AgentSource = "workbuddy" | "codex" | "claude";
export type AgentDetailLevel = "summary_only" | "redacted" | "full";
export type AgentRuleAction = "allow" | "ask" | "deny";
export type AgentGatewayStatus = "running" | "stopped" | "unavailable";
export type AgentAdapterState = "idle" | "pending" | "completed" | "rolled_back" | "recovery_required";
export type AgentApprovalChoice = "once" | "session" | "hour" | "always" | "deny" | "approve";

export interface AgentRecord {
  source: AgentSource;
  revoked: boolean;
  target_id: string;
  level: "L0";
  created_at: number;
}

export interface AgentRule {
  agent_id: string;
  target_id: string;
  company_id: string;
  period: string;
  module: string;
  detail_level: AgentDetailLevel;
  action: AgentRuleAction;
  denied_fields: string[];
  max_rows: number;
  daily_calls: number;
  expires_at: number | null;
}

export interface AgentsStatePayload {
  version: number;
  revision: number;
  agents: Record<string, AgentRecord>;
  rules: AgentRule[];
  status: AgentGatewayStatus;
}

export interface AgentPreviewPlan {
  action: "pair" | "rules" | "revoke";
  args: Record<string, unknown>;
  revision: number;
  preview_hash: string;
}

export interface AgentPairingTicket {
  pair_code: string;
  expires_in: number;
}

export interface AgentAdapterItem {
  source: AgentSource;
  detected: boolean;
  binding?: "missing" | "current" | "manual" | "outdated" | "external" | "conflict" | "invalid";
  transport: "stdio";
  state: AgentAdapterState;
}

export interface AgentAdapterPreview {
  source: AgentSource;
  operation: "install" | "refresh" | "remove";
  install_skill: boolean;
  revision: number;
  after_hash: string;
  preview_hash: string;
  diff: string;
}

export interface AgentAdapterApplyResult {
  ok: true;
  source: AgentSource;
  operation: "install" | "refresh" | "remove";
  config_hash: string;
  restart_client: boolean;
}

export interface AgentSimulateResult {
  action: AgentRuleAction;
  detail_level: AgentDetailLevel;
  denied_fields: string[];
  max_rows: number;
  daily_calls: number;
}

export interface AgentApprovalTask {
  task_id: string;
  task_type: "agent_approval" | "agent_tax_proposal" | string;
  status: string;
  requested_at?: string | null;
  completed_at?: string | null;
  detail: Record<string, unknown> & { proposal?: Record<string, unknown> };
}

export interface AgentActivityItem {
  seq: number;
  event_type: string;
  ts: string;
  payload: Record<string, unknown>;
}

export interface AgentActivityResponse {
  items: AgentActivityItem[];
  next_before_seq: number | null;
}

// Client priority follows docs/architecture/rules/AGENT_ACCESS.md:
// WorkBuddy -> Codex -> Claude Code.
export const AGENT_SOURCES: ReadonlyArray<{
  id: AgentSource;
  label: string;
  summary: string;
}> = [
  { id: "workbuddy", label: "WorkBuddy", summary: "优先适配客户端，通过本机 stdio 接入 L0 只读 MCP。" },
  { id: "codex", label: "ChatGPT/Codex", summary: "OpenAI ChatGPT / Codex 桌面端与 CLI，写入独立命名空间配置并自动备份。" },
  { id: "claude", label: "Claude Code", summary: "Anthropic Claude Code，写入独立 MCP 条目，不覆盖其他服务器配置。" },
];

export const AGENT_DETAIL_LEVELS: ReadonlyArray<{
  value: AgentDetailLevel;
  label: string;
  hint: string;
}> = [
  { value: "redacted", label: "脱敏视图（推荐）", hint: "默认推荐：对税号、账号、对手方等敏感字段做稳定脱敏占位，并允许税务知识库与办税日历查询。" },
  { value: "summary_only", label: "仅摘要", hint: "只返回统计与汇总结构，隐藏明细与身份信息。" },
  { value: "full", label: "完整只读", hint: "允许读取原始业务字段（仍严格只读，不可写入业务数据）。" },
];

export const AGENT_RULE_ACTIONS: ReadonlyArray<{
  value: AgentRuleAction;
  label: string;
}> = [
  { value: "allow", label: "允许" },
  { value: "ask", label: "每次询问" },
  { value: "deny", label: "拒绝" },
];

// Mirrors src/invoice_hub/mcp/tools.py::MODULES closed set + wildcard "*".
export const AGENT_MODULE_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "*", label: "全部模块（*）" },
  { value: "system", label: "系统健康（system）" },
  { value: "invoices", label: "发票与一致性（invoices）" },
  { value: "costs", label: "成本分析（costs）" },
  { value: "documents", label: "出入库单据（documents）" },
  { value: "dossier", label: "企业档案（dossier）" },
  { value: "bank", label: "银行版式试算（bank）" },
  { value: "bookkeeping", label: "做账与凭证（bookkeeping）" },
  { value: "monitor", label: "监控状态（monitor）" },
  { value: "events", label: "事件订阅（events）" },
  { value: "tasks", label: "任务状态（tasks）" },
  { value: "tax_kb", label: "税务知识库（tax_kb）" },
  { value: "tax", label: "企业税务画像（tax）" },
];

export function agentSourceLabel(source: string | undefined): string {
  const found = AGENT_SOURCES.find((item) => item.id === source);
  return found ? found.label : source || "未知客户端";
}

export function agentDetailLabel(level: string | undefined): string {
  const found = AGENT_DETAIL_LEVELS.find((item) => item.value === level);
  return found ? found.label : level || "--";
}

export function agentActionLabel(action: string | undefined): string {
  const found = AGENT_RULE_ACTIONS.find((item) => item.value === action);
  return found ? found.label : action || "--";
}

export function agentModuleLabel(moduleName: string | undefined): string {
  const found = AGENT_MODULE_OPTIONS.find((item) => item.value === moduleName);
  return found ? found.label : moduleName || "*";
}

export function agentGatewayStatusLabel(status: string | undefined): string {
  if (status === "running") return "运行中";
  if (status === "stopped") return "已停止";
  if (status === "unavailable") return "不可用";
  return "未知";
}

export function agentAdapterStateLabel(state: string | undefined): string {
  const labels: Record<string, string> = {
    idle: "尚未写入",
    pending: "存在未完成变更",
    completed: "已写入",
    rolled_back: "已回滚",
    recovery_required: "需要人工恢复",
  };
  return labels[String(state || "")] || state || "未知";
}

export function agentEventLabel(eventType: string): string {
  const labels: Record<string, string> = {
    "agent.session_opened": "会话建立",
    "agent.session_closed": "会话关闭",
    "agent.tool_called": "调用只读工具",
    "agent.prompt_requested": "发起人工询问",
    "agent.prompt_resolved": "完成人工审批",
  };
  return labels[eventType] || eventType;
}

export function agentChoiceLabel(choice: string | null | undefined): string {
  const labels: Record<string, string> = {
    once: "仅这一次",
    session: "本会话允许",
    hour: "允许 1 小时",
    always: "始终允许",
    approve: "批准并保存",
    deny: "已拒绝",
  };
  return choice ? labels[choice] || choice : "未确认";
}

export function formatAgentError(cause: unknown): string {
  const code = cause instanceof ApiError ? cause.code : "";
  const map: Record<string, string> = {
    STALE_REVISION: "Agent 配置或策略已被其他窗口更新，已自动刷新，请核对后重试。",
    AGENT_NOT_PAIRED: "该 Agent 未配对、已吊销或配对码已过期。",
    SCOPE_DENIED: "请求超出当前 L0 权限范围、目标目录或脱敏级别上限。",
    APPROVAL_TIMEOUT: "该审批已超时、已处理或已失效。",
    APPROVAL_DENIED: "该请求已被拒绝。",
    AGENT_LIMIT_EXCEEDED: "超出该 Agent 允许的行数上限或每日调用额度。",
    AGENT_BUSY: "当前活跃 Agent 会话或待处理审批已达上限，请稍后再试。",
    ADAPTER_ALREADY_CURRENT: "当前条目无需更新。若需更新配套 Skill，请勾选同步处理。",
    ADAPTER_ENTRY_CONFLICT: "同名条目或 Skill 已变化。已保留原文件，请先核对配置。",
    ADAPTER_CONFIG_INVALID: "无法安全解析配置文件，已停止修改。",
    ADAPTER_CONFLICT: "目标客户端配置文件在预览后已被外部修改，请重新预览。",
    ADAPTER_TARGET_UNSAFE: "目标客户端配置路径不安全（拒绝符号链接或受限位置）。",
    RECOVERY_REQUIRED: "该客户端存在未收束的配置变更，请先核查备份后再操作。",
    PAIR_CONFIRM_REQUIRED: "新增配对必须走一次性配对码确认流程。",
    INVALID_ARGUMENTS: "输入参数格式无效，请检查字段值与范围。",
    UNSAFE_AGENT_PATH: "本机私有 Agent 目录权限或路径校验未通过。",
    SERVICE_UNAVAILABLE: "本机 Agent 网关服务暂不可用。",
    TAX_KB_QUERY_PII: "内容命中企业敏感信息拦截规则，全局笔记禁止写入敏感业务数据。",
  };
  if (code && map[code]) return map[code];
  if (cause instanceof ApiError && cause.message && !cause.message.startsWith("请求失败")) {
    return cause.message;
  }
  return errorText(cause);
}

export const useAgentsStore = defineStore("agents", () => {
  const state = ref<AgentsStatePayload | null>(null);
  const stateLoading = ref(false);
  const stateError = ref("");

  const adapters = ref<AgentAdapterItem[]>([]);
  const adaptersLoading = ref(false);
  const adaptersError = ref("");

  const approvals = ref<AgentApprovalTask[]>([]);
  const approvalsLoading = ref(false);
  const approvalsError = ref("");
  const approvalsModalHidden = ref(false);
  // The tax page and global modal can show the same task. Reserve it before
  // the POST and keep it locked until a fresh list no longer contains it.
  const lockedApprovalIds = ref(new Set<string>());
  const resolvingId = ref("");

  const activity = ref<AgentActivityItem[]>([]);
  const activityNextBeforeSeq = ref<number | null>(null);
  const activityLoading = ref(false);
  const activityError = ref("");
  const activityOpen = ref(false);

  let stateGen = 0;
  let adaptersGen = 0;
  let approvalsGen = 0;
  let activityGen = 0;

  const activeAgents = computed(() =>
    Object.entries(state.value?.agents ?? {})
      .map(([id, record]) => ({ id, ...record }))
      .sort((a, b) => Number(a.revoked) - Number(b.revoked) || b.created_at - a.created_at),
  );

  // 同类客户端可重复配对。界面按配对时间区分，同秒再按稳定的顺序编号，授权仍使用原始 ID。
  function pairingLabel(id: string) {
    if (id === "*") return "全部 Agent";
    const record = state.value?.agents?.[id];
    if (!record) return "未识别的客户端";
    const peers = activeAgents.value.filter(a => a.source === record.source && a.created_at === record.created_at)
      .map(a => a.id).sort();
    const when = new Date(record.created_at * 1000).toLocaleString("zh-CN", { hour12: false });
    return agentSourceLabel(record.source) + " · " + when + " 配对" + (peers.length > 1 ? " · 第 " + (peers.indexOf(id)+1) + " 个" : "");
  }

  const activePairedCount = computed(() => activeAgents.value.filter((item) => !item.revoked).length);

  const pendingApprovals = computed(() =>
    approvals.value.filter((task) => ["pending_approval", "proposal_approving"].includes(task.status)),
  );

  const pendingApprovalCount = computed(() => pendingApprovals.value.length);

  async function loadState(silent = false): Promise<AgentsStatePayload | null> {
    const turn = ++stateGen;
    if (!silent) stateLoading.value = true;
    try {
      const payload = await request<AgentsStatePayload>("/api/v1/agents");
      if (turn !== stateGen) return null;
      state.value = payload;
      stateError.value = "";
      return payload;
    } catch (cause) {
      if (turn === stateGen && !silent) {
        stateError.value = formatAgentError(cause);
      }
      return null;
    } finally {
      if (turn === stateGen && !silent) stateLoading.value = false;
    }
  }

  async function loadAdapters(silent = false): Promise<AgentAdapterItem[]> {
    const turn = ++adaptersGen;
    if (!silent) adaptersLoading.value = true;
    try {
      const payload = await request<AgentAdapterItem[]>("/api/v1/agents/adapters");
      if (turn !== adaptersGen) return adapters.value;
      adapters.value = Array.isArray(payload) ? payload : [];
      adaptersError.value = "";
      return adapters.value;
    } catch (cause) {
      if (turn === adaptersGen && !silent) {
        adaptersError.value = formatAgentError(cause);
      }
      return adapters.value;
    } finally {
      if (turn === adaptersGen && !silent) adaptersLoading.value = false;
    }
  }

  async function loadApprovals(silent = true): Promise<AgentApprovalTask[]> {
    const turn = ++approvalsGen;
    if (!silent) approvalsLoading.value = true;
    try {
      const payload = await request<AgentApprovalTask[]>("/api/v1/agents/approvals");
      if (turn !== approvalsGen) return approvals.value;
      if (!Array.isArray(payload)) throw new ApiError("审批列表响应格式无效", 502);
      const list = payload;
      const activeIds = new Set(list.map((task) => task.task_id));
      const previousIds = new Set(pendingApprovals.value.map((task) => task.task_id));
      if (!activeIds.size || list.some((task) => !previousIds.has(task.task_id))) {
        approvalsModalHidden.value = false;
      }
      for (const id of lockedApprovalIds.value) {
        if (!activeIds.has(id)) lockedApprovalIds.value.delete(id);
      }
      approvals.value = list;
      approvalsError.value = "";
      return list;
    } catch (cause) {
      if (turn === approvalsGen && !silent) {
        approvalsError.value = formatAgentError(cause);
      }
      return approvals.value;
    } finally {
      if (turn === approvalsGen) approvalsLoading.value = false;
    }
  }

  async function getApproval(requestId: string): Promise<AgentApprovalTask> {
    const task = await request<AgentApprovalTask>(`/api/v1/agents/approvals/${encodeURIComponent(requestId)}`);
    if (task.task_id === requestId && task.status === "proposal_saved") {
      window.dispatchEvent(new Event("workspace:tax-kb-updated"));
    }
    return task;
  }

  function approvalDisabled(id: string): boolean {
    return Boolean(resolvingId.value) || lockedApprovalIds.value.has(id);
  }

  // Never auto-retry POST /resolve on ambiguous failures: check the same request_id
  // via read-only GET so a tax proposal or policy grant cannot be duplicated.
  async function resolveApproval(
    requestId: string,
    choice: AgentApprovalChoice,
  ): Promise<{ ok: true; response: Record<string, unknown> } | { ok: false; error: string; latest: AgentApprovalTask | null; unknown: boolean }> {
    if (approvalDisabled(requestId)) {
      return { ok: false, error: "该审批正在处理或等待回执，请刷新核对。", latest: null, unknown: true };
    }
    resolvingId.value = requestId;
    lockedApprovalIds.value.add(requestId);
    try {
      const response = await request<Record<string, unknown>>(
        `/api/v1/agents/approvals/${encodeURIComponent(requestId)}/resolve`,
        { method: "POST", body: { choice } },
      );
      if (response?.request_id !== requestId || response.choice !== choice) {
        throw new ApiError("审批回执不匹配，正在核对原请求。", 502);
      }
      await loadApprovals(true);
      if (choice === "approve") {
        window.dispatchEvent(new Event("workspace:tax-kb-updated"));
      }
      return { ok: true, response };
    } catch (cause) {
      const isDefiniteClientError = cause instanceof ApiError && cause.status >= 400 && cause.status < 500;
      let latest: AgentApprovalTask | null = null;
      try {
        latest = await getApproval(requestId);
      } catch {
        latest = null;
      }
      await loadApprovals(true);
      return {
        ok: false,
        error: formatAgentError(cause),
        latest,
        unknown: !isDefiniteClientError,
      };
    } finally {
      resolvingId.value = "";
    }
  }

  async function previewAction(
    action: "pair" | "rules" | "revoke",
    args: Record<string, unknown>,
  ): Promise<AgentPreviewPlan> {
    return await request<AgentPreviewPlan>("/api/v1/agents/preview", {
      method: "POST",
      body: { action, args },
    });
  }

  async function applyPlan(plan: AgentPreviewPlan): Promise<void> {
    await request("/api/v1/agents/apply", {
      method: "POST",
      body: plan,
    });
    await loadState(true);
  }

  async function beginPairing(plan: AgentPreviewPlan): Promise<AgentPairingTicket> {
    return await request<AgentPairingTicket>("/api/v1/agents/pairings", {
      method: "POST",
      body: plan,
    });
  }

  async function confirmPairing(pairCode: string): Promise<void> {
    await request("/api/v1/agents/pairings/confirm", {
      method: "POST",
      body: { pair_code: pairCode },
    });
    await loadState(true);
  }

  async function simulate(
    agentId: string,
    context: {
      target_id: string;
      company_id: string;
      period: string;
      module: string;
      detail_level: AgentDetailLevel;
    },
  ): Promise<AgentSimulateResult> {
    return await request<AgentSimulateResult>(
      `/api/v1/agents/${encodeURIComponent(agentId)}/simulate`,
      { method: "POST", body: context },
    );
  }

  async function previewAdapter(
    source: AgentSource,
    operation: "install" | "refresh" | "remove",
    installSkill: boolean,
  ): Promise<AgentAdapterPreview> {
    return await request<AgentAdapterPreview>("/api/v1/agents/adapters/preview", {
      method: "POST",
      body: { source, operation, install_skill: installSkill },
    });
  }

  async function applyAdapter(preview: AgentAdapterPreview): Promise<AgentAdapterApplyResult> {
    const result = await request<AgentAdapterApplyResult>("/api/v1/agents/adapters/apply", {
      method: "POST",
      body: preview,
    });
    await loadAdapters(true);
    return result;
  }

  async function loadActivity(reset = true): Promise<void> {
    const turn = ++activityGen;
    activityLoading.value = true;
    try {
      const params = new URLSearchParams({ limit: "50" });
      if (!reset && activityNextBeforeSeq.value !== null) {
        params.set("before_seq", String(activityNextBeforeSeq.value));
      }
      const payload = await request<AgentActivityResponse>(`/api/v1/agents/activity?${params.toString()}`);
      if (turn !== activityGen) return;
      const items = Array.isArray(payload.items) ? payload.items : [];
      activity.value = reset ? items : [...activity.value, ...items];
      activityNextBeforeSeq.value = typeof payload.next_before_seq === "number" ? payload.next_before_seq : null;
      activityError.value = "";
    } catch (cause) {
      if (turn === activityGen) {
        activityError.value = formatAgentError(cause);
      }
    } finally {
      if (turn === activityGen) activityLoading.value = false;
    }
  }

  function openActivity(): void {
    activityOpen.value = true;
    void loadActivity(true);
  }

  function closeActivity(): void {
    activityOpen.value = false;
  }

  function showApprovalsModal(): void {
    approvalsModalHidden.value = false;
    void loadApprovals(true);
  }

  function hideApprovalsModal(): void {
    approvalsModalHidden.value = true;
  }

  return {
    state,
    stateLoading,
    stateError,
    adapters,
    adaptersLoading,
    adaptersError,
    approvals,
    approvalsLoading,
    approvalsError,
    approvalsModalHidden,
    resolvingId,
    approvalDisabled,
    activity,
    activityNextBeforeSeq,
    activityLoading,
    activityError,
    activityOpen,
    activeAgents, pairingLabel,
    activePairedCount,
    pendingApprovals,
    pendingApprovalCount,
    loadState,
    loadAdapters,
    loadApprovals,
    getApproval,
    resolveApproval,
    previewAction,
    applyPlan,
    beginPairing,
    confirmPairing,
    simulate,
    previewAdapter,
    applyAdapter,
    loadActivity,
    openActivity,
    closeActivity,
    showApprovalsModal,
    hideApprovalsModal,
  };
});
