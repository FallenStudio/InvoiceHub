<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { Company } from "../api/types";
import { errorText } from "../format";
import { useCompaniesStore } from "../stores/companies";
import { useWorkspaceStore } from "../stores/workspace";
import { toast } from "../toast";
import CompanyDeleteModal from "./CompanyDeleteModal.vue";
import CompanyDirectories from "./CompanyDirectories.vue";
import CompanyLedger from "./CompanyLedger.vue";
import CompanyProjects from "./CompanyProjects.vue";
import CompanySettings from "./CompanySettings.vue";
import CompanyOverview from "./CompanyOverview.vue";

type Tab = "overview" | "directories" | "ledger" | "projects" | "compare" | "vouchers" | "payroll" | "settings";
const TABS: { id: Tab; label: string }[] = [
  { id: "overview", label: "总览" },
  { id: "directories", label: "目录" },
  { id: "ledger", label: "发票账簿" },
  { id: "projects", label: "项目" },
  { id: "compare", label: "账目核对" },
  { id: "vouchers", label: "凭证草稿" },
  { id: "payroll", label: "工资社保" },
  { id: "settings", label: "设置" },
];

// One company tab of the workspace home. Each section loads on first open and then stays
// mounted (hidden) so its filters, results and scroll survive switching sections or tabs.
const props = withDefaults(defineProps<{ company: Company; notice?: string; active?: boolean }>(), { active: true });
const companies = useCompaniesStore();
const workspace = useWorkspaceStore();
const tab = ref<Tab>("overview");
const history = ref<Tab[]>([]);
const deleteModalOpen = ref(false);
const pathCopied = ref(false);
let pathCopyTimer: ReturnType<typeof setTimeout> | undefined;
const currentTabLabel = computed(() => TABS.find((item) => item.id === tab.value)?.label ?? "");
const canGoBack = computed(() => history.value.length > 0 || tab.value !== "overview");

async function copyCompanyRootPath(): Promise<void> {
  const value = props.company.root_path || "";
  if (!value) return;
  try {
    if (!navigator.clipboard?.writeText) throw new Error("clipboard unavailable");
    await navigator.clipboard.writeText(value);
    pathCopied.value = true;
    clearTimeout(pathCopyTimer);
    pathCopyTimer = setTimeout(() => { pathCopied.value = false; }, 1800);
    toast("已复制公司资料夹路径");
  } catch {
    toast("复制失败，请手动选中路径复制", "error", 3200);
  }
}
function selectTab(value: Tab): void {
  const path = { compare: "/review?view=deduction", vouchers: "/bookkeeping", payroll: "/bookkeeping?view=salary" }[value as "compare" | "vouchers" | "payroll"];
  if (path) {
    window.dispatchEvent(new CustomEvent("workspace:navigate", { detail: { path } }));
    return;
  }
  if (value !== tab.value) {
    history.value.push(tab.value);
    if (history.value.length > 20) history.value.shift();
    tab.value = value;
  }
}
function goBack(): void {
  const previous = history.value.pop();
  tab.value = previous ?? "overview";
}
async function openRootFolder(): Promise<void> {
  try {
    await companies.openCompanyRoot(props.company.id);
  } catch (cause) {
    toast(errorText(cause), "error", 4000);
  }
}
function onOpenSectionEvent(event: Event): void {
  const detail = (event as CustomEvent).detail;
  if (!detail || detail.companyId !== props.company.id) return;
  const target = detail.section as Tab;
  if (TABS.some((item) => item.id === target)) selectTab(target);
}
function applyPendingSection(): void {
  const target = workspace.consumeCompanySection(props.company.id) as Tab | null;
  if (target && TABS.some((item) => item.id === target)) selectTab(target);
}
onMounted(() => {
  window.addEventListener("workspace:open-company-section", onOpenSectionEvent);
  applyPendingSection();
});
onBeforeUnmount(() => {
  clearTimeout(pathCopyTimer);
  window.removeEventListener("workspace:open-company-section", onOpenSectionEvent);
});
watch(() => workspace.pendingCompanySection?.token, () => applyPendingSection());
const opened = ref(new Set<Tab>(["overview", "directories", "settings"]));
const panelRoot = ref<HTMLElement | null>(null);
const sectionScroll = new Map<Tab, { top: number; left: number }>();

