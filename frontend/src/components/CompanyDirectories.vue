<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import type { BridgeRebuildPayload, Company, CompanyDirectory, CompanySubdir, DirectoriesPayload, SubdirCreateResult, SubdirPlan } from "../api/types";
import { FRESHNESS_LABELS, SUBDIR_STATUS_LABELS, errorText } from "../format";
import { INVOICE_DIRS, REFRESHABLE_ROLES, effectiveFolderRole } from "../relations";
import { toast } from "../toast";
import { companySourceKey, useCompaniesStore } from "../stores/companies";
import { useSourcesStore } from "../stores/sources";
import { useWorkspaceStore } from "../stores/workspace";
import CompanyFolderCreateModal from "./CompanyFolderCreateModal.vue";
import CompanyFolderDeleteModal from "./CompanyFolderDeleteModal.vue";
import CompanyFolderEditModal from "./CompanyFolderEditModal.vue";
import FolderGuide from "./FolderGuide.vue";
import WatchSwitchConfirm from "./WatchSwitchConfirm.vue";

const props = defineProps<{ company: Company }>();
const companies = useCompaniesStore();
const serverSources = useSourcesStore();
const workspace = useWorkspaceStore();
const refreshState = computed(() => companies.refreshStates[props.company.id]);
const refreshing = computed(() => refreshState.value?.status === "running");

const directories = ref<CompanyDirectory[]>([]);
const visibleDirectories = computed(() => directories.value.filter((item) => !item.hidden));
const hiddenDirectories = computed(() => directories.value.filter((item) => item.hidden));
const loading = ref(false);
const error = ref("");
const plan = ref<SubdirPlan | null>(null);
const planKeys = ref<string[] | undefined>(undefined);
const planBusy = ref(false);
const planResult = ref<SubdirCreateResult | null>(null);
const switchTarget = ref<CompanyDirectory | null>(null);
const rebuildingActive = ref(false);
const activeRebuildMode = ref<"incremental" | "full">("incremental");
const createModalMode = ref<"create" | "import" | "restore" | null>(null);
const editTarget = ref<CompanySubdir | null>(null);
const deleteTarget = ref<CompanySubdir | null>(null);
const actionMenu = ref<{ item: CompanyDirectory; top: number; left: number } | null>(null);
const actionMenuEl = ref<HTMLElement | null>(null);

function hasRowOverflowActions(item: CompanyDirectory): boolean {
  return item.source_kind !== "server_source"
    || (item.status === "present" && !item.active && isRefreshable(item));
}

function closeActionMenu(): void {
  actionMenu.value = null;
}

async function openActionMenu(item: CompanyDirectory, event: MouseEvent): Promise<void> {
  if (actionMenu.value?.item.key === item.key) {
    closeActionMenu();
    return;
  }
  const anchor = (event.currentTarget as HTMLElement | null)?.getBoundingClientRect();
  actionMenu.value = {
    item,
    top: anchor ? Math.round(anchor.bottom + 4) : event.clientY + 4,
    left: anchor ? Math.round(anchor.right - 168) : event.clientX - 168,
  };
  await nextTick();
  const menu = actionMenuEl.value;
  if (menu && anchor) {
    const w = menu.offsetWidth || 168;
    const h = menu.offsetHeight || 120;
    const left = Math.max(8, Math.min(anchor.right - w, window.innerWidth - w - 8));
    const top = anchor.bottom + h + 8 <= window.innerHeight
      ? anchor.bottom + 4
      : Math.max(8, anchor.top - h - 4);
    actionMenu.value = { item, top: Math.round(top), left: Math.round(left) };
    menu.querySelector<HTMLButtonElement>("button")?.focus();
  }
}

function onDocumentPointerDown(event: MouseEvent): void {
  if (!actionMenu.value) return;
  const target = event.target as Node | null;
  if (target && actionMenuEl.value?.contains(target)) return;
  if ((target as HTMLElement | null)?.closest?.(".row-actions__more")) return;
  closeActionMenu();
}

function onDocumentKeydown(event: KeyboardEvent): void {
  if (actionMenu.value && event.key === "Escape") {
    event.preventDefault();
    closeActionMenu();
  }
}

function isRefreshable(item: CompanyDirectory): boolean {
  return item.source_kind !== "server_source" && REFRESHABLE_ROLES.includes(effectiveFolderRole(item));
}

function openActionLabel(item: CompanyDirectory): string {
  const role = effectiveFolderRole(item);
  if (role === "input_deduction_dir") return "查看抵扣资料";
  return INVOICE_DIRS.includes(role) ? "查看发票" : "打开";
}

