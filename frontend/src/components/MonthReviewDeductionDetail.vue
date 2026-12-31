<script setup lang="ts">
import { ref, watch } from "vue";
import type { CompareRecord, CompareResult } from "../api/types";
import type { CompareFocus } from "../compareFocus";
import CompareGallery from "./CompareGallery.vue";
import CompareSources from "./CompareSources.vue";
import MonthReviewEvidence from "./MonthReviewEvidence.vue";
import WsInfoTip from "./WsInfoTip.vue";

// Full-width focus detail for 月度资料核对 → 抵扣清单 (M3).
const props = defineProps<{
  month: string;
  keyword: string;
  statistics: { file: string; period: string | null }[];
  details: {
    book: CompareResult;
    records: { a: CompareRecord[]; b: CompareRecord[] };
    receipts?: CompareRecord[];
    names: { a: string; b: string };
  }[];
  busy: boolean;
}>();

const emit = defineEmits<{
  "update:keyword": [value: string];
}>();

const focus = ref<CompareFocus | null>(null);
const focusedSide = ref<CompareResult["side"]>();

function selectDetail(book: CompareResult, detail: CompareFocus): void {
  focusedSide.value = book.side;
  focus.value = detail;
}

watch([() => props.month, () => props.keyword], () => {
  focus.value = null;
});
</script>

<template>
  <section class="review-deduction-detail" aria-label="月度抵扣清单核对明细">
    <div v-if="statistics.length" class="overview-notice">
      <span>
        <strong>统计 PDF · 不计入逐票清单</strong>：
        <span v-for="(s, idx) in statistics" :key="s.file">
          <template v-if="idx > 0">；</template>{{ s.file }}（{{ s.period || "未识别单一属期" }}）
        </span>
      </span>
    </div>

    <div class="review-detail__filter-bar">
      <input
        :value="keyword"
        type="search"
        aria-label="查找业务"
        placeholder="查票号、销售方或抵扣清单文件名"
        @input="emit('update:keyword', ($event.target as HTMLInputElement).value)"
      >
      <span class="muted">按税款所属期核对用途确认清单与进项原票</span>
      <WsInfoTip
        label="抵扣核对说明"
        text="已勾选清单仅代表可抵扣来源核对，不代表已申报；缺少原票的清单条目请补充原票文件后重新核对。"
      />
    </div>

    <div v-for="d in details" :key="d.names.a" class="review-compare-block">
      <p v-if="d.book.checks_ok === false" class="banner banner--error" role="alert">
        {{ d.book.checks?.filter((check) => !check.ok).map((check) => check.message).join(" · ") || "核对未通过" }}
      </p>
      <ul
        v-if="d.book.warnings?.length || d.book.lists?.some((l) => !l.period) || d.book.unrecognized?.length"
        class="warnings"
      >
        <li v-for="w in d.book.warnings" :key="w.message">{{ w.message }}</li>
        <li v-for="l in d.book.lists?.filter((item) => !item.period)" :key="l.file">{{ l.file }} · 属期未知</li>
        <li v-for="r in d.book.unrecognized" :key="r.file">{{ r.file }} · {{ r.message }}</li>
      </ul>
      <p v-if="d.book.message && d.book.state !== 'ok'" class="overview-notice">{{ d.book.message }}</p>

      <CompareSources
        :records="d.records"
        :labels="d.names"
        :focus="d.book.side === focusedSide ? focus : null"
        @detail="selectDetail(d.book, $event)"
        @clear="focus = null"
      />

      <CompareGallery
        :records="d.records"
        :labels="d.names"
        :receipts="d.receipts"
        :focus="d.book.side === focusedSide ? focus : null"
        @detail="selectDetail(d.book, $event)"
      />
    </div>

    <p v-if="!details.length && !busy" class="muted">当前月份未识别到逐票抵扣清单。</p>

    <MonthReviewEvidence v-if="focus" :focus="focus" @clear="focus = null" />
  </section>
</template>
