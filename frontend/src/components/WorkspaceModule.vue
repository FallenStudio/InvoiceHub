<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  AUTOMATION_WORKFLOWS,
  parseAutomationWorkflow,
  type AutomationWorkflowId,
  type ModuleId,
} from "../modules";
import { useCompaniesStore } from "../stores/companies";
import { useModulesStore } from "../stores/modules";
import AutomationEtaxReadonlyView from "./AutomationEtaxReadonlyView.vue";
import AutomationInvoicingView from "./AutomationInvoicingView.vue";
import ClassicModuleView from "./ClassicModuleView.vue";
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
import WorkspaceOcr from "./WorkspaceOcr.vue";
import WorkspaceSettings from "./WorkspaceSettings.vue";
import WatchSwitchConfirm from "./WatchSwitchConfirm.vue";
import WorkspaceIcon from "./WorkspaceIcon.vue";
import MonthPicker from "./MonthPicker.vue";

const props = defineProps<{ module: ModuleId; path: string; label: string; active: boolean; recovery: boolean }>();
const emit = defineEmits<{
  navigate: [path: string];
  appearance: [];
  stateChanged: [];
  openFeedback: [kind?: "bug" | "feature"];
  openServerConnect: [];
  openServerPanel: [sourceId: string];
}>();
const route = useRoute();
const router = useRouter();
const modules = useModulesStore();
const companies = useCompaniesStore();
const selection = computed(() => modules.selections[props.module]);
const company = computed(() => companies.companies.find(item => item.id === selection.value?.companyId));
const subdir = computed(() => company.value?.subdirs.find(item => item.key === selection.value?.dirKey));
const section = ref("voucher");
const opened = ref(new Set(["voucher"]));
const visitedCompanies = ref(new Set<string>());
watch(() => company.value?.id, id => { if (id) visitedCompanies.value.add(id); }, { immediate: true });
const switching = ref(false);
const bookTabs = [{ id: "voucher", label: "凭证" }, { id: "stock", label: "库存" }, { id: "salary", label: "工资社保" }, { id: "tax", label: "税费" }, { id: "mapping", label: "映射规则" }, { id: "setup", label: "账套设置" }];
function selectSection(id: string): void { section.value = id; opened.value.add(id); }

// Automation sub-workflow state (AUTO-01): defaults to "bookkeeping" (凭证生成) so /bookkeeping
// preserves all 6 existing bookkeeping tabs & company-keyed caches without regression.
const automationWorkflow = ref<AutomationWorkflowId>(
  props.module === "bookkeeping" ? parseAutomationWorkflow(route.query.workflow) : "bookkeeping",
);
watch(
  () => [route.name, route.query.workflow] as const,
  ([name, wf]) => {
    if (props.module === "bookkeeping" && name === "bookkeeping") {
      automationWorkflow.value = parseAutomationWorkflow(wf);
    }
  },
);
watch(
  () => modules.refresh.bookkeeping ?? 0,
  () => {
    if (props.module !== "bookkeeping") return;
    const destination = modules.destinations.bookkeeping;
    if (!destination) return;
    delete modules.destinations.bookkeeping;
    try {
      const parsed = new URL(destination, location.origin);
      automationWorkflow.value = parseAutomationWorkflow(parsed.searchParams.get("workflow"));
    } catch {
      // Ignore malformed destination.
    }
  },
);
const activeWorkflowMeta = computed(
  () => AUTOMATION_WORKFLOWS.find((item) => item.id === automationWorkflow.value) ?? AUTOMATION_WORKFLOWS[0]!,
);
const automationNeedsCompany = computed(
  () => props.module === "bookkeeping" && automationWorkflow.value === "bookkeeping",
);
function selectAutomationWorkflow(id: AutomationWorkflowId): void {
  automationWorkflow.value = id;
  if (route.name === "bookkeeping") {
    const query: Record<string, string> = {};
    if (props.recovery) query.no_skin = "1";
    if (id !== "bookkeeping") query.workflow = id;
    void router.replace({ name: "bookkeeping", query });
  }
}

