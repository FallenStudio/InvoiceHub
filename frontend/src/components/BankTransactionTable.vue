<script setup lang="ts">
import { computed } from "vue";
import type { BankSummaryView, BankTransactionRow } from "../api/types";
import { money } from "../format";

const props = withDefaults(defineProps<{
  rows: BankTransactionRow[];
  total: number;
  page: number;
  pageSize: number;
  hasNext: boolean;
  loading?: boolean;
  q: string;
  direction: "all" | "in" | "out";
  matchStatus: "all" | "matched" | "unmatched" | "ambiguous";
  sort: "date_desc" | "date_asc" | "amount_desc" | "amount_asc";
  selectedRowId?: string;
  filteredTotals?: BankSummaryView["filtered_totals"] | null;
  disabled?: boolean;
}>(), { loading: false, selectedRowId: "", filteredTotals: null, disabled: false });

const emit = defineEmits<{
  "update:q": [value: string];
  "update:direction": [value: "all" | "in" | "out"];
  "update:matchStatus": [value: "all" | "matched" | "unmatched" | "ambiguous"];
  "update:sort": [value: "date_desc" | "date_asc" | "amount_desc" | "amount_asc"];
  "update:page": [value: number];
  selectRow: [row: BankTransactionRow];
  previewRow: [row: BankTransactionRow];
}>();

const totalPages = computed(() => Math.max(1, Math.ceil(props.total / Math.max(1, props.pageSize))));

function matchLabel(status: BankTransactionRow["match"]["status"]): string {
  return { matched: "已匹配", unmatched: "未匹配", ambiguous: "多候选", unavailable: "不可用" }[status] ?? status;
}

function matchTone(status: BankTransactionRow["match"]["status"]): string {
  if (status === "matched") return "pill-ok";
  if (status === "ambiguous") return "pill-warn";
  return "";
}
</script>

<template>
  <section class="bank-flows-view" aria-label="逐笔流水">
    <div class="bank-filter-bar">
      <input
        :value="q"
        type="search"
        class="bank-filter-search"
        aria-label="搜索摘要、对方或流水号"
        placeholder="搜索摘要 / 对方 / 流水号 / 金额…"
        :disabled="disabled"
        @input="!disabled && emit('update:q', ($event.target as HTMLInputElement).value)"
      >
      <select
        :value="direction"
        aria-label="收支方向"
        :disabled="disabled"
        @change="!disabled && emit('update:direction', ($event.target as HTMLSelectElement).value as 'all' | 'in' | 'out')"
      >
        <option value="all">全部方向</option>
        <option value="in">仅收入</option>
        <option value="out">仅支出</option>
      </select>
      <select
        :value="matchStatus"
        aria-label="回单匹配状态"
        :disabled="disabled"
        @change="!disabled && emit('update:matchStatus', ($event.target as HTMLSelectElement).value as 'all' | 'matched' | 'unmatched' | 'ambiguous')"
      >
        <option value="all">全部回单状态</option>
        <option value="matched">已匹配回单</option>
        <option value="unmatched">未匹配回单</option>
        <option value="ambiguous">多候选待核</option>
      </select>
      <select
        :value="sort"
        aria-label="排序方式"
        :disabled="disabled"
        @change="!disabled && emit('update:sort', ($event.target as HTMLSelectElement).value as 'date_desc' | 'date_asc' | 'amount_desc' | 'amount_asc')"
      >
        <option value="date_desc">日期新 → 旧</option>
        <option value="date_asc">日期旧 → 新</option>
        <option value="amount_desc">金额大 → 小</option>
        <option value="amount_asc">金额小 → 大</option>
      </select>
      <span v-if="filteredTotals" class="muted bank-filter-summary">
        筛选 {{ filteredTotals.row_count }} 笔
        <template v-if="!filteredTotals.multi_currency && filteredTotals.inflow !== null && filteredTotals.outflow !== null">
          · 收 {{ money(filteredTotals.inflow) }} / 支 {{ money(filteredTotals.outflow) }}
        </template>
      </span>
    </div>

    <div class="overview-table-wrap">
      <table class="grid bank-flows-table" aria-label="银行逐笔流水表">
        <thead>
          <tr>
            <th>交易日期</th>
            <th>对方户名</th>
            <th>摘要 / 用途</th>
            <th class="num">收入</th>
            <th class="num">支出</th>
            <th class="num">余额</th>
            <th>回单</th>
            <th>原件</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in rows"
            :key="row.id"
            class="ws-row-selectable"
            :class="{ 'is-active': row.id === selectedRowId, 'row--failed': row.issue_codes.length > 0 }"
            :tabindex="disabled ? -1 : 0"
            :aria-disabled="disabled || undefined"
            @click="!disabled && emit('selectRow', row)"
            @keydown.enter.prevent="!disabled && emit('selectRow', row)"
          >
            <td class="mono">{{ row.booking_date }}</td>
            <td class="bank-cell-party" :title="row.counterparty || '—'">{{ row.counterparty || "—" }}</td>
            <td class="bank-cell-details" :title="row.details || row.txn_type || '—'">
              <span>{{ row.details || row.txn_type || "—" }}</span>
              <small v-if="row.flow_no" class="muted mono bank-cell-sub">{{ row.flow_no }}</small>
            </td>
            <td class="num bank-num--in">{{ row.direction === "in" ? money(row.inflow) : "—" }}</td>
            <td class="num bank-num--out">{{ row.direction === "out" ? money(row.outflow) : "—" }}</td>
            <td class="num">{{ row.balance === null ? "—" : money(row.balance) }}</td>
            <td>
              <span class="tag" :class="matchTone(row.match.status)">{{ matchLabel(row.match.status) }}</span>
            </td>
            <td @click.stop>
              <button
                v-if="row.preview"
                type="button"
                class="link"
                :disabled="disabled"
                :aria-label="`查看对账单原件 ${row.booking_date} ${row.counterparty || row.id}`"
                @click="!disabled && emit('previewRow', row)"
              >第 {{ row.page }} 页</button>
              <span v-else-if="row.source_row !== null" class="muted">第 {{ row.source_row }} 行</span>
              <span v-else class="muted">—</span>
            </td>
          </tr>
          <tr v-if="!rows.length">
            <td colspan="8" class="overview-empty">{{ loading ? "正在读取银行流水…" : "当前筛选条件下没有银行流水记录。" }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="total > pageSize" class="bank-pager">
      <button type="button" class="ghost" :disabled="disabled || page <= 1 || loading" @click="!disabled && emit('update:page', page - 1)">上一页</button>
      <span class="muted">第 {{ page }} / {{ totalPages }} 页（共 {{ total }} 笔）</span>
      <button type="button" class="ghost" :disabled="disabled || !hasNext || loading" @click="!disabled && emit('update:page', page + 1)">下一页</button>
    </div>
  </section>
</template>
