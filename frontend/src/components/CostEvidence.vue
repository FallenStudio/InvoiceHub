<script setup lang="ts">
import { computed, ref } from "vue";
import { money } from "../format";
import { unitCost } from "../api/costV2";
import type { Evidence, Ledger, Reference } from "../api/costWorkbench";
import SourcePreview from "./SourcePreview.vue";
import WsModal from "./WsModal.vue";

const props = defineProps<{ ledger: Ledger; origin?: { row: Reference; history: boolean } }>();
const emit = defineEmits<{ close: [] }>();
const proof = ref<Evidence>();
const hist = computed(() => props.origin?.row.history);
const columns = computed(() => props.ledger.view === "details"
  ? ["内部项目名称", "规格型号", "单位", "数量", "单价(除税)", "金额(除税)", "税率", "税金", "价税合计", "销售方", "购买方", "发票号码", "开票日期", "备注项目名称", "发票代码(**内文字)"]
  : ["校验状态", "说明", "销售方", "发票号码", "开票日期", "明细行数", "发票金额(除税)", "解析金额(除税)", "差异(除税)", "发票税金", "解析税金", "差异(税金)", "价税合计", "发票大类", "类型识别说明"]);
function isHistory(item: Evidence): item is Reference["history"]["invoices"][number] { return "invoice_date" in item; }
const raw = computed(() => props.ledger.items as Record<string, string | null>[]);
const groups = computed(() => props.ledger.items as { seller:string; name:string; spec:string; unit:string;
  quantity:string; tax_amount:string; net_amount:string; gross_amount:string; net_average:string; gross_average:string;
  purchase_reference_gross:string; invoice_numbers:string[] }[]);
const numeric = (k: string) => /数量|行数|金额|单价|税金|价税|差异/.test(k);
</script>
<template>
  <WsModal v-if="origin" wide :title="origin.history ? '历史开票明细' : '来源发票'" :subtitle="origin.row.name + ' · ' + origin.row.spec" :escape="!proof" @close="emit('close')">
    <template v-if="origin.history && hist">
      <p v-for="k in (['net','gross'] as const)" :key="k">{{ k === 'net' ? '除税' : '含税' }}加权均价 {{ unitCost(k === "net" ? hist.net_average : hist.gross_average) }}
        · 最低 {{ unitCost(hist.ranges[k].min) }} · 最高 {{ unitCost(hist.ranges[k].max) }} · 最近 {{ unitCost(hist.ranges[k].recent) }}</p>
      <p v-if="hist.needs_review" class="overview-notice">红字 {{ hist.red_invoice_count }} 张，数据待核对。</p>
    </template>
    <div class="overview-table-wrap"><table class="grid"><thead><tr><th>发票号码</th><template v-if="origin.history"><th>日期</th><th>购方</th><th>数量</th><th>除税单价</th><th>含税单价</th><th>除税金额</th><th>含税金额</th></template><th>原票</th></tr></thead>
      <tbody><tr v-for="(item,i) in origin.history ? origin.row.history.invoices : origin.row.sources" :key="i"><td>{{ item.invoice_number || "待核对" }}</td>
        <template v-if="isHistory(item)"><td>{{ item.invoice_date }}</td><td>{{ item.buyer_name }}</td><td>{{ item.quantity }}</td>
          <td>{{ unitCost(item.net_unit_price) }}</td><td>{{ unitCost(item.gross_unit_price) }}</td><td>{{ money(item.net_amount) }}</td><td>{{ money(item.gross_amount) }}</td></template>
        <td><button :disabled="!item.preview_ref" @click="proof = item">预览原票</button><small v-if="!item.preview_ref">需为当前活动目录</small></td></tr></tbody>
    </table></div>
  </WsModal>
  <div v-else class="overview-table-wrap">
    <table v-if="ledger.view === 'project'" class="grid" aria-label="项目规格汇总">
      <thead><tr><th>品名 · 规格</th><th>单位</th><th>数量</th><th>除税均价</th><th>含税均价</th><th>采购参考均价</th><th>除税金额</th><th>税金</th><th>价税合计</th><th>销售方</th><th>涉及发票号码</th></tr></thead>
      <tbody><tr v-for="(r,i) in groups" :key="i"><td>{{ r.name }} · {{ r.spec }}</td><td>{{ r.unit }}</td><td class="num">{{ money(r.quantity) }}</td>
        <td v-for="k in (['net_average','gross_average','purchase_reference_gross'] as const)" :key="k" class="num">{{ unitCost(r[k]) }}</td>
        <td class="num">{{ money(r.net_amount) }}</td><td class="num">{{ money(r.tax_amount) }}</td><td class="num">{{ money(r.gross_amount) }}</td>
        <td>{{ r.seller }}</td><td>{{ r.invoice_numbers.join("、") }}</td></tr></tbody>
    </table>
    <table v-else class="grid" :aria-label="ledger.view === 'details' ? '成本发票明细' : '发票校验'">
      <thead><tr><th>来源</th><th v-for="k in columns" :key="k" :class="{num:numeric(k)}">{{ k }}</th></tr></thead>
      <tbody><tr v-for="(r,i) in raw" :key="i"><td>
        <span v-if="r.excluded" class="tag pill-warn">已排除</span>
        <button :disabled="!r.preview_ref" @click="proof = { preview_ref:r.preview_ref ?? null, invoice_number:r['发票号码'] ?? null }">预览原票</button>
        <small v-if="!r.preview_ref">需为当前活动目录</small></td>
        <td v-for="k in columns" :key="k" :class="{num:numeric(k)}">{{ numeric(k) ? money(String(r[k] ?? "")) : r[k] || "—" }}</td></tr></tbody>
    </table>
  </div>
  <Teleport to="body"><SourcePreview v-if="proof?.preview_ref" class="cost-proof" :label="proof.invoice_number || '来源发票'"
    :preview="{ kind:'cost', company_id:ledger.company_id, pricing_date:ledger.pricing_date, preview_ref:proof.preview_ref }" @close="proof = undefined" /></Teleport>
</template>
