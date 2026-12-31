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

onMounted(async () => {
  liveGuardrails.value = await fetchEtaxGuardrails();
});
</script>

<template>
  <section class="auto-subview" aria-label="电税只读核对工作台">
    <div class="banner banner--note auto-redline" role="status">
      <strong>边界声明：本模块永久不做自动正式申报。</strong>
      <span>仅用于离线暂存核对、申报前逐栏分差与申报后回执确认回写，不连接真实电子税务局、不自动提交申报。</span>
    </div>

    <article class="settings-card">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>电税只读暂存与申报前核对</h4>
          <p>绑定主体指纹 → 暂存离线只读快照 → 申报前逐栏分差与异常阻断 → 申报后回执预演与确认回写。</p>
        </div>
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
          前往税费记录与政策知识库
        </button>
        <button type="button" class="ghost" @click="emit('navigate', '/bookkeeping')">
          返回凭证草稿
        </button>
      </div>
    </article>

    <details v-if="liveGuardrails" class="ws-details-tech">
      <summary>只读安全护栏说明（禁读凭据 {{ liveGuardrails.forbidden.length }} 项 · 禁触动作 {{ liveGuardrails.blacklist.length }} 项 · 禁区模块 {{ liveGuardrails.matrix.red.length }} 项）</summary>
      <div class="etax-guardrails-detail">
        <div>
          <strong>凭据禁读区（全局硬拒）</strong>
          <p class="muted">{{ liveGuardrails.forbidden.join("、") }}</p>
        </div>
        <div>
          <strong>禁触动作词（非证据字段及独立动词值硬拒）</strong>
          <p class="muted">{{ liveGuardrails.blacklist.join("、") }}</p>
        </div>
        <div>
          <strong>受控只读参考</strong>
          <p class="muted">{{ liveGuardrails.matrix.yellow.join("、") }}</p>
        </div>
        <div>
          <strong>永久禁区模块（严禁自动申报、作废、缴款与签收）</strong>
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
