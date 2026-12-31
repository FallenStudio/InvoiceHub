<script setup lang="ts">
import { companySourceKey, useCompaniesStore } from "../stores/companies";
import { useWorkspaceStore } from "../stores/workspace";
import { useSourcesStore } from "../stores/sources";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { request } from "../api/client";
import type { BridgeRebuildPayload, Company, CompanyDirectory, CompanySubdir, DirectoriesPayload } from "../api/types";
import { FRESHNESS_LABELS, SUBDIR_STATUS_LABELS, errorText } from "../format";
import { INVOICE_DIRS, REFRESHABLE_ROLES, effectiveFolderRole } from "../relations";
import { toast } from "../toast";
import { vTooltip } from "../tooltip";
import BankWorkspace from "./BankWorkspace.vue";
import CompanyFolderDeleteModal from "./CompanyFolderDeleteModal.vue";
import CompanyFolderEditModal from "./CompanyFolderEditModal.vue";
import DirectoryInvoices from "./DirectoryInvoices.vue";
import FolderGuide from "./FolderGuide.vue";
import PeriodFolderCheck from "./PeriodFolderCheck.vue";
import WatchSwitchConfirm from "./WatchSwitchConfirm.vue";
import WorkspaceFileBrowser from "./WorkspaceFileBrowser.vue";

// A directory tab: one company folder with its freshness and role-dispatched capabilities. Only
// the active monitored folder has live notifications/file actions; non-monitored folders can
// read/update their local cache or run role-specific checks without switching watch_dir.
const props = defineProps<{ company: Company; dirKey: string }>();
const companies = useCompaniesStore();
const workspace = useWorkspaceStore();
const directory = ref<CompanyDirectory | null>(null);
const error = ref("");
const switching = ref(false);
const rebuilding = ref(false);
const rebuildMode = ref<"incremental" | "full">("incremental");
// Snapshot the target folder when opening edit/delete modals so an in-flight company reload
// triggered by updateFolder/removeFolder cannot unmount the modal before its `done` event fires.
const editTarget = ref<CompanySubdir | null>(null);
const deleteTarget = ref<CompanySubdir | null>(null);
interface CustomPayrollMonth {
  month: string;
  total: string;
  unit_total: string;
  personal_total: string;
  source: string;
  checks_ok: boolean;
  failed_checks: string[];
}
const payrollPreview = ref<{ loading: boolean; error: string; months: CustomPayrollMonth[]; unrecognized: { file: string; reason: string }[] } | null>(null);
const effectiveRole = computed(() => effectiveFolderRole(directory.value, props.dirKey));
const serverSources = useSourcesStore();
const remote = computed(() => directory.value?.source_kind === "server_source");
const isInvoiceDir = computed(() => INVOICE_DIRS.includes(effectiveRole.value));
const returnCtx = computed(() =>
  workspace.returnContext?.companyId === props.company.id ? workspace.returnContext : null,
);

function returnToOrigin(): void {
  const ctx = workspace.consumeReturnContext(props.company.id);
  if (!ctx) return;
  window.dispatchEvent(new CustomEvent("workspace:navigate", { detail: { path: ctx.path } }));
}
const isBankDir = computed(() => effectiveRole.value === "bank_flow_dir");
const isRefreshableDir = computed(() => REFRESHABLE_ROLES.includes(effectiveRole.value));
const isCustomPayroll = computed(() => directory.value?.kind === "custom" && effectiveRole.value === "payroll_social_dir" && directory.value.status === "present");
const bankWorkspace = ref<InstanceType<typeof BankWorkspace>>();
const periodCheck = ref<InstanceType<typeof PeriodFolderCheck>>();
function filesChanged() {
  periodCheck.value?.refreshFiles();
  void load();
}
const picker = ref<HTMLInputElement>();
const browser = ref<InstanceType<typeof WorkspaceFileBrowser>>();
const syncMenuOpen = ref(false);
const syncMenuWrap = ref<HTMLElement | null>(null);
const pathCopied = ref(false);

const needsInitialBuild = computed(() =>
  Boolean(directory.value?.status === "present" && isRefreshableDir.value && directory.value.freshness.state === "never_built"),
);
const needsUpdate = computed(() =>
  Boolean(
    directory.value?.status === "present"
    && isRefreshableDir.value
    && !needsInitialBuild.value
    && (directory.value.freshness.state === "stale" || directory.value.freshness.parser_stale),
  ),
);
const primaryActionMode = computed<"initial" | "update" | "add" | "none">(() => {
  if (!directory.value || directory.value.status !== "present") return "none";
  if (needsInitialBuild.value) return "initial";
  if (needsUpdate.value) return "update";
  if (!remote.value) return "add";
  return "none";
});

