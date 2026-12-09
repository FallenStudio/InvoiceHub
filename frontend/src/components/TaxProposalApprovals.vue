<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { ApiError, request } from "../api/client";
import { errorText } from "../format";

type Proposal = {
  title?: string;
  note_id?: string;
  content_md?: string;
  doc_id?: string;
  doc_no?: string | null;
  insight?: Record<string, unknown>;
  [key: string]: unknown;
};

type TaxProposalTask = {
  task_id: string;
  task_type: string;
  status: string;
  requested_at?: string;
  detail: { tool?: string; proposal?: Proposal };
};

const tasks = ref<TaxProposalTask[]>([]);
const loading = ref(false);
const resolvingId = ref("");
const unknownId = ref("");
const error = ref("");
const notice = ref("");
let timer: ReturnType<typeof setInterval> | undefined;
let generation = 0;

async function load(silent = false): Promise<void> {
  const current = ++generation;
  if (!silent) loading.value = true;
  try {
    const result = await request<TaxProposalTask[]>("/api/v1/agents/approvals");
    if (!Array.isArray(result)) throw new ApiError("税务审批列表响应格式无效", 502);
    if (current !== generation) return;
    tasks.value = result.filter((task) => task.task_type === "agent_tax_proposal" &&
      ["pending_approval", "proposal_approving"].includes(task.status));
    if (!silent) error.value = "";
  } catch (cause) {
    if (!silent) error.value = cause instanceof ApiError ? cause.message : errorText(cause);
  } finally {
    if (current === generation && !silent) loading.value = false;
  }
}

function pretty(value: unknown): string {
  return JSON.stringify(value, null, 2) ?? "";
}

function proposalBody(task: TaxProposalTask): string {
  const proposal = task.detail.proposal;
  if (!proposal) return "提案内容不可用，请勿批准。";
  if (typeof proposal.content_md === "string") return proposal.content_md;
  if (proposal.insight) return pretty(proposal.insight);
  return pretty(proposal);
}

function statusLabel(status: string): string {
  return status === "proposal_approving" ? "正在核验并保存…" : "等待你审核";
}

async function checkUnknown(task: TaxProposalTask): Promise<void> {
  try {
    const latest = await request<TaxProposalTask>(`/api/v1/agents/approvals/${encodeURIComponent(task.task_id)}`);
    if (latest.status === "proposal_saved") notice.value = `提案 ${task.task_id} 已保存。`;
    else if (latest.status === "proposal_denied") notice.value = `提案 ${task.task_id} 已拒绝。`;
    else if (latest.status === "proposal_timeout") notice.value = `提案 ${task.task_id} 已超时，未写入。`;
    else if (latest.status === "approval_interrupted") notice.value = `提案 ${task.task_id} 的审批已中断，未自动写入。`;
    else notice.value = `提案 ${task.task_id} 状态为“${latest.status}”；为避免重复写入，本页面不会重发审批。`;
  } catch (cause) {
    notice.value = `暂时无法确认提案 ${task.task_id} 的结果；请稍后查询该任务，不要重复提交。`;
    error.value = cause instanceof ApiError ? cause.message : errorText(cause);
  } finally {
    await load(true);
  }
}

async function resolve(task: TaxProposalTask, choice: "approve" | "deny"): Promise<void> {
  if (resolvingId.value || unknownId.value === task.task_id || task.status !== "pending_approval") return;
  resolvingId.value = task.task_id;
  notice.value = "";
  error.value = "";
  try {
    await request(`/api/v1/agents/approvals/${encodeURIComponent(task.task_id)}/resolve`, {
      method: "POST", body: { choice },
    });
    notice.value = choice === "approve" ? "已批准；系统完成保存后将从待审批列表移除。" : "已拒绝，提案未写入。";
    await load(true);
  } catch (cause) {
    unknownId.value = task.task_id;
    notice.value = "审批请求结果不确定，正在查询同一任务回执；不会自动重发。";
    error.value = cause instanceof ApiError ? cause.message : errorText(cause);
    await checkUnknown(task);
  } finally {
    resolvingId.value = "";
  }
}

onMounted(() => {
  void load();
  timer = setInterval(() => void load(true), 5000);
});
onUnmounted(() => {
  generation++;
  if (timer) clearInterval(timer);
});
</script>

<template>
  <section class="tax-proposal-approvals" aria-labelledby="tax-proposal-approvals-title">
    <header class="tax-proposal-approvals__header">
      <div>
        <h3 id="tax-proposal-approvals-title">外部 Agent 税务提案</h3>
        <p class="muted">只显示待确认的法规解读与全局笔记。批准前不会写入；内容按纯文本预览。</p>
      </div>
      <button type="button" class="ghost" :disabled="loading" @click="load()">{{ loading ? "刷新中…" : "刷新审批" }}</button>
    </header>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
    <p v-if="notice" class="overview-notice" role="status">{{ notice }}</p>
    <p v-if="!tasks.length && !loading" class="muted">当前没有待确认的税务提案。</p>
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
        <button type="button" class="primary" :disabled="Boolean(resolvingId || unknownId)" @click="resolve(task, 'approve')">
          {{ resolvingId === task.task_id ? "提交中…" : "批准并保存" }}
        </button>
        <button type="button" class="ghost" :disabled="Boolean(resolvingId || unknownId)" @click="resolve(task, 'deny')">拒绝</button>
      </div>
      <p v-else class="overview-notice" role="status">审批处理中。此状态不会自动恢复为可批准。</p>
    </article>
  </section>
</template>
