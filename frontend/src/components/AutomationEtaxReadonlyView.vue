<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { fetchEtaxGuardrails, type EtaxGuardrails } from "../api/etaxReadonly";
import type { Company } from "../api/types";
import { companySourceKey } from "../stores/companies";
import EtaxDesk from "./etax/EtaxDesk.vue";

const props = defineProps<{ company?: Company }>();
const emit = defineEmits<{ navigate: [path: string] }>();

const liveGuardrails = ref<EtaxGuardrails | null>(null);

const isRemoteCompany = computed(
  () =>
    !!props.company &&
    Boolean(
      props.company.bound_source_roles?.length ||
        props.company.subdirs?.some((dir) => dir.source_kind === "server_source"),
    ),
);

const FROZEN_SAFETY_ZONES = [
  {
    zone: "绿区 · 防御性只读白名单",
    tone: "pill-ok",
    items: [
      "门户零跳转概览：纳税信用等级、当前征期状态、我的提醒与待办前三列（物理禁触操作列）。",
      "税务数字账户只读指标：纳税人身份标签、当月可用发票额度与授信进度、税费种认定列表。",
      "总局 A 级官方政策公告同步至税务知识库公开白名单。",
    ],
  },
  {
    zone: "黄区 · 单次人工确认触发官方导出",
    tone: "pill-warn",
    items: [
      "在用户本机已登录真实 Chrome 会话上，按需触发一次官方全量发票 / 勾选用途确认清单导出并本地安全归集。",
      "申报前「电税预填表 vs 账面投影」只读差异对照，以及申报后完税回执 / 社保明细回填。",
      "操作前后校验纳税人主体指纹，发现跨公司身份切换弹窗立即硬熔断。",
    ],
  },
  {
    zone: "红区 · 永久物理禁区（严禁触碰）",
    tone: "pill-danger",
    items: [
      "严禁自动正式申报、更正申报、作废、缴款、退税、税务文书签收、三方协议签订或注销。",
      "严禁读取发件邮箱授权码等高敏凭据，严禁保存账号密码、Cookie 或绕过实名/验证码/人脸核验。",
      "严禁后台高频轮询或逆向重放内部私有加密接口。",
    ],
  },
] as const;

onMounted(async () => {
  liveGuardrails.value = await fetchEtaxGuardrails();
});
</script>

<template>
  <section class="auto-subview" aria-label="电税只读取数与对账工作台">
    <div class="banner banner--note auto-redline" role="status">
      <strong>边界声明：本模块永久不做自动正式申报。</strong>
      <span>当前已接入本地公司电税只读暂存、申报前逐栏分差、异常凭证红灯阻断与申报回执确认回写；不连接真实电子税务局、不自动采集或申报，也不开放 MCP 写工具。</span>
    </div>

    <article class="settings-card">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>本地公司电税只读暂存与核对工作台（BE-P4-06 / AUTO-04）</h4>
          <p>绑定非明文主体指纹 → 暂存七类离线只读快照 → 申报前逐栏分差与异常红灯核对 → 申报后回执零写预演与确认回写。</p>
        </div>
        <span class="tag pill-ok">本地后端已接入</span>
      </div>

      <p v-if="!company" class="overview-notice">
        请从左侧选择一家本地公司开始电税只读核对。
      </p>
      <p v-else-if="isRemoteCompany" class="overview-notice">
        服务器来源只读，请选择本地公司管理电税只读暂存与申报回执回写。
      </p>
      <EtaxDesk
        v-else
        :key="companySourceKey(company)"
        :company-id="company.id"
        :company-name="company.name"
        @navigate="emit('navigate', $event)"
      />

      <div class="settings-actions">
        <button type="button" class="ghost" @click="emit('navigate', '/bookkeeping?workflow=tax')">
          前往税务测算与政策知识库
        </button>
        <button type="button" class="ghost" @click="emit('navigate', '/bookkeeping')">
          返回凭证生成
        </button>
      </div>
    </article>

    <div class="auto-zones-grid">
      <article v-for="card in FROZEN_SAFETY_ZONES" :key="card.zone" class="settings-card">
        <div class="settings-card__head settings-card__head--split">
          <h4>{{ card.zone }}</h4>
          <span class="tag" :class="card.tone">{{ card.zone.split(" · ")[0] }}</span>
        </div>
        <ul class="auto-bullet-list">
          <li v-for="text in card.items" :key="text">{{ text }}</li>
        </ul>
      </article>
    </div>

    <details v-if="liveGuardrails" class="ws-details-tech">
      <summary>后端实时护栏规则（禁读区 {{ liveGuardrails.forbidden.length }} 项 · 动作黑名单词 {{ liveGuardrails.blacklist.length }} 项 · 红区模块 {{ liveGuardrails.matrix.red.length }} 项）</summary>
      <div class="etax-guardrails-detail">
        <div>
          <strong>凭据禁读区（全局硬拒）</strong>
          <p class="muted">{{ liveGuardrails.forbidden.join("、") }}</p>
        </div>
        <div>
          <strong>动作黑名单词（非证据字段及独立动词值硬拒）</strong>
          <p class="muted">{{ liveGuardrails.blacklist.join("、") }}</p>
        </div>
        <div>
          <strong>黄区人工受控只读参考</strong>
          <p class="muted">{{ liveGuardrails.matrix.yellow.join("、") }}</p>
        </div>
        <div>
          <strong>红区永久禁区模块（全局硬拒）</strong>
          <p class="muted">{{ liveGuardrails.matrix.red.join("、") }}</p>
        </div>
      </div>
    </details>
  </section>
</template>

<style>
.etax-guardrails-detail {
  display: grid;
  gap: 8px;
  margin-top: 8px;
  font-size: 12.5px;
}

.etax-guardrails-detail p {
  margin: 2px 0 0;
}
</style>