async function copyDirectoryPath(): Promise<void> {
  const value = directory.value?.path || directory.value?.source_name || "";
  if (!value) return;
  try {
    await navigator.clipboard?.writeText(value);
    pathCopied.value = true;
    toast("已复制目录路径。");
    setTimeout(() => { pathCopied.value = false; }, 1600);
  } catch {
    toast("无法自动复制，请展开路径详情手动复制。", "error");
  }
}

function closeSyncMenu(): void {
  syncMenuOpen.value = false;
}

function onSyncDocumentClick(event: MouseEvent): void {
  if (!syncMenuOpen.value) return;
  if (syncMenuWrap.value?.contains(event.target as Node | null)) return;
  syncMenuOpen.value = false;
}

async function addFiles(event: Event) {
  const input = event.target as HTMLInputElement;
  const files = Array.from(input.files ?? []);
  input.value = "";
  if (!files.length || remote.value) return;
  if (isBankDir.value && bankStale.value) return;
  const target = companySourceKey(props.company, [props.dirKey]);
  if (isBankDir.value) {
    await nextTick();
    if (!remote.value && !bankStale.value && target === companySourceKey(props.company, [props.dirKey])) {
      await bankWorkspace.value?.stageFilesForImport(files);
    }
    return;
  }
  viewMode.value = "files";
  await nextTick();
  if (!remote.value && target === companySourceKey(props.company, [props.dirKey])) {
    await browser.value?.stageFilesForImport(files);
  }
}
const bankStale = ref(false);
const viewMode = ref<"invoices" | "files">("invoices");
const refreshState = computed(() => companies.refreshStates[props.company.id]);
const refreshing = computed(() => refreshState.value?.status === "running");

let loadGeneration = 0;
let rebuildGeneration = 0;
async function loadCustomPayroll(mine: number): Promise<void> {
  payrollPreview.value = { loading: true, error: "", months: [], unrecognized: [] };
  try {
    const res = await request<{
      months?: {
        month: string;
        total?: string;
        unit_total?: string;
        personal_total?: string;
        source?: string;
        checks_ok?: boolean;
        rows?: { checks?: { code?: string; ok: boolean; message?: string }[] }[];
      }[];
      files?: { file: string; status: string; message?: string }[];
      unrecognized?: { file: string; reason: string }[];
    }>(
      `/api/v1/companies/${encodeURIComponent(props.company.id)}/payroll?dir_key=${encodeURIComponent(props.dirKey)}`,
    );
    if (mine !== loadGeneration) return;
    const unrec = res.unrecognized
      ?? (res.files ?? []).filter((f) => f.status !== "parsed").map((f) => ({ file: f.file, reason: f.message ?? "" }));
    payrollPreview.value = {
      loading: false,
      error: "",
      months: (res.months ?? []).map((m) => {
        const failedChecks = (m.rows ?? [])
          .flatMap((row) => (row.checks ?? []).filter((check) => !check.ok).map((check) => check.message || "核对未通过"))
          .filter(Boolean);
        const checksOk = m.checks_ok === undefined ? failedChecks.length === 0 : Boolean(m.checks_ok) && failedChecks.length === 0;
        return {
          month: m.month,
          total: m.total ?? "—",
          unit_total: m.unit_total ?? "—",
          personal_total: m.personal_total ?? "—",
          source: m.source ?? "",
          checks_ok: checksOk,
          failed_checks: failedChecks,
        };
      }),
      unrecognized: unrec,
    };
  } catch (cause) {
    if (mine === loadGeneration) payrollPreview.value = { loading: false, error: errorText(cause), months: [], unrecognized: [] };
  }
}

async function load(): Promise<void> {
  const mine = ++loadGeneration;
  error.value = "";
  payrollPreview.value = null;
  try {
    const payload = await request<DirectoriesPayload>(`/api/v1/companies/${encodeURIComponent(props.company.id)}/directories`);
    if (mine !== loadGeneration) return;
    directory.value = payload.directories.find((item) => item.key === props.dirKey) ?? null;
    if (remote.value) viewMode.value = "invoices";
    if (!directory.value) {
      error.value = "公司清单里没有这个子目录。";
    } else if (directory.value.kind === "custom" && effectiveFolderRole(directory.value, props.dirKey) === "payroll_social_dir" && directory.value.status === "present") {
      void loadCustomPayroll(mine);
    }
  } catch (cause) {
    if (mine === loadGeneration) error.value = errorText(cause);
  }
}

