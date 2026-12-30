<script setup lang="ts">
import { computed, provide, ref, watch } from "vue";
import type { Company, LedgerPayload } from "../api/types";
import { request } from "../api/client";
import { errorText } from "../format";
import { VIEW_ACTIVE } from "../modules";
import { companySourceKey, useCompaniesStore } from "../stores/companies";
import { useModulesStore } from "../stores/modules";
import MonthReview from "./MonthReview.vue";
import AutomationEtaxReadonlyView from "./AutomationEtaxReadonlyView.vue";
import AutomationInvoicingView from "./AutomationInvoicingView.vue";
import CompanyVouchers from "./CompanyVouchers.vue";
import CompanyTax from "./CompanyTax.vue";
import CompanyPayroll from "./CompanyPayroll.vue";
import CompanyCompare from "./CompanyCompare.vue";
import CompanyCostsV2 from "./CompanyCostsV2.vue";
import BookkeepingMapping from "./BookkeepingMapping.vue";
import BookkeepingSetup from "./BookkeepingSetup.vue";
import TaxKnowledgeBase from "./TaxKnowledgeBase.vue";
import WorkspaceConsistency from "./WorkspaceConsistency.vue";
import WorkspaceDocuments from "./WorkspaceDocuments.vue";
import WatchSwitchConfirm from "./WatchSwitchConfirm.vue";
import WorkspaceIcon from "./WorkspaceIcon.vue";
import WsInfoTip from "./WsInfoTip.vue";
import MonthPicker from "./MonthPicker.vue";


const props = withDefaults(
  defineProps<{
    company: Company;
    view: string;
    label: string;
    active: boolean;
    recovery: boolean;
    relation?: string;
    reviewMonth?: string;
    reviewKind?: string;
    reviewUntil?: string;
    reviewKeyword?: string;
    reviewFrom?: string;
  }>(),
  { reviewMonth: "", reviewKind: "", reviewUntil: "", reviewKeyword: "", reviewFrom: "" },
);
const emit = defineEmits<{ navigate: [path: string]; stateChanged: [] }>();
const companies = useCompaniesStore();
const modules = useModulesStore();
const company = computed(() => props.company);
const book = computed(() => modules.book[props.company.id]);
const visible = (id: string) => props.active && props.view === id;
provide(VIEW_ACTIVE, computed(() => props.active));
const opened = ref(new Set<string>());
const compareViews = ["payable", "inventory", "deduction", "stock", "receivable"];
const compareActive = computed(() => props.active && compareViews.includes(props.view));
const relation = ref("deduction");
const compact = ref(false);
const switching = ref(false);
const taxSubSection = ref<"records" | "library" | "matches">("records");
const refreshKey = (id: string) => modules.refresh[props.company.id + ":" + id] ?? 0;
watch([() => props.active, () => props.view, () => props.relation], () => {
  switching.value = false;
  if (!props.active) return;
  // Both inventory entries and the folder shortcut must use the same comparison instance.
  if (compareActive.value) {
    compact.value = props.view === "stock";
    relation.value = compact.value ? "inventory" : props.relation || props.view;
    opened.value.add("compare");
  } else opened.value.add(props.view);
}, { immediate: true });

const ledger = ref<LedgerPayload>();
const monthError = ref("");
watch(() => opened.value.has("monthly") && [companySourceKey(props.company), refreshKey("monthly")].join(":"), async (key, _, cleanup) => {
  if (!key) return;
  const controller = new AbortController();
  cleanup(() => controller.abort());
  ledger.value = undefined;
  monthError.value = "";
  try {
    const value = await request<LedgerPayload>(`/api/v1/companies/${encodeURIComponent(props.company.id)}/ledger?granularity=month`, { signal: controller.signal });
    if (!controller.signal.aborted) ledger.value = value;
  } catch (error) { if (!controller.signal.aborted) monthError.value = errorText(error); }
}, { immediate: true });

const owner = computed(() => companies.companies.find(item => item.id === companies.list?.monitored_company_id && item.monitored));
const watched = computed(() => owner.value?.subdirs.find(dir => dir.key === owner.value?.monitored_subdir_key));
const targetId = computed(() => owner.value?.id === props.company.id && watched.value && !watched.value.hidden
  && watched.value.source_kind !== "server_source" && !props.company.bound_source_roles?.includes(watched.value.key)
  ? companies.list?.target_id : undefined);
const switchPath = computed(() => props.company.subdirs.find(dir => dir.key === "cost_invoice_dir" && !dir.hidden
  && dir.status === "present" && dir.source_kind !== "server_source" && !props.company.bound_source_roles?.includes(dir.key))?.path);

const companyNotesReadonlyReason = computed(() => {
  const item = company.value;
  if (!item) return "";
  if (item.bound_source_roles?.length || item.subdirs?.some(dir => dir.source_kind === "server_source")) {
    return "当前公司绑定了只读服务器来源，不支持本公司资料夹解读笔记；可切回「全局解读笔记」查阅或归档脱敏笔记。";
  }
  if (item.root_status !== "present") {
    return "当前公司资料夹不存在或暂不可用，无法读写本公司解读笔记；可切回「全局解读笔记」。";
  }
  return "";
});
</script>

