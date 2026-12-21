<script setup lang="ts">
import { computed, ref } from "vue";
import VoucherHistory from "./VoucherHistory.vue";
import WsModal from "./WsModal.vue";

interface Difference { field: string; before: string; after: string }
export interface Review {
  flag: string; reason: string; modified: boolean; correction: "" | "open" | "closed"; result: string;
  event_count?: number;
  events: {action: string; time: string; note: string; changes: Difference[]}[];
  auto_changes: Difference[]; undo_changes: Difference[]; can_undo: boolean;
  exported?: {available?: boolean; changed?: boolean; file: string; number: string; month: string; exported_at: string; changes?: Difference[]};
}
const titles = {
  flag: "标记问题", resolve: "解除标记", note: "补充备注", correct: "登记更正", finish: "记录更正结果",
  history: "修改历史", undo: "撤销上次修改", reset: "恢复自动生成值",
};
export type Action = keyof typeof titles;
export interface Command {
  action: Action | "restore"; note: string; category?: string;
  version?: {file: string; revision: string; history: boolean; confirm: boolean};
}
const props = defineProps<{
  historyUrl: string; review: Review; action: Action; title: string; saving: boolean; error: string; locked: boolean;
}>();
const emit = defineEmits<{ close: []; submit: [command: Command] }>();
const note = ref("");
const category = ref(props.review.flag || "原始资料");
const restoring = computed(() => props.action === "undo" || props.action === "reset");
const reason = computed(() => ({
  flag: "问题说明", resolve: "核对结果", correct: "更正原因", finish: "人工处理结果", note: "备注内容",
  undo: "撤销说明（选填）", reset: "恢复说明（选填）", history: "",
})[props.action]);
const comparisons = computed(() => {
  const result = [];
  if (props.action === "undo") result.push({ label: "上次修改前", lines: props.review.undo_changes });
  else {
    if (props.action !== "reset" && props.review.exported?.changes?.length)
      result.push({ label: "原导出", lines: props.review.exported.changes });
    if (props.review.auto_changes.length)
      result.push({ label: "自动生成", lines: props.review.auto_changes });
  }
  return result;
});
function submit() {
  emit("submit", { action: props.action, note: note.value.trim(), ...(props.action === "flag" ? { category: category.value } : {}) });
}
</script>

<template>
  <WsModal :title="titles[action]" :subtitle="title" :closable="!saving" @close="emit('close')">
    <section class="review-panel">
      <div v-if="review.exported" class="export-reference">
        <strong>{{ review.exported.month }} 已导出{{ review.exported.number ? ' · 记-' + review.exported.number : '' }}</strong>
        <p>做账草稿 / {{ review.exported.file || "文件名缺失" }}　{{ review.exported.exported_at.replace('T',' ') }}</p>
        <p v-if="review.exported.available === false">未在当前目录找到可核对的原文件，请人工检查归档。</p>
        <p v-if="!review.exported.changes">历史导出没有分录快照，请对照原文件。</p>
        <p>仅记录人工更正。原导出文件保留，不会再次导出或改动账套。</p>
      </div>
      <p v-if="review.reason"><strong>{{ review.flag || '更正原因' }}</strong>　{{ review.reason }}</p>
      <p v-if="action === 'flag'">标记后暂停审核通过。数量或单位有误时，请先核对原始资料，再更新数据、重新生成。</p>
      <p v-if="action === 'resolve'">解除后仍需重新审核。系统校验错误将保留，直到分录和来源核对一致。</p>
      <p v-if="restoring">将只恢复本张的分录和日期，清空原审核结论。历史记录和未解除的问题会保留。</p>
      <p v-if="action === 'finish'">请记录实际处理情况。保存后本张标为“不导入”，仅表示更正记录办结。</p>
      <template v-if="restoring || ['history','finish','correct'].includes(action)">
        <table v-for="group in comparisons" :key="group.label" class="grid">
          <thead><tr><th>变更项</th><th>{{ group.label }}{{ restoring ? '（恢复后）' : '' }}</th><th>当前草稿</th></tr></thead>
          <tbody><tr v-for="d in group.lines" :key="d.field">
            <td>{{ d.field }}</td><td>{{ d.before || "—" }}</td><td>{{ d.after || "—" }}</td>
          </tr></tbody>
        </table>
      </template>
      <VoucherHistory v-if="action === 'history'" :key="historyUrl" :url="historyUrl"
        :count="review.event_count ?? review.events.length" :events="review.events" />
      <template v-else>
        <label v-if="action === 'flag'">问题分类
          <select v-model="category" :disabled="saving">
            <option v-for="kind in ['原始资料','科目归类','金额或税额','记入期间','其他']" :key="kind">{{ kind }}</option>
          </select>
        </label>
        <label>{{ reason }}
          <textarea v-model="note" rows="3" maxlength="500" :aria-label="reason" :disabled="saving" />
        </label>
      </template>
      <p v-if="error" role="alert" class="banner banner--error">{{ error }}</p>
      <div class="toolbar">
        <button type="button" :disabled="saving" @click="emit('close')">{{ action === 'history' ? '返回凭证' : '取消' }}</button>
        <button v-if="action !== 'history'" type="button" class="primary" :disabled="locked || saving || (!restoring && !note.trim())" @click="submit">
          {{ saving ? "保存中…" : "确认" + titles[action] }}
        </button>
      </div>
    </section>
  </WsModal>
</template>

<style scoped>
.review-panel { overflow-wrap:anywhere; color:var(--text); font-size:14px; }
.review-panel p { margin:6px 0; white-space:pre-wrap; }
.review-panel label { display:block; margin-top:14px; font-weight:600; }
.review-panel :is(textarea,select) { display:block; width:100%; margin-top:6px; font:inherit; font-weight:400; }
.review-panel textarea { background:var(--surface); color:var(--text); padding:10px; border:1px solid var(--line); border-radius:6px; resize:vertical; }
.review-panel .grid { margin:12px 0; table-layout:fixed; min-width:0; width:100%; }
.review-panel .grid :is(th,td) { padding:8px 4px; white-space:normal; overflow-wrap:anywhere; }
.export-reference { padding:10px 12px; background:var(--surface-2); border-radius:6px; margin-bottom:12px; }
.review-panel .toolbar { justify-content:flex-end; margin-top:16px; }
</style>