function onEdited(nextKey?: string): void {
  editTarget.value = null;
  if (nextKey && nextKey !== props.dirKey) {
    workspace.closeDirectory(props.company.id, props.dirKey);
    workspace.open({ kind: "directory", companyId: props.company.id, dirKey: nextKey });
    return;
  }
  void load();
}

function onDeleted(result: { key: string; removedFromList: boolean }): void {
  deleteTarget.value = null;
  if (result.removedFromList) {
    workspace.closeDirectory(props.company.id, result.key);
  } else {
    void load();
  }
}

async function switched(): Promise<void> {
  switching.value = false;
  await load();
}

async function openDirectoryInExplorer(): Promise<void> {
  if (!directory.value || directory.value.status !== "present") return;
  try {
    await companies.openFolder(props.company.id, props.dirKey);
  } catch (cause) {
    toast(errorText(cause), "error", 4000);
  }
}

function readData(): void {
  void companies.refreshData(props.company.id, { keys: [props.dirKey], force: directory.value?.freshness.state !== "never_built", mode: "incremental" });
}

// Every present invoice directory offers both 增量更新 and 重新汇总 regardless of whether
// it is the active monitored directory or a read-only / remote folder.
async function runDirectorySync(mode: "incremental" | "full"): Promise<void> {
  if (!directory.value || directory.value.status !== "present" || !isRefreshableDir.value) return;
  if (remote.value) {
    const sourceId = directory.value.source_id;
    if (!sourceId || rebuilding.value) return;
    const mine = ++rebuildGeneration;
    const source = serverSources.byId(sourceId);
    const parentId = source?.binding?.scope_parent_id ?? "";
    rebuilding.value = true;
    rebuildMode.value = mode;
    error.value = "";
    try {
      await request(`/api/v1/sources/${encodeURIComponent(sourceId)}/tasks`, {
        method: "POST",
        body: { kind: "summary", parent_id: parentId, full: mode === "full" },
      });
      if (mine !== rebuildGeneration) return;
      toast(mode === "full" ? "已发起服务器目录重新汇总。" : "已发起服务器目录增量更新。");
      await serverSources.load();
      await load();
    } catch (cause) {
      if (mine === rebuildGeneration) error.value = errorText(cause);
    } finally {
      if (mine === rebuildGeneration) rebuilding.value = false;
    }
    return;
  }
  if (!directory.value.active) {
    void companies.refreshData(props.company.id, { keys: [props.dirKey], force: mode === "full", mode });
    return;
  }
  if (rebuilding.value) return;
  const mine = ++rebuildGeneration;
  const companyId = props.company.id;
  rebuilding.value = true;
  rebuildMode.value = mode;
  error.value = "";
  try {
    const payload = await request<BridgeRebuildPayload>("/api/v1/bridge/rebuild", {
      method: "POST",
      body: mode === "incremental" ? {} : { mode },
    });
    if (mine !== rebuildGeneration) return;
    if (!payload.ok) {
      error.value = payload.message || payload.error || `${mode === "full" ? "重新汇总" : "增量更新"}失败，请稍后重试。`;
      return;
    }
    toast(payload.message || (mode === "full" ? "重新汇总已完成。" : "增量更新已完成。"));
    window.dispatchEvent(new CustomEvent("workspace:company-refreshed", { detail: { companyId } }));
    await load();
  } catch (cause) {
    if (mine === rebuildGeneration) error.value = errorText(cause);
  } finally {
    if (mine === rebuildGeneration) rebuilding.value = false;
  }
}

function onCompanyRefreshed(event: Event): void {
  const detail = (event as CustomEvent).detail;
  if (!detail?.companyId || detail.companyId === props.company.id) void load();
}

function onInvoicesUpdated(): void {
  if (directory.value?.active) void load();
}

onMounted(() => {
  window.addEventListener("workspace:company-refreshed", onCompanyRefreshed);
  window.addEventListener("workspace:invoices-updated", onInvoicesUpdated);
  window.addEventListener("mousedown", onSyncDocumentClick);
});
onBeforeUnmount(() => {
  ++loadGeneration;
  ++rebuildGeneration;
  rebuilding.value = false;
  window.removeEventListener("workspace:company-refreshed", onCompanyRefreshed);
  window.removeEventListener("workspace:invoices-updated", onInvoicesUpdated);
  window.removeEventListener("mousedown", onSyncDocumentClick);
});

