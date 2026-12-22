<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import { copyTextToClipboard } from "../settingsHelpers";
import { AGENT_SOURCES, formatAgentError, useAgentsStore, type AgentSource } from "../stores/agents";

const props = defineProps<{ active: boolean; target: string }>();
const store = useAgentsStore();
const tasks = {
  health: ["连接自检", "检查服务与后台是否就绪。"],
  invoices: ["发票汇总", "按开票日期统计。价税合计只计金额有效、同票金额一致的发票。"],
  consistency: ["同票核对", "检查同一发票不同文件的字段差异。"],
  costs: ["成本同步检查", "查看成本来源、待处理、需复核和未解析的数量。"],
} as const;
const labels: Record<string, string> = {
  ok: "服务可用", ready: "服务就绪", background_ready: "后台就绪", total: "文件数", recognized: "已识别",
  needs_review: "待核对", duplicates: "重复文件", total_amount: "有效票价税合计（元）",
  total_amount_valid_count: "去重计价票数", total_amount_missing_count: "金额缺失", total_amount_conflict_count: "金额冲突",
  total_groups: "核对组数", consistent_groups: "一致", inconsistent_groups: "不一致", source_invoice_count: "来源票数",
  parsed_invoice_count: "已解析", pending_count: "待处理", review_count: "需复核", not_parsed_count: "未解析",
};
const task = ref<keyof typeof tasks>("health");
const source = ref<AgentSource>("workbuddy");
const month = ref("");
const period = computed(() => task.value === "invoices" ? month.value : "");
const agent = computed(() => store.activeAgents.find(a => a.source === source.value && !a.revoked && a.target_id === props.target));
const client = computed(() => AGENT_SOURCES.find(s => s.id === source.value)!);
const adapter = computed(() => store.adapters.find(s => s.source === source.value));
const blocked = computed(() => {
  if (store.state?.status !== "running") return "请先启动 InvoiceHub 本机网关。";
  if (!agent.value) return "请先为当前目录配对此客户端。";
  if (["recovery_required", "pending"].includes(adapter.value?.state ?? "")) return "请先核对客户端配置的未完成变更。";
  if (adapter.value?.binding === "missing") return "当前客户端缺少 InvoiceHub 条目。请先预览并配置，重启客户端后再生成指令。";
  if (adapter.value?.binding === "outdated") return "请先预览更新客户端配置并重启客户端。";
  if (["conflict", "external", "invalid"].includes(adapter.value?.binding ?? "")) return "请先核对客户端的 InvoiceHub 条目和当前运行环境。";
  if (period.value && !/^[1-9]\d{3}-(0[1-9]|1[0-2])$/.test(period.value)) return "请填写有效的开票月份。";
  return "";
});
type Receipt = { status: "waiting" | "running" | "completed" | "failed"; error_code?: string; summary?: Record<string, number|string|boolean|null> };
const rid = ref("");
const receipt = ref<Receipt>();
const busy = ref(false);
const note = ref("");
const error = ref("");
const tool = computed(() => "invoicehub.preset_" + task.value);
const prompt = ref("");
const launchNote = ref("");
const pending = computed(() => receipt.value?.status === "waiting" || receipt.value?.status === "running");
let generation = 0;
let timer: ReturnType<typeof setTimeout> | undefined;
function reset() {
  generation++;
  clearTimeout(timer);
  rid.value = prompt.value = launchNote.value = note.value = error.value = "";
  receipt.value = undefined;
  busy.value = false;
}
// A response from the previous target, task or pairing must not replace the current summary.
watch([source, task, period, () => props.target, () => agent.value?.id, blocked], reset, { flush: "sync" });
watch(() => props.active, active => {
  clearTimeout(timer);
  if (active && pending.value && !busy.value) void read();
});
onBeforeUnmount(reset);
function schedule() {
  clearTimeout(timer);
  if (props.active && pending.value) timer = setTimeout(read, 4000);
}
function explain(cause: unknown) {
  if (cause instanceof ApiError && cause.code === "PRESET_EXPIRED") return "回执已过期或服务已重启。请先查看活动审计。";
  if (cause instanceof ApiError && cause.code === "STALE_REVISION") return "授权已变化，旧回执不可用。";
  return formatAgentError(cause);
}
async function prepare() {
  if (busy.value || blocked.value || !agent.value || pending.value) return;
  reset();
  const turn = generation;
  busy.value = true;
  try {
    const result = await request<{ receipt_id: string; prompt: string }>("/api/v1/agents/presets/prepare", {
      method: "POST", body: { agent_id: agent.value.id, tool: tool.value, period: period.value },
    });
    if (turn !== generation) return;
    if (!/^[a-f0-9]{32}$/.test(result.receipt_id) || !result.prompt?.includes(result.receipt_id)) throw new Error("无效回执");
    rid.value = result.receipt_id;
    prompt.value = result.prompt;
    receipt.value = { status: "waiting" };
    schedule();
  } catch (cause) {
    if (turn === generation) error.value = explain(cause);
  } finally {
    if (turn === generation) busy.value = false;
  }
}
async function read() {
  if (!pending.value || !rid.value || busy.value) return;
  clearTimeout(timer);
  const turn = generation;
  busy.value = true;
  error.value = "";
  try {
    const result = await request<Receipt>("/api/v1/agents/presets/receipt", { method: "POST", body: { receipt_id: rid.value } });
    if (turn !== generation) return;
    if (!["waiting","running","completed","failed"].includes(result.status) || (result.status === "completed" && !result.summary)) {
      throw new Error("回执格式不可用");
    }
    receipt.value = result;
    schedule();
  } catch (cause) {
    if (turn !== generation) return;
    // Keep a manual query available after transport failures. Never resend the task.
    if (cause instanceof ApiError && ["PRESET_EXPIRED", "STALE_REVISION", "SCOPE_DENIED"].includes(cause.code)) {
      receipt.value = undefined;
      rid.value = "";
    }
    error.value = explain(cause) + " 本页已停止自动查询，请勿重复发送。";
  } finally {
    if (turn === generation) busy.value = false;
  }
}
const promptArea = ref<HTMLTextAreaElement>();
async function copy() {
  const turn = generation;
  try {
    await copyTextToClipboard(prompt.value);
    if (turn === generation) note.value = "指令已复制。输入框为空时再粘贴，核对后只发送一次。";
  } catch {
    if (turn !== generation) return;
    promptArea.value?.select();
    note.value = "自动复制失败，请手动复制下方指令。";
  }
}