<template>
  <section class="workspace-module workspace-module--native" :aria-label="label ? `${label}工作区` : `${company.name}业务工作区`">
    <header class="module-context module-context--tools" :data-guide-anchor="view === 'voucher' ? 'bookkeeping-header' : undefined">
      <div>
        <p class="crumb">{{ company.name }} › {{ label }}</p>
        <h2>{{ label }}<template v-if="view === 'voucher' && book?.month"> · {{ book.month }}</template></h2>
      </div>
      <div v-if="visible('voucher') && book" class="module-context__tools">
        <WsInfoTip text="所属期决定凭证进哪个月的草稿；记账日期必须落在所属期内。导出只导出审核通过的凭证。" label="所属期与导出说明" />
        <template v-if="book.months.length">
          <MonthPicker v-model="book.month" label="做账所属期" :marked="book.months" :only="true" />
          <button v-if="book.month" type="button" class="ghost" @click="book.month = ''">全部月份</button>
        </template>
        <button type="button" class="primary" :disabled="!book.exportable" @click="book.exportTick++">导出凭证（{{ book.approved }}）</button>
      </div>
    </header>
    <div v-if="opened.has('monthly')" v-show="visible('monthly')">
      <p v-if="monthError" class="banner banner--error" role="alert">{{ monthError }}</p>
      <MonthReview
        v-if="ledger"
        :company="company"
        :ledger="ledger"
        end=""
        routed
        :route-month="reviewMonth"
        :route-kind="reviewKind"
        :route-until="reviewUntil"
        :route-keyword="reviewKeyword"
        :route-from="reviewFrom"
        @navigate="emit('navigate', $event)"
      />
      <p v-else-if="!monthError" class="muted" role="status">正在读取月度核对数据…</p>
    </div>
    <div class="bookkeeping-workspace" :data-guide-anchor="view === 'voucher' ? 'voucher-workspace' : undefined" v-show="['voucher','salary','mapping','setup','tax','stock','payable','receivable','inventory','deduction'].includes(view)">
      <CompanyVouchers v-if="opened.has('voucher')" v-show="visible('voucher')" :key="refreshKey('voucher')" :company="company" layout="split" :active="visible('voucher')" />
      <CompanyCompare v-if="opened.has('compare')" v-show="compareActive" :key="refreshKey('compare')" :company="company" :relation="relation" :compact-inventory="compact" :active="compareActive" />
      <CompanyPayroll v-if="opened.has('salary')" v-show="visible('salary')" :key="refreshKey('salary')" :company="company" :month="book?.month" />
      <BookkeepingMapping v-if="opened.has('mapping')" v-show="visible('mapping')" :key="refreshKey('mapping')" :company="company" :active="visible('mapping')" @state-changed="emit('stateChanged')" />
      <BookkeepingSetup v-if="opened.has('setup')" v-show="visible('setup')" :key="refreshKey('setup')" :company="company" :active="visible('setup')" @state-changed="emit('stateChanged')" />
      <div v-if="opened.has('tax')" v-show="visible('tax')" :key="refreshKey('tax')">
        <div class="tabs tax-kb-subtabs" role="tablist" aria-label="税费与公开政策">
          <button
            type="button"
            role="tab"
            :aria-selected="taxSubSection === 'records'"
            @click="taxSubSection = 'records'"
          >税费记录与手工测算</button>
          <button
            type="button"
            role="tab"
            :aria-selected="taxSubSection === 'library'"
            @click="taxSubSection = 'library'"
          >公开税法知识库</button>
          <button
            type="button"
            role="tab"
            :aria-selected="taxSubSection === 'matches'"
            @click="taxSubSection = 'matches'"
          >本公司政策候选</button>
        </div>
        <CompanyTax v-show="taxSubSection === 'records'" :company="company" :start="book?.month" :end="book?.month" />
        <TaxKnowledgeBase
          v-if="taxSubSection !== 'records'"
          :company-id="company.id"
          :company-name="company.name"
          :company-taxpayer-label="company.current_taxpayer_label || null"
          :company-notes-readonly-reason="companyNotesReadonlyReason"
          embedded
          :initial-mode="taxSubSection === 'matches' ? 'matches' : 'library'"
          @open-settings="emit('navigate', '/settings#tax-kb')"
        />
      </div>
    </div>
    <div v-if="opened.has('costs')" v-show="visible('costs')" class="module-company-content cost-workspace">
      <CompanyCostsV2 :key="refreshKey('costs')" :company="company" :active="visible('costs')" />
    </div>
    <div v-if="opened.has('invoicing')" v-show="visible('invoicing')">
      <AutomationInvoicingView :key="refreshKey('invoicing')" :company="company" @navigate="emit('navigate', $event)" />
    </div>
    <div v-if="opened.has('etax-readonly')" v-show="visible('etax-readonly')">
      <AutomationEtaxReadonlyView :key="refreshKey('etax-readonly')" :company="company" @navigate="emit('navigate', $event)" />
    </div>
    <div v-if="opened.has('consistency')" v-show="visible('consistency')">
      <WorkspaceConsistency :key="refreshKey('consistency')" :company="company" :active="visible('consistency')" :recovery="recovery" @navigate="emit('navigate', $event)" />
    </div>
    <div v-if="opened.has('documents')" v-show="visible('documents')">
      <WorkspaceDocuments v-if="targetId" :key="[targetId, watched?.key, refreshKey('documents')].join(':')"
        :active="visible('documents')" :company-id="company.id" :target-id="targetId" :dir-key="watched!.key" @state-changed="emit('stateChanged')" />
      <div v-else class="module-empty">
        <WorkspaceIcon name="folder" />
        <h2>单据仅支持当前监控目录</h2>
        <p>当前监控目录为 {{ owner?.name || '未关联公司' }} · {{ watched?.label || companies.list?.watch_dir || '未设置' }}</p>
        <button v-if="owner && owner.id !== company.id" type="button" @click="companies.selectCompany(owner.id)">切回监控公司</button>
        <button v-if="switchPath" type="button" @click="switching = true">设为监控目录</button>
        <WatchSwitchConfirm v-if="switching && switchPath" :path="switchPath" @done="switching = false" @cancel="switching = false" />
      </div>
    </div>
  </section>
</template>
