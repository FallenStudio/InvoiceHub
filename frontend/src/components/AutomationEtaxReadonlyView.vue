<script setup lang="ts">
const emit = defineEmits<{ navigate: [path: string] }>();

const SAFETY_ZONES = [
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
</script>

<template>
  <section class="auto-subview" aria-label="电税只读取数与对账工作台">
    <div class="banner banner--note auto-redline" role="status">
      <strong>边界声明：本模块永久不做自动正式申报。</strong>
      <span>仅规划基于用户本机已登录真浏览器的低频单次防御性只读取数与申报前差异对照；后端采集引擎（BE-P4-06 / AUTO-04）尚未接入，当前展示已冻结的安全分级与对账范围。</span>
    </div>

    <div class="auto-zones-grid">
      <article v-for="card in SAFETY_ZONES" :key="card.zone" class="settings-card">
        <div class="settings-card__head">
          <h4>{{ card.zone }}</h4>
          <span class="tag" :class="card.tone">{{ card.zone.split(" · ")[0] }}</span>
        </div>
        <ul class="auto-bullet-list">
          <li v-for="text in card.items" :key="text">{{ text }}</li>
        </ul>
      </article>
    </div>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>当前可用替代路径</h4>
          <p>在 BE-P4-06 后端接入前，可先使用已落地的公开税务知识库与本地公司税费记录完成申报前核对。</p>
        </div>
      </div>
      <div class="settings-actions">
        <button type="button" class="primary" @click="emit('navigate', '/bookkeeping?workflow=tax')">
          前往税务测算与政策知识库
        </button>
        <button type="button" class="ghost" @click="emit('navigate', '/bookkeeping')">
          返回凭证生成
        </button>
      </div>
    </article>
  </section>
</template>
