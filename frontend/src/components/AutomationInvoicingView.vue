<script setup lang="ts">
import type { Company } from "../api/types";
import { useModulesStore } from "../stores/modules";
import { companySourceKey } from "../stores/companies";
import DraftDesk from "./invoicing/DraftDesk.vue";
import WorkspaceIcon from "./WorkspaceIcon.vue";

const props = defineProps<{ company?: Company }>();
const emit = defineEmits<{ navigate: [path: string] }>();
const modules = useModulesStore();

const SIX_STEP_GUARDRAILS = [
  { step: "1", title: "只读前置探测", desc: "核验公司纳税人身份、含税口径、可用额度与目标空白官方模板或已登录蓝字页状态。" },
  { step: "2", title: "离线零写预演", desc: "纯 Decimal 校验 INV-B01–B10 与防卖超预警，产出结构化任务包与三层解释，不改动任何发票。" },
  { step: "3", title: "显式人工确认", desc: "人工核对品名、19 位税收编码、税率、特定业务要素与购方税号，缺失信息立即阻断不猜测。" },
  { step: "4", title: "模板填充 / 草稿暂存", desc: "就地填充官方 pt:20260401（4 表）或 mx;20250501（2 表）空白模板，或仅存草稿并分段保存。" },
  { step: "5", title: "精确等值读回验收", desc: "逐行严格比对 *简称*品名、规格单位、数量单价金额与合计（误差上限 0.01），严禁子串通过。" },
  { step: "6", title: "人工正式开具与回流", desc: "最终预览与点击「发票开具 / 批量开具」永远由人工完成；开出后将销项票归档并回流成本台账核销。" },
] as const;

function openCostInvoicing(): void {
  if (props.company) {
    modules.select("costs", { kind: "company", companyId: props.company.id });
  }
  emit("navigate", "/costs");
}
</script>

<template>
  <section class="auto-subview" aria-label="自动化开票工作台">
    <div class="banner banner--note auto-redline" role="status">
      <strong>安全红线：绝不自动点击「发票开具」或「批量开具」。</strong>
      <span>系统与外部 Agent 仅完成前置合规校验、官方导入模板就地填充与草稿读回核对；正式核发权永久保留给人工。</span>
    </div>

    <div class="draft-block">
      <article class="settings-card">
        <div class="settings-card__head">
          <div>
            <h4>通道 A：从成本分析「开票参考」一键组装任务包并填充官方模板</h4>
            <p>已打通确定性开票引擎与双官方多表模板；在成本分析勾选待开品目后可直接预检并导出导入文件。</p>
          </div>
          <span class="tag pill-ok">已就绪</span>
        </div>
        <ul class="auto-bullet-list">
          <li>支持官方批量开票导入模板（pt:20260401 四表关联，保留隐藏版本/字典表与下拉验证）。</li>
          <li>支持官方蓝字项目明细导入模板（mx;20250501 双表，自动剥离分类简称、正数折扣折算）。</li>
          <li>内置 INV-B01–B10 与 7 类特定业务前置门禁（单票超 2000 行预警、超 5000 行阻断）。</li>
          <li>配套脱敏 Agent Skill：docs/skills/etax-batch-invoice-template/SKILL.md。</li>
        </ul>
        <div class="settings-actions">
          <button type="button" class="primary" @click="openCostInvoicing">
            <WorkspaceIcon name="costs" />前往成本分析「开票参考」发起预估开票
          </button>
          <button type="button" class="ghost" @click="emit('navigate', '/settings#agent')">
            配置本机 Agent 与 MCP
          </button>
        </div>
      </article>

      <article class="settings-card">
        <div class="settings-card__head"><h4>通道 B · 本地公司单票开票草稿</h4></div>
        <p class="muted">选行预演 → 核对草稿 → 人工开具后回采 → 确认回写。仅处理企业购方的应税蓝字单票。</p>
        <p v-if="!company" class="overview-notice">请从左侧选择一家本地公司。</p>
        <p v-else-if="company.bound_source_roles?.length || company.subdirs?.some(d=>d.source_kind==='server_source')" class="overview-notice">服务器来源只读，请选择本地公司管理档案和单票草稿。</p>
        <DraftDesk v-else :key="companySourceKey(company, ['cost_invoice_dir','issued_invoice_dir'])" :id="company.id" @costs="openCostInvoicing" />
        <div class="settings-actions">
          <button type="button" class="ghost" @click="emit('navigate', '/bookkeeping?workflow=etax-readonly')">
            查看电税防御性只读安全边界
          </button>
        </div>
      </article>
    </div>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>统一六步受控自动化协议</h4>
          <p>所有挂载在「自动化」下的开票与财税流程均执行同一前置探针、零写预演与人工终态守门。</p>
        </div>
      </div>
      <div class="auto-steps-grid">
        <div v-for="item in SIX_STEP_GUARDRAILS" :key="item.step" class="auto-step-card">
          <span class="auto-step-card__num">{{ item.step }}</span>
          <div>
            <strong>{{ item.title }}</strong>
            <p>{{ item.desc }}</p>
          </div>
        </div>
      </div>
    </article>
  </section>
</template>
