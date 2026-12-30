<script setup lang="ts">
import type { Company } from "../api/types";
import { companySourceKey } from "../stores/companies";
import DraftDesk from "./invoicing/DraftDesk.vue";
import WorkspaceIcon from "./WorkspaceIcon.vue";

defineProps<{ company?: Company }>();
const emit = defineEmits<{ navigate: [path: string] }>();

function openCostInvoicing(): void {
  emit("navigate", "/costs");
}
</script>

<template>
  <section class="auto-subview" aria-label="开票草稿工作台">
    <div class="banner banner--note auto-redline" role="status">
      <strong>安全边界：绝不自动点击「发票开具」或「批量开具」。</strong>
      <span>仅支持前置核对、官方导入模板填充与单票草稿准备；正式开票永远由人工确认完成。</span>
    </div>

    <div class="draft-block">
      <article class="settings-card">
        <div class="settings-card__head settings-card__head--split">
          <div>
            <h4>单票开票草稿</h4>
            <p>选行预演 → 核对草稿 → 人工开具后回采 → 确认回写（仅处理企业购方应税蓝字单票）。</p>
          </div>
          <div class="settings-actions">
            <button type="button" class="ghost" @click="openCostInvoicing">
              <WorkspaceIcon name="costs" />从成本分析批量预估开票
            </button>
          </div>
        </div>
        <p v-if="!company" class="overview-notice">请从左侧选择一家本地公司。</p>
        <p v-else-if="company.bound_source_roles?.length || company.subdirs?.some(d=>d.source_kind==='server_source')" class="overview-notice">服务器来源只读，请选择本地公司管理档案和单票草稿。</p>
        <DraftDesk v-else :key="companySourceKey(company, ['cost_invoice_dir','issued_invoice_dir'])" :id="company.id" @costs="openCostInvoicing" />
      </article>

      <details class="ws-details-tech">
        <summary>批量模板说明与合规前置核对</summary>
        <ul class="auto-bullet-list">
          <li>在「经营 › 成本分析 › 开票参考」中勾选待开品目，可直接生成电子税务局批量开票导入表或蓝字项目明细表。</li>
          <li>导出前会自动核对纳税人身份、含税口径、税收编码与库存可开数量，信息缺失时即时提示而不代为猜测。</li>
          <li>正式开具后将销项发票放回本公司「开具发票」目录，成本台账即可自动回流核销。</li>
        </ul>
      </details>
    </div>
  </section>
</template>
