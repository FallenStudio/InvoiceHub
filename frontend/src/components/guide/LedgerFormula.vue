<script setup lang="ts">
import { ref } from "vue";

// Pure interactive synthesis example (zero real company data, zero backend writes)
// demonstrating why 3 files count as 2 invoices and why list total differs from pretax overview.
const mode = ref<"dedup" | "tax">("dedup");
</script>

<template>
  <section class="guide-extra ledger-formula" aria-label="票面口径图解">
    <header class="guide-extra__head">
      <h4>票面数字怎么来的？</h4>
      <span>只计「成本发票」与「开具发票」两个主来源 · 差额仅供核对，不代表利润或应纳税额</span>
    </header>

    <div class="ledger-formula__eq" aria-label="票面差额公式">
      <div class="ledger-formula__term">
        <span>开具发票（主来源）</span>
        <strong>销项不含税金额</strong>
      </div>
      <span class="ledger-formula__op" aria-hidden="true">−</span>
      <div class="ledger-formula__term">
        <span>成本发票（主来源）</span>
        <strong>进项不含税金额</strong>
      </div>
      <span class="ledger-formula__op" aria-hidden="true">=</span>
      <div class="ledger-formula__term">
        <span>总览展示（按开票日期归月）</span>
        <strong>票面进销差额</strong>
      </div>
    </div>

    <div class="ledger-formula__demo">
      <div
        class="ledger-formula__demo-item"
        :style="{ opacity: mode === 'dedup' ? 1 : 0.78 }"
        @mouseenter="mode = 'dedup'"
      >
        <strong>为什么 3 个文件只算 2 张票？</strong>
        <span>同方向同票号的 PDF + XML + OFD 会合并计为 1 张，防止重复累加金额；冲突票进「未计入的发票」。</span>
      </div>
      <div
        class="ledger-formula__demo-item"
        :style="{ opacity: mode === 'tax' ? 1 : 0.78 }"
        @mouseenter="mode = 'tax'"
      >
        <strong>为什么列表合计和总览数字不一样？</strong>
        <span>列表「当前筛选合计」按价税合计（如 ¥339），总览按不含税金额（如 ¥300）；核对时先对齐月份与筛选条件。</span>
      </div>
    </div>
  </section>
</template>