async function launch() {
  if (launchNote.value || receipt.value?.status !== "waiting" || !rid.value) return;
  const turn = generation;
  const label = client.value.label;
  // Clipboard access needs the click. An OS timeout can still produce a window,
  // so leave only copy and receipt checks available after this single request.
  launchNote.value = "正在请求系统打开客户端…";
  void copy();
  const unknown = "无法确认系统是否已打开客户端。请先检查已有窗口，避免重复发送。";
  try {
    const result = await request<{ launch_status: string }>("/api/v1/agents/presets/launch", {
      method: "POST", body: { receipt_id: rid.value },
    });
    if (turn !== generation) return;
    if (result.launch_status === "submitted") {
      launchNote.value = "系统已接受打开请求。若没有弹出窗口，请手动打开 " + label + "。";
    } else if (result.launch_status === "disabled") {
      launchNote.value = "当前环境已停用自动打开，请手动打开 " + label + "。";
    } else if (result.launch_status === "unavailable") {
      launchNote.value = "系统未能打开 " + label + "，请检查安装情况并手动打开。";
    } else {
      launchNote.value = unknown;
    }
  } catch (cause) {
    if (turn !== generation) return;
    launchNote.value = cause instanceof ApiError && cause.status === 403
      ? "本机服务拒绝了打开请求。请检查页面来源和当前配对。"
      : cause instanceof ApiError && [409, 410].includes(cause.status)
        ? "当前指令已使用或过期，请先查询回执。" : unknown;
  }
}
</script>

