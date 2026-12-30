<script setup lang="ts">
import { computed } from "vue";
import type { BankTransactionsPayload } from "../api/types";
import { money } from "../format";

const props = defineProps<{
  payload: BankTransactionsPayload;
  issuesOpen: boolean;
}>();
const emit = defineEmits<{ toggleIssues: [] }>();

const totals = computed(() => props.payload.summary.scope_totals);
const coverage = computed(() => props.payload.coverage);
const scope = computed(() => props.payload.scope);
const issueCount = computed(() => props.payload.issues.length);
const hasHardErrors = computed(() =>
  props.payload.issues.some((item) => item.level === "错误")
  || !scope.value.balance_chain_ok
  || scope.value.source_conflict,
);

function fmt(val: string | null): string {
  return val === null ? "—" : money(val);
}
</script>

<template>
  <div class="bank-summary-block">
    <div class="bank-kpis" aria-label="银行流水汇总指标">
      <div class="bank-kpi">
        <span>期初余额</span>
        <strong>{{ fmt(totals.opening) }}</strong>
        <small v-if="totals.multi_currency">多币种分账户显示</small>
        <small v-else-if="scope.source_conflict">存在来源冲突，暂不合计</small>
        <small v-else-if="!scope.period_coverage_ok && totals.opening === null">存在缺月，无法连续起算</small>
        <small v-else>{{ totals.currencies.join(" / ") || "对账单期初" }}</small>
      </div>
      <div class="bank-kpi">
        <span>收入合计</span>
        <strong class="bank-num--in">{{ fmt(totals.inflow) }}</strong>
        <small>银行收款 · 非营业收入</small>
      </div>
      <div class="bank-kpi">
        <span>支出合计</span>
        <strong class="bank-num--out">{{ fmt(totals.outflow) }}</strong>
        <small>银行付款 · 非会计成本</small>
      </div>
      <div class="bank-kpi bank-kpi--key">
        <span>期末余额</span>
        <strong>{{ fmt(totals.closing) }}</strong>
        <small>{{ totals.row_count }} 笔流水</small>
      </div>
    </div>

    <div class="bank-status-bar" role="status">
      <span class="overview-dot-status" :class="scope.balance_chain_ok && !scope.source_conflict ? 'overview-dot-status--ok' : 'overview-dot-status--danger'">
        {{ scope.source_conflict ? "✗ 来源重叠或重复流水" : scope.balance_chain_ok ? "✓ 余额链通过" : "✗ 余额链校验未通过" }}
      </span>
      <span v-if="!scope.period_coverage_ok" class="overview-dot-status overview-dot-status--warn">存在缺月</span>
      <span v-if="!scope.month_controls_verified" class="overview-dot-status overview-dot-status--warn">部分对账单缺少整月核对信息</span>
      <span class="overview-dot-status" :class="coverage.total_flows > 0 && coverage.unmatched === 0 && coverage.ambiguous === 0 ? 'overview-dot-status--ok' : coverage.ambiguous > 0 ? 'overview-dot-status--warn' : 'overview-dot-status--muted'">
        回单 {{ coverage.matched }}/{{ coverage.total_flows }} 笔
      </span>
      <span v-if="coverage.ambiguous > 0" class="overview-dot-status overview-dot-status--warn">多候选 {{ coverage.ambiguous }} 笔</span>
      <span v-if="coverage.standalone_receipts > 0" class="overview-dot-status overview-dot-status--muted">独立回单 {{ coverage.standalone_receipts }} 份</span>
      <span v-if="coverage.undated_receipts > 0" class="overview-dot-status overview-dot-status--warn">无日期回单 {{ coverage.undated_receipts }} 份</span>
      <button
        type="button"
        class="overview-text-link bank-status-bar__toggle"
        :aria-expanded="issuesOpen"
        @click="emit('toggleIssues')"
      >
        {{ issuesOpen ? "收起核对详情" : issueCount > 0 ? `查看核对详情（${issueCount}）` : "查看核对详情" }}
      </button>
    </div>

    <p v-if="hasHardErrors" class="banner banner--error" role="alert">
      当前范围存在余额断链、对账单重叠或读取异常，汇总金额仅供参考；请展开「核对详情」或在「文件与导入」核实来源文件。
    </p>
  </div>
</template>
