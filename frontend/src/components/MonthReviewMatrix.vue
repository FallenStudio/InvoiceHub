<script setup lang="ts">
import { ref } from "vue";
import type { Company, CompareResult } from "../api/types";
import {
  REVIEW_KINDS,
  REVIEW_LABELS,
  type MonthReviewServerData,
  type MonthReviewTodo,
  type ReviewKind,
} from "../composables/useMonthReview";
import MonthPicker from "./MonthPicker.vue";
import SourceCoverage from "./SourceCoverage.vue";
import WsInfoTip from "./WsInfoTip.vue";

const props = defineProps<{
  company: Company;
  routed?: boolean;
  until: string;
  months: string[];
  expanded: boolean;
  pending: boolean;
  saving: boolean;
  draft: string;
  review?: MonthReviewServerData;
  bankBooks: CompareResult[];
  errors: string[];
  hasEmptyDirs: boolean;
  todos: MonthReviewTodo[];
  bankMessage?: string;
  activeCellKey: string;
  describe: (kind: ReviewKind, month: string) => string;
  cellTone: (kind: ReviewKind, month: string) => "ok" | "warn" | "muted" | "";
}>();

const emit = defineEmits<{
  "update:until": [value: string];
  "update:draft": [value: string];
  expand: [];
  refresh: [];
  openClosing: [];
  selectCell: [payload: { kind: ReviewKind; month: string; scrollLeft: number }];
  revokeAllocation: [payload: { side: CompareResult["side"]; item: { key: string; date: string; amount: string }; label: string }];
}>();

const tableWrap = ref<HTMLElement | null>(null);

function onCellClick(kind: ReviewKind, month: string): void {
  emit("selectCell", { kind, month, scrollLeft: tableWrap.value?.scrollLeft ?? 0 });
}

function restorePosition(scrollLeft: number, focusCellKey: string): void {
  if (tableWrap.value) tableWrap.value.scrollLeft = scrollLeft;
  if (!focusCellKey) return;
  const target = tableWrap.value?.querySelector<HTMLButtonElement>(`button[data-cell-key="${CSS.escape(focusCellKey)}"]`);
  target?.focus({ preventScroll: true });
}

defineExpose({ restorePosition, getScrollLeft: () => tableWrap.value?.scrollLeft ?? 0 });
</script>

<template>
  <div class="month-review-matrix">
    <header class="overview-section__head">
      <div>
        <h3>{{ routed ? "近 6 个月资料覆盖总览" : "月度资料核对" }}</h3>
        <p class="review-subtitle">
          按开票日、交易日或所属期查看；未见记录不代表无业务。
          <WsInfoTip
            label="月度核对说明"
            text="点任意单元格进入该月全宽聚焦明细；确认无发生只写入本公司核对记录，不改动原始发票、对账单、凭证或申报表。"
          />
        </p>
      </div>
      <div class="actions">
        <MonthPicker :model-value="until" label="核对截至月份" @update:model-value="emit('update:until', $event)" />
        <button v-if="!company.bound_source_roles?.length" type="button" :disabled="pending || saving" @click="emit('openClosing')">
          结账前核查
        </button>
        <button v-if="!expanded" type="button" class="primary" @click="emit('expand')">检查回单、抵扣与社保</button>
        <button v-else type="button" :disabled="pending || saving" :aria-busy="pending" @click="emit('refresh')">
          {{ pending ? "核对中…" : "重新核对" }}
        </button>
      </div>
    </header>

    <div ref="tableWrap" class="overview-table-wrap">
      <table class="grid month-review-grid" aria-label="月度资料核对矩阵">
        <thead>
          <tr>
            <th>资料</th>
            <th v-for="m in months" :key="m">{{ m }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="kind in REVIEW_KINDS" :key="kind">
            <th>{{ REVIEW_LABELS[kind] }}</th>
            <td v-for="m in months" :key="m">
              <button
                type="button"
                class="link review-cell-btn"
                :class="cellTone(kind, m) ? `review-cell-btn--${cellTone(kind, m)}` : ''"
                :data-cell-key="`${kind}:${m}`"
                :aria-pressed="activeCellKey === `${kind}:${m}`"
                @click="onCellClick(kind, m)"
              >{{ describe(kind, m) }}</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="review?.drafts.length || draft" class="actions review-draft-bar">
      <label>
        核对凭证草稿
        <select :value="draft" :disabled="pending || saving" @change="emit('update:draft', ($event.target as HTMLSelectElement).value)">
          <option value="">不关联草稿</option>
          <option v-for="name in review?.drafts" :key="name" :value="name">{{ name }}</option>
        </select>
      </label>
      <small v-if="draft" class="muted">仅显示所选审核表的来源与审核标记，未关联不代表未入账。</small>
    </div>

    <div v-for="b in bankBooks" :key="b.side">
      <p v-for="(s, i) in b.stale_allocations" :key="s.key" class="overview-notice overview-notice--warn">
        <span>{{ b.side_label }} · 第 {{ i + 1 }} 笔 · {{ s.date }} · {{ s.amount }} 元分摊暂停，请核对来源。</span>
        <button
          type="button"
          :disabled="!review || pending"
          @click="emit('revokeAllocation', { side: b.side, item: s, label: `${b.side_label} · 第 ${i + 1} 笔` })"
        >解除失效分摊</button>
      </p>
    </div>

    <p v-for="e in errors" :key="e" class="banner banner--error" role="alert">{{ e }}</p>
    <div v-if="pending" class="muted" role="status">正在按公司资料核对…</div>

    <div v-if="todos.length" class="review-todos" aria-label="月度核对待办">
      <strong>待处理（{{ todos.length }}）</strong>
      <div class="review-todos__list">
        <button
          v-for="t in todos"
          :key="`${t.kind}:${t.m}:${t.text}`"
          type="button"
          class="ghost"
          @click="onCellClick(t.kind, t.m)"
        >{{ t.m }} · {{ t.text }}</button>
      </div>
    </div>

    <p v-if="expanded && hasEmptyDirs" class="muted">
      空目录仅说明尚未发现文件；点对应月份单元格可核对来源或确认无发生。
    </p>
    <p v-if="bankMessage" class="overview-notice">{{ bankMessage }}</p>

    <details v-if="!company.bound_source_roles?.length" class="review-coverage-fold">
      <summary>查找流水与抵扣候选目录</summary>
      <div class="review-coverage-fold__body">
        <SourceCoverage :root="company.root_path" :current="company.subdirs" />
      </div>
    </details>
  </div>
</template>
