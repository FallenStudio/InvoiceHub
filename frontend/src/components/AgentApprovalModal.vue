<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  agentDetailLabel,
  agentModuleLabel,
  agentSourceLabel,
  shortAgentId,
  useAgentsStore,
  type AgentApprovalChoice,
  type AgentApprovalTask,
} from "../stores/agents";
import { toast } from "../toast";
import WsModal from "./WsModal.vue";

// Global Ask-Card & Tax Proposal Approval Modal (AGENT-01 / TAX-02 / N1-2).
// Mounted in App.vue and woken in real time via SSE (agent.prompt_requested / resolved).
// Strictly renders external Agent proposals as plain text (zero v-html) and NEVER
// auto-retries POST /resolve on ambiguous failures (performs read-only GET recheck instead).
const store = useAgentsStore();

const currentIndex = ref(0);
const feedbackId = ref("");
const feedbackError = ref("");
const feedbackNotice = ref("");
const nowMs = ref(Date.now());
let tickTimer: ReturnType<typeof setInterval> | undefined;

const queue = computed(() => store.pendingApprovals);
const isOpen = computed(() => queue.value.length > 0 && !store.approvalsModalHidden);

const currentTask = computed<AgentApprovalTask | null>(() => {
  if (!queue.value.length) return null;
  const idx = Math.min(Math.max(0, currentIndex.value), queue.value.length - 1);
  return queue.value[idx] ?? null;
});

watch(
  () => queue.value.length,
  (len) => {
    if (currentIndex.value >= len) currentIndex.value = Math.max(0, len - 1);
    if (!len) {
      feedbackError.value = "";
      feedbackNotice.value = "";
    }
  },
);

const isTaxProposal = computed(() => currentTask.value?.task_type === "agent_tax_proposal");

const modalTitle = computed(() =>
  isTaxProposal.value ? "外部 Agent 税务提案审批" : "外部 Agent 权限询问",
);

const modalSubtitle = computed(() =>
  isTaxProposal.value
    ? "外部 Agent 建议保存法规解读或全局笔记；点击批准前不会写入任何文件，内容按纯文本预览。"
    : "外部 Agent 正在申请读取以下范围的只读数据，请选择授权时效或拒绝（10 分钟无操作自动超时）。",
);

const remainingSeconds = computed(() => {
  const requestedAt = currentTask.value?.requested_at;
  if (!requestedAt) return null;
  const parsed = Date.parse(requestedAt);
  if (!Number.isFinite(parsed)) return null;
  return Math.max(0, Math.floor((parsed + 600_000 - nowMs.value) / 1000));
});

function formatRemaining(seconds: number | null): string {
  if (seconds === null) return "10 分钟内有效";
  if (seconds <= 0) return "即将超时";
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `剩余 ${m}:${String(s).padStart(2, "0")}`;
}

function agentLabel(task: AgentApprovalTask): string {
  const aid = String(task.detail?.agent_id ?? "");
  const record = aid ? store.state?.agents?.[aid] : undefined;
  if (record) return `${agentSourceLabel(record.source)}（${shortAgentId(aid)}）`;
  return aid ? shortAgentId(aid) : "已配对 Agent";
}

function proposalText(task: AgentApprovalTask): string {
  const proposal = task.detail?.proposal as Record<string, unknown> | undefined;
  if (!proposal) return "提案内容不可用，请勿批准。";
  if (typeof proposal.content_md === "string") return proposal.content_md;
  if (proposal.insight) return JSON.stringify(proposal.insight, null, 2) ?? "";
  return JSON.stringify(proposal, null, 2) ?? "";
}

function proposalTitle(task: AgentApprovalTask): string {
  const proposal = task.detail?.proposal as Record<string, unknown> | undefined;
  return String(proposal?.title || proposal?.note_id || proposal?.doc_no || "税务解读提案");
}

function statusSentence(status: string): string {
  const map: Record<string, string> = {
    approved: "该授权请求已生效。",
    proposal_saved: "该税务提案已保存。",
    proposal_denied: "该税务提案已拒绝，未写入。",
    proposal_timeout: "该税务提案已超时，未写入。",
    approval_interrupted: "该审批因进程中断已终止，系统不会自动重放写入。",
    approval_denied: "该授权请求已被拒绝。",
    approval_timeout: "该授权请求已超时。",
  };
  return map[status] || `任务当前状态为「${status}」；为避免重复执行，不会自动重发审批。`;
}

async function submitChoice(choice: AgentApprovalChoice): Promise<void> {
  const task = currentTask.value;
  if (!task || store.approvalDisabled(task.task_id) || task.status !== "pending_approval") {
    return;
  }
  feedbackId.value = task.task_id;
  feedbackError.value = "";
  feedbackNotice.value = "";
  const result = await store.resolveApproval(task.task_id, choice);

  if (result.ok) {
    const labelMap: Record<AgentApprovalChoice, string> = {
      once: "已放行本次读取",
      session: "已在本会话内允许",
      hour: "已授予 1 小时临时只读权限",
      always: "已写入长期只读规则",
      approve: "已批准并保存税务提案",
      deny: "已拒绝该请求",
    };
    toast(labelMap[choice]);
    feedbackNotice.value = labelMap[choice];
    return;
  }

  // Ambiguous / error outcome: lock this request_id and surface the verified read-only GET result.
  feedbackError.value = result.error;
  if (result.latest) {
    feedbackNotice.value = statusSentence(result.latest.status);
  } else {
    feedbackNotice.value = "请求结果暂时无法确认；为防止重复授权或重复写入，已锁定按钮且不会自动重发，请稍后刷新核对。";
  }
}

