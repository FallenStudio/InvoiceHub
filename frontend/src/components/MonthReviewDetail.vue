<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { Company, CompanySubdir, CompareRecord, CompareResult } from "../api/types";
import {
  REVIEW_LABELS,
  formatMonthHeading,
  type MonthReviewPayrollData,
  type MonthReviewServerData,
  type ReviewKind,
} from "../composables/useMonthReview";
import MonthReviewBankDetail from "./MonthReviewBankDetail.vue";
import MonthReviewDeductionDetail from "./MonthReviewDeductionDetail.vue";
import MonthReviewInvoiceDetail from "./MonthReviewInvoiceDetail.vue";

// Full-width focus page for any of the 7 monthly review cells (M3).
const props = defineProps<{
  company: Company;
  kind: ReviewKind;
  month: string;
  statusText: string;
  markStateText: string;
  markAction: string;
  folder?: CompanySubdir;
  review?: MonthReviewServerData;
  payroll?: MonthReviewPayrollData;
  keyword: string;
  compareDetails: {
    book: CompareResult;
    records: { a: CompareRecord[]; b: CompareRecord[] };
    receipts?: CompareRecord[];
    names: { a: string; b: string };
  }[];
  statistics: { file: string; period: string | null }[];
  pending: boolean;
  saving: boolean;
  fromVoucher: boolean;
}>();

const emit = defineEmits<{
  back: [];
  backToVoucher: [];
  openFolder: [];
  openCompanySettings: [];
  openPayrollModule: [];
  refreshInvoices: [];
  refresh: [];
  markMonth: [];
  "update:keyword": [value: string];
  salePlan: [invoiceNumber: string];
  allocate: [payload: { book: CompareResult; row: CompareRecord; fromInvoice: boolean }];
}>();

const container = ref<HTMLElement | null>(null);
const bankStale = ref(false);
watch([() => props.company.id, () => props.month, () => props.kind], () => {
  bankStale.value = false;
});
const sourceReason = computed(() => props.review?.sources[props.kind]?.reason || "");
const heading = computed(() => `${formatMonthHeading(props.month)} · ${REVIEW_LABELS[props.kind]}`);

// Explicit guidance for empty/abnormal cells so no cell ever leads to a dead end (M3 §8.3).
const stateGuidance = computed<{
  level: "warn" | "info";
  text: string;
  actionLabel?: string;
  actionType?: "settings" | "refreshInvoices" | "folder";
} | null>(() => {
  if (props.markStateText === "无发生待复核") {
    return {
      level: "warn",
      text: "该月原已确认无发生，但对应资料来源已发生变化，原结论待复核；请查看最新文件或撤回无发生。",
    };
  }
  if (props.markStateText === "已确认无发生") {
    return {
      level: "info",
      text: "已确认该月无发生；如后续补充了原始资料，请点右上角“撤回无发生”。",
    };
  }
  if (props.statusText === "未连接" || props.statusText === "未启用") {
    return {
      level: "warn",
      text: "当前公司尚未连接该类别目录，请先在公司设置或资料目录中建立映射。",
      actionLabel: "去公司设置检查目录",
      actionType: "settings",
    };
  }
  if (props.statusText === "未读取" || props.statusText === "待更新") {
    return {
      level: "warn",
      text: "当前发票目录存在未读取或已变更的原票，请先更新发票数据后再重新核对。",
      actionLabel: "更新发票数据",
      actionType: "refreshInvoices",
    };
  }
  if (props.statusText === "未识别" || props.statusText === "未识别清单") {
    return {
      level: "warn",
      text: "目录中有文件但暂未识别为标准账单或清单，请打开资料目录核对原件或版式设置。",
      actionLabel: props.folder?.status === "present" ? "打开资料目录" : undefined,
      actionType: props.folder?.status === "present" ? "folder" : undefined,
    };
  }
  return null;
});

function runGuidanceAction(type?: "settings" | "refreshInvoices" | "folder"): void {
  if (type === "settings") emit("openCompanySettings");
  else if (type === "refreshInvoices") emit("refreshInvoices");
  else if (type === "folder") emit("openFolder");
}

function focusRoot(): void {
  container.value?.focus({ preventScroll: true });
}

defineExpose({ focusRoot });
</script>