const EXTENSION_SLOTS = [
  {
    id: "bank-import",
    title: "银行流水与回单辅助导入（BANK-01）",
    status: "规划中",
    desc: "支持 OFD / OCR 流水解析、余额链强校验与通用回单版式自动归集，接入同一零写预演确认协议。",
    actionLabel: "返回首页查看银行目录",
    actionPath: "/",
  },
  {
    id: "agent-curation",
    title: "Agent 辅助导入与逐格纠错审校台（AGENT-04）",
    status: "规划中",
    desc: "由已配对外部 Agent 起草版式映射或复杂分录候选，先经确定性校验后进入暂存区，由人工逐条确认落盘。",
    actionLabel: "前往 Agent 与 MCP 设置",
    actionPath: "/settings#agent",
  },
  {
    id: "monthly-close",
    title: "财税六步月度结账引导与合成演练沙箱（AUTO-03）",
    status: "规划中",
    desc: "面向初学者与实务会计的渐进式三层解释卡、票-账-银-税四方勾稽与零风险全脱敏合成演练公司。",
    actionLabel: "浏览公开税务知识库",
    actionPath: "/tax-kb",
  },
] as const;
// Preserve CompanyTax ("records") as default subtab so existing E2E & tax flows see records immediately.
const taxSubSection = ref<"records" | "library" | "matches">("records");
watch(() => company.value?.id, () => { taxSubSection.value = "records"; });
// Legacy modules still consume the single active target. A different company must
// never relabel that data; show a deliberate handoff until its API is company-aware.
const activeSource = computed(() => !!company.value?.monitored && (!subdir.value || company.value.monitored_subdir_key === subdir.value.key));
// Settings, Documents, Consistency, OCR and all Bookkeeping tabs are now native Vue (Wave 4).
const isGlobalModule = computed(() => props.module === "settings" || props.module === "ocr");
// Costs: the company-aware V2 workbench is the default view for any registered company;
// the classic /costs frame (v1 workbook, issued snapshots) stays one tab away and still
// requires the company to be the active monitor target.
const costSection = ref<"v2" | "classic">("v2");
const classicVisible = computed(() => props.module === "costs" && costSection.value === "classic" && activeSource.value);
const book = computed(() => company.value ? modules.book[company.value.id] : undefined);
const visibleDirs = computed(() => company.value?.subdirs.filter(item => !item.hidden) ?? []);
const presentDirs = computed(() => visibleDirs.value.filter(item => item.status === "present").length);
const switchPath = computed(() => subdir.value?.path ?? company.value?.subdirs.find(item => item.key === "cost_invoice_dir")?.path ?? "");
</script>

