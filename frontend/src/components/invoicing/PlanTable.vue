<script setup lang="ts">
import type { Plan } from "../../api/invoicingDrafts";
defineProps<{plan:Plan}>();
</script>
<template>
  <strong>{{ plan.pricing_date }} · {{ plan.buyer_name }} · {{ plan.buyer_tax_id }} · {{ plan.invoice_type==='special'?'专票':'普票' }} · {{ plan.price_mode==='tax_exclusive'?'除税':'含税' }}单价</strong>
  <div class="overview-table-wrap">
    <table class="grid" aria-label="计划明细">
      <thead><tr><th>行 / 品名</th><th>规格 / 单位</th><th>编码</th><th class="num">税率</th><th class="num">数量</th><th class="num">单价</th><th class="num">金额</th><th class="num">税额</th></tr></thead>
      <tbody><tr v-for="(r,i) in plan.lines" :key="r.key">
        <td>{{ i+1 }} · *{{ r.official_short_cat }}*{{ r.item_name }}</td><td>{{ r.spec }} / {{ r.unit }}</td><td>{{ r.tax_code }}</td>
        <td v-for="k in (['tax_rate','quantity','unit_price','amount','tax_amount'] as const)" :key="k" class="num">{{ r[k] }}</td>
      </tr></tbody>
    </table>
  </div>
  <div class="draft-actions">除税金额 {{ plan.totals.amount_without_tax }} · 税额 {{ plan.totals.tax }} <strong>价税合计 {{ plan.totals.total_with_tax }}</strong></div>
</template>