<template>
  <section ref="container" tabindex="-1" class="review-detail review-detail--full" :aria-label="`${month} ${REVIEW_LABELS[kind]} 核对明细`">
    <header class="review-detail__head">
      <div class="review-detail__title">
        <div class="review-detail__nav">
          <button type="button" class="ghost" @click="emit('back')">← 返回月度核对</button>
          <button v-if="fromVoucher" type="button" class="ghost" @click="emit('backToVoucher')">← 返回凭证草稿</button>
        </div>
        <h3>
          {{ heading }}
          <span class="tag">{{ statusText }}</span>
        </h3>
        <p class="muted">{{ company.name }}</p>
      </div>
      <div class="actions">
        <button v-if="folder?.status === 'present'" type="button" @click="emit('openFolder')">打开资料目录</button>
        <button v-if="markAction" type="button" :disabled="saving || pending || bankStale" @click="emit('markMonth')">{{ markAction }}</button>
        <button type="button" :disabled="pending || saving" :aria-busy="pending" @click="emit('refresh')">
          {{ pending ? "核对中…" : "重新核对" }}
        </button>
      </div>
    </header>

    <div
      v-if="stateGuidance"
      class="overview-notice"
      :class="{ 'overview-notice--warn': stateGuidance.level === 'warn' }"
      role="status"
    >
      <span>{{ stateGuidance.text }}</span>
      <button
        v-if="stateGuidance.actionLabel"
        type="button"
        @click="runGuidanceAction(stateGuidance.actionType)"
      >{{ stateGuidance.actionLabel }}</button>
    </div>

    <p v-if="sourceReason" class="overview-notice overview-notice--warn" role="status">
      <span>来源提示：{{ sourceReason }}</span>
    </p>

    <MonthReviewBankDetail
      v-if="kind === 'bank' || kind === 'receipt'"
      :company="company"
      :month="month"
      :mode="kind"
      :keyword="keyword"
      :compare-details="compareDetails"
      :can-allocate="Boolean(review)"
      :busy="pending || saving"
      @update:keyword="emit('update:keyword', $event)"
      @allocate="emit('allocate', $event)"
      @stale-change="bankStale = $event"
    />

    <MonthReviewInvoiceDetail
      v-else-if="kind === 'input' || kind === 'output'"
      :company="company"
      :kind="kind"
      :month="month"
      :keyword="keyword"
      :details="compareDetails"
      :can-allocate="Boolean(review)"
      :busy="pending || saving"
      @update:keyword="emit('update:keyword', $event)"
      @sale-plan="emit('salePlan', $event)"
      @allocate="emit('allocate', $event)"
    />

    <MonthReviewDeductionDetail
      v-else-if="kind === 'deduction'"
      :month="month"
      :keyword="keyword"
      :statistics="statistics"
      :details="compareDetails"
      :busy="pending || saving"
      @update:keyword="emit('update:keyword', $event)"
    />

    <section v-else-if="kind === 'payroll'" class="review-simple-detail" aria-label="月度社保确认明细">
      <div class="overview-notice">
        <span>
          <template v-if="payroll?.confirmed[month]">
            已确认 {{ month }} 社保：单位 <strong>{{ payroll.confirmed[month]!.单位部分 }}</strong> · 个人 <strong>{{ payroll.confirmed[month]!.个人部分 }}</strong> · 来源 {{ payroll.confirmed[month]!.来源 }}。
          </template>
          <template v-else>
            {{ month }} 暂未确认社保金额；请核对所属期及社保原件后，在「做账 › 工资社保」唯一编辑器中确认写入。
          </template>
          付款情况需另行核对银行流水。
        </span>
        <button type="button" class="primary" @click="emit('openPayrollModule')">前往工资社保 →</button>
      </div>
    </section>

    <section v-else-if="kind === 'expense'" class="review-simple-detail" aria-label="月度费用报销明细">
      <div class="overview-notice">
        <span>请核对 {{ month }} 费用报销附件。空目录只表示尚未发现附件，确认无发生不会改动原始文件或已生成凭证。</span>
        <button v-if="folder?.status === 'present'" type="button" @click="emit('openFolder')">查看报销目录 →</button>
      </div>
    </section>
  </section>
</template>
