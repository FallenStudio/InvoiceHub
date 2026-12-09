<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { ModuleId } from "../modules";
import { useCompaniesStore } from "../stores/companies";
import { useModulesStore } from "../stores/modules";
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
    <header v-if="company && !isGlobalModule" class="module-context" :class="{ 'module-context--tools': module === 'bookkeeping' }">
      <div>
        <p class="crumb">{{ company.name }} › {{ label }}</p>
        <h2>{{ label }}<template v-if="module === 'bookkeeping' && book?.month"> · {{ book.month.slice(0, 4) }} 年 {{ Number(book.month.slice(5)) }} 月</template></h2>
        <p class="path">{{ subdir?.path ?? company.root_path }}<template v-if="selection?.project"> · {{ selection.project }}（公司范围）</template></p>
      </div>
      <!-- Prototype bkView head: info, period picker (months that have drafts), primary export. -->
      <div v-if="module === 'bookkeeping' && book" class="module-context__tools">
        <span class="info" tabindex="0" title="所属期决定凭证进哪个月的草稿；记账日期必须落在所属期内。导出只导出审核通过的凭证。">i</span>
        <template v-if="book.months.length">
          <MonthPicker v-model="book.month" label="做账所属期" :marked="book.months" :only="true" />
          <button v-if="book.month" type="button" class="ghost" @click="book.month = ''">全部月份</button>
        </template>
        <button type="button" class="primary" :disabled="!book.exportable" :title="book.exportable ? '' : '没有审核通过的凭证，或有未保存的改动'" @click="book.exportTick += 1">导出凭证（{{ book.approved }}）</button>
      </div>
    </header>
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
    <div v-else-if="!company" class="module-empty">
      <WorkspaceIcon :name="module === 'bookkeeping' ? 'book' : module === 'costs' ? 'costs' : 'folder'" />
      <h2>{{ label }}</h2><p>从左侧选择{{ module === 'bookkeeping' ? '一家公司开始做账' : '公司或目录' }}。每个模块分别记住自己选中的对象和页面位置，去别的模块再回来不会丢。</p>
      <button v-if="module === 'bookkeeping'" type="button" class="ghost" @click="emit('navigate', '/tax-kb')">
        浏览公开税务知识库与 12366 问答
      </button>
    </div>
    <div v-if="module === 'bookkeeping' && company" class="module-company-content bookkeeping-workspace" :class="{ 'bookkeeping-workspace--classic': classicVisible }">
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
