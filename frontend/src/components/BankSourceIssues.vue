<script setup lang="ts">
import type { BankIssueView, BankSourceView } from "../api/types";

defineProps<{
  issues: BankIssueView[];
  unrecognizedSources: BankSourceView[];
}>();
const emit = defineEmits<{
  openFilesTab: [];
  focusFlow: [rowId: string];
}>();

function levelClass(level: string): string {
  if (level === "错误") return "pill-danger";
  if (level === "警告") return "pill-warn";
  return "";
}
</script>

<template>
  <section class="bank-issues-panel" aria-label="银行核对详情">
    <div v-if="!issues.length && !unrecognizedSources.length" class="bank-issues-empty muted">
      全部已识别对账单与回单核对正常，无余额断链、缺月或未识别文件。
    </div>
    <template v-else>
      <div v-if="unrecognizedSources.length" class="overview-notice overview-notice--warn">
        <span>发现 {{ unrecognizedSources.length }} 个未识别银行文件（{{ unrecognizedSources.map((s) => s.display_name).slice(0, 3).join("、") }}{{ unrecognizedSources.length > 3 ? " 等" : "" }}），可前往「文件与导入」确认列映射版式。</span>
        <button type="button" @click="emit('openFilesTab')">前往版式确认</button>
      </div>
      <ul v-if="issues.length" class="bank-issues-list">
        <li v-for="(item, idx) in issues" :key="`${item.code}-${item.row_id ?? idx}`" class="bank-issues-item">
          <span class="tag" :class="levelClass(item.level)">{{ item.level }}</span>
          <span class="bank-issues-item__msg">{{ item.message }}</span>
          <button v-if="item.row_id" type="button" class="link" @click="emit('focusFlow', item.row_id)">查看流水</button>
        </li>
      </ul>
    </template>
  </section>
</template>