// Source/monitor identity changes invalidate the displayed directory so stale paths never linger
// while loading; edit/delete modals hold their own target snapshot and only close when switching tabs.
let lastIdentity = "";
watch(
  () => `${companySourceKey(props.company, [props.dirKey])}/${props.company.monitored}/${props.company.monitored_subdir_key ?? ""}`,
  () => {
    const nextIdentity = `${props.company.id}:${props.dirKey}`;
    ++rebuildGeneration;
    rebuilding.value = false;
    directory.value = null;
    switching.value = false;
    if (nextIdentity !== lastIdentity) {
      editTarget.value = null;
      deleteTarget.value = null;
      viewMode.value = "invoices";
      lastIdentity = nextIdentity;
    }
    void load();
  },
  { immediate: true },
);
watch(() => serverSources.revisionTick, () => {
  switching.value = false;
  editTarget.value = null;
  deleteTarget.value = null;
  void load();
});
</script>

<template>
  <section class="directory-panel" :aria-label="`${company.name} · ${directory?.label ?? dirKey}`">
    <!-- Prototype dirHead: crumb / name / path on the left, monitoring chip on the right. The chip
         only states "current monitored directory" (not that the daemon runs), per WEB_UI rules. -->
    <header class="detail-header detail-header--split">
      <div>
        <button v-if="returnCtx" type="button" class="link ws-return-link" @click="returnToOrigin">
          ← 返回{{ returnCtx.label }}
        </button>
        <p class="crumb">{{ company.name }} › {{ directory?.label ?? dirKey }}</p>
        <h2>
          {{ directory?.label ?? dirKey }}
          <span v-if="directory?.kind === 'custom'" class="tag">{{ directory.location === "external" ? "外部导入" : "自定义" }} · {{ directory.role_label || "普通资料" }}</span>
        </h2>
        <details v-if="directory?.source_name || directory?.path" class="dir-path-detail">
          <summary>查看路径</summary>
          <div class="dir-path-detail__body">
            <span class="muted path mono">{{ directory?.source_name || directory?.path }}</span>
            <button type="button" class="ghost" @click="copyDirectoryPath">{{ pathCopied ? "已复制" : "复制路径" }}</button>
          </div>
        </details>
      </div>
      <div class="dir-head-actions">
        <span v-if="directory" class="status-chip">{{ remote ? "服务器 · 只读" : directory.active ? "当前监控目录" : isInvoiceDir ? "本地目录" : "本地资料目录" }}</span>
        <button v-if="directory?.status === 'present' && !directory.active && !remote && isRefreshableDir" type="button" class="ghost" @click="switching = true">设为监控目录</button>
        <button v-if="directory?.status === 'present' && !remote" type="button" class="ghost" @click="openDirectoryInExplorer">打开文件夹</button>
        <button v-if="directory && !remote" type="button" class="ghost" @click="editTarget = directory">重命名 / 指向</button>
        <button v-if="directory && !remote" type="button" class="ghost" @click="deleteTarget = directory">移除 / 删除</button>
      </div>
    </header>
    <FolderGuide v-if="directory?.status === 'present' && !remote" :key="directory.key" :folder="directory" />
    <p v-if="directory?.kind === 'custom'" class="overview-notice">
      <span>
        该文件夹当前按「<strong>{{ directory.role_label || "普通资料" }}</strong>」基准独立提供功能，默认不自动计入公司总账、成本 V2 与凭证草稿{{ directory.location === "external" ? "（位于公司资料夹外）" : "；如需并入主流程可在「重命名 / 指向」中切换为主标准目录" }}。
      </span>
    </p>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
    <p v-if="refreshing" class="banner banner--note" role="status" aria-busy="true">{{ refreshState?.message || "正在后台读取发票数据…" }}</p>
    <p v-if="rebuilding" class="banner banner--note" role="status" aria-busy="true">正在更新当前目录数据，完成后列表将自动刷新…</p>
    <p v-if="directory && remote" class="overview-notice">
      {{ directory.freshness.message }}
      <span v-if="directory.last_verified_at" class="muted">上次核验 {{ directory.last_verified_at }}</span>
    </p>
    <p v-else-if="directory?.status === 'present' && !directory.active && isRefreshableDir && (needsInitialBuild || needsUpdate)" class="overview-notice overview-notice--warn">
      <span>{{ needsInitialBuild ? '这个文件夹还没读取过数据，点“读取数据”即可直接查看，不需要切换监控目录。' : directory.freshness.parser_stale && !(directory.freshness.added || directory.freshness.updated || directory.freshness.deleted) ? '识别规则已更新，点“更新数据”即可重新汇总。' : '目录文件有新增或变动，点“更新数据”即可同步最新列表。' }}</span>
    </p>
    <div v-if="directory" class="toolbar directory-toolbar">
      <div class="directory-toolbar__meta">
        <span v-if="directory.status !== 'present'" class="tag pill-warn">{{ SUBDIR_STATUS_LABELS[directory.status] }}</span>
        <span v-if="(isRefreshableDir || remote) && !(directory.active && directory.freshness.state === 'monitored')" :class="`fresh fresh--${directory.freshness.state}`" v-tooltip="directory.freshness.message">{{ FRESHNESS_LABELS[directory.freshness.state] }}</span>
        <span v-if="isRefreshableDir || remote" class="muted">上次读取 {{ directory.projection.summary_updated_at || "—" }}</span>
      </div>
      <div class="directory-toolbar__actions">
        <input v-if="directory.status === 'present' && !remote" ref="picker" type="file" multiple hidden :accept="isInvoiceDir ? '.pdf,.ofd,.xml' : undefined" @change="addFiles">
        <button
          v-if="primaryActionMode === 'initial'"
          type="button"
          class="primary"
          :disabled="refreshing || rebuilding"
          :aria-busy="refreshing || rebuilding"
          @click="readData"
        >{{ refreshing ? "读取中…" : "读取数据" }}</button>
        <button
          v-else-if="primaryActionMode === 'update'"
          type="button"
          class="primary"
          :disabled="refreshing || rebuilding"
          :aria-busy="refreshing || rebuilding"
          @click="runDirectorySync('incremental')"
        >{{ refreshing || rebuilding ? "更新中…" : "更新数据" }}</button>
        <button
          v-if="directory.status === 'present' && !remote"
          type="button"
          :class="{ primary: primaryActionMode === 'add' }"
          v-tooltip="isInvoiceDir ? '支持 PDF、OFD、XML，确认导入后更新汇总' : '选择本地文件导入当前目录'"
          :disabled="rebuilding || browser?.uploading || (isBankDir && bankStale)"
          @click="picker?.click()"
        >{{ isInvoiceDir ? '＋ 添加发票' : '＋ 添加文件' }}</button>
        <div v-if="directory.status === 'present' && (isRefreshableDir || remote)" ref="syncMenuWrap" class="dir-sync-menu" @keydown.esc.stop="closeSyncMenu">
          <button
            type="button"
            aria-haspopup="menu"
            :aria-expanded="syncMenuOpen"
            :disabled="rebuilding || refreshing"
            @click="syncMenuOpen = !syncMenuOpen"
          >{{ rebuilding || refreshing ? "更新中…" : "更新 ▾" }}</button>
          <div v-if="syncMenuOpen" class="dir-sync-menu__list" role="menu" aria-label="目录更新选项">
            <button v-if="isRefreshableDir" type="button" role="menuitem" :disabled="rebuilding || refreshing" @click="closeSyncMenu(); runDirectorySync('incremental')">增量更新</button>
            <button v-if="isRefreshableDir" type="button" role="menuitem" :disabled="rebuilding || refreshing" @click="closeSyncMenu(); runDirectorySync('full')">重新汇总</button>
            <button type="button" role="menuitem" :disabled="rebuilding" @click="closeSyncMenu(); load()">{{ remote ? "读取汇总" : "检查变动" }}</button>
          </div>
        </div>
        <button v-else-if="directory.status === 'present'" type="button" :disabled="rebuilding" @click="load">检查变动</button>
      </div>
    </div>
    <div v-if="directory?.status === 'present' && isInvoiceDir && !remote" class="tabs directory-view-tabs" role="tablist" aria-label="目录视图切换">
      <button type="button" role="tab" :aria-selected="viewMode === 'invoices'" @click="viewMode = 'invoices'">发票列表</button>
      <button type="button" role="tab" :aria-selected="viewMode === 'files'" @click="viewMode = 'files'">文件管理与导入</button>
    </div>
    <WatchSwitchConfirm v-if="switching && directory" :path="directory.path" @done="switched" @cancel="switching = false" />
    <!-- Folders kept by period (进项抵扣): content period vs. folder, confirmed moves (WS-05).
         Bank directories embed PeriodFolderCheck + BankLayouts inside BankWorkspace's Files tab. -->
    <PeriodFolderCheck ref="periodCheck" v-if="directory?.status === 'present' && effectiveRole === 'input_deduction_dir'" :company="company" :dir-key="dirKey" />
    <section v-if="isCustomPayroll && payrollPreview" class="overview-section" aria-label="自定义工资社保目录预览">
      <header class="overview-section__head"><div><h3>工资社保文件（只读）</h3><p>仅展示本自定义文件夹中识别到的社保应缴明细，不自动改写公司主申报数据。</p></div></header>
      <p v-if="payrollPreview.loading" class="muted" role="status" aria-busy="true">正在读取社保文件…</p>
      <p v-else-if="payrollPreview.error" class="banner banner--error" role="alert">{{ payrollPreview.error }}</p>
      <div v-else class="overview-table-wrap">
        <p v-if="payrollPreview.months.some((m) => !m.checks_ok)" class="banner banner--error" role="alert">
          部分月份的社保金额核对未通过（单位 + 个人 ≠ 合计或基数 × 费率 ≠ 应缴），请核对原始报表，勿直接按显示合计入账。
        </p>
        <table class="grid">
          <thead><tr><th>费款所属期</th><th class="num">应缴费额合计</th><th>核对状态</th><th>来源文件</th></tr></thead>
          <tbody>
            <tr v-for="m in payrollPreview.months" :key="m.month" :class="{ 'row--danger': !m.checks_ok }">
              <td>{{ m.month }}</td>
              <td class="num">{{ m.total }}</td>
              <td>
                <span v-if="m.checks_ok">✓ 通过</span>
                <div v-else class="check--failed">
                  <strong>✗ 核对未通过</strong>
                  <ul v-if="m.failed_checks.length" class="payroll-check-errors">
                    <li v-for="(msg, idx) in m.failed_checks" :key="idx">{{ msg }}</li>
                  </ul>
                </div>
              </td>
              <td class="path mono">{{ m.source }}</td>
            </tr>
            <tr v-if="!payrollPreview.months.length"><td colspan="4" class="muted">本目录中暂未识别到社保应缴明细表。</td></tr>
          </tbody>
        </table>
      </div>
      <p v-if="payrollPreview.unrecognized.length" class="muted">另有 {{ payrollPreview.unrecognized.length }} 个未识别文件。</p>
    </section>
    <template v-if="directory?.status === 'present'">
      <BankWorkspace
        v-if="isBankDir && !remote"
        ref="bankWorkspace"
        :key="`bank:${dirKey}`"
        :company="company"
        :dir-key="dirKey"
        @mutated="filesChanged"
        @stale-change="bankStale = $event"
      />
      <p v-else-if="isBankDir && remote" class="overview-notice">
        服务器来源银行流水暂为只读未接入状态，请在本地公司资料夹查看银行流水与回单。
      </p>
      <div v-else-if="isInvoiceDir" v-show="remote || viewMode === 'invoices'">
        <DirectoryInvoices
          :key="`${dirKey}:${directory.source_id ?? ''}:${directory.binding_revision ?? ''}:${directory.generation ?? ''}`"
          :company="company" :dir-key="dirKey"
        />
      </div>
      <WorkspaceFileBrowser
        v-if="!isBankDir && (!isInvoiceDir || (!remote && viewMode === 'files'))"
        ref="browser"
        :company="company"
        :dir-key="dirKey"
        :is-invoice-dir="isInvoiceDir"
        @mutated="filesChanged"
      />
    </template>
    <p v-else-if="directory" class="muted">这个子目录{{ SUBDIR_STATUS_LABELS[directory.status] }}，没有可显示的内容。</p>

    <CompanyFolderEditModal v-if="editTarget" :company="company" :subdir="editTarget" @close="editTarget = null" @done="onEdited" />
    <CompanyFolderDeleteModal v-if="deleteTarget" :company="company" :subdir="deleteTarget" @close="deleteTarget = null" @done="onDeleted" />
  </section>
</template>

<style scoped>
.dir-head-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.payroll-check-errors { margin: 4px 0 0; padding-left: 16px; font-size: 12px; }
</style>