<template>
  <section
    class="workspace-module"
    :class="{
      'workspace-module--settings': module === 'settings',
      'workspace-module--native': !classicVisible,
    }"
    :aria-label="`${label}工作区`"
  >
    <header
      v-if="(company || (module === 'bookkeeping' && !automationNeedsCompany)) && !isGlobalModule"
      class="module-context"
      :class="{ 'module-context--tools': module === 'bookkeeping' }"
    >
      <div>
        <p class="crumb">
          {{ company ? company.name : "自动化工作台" }} › {{ label }}<template v-if="module === 'bookkeeping'"> › {{ activeWorkflowMeta.label }}</template>
        </p>
        <h2>
          {{ module === "bookkeeping" ? activeWorkflowMeta.label : label }}<template v-if="module === 'bookkeeping' && automationWorkflow === 'bookkeeping' && book?.month"> · {{ book.month.slice(0, 4) }} 年 {{ Number(book.month.slice(5)) }} 月</template>
        </h2>
        <p class="path">
          <template v-if="company">
            {{ subdir?.path ?? company.root_path }}<template v-if="selection?.project"> · {{ selection.project }}（公司范围）</template>
          </template>
          <template v-else>{{ activeWorkflowMeta.shortDesc }}</template>
        </p>
      </div>
      <!-- Prototype bkView head: info, period picker (months that have drafts), primary export. -->
      <div v-if="module === 'bookkeeping' && automationWorkflow === 'bookkeeping' && company && book" class="module-context__tools">
        <span class="info" tabindex="0" title="所属期决定凭证进哪个月的草稿；记账日期必须落在所属期内。导出只导出审核通过的凭证。">i</span>
        <template v-if="book.months.length">
          <MonthPicker v-model="book.month" label="做账所属期" :marked="book.months" :only="true" />
          <button v-if="book.month" type="button" class="ghost" @click="book.month = ''">全部月份</button>
        </template>
        <button type="button" class="primary" :disabled="!book.exportable" :title="book.exportable ? '' : '没有审核通过的凭证，或有未保存的改动'" @click="book.exportTick += 1">导出凭证（{{ book.approved }}）</button>
      </div>
    </header>
    <div v-if="module === 'bookkeeping'" class="auto-workflow-bar" role="tablist" aria-label="自动化子栏目">
      <button
        v-for="wf in AUTOMATION_WORKFLOWS"
        :key="wf.id"
        type="button"
        role="tab"
        class="auto-workflow-bar__tab"
        :aria-selected="automationWorkflow === wf.id"
        @click="selectAutomationWorkflow(wf.id)"
      >
        <WorkspaceIcon :name="wf.icon" />
        <span>{{ wf.label }}</span>
        <span
          v-if="wf.status !== 'ready'"
          class="auto-workflow-bar__badge"
          :class="wf.status === 'preview' ? 'is-preview' : ''"
        >{{ wf.statusLabel }}</span>
      </button>
    </div>
    <WorkspaceSettings
      v-if="module === 'settings'"
      :active="active"
      :recovery="recovery"
      @open-feedback="emit('openFeedback', $event)"
      @appearance="emit('appearance')"
      @state-changed="emit('stateChanged')"
      @navigate="emit('navigate', $event)"
      @open-server-connect="emit('openServerConnect')"
      @open-server-panel="emit('openServerPanel', $event)"
    />
    <template v-else-if="module === 'ocr'">
      <header class="module-context"><h2>OCR</h2><p>全局 PaddleOCR 服务配置与单文件识别，不随公司切换</p></header>
      <WorkspaceOcr :active="active" @navigate="emit('navigate', $event)" />
    </template>
    <div v-else-if="!company && (module !== 'bookkeeping' || automationNeedsCompany)" class="module-empty">
      <WorkspaceIcon :name="module === 'bookkeeping' ? 'auto' : module === 'costs' ? 'costs' : 'folder'" />
      <h2>{{ module === "bookkeeping" ? "自动化 · 凭证生成" : label }}</h2>
      <p>从左侧选择{{ module === 'bookkeeping' ? '一家公司开始做账与凭证生成' : '公司或目录' }}。每个模块分别记住自己选中的对象和页面位置，去别的模块再回来不会丢。</p>
      <div v-if="module === 'bookkeeping'" class="ws-row-actions">
        <button type="button" class="ghost" @click="selectAutomationWorkflow('invoicing')">打开自动化开票</button>
        <button type="button" class="ghost" @click="selectAutomationWorkflow('tax')">浏览公开税务知识库与 12366 问答</button>
      </div>
    </div>
    <div v-if="module === 'bookkeeping' && automationWorkflow === 'invoicing'" class="module-company-content">
      <AutomationInvoicingView :company="company" @navigate="emit('navigate', $event)" />
    </div>
    <div v-else-if="module === 'bookkeeping' && automationWorkflow === 'etax-readonly'" class="module-company-content">
      <AutomationEtaxReadonlyView @navigate="emit('navigate', $event)" />
    </div>
    <div v-else-if="module === 'bookkeeping' && automationWorkflow === 'tax'" class="module-company-content bookkeeping-workspace">
      <template v-if="company">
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
          >本公司适用政策</button>
        </div>
        <CompanyTax v-if="taxSubSection === 'records'" :company="company" :start="book?.month" :end="book?.month" />
        <TaxKnowledgeBase
          v-else
          :company-id="company.id"
          :company-name="company.name"
          :company-taxpayer-label="company.current_taxpayer_label || null"
          embedded
          :initial-mode="taxSubSection === 'matches' ? 'matches' : 'library'"
          @open-settings="emit('navigate', '/settings#tax-kb')"
        />
      </template>
      <TaxKnowledgeBase
        v-else
        embedded
        initial-mode="library"
        @open-settings="emit('navigate', '/settings#tax-kb')"
      />
    </div>
    <div v-else-if="module === 'bookkeeping' && automationWorkflow === 'extensions'" class="module-company-content">
      <section class="auto-subview" aria-label="可扩展自动化槽位">
        <div class="banner banner--note" role="status">
          <strong>声明式自动化注册表：</strong>后续受控工作流将按同一安全协议（只读探测 → 零写预演 → 人工确认 → 审计追踪）逐步接入本栏。
        </div>
        <div class="auto-zones-grid">
          <article v-for="slot in EXTENSION_SLOTS" :key="slot.id" class="settings-card">
            <div class="settings-card__head">
              <h4>{{ slot.title }}</h4>
              <span class="tag">{{ slot.status }}</span>
            </div>
            <p class="muted">{{ slot.desc }}</p>
            <div class="settings-actions">
              <button type="button" class="ghost" @click="emit('navigate', slot.actionPath)">{{ slot.actionLabel }}</button>
            </div>
          </article>
        </div>
      </section>
    </div>
    <div v-if="module === 'bookkeeping' && automationWorkflow === 'bookkeeping' && company" class="module-company-content bookkeeping-workspace" :class="{ 'bookkeeping-workspace--classic': classicVisible }">
      <!-- Only step 1 has a company-level fact here (subdir presence); later steps stay neutral
           rather than guessing draft state that CompanyVouchers owns. -->
      <div class="bookkeeping-flow" aria-label="做账流程">
        <div :class="presentDirs === visibleDirs.length ? 'done' : 'warn'"><b><i>{{ presentDirs === visibleDirs.length ? "✓" : "!" }}</i>资料齐全</b><small>{{ presentDirs }}/{{ visibleDirs.length }} 个文件夹有资料</small></div>
        <div v-for="(step, index) in ['生成草稿', '人工审核', '导出凭证', '导入记账软件 / 读回']" :key="step"><b><i>{{ index + 2 }}</i>{{ step }}</b><small>{{ ['生成后逐张核对', '由你确认', '只导出审核通过的', '在记账软件导入后读回核对'][index] }}</small></div>
      </div>
      <div class="tabs" role="tablist" aria-label="做账内容"><button v-for="item in bookTabs" :key="item.id" type="button" role="tab" :aria-selected="section === item.id" @click="selectSection(item.id)">{{ item.label }}</button></div>
      <!-- Company-keyed caches prevent switching the sidebar from retaining another
           company's draft UI. Returning to a company restores its existing editors. -->
      <template v-for="item in companies.companies" :key="`${item.id}:${modules.refresh.bookkeeping ?? 0}`">
        <div v-if="visitedCompanies.has(item.id)" v-show="item.id === company.id">
          <CompanyVouchers v-if="opened.has('voucher')" v-show="section === 'voucher'" :company="item" layout="split" />
          <CompanyCompare v-if="opened.has('stock')" v-show="section === 'stock'" :company="item" relation="inventory" compact-inventory :active="active && item.id === company.id && section === 'stock'" />
          <CompanyPayroll v-if="opened.has('salary')" v-show="section === 'salary'" :company="item" :month="modules.book[item.id]?.month" />
          <BookkeepingMapping v-if="opened.has('mapping')" v-show="section === 'mapping'" :company="item" :active="active && item.id === company.id && section === 'mapping'" @state-changed="emit('stateChanged')" />
          <BookkeepingSetup v-if="opened.has('setup')" v-show="section === 'setup'" :company="item" :active="active && item.id === company.id && section === 'setup'" @state-changed="emit('stateChanged')" />
        </div>
      </template>
      <template v-if="section === 'tax'">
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
          >本公司适用政策</button>
        </div>
        <CompanyTax v-if="taxSubSection === 'records'" :company="company" :start="book?.month" :end="book?.month" />
        <TaxKnowledgeBase
          v-else
          :company-id="company.id"
          :company-name="company.name"
          :company-taxpayer-label="company.current_taxpayer_label || null"
          embedded
          :initial-mode="taxSubSection === 'matches' ? 'matches' : 'library'"
          @open-settings="emit('navigate', '/settings#tax-kb')"
        />
      </template>
    </div>
    <div v-if="module === 'documents' && company && activeSource" class="module-company-content">
      <WorkspaceDocuments :active="active" @state-changed="emit('stateChanged')" />
    </div>
    <div v-if="module === 'consistency' && company && activeSource" class="module-company-content">
      <WorkspaceConsistency :active="active" :recovery="recovery" />
    </div>
    <div v-if="module === 'costs' && company" class="module-company-content cost-workspace">
      <div v-if="costSection === 'classic'" class="banner banner--note cost-workspace__classic-bar" role="status">
        <span>当前处于「经典成本表（v1）」历史兼容视图（仅读取活动监控目录）。</span>
        <button type="button" @click="costSection = 'v2'">← 返回成本分析</button>
      </div>
      <template v-for="item in companies.companies" :key="`${item.id}:${modules.refresh.costs ?? 0}`">
        <CompanyCostsV2
          v-if="visitedCompanies.has(item.id)"
          v-show="item.id === company.id && costSection === 'v2'"
          :company="item"
          :active="active && item.id === company.id && costSection === 'v2'"
          :show-classic-entry="true"
          @open-classic="costSection = 'classic'"
        />
      </template>
    </div>
    <div v-if="company && !isGlobalModule && module !== 'bookkeeping' && !activeSource && (module !== 'costs' || costSection === 'classic')" class="module-empty">
      <WorkspaceIcon name="folder" /><h2>{{ company.name }} · {{ label }}</h2><p>当前模块仍读取监控目录。所选公司或目录尚未接入此模块，不能展示其它目录的结果。</p>
      <button v-if="switchPath" type="button" @click="switching = true">设为监控目录后使用</button>
      <WatchSwitchConfirm v-if="switching" :path="switchPath" @done="switching = false" @cancel="switching = false" />
    </div>
    <ClassicModuleView v-if="module === 'costs'" v-show="classicVisible" :module="module" :path="path" :label="label" :active="active && classicVisible" :recovery="recovery" @navigate="emit('navigate', $event)" @appearance="emit('appearance')" @state-changed="emit('stateChanged')" />
  </section>
</template>
