<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import type { BankAccountView, BankIssueView, BankReceiptView, BankTransactionRow, PreviewRef } from "../api/types";
import { money } from "../format";

const props = defineProps<{
  row: BankTransactionRow;
  account?: BankAccountView | null;
  receipt?: BankReceiptView | null;
  issues?: BankIssueView[];
}>();

const emit = defineEmits<{
  close: [];
  openPreview: [payload: { label: string; preview: PreviewRef }];
}>();

const closeBtn = ref<HTMLButtonElement | null>(null);

function onKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape") {
    event.preventDefault();
    emit("close");
  }
}

onMounted(() => {
  window.addEventListener("keydown", onKeydown);
  closeBtn.value?.focus();
});
onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
});
</script>

<template>
  <div class="bank-drawer-layer">
    <div class="bank-drawer__backdrop" role="presentation" aria-label="点击关闭流水详情" @click="emit('close')" />
    <aside class="bank-drawer" role="dialog" aria-modal="true" :aria-label="`流水详情 · ${row.booking_date}`">
      <header class="bank-drawer__head">
        <div>
          <p class="muted mono">{{ row.booking_date }} · {{ account?.label || row.currency }}</p>
          <h3>{{ row.counterparty || row.details || "银行流水明细" }}</h3>
        </div>
        <button ref="closeBtn" type="button" class="source-preview__close" aria-label="关闭流水详情" @click="emit('close')">×</button>
      </header>

      <div class="bank-drawer__body">
        <div class="bank-drawer__amount-box">
          <div>
            <span class="muted">{{ row.direction === "in" ? "收入金额" : "支出金额" }}</span>
            <strong :class="row.direction === 'in' ? 'bank-num--in' : 'bank-num--out'">
              {{ row.direction === "in" ? `+${money(row.inflow)}` : `-${money(row.outflow)}` }}
            </strong>
          </div>
          <div>
            <span class="muted">交易后余额</span>
            <strong>{{ row.balance === null ? "—" : money(row.balance) }}</strong>
          </div>
        </div>

        <ul v-if="issues?.length" class="warnings">
          <li v-for="(item, idx) in issues" :key="`${item.code}-${idx}`">{{ item.message }}</li>
        </ul>

        <section class="bank-drawer__section" aria-label="交易信息">
          <h4>交易信息</h4>
          <dl class="settings-kv">
            <div class="settings-kv__row"><dt>记账日期</dt><dd class="mono">{{ row.booking_date }}</dd></div>
            <div v-if="row.value_date" class="settings-kv__row"><dt>起息日期</dt><dd class="mono">{{ row.value_date }}</dd></div>
            <div class="settings-kv__row"><dt>对方户名</dt><dd>{{ row.counterparty || "—" }}</dd></div>
            <div v-if="row.counterparty_tail || row.counterparty_bank" class="settings-kv__row">
              <dt>对方账号 / 开户行</dt>
              <dd>{{ [row.counterparty_bank, row.counterparty_tail ? `尾号 ${row.counterparty_tail}` : ""].filter(Boolean).join(" · ") }}</dd>
            </div>
            <div class="settings-kv__row"><dt>摘要 / 用途</dt><dd>{{ row.details || "—" }}</dd></div>
            <div v-if="row.txn_type" class="settings-kv__row"><dt>交易类型</dt><dd>{{ row.txn_type }}</dd></div>
            <div v-if="row.flow_no" class="settings-kv__row"><dt>银行流水号</dt><dd class="mono">{{ row.flow_no }}</dd></div>
            <div v-if="row.reference" class="settings-kv__row"><dt>业务参考号</dt><dd class="mono">{{ row.reference }}</dd></div>
            <div class="settings-kv__row">
              <dt>来源对账单</dt>
              <dd>
                <span class="mono">{{ row.source_display_name }}</span>
                <span v-if="row.page !== null" class="muted">第 {{ row.page }} 页</span>
                <span v-else-if="row.source_row !== null" class="muted">第 {{ row.source_row }} 行</span>
              </dd>
            </div>
          </dl>
          <div class="bank-drawer__actions">
            <button
              v-if="row.preview"
              type="button"
              class="primary"
              @click="emit('openPreview', { label: `${row.source_display_name} 第 ${row.page} 页`, preview: row.preview })"
            >查看对账单原件</button>
            <span v-else class="muted">当前来源为表格文件，暂不提供 PDF 原件预览。</span>
          </div>
        </section>

        <section class="bank-drawer__section" aria-label="电子回单匹配">
          <h4>电子回单匹配</h4>
          <template v-if="row.match.status === 'matched' && receipt">
            <p class="overview-notice">
              <span>已唯一匹配回单（依据：<strong>{{ row.match.method || "自动核对" }}</strong>）。回单匹配仅代表银行凭证证据关联，不代表已生成凭证。</span>
            </p>
            <dl class="settings-kv">
              <div class="settings-kv__row"><dt>回单日期</dt><dd class="mono">{{ receipt.txn_date || "—" }}</dd></div>
              <div class="settings-kv__row"><dt>付款方 → 收款方</dt><dd>{{ [receipt.payer_name || "未识别", receipt.payee_name || "未识别"].join(" → ") }}</dd></div>
              <div class="settings-kv__row"><dt>回单金额</dt><dd class="mono">{{ receipt.amount === null ? "—" : money(receipt.amount) }}</dd></div>
              <div class="settings-kv__row"><dt>用途 / 备注</dt><dd>{{ receipt.purpose || receipt.title || "—" }}</dd></div>
              <div v-if="receipt.receipt_no" class="settings-kv__row"><dt>回单编号</dt><dd class="mono">{{ receipt.receipt_no }}</dd></div>
              <div class="settings-kv__row"><dt>来源文件</dt><dd class="mono">{{ receipt.source_display_name }}<span v-if="receipt.page !== null" class="muted"> 第 {{ receipt.page }} 页</span></dd></div>
            </dl>
            <div class="bank-drawer__actions">
              <button
                v-if="receipt.preview"
                type="button"
                @click="emit('openPreview', { label: `${receipt.source_display_name} 第 ${receipt.page} 页`, preview: receipt.preview })"
              >查看回单原件</button>
            </div>
          </template>
          <p v-else-if="row.match.status === 'ambiguous'" class="overview-notice overview-notice--warn">
            检测到多份同日期/同金额候选回单，系统不猜测对应关系，请前往「回单匹配」页签人工核对。
          </p>
          <p v-else class="muted">暂未匹配到对应的电子回单，请确认回单 PDF 是否已放入本目录。</p>
        </section>
      </div>
    </aside>
  </div>
</template>