function materialAction(item: CompanyDirectory): string {
  if (item.status !== "present") return "—";
  switch (effectiveFolderRole(item)) {
    case "bank_flow_dir": return "打开核对对账单";
    case "input_deduction_dir": return "打开核对清单属期";
    case "payroll_social_dir": return item.kind === "custom" ? "打开预览社保" : "到做账核对工资社保";
    default: return "打开查看文件";
  }
}

function sourceBadge(item: CompanyDirectory): string {
  if (item.source_kind === "server_source") return "服务器 · 只读";
  if (item.kind !== "custom") return "主目录";
  return item.location === "external" ? "外部导入" : "自定义";
}

function onFolderDeleted(result: { key: string; removedFromList: boolean }): void {
  deleteTarget.value = null;
  if (result.removedFromList) workspace.closeDirectory(props.company.id, result.key);
  void loadDirectories();
}

function onFolderEdited(): void {
  editTarget.value = null;
  void loadDirectories();
}

function onFolderCreated(folderId?: string): void {
  createModalMode.value = null;
  void loadDirectories();
  if (folderId) workspace.open({ kind: "directory", companyId: props.company.id, dirKey: folderId });
}

const base = () => `/api/v1/companies/${encodeURIComponent(props.company.id)}`;

let loadGeneration = 0;
let rebuildGeneration = 0;
async function loadDirectories(): Promise<void> {
  const mine = ++loadGeneration;
  loading.value = true;
  error.value = "";
  try {
    // The freshness check is a bounded read-only comparison made only on this request;
    // nothing scans non-monitored folders in the background.
    const next = await request<DirectoriesPayload>(`${base()}/directories`);
    if (mine === loadGeneration) directories.value = next.directories;
  } catch (cause) {
    if (mine === loadGeneration) error.value = errorText(cause);
  } finally {
    if (mine === loadGeneration) loading.value = false;
  }
}

async function previewSubdirs(keys?: string[]): Promise<void> {
  planBusy.value = true;
  planResult.value = null;
  error.value = "";
  try {
    const sourceKey = companySourceKey(props.company);
    const next = await companies.subdirPlan(props.company.id, keys);
    if (sourceKey === companySourceKey(props.company)) {
      plan.value = next;
      planKeys.value = keys?.length ? [...keys] : undefined;
    }
  } catch (cause) {
    error.value = errorText(cause);
  } finally {
    planBusy.value = false;
  }
}

async function confirmSubdirs(): Promise<void> {
  if (!plan.value) return;
  planBusy.value = true;
  error.value = "";
  try {
    planResult.value = await companies.createSubdirs(props.company.id, plan.value.plan_hash, planKeys.value);
    plan.value = null;
    planKeys.value = undefined;
    await loadDirectories();
  } catch (cause) {
    error.value = cause instanceof ApiError && cause.code === "COMPANY_PLAN_STALE" ? "目录状态在预览后变了，请重新预览。" : errorText(cause);
    plan.value = null;
    planKeys.value = undefined;
  } finally {
    planBusy.value = false;
  }
}

async function switched(): Promise<void> {
  switchTarget.value = null;
  await loadDirectories();
}

// The invoice list opens in its own directory tab of the workspace home.
function openDirectory(item: CompanyDirectory): void {
  workspace.open({ kind: "directory", companyId: props.company.id, dirKey: item.key });
}

function openGuideDirectory(key: string): void {
  const item = visibleDirectories.value.find((dir) => dir.key === key);
  if (item?.status === "present" && item.source_kind !== "server_source") openDirectory(item);
}

async function rebuildActive(mode: "incremental" | "full" = "full"): Promise<void> {
  if (rebuildingActive.value) return;
  const mine = ++rebuildGeneration;
  const companyId = props.company.id;
  rebuildingActive.value = true;
  activeRebuildMode.value = mode;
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
    await loadDirectories();
  } catch (cause) {
    if (mine === rebuildGeneration) error.value = errorText(cause);
  } finally {
    if (mine === rebuildGeneration) rebuildingActive.value = false;
  }
}

function runRowSync(item: CompanyDirectory, mode: "incremental" | "full"): void {
  if (item.active) {
    void rebuildActive(mode);
    return;
  }
  void companies.refreshData(props.company.id, { keys: [item.key], force: mode === "full", mode });
}

function onCompanyRefreshed(event: Event): void {
  const detail = (event as CustomEvent).detail;
  if (!detail?.companyId || detail.companyId === props.company.id) void loadDirectories();
}

function onInvoicesUpdated(): void {
  if (directories.value.some((item) => item.active)) void loadDirectories();
}

