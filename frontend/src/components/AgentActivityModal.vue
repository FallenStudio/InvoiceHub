<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  agentChoiceLabel,
  agentDetailLabel,
  agentEventLabel,
  agentSourceLabel,
  shortAgentId,
  useAgentsStore,
  type AgentActivityItem,
} from "../stores/agents";
import WsModal from "./WsModal.vue";

// Paginated Agent Activity Audit Drawer/Modal (AGENT-02 / N1-2).
// Consumes GET /api/v1/agents/activity?limit=50&before_seq=...
// Strictly displays metadata only (event type, tool name, field names, detail_level, duration, status).
const store = useAgentsStore();
const emit = defineEmits<{ openSettings: [] }>();

const filterType = ref<"all" | "tools" | "prompts" | "sessions">("all");

const filteredItems = computed(() => {
  const list = store.activity;
  if (filterType.value === "tools") return list.filter((item) => item.event_type === "agent.tool_called");
  if (filterType.value === "prompts") {
    return list.filter((item) => item.event_type === "agent.prompt_requested" || item.event_type === "agent.prompt_resolved");
  }
  if (filterType.value === "sessions") {
    return list.filter((item) => item.event_type === "agent.session_opened" || item.event_type === "agent.session_closed");
  }
  return list;
});

watch(
  () => store.activityOpen,
  (open) => {
    if (open && !store.state) {
      void store.loadState(true);
    }
  },
);

function agentDisplay(item: AgentActivityItem): string {
  const aid = String(item.payload?.agent_id ?? "");
  const record = aid ? store.state?.agents?.[aid] : undefined;
  if (record) return `${agentSourceLabel(record.source)}（${shortAgentId(aid)}）`;
  return shortAgentId(aid);
}

function argumentFieldsText(item: AgentActivityItem): string {
  const summary = item.payload?.argument_summary as { fields?: unknown } | undefined;
  if (!summary || !Array.isArray(summary.fields) || !summary.fields.length) return "--";
  return summary.fields.map((field) => String(field)).join(", ");
}

function statusTone(statusCode: unknown): string {
  const text = String(statusCode ?? "").toUpperCase();
  if (!text) return "";
  if (text === "OK" || text === "APPROVED" || text === "PROPOSAL_RESOLVED") return "pill-ok";
  if (text.includes("DENIED") || text.includes("TIMEOUT") || text.includes("EXCEEDED")) return "pill-danger";
  return "pill-warn";
}
</script>

<template>
  <WsModal
    v-if="store.activityOpen"
    title="Agent 活动与审计记录"
    subtitle="仅记录会话、调用工具名、参数字段名、脱敏级别、耗时与审批结果，绝不保存原始发票或业务正文。"
    :wide="true"
    @close="store.closeActivity()"
  >
    <div class="agent-activity-shell">
      <div class="agent-activity-toolbar">
        <div class="period-segment" role="group" aria-label="按事件类型筛选活动">
          <button type="button" :aria-pressed="filterType === 'all'" @click="filterType = 'all'">全部</button>
          <button type="button" :aria-pressed="filterType === 'tools'" @click="filterType = 'tools'">工具调用</button>
          <button type="button" :aria-pressed="filterType === 'prompts'" @click="filterType = 'prompts'">询问与审批</button>
          <button type="button" :aria-pressed="filterType === 'sessions'" @click="filterType = 'sessions'">会话启停</button>
        </div>
        <div class="ws-row-actions">
          <button type="button" class="ghost" @click="emit('openSettings')">管理配对与规则</button>
          <button type="button" class="ghost" :disabled="store.activityLoading" @click="store.loadActivity(true)">
            {{ store.activityLoading ? "刷新中…" : "刷新记录" }}
          </button>
        </div>
      </div>

      <p v-if="store.activityError" class="banner banner--error" role="alert">{{ store.activityError }}</p>

      <div v-if="!filteredItems.length && !store.activityLoading" class="agent-empty-box">
        <p class="muted">当前筛选条件下暂无 Agent 活动记录。</p>
      </div>

      <div v-else class="ws-table-scroll">
        <table class="tax-kb-sources-table" aria-label="Agent 活动审计列表">
          <thead>
            <tr>
              <th>时间 / 序号</th>
              <th>事件</th>
              <th>Agent</th>
              <th>工具与参数字段</th>
              <th>脱敏与耗时</th>
              <th>状态 / 审批结果</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in filteredItems" :key="item.seq">
              <td>
                <div>{{ item.ts || "--" }}</div>
                <small class="muted">#{{ item.seq }}</small>
              </td>
              <td><span class="tag">{{ agentEventLabel(item.event_type) }}</span></td>
              <td>{{ agentDisplay(item) }}</td>
              <td>
                <div>{{ String(item.payload?.tool || "--") }}</div>
                <small v-if="argumentFieldsText(item) !== '--'" class="muted">字段：{{ argumentFieldsText(item) }}</small>
              </td>
              <td>
                <div>{{ item.payload?.detail_level ? agentDetailLabel(String(item.payload.detail_level)) : "--" }}</div>
                <small v-if="typeof item.payload?.duration_ms === 'number'" class="muted">{{ item.payload.duration_ms }} ms</small>
              </td>
              <td>
                <span v-if="item.payload?.status_code" class="tag" :class="statusTone(item.payload.status_code)">
                  {{ String(item.payload.status_code) }}
                </span>
                <small v-if="item.payload?.choice" class="muted"> · {{ agentChoiceLabel(String(item.payload.choice)) }}</small>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="agent-activity-foot">
        <span class="muted">已加载 {{ store.activity.length }} 条记录</span>
        <button
          v-if="store.activityNextBeforeSeq !== null"
          type="button"
          class="ghost"
          :disabled="store.activityLoading"
          @click="store.loadActivity(false)"
        >
          {{ store.activityLoading ? "加载中…" : "加载更早记录" }}
        </button>
      </div>
    </div>
  </WsModal>
</template>
