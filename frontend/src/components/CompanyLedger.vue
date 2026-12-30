<script setup lang="ts">
import { companySourceKey } from "../stores/companies";
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { request } from "../api/client";
import type { Company, InvoiceLedgerTotals, LedgerPayload } from "../api/types";
import CompanyBankLedger from "./CompanyBankLedger.vue";
import LedgerGuide from "./LedgerGuide.vue";
import { errorText, ledgerSourceGap, money, taxpayerLabel } from "../format";

const props = defineProps<{ company: Company }>();
const filters = reactive({ granularity: "month" as LedgerPayload["granularity"], start: "", end: "" });
const ledger = ref<LedgerPayload | null>(null);
const loading = ref(false);
const error = ref("");
const limited = computed(() => Boolean(ledger.value?.start || ledger.value?.end));
const applied = computed(() => {
  const book = ledger.value;
  return book ? { granularity: book.granularity, start: book.start, end: book.end } : null;
});
const changed = computed(() => applied.value && (filters.start !== applied.value.start
  || filters.end !== applied.value.end || filters.granularity !== applied.value.granularity));
const gap = computed(() => ({
  input: ledgerSourceGap(ledger.value?.sources?.input),
  output: ledgerSourceGap(ledger.value?.sources?.output),
}));
const incomplete = computed(() => Boolean(gap.value.input || gap.value.output || ledger.value?.checks_ok == null));
// A missing side still has server-side arithmetic checks over its empty buckets.
// Keep every actual failure visible, but present no placeholder zeros as verified.
const checks = computed(() => (ledger.value?.checks ?? []).filter(check => {
  if (check.ok === false) return true;
  return check.ok !== null && !(gap.value.input && check.code.startsWith("input_"))
    && !(gap.value.output && check.code.startsWith("output_"));
}));

const REASONS: Record<string, string> = {
  amount_unrecognized: "金额未识别",
  amount_conflict: "格式间金额不一致",
  amount_inconsistent: "金额对不上",
};

let loadGeneration = 0;
async function load(params = { ...filters }): Promise<void> {
  const mine = ++loadGeneration;
  loading.value = true;
  error.value = "";
  const query = new URLSearchParams({ granularity: params.granularity });
  if (params.start) query.set("start", params.start);
  if (params.end) query.set("end", params.end);
  try {
    const next = await request<LedgerPayload>(`/api/v1/companies/${encodeURIComponent(props.company.id)}/ledger?${query}`);
    if (mine !== loadGeneration) return;
    // Period labels, undated rows and out-of-range counts belong to the same
    // successful response. A draft or rejected query must not relabel the old table.
    ledger.value = { ...next, start: next.start ?? params.start, end: next.end ?? params.end };
  } catch (cause) {
    // Keep the previous result on screen; the banner says why it was not refreshed.
    if (mine === loadGeneration) error.value = errorText(cause);
  } finally {
    if (mine === loadGeneration) loading.value = false;
  }
}

function cells(totals: InvoiceLedgerTotals, direction: "input" | "output"): string[] {
  if (gap.value[direction] || totals.count == null) return ["—", "—", "—", "—"];
  return [String(totals.count), money(totals.pretax), money(totals.tax), money(totals.total)];
}

function onCompanyRefreshed(event: Event): void {
  const detail = (event as CustomEvent).detail;
  if (!detail?.companyId || detail.companyId === props.company.id) void load(applied.value ?? undefined);
}

onMounted(() => window.addEventListener("workspace:company-refreshed", onCompanyRefreshed));
onBeforeUnmount(() => window.removeEventListener("workspace:company-refreshed", onCompanyRefreshed));

watch(
  () => companySourceKey(props.company),
  () => {
    ledger.value = null;
    void load();
  },
  { immediate: true },
);
</script>