onMounted(() => {
  window.addEventListener("workspace:company-refreshed", onCompanyRefreshed);
  window.addEventListener("workspace:invoices-updated", onInvoicesUpdated);
  document.addEventListener("mousedown", onDocumentPointerDown);
  document.addEventListener("keydown", onDocumentKeydown);
  window.addEventListener("resize", closeActionMenu);
});
onBeforeUnmount(() => {
  ++loadGeneration;
  ++rebuildGeneration;
  rebuildingActive.value = false;
  window.removeEventListener("workspace:company-refreshed", onCompanyRefreshed);
  window.removeEventListener("workspace:invoices-updated", onInvoicesUpdated);
  document.removeEventListener("mousedown", onDocumentPointerDown);
  document.removeEventListener("keydown", onDocumentKeydown);
  window.removeEventListener("resize", closeActionMenu);
});

watch(
  () => `${companySourceKey(props.company)}/${props.company.monitored}/${props.company.monitored_subdir_key ?? ""}`,
  () => {
    ++rebuildGeneration;
    rebuildingActive.value = false;
    switchTarget.value = null;
    plan.value = null;
    planResult.value = null;
    directories.value = [];
    void loadDirectories();
  },
  { immediate: true },
);
watch(() => serverSources.revisionTick, () => {
  switchTarget.value = null;
  editTarget.value = null;
  deleteTarget.value = null;
  void loadDirectories();
});
</script>