<template>
  <article class="settings-card preset-tasks" aria-label="预制任务">
    <div class="settings-card__head"><div>
      <h4>预制任务</h4>
      <p>在已配置的客户端输入“用 InvoiceHub 做发票汇总”，或在这里生成带回执的指令。首次配置后请重启客户端。</p>
    </div></div>
    <div class="settings-form-grid">
      <label class="field"><span>使用客户端</span>
        <select v-model="source" aria-label="使用客户端"><option v-for="item in AGENT_SOURCES" :key="item.id" :value="item.id">{{ item.label }}</option></select>
      </label>
      <label class="field"><span>任务</span>
        <select v-model="task" aria-label="预制任务类型"><option v-for="(info, key) in tasks" :key="key" :value="key">{{ info[0] }}</option></select>
      </label>
      <label v-if="task === 'invoices'" class="field"><span>开票月份（留空为全部）</span>
        <input v-model="month" type="month" aria-label="开票月份">
      </label>
    </div>
    <p class="muted">{{ tasks[task][1] }}</p>
    <p v-if="blocked" class="overview-notice">{{ blocked }}</p>
    <p v-else-if="!adapter?.detected" class="overview-notice">未检测到默认配置文件。请先在上方配置 InvoiceHub，或确认已手动接入。</p>
    <div class="ws-row-actions">
      <button v-if="!pending" type="button" class="primary" :disabled="!!blocked || busy" @click="prepare">生成任务指令</button>
      <template v-if="receipt?.status === 'waiting'">
        <button type="button" class="primary" @click="copy()">复制任务指令</button>
        <button type="button" class="ghost" :disabled="!!launchNote" @click="launch">复制并打开 {{ client.label }}</button>
      </template>
      <button v-if="pending" type="button" class="ghost" :disabled="busy" @click="read">查询回执</button>
      <button v-if="pending" type="button" class="ghost" @click="reset">停止查看</button>
    </div>
    <div v-if="receipt?.status === 'waiting'">
      <p>{{ source === 'workbuddy' ? '请在 WorkBuddy 中粘贴指令并确认发送。' : '客户端支持时会预填指令，请核对后确认发送。' }}回执有效 15 分钟。发送后，摘要会交给所选客户端及其模型。</p>
      <p v-if="launchNote" class="overview-notice" role="status">{{ launchNote }}</p>
      <p v-if="note" class="overview-notice" role="status">{{ note }}</p>
      <details>
        <summary>客户端提示找不到工具？</summary>
        <p>若出现 TOOL_NOT_FOUND，请检查 InvoiceHub 条目并重启客户端，再新建会话。更新后仍看不到工具时，请刷新客户端的 MCP 工具列表。服务重启后原回执失效，请先查看活动审计。</p>
      </details>
      <details v-if="source === 'claude'">
        <summary>Claude Code 已打开却没有回执？</summary>
        <p>先确认发送，再查看客户端报错。若提示 HUB_ACCESS_DENIED，启动环境拒绝了本机网关连接，页面无法收到这次调用。请核对启动器的本机通道权限。若提示 HUB_NOT_RUNNING，请检查 InvoiceHub 是否运行，并核对配置后重启客户端。</p>
      </details>
      <textarea ref="promptArea" readonly rows="3" aria-label="任务指令" :value="prompt" />
    </div>
    <p v-if="pending" class="muted">{{ receipt?.status === "running" ? "客户端已调用，等待网关返回或审批。" : "等待客户端调用。" }}切换任务或停止查看不会取消已发出的指令。</p>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
    <p v-if="receipt?.status === 'failed'" role="alert">任务未完成 · {{ receipt.error_code }}{{ receipt.error_code === 'PROJECTION_NOT_READY' ? '，请先在 InvoiceHub 完成汇总。' : '' }}</p>
    <div v-if="receipt?.status === 'completed'" role="status">
      <strong>已收到网关摘要</strong>
      <p class="muted">{{ client.label }} · {{ tasks[task][0] }}{{ period ? " · " + period : "" }} · 仅限本次查询</p>
      <div class="preset-results">
        <div v-for="(value, key) in receipt.summary" :key="key">
          <span class="muted">{{ labels[key] ?? key }}</span>
          <strong>{{ value === null ? "未知" : typeof value === "boolean" ? (value ? "是" : "否") : value }}</strong>
        </div>
      </div>
    </div>
  </article>
</template>

<style scoped>
.preset-tasks textarea { width:100%; box-sizing:border-box; resize:vertical; font:inherit; overflow-wrap:anywhere; }
.preset-tasks .field { min-width:0; }
.preset-tasks select, .preset-tasks input { max-width:100%; }
.preset-results { display:grid; gap:10px; margin-top:12px; grid-template-columns:repeat(auto-fit,minmax(min(155px,100%),1fr)); }
.preset-results > div { display:grid; padding:10px; background:var(--surface-2); border:1px solid var(--line); border-radius:10px; overflow-wrap:anywhere; }
.preset-results strong { font-variant-numeric:tabular-nums; font-size:16px; }
</style>