<template>
  <section aria-label="发票账簿">
    <form class="toolbar" @submit.prevent="load()">
      <select v-model="filters.granularity" aria-label="汇总粒度">
        <option value="month">按月</option>
        <option value="quarter">按季</option>
        <option value="year">按年</option>
      </select>
      <input v-model="filters.start" type="month" aria-label="开始月份">
      <span class="muted">至</span>
      <input v-model="filters.end" type="month" aria-label="结束月份">
      <button type="submit" :disabled="loading" :aria-busy="loading">{{ loading ? "计算中…" : "查询" }}</button>
    </form>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>

    <template v-if="ledger">
      <p class="muted" role="status">
        当前结果按{{ { month: "月", quarter: "季", year: "年" }[ledger.granularity] }}汇总 · {{ limited ? (ledger.start || "最早") + " 至 " + (ledger.end || "最近") : "全部期间" }}
        <span v-if="error"> · 查询失败，保留上次结果</span>
        <span v-else-if="changed && !loading"> · 筛选条件已更改，点击「查询」后生效</span>
      </p>
      <p class="banner banner--note">{{ ledger.basis_label }}</p>
      <LedgerGuide :ledger="ledger" />
      <!-- Conservation checks come from the backend; a failing one is shown in red, never hidden. -->
      <details class="checks" :class="{ 'checks--failed': ledger.checks_ok === false }" :open="ledger.checks_ok === false" role="status">
        <summary><strong>{{ ledger.checks_ok === false ? "金额核对有出入，结果暂不可用" : incomplete ? "来源不完整，金额待核对" : `金额核对一致（${ledger.checks.length} 项）` }}</strong></summary>
        <ul>
          <li v-if="gap.input">进项{{ gap.input }}，待核对</li>
          <li v-if="gap.output">销项{{ gap.output }}，待核对</li>
          <li v-for="check in checks" :key="check.code" :class="{ 'check--failed': check.ok === false }">
            {{ check.ok ? "✓" : "✗" }} {{ check.message }}
          </li>
        </ul>
      </details>
      <ul v-if="ledger.warnings.length" class="warnings">
        <li v-for="warning in ledger.warnings" :key="warning.code + warning.message">{{ warning.message }}</li>
      </ul>

      <table class="grid ledger">
        <thead>
          <tr>
            <th rowspan="2">期间</th>
            <th colspan="4">进项（成本发票）{{ gap.input }}</th>
            <th colspan="4">销项（开具发票）{{ gap.output }}</th>
            <th rowspan="2" class="num">票面差额（不含税）</th>
            <th rowspan="2">纳税人身份</th>
          </tr>
          <tr>
            <th class="num">张数</th><th class="num">不含税</th><th class="num">税额</th><th class="num">价税合计</th>
            <th class="num">张数</th><th class="num">不含税</th><th class="num">税额</th><th class="num">价税合计</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in ledger.periods" :key="row.period">
            <th scope="row" class="nowrap">{{ row.period }}</th>
            <td v-for="(value, index) in cells(row.input, 'input')" :key="`i${index}`" class="num">{{ value }}</td>
            <td v-for="(value, index) in cells(row.output, 'output')" :key="`o${index}`" class="num">{{ value }}</td>
            <td class="num">{{ incomplete ? "—" : money(row.face_difference_pretax) }}</td>
            <td>{{ row.taxpayer_types.map(taxpayerLabel).join(" / ") }}</td>
          </tr>
          <tr v-if="ledger.undated.input.count || ledger.undated.output.count" class="row--muted">
            <th scope="row" class="nowrap">日期未识别</th>
            <td v-for="(value, index) in cells(ledger.undated.input, 'input')" :key="`ui${index}`" class="num">{{ value }}</td>
            <td v-for="(value, index) in cells(ledger.undated.output, 'output')" :key="`uo${index}`" class="num">{{ value }}</td>
            <td colspan="2" class="muted">{{ limited ? "限定期间时不计入合计" : "已计入合计" }}</td>
          </tr>
        </tbody>
        <tfoot>
          <tr>
            <th scope="row">合计</th>
            <td v-for="(value, index) in cells(ledger.totals.input, 'input')" :key="`ti${index}`" class="num">{{ value }}</td>
            <td v-for="(value, index) in cells(ledger.totals.output, 'output')" :key="`to${index}`" class="num">{{ value }}</td>
            <td class="num">{{ incomplete ? "—" : money(ledger.totals.face_difference_pretax) }}</td>
            <td></td>
          </tr>
        </tfoot>
      </table>
      <p v-if="limited" class="muted">
        所选期间外 · 进项 {{ gap.input ? "—" : ledger.out_of_range.input ?? "—" }} 张、销项 {{ gap.output ? "—" : ledger.out_of_range.output ?? "—" }} 张。
      </p>

      <section v-if="ledger.excluded.length" class="panel" aria-label="未计入的发票">
        <h3>未计入的发票（{{ ledger.excluded.length }} 张）</h3>
        <table class="grid">
          <thead><tr><th>方向</th><th>发票号码</th><th>开票日期</th><th>对方</th><th>原因</th><th>文件</th></tr></thead>
          <tbody>
            <tr v-for="item in ledger.excluded" :key="item.direction + item.invoice_number + item.source_files.join()">
              <td class="nowrap">{{ item.direction === "input" ? "进项" : "销项" }}</td>
              <td>{{ item.invoice_number || "—" }}</td>
              <td class="nowrap">{{ item.invoice_date || "—" }}</td>
              <td>{{ item.counterpart || "—" }}</td>
              <td class="nowrap" :title="item.message">{{ REASONS[item.reason] }}</td>
              <td class="path">{{ item.source_files.join("、") }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <CompanyBankLedger v-if="ledger.bank" :bank="ledger.bank" />
      <section v-if="ledger.accounts" class="panel" aria-label="科目期初与发生额">
        <h3>科目期初与发生额</h3>
        <p class="muted">{{ ledger.accounts.message }} · 来源：{{ ledger.accounts.source }}</p>
        <table v-if="ledger.accounts.items.length" class="grid">
          <thead><tr><th>编码</th><th>科目</th><th class="num">期初（借正贷负）</th><th class="num">借方发生</th><th class="num">贷方发生</th><th class="num">期末（借正贷负）</th></tr></thead>
          <tbody><tr v-for="row in ledger.accounts.items" :key="row.code"><td>{{ row.code }}</td><td>{{ row.name }}</td><td class="num">{{ money(row.opening) }}</td><td class="num">{{ money(row.debit) }}</td><td class="num">{{ money(row.credit) }}</td><td class="num">{{ money(row.closing) }}</td></tr></tbody>
        </table>
      </section>
    </template>
  </section>
</template>