<template>
  <section aria-label="子目录">
    <div class="toolbar" data-guide-anchor="data-toolbar">
      <button type="button" :disabled="loading" :aria-busy="loading" @click="loadDirectories">{{ loading ? "检查中…" : "检查变动" }}</button>
      <button v-if="company.missing_subdir_count" type="button" :disabled="planBusy" @click="previewSubdirs()">
        补建缺失子目录（{{ company.missing_subdir_count }}）
      </button>
      <button type="button" :disabled="refreshing" :aria-busy="refreshing" @click="companies.refreshData(company.id)">{{ refreshing ? "读取中…" : "读取全部发票" }}</button>
      <button type="button" class="primary" @click="createModalMode = 'create'">+ 新建 / 导入文件夹</button>
      <button v-if="hiddenDirectories.length" type="button" @click="createModalMode = 'restore'">
        已隐藏默认目录（{{ hiddenDirectories.length }}）
      </button>
    </div>
    <FolderGuide :folders="directories" :bound="company.bound_source_roles" :allow-open="!loading && !error" @open="openGuideDirectory" />
    <p class="muted">「已有」只表示路径存在。「检查变动」不更新金额。「读取全部发票」处理可见的本地进项、销项和报销目录，当前监控目录请单独点「增量更新」。</p>
    <p v-if="refreshing" class="banner banner--note" role="status" aria-busy="true">{{ refreshState?.message || "正在后台读取发票数据…" }}</p>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>

    <div v-if="plan" class="panel" aria-label="补建预览">
      <h3>将要创建 {{ plan.create_count }} 个空文件夹</h3>
      <p class="muted">只新建空文件夹，不移动、删除或改写任何已有文件。</p>
      <table class="grid">
        <thead><tr><th>类型</th><th>路径</th><th>处理</th></tr></thead>
        <tbody>
          <tr v-for="item in plan.items" :key="item.key" :class="{ 'row--danger': item.action === 'blocked' }">
            <td>{{ item.label }}</td>
            <td class="path">{{ item.relative_path }}</td>
            <td>{{ { create: "新建", exists: "已有，跳过", blocked: "不创建" }[item.action] }}<span v-if="item.reason" class="muted">：{{ item.reason }}</span></td>
          </tr>
        </tbody>
      </table>
      <div class="actions">
        <button type="button" class="primary" :disabled="planBusy || !plan.create_count" :aria-busy="planBusy" @click="confirmSubdirs">确认创建</button>
        <button type="button" :disabled="planBusy" @click="plan = null">取消</button>
      </div>
    </div>
    <p v-if="planResult" class="banner" :class="planResult.failed.length ? 'banner--error' : 'banner--ok'" role="status">
      已新建 {{ planResult.created.length }} 个<span v-if="planResult.skipped.length">，{{ planResult.skipped.length }} 个已存在而跳过</span><span v-if="planResult.failed.length">；失败：{{ planResult.failed.map((item) => item.message).join("；") }}</span>
    </p>

    <WatchSwitchConfirm v-if="switchTarget" :path="switchTarget.path" @done="switched" @cancel="switchTarget = null" />

    <div class="overview-table-wrap" data-guide-anchor="data-table">
    <table class="grid">
      <thead>
        <tr><th>名称与用途</th><th>子目录路径</th><th>路径状态</th><th>上次发票汇总</th><th>数据状态与核对方式</th><th>操作</th></tr>
      </thead>
      <tbody>
        <tr v-for="item in visibleDirectories" :key="item.key" :class="{ 'row--active': item.active }">
          <td>
            <strong>{{ item.label }}</strong>
            <div class="dir-meta-tags">
              <span class="tag">{{ sourceBadge(item) }}</span>
              <span v-if="item.kind === 'custom'" class="tag">{{ item.role_label || "普通资料" }}</span>
            </div>
          </td>
          <td class="path" :title="item.path">{{ item.source_name || item.relative_path }}</td>
          <td>{{ SUBDIR_STATUS_LABELS[item.status] }}</td>
          <td class="nowrap">{{ isRefreshable(item) || item.source_kind === 'server_source' ? item.projection.summary_updated_at || "—" : "—" }}</td>
          <td v-if="isRefreshable(item) || item.source_kind === 'server_source'" :class="`fresh fresh--${item.freshness.state}`" :title="item.freshness.message">
            {{ item.active && !item.projection.summary_exists ? "当前监控目录，尚无汇总" : FRESHNESS_LABELS[item.freshness.state] }}
            <span v-if="item.source_kind === 'server_source'" class="muted">{{ item.freshness.message }}</span>
            <span v-else-if="item.freshness.state === 'stale'" class="muted">{{ item.freshness.parser_stale && !(item.freshness.added || item.freshness.updated || item.freshness.deleted) ? "（识别规则已更新）" : `（新增 ${item.freshness.added}、改动 ${item.freshness.updated}、删除 ${item.freshness.deleted}）` }}</span>
          </td>
          <td v-else>{{ materialAction(item) }}</td>
          <td class="row-actions">
            <button v-if="item.status === 'present'" type="button" @click="openDirectory(item)">{{ openActionLabel(item) }}</button>
            <button v-if="item.status === 'present' && isRefreshable(item)" type="button" :disabled="rebuildingActive || refreshing" :aria-busy="item.active && rebuildingActive && activeRebuildMode === 'incremental'" @click="runRowSync(item, 'incremental')">{{ item.active && rebuildingActive && activeRebuildMode === "incremental" ? "更新中…" : "增量更新" }}</button>
            <button v-if="item.status === 'present' && isRefreshable(item)" type="button" :disabled="rebuildingActive || refreshing" :aria-busy="item.active && rebuildingActive && activeRebuildMode === 'full'" @click="runRowSync(item, 'full')">{{ item.active && rebuildingActive && activeRebuildMode === "full" ? "汇总中…" : "重新汇总" }}</button>
            <button v-if="item.status === 'missing' && item.kind !== 'custom'" type="button" :disabled="planBusy" @click="previewSubdirs([item.key])">创建文件夹</button>
            <button
              v-if="hasRowOverflowActions(item)"
              type="button"
              class="ghost row-actions__more"
              aria-haspopup="menu"
              :aria-expanded="actionMenu?.item.key === item.key"
              :aria-label="`${item.label} 更多操作`"
              @click="openActionMenu(item, $event)"
            >⋯</button>
          </td>
        </tr>
      </tbody>
    </table>
    </div>

    <CompanyFolderCreateModal
      v-if="createModalMode"
      :company="company"
      :initial-mode="createModalMode"
      @close="createModalMode = null"
      @done="onFolderCreated"
    />
    <CompanyFolderEditModal
      v-if="editTarget"
      :company="company"
      :subdir="editTarget"
      @close="editTarget = null"
      @done="onFolderEdited"
    />
    <CompanyFolderDeleteModal
      v-if="deleteTarget"
      :company="company"
      :subdir="deleteTarget"
      @close="deleteTarget = null"
      @done="onFolderDeleted"
    />
    <Teleport to="body">
      <div
        v-if="actionMenu"
        ref="actionMenuEl"
        class="dir-row-menu"
        role="menu"
        :aria-label="`${actionMenu.item.label} 更多操作`"
        :style="{ top: `${actionMenu.top}px`, left: `${actionMenu.left}px` }"
      >
        <button
          v-if="actionMenu.item.status === 'present' && !actionMenu.item.active && isRefreshable(actionMenu.item)"
          type="button"
          role="menuitem"
          @click="switchTarget = actionMenu.item; closeActionMenu()"
        >设为监控目录</button>
        <button
          v-if="actionMenu.item.source_kind !== 'server_source'"
          type="button"
          role="menuitem"
          @click="editTarget = actionMenu.item; closeActionMenu()"
        >重命名 / 指向</button>
        <button
          v-if="actionMenu.item.source_kind !== 'server_source'"
          type="button"
          role="menuitem"
          class="dir-row-menu__danger"
          @click="deleteTarget = actionMenu.item; closeActionMenu()"
        >移除 / 删除</button>
      </div>
    </Teleport>
  </section>
</template>

<style scoped>
.dir-meta-tags { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
.row-actions { display: flex; flex-wrap: nowrap; gap: 6px; align-items: center; white-space: nowrap; }
.row-actions button { padding: 0 10px; flex: none; }
.row-actions__more { padding: 0 8px !important; min-width: 30px; font-weight: 600; }
</style>