function scrollHost(): HTMLElement | null {
  return panelRoot.value?.closest<HTMLElement>(".ws-content") ?? null;
}

watch(
  tab,
  (value, previous) => {
    opened.value.add(value);
    const host = scrollHost();
    if (host && previous) {
      sectionScroll.set(previous, { top: host.scrollTop, left: host.scrollLeft });
    }
    void nextTick(() => {
      const target = scrollHost();
      if (!target || tab.value !== value) return;
      const saved = sectionScroll.get(value) ?? { top: 0, left: 0 };
      target.scrollTop = saved.top;
      target.scrollLeft = saved.left;
    });
  },
  { flush: "sync" },
);
watch(
  () => props.company.id,
  () => {
    sectionScroll.clear();
    tab.value = "overview";
    history.value = [];
    deleteModalOpen.value = false;
  },
);
</script>

<template>
  <section ref="panelRoot" class="company-detail" :aria-label="company.name">
    <header class="detail-header detail-header--split company-masthead">
      <div>
        <div class="detail-header__title-row">
          <button v-if="canGoBack" type="button" class="company-back" aria-label="返回上一页" title="返回上一页" @click="goBack">
            <svg class="hub-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 6l-6 6 6 6" /></svg>
          </button>
          <div class="detail-header__heading">
            <p v-if="tab !== 'overview'" class="crumb">{{ company.name }} › {{ currentTabLabel }}</p>
            <h2>{{ company.name }}</h2>
          </div>
        </div>
        <div class="company-masthead__meta">
          <span>{{ company.current_taxpayer_label }}</span>
          <span class="company-masthead__sep" aria-hidden="true">/</span>
          <details v-if="company.root_path" class="dir-path-detail dir-path-detail--inline">
            <summary>本地路径</summary>
            <div class="dir-path-detail__body">
              <span class="muted path mono">{{ company.root_path }}</span>
              <button type="button" class="ghost" @click="copyCompanyRootPath">{{ pathCopied ? "已复制" : "复制路径" }}</button>
            </div>
          </details>
        </div>
      </div>
      <div class="company-head-actions">
        <button v-if="company.root_status === 'present'" type="button" class="ghost company-head-action" @click="openRootFolder">打开文件夹</button>
        <button type="button" class="ghost company-head-action company-settings-action" @click="selectTab('settings')">公司设置</button>
        <button type="button" class="ghost company-head-action danger" @click="deleteModalOpen = true">移除 / 删除</button>
      </div>
    </header>
    <p v-if="company.root_status !== 'present'" class="overview-notice overview-notice--warn" role="status">
      <span>当前公司资料夹在硬盘上不可用，请到公司设置重新定位文件夹路径，或从清单移除。</span>
      <button type="button" @click="selectTab('settings')">重定位目录</button>
    </p>
    <p v-if="notice" class="banner banner--ok" role="status">{{ notice }}</p>
    <div v-show="tab === 'overview'" id="company-panel-overview" role="tabpanel" aria-label="总览">
      <CompanyOverview :company="company" :active="props.active && tab === 'overview'" @section="selectTab($event)" />
    </div>
    <div v-show="tab === 'directories'" id="company-panel-directories" role="tabpanel" aria-label="目录">
      <CompanyDirectories :company="company" />
    </div>
    <div v-if="opened.has('ledger')" v-show="tab === 'ledger'" id="company-panel-ledger" role="tabpanel" aria-label="发票账簿">
      <CompanyLedger :company="company" />
    </div>
    <div v-if="opened.has('projects')" v-show="tab === 'projects'" id="company-panel-projects" role="tabpanel" aria-label="项目">
      <CompanyProjects :company="company" />
    </div>
    <div v-show="tab === 'settings'" id="company-panel-settings" role="tabpanel" aria-label="设置">
      <CompanySettings :company="company" />
    </div>
    <CompanyDeleteModal
      v-if="deleteModalOpen"
      :company="company"
      @close="deleteModalOpen = false"
      @done="deleteModalOpen = false"
    />
  </section>
</template>

<style scoped>
.company-head-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
</style>
