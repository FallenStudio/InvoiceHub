<script setup lang="ts">
import { ref, watch } from "vue";
import type { Company, CompareRecord, CompareResult } from "../api/types";
import type { CompareFocus } from "../compareFocus";
import CompareGallery from "./CompareGallery.vue";
import CompareSources from "./CompareSources.vue";
import MonthReviewEvidence from "./MonthReviewEvidence.vue";
import WsInfoTip from "./WsInfoTip.vue";

// Full-width focus detail for 月度资料核对 → 进项发票 / 销项发票 (M3).
const props = defineProps<{
  company: Company;
  kind: "input" | "output";
  month: string;
  keyword: string;
  details: {
    book: CompareResult;
    records: { a: CompareRecord[]; b: CompareRecord[] };
    receipts?: CompareRecord[];
    names: { a: string; b: string };
  }[];
  canAllocate: boolean;
  busy: boolean;
}>();

const emit = defineEmits<{
  "update:keyword": [value: string];
  salePlan: [invoiceNumber: string];
  allocate: [payload: { book: CompareResult; row: CompareRecord; fromInvoice: boolean }];
}>();

const focus = ref<CompareFocus | null>(null);
const focusedSide = ref<CompareResult["side"]>();

function selectDetail(book: CompareResult, detail: CompareFocus): void {
  focusedSide.value = book.side;
  focus.value = detail;
}

watch([() => props.month, () => props.kind, () => props.keyword], () => {
  focus.value = null;
});
</script>

<template>
  <section class="review-invoice-detail" :aria-label="kind === 'input' ? '月度进项发票核对明细' : '月度销项发票核对明细'">
    <div class="review-detail__filter-bar">
      <input
        :value="keyword"
        type="search"
        aria-label="查找业务"
        placeholder="查项目、往来单位、票号、摘要或凭证号"
        @input="emit('update:keyword', ($event.target as HTMLInputElement).value)"
      >
      <span class="muted">
        当月{{ kind === "input" ? "进项" : "销项" }}发票与跨月收付款关联
      </span>
      <WsInfoTip
        label="跨月收付款与分摊说明"
        text="保留跨月关联，未匹配不等于欠款；分摊需本地发票汇总已更新且银行对账单校验通过。"
      />
    </div>

    <div v-for="d in details" :key="d.names.a" class="review-compare-block">
      <p v-if="d.book.checks_ok === false" class="banner banner--error" role="alert">
        {{ d.book.checks?.filter((check) => !check.ok).map((check) => check.message).join(" · ") || "核对未通过" }}
      </p>
      <ul v-if="d.book.warnings?.length || d.book.unrecognized?.length" class="warnings">
        <li v-for="w in d.book.warnings" :key="w.message">{{ w.message }}</li>
        <li v-for="r in d.book.unrecognized" :key="r.file">{{ r.file }} · {{ r.message }}</li>
      </ul>
      <p v-if="d.book.message && d.book.state !== 'ok'" class="overview-notice">{{ d.book.message }}</p>

      <CompareSources
        :records="d.records"
        :labels="d.names"
        :focus="d.book.side === focusedSide ? focus : null"
        @detail="selectDetail(d.book, $event)"
        @clear="focus = null"
      >
        <template #action="{ row, side }">
          <button
            v-if="side === 'a' && d.book.side === 'receivable' && row.invoice_number && !company.bound_source_roles?.length"
            type="button"
            class="link"
            @click="emit('salePlan', row.invoice_number)"
          >查计划</button>
          <button
            v-if="row.allocation && canAllocate && d.book.allocation_token && !d.book.stale_allocations?.length"
            type="button"
            class="link"
            :disabled="busy"
            @click="emit('allocate', { book: d.book, row, fromInvoice: side === 'a' })"
          >分摊</button>
        </template>
      </CompareSources>

      <CompareGallery
        :records="d.records"
        :labels="d.names"
        :receipts="d.receipts"
        :focus="d.book.side === focusedSide ? focus : null"
        @detail="selectDetail(d.book, $event)"
      />
    </div>

    <p v-if="!details.length && !busy" class="muted">
      当前月份未加载到{{ kind === "input" ? "进项" : "销项" }}发票与流水对比记录，请先确认目录已读取或点击右上角“重新核对”。
    </p>

    <MonthReviewEvidence v-if="focus" :focus="focus" @clear="focus = null" />
  </section>
</template>