onMounted(() => {
  tickTimer = setInterval(() => {
    if (isOpen.value) nowMs.value = Date.now();
  }, 1000);
});

onBeforeUnmount(() => {
  if (tickTimer) clearInterval(tickTimer);
});
</script>

<template>
  <WsModal
    v-if="isOpen && currentTask"
    :title="modalTitle"
    :subtitle="modalSubtitle"
    :escape="false"
    @close="store.hideApprovalsModal()"
  >
    <template #head>
      <div class="agent-ask-head-meta">
        <span v-if="queue.length > 1" class="tag">待处理 {{ currentIndex + 1 }} / {{ queue.length }}</span>
        <span class="tag pill-warn">{{ formatRemaining(remainingSeconds) }}</span>
      </div>
    </template>

    <div class="agent-ask-body">
      <p v-if="feedbackId === currentTask.task_id && feedbackError" class="banner banner--error" role="alert">{{ feedbackError }}</p>
      <p v-if="feedbackId === currentTask.task_id && feedbackNotice" class="overview-notice" role="status">{{ feedbackNotice }}</p>

      <div v-if="queue.length > 1" class="agent-ask-nav">
        <button type="button" class="ghost" :disabled="currentIndex <= 0" @click="currentIndex -= 1">上一条</button>
        <button type="button" class="ghost" :disabled="currentIndex >= queue.length - 1" @click="currentIndex += 1">下一条</button>
      </div>

      <!-- Kind 1: L0 Scope Ask-Card -->
      <template v-if="!isTaxProposal">
        <div class="agent-ask-grid">
          <div>
            <span class="muted">发起客户端</span>
            <strong>{{ agentLabel(currentTask) }}</strong>
          </div>
          <div>
            <span class="muted">调用工具</span>
            <strong>{{ String(currentTask.detail?.tool || "--") }}</strong>
          </div>
          <div>
            <span class="muted">目标模块</span>
            <strong>{{ agentModuleLabel(String(currentTask.detail?.module || "*")) }}</strong>
          </div>
          <div>
            <span class="muted">数据脱敏级别</span>
            <strong>{{ agentDetailLabel(String(currentTask.detail?.detail_level || "redacted")) }}</strong>
          </div>
          <div>
            <span class="muted">公司范围</span>
            <strong>{{ String(currentTask.detail?.company_id || "当前活动目录") }}</strong>
          </div>
          <div>
            <span class="muted">所属期</span>
            <strong>{{ String(currentTask.detail?.period || "不限期间") }}</strong>
          </div>
        </div>

        <div class="agent-ask-choices" role="group" aria-label="授权选择">
          <button
            type="button"
            class="primary"
            :disabled="store.approvalDisabled(currentTask.task_id)"
            @click="submitChoice('once')"
          >仅这一次</button>
          <button
            type="button"
            class="ghost"
            :disabled="store.approvalDisabled(currentTask.task_id)"
            @click="submitChoice('session')"
          >本会话允许</button>
          <button
            type="button"
            class="ghost"
            :disabled="store.approvalDisabled(currentTask.task_id)"
            @click="submitChoice('hour')"
          >允许 1 小时</button>
          <button
            type="button"
            class="ghost"
            :disabled="store.approvalDisabled(currentTask.task_id)"
            @click="submitChoice('always')"
          >始终允许</button>
          <button
            type="button"
            class="ghost agent-deny-btn"
            :disabled="store.approvalDisabled(currentTask.task_id)"
            @click="submitChoice('deny')"
          >拒绝</button>
        </div>
      </template>

      <!-- Kind 2: Tax MCP Proposal Approval -->
      <template v-else>
        <div class="agent-ask-grid">
          <div>
            <span class="muted">提案标题</span>
            <strong>{{ proposalTitle(currentTask) }}</strong>
          </div>
          <div>
            <span class="muted">调用工具</span>
            <strong>{{ String(currentTask.detail?.tool || "--") }}</strong>
          </div>
          <div>
            <span class="muted">发起客户端</span>
            <strong>{{ agentLabel(currentTask) }}</strong>
          </div>
          <div>
            <span class="muted">当前状态</span>
            <strong>{{ currentTask.status === "proposal_approving" ? "正在核验并保存…" : "等待人工审批" }}</strong>
          </div>
        </div>

        <div class="agent-diff-box" role="region" aria-label="税务提案纯文本预览">{{ proposalText(currentTask) }}</div>

        <div v-if="currentTask.status === 'pending_approval'" class="agent-ask-choices" role="group" aria-label="税务提案审批选择">
          <button
            type="button"
            class="primary"
            :disabled="store.approvalDisabled(currentTask.task_id)"
            @click="submitChoice('approve')"
          >{{ store.resolvingId === currentTask.task_id ? "提交中…" : "批准并保存" }}</button>
          <button
            type="button"
            class="ghost agent-deny-btn"
            :disabled="store.approvalDisabled(currentTask.task_id)"
            @click="submitChoice('deny')"
          >拒绝</button>
        </div>
        <p v-else class="overview-notice" role="status">提案正在核验保存中，此状态不会自动回退为可重复批准。</p>
      </template>

      <div class="agent-ask-foot">
        <span class="muted">可先关闭窗口稍后从左侧 Agent 入口重新打开，不会丢失待审批请求。</span>
        <button type="button" class="link" @click="store.hideApprovalsModal()">暂缓收起</button>
      </div>
    </div>
  </WsModal>
</template>
