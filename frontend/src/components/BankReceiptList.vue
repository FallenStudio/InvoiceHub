<script setup lang="ts">
import { computed } from "vue";
import type { BankReceiptCounts, BankReceiptCoverage, BankReceiptView } from "../api/types";
import { money } from "../format";

export type BankReceiptFilter = "all" | "matched" | "standalone" | "undated";

// Controlled, server-paginated receipt list: filter counts and pagination come directly from
// `/bank/transactions` so >100 receipts never get truncated or counted only from page 1.
const props = withDefaults(defineProps<{
  receipts: BankReceiptView[];
  coverage: BankReceiptCoverage;
  counts?: BankReceiptCounts | null;
  filter?: BankReceiptFilter;
  showFilterPills?: boolean;
  total?: number;
  page?: number;
  pageSize?: number;
  hasNext?: boolean;
  loading?: boolean;
  disabled?: boolean;
}>(), {
  counts: null,
  filter: "all",
  showFilterPills: true,
  total: undefined,
  page: 1,
  pageSize: 100,
  hasNext: false,
  loading: false,
  disabled: false,
});

const emit = defineEmits<{
  "update:filter": [value: BankReceiptFilter];
  "update:page": [value: number];
  previewReceipt: [receipt: BankReceiptView];
  inspectFlow: [flowId: string];
}>();

const effectiveCounts = computed<BankReceiptCounts>(() => {
  if (props.counts) return props.counts;
  const matched = props.receipts.filter((r) => r.match_status === "matched").length;
  const standalone = props.coverage.standalone_receipts;
  const undated = props.coverage.undated_receipts;
  return {
    all: Math.max(props.total ?? props.receipts.length, matched + standalone + undated),
    matched,
    standalone,
    undated,
  };
});

const effectiveTotal = computed(() => props.total ?? props.receipts.length);
const totalPages = computed(() => Math.max(1, Math.ceil(effectiveTotal.value / Math.max(1, props.pageSize))));
</script>

<template>
  <section class="bank-receipts-view" aria-label="回单匹配列表">
    <div v-if="showFilterPills" class="bank-receipt-pills" role="group" aria-label="回单状态筛选">
      <button type="button" :class="{ primary: filter === 'all' }" :disabled="disabled || loading" @click="!disabled && emit('update:filter', 'all')">全部回单（{{ effectiveCounts.all }}）</button>
      <button type="button" :class="{ primary: filter === 'matched' }" :disabled="disabled || loading" @click="!disabled && emit('update:filter', 'matched')">已匹配流水（{{ effectiveCounts.matched }}）</button>
      <button type="button" :class="{ primary: filter === 'standalone' }" :disabled="disabled || loading" @click="!disabled && emit('update:filter', 'standalone')">无对应流水（{{ effectiveCounts.standalone }}）</button>
      <button v-if="effectiveCounts.undated > 0" type="button" :class="{ primary: filter === 'undated' }" :disabled="disabled || loading" @click="!disabled && emit('update:filter', 'undated')">日期未知（{{ effectiveCounts.undated }}）</button>
    </div>

    <p v-if="coverage.total_flows === 0 && effectiveCounts.all > 0" class="overview-notice">
      当前目录仅识别到电子回单、暂无对账单；回单金额仅供核查，不计入银行流水汇总。
    </p>

    <div class="overview-table-wrap">
      <table class="grid" aria-label="电子回单表">
        <thead>
          <tr>
            <th>交易日期</th>
            <th>付款方 → 收款方</th>
            <th>用途 / 标题</th>
            <th class="num">金额</th>
            <th>对应流水</th>
            <th>原件</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="rc in receipts" :key="rc.id">
            <td class="mono">{{ rc.txn_date || "未知日期" }}</td>
            <td>{{ [rc.payer_name || "未识别", rc.payee_name || "未识别"].join(" → ") }}</td>
            <td>{{ rc.purpose || rc.title || "—" }}</td>
            <td class="num">{{ rc.amount === null ? "—" : money(rc.amount) }}</td>
            <td>
              <template v-if="rc.matched_flow_ids.length">
                <button
                  v-for="fid in rc.matched_flow_ids"
                  :key="fid"
                  type="button"
                  class="link"
                  :disabled="disabled"
                  @click="!disabled && emit('inspectFlow', fid)"
                >已匹配流水</button>
              </template>
              <span v-else class="tag pill-warn">无对应流水</span>
            </td>
            <td>
              <button
                v-if="rc.preview"
                type="button"
                class="link"
                :disabled="disabled"
                :aria-label="`查看回单原件 ${rc.source_display_name}`"
                @click="!disabled && emit('previewReceipt', rc)"
              >第 {{ rc.page }} 页</button>
              <span v-else class="muted">—</span>
            </td>
          </tr>
          <tr v-if="!receipts.length">
            <td colspan="6" class="overview-empty">{{ loading ? "正在读取电子回单…" : "当前条件下没有电子回单记录。" }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="effectiveTotal > pageSize" class="bank-pager">
      <button type="button" class="ghost" :disabled="disabled || page <= 1 || loading" @click="!disabled && emit('update:page', page - 1)">上一页</button>
      <span class="muted">第 {{ page }} / {{ totalPages }} 页（共 {{ effectiveTotal }} 条）</span>
      <button type="button" class="ghost" :disabled="disabled || !hasNext || loading" @click="!disabled && emit('update:page', page + 1)">下一页</button>
    </div>
  </section>
</template>
