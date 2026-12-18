<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useAgentsStore, type AgentApprovalTask } from "../stores/agents";

const store = useAgentsStore();
const tasks = computed(() => store.pendingApprovals.filter((task) => task.task_type === "agent_tax_proposal"));
const error = ref("");
const notice = ref("");
let timer: ReturnType<typeof setInterval> | undefined;

function pretty(value: unknown): string {
  return JSON.stringify(value, null, 2) ?? "";
}

function proposalBody(task: AgentApprovalTask): string {
  const proposal = task.detail.proposal as Record<string, unknown> | undefined;
  if (!proposal) return "提案内容不可用，请勿批准。";
  if (typeof proposal.content_md === "string") return proposal.content_md;
  if (proposal.insight) return pretty(proposal.insight);
  return pretty(proposal);
}

function statusLabel(status: string): string {
  return status === "proposal_approving" ? "正在核验并保存…" : "等待你审核";
}

async function resolve(task: AgentApprovalTask, choice: "approve" | "deny"): Promise<void> {
  if (store.approvalDisabled(task.task_id) || task.status !== "pending_approval") return;
  notice.value = "";
  error.value = "";
  const result = await store.resolveApproval(task.task_id, choice);
  if (result.ok) {
    notice.value = choice === "approve" ? "已批准并保存税务提案。" : "已拒绝，提案未写入。";
    return;
  }
  error.value = result.error;
  const status = result.latest?.status;
  if (status === "proposal_saved") notice.value = "已确认提案已保存。";
  else if (status === "proposal_denied") notice.value = "已确认提案已拒绝。";
  else if (status === "proposal_timeout") notice.value = "提案已超时，未写入。";
  else if (status === "approval_interrupted") notice.value = "审批已中断，未自动写入。";
  else notice.value = "审批结果尚未确认，请刷新核对。系统不会重复提交。";
}

onMounted(() => {
  void store.loadApprovals(false);
  timer = setInterval(() => void store.loadApprovals(true), 5000);
});
onUnmounted(() => {
  if (timer) clearInterval(timer);
});
</script>

<template>
  <section
    class="tax-proposal-approvals"
    :class="{ 'tax-proposal-approvals--empty': !tasks.length && !error && !store.approvalsError && !notice }"
    aria-labelledby="tax-proposal-approvals-title"
  >
    <header class="tax-proposal-approvals__header">
      <div>
        <h3 id="tax-proposal-approvals-title">外部 Agent 税务提案</h3>
        <p v-if="tasks.length || error || store.approvalsError || notice" class="muted">只显示待确认的法规解读与全局笔记。批准前不会写入；内容按纯文本预览。</p>
        <p v-else-if="!store.approvalsLoading" class="muted">当前没有待确认的税务提案（批准前不会自动写入）。</p>
      </div>
      <button type="button" class="ghost" :disabled="store.approvalsLoading" @click="store.loadApprovals(false)">{{ store.approvalsLoading ? "刷新中…" : "刷新审批" }}</button>
    </header>
    <p v-if="error || store.approvalsError" class="banner banner--error" role="alert">{{ error || store.approvalsError }}</p>
    <p v-if="notice" class="overview-notice" role="status">{{ notice }}</p>
    <article v-for="task in tasks" :key="task.task_id" class="tax-proposal-card">
      <header class="tax-proposal-card__header">
        <div>
          <strong>{{ task.detail.proposal?.title || task.detail.proposal?.note_id || task.detail.proposal?.doc_no || "税务解读提案" }}</strong>
          <p class="muted">{{ task.detail.tool }} · {{ statusLabel(task.status) }}</p>
        </div>
        <code>{{ task.task_id }}</code>
      </header>
      <p v-if="task.detail.proposal?.doc_no" class="muted">关联法规：{{ task.detail.proposal.doc_no }}</p>
      <details class="tax-proposal-card__preview">
        <summary>展开查看完整提案（纯文本）</summary>
        <pre>{{ proposalBody(task) }}</pre>
      </details>
      <div v-if="task.status === 'pending_approval'" class="actions">
        <button type="button" class="primary" :disabled="store.approvalDisabled(task.task_id)" @click="resolve(task, 'approve')">
          {{ store.resolvingId === task.task_id ? "提交中…" : "批准并保存" }}
        </button>
        <button type="button" class="ghost" :disabled="store.approvalDisabled(task.task_id)" @click="resolve(task, 'deny')">拒绝</button>
      </div>
      <p v-else class="overview-notice" role="status">审批处理中。此状态不会自动恢复为可批准。</p>
    </article>
  </section>
</template>
